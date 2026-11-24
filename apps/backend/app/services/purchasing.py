"""Purchase orders (commandes fournisseur):

    draft ──send──▶ sent ──receive──▶ partially_received ──receive──▶ received
    draft | sent | partially_received ──cancel──▶ cancelled (lots already received stay in stock)

    draft ──submit──▶ to_validate ──send / validate (a person)──▶ sent        reject ──▶ cancelled

The voice agent records, a person validates: its « send » only records the purchase order « à valider » (to_validate),
and what it changes on an order already sent is applied but marked `pendingValidation` until a person validates or
refuses it. A purchase order « à valider » counts as expected supply for planning (promises, shortages, forecast).

Each receipt creates one Lot per line received (expiry = today + product.shelfLifeDays) + a "receipt"
movement. Lines are editable in draft only; expectedDate/note in draft or sent. A draft may have no
lines (sending needs ≥ 1).
"""

from __future__ import annotations

import uuid

from app import crud
from app.core.activity import Ctx, log_event, needs_person, now, today
from app.core.db import Doc, per_data_version, transactional
from app.core.listing import Key, ListQuery, apply_sort, count_by, respond, split_set, sum_of
from app.core.errors import bad_request, conflict
from app.core.utils import add_days, cmp, collate_key, compact, de, fmt_eur, fr_day, fr_num, js_round, js_str, normalize, round2, round3, sort_by, total
from app.services import clients, supplier_events
from app.services.stock import add_lot

STATUS_FR = {
    "draft": "brouillon",
    "to_validate": "à valider",
    "sent": "envoyée",
    "partially_received": "partiellement reçue",
    "received": "reçue",
    "cancelled": "annulée",
}


def _guard(po: Doc, allowed: list[str], action: str) -> None:
    if po["status"] not in allowed:
        expected = " ou ".join(STATUS_FR[s] for s in allowed)
        raise conflict(
            "invalid_transition",
            f"Impossible {de(action)} {po['number']} : elle est {STATUS_FR[po['status']]} (attendu : {expected})",
        )


def _po_total(lines: list[Doc]) -> float:
    return round2(total(l["qty"] * l["unitPrice"] for l in lines))


def _save(po: Doc) -> Doc:
    """Save a purchase order, recomputing its total."""
    return crud.purchase_orders.put({**po, "totalHt": _po_total(po["lines"])})


def po_warnings(po: Doc) -> list[Doc]:
    """Non-blocking warnings for a purchase order still editable (draft/à valider/sent)."""
    if po["status"] not in ("draft", "to_validate", "sent"):
        return []
    supplier = crud.suppliers.get(po["supplierId"])
    if not supplier:
        return []
    warnings: list[Doc] = []
    po_total = _po_total(po["lines"])
    if po["lines"] and supplier["minOrderAmount"] > 0 and po_total < supplier["minOrderAmount"]:
        warnings.append({
            "code": "below_min_order",
            "message": f"Commande sous le minimum de {supplier['name']} : {fmt_eur(po_total)} HT pour un minimum de {fmt_eur(supplier['minOrderAmount'])}",
        })  # fmt: skip
    for l in po["lines"]:
        p = crud.products.get(l["productId"])
        name = p["name"] if p else l["productId"]
        sp = crud.supplier_prices.get(f"{supplier['id']}|{l['productId']}")
        if not sp:
            warnings.append({"code": "not_in_supplier_catalog", "productId": l["productId"], "message": f"{name} n'est pas au catalogue de {supplier['name']}"})
        elif l["unitPrice"] > sp["price"] * 1.1:
            pct = js_round((l["unitPrice"] / sp["price"] - 1) * 100)
            warnings.append({
                "code": "price_above_usual",
                "productId": l["productId"],
                "message": f"{name} acheté {fmt_eur(l['unitPrice'])}, soit +{pct} % au-dessus du prix habituel de {supplier['name']} ({fmt_eur(sp['price'])})",
            })  # fmt: skip
    return warnings


def po_summary(po: Doc) -> Doc:
    supplier = crud.suppliers.get(po["supplierId"])
    summary = {k: v for k, v in po.items() if k != "lines"}
    return {**summary, "supplierName": supplier["name"] if supplier else "?", "lineCount": len(po["lines"])}


def _supplier_name(supplier_id: str) -> str:
    s = crud.suppliers.get(supplier_id)
    return s["name"] if s else "?"


@per_data_version
def pos_newest_first() -> list[Doc]:
    return sorted(crud.purchase_orders.rows.values(), key=lambda po: po["createdAt"], reverse=True)


PO_SORTS: dict[str, Key] = {
    "number": lambda po: po["number"],
    "supplier": lambda po: collate_key(_supplier_name(po["supplierId"])),
    "date": lambda po: po.get("expectedDate"),
    "createdAt": lambda po: po["createdAt"],
    "lines": lambda po: len(po["lines"]),
    "total": lambda po: po["totalHt"],
    "status": lambda po: po["status"],
}


def list_purchase_orders(lq: ListQuery, status: str | None = None, supplier_id: str | None = None,
                         date: str | None = None, q: str | None = None) -> list[Doc] | Doc:  # fmt: skip
    """GET /api/purchase-orders — newest first. Envelope extras: counts per status (ignoring `status`), sums.totalHt."""
    statuses = split_set(status)
    nq = normalize(q) if q else None
    base = [
        po for po in pos_newest_first()
        if (not supplier_id or po["supplierId"] == supplier_id)
        and (not date or po.get("expectedDate") == date)
        and (not nq or nq in f"{normalize(po['number'])} {normalize(_supplier_name(po['supplierId']))}")
    ]  # fmt: skip
    # « à valider » = the purchase orders waiting for a person, and the sent ones the voice agent changed since
    flagged = "to_validate" in statuses if statuses else False
    rows = [po for po in base if po["status"] in statuses or (flagged and po.get("pendingValidation"))] if statuses else base
    rows = apply_sort(rows, lq, PO_SORTS)

    def counts() -> dict[str, int]:
        out = count_by(base, lambda po: po["status"])
        changed = sum(1 for po in base if po.get("pendingValidation") and po["status"] != "to_validate")
        return {**out, "to_validate": out.get("to_validate", 0) + changed} if changed else out

    return respond(rows, lq, po_summary, lambda: {
        "counts": counts(),
        "sums": sum_of(rows, totalHt=lambda po: po["totalHt"]),
    })


def po_detail(id: str) -> Doc:
    po = crud.purchase_orders.require(id)
    lines = []
    for l in po["lines"]:
        p = crud.products.get(l["productId"])
        lines.append({**l, "productName": p["name"] if p else "?", "unit": p["unit"] if p else ""})
    return {
        **po,
        "supplier": crud.suppliers.require(po["supplierId"]),
        "lines": lines,
        "lots": crud.lots.filter(lambda lot: lot.get("purchaseOrderId") == id),
        "warnings": po_warnings(po),
    }


def purchase_price(supplier_id: str, product_id: str) -> float:
    """Purchase price: supplier price list > product reference cost."""
    sp = crud.supplier_prices.get(f"{supplier_id}|{product_id}")
    return sp["price"] if sp else crud.products.require(product_id)["cost"]


def _build_line(supplier_id: str, input: Doc) -> Doc:
    crud.products.require(input["productId"])
    if not input["qty"] > 0:
        raise bad_request("invalid_qty", "La quantité doit être positive")
    unit_price = input.get("unitPrice")
    if unit_price is not None and unit_price < 0:
        raise bad_request("invalid_price", "Le prix doit être positif")
    return {
        "id": f"pol_{uuid.uuid4().hex[:8]}",
        "productId": input["productId"],
        "qty": input["qty"],
        "unitPrice": round2(unit_price if unit_price is not None else purchase_price(supplier_id, input["productId"])),
        "receivedQty": 0,
    }


@transactional
def create_purchase_order(ctx: Ctx, input: Doc) -> Doc:
    """Creates a draft. `lines` may be empty (draft started right after picking the supplier)."""
    supplier = crud.suppliers.require(input["supplierId"])
    lines = [_build_line(supplier["id"], l) for l in input.get("lines") or []]
    t = today()
    po = {
        "id": crud.purchase_orders.next_id("po_"),
        "number": crud.purchase_orders.next_number("ACH", t[:4]),
        "supplierId": supplier["id"],
        "status": "draft",
        "expectedDate": input.get("expectedDate") or add_days(t, supplier["leadTimeDays"]),
        "lines": lines,
        "totalHt": 0,
        "createdAt": now(),
        **({"note": input["note"]} if input.get("note") else {}),
    }
    saved = _save(po)
    below = lines and saved["totalHt"] < supplier["minOrderAmount"]
    min_note = f" (sous le minimum de {fmt_eur(supplier['minOrderAmount'])})" if below else ""
    log_event(ctx, "purchase_order.created", "purchase_order", po["id"],
              f"Commande fournisseur {po['number']} créée chez {supplier['name']} ({len(lines)} ligne(s), {fmt_eur(saved['totalHt'])} HT){min_note}")  # fmt: skip
    return po_detail(po["id"])


@transactional
def update_purchase_order(ctx: Ctx, id: str, patch: Doc) -> Doc:
    po = crud.purchase_orders.require(id)
    _guard(po, ["draft", "to_validate", "sent"], "modifier")
    _save({**po, **patch})
    what = []
    if patch.get("expectedDate"):
        what.append(f"livraison attendue le {patch['expectedDate']}")
    if "note" in patch:
        what.append("note")
    flag_pending(ctx, id, f"Commande modifiée ({', '.join(what) or 'aucun changement'})", snapshot(po))
    log_event(ctx, "purchase_order.updated", "purchase_order", id,
              f"Commande fournisseur {po['number']} modifiée ({', '.join(what) or 'aucun changement'})")  # fmt: skip
    return po_detail(id)


@transactional
def add_purchase_line(ctx: Ctx, id: str, input: Doc) -> Doc:
    po = crud.purchase_orders.require(id)
    _guard(po, ["draft", "to_validate"], "ajouter une ligne à")
    line = _build_line(po["supplierId"], input)
    _save({**po, "lines": [*po["lines"], line]})
    p = crud.products.require(line["productId"])
    log_event(ctx, "purchase_order.line_added", "purchase_order", id,
              f"{js_str(line['qty'])} {p['unit']} de {p['name']} ajouté(s) à {po['number']} ({fmt_eur(line['unitPrice'])})")  # fmt: skip
    return po_detail(id)


@transactional
def update_purchase_line(ctx: Ctx, id: str, line_id: str, patch: Doc) -> Doc:
    po = crud.purchase_orders.require(id)
    _guard(po, ["draft", "to_validate"], "modifier une ligne de")
    line = next((l for l in po["lines"] if l["id"] == line_id), None)
    if not line:
        raise bad_request("unknown_line", f"Ligne {line_id} introuvable sur {po['number']}")
    updated = {**line, **({"qty": patch["qty"]} if "qty" in patch else {})}
    if patch.get("productId") and patch["productId"] != line["productId"]:
        rebuilt = _build_line(po["supplierId"], {"productId": patch["productId"], "qty": updated["qty"], "unitPrice": patch.get("unitPrice")})
        updated = {**updated, "productId": rebuilt["productId"], "unitPrice": rebuilt["unitPrice"]}
    elif "unitPrice" in patch:
        updated["unitPrice"] = patch["unitPrice"]
    if not updated["qty"] > 0:
        raise bad_request("invalid_qty", "La quantité doit être positive")
    if updated["unitPrice"] < 0:
        raise bad_request("invalid_price", "Le prix doit être positif")
    updated["unitPrice"] = round2(updated["unitPrice"])
    _save({**po, "lines": [updated if l["id"] == line_id else l for l in po["lines"]]})
    p = crud.products.get(updated["productId"])
    log_event(ctx, "purchase_order.line_updated", "purchase_order", id,
              f"Ligne {p['name'] if p else updated['productId']} modifiée sur {po['number']} "
              f"({js_str(updated['qty'])} {p['unit'] if p else ''} à {fmt_eur(updated['unitPrice'])})")  # fmt: skip
    return po_detail(id)


@transactional
def delete_purchase_line(ctx: Ctx, id: str, line_id: str) -> Doc:
    """Removing the last line is allowed: a draft may be empty."""
    po = crud.purchase_orders.require(id)
    _guard(po, ["draft", "to_validate"], "retirer une ligne de")
    line = next((l for l in po["lines"] if l["id"] == line_id), None)
    if not line:
        raise bad_request("unknown_line", f"Ligne {line_id} introuvable sur {po['number']}")
    _save({**po, "lines": [l for l in po["lines"] if l["id"] != line_id]})
    p = crud.products.get(line["productId"])
    log_event(ctx, "purchase_order.line_removed", "purchase_order", id, f"{p['name'] if p else line['productId']} retiré de {po['number']}")
    return po_detail(id)


def supplier_usual_basket(supplier_id: str) -> list[Doc]:
    """What we usually buy from a supplier: purchase orders created in the last 60 days
    (draft and cancelled excluded) — same algorithm as the client usual basket."""
    crud.suppliers.require(supplier_id)
    since = add_days(today(), -60)
    pos = crud.purchase_orders.filter(
        lambda po: po["supplierId"] == supplier_id and po["status"] not in ("draft", "to_validate", "cancelled") and po["createdAt"][:10] >= since
    )
    pos = sort_by(pos, lambda a, b: cmp(a["createdAt"], b["createdAt"]))
    return clients.usual_basket_of(pos, lambda po: po["createdAt"][:10])


@transactional
def submit_purchase_order(ctx: Ctx, id: str) -> Doc:
    """draft → to_validate: what a supplier committed to on the phone, recorded and waiting for the buyer. It counts as
    expected supply for planning; it cannot be received until a person has validated (sent) it."""
    po = crud.purchase_orders.require(id)
    _guard(po, ["draft"], "enregistrer")
    if not po["lines"]:
        raise conflict("empty_order", f"La commande fournisseur {po['number']} n'a aucune ligne")
    crud.purchase_orders.put({**po, "status": "to_validate", "submittedAt": now(), "submittedBy": ctx.actor_name or ctx.actor})
    supplier = crud.suppliers.get(po["supplierId"])
    log_event(ctx, "purchase_order.submitted", "purchase_order", id,
              f"Commande {po['number']} chez {supplier['name'] if supplier else '?'} enregistrée ({fmt_eur(po['totalHt'])} HT) : à valider")  # fmt: skip
    return po_detail(id)


@transactional
def send_purchase_order(ctx: Ctx, id: str) -> Doc:
    """draft | to_validate → sent, by a person. The voice agent cannot send: asked by it, this only records the
    purchase order « à valider » (submit_purchase_order)."""
    po = crud.purchase_orders.require(id)
    if needs_person(ctx):
        return po_detail(id) if po["status"] == "to_validate" else submit_purchase_order(ctx, id)
    _guard(po, ["draft", "to_validate"], "envoyer")
    if not po["lines"]:
        raise conflict("empty_order", f"La commande fournisseur {po['number']} n'a aucune ligne")
    waited = po["status"] == "to_validate"
    sent = crud.purchase_orders.put({**po, "status": "sent", **({"validatedAt": now(), "validatedBy": ctx.actor_name or ctx.actor} if waited else {})})
    supplier = crud.suppliers.get(po["supplierId"])
    log_event(ctx, "purchase_order.sent", "purchase_order", id,
              f"Commande {po['number']} {'validée et ' if waited else ''}envoyée à {supplier['name'] if supplier else '?'}")  # fmt: skip
    if waited:
        _tell_supplier(ctx, sent, accepted=True)
    return po_detail(id)


# ───────── What the voice agent wrote, waiting for a person ─────────


def snapshot(po: Doc) -> Doc:
    """What a person had validated on a purchase order, kept so that a refused change can be undone."""
    return {k: po[k] for k in ("status", "lines", "expectedDate", "expectedTime", "note") if k in po}


def flag_pending(ctx: Ctx, id: str, text: str, before: Doc | None = None) -> None:
    """The voice agent changed a purchase order already sent (quantity, date or hour confirmed on the phone; `before` =
    snapshot() of it taken before the change): the change is applied, so planning sees it, and the order is marked
    « modification à valider ». Nothing to do for a draft or an order « à valider »."""
    if not needs_person(ctx) or not text:
        return
    po = crud.purchase_orders.get(id)
    if not po:
        return
    pending = po.get("pendingValidation")
    if not pending:
        if ((before or {}).get("status") or po["status"]) not in ("sent", "partially_received"):
            return
        pending = compact({"since": now(), "by": ctx.actor_name or "Agent vocal", "changes": [], "before": before})
    _save({**po, "pendingValidation": {**pending, "changes": [*pending["changes"], text[:1].upper() + text[1:]]}})


def _tell_supplier(ctx: Ctx, po: Doc, accepted: bool, changes: list[str] | None = None) -> None:
    """The agent told the supplier he would hear from us once the buyer had decided: leave that message to pass on in
    the supplier's history (open until someone has told him). The ERP sends nothing by itself."""
    if not crud.suppliers.get(po["supplierId"]):
        return
    verdict = "validée" if accepted else "refusée"
    what = "modification" if changes else "commande"

    def said(l: Doc) -> str:
        p = crud.products.get(l["productId"]) or {"name": l["productId"], "unit": ""}
        return f"{fr_num(l['qty'])} {p['unit']} de {p['name']} à {fmt_eur(l['unitPrice'])}"

    detail = " ; ".join(c.rstrip(".") for c in changes) if changes else ", ".join(said(l) for l in po["lines"]) or "aucune ligne"
    supplier_events.create_supplier_event(ctx, po["supplierId"], {
        "type": "note",
        "title": f"À prévenir : {what} {verdict} ({po['number']})",
        "description": f"{what.capitalize()} (arrivage attendu {fr_day(po['expectedDate'])}) {verdict} par {ctx.actor_name or 'l’équipe'} : {detail}. "
                       "L'agent vocal a dit au fournisseur qu'il serait prévenu : le lui confirmer.",
        "status": "open", "purchaseOrderId": po["id"],
    })  # fmt: skip


def _person_only(ctx: Ctx, what: str) -> None:
    if needs_person(ctx):
        raise conflict("human_validation_required", f"Seule une personne peut {what} : l'agent vocal enregistre, il ne valide pas.")


@transactional
def validate_purchase_order(ctx: Ctx, id: str) -> Doc:
    """POST /api/purchase-orders/{id}/validate — a person accepts what the voice agent recorded: a purchase order
    « à valider » is sent; a change made by the agent on an order already sent is kept. The supplier is to be told."""
    _person_only(ctx, "valider une commande fournisseur")
    po = crud.purchase_orders.require(id)
    if po["status"] == "to_validate":
        return send_purchase_order(ctx, id)
    pending = po.get("pendingValidation")
    if not pending:
        raise conflict("nothing_to_validate", f"Rien à valider sur la commande fournisseur {po['number']}")
    kept = _save({**{k: v for k, v in po.items() if k != "pendingValidation"}, "validatedAt": now(), "validatedBy": ctx.actor_name or ctx.actor})
    log_event(ctx, "purchase_order.validated", "purchase_order", id, f"Modification de {po['number']} validée : {' ; '.join(pending['changes'])}")
    _tell_supplier(ctx, kept, accepted=True, changes=pending["changes"])
    return po_detail(id)


@transactional
def reject_purchase_order(ctx: Ctx, id: str, reason: str | None = None) -> Doc:
    """POST /api/purchase-orders/{id}/reject — a person refuses what the voice agent recorded: a purchase order
    « à valider » is cancelled; a change made by the agent is undone. The supplier is to be told."""
    _person_only(ctx, "refuser une commande fournisseur")
    po = crud.purchase_orders.require(id)
    pending = po.get("pendingValidation")
    why = f" ({reason})" if reason else ""
    if po["status"] == "to_validate":
        refused = crud.purchase_orders.put({**po, "status": "cancelled", "rejectedAt": now(), "rejectedBy": ctx.actor_name or ctx.actor})
        log_event(ctx, "purchase_order.rejected", "purchase_order", id, f"Commande fournisseur {po['number']} refusée{why} : annulée")
        _tell_supplier(ctx, refused, accepted=False)
        return po_detail(id)
    if not pending:
        raise conflict("nothing_to_validate", f"Rien à valider sur la commande fournisseur {po['number']}")
    before = pending.get("before")
    if not before:
        raise conflict("cannot_undo", f"La modification de {po['number']} ne peut pas être défaite automatiquement : corrigez la commande, puis validez")
    rest = {k: v for k, v in po.items() if k not in ("pendingValidation", "note", "expectedTime")}
    restored = _save({**rest, **before})
    log_event(ctx, "purchase_order.rejected", "purchase_order", id, f"Modification de {po['number']} refusée{why} : la commande revient à ce qu'elle était")
    _tell_supplier(ctx, restored, accepted=False, changes=pending["changes"])
    return po_detail(id)


@transactional
def receive_purchase_order(ctx: Ctx, id: str, received: list[Doc] | None = None) -> Doc:
    """Record a receipt. `receivedQty` is the quantity received NOW (added to what was already received).
    Without lines, everything still outstanding is received."""
    po = crud.purchase_orders.require(id)
    _guard(po, ["sent", "partially_received"], "réceptionner")
    if received:
        by_line = {r["lineId"]: r["receivedQty"] for r in received}
    else:
        by_line = {l["id"]: max(0, round3(l["qty"] - l["receivedQty"])) for l in po["lines"]}
    for line_id, qty in by_line.items():
        if not any(l["id"] == line_id for l in po["lines"]):
            raise bad_request("unknown_line", f"Ligne {line_id} introuvable sur {po['number']}")
        if qty < 0:
            raise bad_request("invalid_qty", "Quantité reçue négative")
    lot_count = 0
    lines = []
    for l in po["lines"]:
        qty = by_line.get(l["id"], 0)
        if qty <= 0:
            lines.append(l)
            continue
        add_lot(crud.products.require(l["productId"]), qty, "receipt",
                {"refType": "purchase_order", "refId": po["id"], "supplierId": po["supplierId"], "purchaseOrderId": po["id"]})  # fmt: skip
        lot_count += 1
        lines.append({**l, "receivedQty": round3(l["receivedQty"] + qty)})
    if not lot_count:
        raise bad_request("nothing_received", "Aucune quantité reçue")
    status = "received" if all(l["receivedQty"] >= l["qty"] for l in lines) else "partially_received"
    crud.purchase_orders.put({**po, "lines": lines, "status": status})
    kind = "complète" if status == "received" else "partielle"
    log_event(ctx, "purchase_order.received", "purchase_order", id,
              f"Réception {kind} de {po['number']} : {lot_count} lot(s) entré(s) en stock")  # fmt: skip
    return po_detail(id)


@transactional
def cancel_purchase_order(ctx: Ctx, id: str) -> Doc:
    po = crud.purchase_orders.require(id)
    _guard(po, ["draft", "to_validate", "sent", "partially_received"], "annuler")
    crud.purchase_orders.put({**po, "status": "cancelled"})
    log_event(ctx, "purchase_order.cancelled", "purchase_order", id, f"Commande fournisseur {po['number']} annulée")
    return po_detail(id)
