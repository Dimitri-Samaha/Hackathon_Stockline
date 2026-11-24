"""Fiche relation — the two things the fiche page asks the AI service for (the automatic path needs no route: the voice
session hands every finished call to the analyst itself, services/call_recorder.py).

    POST /fiches/{partyType}/{partyId}/history     read the past of the relationship and add what it teaches to the fiche
    POST /call-records/{recordId}/analyse          analyse a call that was imported by hand (a salesperson's call)
"""

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.schemas import ErrorResponse
from app.services.fiche_analyst import analyse_record, read_history

router = APIRouter(tags=["fiche relation"])


@router.post("/fiches/{party_type}/{party_id}/history")
async def history(party_type: Literal["client", "supplier"], party_id: str):
    try:
        return await read_history(party_type, party_id)
    except Exception as e:
        return JSONResponse(ErrorResponse.of("fiche_error", str(e) or type(e).__name__), status_code=502)


@router.post("/call-records/{record_id}/analyse")
async def analyse(record_id: str):
    return await analyse_record(record_id)
