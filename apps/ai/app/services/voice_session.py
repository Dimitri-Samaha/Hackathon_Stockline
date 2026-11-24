"""
WS /voice — push-to-talk voice sessions (messages: app/schemas/voice.py).

One turn:
    audio_start … binary frames … audio_end   (or a typed `text` message)
      → STT, live: each frame goes to the provider as it arrives (services/utterance.py);
        "transcript" final:false while the caller speaks, then "transcript" final:true soon after audio_end
      → agent (voice mode) streaming "agent_text" / "agent_tool"
      → each finished sentence goes to TTS right away (sentence by sentence = first audio sooner)
      → "agent_audio_start" {mime}, binary audio chunks…, "agent_audio_end"   (one audio segment per turn)
      → "agent_done" {text, timings}

Barge-in: a new audio_start / text while the agent is still busy cancels the running turn (asyncio
cancellation); what was heard and said so far stays in the history.

Three kinds of session, chosen by the "start" message:
    callId            outbound call of Le Régulateur: call brief, call prompt, call tools, the agent speaks first
    desk: true        inbound order desk (la prise de commande): the agent picks up, knows the caller (clientId from the
                      page, else recognised from his first sentence), short prompt + order tools (tools/intake.py)
    (neither)         the kit's general agent (all tools, company context) — also when VOICE_DESK=0 or with the mock model
"""

import asyncio
import json
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import aclosing, suppress
from dataclasses import dataclass, field

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import TypeAdapter, ValidationError

from app.agent import build_system_prompt, run_agent, sanitize_history
from app.agent.loop import ms_since
from app.agent.call_types import voice_call_for
from app.agent.prompts import get_meta
from app.agent.voice import HESITATE_AFTER, MAX_HESITATIONS, VoiceCall
from app.agent.spoken import speakable
from app.clients import LLMRequest, STTUpdate, TTSClient, get_llm_client, get_stt_client, get_tts_client
from app.clients.base import TagFilter, strip_tags
from app.clients.factory import get_call_llm_client
from app.config import settings
from app.schemas import (
    AgentAudioEndMessage,
    AgentAudioStartMessage,
    AgentDoneMessage,
    AgentTextMessage,
    AgentToolMessage,
    AudioEndMessage,
    AudioStartMessage,
    CallerMessage,
    ChatMessage,
    DoneEvent,
    ErrorEvent,
    ReadyMessage,
    ResetMessage,
    StartMessage,
    TextEvent,
    TextMessage,
    ToolCallEvent,
    ToolResultEvent,
    TranscriptMessage,
    TurnTimings,
    VoiceClientMessage,
    VoiceErrorMessage,
)
from app.schemas.base import WireModel
from app.schemas import MOCK_TTS_MIME
from app.tools import ErpClient, all_tools
from app.tools.intake import date_said
from app.tools.erp import enc

from .call_recorder import CallRecorder
from .utterance import Utterance
from .vocabulary import stt_hint

client_message = TypeAdapter(VoiceClientMessage)

# Every call, outbound or inbound, is a VoiceCall (agent/voice.py): ONE voice — the same speaking rules, the same
# conduct, the same waiting phrases — and a subclass per kind of call for its mission, its brief and its tools
# (agent/call_types.py). This session only asks the call object: what to say first, which tools, which waiting phrase.
OPEN_CALL_STATUSES = ("todo", "in_progress", "no_answer", "callback")

# Audio of the phrases said without the model (waiting phrases, « Allô ? »), synthesised once per voice and replayed:
# no TTS request at the moment they are needed, so the first sound of a tool turn does not wait for the provider.
AUDIO_CACHE: dict[tuple[str, str], tuple[str, bytes]] = {}  # (voice, text as said) → (mime, audio)


async def presynthesise(tts: TTSClient, voice: str | None, phrases: list[str]) -> None:
    """Fill AUDIO_CACHE, one phrase at a time (never more than one request beside the live turn). The first request also
    opens the connection to the TTS provider, so the first real sentence of the call does not pay for it."""
    for phrase in phrases:
        said = speakable(phrase)
        if not said or (voice or "", said) in AUDIO_CACHE:
            continue
        result = await tts.synthesize(said, voice)
        if result.mime == MOCK_TTS_MIME:
            return  # no real voice: nothing to keep
        async with aclosing(result.chunks) as chunks:  # type: ignore[type-var]
            AUDIO_CACHE[(voice or "", said)] = (result.mime, b"".join([c async for c in chunks]))


@dataclass
class Conversation:
    id: str
    actor_name: str | None = None
    history: list[ChatMessage] = field(default_factory=list)
    call_id: str | None = None  # outbound call (Le Régulateur): the brief below drives the prompt and the tools
    call: dict | None = None
    intake: dict | None = None  # inbound order call: {"clientId", "orderId", "brief"}, shared with tools/intake.py
    picked_client_id: str | None = None  # the caller chosen on the page (« Qui appelle ? »), kept across « Nouvelle session »
    desk: bool = False  # the session was opened as an inbound order call
    picked_number: str | None = None  # the calling number given by the page (caller ID), kept across « Nouvelle session »
    voice: str | None = None  # TTS voice of this session (the page's chooser); None = TTS_VOICE / the provider default
    fillers_said: list[str] = field(default_factory=list)  # waiting phrases already used in this call (never twice in a row)
    not_heard: int = 0  # turns in a row where nothing intelligible was heard
    hesitations: int = 0  # « Euh… » said by the session in this call while the model was thinking
    hesitated_last: bool = False  # …and whether the previous turn started with one (never two in a row)
    recorder: CallRecorder = field(default_factory=CallRecorder)  # every call is kept in the ERP, then read to update the fiche relation


# In memory: a reconnect with the same sessionId continues the conversation.
conversations: dict[str, Conversation] = {}


class VoiceConnection:
    """One WebSocket connection. Reads client messages; runs each turn as a background task."""

    def __init__(self, ws: WebSocket):
        self.ws = ws
        self.conversation: Conversation | None = None
        self.recording: Utterance | None = None  # while the key is down
        self.turn: asyncio.Task | None = None
        self.warm_up: asyncio.Task | None = None
        self.background: set[asyncio.Task] = set()  # fire-and-forget tasks (kept so they are not garbage-collected)
        self._send_lock = asyncio.Lock()

    # ── sending ──

    async def send(self, msg: WireModel) -> None:
        await self._send(text=msg.to_json())

    async def send_bytes(self, data: bytes) -> None:
        await self._send(bytes=data)

    async def _send(self, **message) -> None:
        async with self._send_lock:
            with suppress(WebSocketDisconnect, RuntimeError):  # the client is gone: nothing to do
                if message.get("text") is not None:
                    await self.ws.send_text(message["text"])
                else:
                    await self.ws.send_bytes(message["bytes"])

    # ── receiving ──

    async def serve(self) -> None:
        await self.ws.accept()
        try:
            while True:
                frame = await self.ws.receive()
                if frame["type"] == "websocket.disconnect":
                    break
                if frame.get("bytes") is not None:
                    if self.recording:
                        self.recording.feed(frame["bytes"])
                    continue
                await self.handle_text(frame.get("text") or "")
        except WebSocketDisconnect:
            pass
        finally:
            await self.interrupt()
            if self.conversation:  # the line dropped: the call is over, unless the page reconnects within a few seconds
                self.conversation.recorder.end_after(self.conversation, 5)

    async def handle_text(self, raw: str) -> None:
        try:
            msg = client_message.validate_python(json.loads(raw))
        except (json.JSONDecodeError, ValidationError):
            await self.send(VoiceErrorMessage(message="invalid JSON message"))
            return
        if not self.conversation and not isinstance(msg, StartMessage):
            await self.open()  # no "start" yet: open a fresh conversation

        match msg:
            case StartMessage(session_id=session_id, actor_name=actor_name, call_id=call_id, client_id=client_id, desk=desk,
                              caller_number=caller_number, voice=voice):  # fmt: skip
                await self.interrupt()
                await self.open(session_id, actor_name, call_id, client_id, bool(desk or client_id or caller_number), caller_number, voice)
            case AudioStartMessage(mime=mime, hint=hint):
                pressed = time.monotonic()  # taken before the barge-in: how long the key is held tells a tap from a sentence
                await self.interrupt()  # barge-in
                self.recording = Utterance(get_stt_client(), mime, self.call_hint(hint), on_partial=self.send_partial, started=pressed)
            case AudioEndMessage():
                if self.recording:
                    utterance, self.recording = self.recording, None
                    utterance.released = time.monotonic()
                    self.start_turn(utterance=utterance)
            case TextMessage(text=text):
                await self.interrupt()
                self.start_turn(text=text)
            case ResetMessage():
                await self.interrupt()
                self.conversation.recorder.end_now(self.conversation)  # « Nouvelle session »: the call that was running is over
                self.conversation.history = []
                call_id, self.conversation.call = self.conversation.call_id, None  # reload the brief, replay the opening
                self.conversation.intake = None  # a new inbound call: forget the order in progress and a caller recognised by voice
                if self.conversation.picked_number:  # the call came in from a number: replay it as it came (not as the call it resumed)
                    call_id = self.conversation.call_id = None
                await self.open(self.conversation.id, None, call_id, self.conversation.picked_client_id, self.conversation.desk,
                                self.conversation.picked_number, self.conversation.voice)  # fmt: skip

    async def send_partial(self, update: STTUpdate) -> None:
        await self.send(TranscriptMessage(text=update.text, final=False, stable=update.stable))

    def call_hint(self, hint: str | None) -> str | None:
        """Speech-to-text vocabulary for THIS call, most useful first: the names of the person on the line, what the call
        is about, the team, the words of the trade. The global company vocabulary is added after it (vocabulary.py)."""
        conv = self.conversation
        vc = voice_call_for(conv.call, conv.intake) if conv else None
        if not vc or get_stt_client().name == "mock":  # the mock STT returns its hint as the transcript
            return hint
        words = [" ".join(str(w).replace(",", " ").split()) for w in vc.vocabulary()]
        return ", ".join([*([hint] if hint else []), *dict.fromkeys(w for w in words if w)])

    async def open(self, session_id: str | None = None, actor_name: str | None = None, call_id: str | None = None,
                   client_id: str | None = None, desk: bool = False, caller_number: str | None = None,
                   voice: str | None = None) -> None:  # fmt: skip
        conv = conversations.get(session_id or "") or Conversation(id=session_id or str(uuid.uuid4()))
        if actor_name:
            conv.actor_name = actor_name
        conversations[conv.id] = self.conversation = conv
        if conv.recorder.key and (call_id != conv.call_id or (client_id or None) != conv.picked_client_id):
            conv.recorder.end_now(conv)  # the page moves on to another call: close the record of the previous one
        else:
            conv.recorder.end_after(conv)  # reconnected during a call: back to the normal idle delay
        conv.desk = desk
        conv.voice = voice or conv.voice
        # the mock model only knows the kit's general tools: without a real model the page keeps the general agent
        desk = desk and settings.order_desk and settings.llm.provider != "mock" and not call_id
        llm = get_call_llm_client() if (call_id or desk) else get_llm_client()
        await self.send(
            ReadyMessage(session_id=conv.id, stt=get_stt_client().name, tts=get_tts_client().name, llm=f"{llm.provider}:{llm.model}")
        )
        # Fetch the company vocabulary for the STT now, not when the caller first speaks.
        self.warm_up = self.warm_up or asyncio.create_task(stt_hint(get_stt_client().name, None))
        if call_id:
            await self.load_call(conv, call_id)
        elif desk:
            await self.load_caller(conv, client_id, caller_number)
        else:
            conv.intake = None
        if (conv.call or conv.intake is not None) and not conv.history:
            self.start_turn(opening=True)  # outbound call: the agent speaks first; inbound call: it picks up

    async def load_caller(self, conv: Conversation, client_id: str | None, number: str | None = None) -> None:
        """Inbound call: a real phone line knows the caller's number. The ERP says whose number it is (caller ID): a client's
        contact → his brief (rules, open orders, usual basket, delivery slots) and a greeting by his name; a supplier's →
        his brief, or the call of Le Régulateur we were trying to reach him for. Unknown number, or none: the caller is
        recognised when he says who he is."""
        if conv.intake is None:
            conv.intake = {"clientId": None, "orderId": None, "brief": None}
        same = (client_id, number) == (conv.picked_client_id, conv.picked_number) and (conv.intake.get("clientId") or conv.intake.get("supplierId") or conv.call)
        conv.picked_client_id, conv.picked_number = client_id, number
        if same or not (client_id or number):
            await self.send_caller(conv)  # reconnected during the same call, or nobody announced
            return
        erp, who = ErpClient("voice_agent", conv.actor_name), {}
        try:
            if number and not client_id:
                who = await erp.get("/api/intake/identify", {"phone": number})
                client_id = who.get("clientId")
            if who.get("supplierId"):
                brief = await erp.get(f"/api/intake/suppliers/{enc(who['supplierId'])}", {"contact": who.get("contact"), "number": who.get("phone")})
                if brief.get("openCallId"):  # he phones back: resume the call we were trying to make
                    await self.load_call(conv, brief["openCallId"], callback=brief)
                if conv.call:  # the page shows who phones back (the session itself runs on the call's brief)
                    sup = brief.get("supplier") or {}
                    await self.send(CallerMessage(supplier_id=who["supplierId"], name=sup.get("name") or "", contact=sup.get("contact"), number=brief.get("callerNumber")))
                if not conv.call:
                    conv.intake = {"supplierId": who["supplierId"], "clientId": None, "orderId": None, "brief": brief, "identifiedBy": "number"}
                conv.history = []
            elif client_id:
                brief = await erp.get(f"/api/intake/clients/{enc(client_id)}", {"contact": who.get("contact"), "number": who.get("phone")})
                conv.intake = {"clientId": client_id, "orderId": brief.get("workingOrderId"), "brief": brief,
                               "identifiedBy": "number" if who else "page"}  # fmt: skip
                conv.history = []
        except Exception as e:
            await self.send(VoiceErrorMessage(message=f"Appelant {client_id or number} introuvable : {e}"))
            return
        await self.send_caller(conv)

    async def send_caller(self, conv: Conversation) -> None:
        """Tell the page who the agent is talking to and which order the call writes to (it shows the brief and the order)."""
        desk = conv.intake or {}
        brief = desk.get("brief") or {}
        who = brief.get("client") or brief.get("supplier") or {}
        if desk.get("clientId") or desk.get("supplierId"):
            await self.send(CallerMessage(
                client_id=desk.get("clientId"), supplier_id=desk.get("supplierId"), name=who.get("name") or desk.get("clientId") or "",
                contact=who.get("contact"), number=brief.get("callerNumber"), order_id=desk.get("orderId"),
            ))  # fmt: skip

    async def recognise(self, conv: Conversation, heard: str) -> None:
        """Before the model runs: who is calling, from what he just said (« c'est Monique du Domaine de Sologne »).
        Deterministic code in the ERP, a few milliseconds: the model's first answer already has the caller's brief."""
        with suppress(Exception):
            erp = ErpClient("voice_agent", conv.actor_name)
            # everything he said so far counts: « c'est le Cheval Blanc » … « celui d'Amboise »
            conv.intake["heard"] = f"{conv.intake.get('heard', '')} {heard}"[-400:]
            found = await erp.get("/api/intake/identify", {"q": conv.intake["heard"]})
            if found.get("clientId") and conv.intake is not None:
                brief = await erp.get(f"/api/intake/clients/{enc(found['clientId'])}", {"contact": found.get("contact")})
                conv.intake.update({"clientId": found["clientId"], "orderId": brief.get("workingOrderId"), "brief": brief, "identifiedBy": "voice"})
                await self.send_caller(conv)

    async def load_call(self, conv: Conversation, call_id: str, callback: dict | None = None) -> None:
        """Outbound call: fetch its brief from the ERP (who, why, the only options to offer, the opening sentence).
        callback = the other party phones back before we reached him: same call, same brief, but the agent picks up."""
        if conv.call_id == call_id and conv.call:
            return  # reconnect during the same call: keep going
        try:
            call = await ErpClient("voice_agent", conv.actor_name).get(f"/api/calls/{enc(call_id)}")
        except Exception as e:
            await self.send(VoiceErrorMessage(message=f"Appel {call_id} introuvable : {e}"))
            return
        if call.get("status") not in OPEN_CALL_STATUSES:
            await self.send(VoiceErrorMessage(message=f"L'appel {call_id} est déjà « {call.get('status')} » : choisissez-en un autre dans la file, ou relancez « make demo »."))
            return
        if callback:
            first = ((callback.get("supplier") or callback.get("client") or {}).get("contact") or "").split(" ")[0]
            company = (await get_meta()).get("company") or ""
            ask = re.sub(r"^.*?[Jj]e (?:vous |t')appelle pour", "Vous tombez bien, je cherchais à vous joindre pour", call.get("opening") or "", count=1)
            call = {**call, "callback": True, "opening": f"{company}, bonjour{' ' + first if first else ''}. {ask}".strip()}
        conv.call_id, conv.call, conv.history = call_id, call, []

    def mark_voice(self, conv: Conversation) -> None:
        """Before a prompt is built: tell the call whether its voice acts audio tags (« [chuckles] »: the prompt only allows
        them then) and what the live coach said so far (it becomes a part of the agent's brief)."""
        state = conv.call if conv.call else conv.intake
        if state is not None:
            state["ttsTags"] = bool(get_tts_client().performs_tags(conv.voice))
            state["coachTips"] = conv.recorder.coach.briefing()  # what the live coach said so far goes in the agent's brief

    async def prepare_call(self, conv: Conversation) -> None:
        """While the opening sentence plays, whatever the call: mark an outbound call in progress, send the model a tiny
        request (connection open, prompt in the provider's cache when the other party speaks), and synthesise once the
        phrases this call says without the model."""
        self.mark_voice(conv)
        vc: VoiceCall | None = voice_call_for(conv.call, conv.intake)
        if not vc:
            return
        if vc.direction == "outbound" and conv.call:
            with suppress(Exception):
                await ErpClient("voice_agent", conv.actor_name).post(f"/api/calls/{enc(conv.call['id'])}/outcome", {"status": "in_progress"})
        with suppress(Exception):
            system = await build_system_prompt("voice", conv.actor_name, call=conv.call, intake=conv.intake)
            request = LLMRequest(
                system=system,
                messages=[*conv.history, ChatMessage(role="user", content="Allô ?")],
                tools=[t.info for t in vc.tools()],
                max_tokens=16,
            )
            async for _ in get_call_llm_client().stream(request):
                pass
        with suppress(Exception):
            await presynthesise(get_tts_client(), conv.voice or settings.tts.voice or None, vc.all_fillers())

    async def run_opening(self, conv: Conversation) -> None:
        """First turn of an outbound call: no model call, the brief's opening sentence goes straight to the TTS.
        Same for an inbound order call: the agent picks up with the greeting prepared in the caller brief."""
        vc = voice_call_for(conv.call, conv.intake)
        if not vc:
            return
        opening = vc.opening((await get_meta()).get("company") or "Bonjour")
        label, first = vc.label(), vc.first_line
        conv.fillers_said, conv.not_heard, conv.hesitations, conv.hesitated_last = [], 0, 0, False
        speaker = Speaker(get_tts_client(), self.send, self.send_bytes, conv.voice)
        try:
            await self.send(TranscriptMessage(text=label, final=True))  # opens the turn on the caller track
            await self.send(AgentTextMessage(delta=opening))
            conv.history = [
                ChatMessage(role="user", content=first),
                ChatMessage(role="assistant", content=opening),
            ]
            conv.recorder.said("us", opening)
            conv.recorder.listen(conv)  # the coach prepares the first answer while the greeting is being said
            conv.recorder.save(conv)
            task = asyncio.create_task(self.prepare_call(conv))
            self.background.add(task)
            task.add_done_callback(self.background.discard)
            speaker.push(opening + " ")
            await speaker.finish()
            # No timings on purpose: this is not an answer to the caller, it must not flatter the latency average.
            await self.send(AgentDoneMessage(text=opening, timings=TurnTimings()))
        except asyncio.CancelledError:
            await speaker.stop()
            raise

    async def say_not_heard(self, conv: Conversation, timings: TurnTimings, t0: float) -> None:
        """Nothing intelligible was heard. On a call the agent says so like a person on the phone (« Allô ? Je vous entends
        mal. »), with a different phrase each time; outside a call the page gets the kit's message."""
        vc = voice_call_for(conv.call, conv.intake)
        if not vc:
            await self.send(VoiceErrorMessage(message="Rien entendu — réessayez."))
            return
        phrase = vc.not_heard(conv.not_heard)
        conv.not_heard += 1
        speaker = Speaker(get_tts_client(), self.send, self.send_bytes, conv.voice)
        try:
            await self.send(TranscriptMessage(text="(inaudible)", final=True))
            await self.send(AgentTextMessage(delta=phrase))
            conv.history = trim([*conv.history, ChatMessage(role="user", content="(inaudible)"), ChatMessage(role="assistant", content=phrase)])
            speaker.push(phrase + " ")
            await speaker.finish()
            if speaker.first_byte_at:
                timings.total_ms = int((speaker.first_byte_at - t0) * 1000 + 0.5)
            await self.send(AgentDoneMessage(text=phrase, timings=timings))
        except asyncio.CancelledError:
            await speaker.stop()
            raise

    def start_turn(self, **turn_input) -> None:
        self.turn = asyncio.create_task(self.run_turn(self.conversation, **turn_input))

    async def interrupt(self) -> None:
        """Barge-in: drop a recording in progress, stop the running turn and wait until it has cleaned up."""
        if self.recording:
            self.recording.cancel()
            self.recording = None
        if self.turn and not self.turn.done():
            self.turn.cancel()
            with suppress(asyncio.CancelledError):
                await self.turn
        self.turn = None

    # ── one turn ──

    async def run_turn(
        self,
        conv: Conversation,
        text: str | None = None,
        utterance: Utterance | None = None,  # spoken: already being transcribed since audio_start
        opening: bool = False,  # outbound call: say the brief's opening sentence instead of answering
    ) -> None:
        if opening:
            await self.run_opening(conv)
            return
        t0 = time.perf_counter()  # end of caller speech
        timings = TurnTimings()
        heard, spoken = "", ""
        step_text = ""  # what the model said since the last tool result (not yet in `working`)
        working: list[ChatMessage] | None = None
        committed = False
        speaker: Speaker | None = None
        waiting: asyncio.Task | None = None  # says « Euh… » if the model has written nothing after HESITATE_AFTER seconds
        hesitated = ""
        try:
            # 1. Speech → text: with a streaming STT only the last words are left to finalize
            if utterance is not None:
                if utterance.tap():
                    # The key was only tapped, to cut the agent: nothing was said, so nothing is transcribed and nobody
                    # answers. These two messages close the turn on the page.
                    await self.send(TranscriptMessage(text="", final=True))
                    await self.send(AgentDoneMessage(text="", timings=TurnTimings()))
                    return
                try:
                    text = await utterance.text()
                except Exception as e:
                    # The live stream and the retry on the whole recording both failed (provider down or slow, unusable
                    # audio). On a call the agent says so like someone on a bad line and the caller repeats; outside a
                    # call the page shows the error, as before.
                    print(f"[ai] STT failed ({type(e).__name__}: {e})", flush=True)
                    if not voice_call_for(conv.call, conv.intake):
                        raise
                    text = ""
                timings.stt_ms = ms_since(t0)  # end of speech → final transcript
            heard = (text or "").strip()
            if not heard:
                await self.say_not_heard(conv, timings, t0)
                return
            conv.not_heard = 0
            await self.send(TranscriptMessage(text=heard, final=True))
            conv.recorder.said("them", heard)

            # 2. Agent, on a working copy of the history (committed at the end)
            # the live coach's advice from the previous turn, if any, rides along with what the caller says (services/coach.py)
            working = [*conv.history, ChatMessage(role="user", content=conv.recorder.coach.whisper(heard))]
            speaker = Speaker(get_tts_client(), self.send, self.send_bytes, conv.voice)
            llm_start = time.perf_counter()
            brief = conv.call  # outbound call: short prompt, few tools bound to the call, optionally a faster model
            desk = conv.intake if not brief else None  # inbound order call: caller brief, order tools, same fast model
            if desk is not None and not desk.get("clientId") and not desk.get("supplierId"):
                await self.recognise(conv, heard)
            if desk is not None:  # « pour demain », « jeudi » → a date, in code (kept for the rest of the call)
                desk["saidDate"] = date_said(heard, (await get_meta()).get("today") or "") or desk.get("saidDate")
            self.mark_voice(conv)
            vc = voice_call_for(conv.call, conv.intake)  # the kind of call decides the prompt, the tools and the waiting phrases
            shown = TagFilter()  # the page shows what is said, not the stage directions
            llm = get_call_llm_client() if vc else get_llm_client()
            tools = vc.tools() if vc else all_tools()

            async def hesitate() -> None:
                """The model thinks before it answers (seconds, on a hard turn): say what a person says meanwhile."""
                nonlocal spoken, hesitated
                await asyncio.sleep(HESITATE_AFTER)
                if spoken.strip() or conv.hesitated_last or conv.hesitations >= MAX_HESITATIONS:
                    return
                conv.hesitations += 1
                hesitated = vc.hesitation(conv.fillers_said)
                conv.fillers_said.append(hesitated)
                timings.hesitated = True
                spoken += f"{hesitated} "
                speaker.push(f"{hesitated} ")
                await self.send(AgentTextMessage(delta=f"{hesitated} "))

            def answering() -> None:
                if waiting and not waiting.done():
                    waiting.cancel()

            async def say_filler(tool_name: str) -> None:
                """The model is about to write to the ERP before saying anything: fill the silence, once per turn."""
                nonlocal spoken
                answering()
                if not vc or spoken.replace(hesitated, "", 1).strip():  # after « Euh… » the waiting phrase still goes out
                    return
                filler = vc.filler(tool_name, conv.fillers_said)  # never the one just used in this call
                conv.fillers_said.append(filler)
                spoken += f"{filler} "
                speaker.push(f"{filler} ")
                await self.send(AgentTextMessage(delta=f"{filler} "))

            extra = {"call": brief, "on_tool_start": say_filler} if brief else {"intake": desk, "on_tool_start": say_filler} if desk is not None else {}
            waiting = asyncio.create_task(hesitate()) if vc else None
            async for ev in run_agent(working, llm=llm, tools=tools, mode="voice", actor_name=conv.actor_name, **extra):
                match ev:
                    case TextEvent(delta=delta):
                        answering()
                        if timings.llm_first_token_ms is None:
                            timings.llm_first_token_ms = ms_since(llm_start)
                        spoken += delta
                        step_text += delta
                        if visible := shown.feed(delta):
                            await self.send(AgentTextMessage(delta=visible))
                        speaker.push(delta)
                    case ToolCallEvent(call=call):
                        await self.send(AgentToolMessage(name=call.name, args=call.arguments))
                        if vc:
                            await say_filler(call.name)  # providers without LLMToolStart: the filler goes out here
                    case ToolResultEvent(name=name, ok=ok, ms=ms):
                        step_text = ""
                        conv.recorder.did(name, ok, ev.result)
                        await self.send(AgentToolMessage(name=name, ok=ok, ms=ms))
                        if desk is not None:
                            await self.send_caller(conv)  # the caller was just identified, or the call's order now exists
                    case ErrorEvent(message=message):
                        await self.send(VoiceErrorMessage(message=message))
                    case DoneEvent(usage=usage) if usage:
                        timings.llm_input_tokens, timings.llm_output_tokens = usage.input_tokens, usage.output_tokens
                        timings.llm_cached_tokens = usage.cache_read_input_tokens
            answering()
            conv.hesitated_last = bool(hesitated)
            timings.llm_total_ms = ms_since(llm_start)
            if visible := shown.flush():
                await self.send(AgentTextMessage(delta=visible))
            conv.history = trim(working)
            committed = True
            conv.recorder.said("us", strip_tags(spoken.replace(hesitated, "", 1)))  # the record keeps what was answered
            # The coach reads the turn now, while the answer is being said and the caller talks: its advice, drawn from his
            # fiche, is ready for the NEXT answer (never awaited: no latency added).
            conv.recorder.listen(conv)
            conv.recorder.save(conv)  # in the background: the call record in the ERP is one turn behind at most
            conv.recorder.end_after(conv)  # no new turn for a while = the call is over, the analyst updates the fiche

            # 3. Speak the last sentence and wait until all the audio is sent
            await speaker.finish()
            timings.tts_first_byte_ms = speaker.tts_first_byte_ms
            if speaker.first_byte_at:
                timings.total_ms = int((speaker.first_byte_at - t0) * 1000 + 0.5)
            await self.send(AgentDoneMessage(text=strip_tags(spoken), timings=timings))

        except asyncio.CancelledError:
            # Interrupted: keep what was heard, the tool rounds already done (an order the agent created must stay
            # known) and what the agent had started to say. Not when the turn was already committed (barge-in during
            # the last sentence's audio): that would duplicate it. trim() closes a tool call cut mid-run.
            if heard and not committed:
                kept = working if working is not None else [*conv.history, ChatMessage(role="user", content=heard)]
                last = kept[-1]
                # Only what was actually SAID stays in the history: a sentence generated but never spoken (cut before its
                # audio left) must not be taken as told, or the agent would skip it when the caller lets it speak again.
                # (On a call. The kit's general agent keeps what it had started to write, as before.)
                said = step_text.strip()
                if voice_call_for(conv.call, conv.intake):
                    said = " ".join(x.strip() for x in (speaker.said if speaker else []) if x.strip() and x.strip() in step_text)
                if said and not (last.role == "assistant" and last.tool_calls):
                    kept = [*kept, ChatMessage(role="assistant", content=f"{said} …")]
                conv.history = trim(kept)
                if spoken.strip():
                    conv.recorder.said("us", f"{strip_tags(spoken)} …")  # cut off by the caller
                conv.recorder.listen(conv)
                conv.recorder.save(conv)
            if speaker:
                await speaker.stop()
            raise
        except Exception as e:
            await self.send(VoiceErrorMessage(message=str(e) or type(e).__name__))
        finally:
            if waiting and not waiting.done():
                waiting.cancel()
            if utterance:
                utterance.cancel()  # interrupted while transcribing: close the provider stream


class Speaker:
    """Buffers the streamed text, cuts it into sentences and speaks them in order, as one audio segment."""

    # a sentence ends with . ! ? … followed by a space ("18.50" is not a boundary)
    SENTENCE = re.compile(r"^([\s\S]*?[.!?…])\s+")

    def __init__(self, tts: TTSClient, send: Callable[[WireModel], Awaitable], send_bytes: Callable[[bytes], Awaitable],
                 voice: str | None = None):  # fmt: skip
        self.tts, self.send, self.send_bytes = tts, send, send_bytes
        self.voice = voice or settings.tts.voice or None
        self.tags = bool(tts.performs_tags(self.voice))  # an expressive voice acts « [chuckles] »; any other would read it aloud
        self.said: list[str] = []  # the sentences whose audio started going out, in order
        self.previous = ""  # what was said just before, given to the TTS so the next sentence keeps the same intonation
        self.buffer = ""
        self.sentences: asyncio.Queue[str | None] = asyncio.Queue()
        self.worker: asyncio.Task | None = None  # speaks the queued sentences one after the other
        self.started = False
        self.first_byte_at: float | None = None
        self.tts_first_byte_ms: int | None = None

    def push(self, delta: str) -> None:
        self.buffer += delta
        while m := self.SENTENCE.match(self.buffer):
            self.speak(m[1])
            self.buffer = self.buffer[m.end() :]

    def speak(self, sentence: str) -> None:
        if not sentence.strip():
            return
        if self.worker is None:
            self.worker = asyncio.create_task(self._speak_queued())
        self.sentences.put_nowait(sentence)

    async def finish(self) -> None:
        """Speak what is left in the buffer, wait for all the audio, close the segment."""
        self.speak(self.buffer)
        self.buffer = ""
        if self.worker:
            self.sentences.put_nowait(None)
            await self.worker
        if self.started:
            await self.send(AgentAudioEndMessage())

    async def stop(self) -> None:
        """Interrupted: drop the queued sentences, close the segment if audio was sent."""
        if self.worker:
            self.worker.cancel()
            with suppress(asyncio.CancelledError):
                await self.worker
        if self.started:
            await self.send(AgentAudioEndMessage())

    async def _speak_queued(self) -> None:
        while (sentence := await self.sentences.get()) is not None:
            tts_start = time.perf_counter()
            try:
                said = speakable(sentence)  # digits, units, prices, times → words (agent/spoken.py)
                if not self.tags:
                    said = strip_tags(said)
                if not said:
                    continue
                if cached := AUDIO_CACHE.get((self.voice or "", said)):  # a waiting phrase: its audio is ready, no request
                    mime, chunks_now = cached[0], [cached[1]]
                    stream = None
                else:
                    context = {"previous_text": self.previous} if self.previous and getattr(self.tts, "takes_context", False) else {}
                    result = await self.tts.synthesize(said, self.voice, **context)
                    mime, chunks_now, stream = result.mime, [], result.chunks
                first = True

                async def out(chunk: bytes) -> None:
                    nonlocal first
                    if not self.started:
                        self.started = True
                        await self.send(AgentAudioStartMessage(mime=mime))
                        self.first_byte_at = time.perf_counter()
                        self.tts_first_byte_ms = ms_since(tts_start)
                    if first:
                        first = False
                        self.said.append(sentence)
                    await self.send_bytes(chunk)

                for chunk in chunks_now:
                    await out(chunk)
                if stream is not None:
                    # aclosing: on barge-in (cancellation) the provider's HTTP stream is closed right away
                    async with aclosing(stream) as chunks:  # type: ignore[type-var]
                        async for chunk in chunks:
                            await out(chunk)
                self.previous = said
            except Exception as e:
                await self.send(VoiceErrorMessage(message=f"TTS : {e}"))


def trim(history: list[ChatMessage], max_messages: int = 40) -> list[ChatMessage]:
    """Keep the last ~40 messages, starting on a user message (never split a tool call from its result)."""
    history = sanitize_history(history)  # no dangling tool call (cancelled mid-tool), no orphan result
    if len(history) <= max_messages:
        return history
    start = next((i for i, m in enumerate(history) if i >= len(history) - max_messages and m.role == "user"), -1)
    return history[start:] if start > 0 else history

