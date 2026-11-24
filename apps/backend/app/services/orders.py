"""Sales orders and their lifecycle:

    draft ──confirm──▶ confirmed ──prepare──▶ prepared ──deliver──▶ delivered ──invoice──▶ invoiced
      │                    │                      │
      └───────cancel───────┴────────cancel────────┘                (deliver also accepted from confirmed)

    draft ──submit──▶ to_validate ──confirm / validate (a person)──▶ confirmed        reject ──▶ cancelled

- The voice agent records, a person validates: its « confirm » only records the order « à valider » (to_validate), and a
  change it makes on an order already validated is applied but marked `pendingValidation` (what changed, what it was
  before) until a person validates or refuses it. An order « à valider » counts as committed for planning (stock
  reserved, promises, shortages): what waits for validation holds for whatever else waits for validation.
- confirm reserves stock (reservation is computed from order statuses, see stock.py) and puts the
  order on a route run.
- deliver consumes lots FEFO and writes stock movements.
Illegal transitions raise 409 {code: "invalid_transition"}.
"""

from __future__ import annotations

import uuid

from app import crud
from app.core.activity import Ctx, log_event, needs_person, now, today
from app.core.db import Doc, per_data_version, transactional
from app.core.listing import Key, ListQuery, apply_sort, count_by, respond, split_set, sum_of
from app.core.errors import bad_request, conflict
from app.core.utils import add_days, collate_key, compact, de, fmt_eur, fr_day, fr_num, js_str, normalize, round2, round3, total
from app.services import client_events, clients, invoices, pricing, routing
from app.services.stock import consume_fefo, fefo_lots, line_qty, stock_levels

STATUS_FR = {
    "draft": "brouillon",
    "to_validate": "à valider",
    "confirmed": "confirmée",
    "prepared": "préparée",
    "delivered": "livrée",
    "invoiced": "facturée",
    "cancelled": "annulée",
}


def _person_only(ctx: Ctx, what: str) -> None:
    if needs_person(ctx):
        raise conflict("human_validation_required", f"Seule une personne peut {what} : l'agent vocal enregistre, il ne valide pas.")


def _guard(order: Doc, allowed: list[str], action: str) -> None:
    """409 unless the order is in one of `allowed`."""
    if order["status"] not in allowed:
        expected = " ou ".join(STATUS_FR[s] for s in allowed)
        raise conflict(
            "invalid_transition",
            f"Impossible {de(action)} la commande {order['number']} : elle est {STATUS_FR[order['status']]} (attendu : {expected})",
        )


def _total_ht(lines: list[Doc]) -> float:
    return round2(total(line_qty(l) * l["unitPrice"] for l in lines))


def _total_ttc(lines: list[Doc]) -> float:
    def vat(product_id: str) -> float:
        p = crud.products.get(product_id)
        return p["vatRate"] if p else 0.055

    return round2(total(line_qty(l) * l["unitPrice"] * (1 + vat(l["productId"])) for l in lines))


def _save(order: Doc) -> Doc:
    """Save an order, recomputing its total."""
    return crud.orders.put({**order, "totalHt": _total_ht(order["lines"])})


# ───────── Reads ─────────


def order_summary(o: Doc) -> Doc:
    client = crud.clients.get(o["clientId"])
    summary = {k: v for k, v in o.items() if k != "lines"}
    return {**summary, "clientName": client["name"] if client else "?", "lineCount": len(o["lines"])}


def _client_name(client_id: str) -> str:
    c = crud.clients.get(client_id)
    return c["name"] if c else "?"


@per_data_version
def orders_newest_first() -> list[Doc]:
    """Every order, newest delivery date first (ties: newest created first). Cached until the next write."""
    return sorted(crud.orders.rows.values(), key=lambda o: (o["deliveryDate"], o["createdAt"]), reverse=True)


ORDER_SORTS: dict[str, Key] = {
    "number": lambda o: o["number"],
    "client": lambda o: collate_key(_client_name(o["clientId"])),
    "date": lambda o: o["deliveryDate"],
    "createdAt": lambda o: o["createdAt"],
    "lines": lambda o: len(o["lines"]),
    "total": lambda o: o["totalHt"],
    "status": lambda o: o["status"],
}


def list_orders(lq: ListQuery, status: str | None = None, client_id: str | None = None, date: str | None = None,
                q: str | None = None, source: str | None = None, ids: str | None = None) -> list[Doc] | Doc:  # fmt: skip
    """GET /api/orders — newest delivery date first. Filters on the stored orders, sort, slice, then build the
    summaries of the page. Envelope extras: counts per status (all filters but status), sums.totalHt."""
    statuses, sources, wanted = split_set(status), split_set(source), split_set(ids)
    nq = normalize(q) if q else None
    names: dict[str, str] = {}

    def matches_q(o: Doc) -> bool:
        cid = o["clientId"]
        if cid not in names:
            names[cid] = normalize(_client_name(cid))
        return nq in f"{normalize(o['number'])} {names[cid]}"

    candidates = [o for o in orders_newest_first() if o["id"] in wanted] if wanted and len(wanted) > 50 else (
        sorted((crud.orders.rows[i] for i in wanted if i in crud.orders.rows), key=lambda o: (o["deliveryDate"], o["createdAt"]), reverse=True)
        if wanted else orders_newest_first()
    )
    base = [
        o for o in candidates
        if (not client_id or o["clientId"] == client_id)
        and (not date or o["deliveryDate"] == date)
        and (not sources or o.get("source") in sources)
        and (not nq or matches_q(o))
    ]  # fmt: skip
    # « à valider » = the orders waiting for a person, and the validated ones the voice agent changed since
    flagged = "to_validate" in statuses if statuses else False
    rows = [o for o in base if o["status"] in statuses or (flagged and o.get("pendingValidation"))] if statuses else base
    rows = apply_sort(rows, lq, ORDER_SORTS)

    def counts() -> dict[str, int]:
        out = count_by(base, lambda o: o["status"])
        changed = sum(1 for o in base if o.get("pendingValidation") and o["status"] != "to_validate")
        return {**out, "to_validate": out.get("to_validate", 0) + changed} if changed else out

    return respond(rows, lq, order_summary, lambda: {
        "counts": counts(),
        "sums": sum_of(rows, totalHt=lambda o: o["totalHt"]),
    })


def order_warnings(order: Doc) -> list[Doc]:
    """Non-blocking business warnings for an order still in progress.
    Stock is checked against availability WITHOUT this order's own reservation."""
    if order["status"] not in ("draft", "to_validate", "confirmed", "prepared"):
        return []
    warnings: list[Doc] = []
    client = crud.clients.require(order["clientId"])

    if client["status"] == "blocked":
        warnings.append({"code": "client_blocked", "message": f"Le client {client['name']} est bloqué"})
    if client["creditLimit"] > 0:
        outstanding = clients.client_balances(client["id"])["outstanding"]
        exposure = round2(outstanding + _total_ttc(order["lines"]))
        if exposure > client["creditLimit"]:
            warnings.append({
                "code": "credit_limit",
                "message": f"Plafond de crédit dépassé : encours {fmt_eur(outstanding)} + cette commande = {fmt_eur(exposure)} TTC "
                f"pour un plafond de {fmt_eur(client['creditLimit'])}",
            })  # fmt: skip
    if not routing.zone_served_on(client["zone"], order["deliveryDate"]):
        warnings.append({"code": "no_route", "message": f"Aucune tournée ne dessert la zone « {client['zone']} » {fr_day(order['deliveryDate'])}"})

    levels = stock_levels(order["id"])
    demand: dict[str, float] = {}
    for l in order["lines"]:
        demand[l["productId"]] = demand.get(l["productId"], 0) + line_qty(l)
    for product_id, qty in demand.items():
        p = crud.products.get(product_id)
        name = p["name"] if p else product_id
        available = levels[product_id]["available"] if product_id in levels else 0
        if available < qty:
            warnings.append({
                "code": "insufficient_stock",
                "productId": product_id,
                "message": f"Stock insuffisant pour {name} : {fr_num(round3(max(0, available)))} {p['unit'] if p else ''} "
                f"disponible(s) pour {fr_num(qty)} demandé(s)",
            })  # fmt: skip
        # The lot FEFO would pick first expires the day after delivery or sooner.
        lots = fefo_lots(product_id)
        if lots and lots[0]["expiresAt"] <= add_days(order["deliveryDate"], 1):
            warnings.append({
                "code": "expiring_soon",
                "productId": product_id,
                "message": f"{name} : le lot {lots[0]['id']} expire {fr_day(lots[0]['expiresAt'])}",
            })  # fmt: skip
    for l in order["lines"]:
        p = crud.products.get(l["productId"])
        if p and l["unitPrice"] < p["cost"]:
            warnings.append({
                "code": "price_below_cost",
                "productId": p["id"],
                "message": f"{p['name']} vendu {fmt_eur(l['unitPrice'])} sous le coût d'achat ({fmt_eur(p['cost'])})",
            })  # fmt: skip
    return warnings


def order_detail(id: str) -> Doc:
    order = crud.orders.require(id)
    levels = stock_levels()
    inv = crud.invoices.get(order["invoiceId"]) if order.get("invoiceId") else None
    lines = []
    for l in order["lines"]:
        p = crud.products.get(l["productId"])
        level = levels.get(l["productId"])
        lines.append({**l, "productName": p["name"] if p else "?", "unit": p["unit"] if p else "", "available": level["available"] if level else 0})
    return {
        **order,
        "client": crud.clients.require(order["clientId"]),
        "lines": lines,
        "warnings": order_warnings(order),
        **({"invoice": invoices.invoice_summary(inv)} if inv else {}),
    }


# ───────── Writes ─────────


def _build_line(client_id: str, input: Doc) -> Doc:
    product = crud.products.require(input["productId"])
    if not product["active"]:
        raise bad_request("product_inactive", f"Le produit {product['name']} n'est plus actif")
    if not input["qty"] > 0:
        raise bad_request("invalid_qty", "La quantité doit être positive")
    unit_price = input.get("unitPrice")
    if unit_price is None:
        unit_price = pricing.price_for(client_id, product["id"], input["qty"])
    return {
        "id": f"lin_{uuid.uuid4().hex[:8]}",
        "productId": product["id"],
        "qty": input["qty"],
        "unitPrice": round2(unit_price),
        **({"note": input["note"]} if input.get("note") else {}),
        **({"substituteFor": input["substituteFor"]} if input.get("substituteFor") else {}),
    }


@transactional
def create_order(ctx: Ctx, input: Doc) -> Doc:
    client = crud.clients.require(input["clientId"])
    t = today()
    order = {
        "id": crud.orders.next_id("ord_"),
        "number": crud.orders.next_number("CMD", t[:4]),
        "clientId": client["id"],
        "status": "draft",
        "source": input.get("source") or ("voice_agent" if ctx.actor == "voice_agent" else "manual"),
        "deliveryDate": input.get("deliveryDate") or clients.next_delivery_date(client),
        "lines": [_build_line(client["id"], l) for l in input.get("lines") or []],
        "totalHt": 0,
        **({"note": input["note"]} if input.get("note") else {}),
        "createdAt": now(),
        "createdBy": ctx.actor_name or ctx.actor,
    }
    saved = _save(order)
    log_event(ctx, "order.created", "order", order["id"],
              f"Commande {order['number']} créée pour {client['name']} (livraison {order['deliveryDate']}, {len(order['lines'])} ligne(s))")  # fmt: skip
    return order_detail(saved["id"])


@transactional
def update_order(ctx: Ctx, id: str, patch: Doc) -> Doc:
    order = crud.orders.require(id)
    _guard(order, ["draft", "to_validate", "confirmed"], "modifier")
    updated = _save({**order, **patch})
    # A confirmed order moving date must move to the right route run.
    if order["status"] == "confirmed" and patch.get("deliveryDate") and patch["deliveryDate"] != order["deliveryDate"]:
        run_id = routing.attach_order(updated)
        rest = {k: v for k, v in updated.items() if k != "routeRunId"}
        updated = crud.orders.put({**rest, "routeRunId": run_id} if run_id else rest)
    what = []
    if patch.get("deliveryDate"):
        what.append(f"livraison le {patch['deliveryDate']}")
    if "note" in patch:
        what.append("note")
    flag_pending(ctx, id, f"Commande modifiée ({', '.join(what)})", snapshot(order))
    log_event(ctx, "order.updated", "order", id, f"Commande {order['number']} modifiée ({', '.join(what)})")
    return order_detail(id)


@transactional
def add_line(ctx: Ctx, id: str, input: Doc) -> Doc:
    order = crud.orders.require(id)
    _guard(order, ["draft", "to_validate", "confirmed"], "ajouter une ligne à")
    line = _build_line(order["clientId"], input)
    _save({**order, "lines": [*order["lines"], line]})
    p = crud.products.require(line["productId"])
    flag_pending(ctx, id, f"{js_str(line['qty'])} {p['unit']} de {p['name']} ajouté(s)", snapshot(order))
    log_event(ctx, "order.line_added", "order", id, f"{js_str(line['qty'])} {p['unit']} de {p['name']} ajouté(s) à {order['number']}")
    return order_detail(id)


@transactional
def update_line(ctx: Ctx, id: str, line_id: str, patch: Doc) -> Doc:
    order = crud.orders.require(id)
    line = next((l for l in order["lines"] if l["id"] == line_id), None)
    if not line:
        raise bad_request("unknown_line", f"Ligne {line_id} introuvable sur {order['number']}")
    # Once picked, only the prepared quantity and the note can change.
    only_prep = all(k in ("preparedQty", "note") for k in patch)
    _guard(order, ["draft", "to_validate", "confirmed", "prepared"] if only_prep else ["draft", "to_validate", "confirmed"], "modifier une ligne de")
    updated = {**line, **patch}
    if patch.get("productId") and patch["productId"] != line["productId"]:
        rebuilt = _build_line(order["clientId"], {"productId": patch["productId"], "qty": patch.get("qty", line["qty"]), "unitPrice": patch.get("unitPrice")})
        updated = {**updated, "productId": rebuilt["productId"], "unitPrice": rebuilt["unitPrice"]}
    if not updated["qty"] > 0:
        raise bad_request("invalid_qty", "La quantité doit être positive")
    if updated.get("preparedQty") is not None and updated["preparedQty"] < 0:
        raise bad_request("invalid_qty", "Quantité préparée négative")
    updated["unitPrice"] = round2(updated["unitPrice"])
    _save({**order, "lines": [updated if l["id"] == line_id else l for l in order["lines"]]})
    p = crud.products.get(updated["productId"])
    flag_pending(ctx, id, f"Ligne {p['name'] if p else updated['productId']} modifiée ({js_str(updated['qty'])} {p['unit'] if p else ''})", snapshot(order))
    log_event(ctx, "order.line_updated", "order", id, f"Ligne {p['name'] if p else updated['productId']} modifiée sur {order['number']}")
    return order_detail(id)


@transactional
def delete_line(ctx: Ctx, id: str, line_id: str) -> Doc:
    order = crud.orders.require(id)
    _guard(order, ["draft", "to_validate", "confirmed"], "retirer une ligne de")
    line = next((l for l in order["lines"] if l["id"] == line_id), None)
    if not line:
        raise bad_request("unknown_line", f"Ligne {line_id} introuvable sur {order['number']}")
    if order["status"] in ("to_validate", "confirmed") and len(order["lines"]) == 1:
        raise conflict("empty_order", f"Impossible de retirer la dernière ligne de {order['number']} {STATUS_FR[order['status']]} : annulez la commande")
    _save({**order, "lines": [l for l in order["lines"] if l["id"] != line_id]})
    p = crud.products.get(line["productId"])
    flag_pending(ctx, id, f"{p['name'] if p else line['productId']} retiré", snapshot(order))
    log_event(ctx, "order.line_removed", "order", id, f"{p['name'] if p else line['productId']} retiré de {order['number']}")
    return order_detail(id)


@transactional
def submit_order(ctx: Ctx, id: str) -> Doc:
    """draft → to_validate: recorded, waiting for a person. It counts as committed for planning (stock reserved,
    promises, shortages) but is on no route and cannot be prepared until a person validates it."""
    order = crud.orders.require(id)
    _guard(order, ["draft"], "enregistrer")
    if not order["lines"]:
        raise conflict("empty_order", f"La commande {order['number']} n'a aucune ligne")
    _save({**order, "status": "to_validate", "submittedAt": now(), "submittedBy": ctx.actor_name or ctx.actor})
    detail = order_detail(id)
    warn = f" — {len(detail['warnings'])} alerte(s)" if detail["warnings"] else ""
    log_event(ctx, "order.submitted", "order", id,
              f"Commande {order['number']} enregistrée pour {detail['client']['name']} ({fmt_eur(detail['totalHt'])} HT) : à valider{warn}")  # fmt: skip
    return detail


@transactional
def confirm_order(ctx: Ctx, id: str) -> Doc:
    """draft | to_validate → confirmed, by a person. Warnings never block; they are returned on the detail.
    The voice agent cannot confirm: asked by it, this only records the order « à valider » (submit_order)."""
    order = crud.orders.require(id)
    if needs_person(ctx):
        return order_detail(id) if order["status"] == "to_validate" else submit_order(ctx, id)
    _guard(order, ["draft", "to_validate"], "confirmer")
    if not order["lines"]:
        raise conflict("empty_order", f"La commande {order['number']} n'a aucune ligne")
    waited = order["status"] == "to_validate"
    stamp = {"validatedAt": now(), "validatedBy": ctx.actor_name or ctx.actor} if waited else {}
    confirmed = _save({**order, "status": "confirmed", "confirmedAt": now(), **stamp})
    run_id = routing.attach_order(confirmed)
    if run_id:
        crud.orders.put({**confirmed, "routeRunId": run_id})
    detail = order_detail(id)
    warn = f" — {len(detail['warnings'])} alerte(s)" if detail["warnings"] else ""
    log_event(ctx, "order.confirmed", "order", id,
              f"Commande {order['number']} {'validée' if waited else 'confirmée'} pour {detail['client']['name']} ({fmt_eur(detail['totalHt'])} HT){warn}")  # fmt: skip
    if waited:
        _tell_client(ctx, crud.orders.require(id), accepted=True)
    return detail


# ───────── What the voice agent wrote, waiting for a person ─────────


def snapshot(order: Doc) -> Doc:
    """What a person had validated on an order, kept so that a refused change can be undone."""
    return {k: order[k] for k in ("status", "lines", "deliveryDate", "note", "routeRunId") if k in order}


def pending_count(order: Doc | None) -> int:
    return len(((order or {}).get("pendingValidation") or {}).get("changes") or [])


def flag_pending(ctx: Ctx, order_id: str, text: str, before: Doc | None = None, keep: int | None = None) -> None:
    """The voice agent changed an order a person had already validated (confirmed or prepared; `before` = snapshot() of
    it taken before the change). The change is applied, so planning sees it, and the order is marked « modification à
    valider ». Nothing to do for a draft or an order « à valider »: the whole order waits for a person anyway.
    Every write below calls it (whatever path the agent took, the order is marked); a service that makes several writes
    for one request of the caller passes `keep` = pending_count() before them, so that its own sentence replaces theirs."""
    if not needs_person(ctx) or not text:
        return
    o = crud.orders.get(order_id)
    if not o:
        return
    pending = o.get("pendingValidation")
    if not pending:
        if ((before or {}).get("status") or o["status"]) not in ("confirmed", "prepared"):
            return
        pending = compact({"since": now(), "by": ctx.actor_name or "Agent vocal", "changes": [], "before": before})
    earlier = pending["changes"] if keep is None else pending["changes"][:keep]
    _save({**o, "pendingValidation": {**pending, "changes": [*earlier, text[:1].upper() + text[1:]]}})


def _tell_client(ctx: Ctx, order: Doc, accepted: bool, changes: list[str] | None = None) -> None:
    """The agent told the caller he would hear from us once a person had decided: leave that message to pass on in the
    client's history (open until someone has told him). The ERP sends nothing by itself."""
    client = crud.clients.get(order["clientId"])
    if not client:
        return
    verdict = "validée" if accepted else "refusée"
    what = "modification" if changes else "commande"

    def said(l: Doc) -> str:
        p = crud.products.get(l["productId"]) or {"name": l["productId"], "unit": ""}
        return f"{fr_num(line_qty(l))} {p['unit']} de {p['name']}"

    detail = " ; ".join(c.rstrip(".") for c in changes) if changes else ", ".join(said(l) for l in order["lines"]) or "aucune ligne"
    client_events.create_client_event(ctx, client["id"], {
        "type": "note",
        "title": f"À prévenir : {what} {verdict} ({order['number']})",
        "description": f"{what.capitalize()} (livraison {fr_day(order['deliveryDate'])}) {verdict} par {ctx.actor_name or 'l’équipe'} : {detail}. "
                       "L'agent vocal a dit au client qu'il serait prévenu : le lui confirmer.",
        "status": "open", "orderId": order["id"], "tags": ["a-prevenir", "validation"],
    })  # fmt: skip


@transactional
def validate_order(ctx: Ctx, id: str) -> Doc:
    """POST /api/orders/{id}/validate — a person accepts what the voice agent recorded: an order « à valider » is
    confirmed; a change made by the agent on an order already validated is kept. The client is to be told."""
    _person_only(ctx, "valider une commande")
    order = crud.orders.require(id)
    if order["status"] == "to_validate":
        return confirm_order(ctx, id)
    pending = order.get("pendingValidation")
    if not pending:
        raise conflict("nothing_to_validate", f"Rien à valider sur la commande {order['number']}")
    kept = _save({**{k: v for k, v in order.items() if k != "pendingValidation"}, "validatedAt": now(), "validatedBy": ctx.actor_name or ctx.actor})
    log_event(ctx, "order.validated", "order", id, f"Modification de {order['number']} validée : {' ; '.join(pending['changes'])}")
    _tell_client(ctx, kept, accepted=True, changes=pending["changes"])
    return order_detail(id)


@transactional
def reject_order(ctx: Ctx, id: str, reason: str | None = None) -> Doc:
    """POST /api/orders/{id}/reject — a person refuses what the voice agent recorded: an order « à valider » is
    cancelled; a change made by the agent is undone (the order goes back to what it was). The client is to be told."""
    _person_only(ctx, "refuser une commande")
    order = crud.orders.require(id)
    pending = order.get("pendingValidation")
    why = f" ({reason})" if reason else ""
    if order["status"] == "to_validate":
        refused = _save({**order, "status": "cancelled", "rejectedAt": now(), "rejectedBy": ctx.actor_name or ctx.actor})
        log_event(ctx, "order.rejected", "order", id, f"Commande {order['number']} refusée{why} : annulée")
        _tell_client(ctx, refused, accepted=False)
        return order_detail(id)
    if not pending:
        raise conflict("nothing_to_validate", f"Rien à valider sur la commande {order['number']}")
    before = pending.get("before")
    if not before:
        raise conflict("cannot_undo", f"La modification de {order['number']} ne peut pas être défaite automatiquement : corrigez la commande, puis validez")
    rest = {k: v for k, v in order.items() if k not in ("pendingValidation", "note", "routeRunId")}
    restored = _save({**rest, **before})
    if restored["status"] == "confirmed":  # an order the agent had cancelled left its route: put it back
        run_id = routing.attach_order(restored)
        if run_id:
            crud.orders.put({**restored, "routeRunId": run_id})
    log_event(ctx, "order.rejected", "order", id, f"Modification de {order['number']} refusée{why} : la commande revient à ce qu'elle était")
    _tell_client(ctx, crud.orders.require(id), accepted=False, changes=pending["changes"])
    return order_detail(id)


@transactional
def prepare_order(ctx: Ctx, id: str, prepared: list[Doc] | None = None) -> Doc:
    """confirmed → prepared. Lines not listed are considered picked exactly as ordered."""
    order = crud.orders.require(id)
    _guard(order, ["confirmed"], "préparer")
    by_line = {p["lineId"]: p["preparedQty"] for p in prepared or []}
    for line_id in by_line:
        if not any(l["id"] == line_id for l in order["lines"]):
            raise bad_request("unknown_line", f"Ligne {line_id} introuvable sur {order['number']}")
    lines = [{**l, "preparedQty": by_line.get(l["id"], line_qty(l))} for l in order["lines"]]
    _save({**order, "lines": lines, "status": "prepared"})
    log_event(ctx, "order.prepared", "order", id, f"Commande {order['number']} préparée ({fmt_eur(_total_ht(lines))} HT)")
    return order_detail(id)


@transactional
def deliver_order(ctx: Ctx, id: str) -> Doc:
    """confirmed|prepared → delivered: stock leaves the warehouse, FEFO."""
    order = crud.orders.require(id)
    _guard(order, ["confirmed", "prepared"], "livrer")
    lines = [{**l, "preparedQty": line_qty(l)} for l in order["lines"]]
    shortages = []
    for l in lines:
        missing = consume_fefo(l["productId"], l["preparedQty"], "sale", {"refType": "order", "refId": order["id"]})
        if missing > 0:
            p = crud.products.get(l["productId"])
            shortages.append(f"{p['name'] if p else l['productId']} ({js_str(missing)} manquant)")
    delivered = _save({**order, "lines": lines, "status": "delivered", "deliveredAt": now()})
    routing.mark_stop_delivered(delivered)
    client = crud.clients.get(order["clientId"])
    extra = f" — stock physique insuffisant : {', '.join(shortages)}" if shortages else ""
    log_event(ctx, "order.delivered", "order", id, f"Commande {order['number']} livrée à {client['name'] if client else '?'}{extra}")
    return order_detail(id)


@transactional
def invoice_from_order(ctx: Ctx, id: str) -> Doc:
    """delivered → invoiced. Returns the invoice detail."""
    order = crud.orders.require(id)
    inv = invoices.invoice_order(ctx, order)
    return invoices.invoice_detail(inv["id"])


@transactional
def cancel_order(ctx: Ctx, id: str) -> Doc:
    """draft|to_validate|confirmed|prepared → cancelled. The reservation disappears with the status; the stop leaves its run."""
    order = crud.orders.require(id)
    _guard(order, ["draft", "to_validate", "confirmed", "prepared"], "annuler")
    cancelled = _save({**order, "status": "cancelled"})
    routing.detach_order(cancelled)
    crud.orders.put({k: v for k, v in cancelled.items() if k != "routeRunId"})
    flag_pending(ctx, id, "Commande annulée", snapshot(order))
    log_event(ctx, "order.cancelled", "order", id, f"Commande {order['number']} annulée")
    return order_detail(id)
