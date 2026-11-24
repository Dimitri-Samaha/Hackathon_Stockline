"""La fiche récapitulative — one recap sheet per recorded call, built by code (no model).

The same kind of call always gives the same rows, in the same order, with « — » where there is nothing: whoever reads them
every morning learns where to look. What the rows cannot hold goes at the bottom, as notes: what the caller added, a request
made on the way out, the summary the analyst model wrote after the call (said as such). Each sheet carries an importance,
computed from what is left to do (a decision missing, something to validate, a price to accept, a request to take back).

    client_shortage     Le Régulateur calls a client about a shortage
    supplier_shortage   Le Régulateur calls a supplier (supplier_forecast: La prévision, an order ahead)
    order               a client phones the order desk
    supplier_message    a supplier phones: a message for the buyer
    other               a call with no ERP object behind it (a salesperson's call, imported)

Read from the ERP as it is now (the order, the purchase orders, the call of the queue), so a sheet opened after a person
validated shows « validé ». Routes: apps/backend/app/routers/call_sheets.py.
"""

from __future__ import annotations

from app import crud
from app.core.db import Doc
from app.core.utils import compact, fmt_eur, fr_num
from app.services import call_records, purchasing
from app.services import shortages as rg

TITLES = {
    "client_shortage": "Rupture : appel client",
    "supplier_shortage": "Rupture : appel fournisseur",
    "supplier_forecast": "Commande en avance : appel fournisseur",
    "order": "Prise de commande",
    "supplier_message": "Message d'un fournisseur",
    "other": "Appel",
}
NO_DECISION = {
    "todo": "Appelé, pas de décision", "in_progress": "Appel interrompu, pas de décision", "no_answer": "Pas de réponse",
    "callback": "À rappeler", "escalated": "Transmis à l'équipe", "cancelled": "Appel devenu inutile",
}  # fmt: skip
EMPTY = "—"
# A tool that settles the call (same list as the recorder's): once one succeeded the sheet is final, even if the line is
# still open for the goodbyes (the record itself is closed a little later).
CLOSING_TOOLS = {"resolve_call", "record_supplier_answer", "call_outcome", "order_confirm"}


def _row(label: str, value: str | None, tone: str | None = None) -> Doc:
    return compact({"label": label, "value": value or EMPTY, "tone": tone if value else None})


def _kind(r: Doc, call: Doc | None) -> str:
    if call:
        if call["kind"] == "supplier":
            return "supplier_forecast" if call.get("trigger") == "forecast" else "supplier_shortage"
        return "client_shortage"
    if r.get("partyType") == "supplier" and r.get("direction") == "inbound":
        return "supplier_message"
    return "order" if r.get("purpose") == "order" else "other"


def _delivery(order: Doc | None, stop: Doc | None = None) -> str | None:
    if not order:
        return None
    route = (stop or {}).get("routeName")
    leaves = (stop or {}).get("truckLeaves")
    out = f"{order['number']} · livraison {rg.fr_date(order['deliveryDate'])}"
    return out + (f" · {route}" + (f", départ {rg.fr_hour(leaves)}" if leaves else "") if route else "")


def _waiting(order: Doc | None) -> bool:
    return bool(order) and (order["status"] == "to_validate" or bool(order.get("pendingValidation")))


# ───────── One builder per kind of call: rows, notes, importance points ─────────


def _client_shortage(r: Doc, call: Doc) -> tuple[list[Doc], list[str], list[tuple[int, str]]]:
    out, short, ref = call.get("outcome") or {}, call.get("shortage") or {}, call.get("order") or {}
    unit = short.get("unit", "kg")
    order = crud.orders.get(ref.get("id", ""))
    back = crud.orders.get(out.get("backorderOrderId", "")) if out.get("backorderOrderId") else None
    code, points, notes = out.get("optionCode"), [], []
    if code == "backorder":
        decision = f"Reliquat : {rg.fr_qty(out.get('qty') or 0, unit)} livrés {rg.fr_date(out['date'])}" if out.get("date") else "Reliquat"
    elif code == "partial":
        decision = f"Livraison partielle : {rg.fr_qty(out.get('qty') or 0, unit)}"
        if out.get("restQty"):
            decision += f", le reste ({rg.fr_qty(out['restQty'], unit)}) {rg.fr_date(out['date'])}"
    elif code == "substitute":
        alt = crud.products.get(out.get("productId", "")) or {"name": "autre produit", "unit": unit}
        decision = f"Remplacement : {rg.fr_qty(out.get('qty') or 0, alt['unit'])} de {rg.short_name(alt)}" + (f" à {fr_num(out['unitPrice'])} €" if out.get("unitPrice") else "")
    elif code == "remove":
        decision = "Ligne retirée, non livrée"
    else:
        decision = NO_DECISION.get(call["status"], "Pas de décision")
        points.append((3, "le client n'a pas choisi"))
    written = [f"reliquat {back['number']}" if back else None, f"commande {order['number']} modifiée" if order and code else None]
    waiting = _waiting(order) or _waiting(back)
    if waiting:
        points.append((2, "à valider par l'équipe"))
    if out.get("toValidate") or waiting:
        validation = ("À valider par l'équipe", "warning") if waiting else ("Validé", "success")
    else:
        validation = (None, None)
    follow = call.get("followUp") or (call.get("note") if call["status"] in ("callback", "no_answer", "escalated") else None)
    if follow:
        points.append((2, "une demande à reprendre"))
    if ref.get("deliveryDate") == rg.today():
        points.append((1, "livraison aujourd'hui"))
    for text, label in ((out.get("note"), "Dit pendant l'appel"), (call.get("followUp"), "Demandé en fin d'appel")):
        if text:
            notes.append(f"{label} : {text}")
    rows = [
        _row("Commande", _delivery(order, ref)),
        _row("Produit en rupture", f"{short.get('shortName', '?')} : {rg.fr_qty(short.get('ordered') or 0, unit)} commandés, {rg.fr_qty(short.get('missing') or 0, unit)} manquants"),
        _row("Décision du client", decision, None if code else "warning"),
        _row("Écrit dans l'ERP", " ; ".join(w for w in written if w) or "Rien"),
        _row("Validation", validation[0] or "Rien à valider", validation[1]),
        _row("Suite à donner", follow or ("Valider, puis prévenir le client" if waiting else None)),
    ]  # fmt: skip
    return rows, notes, points


def _supplier(r: Doc, call: Doc) -> tuple[list[Doc], list[str], list[tuple[int, str]]]:
    out, short, asks = call.get("outcome") or {}, call.get("shortage") or {}, call.get("asks") or {}
    answer, unit = out.get("answer") or {}, short.get("unit", "kg")
    ref = call.get("purchaseOrder") or call.get("draftPurchaseOrder") or {}
    points, notes = [], []
    answered = bool(out)
    if not answered:
        points.append((3, "pas de réponse du fournisseur"))
    confirmed = answer.get("confirmedQty")
    when = answer.get("date") or ref.get("expectedDate")
    already = None
    if ref:
        qty = confirmed if confirmed is not None else ref.get("qty") or 0
        already = f"{ref.get('number', '?')} : {rg.fr_qty(qty, unit)} {'confirmés' if answered else 'attendus'}" + (f" {rg.fr_date(when)}" if when else "")
        already += f", arrivée {answer['time']}" if answer.get("time") else ""
    extra = answer.get("extraQty") if call.get("purchaseOrder") or not ref else None
    more = f"{rg.fr_qty(extra, unit)} {rg.fr_date(answer.get('extraDate') or when)}" if extra and (answer.get("extraDate") or when) else (rg.fr_qty(extra, unit) if extra else "Rien")
    price = answer.get("price")
    too_high = bool(out.get("needsValidation"))
    said = None
    if price is not None:
        said = f"{fr_num(price)} € (habituel {fr_num(asks.get('usualPrice') or 0)} €, maximum {fr_num(asks.get('maxPrice') or 0)} €) : " + ("au-dessus du maximum" if too_high else "dans la limite")
    pos, waiting = [], False
    for key in ("purchaseOrderId", "extraPurchaseOrderId", "needsValidation"):
        po = crud.purchase_orders.get(out.get(key) or "") if isinstance(out.get(key), str) else None
        if po and not any(po["number"] in p for p in pos):
            changed = bool(po.get("pendingValidation"))
            waiting = waiting or po["status"] == "to_validate" or changed
            pos.append(f"{po['number']} {purchasing.STATUS_FR.get(po['status'], po['status'])}" + (", modification à valider" if changed else ""))
    try:
        gap = (rg.get_shortage(call["productId"]) or {}).get("gap") or 0
    except Exception:  # no longer short
        gap = 0
    if too_high:
        points.append((3, "prix au-dessus du maximum"))
    if waiting:
        points.append((2, "bon d'achat à valider"))
    if gap >= 1:
        points.append((2, f"il manque encore {rg.fr_qty(gap, unit)}"))
    follow = call.get("followUp") or (call.get("note") if call["status"] in ("callback", "no_answer", "escalated") else None)
    if not follow:
        follow = "L'acheteur accepte ou refuse le prix, puis rappelle" if too_high else ("Valider le bon d'achat, puis prévenir le fournisseur" if waiting else None)
    for text, label in ((answer.get("note"), "Dit pendant l'appel"), (call.get("followUp"), "Demandé en fin d'appel")):
        if text:
            notes.append(f"{label} : {text}")
    rows = [
        _row("Produit", f"{short.get('shortName', '?')} : {rg.fr_qty(short.get('demand') or 0, unit)} à servir, {rg.fr_qty(short.get('gap') or 0, unit)} à trouver"),
        _row("Déjà commandé", already),
        _row("En plus", more),
        _row("Prix annoncé", said, "warning" if too_high else None),
        _row("Bons d'achat", " ; ".join(pos) or ("Rien" if answered else None), "warning" if waiting else None),
        _row("Reste à couvrir", rg.fr_qty(gap, unit) if gap >= 1 else "Couvert", "warning" if gap >= 1 else "success"),
        _row("Suite à donner", follow),
    ]  # fmt: skip
    return rows, notes, points


def _order(r: Doc) -> tuple[list[Doc], list[str], list[tuple[int, str]]]:
    order = crud.orders.get(r.get("orderId") or "")
    client = crud.clients.get(r.get("partyId") or "") or {}
    points, notes = [], []
    lines = None
    if order:
        said = []
        for l in order["lines"][:4]:
            p = crud.products.get(l["productId"]) or {"name": l["productId"], "unit": ""}
            said.append(f"{rg.fr_qty(l['qty'], p['unit'])} de {rg.short_name(p)}")
        more = f" (+{len(order['lines']) - 4})" if len(order["lines"]) > 4 else ""
        lines = f"{len(order['lines'])} ligne(s) · {fmt_eur(order['totalHt'])} HT : {', '.join(said)}{more}" if order["lines"] else "Aucune ligne"
    refused = [(a.get("summary") or a["tool"]).removeprefix("refusé par l'ERP : ") for a in r.get("actions") or [] if not a.get("ok")]
    handed = [
        e["title"] for e in crud.client_events.rows.values()
        if e.get("clientId") == r.get("partyId") and e.get("channel") == "voice_agent" and (e.get("at") or "") >= (r.get("startedAt") or "")
        and "a-reprendre" in (e.get("tags") or [])
    ]  # fmt: skip
    pending = (order or {}).get("pendingValidation")
    status = (order or {}).get("status")
    if not order:
        validation = (None, None)
    elif pending:
        validation = (f"{'Annulation' if status == 'cancelled' else 'Modification'} à valider ({len(pending['changes'])})", "warning")
    elif status == "to_validate":
        validation = ("Commande à valider", "warning")
    elif status == "draft":
        validation = ("Brouillon : pas enregistrée", "warning")
    elif status == "cancelled":
        validation = ("Commande annulée", None)
    else:
        validation = ("Validée", "success")
    if _waiting(order):
        points.append((2, "à valider par l'équipe"))
    if status == "draft" and order and order["lines"]:
        points.append((2, "commande restée en brouillon"))
    if handed:
        points.append((3, "une demande à reprendre"))
    if refused:
        points.append((2, "un refus de l'ERP pendant l'appel"))
    if order and order["totalHt"] >= 1000:
        points.append((1, "commande de plus de 1 000 €"))
    blocked = client.get("status") == "blocked"
    if blocked:
        points.append((3, "compte bloqué"))
    follow = "Compte bloqué : la comptabilité rappelle" if blocked else ("Rappeler le client : " + handed[0] if handed else ("Valider, puis prévenir le client" if _waiting(order) else None))
    if order and order.get("note"):
        notes.append(f"Note sur la commande : {order['note']}")
    asked = sum(1 for a in r.get("actions") or [] if a.get("tool") == "stock_price")
    if asked:
        notes.append(f"{asked} question(s) de stock ou de prix pendant l'appel")
    rows = [
        _row("Commande", _delivery(order) or "Aucune commande écrite"),
        _row("Lignes", lines),
        _row("Refusé par l'ERP", " ; ".join(refused)[:240] or None, "warning"),
        _row("Transmis à l'équipe", " ; ".join(handed)[:240] or None, "warning"),
        _row("Validation", validation[0] or "Rien à valider", validation[1]),
        _row("Suite à donner", follow),
    ]  # fmt: skip
    return rows, notes, points


def _supplier_message(r: Doc) -> tuple[list[Doc], list[str], list[tuple[int, str]]]:
    from app.services.intake import BUYER  # the one a supplier's message is for

    messages = [a.get("summary") for a in r.get("actions") or [] if a.get("tool") == "take_message" and a.get("ok") and a.get("summary")]
    said = next((t["text"] for t in r.get("turns") or [] if t.get("speaker") == "them"), None)
    open_pos = [po for po in crud.purchase_orders.rows.values() if po["supplierId"] == r.get("partyId") and po["status"] in ("to_validate", "sent", "partially_received")]
    points = [(2, "un message pour l'acheteur")] if messages or said else []
    rows = [
        _row("Message", (messages[-1] if messages else said or "")[:240] or None),
        _row("Pour", BUYER),
        _row("Commandes en cours chez lui", f"{len(open_pos)} commande(s)" if open_pos else "Aucune"),
        _row("Suite à donner", f"{BUYER} le rappelle" if messages or said else None),
    ]
    return rows, [], points


def _other(r: Doc) -> tuple[list[Doc], list[str], list[tuple[int, str]]]:
    rows = [
        _row("Objet", call_records.PURPOSE_LABEL.get(r.get("purpose") or "other", "appel").capitalize()),
        _row("Échanges", f"{len(r.get('turns') or [])} prise(s) de parole"),
        _row("Écrit dans l'ERP", f"{len(r.get('actions') or [])} action(s)" if r.get("actions") else "Rien"),
    ]
    return rows, [], []


# ───────── The sheet ─────────


def sheet(r: Doc) -> Doc:
    """The recap sheet of one call record."""
    call = crud.calls.get(r.get("callId") or "") if r.get("callId") else None
    kind = _kind(r, call)
    try:
        if kind == "client_shortage":
            rows, notes, points = _client_shortage(r, call)
        elif kind in ("supplier_shortage", "supplier_forecast"):
            rows, notes, points = _supplier(r, call)
        elif kind == "order":
            rows, notes, points = _order(r)
        elif kind == "supplier_message":
            rows, notes, points = _supplier_message(r)
        else:
            rows, notes, points = _other(r)
    except Exception as e:  # a sheet never breaks the page: the call itself is still there, turn by turn
        kind, (rows, notes, points) = "other", _other(r)
        notes.append(f"Fiche incomplète ({type(e).__name__})")
    analysis = r.get("analysis") or {}
    if analysis.get("summary"):  # written by the analyst model after the call, not by this code: said as such
        notes.append("Résumé écrit par le modèle après l'appel : " + analysis["summary"] + (f" Issue : {analysis['outcome']}" if analysis.get("outcome") else ""))
    score = sum(p for p, _ in points)
    settled = any(a.get("ok") and a.get("tool") in CLOSING_TOOLS for a in r.get("actions") or [])
    return compact({
        "recordId": r["id"], "kind": kind, "title": TITLES[kind], "live": (r.get("status") == "live" and not settled) or None,
        "partyType": r.get("partyType"), "partyId": r.get("partyId"), "partyName": r.get("partyName"), "contact": r.get("contact"),
        "direction": r.get("direction"), "agent": r.get("agent"), "startedAt": r.get("startedAt"), "endedAt": r.get("endedAt"),
        "importance": {"level": "haute" if score >= 5 else "normale" if score >= 2 else "basse", "score": score, "reasons": [why for _, why in points]},
        "rows": rows, "notes": notes,
    })  # fmt: skip


def get_sheet(record_id: str) -> Doc:
    return sheet(crud.call_records.require(record_id))


def list_sheets(party_type: str | None = None, party_id: str | None = None, limit: int = 20) -> list[Doc]:
    """GET /api/call-sheets — the sheets of the last calls, newest first (a party's calls only when given)."""
    rows = [r for r in crud.call_records.rows.values() if (not party_type or r.get("partyType") == party_type) and (not party_id or r.get("partyId") == party_id)]
    rows.sort(key=lambda r: (r.get("startedAt") or "", r["id"]), reverse=True)
    return [sheet(r) for r in rows[:limit]]
