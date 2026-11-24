"""/api/intake — la prise de commande: the inbound order desk of the voice agent (services/intake.py).

    GET  /api/intake/callers                    every client that may phone (the « Qui appelle ? » picker)
    GET  /api/intake/identify?q=|phone=         who is calling: from his number (caller ID), else from his first sentence
    GET  /api/intake/suppliers/{id}             a supplier phones: who he is, what is on order, were we trying to reach him
    POST /api/intake/suppliers/{id}/message     his message, written in his history for the buyer
    GET  /api/intake/catalogue                  the active products the way they are said on the phone
    GET  /api/intake/product?q=&clientId=&qty=  stock that can be promised + price for this client (no write)
    GET  /api/intake/clients/{id}               the caller brief: rules, open orders, usual basket, delivery slots
    POST /api/intake/clients/{id}/lines         add lines (each one checked against what can still be promised)
    POST /api/intake/clients/{id}/change        change a quantity, replace, remove, move the delivery, cancel
    POST /api/intake/clients/{id}/confirm       the house rules, then the order is confirmed
    POST /api/intake/clients/{id}/handover      what the agent cannot settle, for a human to call back
"""

from typing import Literal

from fastapi import APIRouter, Query

from app.dependencies import CtxDep, iso_date_query
from app.schemas.base import Input
from app.schemas.inputs import IsoDateStr
from app.services import intake as service

router = APIRouter(prefix="/api/intake", tags=["prise de commande"])


class ItemInput(Input):
    product: str  # what the caller said (« pavé de cerf ») or a product id
    qty: float | None = None
    note: str | None = None


class LinesInput(Input):
    items: list[ItemInput] | None = None
    usual: bool | None = None  # « comme d'habitude »: his usual basket for that delivery day
    order_id: str | None = None  # the order already opened during this call
    delivery_date: IsoDateStr | None = None


class ChangeInput(Input):
    order_id: str | None = None
    product: str | None = None  # the line, as the caller names it
    qty: float | None = None
    replace_with: str | None = None
    remove: bool | None = None
    delivery_date: IsoDateStr | None = None
    cancel: bool | None = None


class ConfirmInput(Input):
    order_id: str | None = None
    note: str | None = None


class HandoverInput(Input):
    topic: Literal["discount", "complaint", "blocked_account", "credit", "waitlist", "festive", "other"] = "other"
    note: str | None = None
    order_id: str | None = None


def _sent(body: Input) -> dict:
    return {k: v for k, v in body.data().items() if v is not None}


@router.get("/callers")
async def callers():
    return service.callers()


@router.get("/identify")
async def identify(
    q: str | None = Query(None, description="What the caller said"),
    phone: str | None = Query(None, description="The calling number (caller ID), in any writing"),
):
    """phone: whose number it is ({} if unknown). q: {clientId} when one client clearly stands out, else {candidates}."""
    if phone:
        return service.identify_number(phone)
    return service.identify(q or "")


class MessageInput(Input):
    subject: Literal["delivery", "shortage", "price", "quality", "other"] = "other"
    message: str


@router.get("/suppliers/{supplier_id}")
async def supplier_brief(supplier_id: str, contact: str | None = None, number: str | None = None):
    return service.supplier_brief(supplier_id, contact or None, number or None)


@router.post("/suppliers/{supplier_id}/message")
async def supplier_message(supplier_id: str, body: MessageInput, ctx: CtxDep):
    return service.supplier_message(ctx, supplier_id, _sent(body))


@router.get("/catalogue")
async def catalogue():
    return service.catalogue()


@router.get("/product")
async def product_info(
    q: str = Query(..., description="The product as it was said, or a product id"),
    client_id: str | None = Query(None, alias="clientId"),
    qty: float | None = None,
    date: str | None = Query(None, description="Delivery date YYYY-MM-DD (default: the client's next delivery)"),
):
    return service.product_info(client_id or None, q, qty, iso_date_query(date))


@router.get("/clients/{client_id}")
async def caller_brief(client_id: str, contact: str | None = None, number: str | None = None):
    """Everything the agent knows when this client phones: rules, open orders, usual basket, delivery slots, opening.
    contact / number: the person the calling number belongs to (greeted by name, with his own way of speaking)."""
    return service.caller_brief(client_id, contact or None, number or None)


@router.post("/clients/{client_id}/lines")
async def add_lines(client_id: str, body: LinesInput, ctx: CtxDep):
    return service.add_lines(ctx, client_id, {**_sent(body), "items": [_sent(i) for i in body.items or []]})


@router.post("/clients/{client_id}/change")
async def change_order(client_id: str, body: ChangeInput, ctx: CtxDep):
    return service.change_order(ctx, client_id, _sent(body))


@router.post("/clients/{client_id}/confirm")
async def confirm(client_id: str, ctx: CtxDep, body: ConfirmInput | None = None):
    return service.confirm(ctx, client_id, _sent(body) if body else {})


@router.post("/clients/{client_id}/handover")
async def handover(client_id: str, body: HandoverInput, ctx: CtxDep):
    return service.handover(ctx, client_id, _sent(body))
