"""Outbound calls (Le Régulateur): spoken French, the call prompt, the call tools, the opening turn, the filler."""

import asyncio
import json

import httpx
import pytest

from app.agent.call_prompt import build_call_prompt
from app.agent.spoken import number_words, speakable
from app.clients import LLMText, LLMToolCall, LLMToolStart
from app.clients.mock_speech import MockTTS
from app.schemas import ChatMessage, ToolCall
from app.services import voice_session
from app.tools import TOOLS, ErpClient, ToolContext, all_tools, call_tools

CLIENT_CALL = {
    "id": "call_0003", "kind": "client", "status": "todo", "productId": "prd_0018", "score": 3,
    "client": {"id": "cli_0013", "name": "Domaine de Sologne", "contact": "Monique Robin", "role": "Chef exécutif", "register": "vous",
               "rules": ["no_substitution", "quote_bon_number"], "tags": ["hotellerie"], "avoid": ["Une facture sans numéro de bon"],
               "howToTalk": ["Passer par l'économat."], "salesRep": "Claire Brossier", "contacts": []},
    "order": {"id": "ord_014999", "number": "CMD-2026-004534", "lineId": "lin_1", "status": "prepared", "deliveryDate": "2026-11-24",
              "totalHt": 1688.16, "unitPrice": 29.86, "routeName": "Tournée Sologne", "truckLeaves": "07:00", "eta": "07:31",
              "truckLeft": False, "otherLines": ["Selle de chevreuil avec os"]},
    "shortage": {"productId": "prd_0018", "name": "Pavé de cerf (noix) sous vide", "shortName": "pavé de cerf sous vide", "unit": "kg",
                 "origin": "Écosse / Pologne", "ordered": 20, "prepared": 0.41, "missing": 19.5, "allocated": 19.5,
                 "nextArrival": {"qty": 50, "date": "2026-11-25", "supplierName": "Venaisons d'Europe Import"}},
    "options": [
        {"code": "backorder", "qty": 19.5, "date": "2026-11-25", "label": "19,5 kg de pavé de cerf sous vide livrés demain mercredi"},
        {"code": "remove", "label": "on ne livre pas le pavé de cerf sous vide cette fois, la ligne est déduite de la facture"},
    ],
    "allocationReason": "Priorité 2 sur 5.",
    "opening": "Bonjour, c'est Gibiers de Sologne. Je vous appelle pour votre livraison de ce matin : il nous manque 19,5 kg de pavé de cerf sous vide.",
}  # fmt: skip


@pytest.mark.parametrize("n, words", [
    (0, "zéro"), (16, "seize"), (17, "dix-sept"), (21, "vingt et un"), (70, "soixante-dix"), (71, "soixante et onze"),
    (80, "quatre-vingts"), (81, "quatre-vingt-un"), (91, "quatre-vingt-onze"), (100, "cent"), (200, "deux cents"),
    (534, "cinq cent trente-quatre"), (1000, "mille"), (1250, "mille deux cent cinquante"), (80000, "quatre-vingt mille"),
])  # fmt: skip
def test_number_words(n, words):
    assert number_words(n) == words


@pytest.mark.parametrize("text, said", [
    ("il nous manque 19,5 kg de pavé", "il nous manque dix-neuf kilos et demi de pavé"),
    ("21 kg à 34 € le kg", "vingt et un kilos à trente-quatre euros le kilo"),
    ("30 kg de plus à 25,50 €/kg", "trente kilos de plus à vingt-cinq euros cinquante le kilo"),
    ("0,5 kg puis 1 kg puis 1,5 kg", "cinq cents grammes puis un kilo puis un kilo et demi"),
    ("départ à 07:00, avant 5 h demain", "départ à sept heures, avant cinq heures demain"),
    ("la commande CMD-2026-004565 du client cli_0013", "la commande cinq cent soixante-cinq du client"),
    ("jeudi 26 novembre", "jeudi vingt-six novembre"),
])  # fmt: skip
def test_speakable(text, said):
    assert speakable(text) == said


def test_call_tools_are_separate_from_the_general_ones():
    general = {t.name for t in all_tools()}
    assert not general & {"resolve_call", "record_supplier_answer", "call_outcome"}
    assert [t.name for t in call_tools("client")][:2] == ["resolve_call", "call_outcome"]
    assert [t.name for t in call_tools("supplier")][:2] == ["record_supplier_answer", "call_outcome"]
    assert len(call_tools("client")) <= 7  # a short list keeps the model fast


def test_call_prompt_is_short_and_holds_the_brief():
    prompt = build_call_prompt(CLIENT_CALL, "Gibiers de Sologne", "mardi 24 novembre 2026")
    assert len(prompt) < 9000  # ≈ 2 000 tokens, against ≈ 27 000 for the general prompt
    for needle in ("Monique Robin", "refuse toute substitution", "numéro de bon", "optionCode=backorder", "quantité maximum 19,5",
                   "non renseignée (ne rien inventer)", "Vouvoie", "Claire Brossier", "se terminant par 534"):  # fmt: skip
        assert needle in prompt
    assert "CMD-2026-004534" not in prompt and "substitute" not in prompt  # nothing the agent must not say or offer


async def test_call_tools_post_to_the_call_of_the_session():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, json.loads(request.content or b"{}")))
        return httpx.Response(200, json={"call": {"status": "done", "outcome": {"summary": "reliquat de 19,5 kg", "backorderNumber": "CMD-2026-004565"}}, "status": "callback"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        ctx = ToolContext(erp=ErpClient("voice_agent", base_url="http://erp", http=http), actor="voice_agent", call_id="call_0003")
        out = await TOOLS["resolve_call"].run({"optionCode": "backorder", "note": "bon 4471"}, ctx)
        assert out == {"done": True, "summary": "reliquat de 19,5 kg", "backorderNumber": "565"}
        await TOOLS["call_outcome"].run({"status": "callback"}, ctx)
        with pytest.raises(ValueError):  # no call in progress: the tool refuses
            await TOOLS["resolve_call"].run({"optionCode": "remove"}, ToolContext(erp=ctx.erp, actor="voice_agent"))
    assert seen[0] == ("POST", "/api/calls/call_0003/resolve", {"optionCode": "backorder", "note": "bon 4471"})
    assert seen[1][1] == "/api/calls/call_0003/outcome"


async def test_side_requests_use_one_composite_tool_each():
    """« Et rajoute-moi deux kilos de filet de sanglier » : one tool call finds the product, checks stock and price, adds the line."""
    seen = []
    products = {"prd_0014": {"id": "prd_0014", "name": "Filet de sanglier paré", "unit": "kg", "origin": "Sologne", "available": 40}}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        seen.append((request.method, path))
        if path == "/api/calls/call_0003":
            return httpx.Response(200, json={"client": {"id": "cli_0013"}, "order": {"id": "ord_1", "status": "confirmed"}})
        if path == "/api/search":
            q = request.url.params["q"]
            hits = [{"type": "product", "id": "prd_0014", "label": "Filet de sanglier paré"}]
            if "faisan" in q:
                hits = [{"type": "product", "id": "prd_0001", "label": "Faisan coq en plumes"}, {"type": "product", "id": "prd_0003", "label": "Faisan prêt à cuire"}]
            return httpx.Response(200, json=hits)
        if path.startswith("/api/products/"):
            return httpx.Response(200, json=products[path.rsplit("/", 1)[1]])
        if path == "/api/prices/resolve":
            return httpx.Response(200, json={"price": 34.0})
        assert path == "/api/orders/ord_1/lines" and json.loads(request.content) == {"productId": "prd_0014", "qty": 2}
        return httpx.Response(200, json={"totalHt": 650.0, "lines": [{"productId": "prd_0014", "unitPrice": 34.0}], "warnings": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        ctx = ToolContext(erp=ErpClient("voice_agent", base_url="http://erp", http=http), actor="voice_agent", call_id="call_0003")
        out = await TOOLS["add_to_order"].run({"product": "filet de sanglier", "qty": 2}, ctx)
        assert out == {"added": True, "name": "Filet de sanglier paré", "qty": 2, "unit": "kg", "unitPrice": 34.0, "orderTotalHt": 650.0}
        out = await TOOLS["check_product"].run({"product": "sanglier"}, ctx)
        assert out == {"found": True, "productId": "prd_0014", "name": "Filet de sanglier paré", "unit": "kg", "origin": "Sologne", "available": 40, "priceForThisClient": 34.0}  # fmt: skip
        out = await TOOLS["add_to_order"].run({"product": "faisan", "qty": 6}, ctx)  # two products match: the client chooses
        assert out["added"] is False and [c["productId"] for c in out["choices"]] == ["prd_0001", "prd_0003"]
        out = await TOOLS["add_to_order"].run({"product": "prd_0014", "qty": 60}, ctx)  # more than the stock: nothing written
        assert out["added"] is False and "stock" in out["reason"]
    assert [m for m, path in seen if path.endswith("/lines")] == ["POST"]  # one write only


class FakeWS:
    def __init__(self):
        self.sent = []

    async def send_text(self, text):
        self.sent.append(json.loads(text))

    async def send_bytes(self, data):
        pass


class ScriptedLLM:
    provider, model = "scripted", "scripted"

    def __init__(self, steps):
        self.steps, self.requests = list(steps), []

    async def stream(self, request):
        self.requests.append(request)
        for ev in self.steps.pop(0) if self.steps else [LLMText("Au revoir.")]:
            yield ev


@pytest.fixture
def session(monkeypatch):
    llm = ScriptedLLM([
        [LLMToolCall(ToolCall(id="t1", name="resolve_call", arguments={"optionCode": "backorder"}))],
        [LLMText("C'est noté : 19,5 kg livrés demain mercredi. Bonne journée.")],
    ])  # fmt: skip

    async def fake_resolve(arguments, ctx):
        assert ctx.call_id == "call_0003"
        return {"done": True, "summary": "reliquat de 19,5 kg livré demain mercredi"}

    async def prompt(mode, actor_name=None, call=None):
        return build_call_prompt(call, "Gibiers de Sologne", "mardi 24 novembre 2026")

    async def no_prepare(self, conv):
        return None

    monkeypatch.setattr(voice_session, "get_call_llm_client", lambda: llm)
    monkeypatch.setattr(voice_session, "get_tts_client", lambda: MockTTS())
    monkeypatch.setattr(voice_session.VoiceConnection, "prepare_call", no_prepare)
    monkeypatch.setattr(TOOLS["resolve_call"], "run", fake_resolve)
    monkeypatch.setattr("app.agent.loop.build_system_prompt", prompt)
    conn = voice_session.VoiceConnection(FakeWS())
    conv = voice_session.Conversation(id="t", call_id="call_0003", call=CLIENT_CALL)
    return conn, conv, llm


async def test_outbound_call_opening_then_resolution(session):
    conn, conv, llm = session
    await conn.run_turn(conv, opening=True)
    await asyncio.sleep(0)
    sent = conn.ws.sent
    assert sent[0]["type"] == "transcript" and "Monique Robin" in sent[0]["text"]
    assert sent[1] == {"type": "agent_text", "delta": CLIENT_CALL["opening"]}
    assert sent[-1]["type"] == "agent_done" and sent[-1]["timings"] == {}  # the opening does not count as an answer
    assert [m.role for m in conv.history] == ["user", "assistant"] and not llm.requests  # no model call to open

    conn.ws.sent.clear()
    await conn.run_turn(conv, text="D'accord pour demain.")
    texts = "".join(m["delta"] for m in conn.ws.sent if m["type"] == "agent_text")
    assert texts.startswith("Très bien, je note. ")  # the filler, said before the ERP write
    assert "19,5 kg livrés demain" in texts
    request = llm.requests[0]
    assert "Fiche d'appel — CLIENT" in request.system and len(request.system) < 9000
    assert [t.name for t in request.tools][:2] == ["resolve_call", "call_outcome"]
    assert [m.role for m in conv.history] == ["user", "assistant", "user", "assistant", "tool", "assistant"]


async def test_filler_is_said_when_the_tool_call_starts_and_only_once(session):
    """Anthropic tells when a tool_use block opens (LLMToolStart): the waiting phrase goes out then, not after the arguments."""
    conn, conv, llm = session
    llm.steps[0] = [LLMToolStart("resolve_call"), *llm.steps[0]]
    await conn.run_turn(conv, opening=True)
    conn.ws.sent.clear()
    await conn.run_turn(conv, text="D'accord pour demain.")
    kinds = [m["type"] for m in conn.ws.sent]
    texts = "".join(m["delta"] for m in conn.ws.sent if m["type"] == "agent_text")
    assert texts.count("Très bien, je note.") == 1 and texts.startswith("Très bien, je note. ")
    assert kinds.index("agent_text") < kinds.index("agent_tool")  # the caller hears something before the ERP is written


def test_early_supplier_call_from_the_forecast_gets_its_own_framing():
    """La prévision adds supplier calls with trigger "forecast" to the same queue: same brief shape, nothing is short yet."""
    call = {
        "id": "call_0010", "kind": "supplier", "trigger": "forecast", "productId": "prd_0038",
        "supplier": {"id": "sup_0002", "name": "Les Jardins et Bois de Sologne", "contact": "Fabrice Deschamps"},
        "shortage": {"productId": "prd_0038", "name": "Cèpe de Sologne frais", "shortName": "cèpe de Sologne frais", "unit": "kg", "demand": 14, "gap": 12},
        "forecast": {"firstShortDate": "2026-11-27", "orderBy": "2026-11-25"},
        "asks": {"extraQty": 12, "neededBy": "2026-11-27", "usualPrice": 28.0, "maxPrice": 30.8},
        "opening": "Bonjour Fabrice, c'est Gibiers de Sologne. Je vous appelle en avance : …",
    }  # fmt: skip
    prompt = build_call_prompt(call, "Gibiers de Sologne", "mardi 24 novembre 2026")
    assert "commander en avance" in prompt and "régler une rupture" not in prompt
    assert "il nous en faudra 14 kg le 2026-11-27" in prompt and "Prix maximum que tu peux accepter : 30,8 €" in prompt
