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


async def test_advice_goes_to_the_page_and_into_the_agents_brief(monkeypatch):
    async def fake_fiche(party_type, party_id):
        return FICHE

    async def fake_advise(fiche, turns, given=None, audience="agent"):
        return [] if given else [{"kind": "relation", "text": "Commence par t'excuser pour les plombs.", "why": "irritant connu"}]

    monkeypatch.setattr(coach, "load_fiche", fake_fiche)
    monkeypatch.setattr(coach, "advise", fake_advise)
    monkeypatch.setattr(coach, "get_coach_llm_client", lambda: type("M", (), {"provider": "anthropic"})())
    monkeypatch.setattr(coach, "settings", replace(settings, coach_to_agent=True, coach_live=True))  # COACH_LIVE=1: a note per sentence too
    q = coach.subscribe("client", "cli_0001")
    c = Coach()
    who = {"partyType": "client", "partyId": "cli_0001"}
    assert c.whisper("Bonjour.") == "Bonjour."  # nothing to say yet
    c.listen(who, TURNS)
    await asyncio.sleep(0.02)
    events = [q.get_nowait() for _ in range(q.qsize())]
    assert [e["type"] for e in events] == ["state", "tips"] and events[1]["tips"][0]["after"].startswith("Vos perdreaux")
    assert coach.state("client", "cli_0001")["live"] and len(coach.state("client", "cli_0001")["tips"]) == 1
    assert [t["text"] for t in c.briefing()] == ["Commence par t'excuser pour les plombs."]  # what the agent keeps in its brief
    heard = c.whisper("Et pour les fêtes ?")
    assert heard.startswith("Et pour les fêtes ?") and "Commence par t'excuser pour les plombs" in heard and "n'entend pas" in heard
    assert "RELATION : Commence par t'excuser pour les plombs (irritant connu)" in heard  # typed, with its reason from the fiche
    assert c.whisper("Autre chose.") == "Autre chose."  # each piece of advice is whispered once
    c.listen(who, [*TURNS, {"speaker": "them", "text": "D'accord."}])  # nothing new to say this time
    await asyncio.sleep(0.02)
    assert q.get_nowait()["type"] == "heard" and len(c.tips) == 1
    c.end()
    assert q.get_nowait() == {"type": "end"} and not coach.state("client", "cli_0001")["live"] and c.tips == []
    coach.unsubscribe("client", "cli_0001", q)


async def test_the_coach_stays_silent_without_a_known_party_a_model_or_when_switched_off(monkeypatch):
    monkeypatch.setattr(coach, "get_coach_llm_client", lambda: type("M", (), {"provider": "mock"})())  # whatever .env says
    c = Coach()
    c.listen({"direction": "inbound"}, TURNS)  # caller not recognised yet
    c.listen({"partyType": "client", "partyId": "cli_0001"}, TURNS)  # mock model in the tests
    assert c._task is None
    c.pending = [{"kind": "vente", "text": "Propose la réservation des fêtes."}]
    c.tips = list(c.pending)
    monkeypatch.setattr(coach, "settings", replace(settings, coach_to_agent=False, coach_live=True))  # COACH_TO_AGENT=0: shown on the page only
    assert c.whisper("Oui ?") == "Oui ?" and c.pending and c.briefing() == []
    monkeypatch.setattr(coach, "settings", replace(settings, coach_to_agent=True, coach_live=False))  # the default: in the brief, no note per sentence
    assert c.whisper("Oui ?") == "Oui ?" and c.pending and len(c.briefing()) == 1
    monkeypatch.setattr(coach, "settings", replace(settings, coach_to_agent=True, coach_live=True))
    assert "Propose la réservation des fêtes" in c.whisper("Oui ?") and not c.pending


def test_the_coach_is_told_who_is_on_the_line_not_the_first_contact_of_the_fiche():
    """Caller ID: the vendeuse phones, the fiche's first contact is her boss. The coach must not take one for the other."""
    prompt = system_prompt({**FICHE, "person": {"name": "Valérie Moreau", "role": "Vendeuse", "speaks": "Parle vite et précis, vouvoie."}}, "agent")
    assert "avec Valérie Moreau, Vendeuse (Le Grand Veneur)" in prompt and "Laurent Desmarais, Chef (" not in prompt
    assert "La personne en ligne est Valérie Moreau, Vendeuse." in prompt and "Parle vite et précis, vouvoie." in prompt
    assert "PROCHAINE réponse" in prompt and "Ce qu'il fait déjà seul" in prompt  # advice that is still true one sentence later, and new
    assert "La personne en ligne" not in system_prompt(FICHE, "agent")


def test_the_note_puts_what_must_not_be_done_first():
    from app.agent.voice import CONDUCT, coach_brief, coach_note

    note = coach_note([{"kind": "vente", "text": "Rappelle la réservation des chapons.", "why": "il réserve dès novembre"},
                       {"kind": "attention", "text": "Ne donne aucun prix de décembre."}])  # fmt: skip
    assert note.startswith("(Ton conseiller, que ton interlocuteur n'entend pas — ATTENTION : Ne donne aucun prix de décembre ; VENTE : Rappelle")
    assert "(il réserve dès novembre)" in note and note.endswith(".)")
    # the default way in: a part of the brief, written as knowledge about the person, not as a note to arbitrate
    brief = coach_brief([{"kind": "vente", "text": "Rappelle la réservation des chapons.", "why": "il réserve dès novembre"}])
    assert brief.startswith("# Ce que te glisse un collègue qui connaît bien cette personne\n- Rappelle la réservation des chapons (il réserve dès novembre).")
    assert "Ta mission et tes règles passent avant" in brief and coach_brief([]) == ""
    assert "conseiller" not in CONDUCT  # no rule to weigh at each sentence: it made the model think for seconds


async def test_advice_the_caller_was_too_quick_for_is_kept_for_the_next_turn(monkeypatch):
    answers = [[{"kind": "relation", "text": "Parle découpe et rendement."}], [{"kind": "vente", "text": "Rappelle la réservation des chapons."}]]

    async def fake_fiche(party_type, party_id):
        return dict(FICHE)

    async def fake_advise(fiche, turns, given=None, audience="agent"):
        assert fiche["person"]["name"] == "Valérie Moreau"  # the session said who is on the line
        return answers.pop(0)

    monkeypatch.setattr(coach, "load_fiche", fake_fiche)
    monkeypatch.setattr(coach, "advise", fake_advise)
    monkeypatch.setattr(coach, "get_coach_llm_client", lambda: type("M", (), {"provider": "anthropic"})())
    monkeypatch.setattr(coach, "settings", replace(settings, coach_to_agent=True, coach_live=True))
    c, who, person = Coach(), {"partyType": "client", "partyId": "cli_0002"}, {"name": "Valérie Moreau", "role": "Vendeuse"}
    c.listen(who, TURNS[:1], person)  # after our greeting: the first answer is already advised
    await asyncio.sleep(0.02)
    c.listen(who, [*TURNS, {"speaker": "us", "text": "Je regarde."}], person)  # she answered before the note was read
    await asyncio.sleep(0.02)
    assert [t["text"] for t in c.briefing()] == ["Parle découpe et rendement.", "Rappelle la réservation des chapons."]
    heard = c.whisper("Et pour les fêtes ?")
    assert "Parle découpe et rendement" in heard and "Rappelle la réservation des chapons" in heard
    c.end()
    assert c.briefing() == []  # a new call starts clean


def test_the_coach_is_told_what_the_call_is_for_and_never_advises_against_it():
    """Found in a replay: on a shortage call the coach said « ne propose aucun produit de remplacement », the agent obeyed
    and the client was never offered the replacement the ERP had prepared. The coach now reads what the agent reads."""
    from app.agent.call_types import voice_call_for
    from app.agent.voice import CONDUCT
    from tests.test_voice_hierarchy import CLIENT_CALL, DESK

    context = voice_call_for(call=CLIENT_CALL).coach_context()
    assert "L'agent DOIT lui proposer les solutions préparées par l'ERP" in context and "pavé de sanglier" in context
    prompt = system_prompt({**FICHE, "person": {"name": "Paul Martin", "call": context}}, "agent")
    assert "# Cet appel, tel que l'agent l'a sous les yeux" in prompt and "pavé de sanglier" in prompt
    assert "ne lui interdis pas ce que cet appel prévoit" in prompt and "sauf ceux que l'appel prévoit" in prompt
    assert "# Cet appel" not in system_prompt(FICHE, "agent")
    desk = voice_call_for(intake=DESK).coach_context()
    assert "Appel entrant" in desk and "Catalogue" not in desk and len(desk) < 3000  # the catalogue is not for the coach
    tips = [{"kind": "vente", "text": "Rappelle la réservation des fêtes."}, {"kind": "relation", "text": "Parle découpe."}]
    # someone phones: the advice is in the agent's brief, after what the ERP says of the caller
    inbound = voice_call_for(intake={**DESK, "coachTips": tips}).system_prompt("Gibiers de Sologne", "mardi 24 novembre 2026", catalogue=[])
    assert "# Ce que te glisse un collègue" in inbound and "Rappelle la réservation des fêtes" in inbound and "Parle découpe" in inbound
    assert "# Ce que te glisse un collègue" not in voice_call_for(intake=DESK).system_prompt("Gibiers de Sologne", "mardi", catalogue=[])
    # an outbound call of Le Régulateur is scripted by the ERP: measured, the advice made it slower and pushed it off its mission
    outbound = voice_call_for(call={**CLIENT_CALL, "coachTips": tips})
    assert outbound.coach_tips() == [] and "# Ce que te glisse un collègue" not in outbound.system_prompt("Gibiers de Sologne", "mardi")
    assert "seule notre première phrase" in user_prompt(TURNS[:1], []) and "prochaine prise de parole" in user_prompt(TURNS, [])
