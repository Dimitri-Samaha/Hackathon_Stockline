"""One voice for every call (agent/voice.py + agent/call_types.py): whatever the call — a shortage, a forecast, an order,
a supplier on the line — the agent speaks and behaves by the same rules; only the mission, the brief and the tools change.
Offline (no ERP, no model)."""

from app.agent.call_types import ForecastSupplierCall, OrderDeskCall, ShortageClientCall, SupplierCall, SupplierLineCall, voice_call_for
from app.agent.voice import CONDUCT, FILLERS, SPEAKING, VoiceCall

CLIENT_CALL = {
    "id": "call_0003", "kind": "client", "status": "todo", "productId": "prd_0018",
    "client": {"id": "cli_0029", "name": "L'Auberge du Lac de Nançay", "contact": "Paul Martin", "role": "Chef", "register": "tu",
               "rules": ["accepts_equivalent"], "tags": [], "avoid": [], "howToTalk": [], "salesRep": "Damien Leroux", "contacts": []},
    "order": {"id": "ord_1", "number": "CMD-2026-004534", "lineId": "lin_1", "status": "prepared", "deliveryDate": "2026-11-24",
              "totalHt": 688.16, "unitPrice": 29.86, "routeName": "Tournée Sologne", "truckLeaves": "07:00", "eta": "07:31",
              "truckLeft": False, "otherLines": []},
    "shortage": {"productId": "prd_0018", "name": "Pavé de cerf (noix) sous vide", "shortName": "pavé de cerf sous vide", "unit": "kg",
                 "origin": "Écosse / Pologne", "ordered": 20, "prepared": 0.41, "missing": 19.5, "allocated": 19.5},
    "options": [{"code": "substitute", "productId": "prd_0020", "productName": "pavé de sanglier", "qty": 19.5, "label": "du pavé de sanglier à la place"},
                {"code": "remove", "label": "on ne livre pas le pavé de cerf cette fois"}],
    "opening": "Bonjour, c'est Gibiers de Sologne.",
}  # fmt: skip
SUPPLIER_CALL = {
    "id": "call_0010", "kind": "supplier", "productId": "prd_0018",
    "supplier": {"id": "sup_0004", "name": "Venaisons d'Europe Import", "contact": "Stéphane Kowalski"},
    "shortage": {"productId": "prd_0018", "name": "Pavé de cerf (noix) sous vide", "shortName": "pavé de cerf sous vide", "unit": "kg", "demand": 97, "gap": 47},
    "forecast": {"firstShortDate": "2026-11-27", "orderBy": "2026-11-25"},
    "asks": {"extraQty": 47, "neededBy": "2026-11-25", "usualPrice": 24.18, "maxPrice": 26.6},
    "opening": "Bonjour Stéphane, c'est Gibiers de Sologne.",
}  # fmt: skip
DESK = {"clientId": "cli_1", "orderId": None, "brief": {
    "client": {"id": "cli_1", "name": "Auberge du Lac", "contact": "Paul Martin", "register": "vous", "rules": [], "contacts": []},
    "account": {"canOrder": True}, "delivery": {"default": "2026-11-25", "defaultLabel": "demain", "minimumHt": 120.0, "slots": []},
    "orders": [], "usual": [], "opening": "Gibiers de Sologne, bonjour Paul.", "callerNumber": "06 00 00 00 01"}}  # fmt: skip
SUPPLIER_LINE = {"supplierId": "sup_9", "clientId": None, "brief": {
    "supplier": {"id": "sup_9", "name": "Conserverie Solognote", "contact": "Annick Thibault", "contacts": []},
    "buyer": "Gilbert Rousseau", "purchaseOrders": [], "opening": "Gibiers de Sologne, bonjour Annick."}}  # fmt: skip

CALLS = [
    voice_call_for(call=CLIENT_CALL), voice_call_for(call=SUPPLIER_CALL), voice_call_for(call={**SUPPLIER_CALL, "trigger": "forecast"}),
    voice_call_for(intake=DESK), voice_call_for(intake=SUPPLIER_LINE), voice_call_for(intake={"clientId": None, "orderId": None, "brief": None}),
]  # fmt: skip


def test_the_kind_of_call_picks_the_class():
    kinds = [type(c) for c in CALLS]
    assert kinds == [ShortageClientCall, SupplierCall, ForecastSupplierCall, OrderDeskCall, SupplierLineCall, OrderDeskCall]
    assert all(isinstance(c, VoiceCall) for c in CALLS)
    assert voice_call_for(None, None) is None  # the general assistant of the kit is not a phone call


def test_every_call_speaks_with_the_same_voice():
    first_rule = SPEAKING.splitlines()[1]
    conduct = CONDUCT.format(company="Gibiers de Sologne")
    for c in CALLS:
        prompt = c.system_prompt("Gibiers de Sologne", "mardi 24 novembre 2026", catalogue=[])
        assert first_rule in prompt, type(c).__name__
        assert conduct in prompt, type(c).__name__
        assert "assistant vocal de Gibiers de Sologne" in prompt  # the honest answer to « c'est un robot ? », in every call
        assert prompt.index(first_rule) < prompt.index(conduct) < prompt.index(c.mission.splitlines()[0])


def test_what_changes_is_the_mission_and_the_tools():
    tools = [{t.name for t in c.tools()} for c in CALLS]
    assert tools[0] == {"resolve_call", "call_outcome", "check_product", "add_to_order"}
    assert tools[1] == tools[2] == {"record_supplier_answer", "call_outcome"}
    assert "identify_caller" not in tools[3] and "order_add" in tools[3]  # the caller is known by his number
    assert tools[4] == {"take_message"}
    assert "identify_caller" in tools[5]  # unknown number: the agent may have to ask
    assert len({c.mission for c in CALLS[:2] + CALLS[3:5]}) == 4


def test_register_and_first_sentence_come_from_the_person():
    tu, vous = CALLS[0], CALLS[3]
    assert "TUTOIEMENT" in tu.system_prompt("G", "mardi") and "TUTOIEMENT" not in vous.system_prompt("G", "mardi", catalogue=[])
    assert vous.opening("Gibiers de Sologne") == "Gibiers de Sologne, bonjour Paul."
    assert CALLS[5].opening("Gibiers de Sologne") == "Gibiers de Sologne, bonjour."
    assert "t'entends" in tu.not_heard(0) and "vous" in vous.not_heard(0)
    # the example phrases too: written with « vous », the model repeated them word for word to someone it says « tu » to
    assert "Il te faut autre chose ?" in tu.speaking() and "je vous mets" not in tu.speaking() and "vous refusez" not in tu.speaking()
    assert "Il vous faut autre chose ?" in vous.speaking() and "{ex_" not in vous.speaking() + tu.speaking()


def test_waiting_phrases_vary_within_a_call():
    c = CALLS[3]
    said: list[str] = []
    for _ in range(4):
        said.append(c.filler("order_add", said))
    assert said[0] != said[1] and said[1] != said[2]  # never the same formula twice in a row
    assert all(len(v) >= 2 for name, v in FILLERS.items() if name)
    assert set(FILLERS["order_add"]) <= set(c.all_fillers())  # all of them are pre-synthesised for the call


def test_speech_to_text_gets_the_words_of_the_call_first():
    words = CALLS[1].vocabulary()
    assert "Stéphane Kowalski" in words[:4] and "pavé de cerf sous vide" in words
    assert "prêt à cuire" in words and "Claire Brossier" in words
