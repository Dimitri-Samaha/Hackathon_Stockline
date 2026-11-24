"""La prévision — expected demand, projected stock, the 06:00 purchase sheet and early supplier calls.

Why: client orders arrive the day before delivery (sometimes two days before), but purchase orders are sent
one to three days ahead. For a J+2 or J+3 supplier the buyer orders before a single client order for the
arrival day exists. This module fills that gap with a forecast that needs no model:

    expected qty (client, product, day) = mean of the same weekday over the last 6 weeks, zeros included
    a client who already has an order for that day: his order replaces his forecast

On top of it:

    1. projection: stock (FEFO, with expiry) + confirmed arrivals − known and expected demand, day by day;
    2. purchase sheet ("Achats de 6 h"): per supplier, what to order today and why;
    3. early calls: when the order deadline is today or tomorrow (or already passed), one supplier call is
       added to Le Régulateur's queue (kind "supplier", trigger "forecast"); the existing
       POST /api/calls/{id}/supplier-answer writes the purchase order;
    4. expected basket of a client for a day, and the regulars who have not ordered yet.

Hours (same rule and same helpers as Le Régulateur, services/shortages.py): a supplier delivers by 04:30 and the first
trucks leave at 05:30 unless the ERP says otherwise — an hour the supplier announced on the phone or written on the
purchase order replaces 04:30, each route has its own departure time — and an arrival needs one hour on the dock
before it can leave again. So a truck is served only by what was usable when it left; the rest waits for the next day.

Backtest on three years of the data pack: scripts/prevision_backtest.py (results in PREVISION.md).
Everything is derived from the ERP on each read (cached per data version); nothing is stored except the calls.
"""

from __future__ import annotations

import csv
import io
import math
import statistics
from collections import defaultdict
from datetime import date

from app import crud
from app.core.activity import Ctx, log_event, now, today
from app.core.db import Doc, get_meta, per_data_version, transactional
from app.core.errors import bad_request
from app.core.utils import add_days, compact, fr_num, round2, round3
from app.services import purchasing, routing
from app.services import shortages as rg
from app.services.stock import line_qty

LAGS = 6  # same weekday over the last 6 weeks
HORIZON = 14  # days simulated ahead
SAFETY = 0.10  # margin added to a proposed purchase
CALL_WINDOW = 1  # an early call is created when the order deadline is at most this many days away
MIN_CALL_VALUE = 100.0  # € at risk (sale price) under which a projected shortage does not deserve a call
SHEET_WINDOW = 2  # the purchase sheet shows what must be ordered within this many days
REGULAR = 5  # a client is "expected" when he ordered on at least 5 of the last 6 same weekdays

STATUS_FR = {
    "en_rupture": "En rupture : géré par la cellule rupture",
    "appeler": "À appeler : la commande normale arrive trop tard",
    "commander": "À commander aujourd'hui",
    "a_prevoir": "À prévoir",
    "ok": "Couvert",
}
STATUS_ORDER = {"appeler": 0, "commander": 1, "en_rupture": 2, "a_prevoir": 3, "ok": 4}


# ───────── Small helpers ─────────


def _min_unit(unit: str) -> float:
    return 0.5 if unit == "kg" else 1.0


def ceil_qty(qty: float, unit: str) -> float:
    """Round a purchase up: whole pieces, half kilos."""
    if qty <= 0:
        return 0
    return math.ceil(qty * 2 - 1e-9) / 2 if unit == "kg" else float(math.ceil(qty - 1e-9))


def _material(short: float, demand: float, unit: str) -> bool:
    """A shortage worth acting on: at least one sale unit and 10 % of the day's demand."""
    return short >= max(_min_unit(unit), 0.1 * demand) - 1e-9


def _say(qty: float, unit: str) -> str:
    """A quantity as one says it: half kilos, whole pieces ("43,417 kg" → "43,5 kg")."""
    q = round(qty * 2) / 2 if unit == "kg" else float(round(qty))
    if qty > 0 and q <= 0:
        q = _min_unit(unit)
    return rg.fr_qty(q, unit)


@per_data_version
def _truck_cache() -> dict[tuple[str, str], str]:
    return {}


def _truck(client_id: str, d: str) -> str:
    """Date + hour at which this client's truck leaves on day `d`: his route's departure time, else the 05:30 default."""
    cache = _truck_cache()
    zone = (crud.clients.get(client_id) or {}).get("zone", "")
    if (zone, d) not in cache:
        route = routing.route_for(zone, d)
        cache[(zone, d)] = rg.truck_key(d, route.get("departureTime") if route else None)
    return cache[(zone, d)]


def _lag_dates(d: str, t: str) -> list[str]:
    """The last LAGS same weekdays before `d` that are already known (on or before today)."""
    out: list[str] = []
    k = 1
    while len(out) < LAGS and k <= LAGS + 4:
        x = add_days(d, -7 * k)
        if x <= t:
            out.append(x)
        k += 1
    return out


# ───────── Index: one pass over orders, purchase orders and lots (cached until the next write) ─────────


@per_data_version
def _index() -> Doc:
    t = today()
    since = add_days(t, -7 * (LAGS + 5))
    hist: dict[str, dict[tuple[str, str], float]] = defaultdict(lambda: defaultdict(float))  # date → (client, product) → qty
    ordered: dict[str, set[str]] = defaultdict(set)  # date → clients who ordered
    known: dict[str, dict[tuple[str, str], float]] = defaultdict(lambda: defaultdict(float))  # future date → (client, product) → qty
    known_orders: dict[tuple[str, str], list[Doc]] = defaultdict(list)  # (date, client) → orders
    shipping_today: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))  # product → truck (date + hour) → qty leaving today
    missing_today: dict[str, float] = defaultdict(float)  # product → qty short-picked on today's prepared orders
    for o in crud.orders.rows.values():
        status, d, cid = o["status"], o["deliveryDate"], o["clientId"]
        if status == "cancelled" or d < since:
            continue
        if status not in ("draft", "to_validate") and d <= t:
            ordered[d].add(cid)
            for l in o["lines"]:
                hist[d][(cid, l["productId"])] += l["qty"]
        if d > t and status in ("draft", "to_validate", "confirmed", "prepared"):
            known_orders[(d, cid)].append(o)
            for l in o["lines"]:
                known[d][(cid, l["productId"])] += l["qty"]
        if d <= t and status in ("confirmed", "prepared"):
            for l in o["lines"]:
                shipping_today[l["productId"]][_truck(cid, t)] += line_qty(l)
                p = l.get("preparedQty") if status == "prepared" else None
                if p is not None and p < l["qty"] * rg.SHORT_PICK_RATIO:
                    missing_today[l["productId"]] += l["qty"] - p

    incoming: dict[str, list[Doc]] = defaultdict(list)
    drafts: dict[str, list[Doc]] = defaultdict(list)
    for po in crud.purchase_orders.rows.values():
        if po["status"] not in ("draft", "to_validate", "sent", "partially_received"):
            continue
        supplier = crud.suppliers.get(po["supplierId"]) or {}
        for l in po["lines"]:
            outstanding = round3(max(0, l["qty"] - l["receivedQty"]))
            if outstanding <= 0:
                continue
            expected = max(po.get("expectedDate") or t, t)
            hour, is_default = rg.po_arrival(po)  # announced on the phone or written on the order, else 04:30
            row = compact({
                "purchaseOrderId": po["id"], "number": po["number"], "lineId": l["id"], "supplierId": po["supplierId"],
                "supplierName": supplier.get("name", "?"), "status": po["status"], "qty": outstanding, "unitPrice": l["unitPrice"],
                "expectedDate": expected, "expectedTime": hour, "timeIsDefault": is_default or None,
                "usableFrom": rg.usable_from(expected, hour),  # arrival + one hour on the dock
                "late": (po.get("expectedDate") or t) <= t or None,
                "note": po.get("note"),
            })  # fmt: skip
            (drafts if po["status"] == "draft" else incoming)[l["productId"]].append(row)
    for rows in [*incoming.values(), *drafts.values()]:
        rows.sort(key=lambda r: (r["expectedDate"], r["number"]))

    lots: dict[str, list[tuple[str, float]]] = defaultdict(list)
    receipts: dict[str, set[str]] = defaultdict(set)
    recent = add_days(t, -70)
    for lot in crud.lots.rows.values():
        if lot["qtyRemaining"] > 0:
            lots[lot["productId"]].append((lot["expiresAt"], lot["qtyRemaining"]))
        if lot["receivedAt"] >= recent:
            receipts[lot["productId"]].add(lot["receivedAt"][:10])
    return {
        "hist": hist, "ordered": ordered, "known": known, "knownOrders": known_orders, "shippingToday": shipping_today,
        "missingToday": missing_today, "incoming": incoming, "drafts": drafts, "lots": lots, "receipts": receipts,
    }  # fmt: skip


def _active_clients() -> set[str]:
    return {c["id"] for c in crud.clients.rows.values() if c.get("status") == "active"}


@per_data_version
def _expected() -> dict[str, Doc]:
    """date → {"lines": {(client, product): mean qty}, "presence": {client: n of the last 6 same weekdays}, "lags": [...]}
    for every day of the horizon. Clients who already have an order for the day are left out (their order is known)."""
    t = today()
    ix = _index()
    active = _active_clients()
    out: dict[str, Doc] = {}
    for i in range(1, HORIZON + 1):
        d = add_days(t, i)
        lags = _lag_dates(d, t)
        have = {cid for (dd, cid) in ix["knownOrders"] if dd == d}
        lines: dict[tuple[str, str], float] = defaultdict(float)
        seen: dict[tuple[str, str], list[float]] = defaultdict(list)
        presence: dict[str, int] = defaultdict(int)
        for x in lags:
            for cid in ix["ordered"].get(x, ()):
                presence[cid] += 1
            for (cid, pid), q in ix["hist"].get(x, {}).items():
                if cid in active and cid not in have:
                    lines[(cid, pid)] += q
                    seen[(cid, pid)].append(q)
        n = max(len(lags), 1)
        out[d] = {
            "lines": {k: v / n for k, v in lines.items()},
            "seen": seen,
            "presence": presence,
            "lags": lags,
            "have": have,
        }
    return out


# ───────── Projection: one product, day by day ─────────


def _cover_days(product: Doc, lead: int, receipts: set[str]) -> int:
    """How many days one purchase must cover: the usual gap between two receipts of this product (1 to 7 days),
    never longer than its shelf life."""
    dates = sorted(receipts)[-9:]
    gaps = [(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(dates, dates[1:])]
    usual = int(statistics.median(gaps)) if gaps else 1
    return max(1, min(usual, 7, max(1, product.get("shelfLifeDays", 7) - 1), HORIZON - lead))


def _project(product: Doc) -> Doc:
    t = today()
    ix, exp = _index(), _expected()
    pid, unit = product["id"], product["unit"]
    supplier = crud.suppliers.get(product.get("mainSupplierId") or "") or {}
    lead = int(supplier.get("leadTimeDays") or 1)
    shelf = int(product.get("shelfLifeDays") or 7)
    incoming, drafts = ix["incoming"].get(pid, []), ix["drafts"].get(pid, [])

    lots = sorted(ix["lots"].get(pid, []))
    on_hand = round3(sum(q for _, q in lots))
    days: list[Doc] = []
    for i in range(0, HORIZON + 1):
        d = add_days(t, i)
        expired = sum(q for e, q in lots if e < d)
        lots = [(e, q) for e, q in lots if e >= d]
        # The day's demand per truck departure (date + hour): [already ordered, expected].
        trucks: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        if i == 0:
            for key, q in ix["shippingToday"].get(pid, {}).items():
                trucks[key][0] += q
        else:
            for (cid, p), q in ix["known"].get(d, {}).items():
                if p == pid:
                    trucks[_truck(cid, d)][0] += q
            for (cid, p), q in exp[d]["lines"].items():
                if p == pid:
                    trucks[_truck(cid, d)][1] += q
        known, forecast = sum(v[0] for v in trucks.values()), sum(v[1] for v in trucks.values())
        # In the order of the clock: an arrival joins the stock when it can leave again (arrival + one hour on the dock),
        # each truck takes what is there when it leaves. What arrives after a truck has left does not serve that truck.
        first_truck = min(trucks) if trucks else None
        events = [(r["usableFrom"], 0, r) for r in incoming if r["usableFrom"][:10] == d] + [(k, 1, v) for k, v in trucks.items()]
        left = late_arrivals = 0.0
        for key, kind, x in sorted(events, key=lambda e: (e[0], e[1])):
            if kind == 0:
                lots = sorted([*lots, (add_days(x["expectedDate"], shelf), x["qty"])])
                if first_truck and key > first_truck:
                    late_arrivals += x["qty"]
                continue
            need = x[0] + x[1]
            rest: list[tuple[str, float]] = []
            for e, q in lots:  # FEFO: first expired, first out
                take = min(q, need)
                need -= take
                if q - take > 1e-9:
                    rest.append((e, q - take))
            lots = rest
            left += need
        arrivals = sum(r["qty"] for r in incoming if r["expectedDate"] == d)
        days.append(compact({
            "date": d, "known": round3(known), "forecast": round3(forecast), "demand": round3(known + forecast),
            "arrivals": round3(arrivals), "lateArrivals": round3(late_arrivals) or None,  # usable only after a truck had left
            "expired": round3(expired), "stockEnd": round3(sum(q for _, q in lots)),
            "short": round3(left) if left > 1e-6 else 0,
        }))  # fmt: skip

    arrival = add_days(t, lead)  # the earliest a purchase order sent now can arrive
    cover = _cover_days(product, lead, ix["receipts"].get(pid, set()))
    future = days[1:]
    shorts = [x for x in future if _material(x["short"], x["demand"], unit)]
    first = shorts[0] if shorts else None
    late = [x for x in shorts if x["date"] < arrival]  # a normal order cannot arrive in time
    start = next((x["date"] for x in shorts if x["date"] >= arrival), None)  # first shortage a normal order still prevents
    start_order_by = add_days(start, -lead) if start else None
    due = bool(start) and start_order_by <= add_days(t, SHEET_WINDOW)
    window_end = add_days(start, cover - 1) if start else None
    need = sum(x["short"] for x in future if start <= x["date"] <= window_end) if due else 0
    late_qty = sum(x["short"] for x in late)
    order_by = t if late else start_order_by
    missing_today = round3(ix["missingToday"].get(pid, 0.0) + days[0]["short"])

    if pid in _reactive_ids():
        status = "en_rupture"
    elif late:
        status = "appeler"
    elif due and order_by <= t:
        status = "commander"
    elif due:
        status = "a_prevoir"
    else:
        status = "ok"

    proposed = ceil_qty((need + late_qty) * (1 + SAFETY), unit) if (need or late_qty) else 0
    usual_price = purchasing.purchase_price(supplier["id"], pid) if supplier else product.get("cost", 0)
    expected_clients = _expected_clients(pid, first["date"]) if first else []
    return {
        "productId": pid, "sku": product["sku"], "name": product["name"], "shortName": rg.short_name(product), "unit": unit,
        "category": product["category"], "price": product["price"], "shelfLifeDays": shelf,
        "supplier": compact({"id": supplier.get("id"), "name": supplier.get("name"), "city": supplier.get("city"), "leadTimeDays": lead}),
        "onHand": on_hand, "missingToday": missing_today,
        "incoming": incoming, "draftPurchaseOrders": drafts,
        "days": days,
        "firstShort": {"date": first["date"], "qty": first["short"], "demand": first["demand"], "known": first["known"],
                       "forecast": first["forecast"], "available": round3(first["demand"] - first["short"])} if first else None,
        "arrivalIfOrderedToday": arrival, "coverDays": cover, "coverFrom": start if due else None, "coverUntil": window_end if due else None,
        "orderBy": order_by, "lateShort": round3(late_qty), "need": round3(need),
        "proposedQty": proposed, "purchasePrice": usual_price, "proposedAmount": round2(proposed * usual_price),
        "valueAtRisk": round2((need + late_qty) * product["price"]),
        "status": status, "statusLabel": STATUS_FR[status],
        "reason": _reason(product, supplier, lead, on_hand, days, first, order_by, status, expected_clients, drafts, incoming),
        "expectedClients": expected_clients,
    }  # fmt: skip


def _expected_clients(product_id: str, d: str) -> list[Doc]:
    """Who is expected to order this product for day `d` (no order yet), biggest first."""
    e = _expected().get(d)
    if not e:
        return []
    rows = []
    for (cid, pid), q in e["lines"].items():
        if pid != product_id:
            continue
        seen = e["seen"][(cid, pid)]
        client = crud.clients.get(cid) or {}
        rows.append({
            "clientId": cid, "name": client.get("name", "?"), "date": d, "expectedQty": round3(q),
            "usualQty": round3(statistics.median(seen)), "times": len(seen), "outOf": len(e["lags"]),
        })  # fmt: skip
    return sorted(rows, key=lambda r: (-r["times"], -r["expectedQty"]))[:8]


def _reason(product: Doc, supplier: Doc, lead: int, on_hand: float, days: list[Doc], first: Doc | None,
            order_by: str | None, status: str, expected_clients: list[Doc], drafts: list[Doc], incoming: list[Doc]) -> str:  # fmt: skip
    """One French sentence the buyer (and the jury) can read: why this line is on the sheet."""
    unit, name = product["unit"], rg.short_name(product)
    if not first:
        return f"Couvert sur {HORIZON} jours : stock et arrivages suffisent à la demande connue et prévue."
    t = today()
    if status == "ok":
        return (f"Rien à commander pour l'instant : stock et arrivages couvrent la demande jusqu'à {rg.fr_date(first['date'])} ; "
                f"à commander au plus tard {rg.fr_date(order_by)}.")  # fmt: skip
    upto = [x for x in days if x["date"] <= first["date"]]
    arrivals = sum(x["arrivals"] for x in upto)
    expired = sum(x["expired"] for x in upto if x["date"] > t)
    served_before = sum(x["demand"] for x in upto if x["date"] < first["date"])
    regulars = len([c for c in expected_clients if c["times"] >= 3])
    parts = [f"Stock {_say(on_hand, unit)}"]
    if arrivals >= _min_unit(unit):
        parts.append(f"{_say(arrivals, unit)} en arrivage")
    if expired >= _min_unit(unit):
        parts.append(f"{_say(expired, unit)} à date limite avant")
    demand = f"{_say(served_before, unit)} à servir d'ici là, puis " if served_before >= _min_unit(unit) else ""
    demand += f"{_say(first['demand'], unit)} {rg.fr_date(first['date'])}"
    habits = f" d'après les habitudes de {regulars} client{'s' if regulars > 1 else ''}" if regulars else ""
    if first["known"] >= _min_unit(unit) and first["forecast"] >= _min_unit(unit):
        demand += f" (dont {_say(first['known'], unit)} déjà commandés et {_say(first['forecast'], unit)} prévus{habits})"
    elif first["forecast"] >= _min_unit(unit):
        demand += f" (prévision{habits})"
    else:
        demand += " (déjà commandés)"
    out = f"{', '.join(parts)} ; {demand} : il manquera {_say(first['short'], unit)} de {name}."
    for r in incoming:  # an hour the supplier announced changes which trucks the arrival can serve: say it
        ready = r["usableFrom"]
        day = next((x for x in days if x["date"] == ready[:10]), None)
        missed = bool(day and day.get("lateArrivals"))
        if r.get("timeIsDefault") or r["expectedDate"] > add_days(t, 7) or (r["expectedDate"] > first["date"] and not missed):
            continue
        ready_fr = rg.fr_hour(ready[11:]) if ready[:10] == r["expectedDate"] else f"{rg.fr_date(ready[:10])} {rg.fr_hour(ready[11:])}"
        out += (f" L'arrivage de {_say(r['qty'], unit)} est annoncé {rg.fr_date(r['expectedDate'])} à {rg.fr_hour(r['expectedTime'])} :"
                f" chargeable à partir de {ready_fr}" + (", après le départ d'un camion." if missed else "."))  # fmt: skip
    sup = supplier.get("name", "le fournisseur")
    if status == "appeler":
        out += f" {sup} livre à J+{lead} : une commande passée aujourd'hui arrive {rg.fr_date(add_days(t, lead))}, trop tard. Il faut appeler."
    elif status == "en_rupture":
        out += " La rupture du jour est déjà traitée par la cellule rupture."
    elif order_by:
        out += f" Dernier moment pour commander chez {sup} (J+{lead}) : {rg.fr_date(order_by)}."
    if drafts:
        out += f" Un brouillon de {_say(drafts[0]['qty'], unit)} ({drafts[0]['number']}) attend une confirmation."
    return out


@per_data_version
def _reactive_ids() -> set[str]:
    return set(rg._short_product_ids())


@per_data_version
def _all() -> list[Doc]:
    rows = [_project(p) for p in crud.products.rows.values() if p.get("active", True)]
    return sorted(rows, key=lambda r: (STATUS_ORDER[r["status"]], r["orderBy"] or "9999", -r["valueAtRisk"]))


def _forecast_calls() -> dict[str, Doc]:
    """productId → its latest forecast-triggered call."""
    out: dict[str, Doc] = {}
    for c in crud.calls.rows.values():
        if c.get("trigger") == "forecast":
            out[c["productId"]] = c
    return out


def _with_call(row: Doc, calls: dict[str, Doc], days: int) -> Doc:
    c = calls.get(row["productId"])
    return {**row, "days": row["days"][: days + 1], **({"call": rg.call_summary(c)} if c else {})}


# ───────── Reads ─────────


def list_forecast(days: int = 7, only_alerts: bool = False) -> list[Doc]:
    """GET /api/forecast — every active product: projection per day, first projected shortage, what to order and when."""
    days = max(1, min(days, HORIZON))
    calls = _forecast_calls()
    return [_with_call(r, calls, days) for r in _all() if not only_alerts or r["status"] != "ok"]


def product_forecast(product_id: str, days: int = HORIZON) -> Doc:
    """GET /api/forecast/products/{id}"""
    product = crud.products.require(product_id)
    row = next((r for r in _all() if r["productId"] == product_id), None) or _project(product)
    return _with_call(row, _forecast_calls(), max(1, min(days, HORIZON)))


def purchase_sheet() -> Doc:
    """GET /api/forecast/purchase-sheet — "Achats de 6 h": per supplier, the lines to order or to call about, with the reason."""
    t = today()
    calls = _forecast_calls()
    groups: dict[str, Doc] = {}
    for r in _all():
        if r["status"] == "ok":
            continue
        sid = r["supplier"].get("id") or "-"
        if sid not in groups:
            s = crud.suppliers.get(sid) or {}
            contact = (s.get("contacts") or [{}])[0]
            groups[sid] = {
                "supplier": compact({
                    "id": s.get("id"), "name": s.get("name", "Sans fournisseur"), "city": s.get("city"), "leadTimeDays": s.get("leadTimeDays"),
                    "minOrderAmount": s.get("minOrderAmount"), "contact": contact.get("name"), "phone": contact.get("phone"),
                }),  # fmt: skip
                "arrivalIfOrderedToday": add_days(t, int(s.get("leadTimeDays") or 1)),
                "lines": [],
            }
        groups[sid]["lines"].append(_with_call(r, calls, 7))
    out = []
    for g in groups.values():
        to_order = [l for l in g["lines"] if l["status"] in ("appeler", "commander", "a_prevoir") and l["proposedQty"] > 0 and not l["draftPurchaseOrders"]]
        g["proposedAmount"] = round2(sum(l["proposedAmount"] for l in to_order))
        g["valueAtRisk"] = round2(sum(l["valueAtRisk"] for l in g["lines"]))
        g["belowMinimum"] = bool(to_order) and g["proposedAmount"] < (g["supplier"].get("minOrderAmount") or 0)
        g["urgent"] = len([l for l in g["lines"] if l["status"] in ("appeler", "commander")])
        out.append(g)
    out.sort(key=lambda g: (-g["urgent"], -g["valueAtRisk"]))
    rows = [l for g in out for l in g["lines"]]
    return {
        "today": t,
        "asOf": rg.business_time(),
        "company": get_meta().get("company"),
        "method": f"Prévision = moyenne des {LAGS} derniers mêmes jours de semaine par client et par produit ; une commande déjà saisie remplace la prévision du client. Marge de sécurité {int(SAFETY * 100)} %. "
                  f"Un arrivage sert un camion s'il est à quai au moins {rg.HANDLING_MINUTES // 60} h avant son départ : arrivée {rg.fr_hour(rg.DEFAULT_ARRIVAL)} et départ {rg.fr_hour(rg.DEFAULT_DEPARTURE)} par défaut, sinon l'heure annoncée par le fournisseur et l'heure de la tournée.",
        "hours": {"defaultArrival": rg.DEFAULT_ARRIVAL, "defaultDeparture": rg.DEFAULT_DEPARTURE, "handlingMinutes": rg.HANDLING_MINUTES},
        "totals": {
            "lines": len(rows),
            "toCall": len([l for l in rows if l["status"] == "appeler"]),
            "toOrderToday": len([l for l in rows if l["status"] == "commander"]),
            "later": len([l for l in rows if l["status"] == "a_prevoir"]),
            "inShortage": len([l for l in rows if l["status"] == "en_rupture"]),
            "valueAtRisk": round2(sum(l["valueAtRisk"] for l in rows)),
            "proposedAmount": round2(sum(g["proposedAmount"] for g in out)),
        },
        "suppliers": out,
    }  # fmt: skip


def purchase_sheet_csv() -> str:
    """The purchase sheet as a CSV that opens in Excel (semicolons, decimal commas)."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["Fournisseur", "Délai", "Produit", "Référence", "Unité", "Stock", "Arrivages confirmés (7 j)", "Demande connue (7 j)",
                "Demande prévue (7 j)", "Première rupture prévue", "Manque ce jour-là", "À commander avant", "Quantité proposée",
                "Prix d'achat", "Montant", "Statut", "Pourquoi"])  # fmt: skip
    for g in purchase_sheet()["suppliers"]:
        for l in g["lines"]:
            week = l["days"][1:8]
            first = l["firstShort"] or {}
            w.writerow([
                g["supplier"]["name"], f"J+{g['supplier'].get('leadTimeDays', '?')}", l["name"], l["sku"], rg.UNIT_FR.get(l["unit"], l["unit"]),
                fr_num(l["onHand"]), fr_num(sum(x["arrivals"] for x in week)), fr_num(sum(x["known"] for x in week)),
                fr_num(sum(x["forecast"] for x in week)), first.get("date", ""), fr_num(first["qty"]) if first else "",
                l["orderBy"] or "", fr_num(l["proposedQty"]), fr_num(l["purchasePrice"]), fr_num(l["proposedAmount"]),
                l["statusLabel"], l["reason"],
            ])  # fmt: skip
    return "﻿" + buf.getvalue()


def _next_expected_date(client_id: str) -> str | None:
    """The next day this client usually orders for (at least half of the last 6 same weekdays) or already has an order."""
    exp, ix = _expected(), _index()
    for d in sorted(exp):
        if (d, client_id) in ix["knownOrders"] or exp[d]["presence"].get(client_id, 0) * 2 >= len(exp[d]["lags"]) > 0:
            return d
    return None


def client_expected(client_id: str, d: str | None = None) -> Doc:
    """GET /api/forecast/clients/{id}?date= — what this client usually takes on that weekday (default: his next usual day):
    the basket to read back for a "comme d'habitude", with how often each product came up."""
    client = crud.clients.require(client_id)
    t = today()
    exp, ix = _expected(), _index()
    d = d or _next_expected_date(client_id)
    if not d:
        return {"clientId": client_id, "name": client["name"], "lines": [], "note": "Pas de jour de commande régulier sur les 6 dernières semaines."}
    if d not in exp:
        raise bad_request("out_of_horizon", f"Date hors de l'horizon de prévision ({add_days(t, 1)} à {add_days(t, HORIZON)})")
    e = exp[d]
    lags = e["lags"]
    lines = []
    for x in {pid for (cid, pid) in {k for lag in lags for k in ix["hist"].get(lag, {})} if cid == client_id}:
        seen = [ix["hist"][lag][(client_id, x)] for lag in lags if (client_id, x) in ix["hist"].get(lag, {})]
        p = crud.products.get(x) or {}
        lines.append({
            "productId": x, "name": p.get("name", "?"), "unit": p.get("unit", ""), "usualQty": round3(statistics.median(seen)),
            "lastQty": round3(seen[0]), "expectedQty": round3(sum(seen) / max(len(lags), 1)), "times": len(seen), "outOf": len(lags),
            "active": p.get("active", True),
        })  # fmt: skip
    lines.sort(key=lambda l: (-l["times"], -l["expectedQty"]))
    orders = ix["knownOrders"].get((d, client_id), [])
    n = e["presence"].get(client_id, 0)
    return compact({
        "clientId": client_id, "name": client["name"], "date": d, "weekday": rg.JOURS[date.fromisoformat(d).weekday()],
        "ordersOn": n, "outOf": len(lags), "regular": n >= REGULAR,
        "alreadyOrdered": [{"orderId": o["id"], "number": o["number"], "status": o["status"]} for o in orders] or None,
        "lines": lines,
        "usual": [l for l in lines if l["times"] * 2 >= len(lags)],
    })  # fmt: skip


def expected_orders(d: str | None = None) -> Doc:
    """GET /api/forecast/expected-orders?date= — the regulars for a delivery day and whether their order is in.
    A regular ordered on at least 5 of the last 6 same weekdays. Default date: tomorrow."""
    t = today()
    exp, ix = _expected(), _index()
    d = d or add_days(t, 1)
    if d not in exp:
        raise bad_request("out_of_horizon", f"Date hors de l'horizon de prévision ({add_days(t, 1)} à {add_days(t, HORIZON)})")
    e = exp[d]
    prices = {p["id"]: p["price"] for p in crud.products.rows.values()}
    active = _active_clients()
    rows = []
    for cid, n in e["presence"].items():
        if n < REGULAR or cid not in active:
            continue
        client = crud.clients.get(cid) or {}
        value = sum(q * prices.get(pid, 0) for lag in e["lags"] for (c, pid), q in ix["hist"].get(lag, {}).items() if c == cid) / max(len(e["lags"]), 1)
        orders = ix["knownOrders"].get((d, cid), [])
        contact = (client.get("contacts") or [{}])[0]
        rows.append(compact({
            "clientId": cid, "name": client.get("name", "?"), "contact": contact.get("name"), "phone": contact.get("phone"),
            "salesRep": client.get("salesRep"), "ordersOn": n, "outOf": len(e["lags"]), "usualValue": round2(value),
            "ordered": bool(orders), "orderNumbers": [o["number"] for o in orders] or None,
        }))  # fmt: skip
    rows.sort(key=lambda r: (r["ordered"], -r["usualValue"]))
    waiting = [r for r in rows if not r["ordered"]]
    return {
        "date": d, "weekday": rg.JOURS[date.fromisoformat(d).weekday()], "regulars": len(rows), "ordered": len(rows) - len(waiting),
        "waiting": len(waiting), "waitingValue": round2(sum(r["usualValue"] for r in waiting)), "clients": rows,
    }  # fmt: skip


# ───────── Writes: draft purchase order from the sheet, early supplier calls ─────────


@transactional
def create_draft(ctx: Ctx, supplier_id: str) -> Doc:
    """POST /api/forecast/purchase-sheet/{supplierId}/draft — one draft purchase order with the proposed lines of this
    supplier (products that already have a draft waiting are left out). The buyer reviews and sends it."""
    supplier = crud.suppliers.require(supplier_id)
    lines = [
        r for r in _all()
        if r["supplier"].get("id") == supplier_id and r["status"] in ("appeler", "commander", "a_prevoir")
        and r["proposedQty"] > 0 and not r["draftPurchaseOrders"]
    ]  # fmt: skip
    if not lines:
        raise bad_request("nothing_to_order", f"Rien à commander chez {supplier['name']} d'après la prévision")
    po = purchasing.create_purchase_order(ctx, {
        "supplierId": supplier_id,
        "lines": [{"productId": r["productId"], "qty": r["proposedQty"]} for r in lines],
        "note": "Proposition d'achat (prévision) : " + " ; ".join(f"{r['shortName']} à commander {rg.fr_date(r['orderBy'])}" for r in lines),
    })  # fmt: skip
    return po


def _call_brief(r: Doc) -> Doc | None:
    """A supplier call brief with the same envelope as Le Régulateur's, so the same agent and the same
    POST /api/calls/{id}/supplier-answer handle it."""
    supplier = crud.suppliers.get(r["supplier"].get("id") or "")
    if not supplier or not r["firstShort"]:
        return None
    company = get_meta().get("company", "le grossiste")
    contact = (supplier.get("contacts") or [{}])[0]
    unit, name, first = r["unit"], r["shortName"], r["firstShort"]
    sent = next((x for x in r["incoming"] if x["supplierId"] == supplier["id"]), None)
    draft = next((x for x in r["draftPurchaseOrders"] if x["supplierId"] == supplier["id"]), None)
    usual = purchasing.purchase_price(supplier["id"], r["productId"])
    qty = r["proposedQty"]
    when = rg.fr_date(first["date"])
    left = "nous n'en aurons plus" if first["available"] < _min_unit(unit) else f"nous n'en aurons que {_say(first['available'], unit)}"
    why = f"{when}, d'après nos commandes habituelles, il nous faudra {_say(first['demand'], unit)} de {name}, et {left}"
    if draft and not sent:
        ask_qty = max(draft["qty"], qty)
        need = f"{why}. Vous pouvez nous en fournir {rg.fr_qty(ask_qty, unit)}, et pour quand ?"
    elif sent:
        need = (f"{why}. Vous nous confirmez les {rg.fr_qty(sent['qty'], unit)} pour {rg.fr_date(sent['expectedDate'])} ? "
                f"Et il nous en faudrait {rg.fr_qty(qty, unit)} de plus, dès {when} si possible.")  # fmt: skip
    else:
        need = f"{why}. Vous pouvez nous en livrer {rg.fr_qty(qty, unit)}, et pour quand ?"
    return {
        "kind": "supplier",
        "trigger": "forecast",
        "productId": r["productId"],
        "supplier": compact({
            "id": supplier["id"], "name": supplier["name"], "city": supplier.get("city"), "contact": contact.get("name"),
            "role": contact.get("role"), "phone": contact.get("phone"), "leadTimeDays": supplier.get("leadTimeDays"),
            "minOrderAmount": supplier.get("minOrderAmount"), "notes": supplier.get("notes"),
        }),  # fmt: skip
        "purchaseOrder": compact(sent) if sent else None,
        "draftPurchaseOrder": compact(draft) if draft else None,
        "shortage": compact({
            "productId": r["productId"], "name": r["name"], "shortName": name, "unit": unit,
            "demand": first["demand"], "freeNow": r["onHand"], "confirmedIncoming": round3(sum(x["qty"] for x in r["incoming"])),
            "gap": round3(r["need"] + r["lateShort"]), "clientsWaiting": 0,
            "reason": "Appel anticipé : il n'y a pas encore de rupture, c'est la prévision des ventes qui l'annonce. " + r["reason"],
        }),  # fmt: skip
        "forecast": {
            "firstShortDate": first["date"], "shortQty": first["qty"], "knownQty": first["known"], "forecastQty": first["forecast"],
            "orderBy": r["orderBy"], "coverUntil": r["coverUntil"], "status": r["status"], "statusLabel": r["statusLabel"], "valueAtRisk": r["valueAtRisk"],
            "expectedClients": r["expectedClients"],
        },  # fmt: skip
        "asks": compact({
            "confirmQty": sent["qty"] if sent else None,
            "confirmDate": sent["expectedDate"] if sent else None,
            "draftQty": max(draft["qty"], qty) if draft and not sent else None,
            "extraQty": qty if (sent or not draft) else None,
            "neededBy": first["date"],
            "latestArrival": rg.DEFAULT_ARRIVAL,  # on the dock by this hour to leave on that day's trucks (one hour of handling)
            "truckLeaves": rg.DEFAULT_DEPARTURE,
            "usualPrice": usual,
            "maxPrice": round2(usual * rg.PRICE_TOLERANCE),
        }),  # fmt: skip
        "score": 50,
        "opening": f"Bonjour{' ' + contact['name'].split()[0] if contact.get('name') else ''}, c'est {company}. Je vous appelle en avance : {need}",
    }


def _deserves_call(r: Doc, t: str) -> bool:
    """A phone call adds something when a normal order arrives too late, when the deadline is today,
    or when a draft purchase order has been waiting for the supplier's confirmation and the deadline is close."""
    if r["valueAtRisk"] < MIN_CALL_VALUE or not r["firstShort"]:
        return False
    if r["status"] in ("appeler", "commander"):
        return True
    return r["status"] == "a_prevoir" and bool(r["draftPurchaseOrders"]) and r["orderBy"] <= add_days(t, CALL_WINDOW)


@transactional
def plan_calls(ctx: Ctx) -> Doc:
    """POST /api/forecast/plan — add one early supplier call per product whose order deadline is today or tomorrow
    (or already passed). Open forecast calls are refreshed in place; a call already answered is never re-created;
    a call whose shortage disappeared (order received, product now handled by the shortage desk) is cancelled."""
    t = today()
    wanted = {r["productId"]: r for r in _all() if _deserves_call(r, t)}
    existing: dict[str, list[Doc]] = defaultdict(list)
    for c in crud.calls.rows.values():
        if c.get("trigger") == "forecast":
            existing[c["productId"]].append(c)
    created = refreshed = cancelled = 0
    for pid, r in wanted.items():
        mine = existing.get(pid, [])
        if any(c["status"] in ("done", "escalated") for c in mine):
            continue  # the supplier already answered
        brief = _call_brief(r)
        if not brief:
            continue
        current = next((c for c in mine if c["status"] in rg.OPEN_CALL), None)
        rg._upsert_call(current, brief)
        created += 0 if current else 1
        refreshed += 1 if current else 0
    for pid, mine in existing.items():
        if pid in wanted:
            continue
        for c in mine:
            if c["status"] in rg.OPEN_CALL:
                crud.calls.put({**c, "status": "cancelled", "updatedAt": now()})
                cancelled += 1
    calls = [c for c in rg.list_calls(status="open") if c.get("trigger") == "forecast"]
    log_event(ctx, "forecast.planned", "product", calls[0]["productId"] if calls else "-",
              f"Prévision : {len(calls)} appel(s) fournisseur anticipé(s) ({created} nouveau(x), {cancelled} annulé(s))")  # fmt: skip
    return {"created": created, "refreshed": refreshed, "cancelled": cancelled, "calls": calls}
