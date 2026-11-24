"""/api/fiches and /api/call-records — the fiche relation of each client and supplier, and the calls it is built from.

    GET    /api/fiches/{partyType}/{partyId}                  the fiche: figures, levers, what was learned, last calls, change log
    GET    /api/fiches/{partyType}/{partyId}/brief            a few lines to know before picking up (prompt-sized)
    GET    /api/fiches/{partyType}/{partyId}/coach-input      the whole fiche as text, for the live coach
    GET    /api/fiches/{partyType}/{partyId}/analysis-input   what the analyst model reads (?recordId= one call, else the history)
    POST   /api/fiches/{partyType}/{partyId}/apply            the analyst's operations: checked against what was said, then applied
    POST   /api/fiches/{partyType}/{partyId}/insights         a person adds a line
    DELETE /api/fiches/{partyType}/{partyId}/insights/{id}    a person retires a line
    GET    /api/call-records?partyType=&partyId=&status=      recorded calls, newest first (without the turns)
    GET    /api/call-records/{id}                             one call, turn by turn
    POST   /api/call-records                                  the voice session saves the call in progress (same key = same call)
    POST   /api/call-records/{id}/finish                      the call is over
    POST   /api/call-records/import                           a call made by a salesperson (transcript or notes)

partyType is client | supplier. See FICHES.md.
"""

from typing import Literal

from fastapi import APIRouter, Query

from app.dependencies import CtxDep
from app.schemas.base import Input
from app.schemas.inputs import IsoDateStr
from app.services import call_records, fiches as service

fiches = APIRouter(prefix="/api/fiches", tags=["fiche relation"])
records = APIRouter(prefix="/api/call-records", tags=["fiche relation"])

PartyType = Literal["client", "supplier"]
Section = Literal["talk", "values", "irritants", "negotiation", "commitments", "opportunities", "risks"]


class OpInput(Input):
    op: Literal["add", "reinforce", "revise", "retire"]
    id: str | None = None  # the line to reinforce / revise / retire
    section: Section | None = None  # add
    text: str | None = None  # add / revise
    quote: str | None = None  # the sentence that was said (call) or written (history) and backs the operation
    ref: str | None = None  # history: the event the quote comes from
    strength: int | None = None  # 1 mentioned once … 3 said clearly, several times
    reason: str | None = None  # retire


class ApplyInput(Input):
    source: Literal["call", "history", "manual"] = "call"
    record_id: str | None = None
    summary: str | None = None  # the call in two sentences
    outcome: str | None = None
    mood: str | None = None  # satisfied | neutral | irritated | angry
    brief: str | None = None  # new « à savoir avant de décrocher », when the call changes it
    ops: list[OpInput] = []
    engine: str | None = None  # llm | none (no model available: the call is recorded, nothing is learned)
    model: str | None = None


class InsightInput(Input):
    section: Section
    text: str


class TurnInput(Input):
    speaker: Literal["us", "them", "note"]
    text: str
    at: str | None = None


class ActionInput(Input):
    tool: str
    ok: bool = True
    summary: str | None = None
    at: str | None = None


class RecordInput(Input):
    key: str
    party_type: PartyType | None = None  # unknown while an inbound caller is not identified
    party_id: str | None = None
    direction: Literal["inbound", "outbound"] | None = None
    agent: str | None = None
    contact: str | None = None
    purpose: Literal["order", "shortage", "forecast", "sales", "other"] | None = None
    call_id: str | None = None
    order_id: str | None = None
    continues: str | None = None  # the record this one carries on from (the line was picked up again)
    turns: list[TurnInput] = []
    actions: list[ActionInput] = []


class ImportInput(Input):
    party_type: PartyType
    party_id: str
    direction: Literal["inbound", "outbound"] | None = None
    agent: str | None = None  # who made the call on our side
    contact: str | None = None
    purpose: Literal["order", "shortage", "forecast", "sales", "other"] | None = None
    at: IsoDateStr | None = None
    text: str | None = None  # « Nous : … » / « Lui : … » lines, or free notes
    turns: list[TurnInput] | None = None


def _sent(body: Input) -> dict:
    return {k: v for k, v in body.data().items() if v is not None}


@fiches.get("/{party_type}/{party_id}")
async def get_fiche(party_type: PartyType, party_id: str):
    return service.get_fiche(party_type, party_id)


@fiches.get("/{party_type}/{party_id}/brief")
async def get_brief(party_type: PartyType, party_id: str):
    return service.brief(party_type, party_id)


@fiches.get("/{party_type}/{party_id}/coach-input")
async def coach_input(party_type: PartyType, party_id: str):
    """The fiche as text for the live coach."""
    return service.coach_input(party_type, party_id)


@fiches.get("/{party_type}/{party_id}/analysis-input")
async def analysis_input(party_type: PartyType, party_id: str, record_id: str | None = Query(None, alias="recordId")):
    return service.analysis_input(party_type, party_id, record_id or None)


@fiches.post("/{party_type}/{party_id}/apply")
async def apply(party_type: PartyType, party_id: str, body: ApplyInput, ctx: CtxDep):
    """Every operation must quote what was said; the ones that do not are returned in `entry.rejected`, not applied."""
    data = _sent(body)
    data["ops"] = [{k: v for k, v in op.items() if v is not None} for op in data.get("ops") or []]
    return service.apply(ctx, party_type, party_id, data)


@fiches.post("/{party_type}/{party_id}/insights")
async def add_insight(party_type: PartyType, party_id: str, body: InsightInput, ctx: CtxDep):
    return service.add_insight(ctx, party_type, party_id, body.data())


@fiches.delete("/{party_type}/{party_id}/insights/{insight_id}")
async def retire_insight(party_type: PartyType, party_id: str, insight_id: str, ctx: CtxDep):
    return service.retire_insight(ctx, party_type, party_id, insight_id)


@records.get("")
async def list_records(party_type: PartyType | None = Query(None, alias="partyType"), party_id: str | None = Query(None, alias="partyId"), limit: int = 20,
                       status: str | None = Query(None, description="Comma list of live,ended,analysed")):  # fmt: skip
    return call_records.list_records(party_type, party_id or None, max(1, min(limit, 200)), status or None)


@records.post("")
async def upsert_record(body: RecordInput, ctx: CtxDep):
    data = _sent(body)
    for k in ("turns", "actions"):
        data[k] = [{f: v for f, v in row.items() if v is not None} for row in data.get(k) or []]
    return call_records.upsert(ctx, data)


@records.post("/import")
async def import_record(body: ImportInput, ctx: CtxDep):
    data = _sent(body)
    if data.get("turns"):
        data["turns"] = [{f: v for f, v in row.items() if v is not None} for row in data["turns"]]
    return call_records.import_call(ctx, data)


@records.get("/{id}")
async def get_record(id: str):
    return call_records.get_record(id)


@records.post("/{id}/finish")
async def finish_record(id: str, ctx: CtxDep):
    return call_records.finish(ctx, id)
