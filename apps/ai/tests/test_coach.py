"""The live coach: what it is told, how its answer is read, how its advice reaches the page and the agent (no network, no model)."""

import asyncio
from dataclasses import replace

from app.config import settings
from app.services import coach
from app.services.coach import Coach, parse_tips, system_prompt, user_prompt

FICHE = {"company": "Gibiers de Sologne", "name": "Le Grand Veneur", "contact": "Laurent Desmarais", "role": "Chef", "salesRep": "Claire Brossier",
         "text": "## Ce qui l'agace\n- Des plombs dans les filets [maison]"}  # fmt: skip
TURNS = [{"speaker": "us", "text": "Gibiers de Sologne, bonjour Chef."}, {"speaker": "them", "text": "Vos perdreaux avaient encore des plombs."}]


def test_the_answer_is_read_line_by_line_and_silence_is_allowed():
    tips = parse_tips("RELATION | Commence par t'excuser pour les plombs. | il s'en plaint pour la 2e fois\n**ATTENTION** | Ne parle pas de prix maintenant.\nblabla\nVENTE | trop | tard")
    assert tips == [{"kind": "relation", "text": "Commence par t'excuser pour les plombs.", "why": "il s'en plaint pour la 2e fois"},
                    {"kind": "attention", "text": "Ne parle pas de prix maintenant."}]  # fmt: skip
    assert parse_tips("RIEN") == [] and parse_tips("") == [] and parse_tips("Je n'ai rien à ajouter.") == []
    assert parse_tips("NÉGOCIATION | Fais préciser le volume avant de transmettre à Claire.")[0]["kind"] == "negociation"


def test_the_coach_knows_who_it_advises_and_what_was_already_said():
    agent, sales = system_prompt(FICHE, "agent"), system_prompt(FICHE, "sales")
    assert "Laurent Desmarais, Chef (Le Grand Veneur)" in agent and "Des plombs dans les filets" in agent and "RIEN" in agent
    assert "transmettre à Claire Brossier" in agent and "ni accorder ni promettre" in agent
    assert "qui peut négocier" in sales and "ni accorder" not in sales
    user = user_prompt(TURNS, [{"text": "Excuse-toi pour les plombs."}])
    assert "EUX : Vos perdreaux avaient encore des plombs." in user and "- Excuse-toi pour les plombs." in user


async def test_advice_goes_to_the_page_and_is_whispered_once_to_the_agent(monkeypatch):
    async def fake_fiche(party_type, party_id):
        return FICHE

    async def fake_advise(fiche, turns, given=None, audience="agent"):
        return [] if given else [{"kind": "relation", "text": "Commence par t'excuser pour les plombs.", "why": "irritant connu"}]

    monkeypatch.setattr(coach, "load_fiche", fake_fiche)
    monkeypatch.setattr(coach, "advise", fake_advise)
    monkeypatch.setattr(coach, "get_coach_llm_client", lambda: type("M", (), {"provider": "anthropic"})())
    q = coach.subscribe("client", "cli_0001")
    c = Coach()
    who = {"partyType": "client", "partyId": "cli_0001"}
    assert c.whisper("Bonjour.") == "Bonjour."  # nothing to say yet
    c.listen(who, TURNS)
    await asyncio.sleep(0.02)
    events = [q.get_nowait() for _ in range(q.qsize())]
    assert [e["type"] for e in events] == ["state", "tips"] and events[1]["tips"][0]["after"].startswith("Vos perdreaux")
    assert coach.state("client", "cli_0001")["live"] and len(coach.state("client", "cli_0001")["tips"]) == 1
    heard = c.whisper("Et pour les fêtes ?")
    assert heard.startswith("Et pour les fêtes ?") and "Commence par t'excuser pour les plombs" in heard and "n'entend pas" in heard
    assert c.whisper("Autre chose.") == "Autre chose."  # each piece of advice is whispered once
    c.listen(who, [*TURNS, {"speaker": "them", "text": "D'accord."}])  # nothing new to say this time
    await asyncio.sleep(0.02)
    assert q.get_nowait()["type"] == "heard" and len(c.tips) == 1
    c.end()
    assert q.get_nowait() == {"type": "end"} and not coach.state("client", "cli_0001")["live"] and c.tips == []
    coach.unsubscribe("client", "cli_0001", q)


async def test_the_coach_stays_silent_without_a_known_party_a_model_or_when_switched_off(monkeypatch):
    c = Coach()
    c.listen({"direction": "inbound"}, TURNS)  # caller not recognised yet
    c.listen({"partyType": "client", "partyId": "cli_0001"}, TURNS)  # mock model in the tests
    assert c._task is None
    c.pending = [{"kind": "vente", "text": "Propose la réservation des fêtes."}]
    monkeypatch.setattr(coach, "settings", replace(settings, coach_to_agent=False))  # COACH_TO_AGENT=0: shown on the page only
    assert c.whisper("Oui ?") == "Oui ?" and c.pending
    monkeypatch.setattr(coach, "settings", replace(settings, coach_to_agent=True))
    assert "Propose la réservation des fêtes" in c.whisper("Oui ?") and not c.pending
