"""/api/forecast — la prévision: expected demand, projected shortages, the purchase sheet, early supplier calls.

    GET  /api/forecast?days=7&alerts=1                  every active product: projection per day, what to order and when
    GET  /api/forecast/products/{productId}             one product, 14 days, with the clients expected to order it
    GET  /api/forecast/purchase-sheet                   "Achats de 6 h": the lines to order or call about, per supplier
    GET  /api/forecast/purchase-sheet.csv               the same sheet for Excel
    POST /api/forecast/purchase-sheet/{supplierId}/draft   one draft purchase order with the proposed lines
    POST /api/forecast/plan                             add the early supplier calls to the call queue (GET /api/calls)
    GET  /api/forecast/clients/{clientId}?date=         the client's usual basket for that weekday ("comme d'habitude")
    GET  /api/forecast/expected-orders?date=            the regulars for a delivery day, and who has not ordered yet
"""

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.dependencies import CtxDep, iso_date_query
from app.services import forecast as service

router = APIRouter(prefix="/api/forecast", tags=["prevision"])


@router.get("")
async def list_forecast(
    days: int = Query(7, ge=1, le=14, description="Days of projection returned per product"),
    alerts: bool = Query(False, description="Only products with a projected shortage"),
):
    """Most urgent first: to call, to order today, in shortage, later, covered."""
    return service.list_forecast(days=days, only_alerts=alerts)


@router.get("/purchase-sheet")
async def purchase_sheet():
    """Per supplier: lines with stock, arrivals, known and expected demand, first projected shortage, proposed quantity, reason."""
    return service.purchase_sheet()


@router.get("/purchase-sheet.csv")
async def purchase_sheet_csv():
    return Response(
        service.purchase_sheet_csv(), media_type="text/csv; charset=utf-8",
        headers={"content-disposition": 'attachment; filename="achats-de-6h.csv"'},
    )  # fmt: skip


@router.post("/purchase-sheet/{supplier_id}/draft", status_code=201)
async def create_draft(supplier_id: str, ctx: CtxDep):
    """Creates a draft purchase order from the proposed lines; nothing is sent."""
    return service.create_draft(ctx, supplier_id)


@router.post("/plan")
async def plan_calls(ctx: CtxDep):
    """Adds or refreshes the early supplier calls (trigger "forecast") in the call queue."""
    return service.plan_calls(ctx)


@router.get("/expected-orders")
async def expected_orders(date: str | None = Query(None, description="Delivery date YYYY-MM-DD (default: tomorrow)")):
    return service.expected_orders(iso_date_query(date))


@router.get("/products/{product_id}")
async def product_forecast(product_id: str, days: int = Query(14, ge=1, le=14)):
    return service.product_forecast(product_id, days=days)


@router.get("/clients/{client_id}")
async def client_expected(client_id: str, date: str | None = Query(None, description="Delivery date YYYY-MM-DD (default: the client's next usual day)")):
    return service.client_expected(client_id, iso_date_query(date))
