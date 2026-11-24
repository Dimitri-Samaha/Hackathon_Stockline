"""The live coach (services/coach.py).

    GET  /coach/stream?partyType=&partyId=   Server-Sent Events: what the coach says during the call in progress with this
                                             client / supplier. Events: state {live, tips} once, then tips {tips} |
                                             heard {ms} (listened, nothing to add) | end
    POST /coach/advise                       advice for a conversation sent in the body (a salesperson's own call)
"""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse, StreamingResponse

from app.schemas import ErrorResponse
from app.schemas.base import WireModel
from app.services import coach

router = APIRouter(tags=["fiche relation"])
PartyType = Literal["client", "supplier"]


@router.get("/coach/stream")
async def stream(partyType: PartyType, partyId: str):  # noqa: N803 (query names are camelCase like the rest of the API)
    async def frames() -> AsyncIterator[str]:
        q = coach.subscribe(partyType, partyId)
        try:
            yield f"data: {json.dumps(coach.state(partyType, partyId), ensure_ascii=False)}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=20)
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                except TimeoutError:
                    yield ": ping\n\n"  # keeps proxies from closing a quiet stream
        finally:
            coach.unsubscribe(partyType, partyId, q)

    return StreamingResponse(frames(), media_type="text/event-stream", headers={"cache-control": "no-cache", "x-accel-buffering": "no"})


class Turn(WireModel):
    speaker: Literal["us", "them", "note"]
    text: str


class AdviseRequest(WireModel):
    party_type: PartyType
    party_id: str
    turns: list[Turn]
    audience: Literal["agent", "sales"] = "sales"
    given: list[str] = []  # advice already given during this call


@router.post("/coach/advise")
async def advise(body: AdviseRequest):
    try:
        fiche = await coach.load_fiche(body.party_type, body.party_id)
        tips = await coach.advise(fiche, [t.model_dump() for t in body.turns], [{"text": g} for g in body.given], body.audience)
        return {"tips": tips}
    except Exception as e:
        return JSONResponse(ErrorResponse.of("coach_error", str(e) or type(e).__name__), status_code=502)
