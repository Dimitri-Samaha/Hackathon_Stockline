"""Call records: every call is kept, turn by turn, whoever made it.

    the voice agent   the AI service upserts the record after each turn (POST /api/call-records, same `key`), then closes it
    a salesperson     the call is imported afterwards (POST /api/call-records/import): a transcript from the phone system,
                      or the notes he typed, one « Nous : … » / « Lui : … » line per turn

A record is raw material: services/fiches.py reads it to update the fiche of the client or supplier it is about, and every
insight learned from it points back to the sentence that was said. Not part of the data pack: a reset empties the table.
"""

from __future__ import annotations

import re

from app import crud
from app.core.activity import Ctx, log_event, now
from app.core.db import Doc, transactional
from app.core.errors import bad_request
from app.core.utils import compact, normalize
from app.services.client_events import ACTOR_AUTHOR
from app.services.fiche_store import PARTY_TYPES

PURPOSE_LABEL = {"order": "prise de commande", "shortage": "rupture", "forecast": "commande en avance", "sales": "appel commercial", "other": "appel"}
_US = {"nous", "moi", "commercial", "commerciale", "vendeur", "acheteur", "agent", "adv", "standard"}
_THEM = {"lui", "elle", "client", "cliente", "fournisseur", "contact", "interlocuteur", "chef"}


def party_doc(party_type: str | None, party_id: str | None) -> Doc | None:
    if not party_type or not party_id:
        return None
    if party_type not in PARTY_TYPES:
        raise bad_request("invalid_party", f"partyType inconnu : {party_type} (client | supplier)")
    return (crud.clients if party_type == "client" else crud.suppliers).require(party_id)


def record_summary(r: Doc) -> Doc:
    """A record without its turns (lists, the fiche's « derniers appels »)."""
    return compact({
        **{k: r.get(k) for k in ("id", "partyType", "partyId", "partyName", "direction", "agent", "byAgent", "contact", "purpose", "callId",
                                 "orderId", "startedAt", "endedAt", "status", "analysis")},
        "purposeLabel": PURPOSE_LABEL.get(r.get("purpose") or "other", "appel"),
        "turnCount": len(r.get("turns") or []),
        "actionCount": len(r.get("actions") or []),
    })  # fmt: skip


def list_records(party_type: str | None = None, party_id: str | None = None, limit: int = 20, status: str | None = None) -> list[Doc]:
    statuses = {s.strip() for s in status.split(",")} if status else None
    rows = [r for r in crud.call_records.rows.values() if (not party_type or r.get("partyType") == party_type)
            and (not party_id or r.get("partyId") == party_id) and (not statuses or r.get("status") in statuses)]  # fmt: skip
    rows.sort(key=lambda r: (r.get("startedAt") or "", r["id"]), reverse=True)
    return [record_summary(r) for r in rows[:limit]]


def get_record(id: str) -> Doc:
    r = crud.call_records.require(id)
    return {**r, "purposeLabel": PURPOSE_LABEL.get(r.get("purpose") or "other", "appel")}


def _stamp(items: list[Doc], before: list[Doc]) -> list[Doc]:
    """Keep the time already given to a turn; a new one is stamped now (the ERP's business clock)."""
    at = now()
    return [compact({**it, "at": it.get("at") or (before[n].get("at") if n < len(before) else None) or at}) for n, it in enumerate(items)]


@transactional
def upsert(ctx: Ctx, input: Doc) -> Doc:
    """Create or update the record of a call in progress. Same `key` = same call. No activity event: it is called after
    every turn; the call shows up in the activity feed once, when it is closed."""
    party = party_doc(input.get("partyType"), input.get("partyId"))
    cur = next((r for r in crud.call_records.rows.values() if r.get("key") == input["key"]), None)
    turns = [t for t in input.get("turns") or [] if (t.get("text") or "").strip()]
    rec = compact({
        **(cur or {"id": crud.call_records.next_id("rec_"), "key": input["key"], "startedAt": now(), "status": "live"}),
        "partyType": input.get("partyType") if party else (cur or {}).get("partyType"),
        "partyId": input.get("partyId") if party else (cur or {}).get("partyId"),
        "partyName": party["name"] if party else (cur or {}).get("partyName"),
        "direction": input.get("direction") or (cur or {}).get("direction") or "inbound",
        "agent": input.get("agent") or (cur or {}).get("agent") or ctx.actor_name or ACTOR_AUTHOR[ctx.actor],
        "byAgent": ctx.actor == "voice_agent",
        "contact": input.get("contact") or (cur or {}).get("contact"),
        "purpose": input.get("purpose") or (cur or {}).get("purpose") or "other",
        "callId": input.get("callId") or (cur or {}).get("callId"),
        "orderId": input.get("orderId") or (cur or {}).get("orderId"),
        "continues": input.get("continues") or (cur or {}).get("continues"),
        "turns": _stamp(turns, (cur or {}).get("turns") or []),
        "actions": _stamp(input.get("actions") or [], (cur or {}).get("actions") or []),
    })  # fmt: skip
    crud.call_records.put(rec)
    return record_summary(rec)


@transactional
def finish(ctx: Ctx, id: str) -> Doc:
    """The call is over: the record is closed and announced once in the activity feed."""
    rec = crud.call_records.require(id)
    if rec["status"] != "live":
        return get_record(id)
    rec = {**rec, "status": "ended", "endedAt": now()}
    crud.call_records.put(rec)
    if rec.get("partyId"):
        way = "sortant" if rec["direction"] == "outbound" else "entrant"
        log_event(ctx, "call.recorded", rec["partyType"], rec["partyId"],
                  f"Appel {way} enregistré avec {rec['partyName']} ({len(rec['turns'])} prises de parole, {rec['agent']})")  # fmt: skip
    return get_record(id)


def parse_transcript(text: str, us_names: list[str], them_names: list[str]) -> list[Doc]:
    """« Nous : … » / « Lui : … » lines (or a first name) → turns. A text with no speaker label is kept as one note:
    the salesperson's own account of the call, which is still evidence."""
    us = _US | {normalize(n).split(" ")[0] for n in us_names if n}
    them = _THEM | {normalize(n).split(" ")[0] for n in them_names if n}
    turns: list[Doc] = []
    for raw in text.splitlines():
        line = raw.strip(" \t-•")
        if not line:
            continue
        m = re.match(r"^([^:]{1,40}?)\s*:\s*(.+)$", line)
        label = normalize(m[1]).split(" ")[0] if m else ""
        speaker = "us" if label in us else "them" if label in them else None
        if m and speaker:
            turns.append({"speaker": speaker, "text": m[2].strip()})
        elif turns:
            turns[-1]["text"] += " " + line
        else:
            turns.append({"speaker": "note", "text": line})
    if turns and all(t["speaker"] == "note" for t in turns):
        return [{"speaker": "note", "text": " ".join(t["text"] for t in turns)}]
    return turns


@transactional
def import_call(ctx: Ctx, input: Doc) -> Doc:
    """A call made by a person: stored like an agent call, already closed, ready to be analysed."""
    party = party_doc(input["partyType"], input["partyId"])
    assert party is not None
    agent = input.get("agent") or ctx.actor_name or ACTOR_AUTHOR[ctx.actor]
    contact = input.get("contact") or ((party.get("contacts") or [{}])[0].get("name"))
    turns = input.get("turns") or parse_transcript(input.get("text") or "", [agent, party.get("salesRep") or ""], [c.get("name", "") for c in party.get("contacts") or []] + [contact or ""])
    turns = [t for t in turns if (t.get("text") or "").strip()]
    if not turns:
        raise bad_request("empty_call", "Rien à enregistrer : collez la transcription ou vos notes d'appel")
    at = f"{input['at']}T09:00:00.000Z" if input.get("at") else now()
    id = crud.call_records.next_id("rec_")
    rec = compact({
        "id": id, "key": f"import:{id}", "startedAt": at, "endedAt": at, "status": "ended",
        "partyType": input["partyType"], "partyId": input["partyId"], "partyName": party["name"],
        "direction": input.get("direction") or "outbound", "agent": agent, "byAgent": False, "contact": contact,
        "purpose": input.get("purpose") or "sales", "turns": [{**t, "at": at} for t in turns], "actions": [],
    })  # fmt: skip
    crud.call_records.put(rec)
    way = "sortant" if rec["direction"] == "outbound" else "entrant"
    log_event(ctx, "call.recorded", rec["partyType"], rec["partyId"], f"Appel {way} de {agent} avec {party['name']} enregistré ({len(turns)} prises de parole)")
    return get_record(rec["id"])
