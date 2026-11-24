"""Fiche relation on the AI side: the call recorder, the analyst's parsing and the ERP calls it makes (no network, no model)."""

import asyncio

from app.agent.call_prompt import build_call_prompt
from app.services import call_recorder, fiche_analyst
from app.services.call_recorder import CallRecorder, describe
from app.services.fiche_analyst import analyse_record, clean_ops, parse_json, render_call, render_fiche


class Conv:
    actor_name = "Test"
    call = None
    intake = None


class FakeErp:
    """Stands for the ERP: remembers every call, answers from a table of path → response."""

    def __init__(self, answers: dict):
        self.answers, self.calls = answers, []

    async def get(self, path, query=None):
        self.calls.append(("GET", path, query))
        return self.answers[path]

    async def post(self, path, body=None):
        self.calls.append(("POST", path, body))
        return self.answers.get(path, {})


def test_parse_json_tolerates_fences_and_chatter():
    assert parse_json('{"ops": []}') == {"ops": []}
    assert parse_json('```json\n{"summary": "ok", "ops": []}\n```') == {"summary": "ok", "ops": []}
    assert parse_json('Voici :\n{"ops": [{"op": "add"}]}\nVoilà.')["ops"] == [{"op": "add"}]


def test_clean_ops_keeps_well_formed_operations_only():
    ops = clean_ops([
        {"op": "add", "section": "talk", "text": " Le rappeler le matin. ", "quote": "le matin", "strength": 7, "extra": 1},
        {"op": "delete", "id": "x"}, "nonsense", {"op": "reinforce", "id": "ins_0001", "quote": "", "strength": True},
    ])  # fmt: skip
    assert ops == [{"op": "add", "section": "talk", "text": " Le rappeler le matin. ", "quote": "le matin", "strength": 3}, {"op": "reinforce", "id": "ins_0001"}]
    assert clean_ops(None) == [] and clean_ops({"op": "add"}) == []


INPUT = {
    "company": "Gibiers de Sologne",
    "party": {"type": "client", "id": "cli_0001", "name": "Le Grand Veneur", "contact": "Laurent Desmarais", "role": "Chef"},
    "figures": "- CA 12 mois : 101 279 €",
    "levers": ["Conteste les hausses ligne par ligne."],
    "sections": [{"id": "talk", "label": "Comment lui parler"}, {"id": "irritants", "label": "Ce qui l'agace"}],
    "insights": [{"id": "ctx:ctx_0001:0", "section": "talk", "text": "Vouvoyer, « Chef ».", "origin": "context"}],
    "record": {"id": "rec_000001", "direction": "inbound", "purposeLabel": "prise de commande", "agent": "Agent vocal"},
    "turns": [{"speaker": "us", "text": "Bonjour Chef."}, {"speaker": "them", "text": "Rappelez-moi plutôt le matin."}],
    "actions": [{"tool": "order_confirm", "ok": True, "summary": "Commande validée pour jeudi."}, {"tool": "stock_price", "ok": True}],
}


def test_the_model_reads_the_fiche_with_its_ids_and_the_call_with_its_speakers():
    fiche, call = render_fiche(INPUT), render_call(INPUT)
    assert "[ctx:ctx_0001:0] Vouvoyer" in fiche and "## irritants — Ce qui l'agace\n(rien)" in fiche and "CA 12 mois" in fiche
    assert "NOUS : Bonjour Chef." in call and "EUX : Rappelez-moi plutôt le matin." in call
    assert "- Commande validée pour jeudi." in call and "stock_price" not in call
    system = fiche_analyst._system(fiche_analyst.CALL_SYSTEM, INPUT, "la transcription")
    assert "d'un client de Gibiers de Sologne" in system and "COPIÉ MOT POUR MOT depuis la transcription" in system and '"ops":[]' in system


async def test_a_finished_call_is_sent_to_the_erp_as_checked_operations(monkeypatch):
    erp = FakeErp({
        "/api/call-records/rec_000001": {"id": "rec_000001", "status": "ended", "partyType": "client", "partyId": "cli_0001", "turns": INPUT["turns"]},
        "/api/fiches/client/cli_0001": {"historyPassAt": "2026-11-24T05:00:00.000Z"},
        "/api/fiches/client/cli_0001/analysis-input": INPUT,
        "/api/fiches/client/cli_0001/apply": {"version": 3, "entry": {"added": [{}], "rejected": []}},
    })  # fmt: skip

    async def fake_ask(system, user):
        assert "EUX : Rappelez-moi plutôt le matin." in user
        return {"summary": "Laurent veut être rappelé le matin.", "mood": "neutral", "brief": "null", "ops": [
            {"op": "add", "section": "talk", "text": "Le rappeler le matin.", "quote": "Rappelez-moi plutôt le matin", "strength": 2}]}, "anthropic:test"  # fmt: skip

    monkeypatch.setattr(fiche_analyst, "ask", fake_ask)
    monkeypatch.setattr(fiche_analyst, "has_model", lambda: True)
    result = await analyse_record("rec_000001", erp)
    assert result["version"] == 3
    method, path, body = erp.calls[-1]
    assert (method, path) == ("POST", "/api/fiches/client/cli_0001/apply")
    assert body["recordId"] == "rec_000001" and body["source"] == "call" and body["model"] == "anthropic:test" and "brief" not in body
    assert body["ops"] == [{"op": "add", "section": "talk", "text": "Le rappeler le matin.", "quote": "Rappelez-moi plutôt le matin", "strength": 2}]


async def test_without_a_model_the_call_is_attached_to_the_fiche_and_nothing_is_invented(monkeypatch):
    erp = FakeErp({"/api/call-records/rec_000002": {"id": "rec_000002", "status": "ended", "partyType": "client", "partyId": "cli_0001", "turns": INPUT["turns"],
                                                    "actions": [{"tool": "order_confirm", "ok": True, "summary": "Commande validée pour jeudi."}]}})  # fmt: skip
    monkeypatch.setattr(fiche_analyst, "has_model", lambda: False)
    await analyse_record("rec_000002", erp)
    body = erp.calls[-1][2]
    assert body["ops"] == [] and body["engine"] == "none" and body["summary"] == "Commande validée pour jeudi."


async def test_nothing_to_learn_when_nobody_answered_or_the_caller_is_unknown():
    silent = FakeErp({"/api/call-records/r1": {"id": "r1", "status": "ended", "partyType": "client", "partyId": "cli_0001", "turns": [{"speaker": "us", "text": "Bonjour."}]}})
    assert "skipped" in await analyse_record("r1", silent) and len(silent.calls) == 1
    unknown = FakeErp({"/api/call-records/r2": {"id": "r2", "status": "ended", "turns": INPUT["turns"]}})
    assert "skipped" in await analyse_record("r2", unknown)
    broken = FakeErp({})
    assert "error" in await analyse_record("r3", broken)  # never raises: the voice session must not care


def test_describe_reads_who_the_call_is_with():
    conv = Conv()
    assert describe(conv) == {"direction": "inbound", "purpose": "other"}
    conv.intake = {"clientId": "cli_0013", "orderId": "ord_1", "brief": {"client": {"contact": "Monique Robin"}}}
    assert describe(conv) == {"partyType": "client", "partyId": "cli_0013", "contact": "Monique Robin", "direction": "inbound", "purpose": "order", "orderId": "ord_1"}
    conv.call = {"id": "call_0001", "kind": "supplier", "trigger": "forecast", "supplier": {"id": "sup_0004", "contact": "Stéphane"}}
    assert describe(conv)["partyType"] == "supplier" and describe(conv)["purpose"] == "forecast" and describe(conv)["direction"] == "outbound"


async def test_the_recorder_saves_each_turn_closes_the_call_and_starts_a_new_record_after(monkeypatch):
    posts, analysed = [], []

    class Erp:
        def __init__(self, *_):
            pass

        async def post(self, path, body=None):
            posts.append((path, body))
            return {"id": f"rec_{len([p for p in posts if p[0] == '/api/call-records' and p[1]['key'] != posts[0][1]['key']]) and 2 or 1}"}

    async def fake_analyse(record_id):
        analysed.append(record_id)

    monkeypatch.setattr(call_recorder, "ErpClient", Erp)
    monkeypatch.setattr(call_recorder, "analyse_record", fake_analyse)
    conv, rec = Conv(), CallRecorder()
    conv.intake = {"clientId": "cli_0013", "orderId": None, "brief": {"client": {"contact": "Monique Robin"}}}
    rec.said("us", "Gibiers de Sologne, bonjour Monique.")
    rec.said("them", "Bonjour, comme d'habitude pour jeudi.")
    rec.said("us", "Je regarde.")
    rec.did("order_add", True, {"summary": "3 lignes ajoutées"})
    rec.said("us", "C'est noté.")
    rec.save(conv)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    path, body = posts[0]
    assert path == "/api/call-records" and body["partyId"] == "cli_0013" and body["purpose"] == "order"
    assert [t["speaker"] for t in body["turns"]] == ["us", "them", "us"] and body["turns"][2]["text"] == "Je regarde. C'est noté."
    assert body["actions"] == [{"tool": "order_add", "ok": True, "summary": "3 lignes ajoutées"}] and not rec.closing

    rec.did("order_confirm", True, {"summary": "Commande validée"})
    assert rec.closing
    rec.end_after(conv, 0.01)
    rec.said("them", "Ah, et ajoutez deux faisans.")  # he speaks again: the call is not over
    await asyncio.sleep(0.05)
    assert not analysed and rec.key
    rec.end_now(conv)
    conv.intake = None  # the page already moved on: the record still belongs to the caller it was made with
    await asyncio.sleep(0.02)
    assert analysed == ["rec_1"] and rec.key is None and rec.turns == []
    assert posts[-1][0] == "/api/call-records/rec_1/finish" and posts[-2][1]["partyId"] == "cli_0013" and len(posts[-2][1]["turns"]) == 4

    rec.said("them", "Allô, vous êtes encore là ?")
    rec.save(conv)
    await asyncio.sleep(0.01)
    assert posts[-1][1]["key"] != body["key"] and posts[-1][1]["continues"] == "rec_1"


async def test_a_greeting_nobody_answered_is_not_a_call(monkeypatch):
    posts = []

    class Erp:
        def __init__(self, *_):
            pass

        async def post(self, path, body=None):
            posts.append(path)
            return {"id": "rec_1"}

    monkeypatch.setattr(call_recorder, "ErpClient", Erp)
    conv, rec = Conv(), CallRecorder()
    rec.said("us", "Gibiers de Sologne, bonjour.")  # the Voice page was opened, nobody spoke
    rec.save(conv)
    rec.end_now(conv)
    await asyncio.sleep(0.02)
    assert posts == [] and rec.key is None and rec.turns == []


def test_the_next_call_prompt_carries_what_was_learned():
    call = {
        "id": "call_1", "kind": "client", "opening": "Bonjour.",
        "client": {"id": "cli_0013", "name": "Domaine de Sologne", "contact": "Monique Robin", "register": "vous", "rules": [], "learned": ["La rappeler le matin avant 10 h."]},
        "order": {"number": "CMD-2026-004534", "deliveryDate": "2026-11-24"},
        "shortage": {"shortName": "pavé de cerf", "unit": "kg", "ordered": 20, "missing": 19.5}, "options": [],
    }  # fmt: skip
    prompt = build_call_prompt(call, "Gibiers de Sologne", "mardi 24 novembre 2026")
    assert "Appris lors de ses appels précédents" in prompt and "La rappeler le matin avant 10 h." in prompt
    del call["client"]["learned"]
    assert "Appris lors" not in build_call_prompt(call, "Gibiers de Sologne", "mardi 24 novembre 2026")
