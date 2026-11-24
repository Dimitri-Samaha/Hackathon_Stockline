"""
Records every voice call in the ERP, turn by turn, and hands it to the analyst when it is over.

One CallRecorder per conversation (voice_session.Conversation.recorder). The voice session only tells it what happened:

    recorder.said("us" | "them", text)      a sentence was said (nothing is written until the other party has spoken)
    recorder.did(tool, ok, summary)         the agent wrote something in the ERP
    recorder.save(conv)                     after a turn: upsert the record (POST /api/call-records, same key = same call)
    recorder.end_after(conv, seconds)       the call is probably over: close it unless a new turn comes before
    recorder.end_now(conv)                  the page starts another call

When a record is closed it is analysed in the background (services/fiche_analyst.py) and the fiche of the client or
supplier is updated. Nothing here is awaited by a turn: recording adds no latency, and a failure only prints a line.
A turn that comes after the record was closed opens a new record that continues the previous one.
"""

import asyncio
import traceback
import uuid

from app.config import settings
from app.tools import ErpClient
from app.tools.erp import enc

from .coach import Coach
from .fiche_analyst import analyse_record

# After one of these succeeded the conversation is as good as over: no need to wait the whole idle delay.
# (hand_over is not one of them: a request passed on to the salesperson often comes in the middle of a call.)
CLOSING_TOOLS = {"resolve_call", "record_supplier_answer", "call_outcome", "order_confirm"}
CLOSING_SECONDS = 20.0
_tasks: set[asyncio.Task] = set()  # background work outlives the WebSocket connection


def _spawn(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return task


def describe(conv) -> dict:
    """Who the call is with and why, from the session state (call brief or caller brief)."""
    call, intake = getattr(conv, "call", None), getattr(conv, "intake", None)
    if call:
        kind = "supplier" if call.get("kind") == "supplier" else "client"
        who = call.get(kind) or {}
        return {"partyType": kind, "partyId": who.get("id"), "contact": who.get("contact"), "direction": "outbound",
                "purpose": "forecast" if call.get("trigger") == "forecast" else "shortage", "callId": call.get("id")}  # fmt: skip
    if intake and intake.get("clientId"):
        who = (intake.get("brief") or {}).get("client") or {}
        return {"partyType": "client", "partyId": intake["clientId"], "contact": who.get("contact"), "direction": "inbound",
                "purpose": "order", "orderId": intake.get("orderId")}  # fmt: skip
    if intake and intake.get("supplierId"):  # a supplier phones
        who = (intake.get("brief") or {}).get("supplier") or {}
        return {"partyType": "supplier", "partyId": intake["supplierId"], "contact": who.get("contact"), "direction": "inbound", "purpose": "other"}
    return {"direction": "inbound", "purpose": "order" if intake is not None else "other"}


def person(conv) -> dict | None:
    """For the coach: who is on the line (the contact of the outbound call, or the caller recognised by his number or his
    name, not always the first contact of the fiche) and what this call is (its purpose and what the ERP prepared for
    it, as the agent has it), so the advice never fights the mission."""
    from app.agent.call_types import voice_call_for  # the kind of call knows what the agent may do in it

    call, intake = getattr(conv, "call", None), getattr(conv, "intake", None)
    who = (call.get("supplier" if call.get("kind") == "supplier" else "client") if call else None) or {}
    if not who and intake:
        brief = intake.get("brief") or {}
        who = brief.get("client") or brief.get("supplier") or {}
    vc = voice_call_for(call, intake)
    out = {"name": who.get("contact"), "role": who.get("role"), "speaks": who.get("speaks"), "call": vc.coach_context() if vc else None}
    return {k: v for k, v in out.items() if v} or None


class CallRecorder:
    def __init__(self) -> None:
        self.key: str | None = None  # the record being written (None: no call in progress)
        self.previous_id: str | None = None  # the record closed just before, if the conversation went on
        self.turns: list[dict] = []
        self.actions: list[dict] = []
        self.closing = False  # a closing tool succeeded: the call is about to end
        self._lock = asyncio.Lock()  # one write at a time, so the last save always wins
        self.coach = Coach()  # the live adviser listens to the same turns (services/coach.py)
        self._timer: asyncio.Task | None = None

    # ── what happened ──

    def said(self, speaker: str, text: str) -> None:
        text = (text or "").strip()
        if not text or not settings.fiche_auto:
            return
        if self.key is None:
            self.key = uuid.uuid4().hex
        self._cancel_timer()
        if self.turns and self.turns[-1]["speaker"] == speaker == "us":
            self.turns[-1]["text"] += " " + text  # filler + answer of the same turn
        else:
            self.turns.append({"speaker": speaker, "text": text})

    def did(self, tool: str, ok: bool, result=None) -> None:
        if self.key is None or not settings.fiche_auto:
            return
        summary = result.get("summary") if isinstance(result, dict) and isinstance(result.get("summary"), str) else None
        if not ok and isinstance(result, dict) and result.get("error"):
            summary = f"refusé par l'ERP : {result['error']}"
        self.actions.append({"tool": tool, "ok": ok, **({"summary": summary[:300]} if summary else {})})
        if ok and tool in CLOSING_TOOLS:
            self.closing = True

    def listen(self, conv) -> None:
        """A turn just ended and the session knows who the call is with: the coach reads the call so far against his fiche,
        while our answer is being said and he talks. Its advice is ready for our next answer."""
        if self.key:
            self.coach.listen(describe(conv), self.turns, person(conv))

    # ── writing ──

    async def _post(self, who: dict, actor_name: str | None, key: str, turns: list[dict], actions: list[dict], continues: str | None) -> str | None:
        body = {k: v for k, v in who.items() if v}
        body |= {"key": key, "turns": turns, "actions": actions, **({"continues": continues} if continues else {})}
        async with self._lock:
            try:
                return (await ErpClient("voice_agent", actor_name).post("/api/call-records", body)).get("id")
            except Exception as e:
                print(f"[record] appel non enregistré : {e}", flush=True)
                return None

    @property
    def heard(self) -> bool:
        """Did the other party say anything? A greeting nobody answered (the Voice page was just opened) is not a call."""
        return any(t["speaker"] == "them" for t in self.turns)

    def save(self, conv) -> None:
        """After a turn: write the call so far (in the background)."""
        if self.key and self.heard:
            _spawn(self._post(describe(conv), conv.actor_name, self.key, list(self.turns), list(self.actions), self.previous_id))

    def end_after(self, conv, seconds: float | None = None) -> None:
        """Close the record after `seconds` without a new turn (default: shorter once a closing tool succeeded)."""
        if not self.key:
            return
        self._cancel_timer()
        delay = seconds if seconds is not None else (CLOSING_SECONDS if self.closing else settings.fiche_idle_seconds)
        self._timer = _spawn(self._end_later(conv, delay))

    async def _end_later(self, conv, delay: float) -> None:
        await asyncio.sleep(delay)
        self._timer = None
        self.end_now(conv)  # its own task: a new turn may cancel the timer, never the closing itself

    def end_now(self, conv) -> None:
        """The call is over: close the record, then let the analyst update the fiche. A turn that comes after this
        opens a new record that continues this one."""
        self._cancel_timer()
        self.coach.end()
        if not self.key:
            return
        key, turns, actions, previous, heard = self.key, self.turns, self.actions, self.previous_id, self.heard
        self.key, self.turns, self.actions, self.closing = None, [], [], False
        if not heard:
            return  # nobody spoke: nothing was written, nothing to close
        # who the call was with is read NOW: the session may load another call before the write happens
        _spawn(self._end(describe(conv), conv.actor_name, key, turns, actions, previous))

    async def _end(self, who: dict, actor_name: str | None, key: str, turns: list[dict], actions: list[dict], previous: str | None) -> None:
        record_id = await self._post(who, actor_name, key, turns, actions, previous)
        if not record_id:
            return
        self.previous_id = record_id
        try:
            await ErpClient("voice_agent", actor_name).post(f"/api/call-records/{enc(record_id)}/finish")
            await analyse_record(record_id)
        except Exception:
            print(f"[record] clôture de l'appel {record_id} impossible :", flush=True)
            traceback.print_exc()

    def _cancel_timer(self) -> None:
        if self._timer and not self._timer.done():
            self._timer.cancel()
        self._timer = None
