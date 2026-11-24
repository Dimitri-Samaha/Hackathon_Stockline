"""/api/shortages and /api/calls — Le Régulateur: short products, allocation, and the outbound call queue.

    GET  /api/shortages                      short products with affected lines, allocation and calls
    POST /api/shortages/plan                 (re)build the calls of every short product
    GET  /api/shortages/{productId}          one short product
    POST /api/shortages/{productId}/plan     (re)build the calls of one product
    GET  /api/calls?status=open&kind=&productId=   call briefs, in the order to make the calls
    GET  /api/calls/{id}                     one call brief (everything the voice agent needs)
    POST /api/calls/{id}/supplier-answer     what the supplier said → purchase orders, re-plan
    POST /api/calls/{id}/resolve             what the client chose → order, back-order, complaint
    POST /api/calls/{id}/outcome             in_progress | no_answer | callback | escalated | todo
"""

from typing import Literal

from fastapi import APIRouter, Query

from app.dependencies import CtxDep
from app.schemas.base import Input
from app.schemas.inputs import IsoDateStr
from app.services import shortages as service

shortages = APIRouter(prefix="/api/shortages", tags=["regulateur"])
calls = APIRouter(prefix="/api/calls", tags=["regulateur"])


class SupplierAnswerInput(Input):
    confirmed_qty: float | None = None  # of what was already ordered (sent or draft purchase order), still to receive
    date: IsoDateStr | None = None  # delivery date the supplier commits to
    time: str | None = None  # free text, e.g. "avant 14 h"
    extra_qty: float | None = None  # additional quantity the supplier can deliver
    extra_date: IsoDateStr | None = None  # when the extra quantity arrives (default: `date`, else today + lead time)
    price: float | None = None  # unit price announced for the extra / draft quantity
    note: str | None = None


class ResolveInput(Input):
    option_code: Literal["backorder", "partial", "substitute", "remove"]
    qty: float | None = None  # defaults to the option's quantity; never above it
    product_id: str | None = None  # which substitute, when several are offered
    rest_later: bool = False  # with "partial": the client also takes the remainder on the later delivery offered (backorder option)
    note: str | None = None


class OutcomeInput(Input):
    status: Literal["todo", "in_progress", "no_answer", "callback", "escalated"]
    note: str | None = None


@shortages.get("")
async def list_shortages():
    """Short products, biggest value at stake first."""
    return service.list_shortages()


@shortages.post("/plan")
async def plan_all(ctx: CtxDep):
    """Build or refresh the call queue for every short product."""
    return service.plan_all(ctx)


@shortages.get("/{product_id}")
async def get_shortage(product_id: str):
    return service.get_shortage(product_id)


@shortages.post("/{product_id}/plan")
async def plan_product(product_id: str, ctx: CtxDep):
    """Run the allocation and build one supplier call + one call per affected client."""
    return service.plan_product(ctx, product_id)


@calls.get("")
async def list_calls(
    status: str | None = Query(None, description='Comma list (todo,in_progress,no_answer,callback,escalated,done,cancelled) or "open"'),
    kind: str | None = Query(None, description="supplier | client"),
    product_id: str | None = Query(None, alias="productId"),
):
    """Call briefs in the order to make them: supplier, clients before their truck leaves, trucks on the road, later days."""
    return service.list_calls(status=status or None, kind=kind or None, product_id=product_id or None)


@calls.get("/{id}")
async def get_call(id: str):
    """The brief: who to call, why, what is missing, the only options the agent may offer, the opening sentence."""
    return service.get_call(id)


@calls.post("/{id}/supplier-answer")
async def supplier_answer(id: str, body: SupplierAnswerInput, ctx: CtxDep):
    return service.supplier_answer(ctx, id, {k: v for k, v in body.data().items() if v is not None})


@calls.post("/{id}/resolve")
async def resolve_call(id: str, body: ResolveInput, ctx: CtxDep):
    return service.resolve(ctx, id, {k: v for k, v in body.data().items() if v is not None})


@calls.post("/{id}/outcome")
async def call_outcome(id: str, body: OutcomeInput, ctx: CtxDep):
    return service.set_outcome(ctx, id, {k: v for k, v in body.data().items() if v is not None})
