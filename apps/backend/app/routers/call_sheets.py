"""/api/call-sheets — la fiche récapitulative of each recorded call, built by code (services/call_sheets.py).

    GET /api/call-sheets?partyType=&partyId=&limit=   the sheets of the last calls, newest first
    GET /api/call-sheets/{recordId}                   the sheet of one call record
"""

from fastapi import APIRouter, Query

from app.services import call_sheets

router = APIRouter(prefix="/api/call-sheets", tags=["fiche relation"])


@router.get("")
async def list_call_sheets(
    party_type: str | None = Query(None, alias="partyType"),
    party_id: str | None = Query(None, alias="partyId"),
    limit: int = 20,
):
    """Same rows in the same order for the same kind of call; importance from what is left to do."""
    return call_sheets.list_sheets(party_type or None, party_id or None, max(1, min(limit, 100)))


@router.get("/{record_id}")
async def get_call_sheet(record_id: str):
    return call_sheets.get_sheet(record_id)
