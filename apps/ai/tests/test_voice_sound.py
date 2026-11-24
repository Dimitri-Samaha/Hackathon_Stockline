"""How the agent sounds: the expressive voice model and its route, audio tags, the voice spec the Voice page sends, and the
fallbacks that keep the line from going silent (no network: the HTTP layer is recorded)."""

import json

import httpx
import pytest

from app.agent.call_types import voice_call_for
from app.agent.spoken import speakable
from app.clients.base import TagFilter, strip_tags
from app.clients.elevenlabs import FAST_MODEL, PREMADE_VOICE, ElevenLabsTTS, _works, parse_voice


def recorder(handler):
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return httpx.AsyncClient(transport=httpx.MockTransport(handle)), seen


@pytest.fixture(autouse=True)
def forget_fallbacks():
    _works.clear()
    yield
    _works.clear()


def test_a_voice_carries_its_model_and_settings():
    assert parse_voice("abc|model=eleven_v4_turbo|stability=0.4|effect=phone") == ("abc", {"model": "eleven_v4_turbo", "stability": "0.4", "effect": "phone"})
    assert parse_voice("abc") == ("abc", {}) and parse_voice(None) == (None, {}) and parse_voice("|model=x") == (None, {"model": "x"})
    tts = ElevenLabsTTS("xi", "eleven_v4_turbo", "house")
    assert tts.resolve(None) == ("house", "eleven_v4_turbo", {})
    assert tts.resolve("other|model=eleven_flash_v2_5")[:2] == ("other", "eleven_flash_v2_5")
    assert tts.performs_tags() and not tts.performs_tags("house|model=eleven_flash_v2_5")


def test_the_expressive_model_goes_through_the_dialogue_route_and_keeps_the_tags(monkeypatch):
    for name in ("TTS_STABILITY", "TTS_SIMILARITY", "TTS_STYLE", "TTS_SPEED", "TTS_EFFECT"):
        monkeypatch.delenv(name, raising=False)
    tts = ElevenLabsTTS("xi", "eleven_v4_turbo", "house")
    url, body = tts.build_request("[chuckles] Ah ça, je vous le fais pas dire.", "house", "eleven_v4_turbo", {"stability": "0.4", "effect": "phone"}, "x" * 300)
    assert url.endswith("/v1/text-to-dialogue/stream?output_format=mp3_44100_128")
    assert body == {"inputs": [{"text": "[chuckles] Ah ça, je vous le fais pas dire.", "voice_id": "house"}], "model_id": "eleven_v4_turbo",
                    "language_code": "fr", "previous_text": "x" * 100, "settings": {"stability": 0.4}, "audio_effects": {"filter_preset_id": "phone"}}  # fmt: skip
    # the fast model would say « chuckles » aloud: it never gets the tag, and it keeps its own route and settings
    url, body = tts.build_request("[chuckles] Ah ça.", "house", FAST_MODEL, {"speed": "1.1"}, "[sighs] Bon.")
    assert url.endswith("/v1/text-to-speech/house/stream?output_format=mp3_44100_128")
    assert body == {"text": "Ah ça.", "model_id": FAST_MODEL, "language_code": "fr", "previous_text": "Bon.", "voice_settings": {"speed": 1.1}}


async def test_a_refused_model_or_voice_never_leaves_the_line_silent():
    def answer(request: httpx.Request) -> httpx.Response:
        if "text-to-dialogue" in request.url.path:
            return httpx.Response(403, text="model not available on this plan")
        return httpx.Response(404, text="voice_not_found") if "/house/" in request.url.path else httpx.Response(200, content=b"mp3")

    http, seen = recorder(answer)
    tts = ElevenLabsTTS("xi", "eleven_v4_turbo", "house", http=http)
    result = await tts.synthesize("Bonjour.")
    assert b"".join([c async for c in result.chunks]) == b"mp3"
    assert [r.url.path for r in seen] == ["/v1/text-to-dialogue/stream", "/v1/text-to-speech/house/stream", f"/v1/text-to-speech/{PREMADE_VOICE}/stream"]
    assert tts.last == (FAST_MODEL, PREMADE_VOICE)
    await tts.synthesize("Encore.")  # the working pair is remembered: one request, not three
    assert len(seen) == 4 and json.loads(seen[3].content)["model_id"] == FAST_MODEL

    http, seen = recorder(lambda _: httpx.Response(429, text="quota"))
    with pytest.raises(Exception, match="429"):  # a quota is not fixed by another voice: no pointless retries
        await ElevenLabsTTS("xi", "eleven_v4_turbo", "house", http=http).synthesize("x")
    assert len(seen) == 1


def test_tags_are_spoken_by_a_voice_that_acts_them_and_never_shown():
    assert strip_tags("[chuckles] Ah ça, je vous le fais pas dire. [sighs] Bon.") == "Ah ça, je vous le fais pas dire. Bon."
    assert speakable("[chuckles] Ah ça, 6 faisans.") == "[chuckles] Ah ça, six faisans."  # the numbers are still put in words
    shown = TagFilter()
    pieces = [shown.feed(d) for d in ("Ah ", "[chu", "ckles] ça, ", "6 kg [", "x")]
    assert "".join(pieces) + shown.flush() == "Ah ça, 6 kg [x"  # a tag cut in two is removed; a lone bracket is kept


def test_the_prompt_only_allows_tags_when_the_voice_can_act_them():
    desk = {"clientId": None, "orderId": None, "brief": None}
    assert "[chuckles]" not in voice_call_for(intake=desk).system_prompt("Gibiers de Sologne", "mardi", catalogue=[])
    assert "[chuckles]" in voice_call_for(intake={**desk, "ttsTags": True}).system_prompt("Gibiers de Sologne", "mardi", catalogue=[])
    spoken = voice_call_for(intake=desk).speaking()
    assert "le « ne » tombe" in spoken and "« on » plutôt que « nous »" in spoken  # spoken French, for every kind of call


async def test_during_a_call_the_model_answers_without_thinking_first():
    """Measured on a first turn: 900 output tokens for 90 spoken, 4,5 s of silence. A call is real time."""
    from app.clients import LLMRequest
    from app.clients.anthropic import AnthropicLLM
    from app.schemas import ChatMessage

    request = LLMRequest(system="s", messages=[ChatMessage(role="user", content="Allô ?")])
    assert "thinking" not in AnthropicLLM("claude-sonnet-5-5", "k").build_body(request)  # the general agent keeps the model's default
    assert AnthropicLLM("claude-haiku-5-5", "k", thinking="disabled").build_body(request)["thinking"] == {"type": "disabled"}

    def answer(request: httpx.Request) -> httpx.Response:  # a model that cannot turn thinking off
        if "thinking" in json.loads(request.content):
            return httpx.Response(400, text='{"error":{"message":"\\"thinking.type.disabled\\" is not supported for this model."}}')
        return httpx.Response(200, text='event: message_stop\ndata: {"type":"message_stop"}\n\n', headers={"content-type": "text/event-stream"})

    http, seen = recorder(answer)
    llm = AnthropicLLM("claude-opus-5-5", "k", http=http, thinking="disabled")
    _ = [ev async for ev in llm.stream(request)]
    assert len(seen) == 2 and llm.thinking is None  # refused once, then the model's default for the rest of the service's life
    _ = [ev async for ev in llm.stream(request)]
    assert len(seen) == 3


class _SlowLLM:
    """A model that thinks `delay` seconds before its first word."""

    provider, model = "scripted", "scripted"

    def __init__(self, delay: float, events):
        self.delay, self.events = delay, events

    async def stream(self, request):
        import asyncio

        await asyncio.sleep(self.delay)
        for ev in self.events:
            yield ev


async def _one_turn(monkeypatch, llm):
    from app.clients import LLMText  # noqa: F401
    from app.clients.mock_speech import MockTTS
    from app.services import voice_session
    from tests.test_regulateur_calls import CLIENT_CALL, FakeWS

    async def prompt(mode, actor_name=None, call=None, intake=None):
        return "s"

    monkeypatch.setattr(voice_session, "get_call_llm_client", lambda: llm)
    monkeypatch.setattr(voice_session, "get_tts_client", lambda: MockTTS())
    monkeypatch.setattr(voice_session, "HESITATE_AFTER", 0.05)
    monkeypatch.setattr("app.agent.loop.build_system_prompt", prompt)
    conn = voice_session.VoiceConnection(FakeWS())
    conv = voice_session.Conversation(id="t", call_id="call_0003", call=dict(CLIENT_CALL))
    await conn.run_turn(conv, text="Qu'est-ce que vous me proposez ?")
    texts = [m["delta"] for m in conn.ws.sent if m["type"] == "agent_text"]
    done = next(m for m in conn.ws.sent if m["type"] == "agent_done")
    return conv, texts, done


async def test_a_model_that_thinks_is_covered_by_what_a_person_says_while_thinking(monkeypatch):
    from app.clients import LLMText

    conv, texts, done = await _one_turn(monkeypatch, _SlowLLM(0.2, [LLMText("Je peux vous livrer demain.")]))
    assert texts[0] == "Euh… " and "".join(texts) == "Euh… Je peux vous livrer demain."
    assert done["timings"].get("hesitated") is True
    assert conv.history[-1].content == "Je peux vous livrer demain."  # the model never reads its own « euh » back
    assert conv.recorder.turns[-1]["text"] == "Je peux vous livrer demain."  # nor does the call record


async def test_a_quick_answer_gets_no_hesitation(monkeypatch):
    from app.clients import LLMText

    _conv, texts, done = await _one_turn(monkeypatch, _SlowLLM(0.0, [LLMText("Je peux vous livrer demain.")]))
    assert "".join(texts) == "Je peux vous livrer demain." and "hesitated" not in done["timings"]


async def test_after_a_hesitation_the_waiting_phrase_of_a_tool_is_still_said(monkeypatch):
    from app.clients import LLMText, LLMToolCall, LLMToolStart
    from app.schemas import ToolCall
    from app.tools import TOOLS

    async def fake_resolve(arguments, ctx):
        return {"done": True, "summary": "reliquat livré demain"}

    monkeypatch.setattr(TOOLS["resolve_call"], "run", fake_resolve)

    class Two(_SlowLLM):
        def __init__(self):
            self.calls = 0

        async def stream(self, request):
            import asyncio

            self.calls += 1
            if self.calls == 1:
                await asyncio.sleep(0.2)
                yield LLMToolStart("resolve_call")
                yield LLMToolCall(ToolCall(id="t1", name="resolve_call", arguments={"optionCode": "backorder"}))
            else:
                yield LLMText("Voilà, c'est fait.")

    _conv, texts, _done = await _one_turn(monkeypatch, Two())
    assert "".join(texts) == "Euh… Très bien. Voilà, c'est fait."


async def test_hesitations_are_rare_or_they_become_a_tic(monkeypatch):
    from app.clients import LLMText
    from app.clients.mock_speech import MockTTS
    from app.services import voice_session
    from tests.test_regulateur_calls import CLIENT_CALL, FakeWS

    async def prompt(mode, actor_name=None, call=None, intake=None):
        return "s"

    class Slow(_SlowLLM):
        async def stream(self, request):
            import asyncio

            await asyncio.sleep(0.15)
            yield LLMText("D'accord.")

    monkeypatch.setattr(voice_session, "get_call_llm_client", lambda: Slow(0, []))
    monkeypatch.setattr(voice_session, "get_tts_client", lambda: MockTTS())
    monkeypatch.setattr(voice_session, "HESITATE_AFTER", 0.05)
    monkeypatch.setattr("app.agent.loop.build_system_prompt", prompt)
    conn = voice_session.VoiceConnection(FakeWS())
    conv = voice_session.Conversation(id="t", call_id="call_0003", call=dict(CLIENT_CALL))
    firsts = []
    for _ in range(6):  # the model is slow at every turn
        conn.ws.sent.clear()
        await conn.run_turn(conv, text="Et donc ?")
        firsts.append(next(m["delta"] for m in conn.ws.sent if m["type"] == "agent_text"))
    assert firsts == ["Euh… ", "D'accord.", "Hmm… ", "D'accord.", "D'accord.", "D'accord."]  # never twice in a row, twice per call at most
