"""Fiche relation — the figures and the levers, computed from the ERP with plain code (no model).

    client_signals(client)      what the deals say: revenue and trend, rhythm, margin, payment behaviour, incidents on our
                                side, how each past price increase went, weight in our revenue, products he dropped
    supplier_signals(supplier)  purchases, service rate, incidents, price drift, cheaper alternatives, sole-source products,
                                how each yearly negotiation went
    levers(party_type, sig)     short advice derived from those figures by fixed rules, each with the numbers behind it

Everything is recomputed on every read, so the fiche never shows a stale figure. Nothing here is written to the database.
"""

from __future__ import annotations

import re
from statistics import median

from app import crud
from app.core.activity import today
from app.core.db import Doc, per_data_version
from app.core.utils import add_days, days_between, fmt_eur, fr_num, normalize, round2, to_date
from app.services.client_events import COMPLAINT_TYPES
from app.services.supplier_events import SUPPLIER_ISSUE_TYPES

# Under this gross margin a price is no longer the salesperson's call. An assumption of ours (the company documents only
# say who may grant a discount), kept in one place so it can be changed.
FLOOR_MARGIN = 0.15
LATE_DAYS = 5  # an invoice paid more than 5 days after its due date counts as late (first reminder is at D+5)


def _sale(o: Doc) -> bool:
    return o["status"] not in ("draft", "to_validate", "cancelled")


@per_data_version
def _index() -> Doc:
    """One pass over the big tables, cached until the next write: documents grouped by client / supplier."""
    t = today()
    d12 = add_days(t, -365)
    orders: dict[str, list[Doc]] = {}
    rev12: dict[str, float] = {}
    for o in crud.orders.rows.values():
        if not _sale(o):
            continue
        orders.setdefault(o["clientId"], []).append(o)
        if d12 < o["deliveryDate"] <= t:
            rev12[o["clientId"]] = rev12.get(o["clientId"], 0.0) + o["totalHt"]
    invoices: dict[str, list[Doc]] = {}
    for inv in crud.invoices.rows.values():
        invoices.setdefault(inv["clientId"], []).append(inv)
    paid_at: dict[str, str] = {}
    for p in crud.payments.rows.values():
        for a in p.get("allocations") or []:
            if p["receivedAt"] > paid_at.get(a["invoiceId"], ""):
                paid_at[a["invoiceId"]] = p["receivedAt"]
    cev: dict[str, list[Doc]] = {}
    for e in crud.client_events.rows.values():
        cev.setdefault(e["clientId"], []).append(e)
    sev: dict[str, list[Doc]] = {}
    for e in crud.supplier_events.rows.values():
        sev.setdefault(e["supplierId"], []).append(e)
    pos: dict[str, list[Doc]] = {}
    for po in crud.purchase_orders.rows.values():
        pos.setdefault(po["supplierId"], []).append(po)
    ranked = sorted(rev12.items(), key=lambda kv: -kv[1])
    return {
        "orders": orders, "invoices": invoices, "paidAt": paid_at, "cev": cev, "sev": sev, "pos": pos,
        "rev12": rev12, "rank": {cid: n for n, (cid, _) in enumerate(ranked, start=1)}, "revTotal": sum(rev12.values()),
    }  # fmt: skip


def _pct(x: float) -> str:
    return f"{fr_num(round(x * 100, 1))} %"


def _signed_pct(x: float) -> str:
    return "stable" if round(x * 100) == 0 else f"{'+' if x >= 0 else '−'}{fr_num(abs(round(x * 100)))} %"


def _eur0(x: float) -> str:
    return f"{fr_num(round(x))} €"


def _name(product_id: str) -> str:
    p = crud.products.get(product_id)
    return (p["name"][0].lower() + p["name"][1:]) if p else product_id


def _context(party_type: str, party_id: str) -> list[Doc]:
    return [e for e in crud.context_entries.rows.values() if e.get("entityType") == party_type and e.get("entityId") == party_id]


def _stars(text: str) -> int:
    return text.count("★")


# ───────── Client ─────────

_STANCES = [  # how a past price increase went, read in the event the salesperson wrote
    ("hard", ("negocie dur",)),
    ("contested", ("conteste",)),
    ("asked_gesture", ("demande un geste",)),
    ("grumbled", ("rale mais accepte",)),
    ("accepted", ("accepte sans discussion",)),
]


def _stance(e: Doc) -> str:
    text = normalize(f"{e.get('description', '')} {e.get('resolution', '')}")
    return next((s for s, words in _STANCES if any(w in text for w in words)), "other")


def client_signals(client: Doc) -> Doc:
    t, cid, idx = today(), client["id"], _index()
    d12, d24 = add_days(t, -365), add_days(t, -730)
    orders = idx["orders"].get(cid, [])
    cur = [o for o in orders if d12 < o["deliveryDate"] <= t]
    prev = [o for o in orders if d24 < o["deliveryDate"] <= d12]
    rev, rev_prev = sum(o["totalHt"] for o in cur), sum(o["totalHt"] for o in prev)

    days = sorted({o["deliveryDate"] for o in cur})
    gaps = [days_between(a, b) for a, b in zip(days, days[1:])]
    rhythm = float(median(gaps)) if gaps else None
    last = max((to_date(o["createdAt"]) for o in orders), default=None)
    since_last = max(0, days_between(last, t)) if last else None

    # products: what he buys, at what price, and how much room is left above the margin floor
    by_product: dict[str, Doc] = {}
    margin_eur = 0.0
    for o in sorted(cur, key=lambda o: o["deliveryDate"]):
        for l in o["lines"]:
            p = crud.products.get(l["productId"])
            if not p:
                continue
            s = by_product.setdefault(l["productId"], {"qty": 0.0, "revenue": 0.0, "orders": 0, "paid": 0.0})
            s["qty"] += l["qty"]
            s["revenue"] += l["qty"] * l["unitPrice"]
            s["orders"] += 1
            s["paid"] = l["unitPrice"]
            margin_eur += (l["unitPrice"] - p["cost"]) * l["qty"]
    top = []
    for pid, s in sorted(by_product.items(), key=lambda kv: -kv[1]["revenue"])[:5]:
        p = crud.products.rows[pid]
        paid, floor = s["paid"], p["cost"] / (1 - FLOOR_MARGIN)
        top.append({
            "productId": pid, "name": _name(pid), "unit": p["unit"], "revenue": round2(s["revenue"]), "orders": s["orders"],
            "share": round(s["revenue"] / rev, 3) if rev else 0, "paid": paid, "list": p["price"], "cost": p["cost"],
            "margin": round((paid - p["cost"]) / paid, 3) if paid else 0, "floorPrice": round2(floor),
            "room": round((paid - floor) / paid, 3) if paid else 0,
        })  # fmt: skip

    # products he took at this time last year and no longer takes
    ly_from, ly_to, recent = add_days(t, -365 - 45), add_days(t, -365 + 15), add_days(t, -60)
    last_year: dict[str, int] = {}
    for o in orders:
        if ly_from <= o["deliveryDate"] <= ly_to:
            for pid in {l["productId"] for l in o["lines"]}:
                last_year[pid] = last_year.get(pid, 0) + 1
    now_ids = {l["productId"] for o in orders if o["deliveryDate"] >= recent for l in o["lines"]}
    lapsed = [{"productId": pid, "name": _name(pid), "ordersLastYear": n} for pid, n in sorted(last_year.items(), key=lambda kv: -kv[1])
              if n >= 3 and pid not in now_ids and (crud.products.get(pid) or {}).get("active", True)][:3]  # fmt: skip

    # payment behaviour over the invoices of the last 12 months that are paid
    delays = []
    for inv in idx["invoices"].get(cid, []):
        paid = idx["paidAt"].get(inv["id"])
        if inv["status"] == "paid" and paid and inv["issuedAt"] > d12:
            delays.append(days_between(inv["dueDate"], paid))
    open_inv = [i for i in idx["invoices"].get(cid, []) if i["status"] in ("issued", "partially_paid", "overdue") and i["totalTtc"] - i["amountPaid"] > 0.005]
    outstanding = sum(i["totalTtc"] - i["amountPaid"] for i in open_inv)
    overdue = sum(i["totalTtc"] - i["amountPaid"] for i in open_inv if i["dueDate"] < t)

    # what went wrong on our side, and how past price talks went
    events = idx["cev"].get(cid, [])
    recent_ev = [e for e in events if to_date(e["at"]) > d12]
    complaints = [e for e in recent_ev if e["type"] in COMPLAINT_TYPES]
    quality: dict[str, int] = {}
    for e in recent_ev:
        if e["type"] == "quality_issue":
            for pid in e.get("productIds") or []:
                quality[pid] = quality.get(pid, 0) + 1
    credit_notes = [e for e in recent_ev if e["type"] == "credit_note"]
    compliments = [e for e in recent_ev if e["type"] == "compliment"]
    talks = sorted((e for e in events if e["type"] == "price_negotiation"), key=lambda e: e["at"])
    stances: dict[str, int] = {}
    for e in talks:
        stances[_stance(e)] = stances.get(_stance(e), 0) + 1
    rivals: dict[str, int] = {}
    kept: list[str] = []
    for e in talks:
        m = re.search(r"compare avec (.+?)\.\s*$", e.get("description") or "")
        if m:
            rivals[m[1].strip()] = rivals.get(m[1].strip(), 0) + 1
        k = re.search(r"Remise maintenue sur (.+?) en échange du volume", e.get("resolution") or "")
        if k and k[1] not in kept:
            kept.append(k[1])
    festive_years = sorted({e["at"][:4] for e in events if normalize(e["title"]).startswith("fetes")})

    temper: Doc = {}
    for e in _context("client", cid):
        m = re.search(r"Tempérament\*\* : (.+?) — qualité (\S+), prix (\S+), risque de départ (\w+)", e.get("body") or "")
        if m:
            temper = {"traits": [x.strip() for x in m[1].split(",")], "quality": _stars(m[2]), "price": _stars(m[3]), "churnRisk": m[4]}
    negotiated = [cp for cp in crud.client_prices.rows.values() if cp["clientId"] == cid and crud.products.get(cp["productId"])]
    discounts = [1 - cp["price"] / crud.products.rows[cp["productId"]]["price"] for cp in negotiated if crud.products.rows[cp["productId"]]["price"]]

    return {
        "since": to_date(client["createdAt"]) if client.get("createdAt") else None,
        "years": days_between(client["createdAt"], t) // 365 if client.get("createdAt") else None,
        "revenue12m": round2(rev), "revenuePrev12m": round2(rev_prev), "trend": round(rev / rev_prev - 1, 3) if rev_prev > 0 else None,
        "orders12m": len(cur), "avgBasket": round2(rev / len(cur)) if cur else 0,
        "rhythmDays": rhythm, "lastOrderAt": last, "daysSinceLastOrder": since_last,
        "margin": round(margin_eur / rev, 3) if rev else None, "floorMargin": FLOOR_MARGIN,
        "topProducts": top, "lapsedProducts": lapsed,
        "rank": idx["rank"].get(cid), "clients": len(idx["rank"]), "share": round(rev / idx["revTotal"], 4) if idx["revTotal"] else 0,
        "paymentTermsDays": client.get("paymentTermsDays"), "invoicesPaid12m": len(delays),
        "avgPaymentDelay": round(sum(delays) / len(delays), 1) if delays else None,
        "lateShare": round(sum(1 for d in delays if d > LATE_DAYS) / len(delays), 3) if delays else None,
        "outstanding": round2(outstanding), "overdue": round2(overdue), "creditLimit": client.get("creditLimit") or 0,
        "blocked": client.get("status") == "blocked",
        "complaints12m": len(complaints), "shortageComplaints12m": sum(1 for e in complaints if normalize(e["title"]).startswith("rupture")),
        "qualityByProduct": [{"productId": pid, "name": _name(pid), "count": n} for pid, n in sorted(quality.items(), key=lambda kv: -kv[1])[:3]],
        "creditNotes12m": len(credit_notes), "creditNotesAmount12m": round2(sum(e.get("amount") or 0 for e in credit_notes)),
        "compliments12m": len(compliments), "openIssues": [e["title"] for e in sorted(events, key=lambda e: e["at"], reverse=True) if e.get("status") == "open"][:5],
        "priceTalks": len(talks), "priceStances": stances, "rivalsQuoted": [r for r, _ in sorted(rivals.items(), key=lambda kv: -kv[1])], "discountsKept": kept,
        "lastPriceTalks": [{"at": to_date(e["at"]), "title": e["title"], "stance": _stance(e), "resolution": e.get("resolution")} for e in talks[-3:]],
        "negotiatedPrices": len(negotiated), "avgNegotiatedDiscount": round(sum(discounts) / len(discounts), 3) if discounts else None,
        "festiveYears": festive_years, "temperament": temper, "events": len(events),
    }  # fmt: skip


def client_kpis(s: Doc) -> list[Doc]:
    trend = s.get("trend")
    late = s.get("avgPaymentDelay")
    rhythm, since = s.get("rhythmDays"), s.get("daysSinceLastOrder")
    silent = bool(rhythm and since is not None and since > max(2 * rhythm, rhythm + 7))
    return [
        {"label": "CA 12 mois", "value": _eur0(s["revenue12m"]), "hint": f"{_signed_pct(trend)} sur un an" if trend is not None else f"{s['orders12m']} commandes",
         "tone": "destructive" if trend is not None and trend <= -0.2 else "success" if trend is not None and trend >= 0.2 else None},
        {"label": "Poids", "value": f"n° {s['rank']} sur {s['clients']}" if s.get("rank") else "—", "hint": f"{_pct(s['share'])} de notre CA"},
        {"label": "Marge brute", "value": _pct(s["margin"]) if s.get("margin") is not None else "—", "hint": f"plancher {_pct(s['floorMargin'])}",
         "tone": "warning" if s.get("margin") is not None and s["margin"] < s["floorMargin"] + 0.03 else None},
        {"label": "Rythme", "value": f"tous les {fr_num(rhythm)} j" if rhythm else "—",
         "hint": f"dernière commande il y a {since} j" if since else "commande passée aujourd'hui" if since == 0 else "aucune commande", "tone": "warning" if silent else None},
        {"label": "Paiement", "value": "à l'échéance" if late is not None and late <= LATE_DAYS else f"+{fr_num(round(late))} j" if late is not None else "—",
         "hint": f"échu {_eur0(s['overdue'])}" if s["overdue"] > 0 else f"{_pct(s['lateShare'])} en retard" if s.get("lateShare") is not None else None,
         "tone": "destructive" if s["overdue"] > 0 or s.get("blocked") else "warning" if late is not None and late > LATE_DAYS else None},
        {"label": "Réclamations 12 mois", "value": str(s["complaints12m"]), "hint": f"dont {s['shortageComplaints12m']} pour rupture" if s["shortageComplaints12m"] else f"{s['compliments12m']} compliment(s)",
         "tone": "warning" if s["complaints12m"] >= 4 else None},
    ]  # fmt: skip


def _lever(key: str, section: str, text: str, why: str) -> Doc:
    return {"id": f"calc:{key}", "section": section, "text": text, "why": why, "origin": "computed", "status": "active"}


def client_levers(s: Doc) -> list[Doc]:
    out: list[Doc] = []
    n, st = s["priceTalks"], s["priceStances"]
    if n:
        why = f"{n} annonce(s) de tarif dans l'historique : " + ", ".join(f"{v} × {k}" for k, v in (
            ("négocie dur", st.get("hard", 0)), ("contesté", st.get("contested", 0)), ("geste demandé", st.get("asked_gesture", 0)), ("râle puis accepte", st.get("grumbled", 0)),
            ("accepté sans discussion", st.get("accepted", 0))) if v)  # fmt: skip
        if st.get("hard"):
            rival = f" en citant {' et '.join(s['rivalsQuoted'][:2])}" if s.get("rivalsQuoted") else ""
            got = f" Il a gardé sa remise sur {', '.join(s['discountsKept'][:2])} contre du volume." if s.get("discountsKept") else ""
            out.append(_lever("price_stance", "negotiation", f"Négocie dur{rival}.{got} N'accorder un geste que contre un engagement de volume chiffré.", why))
            if st.get("contested"):
                out.append(_lever("price_calendar", "negotiation", "A aussi obtenu une fois le lissage d'une hausse sur deux mois en menaçant de partir : le calendrier est une concession moins chère que le prix.", why))
        elif st.get("contested"):
            out.append(_lever("price_stance", "negotiation", "Conteste les hausses ligne par ligne et a déjà obtenu un lissage : préparer une concession de calendrier, pas de prix.", why))
        elif st.get("asked_gesture"):
            out.append(_lever("price_stance", "negotiation", "Demande un geste sur ses produits phares à chaque tarif, sans l'avoir obtenu : tenir le prix, proposer un geste de service.", why))
        elif st.get("grumbled"):
            out.append(_lever("price_stance", "negotiation", "Râle sur les hausses mais les accepte : laisser passer la plainte, ne pas ouvrir de remise.", why))
        elif st.get("accepted") == n:
            out.append(_lever("price_stance", "negotiation", "A accepté toutes les hausses sans discuter : le prix n'est pas son sujet, ne pas proposer de remise spontanément.", why))
    for p in s["topProducts"][:3]:
        why = f"payé {fmt_eur(p['paid'])}, liste {fmt_eur(p['list'])}, coût {fmt_eur(p['cost'])} ; {_pct(p['share'])} de ses achats"
        if p["room"] >= 0.02:
            out.append(_lever(f"room_{p['productId']}", "negotiation",
                              f"Marge de {_pct(p['margin'])} sur « {p['name']} » : jusqu'à −{_pct(p['room'])} possible avant le plancher ({fmt_eur(p['floorPrice'])}).", why))  # fmt: skip
        else:
            out.append(_lever(f"room_{p['productId']}", "negotiation", f"Aucune marge de manœuvre sur « {p['name']} » (marge {_pct(p['margin'])}, déjà au plancher).", why))
    if s["negotiatedPrices"]:
        out.append(_lever("negotiated", "negotiation", f"A déjà {s['negotiatedPrices']} prix négocié(s), {_pct(s['avgNegotiatedDiscount'] or 0)} sous la liste en moyenne : ne pas empiler une remise de groupe.",
                          "prix négociés enregistrés dans l'ERP, toujours prioritaires sur les règles de prix"))  # fmt: skip
    late = s.get("avgPaymentDelay")
    if s["overdue"] > 0:
        out.append(_lever("overdue", "negotiation", f"Encours échu de {_eur0(s['overdue'])} : aucun geste commercial tant que l'échu n'est pas réglé.",
                          f"encours total {_eur0(s['outstanding'])} pour un plafond de {_eur0(s['creditLimit'])}"))  # fmt: skip
    elif late is not None and late > LATE_DAYS:
        out.append(_lever("pays_late", "negotiation", f"Paie en moyenne {fr_num(round(late))} jours après l'échéance : lier tout geste au respect de l'échéance (ou au prélèvement).",
                          f"{s['invoicesPaid12m']} factures réglées sur 12 mois, {_pct(s['lateShare'] or 0)} en retard"))  # fmt: skip
    elif late is not None and s["invoicesPaid12m"] >= 6:
        out.append(_lever("pays_on_time", "negotiation", "Paie à l'échéance : s'il faut un geste, le présenter comme une reconnaissance de bon payeur, ciblé sur un produit.",
                          f"{s['invoicesPaid12m']} factures réglées sur 12 mois, retard moyen {fr_num(round(late))} j"))  # fmt: skip
    if s.get("rank"):
        if s["rank"] <= 10:
            out.append(_lever("weight", "negotiation", f"{s['rank']}ᵉ client sur {s['clients']} ({_pct(s['share'])} du CA) : compte à protéger, faire remonter à la direction avant de refuser.",
                              f"CA 12 mois {_eur0(s['revenue12m'])}"))  # fmt: skip
        elif s["share"] < 0.004:
            out.append(_lever("weight", "negotiation", f"Petit compte ({_pct(s['share'])} du CA) : pas de remise hors grille.", f"CA 12 mois {_eur0(s['revenue12m'])}"))
    if s["complaints12m"] >= 3:
        out.append(_lever("service_debt", "irritants", f"{s['complaints12m']} réclamations en 12 mois" + (f", dont {s['shortageComplaints12m']} pour rupture" if s["shortageComplaints12m"] else "")
                          + " : il a un argument légitime, répondre par du service (priorité, appel avant le camion) avant de parler prix.",
                          f"{s['creditNotes12m']} avoir(s) accordé(s) pour {fmt_eur(s['creditNotesAmount12m'])}"))  # fmt: skip
    for q in s["qualityByProduct"]:
        if q["count"] >= 2:
            out.append(_lever(f"quality_{q['productId']}", "irritants", f"{q['count']} problèmes qualité sur « {q['name']} » en 12 mois : faire contrôler ce produit avant chaque départ.", "événements qualité de l'historique"))
    trend = s.get("trend")
    if trend is not None and trend <= -0.2:
        out.append(_lever("trend", "risks", f"CA en baisse de {fr_num(abs(round(trend * 100)))} % sur un an : demander ce qui a changé avant de parler d'autre chose.",
                          f"{_eur0(s['revenuePrev12m'])} → {_eur0(s['revenue12m'])}"))  # fmt: skip
    elif trend is not None and trend >= 0.2:
        out.append(_lever("trend", "opportunities", f"CA en hausse de {fr_num(round(trend * 100))} % sur un an : le moment de proposer un engagement de volume.",
                          f"{_eur0(s['revenuePrev12m'])} → {_eur0(s['revenue12m'])}"))  # fmt: skip
    rhythm, since = s.get("rhythmDays"), s.get("daysSinceLastOrder")
    if rhythm and since is not None and since > max(2 * rhythm, rhythm + 7):
        out.append(_lever("silent", "risks", f"Pas de commande depuis {since} jours alors qu'il commande tous les {fr_num(rhythm)} jours : l'appeler.", f"dernière commande le {s['lastOrderAt']}"))
    if (s.get("temperament") or {}).get("churnRisk") in ("élevé", "eleve"):
        out.append(_lever("churn", "risks", "Risque de départ élevé d'après son profil : ne jamais le laisser sans réponse le jour même.", "profil client du pack de données"))
    for p in s["lapsedProducts"]:
        out.append(_lever(f"lapsed_{p['productId']}", "opportunities", f"Commandait « {p['name']} » l'an dernier à cette période ({p['ordersLastYear']} commandes), plus cette année : lui en reparler.",
                          "commandes de la même période l'an dernier, aucune sur les 60 derniers jours"))  # fmt: skip
    t = today()
    if s["festiveYears"] and t[5:7] in ("10", "11", "12") and t[:4] not in s["festiveYears"]:
        out.append(_lever("festive", "opportunities", f"A réservé pour les fêtes en {', '.join(s['festiveYears'][-3:])} et pas encore cette année : proposer la réservation.",
                          "événements « Fêtes » de l'historique"))  # fmt: skip
    return out


# ───────── Supplier ─────────


def supplier_signals(supplier: Doc) -> Doc:
    t, sid, idx = today(), supplier["id"], _index()
    d12, d24 = add_days(t, -365), add_days(t, -730)
    pos = [po for po in idx["pos"].get(sid, []) if po["status"] not in ("draft", "to_validate", "cancelled")]
    cur = [po for po in pos if d12 < to_date(po["createdAt"]) <= t]
    prev = [po for po in pos if d24 < to_date(po["createdAt"]) <= d12]
    spend, spend_prev = sum(po["totalHt"] for po in cur), sum(po["totalHt"] for po in prev)
    done = [po for po in cur if po["status"] in ("received", "partially_received")]
    ordered = sum(l["qty"] for po in done for l in po["lines"])
    received = sum(l.get("receivedQty") or 0 for po in done for l in po["lines"])

    first_price: dict[str, float] = {}
    last_price: dict[str, float] = {}
    qty12: dict[str, float] = {}
    for po in sorted(cur, key=lambda po: po["createdAt"]):
        for l in po["lines"]:
            first_price.setdefault(l["productId"], l["unitPrice"])
            last_price[l["productId"]] = l["unitPrice"]
            qty12[l["productId"]] = qty12.get(l["productId"], 0) + l["qty"]
    products = []
    for sp in crud.supplier_prices.rows.values():
        if sp["supplierId"] != sid:
            continue
        p = crud.products.get(sp["productId"])
        if not p or not p.get("active", True):
            continue
        pid = p["id"]
        others = []
        for o in crud.supplier_prices.rows.values():
            if o["productId"] == pid and o["supplierId"] != sid and crud.suppliers.get(o["supplierId"]):
                others.append({"supplierId": o["supplierId"], "name": crud.suppliers.rows[o["supplierId"]]["name"], "price": o["price"],
                               "delta": round(o["price"] / sp["price"] - 1, 3) if sp["price"] else 0})  # fmt: skip
        f, l_ = first_price.get(pid), last_price.get(pid)
        products.append({
            "productId": pid, "name": _name(pid), "unit": p["unit"], "price": sp["price"], "main": p.get("mainSupplierId") == sid,
            "spend12m": round2(qty12.get(pid, 0) * sp["price"]), "drift": round(l_ / f - 1, 3) if f and l_ else None,
            "firstPrice": f, "lastPrice": l_, "alternatives": sorted(others, key=lambda o: o["price"]),
        })  # fmt: skip
    products.sort(key=lambda p: -p["spend12m"])
    drifts = [p["drift"] for p in products if p["drift"] is not None]

    events = idx["sev"].get(sid, [])
    recent_ev = [e for e in events if to_date(e["at"]) > d12]
    issues = [e for e in recent_ev if e["type"] in SUPPLIER_ISSUE_TYPES]
    credit_notes = [e for e in recent_ev if e["type"] == "credit_note"]
    talks = sorted((e for e in events if e["type"] == "price_negotiation"), key=lambda e: e["at"])
    stances = {"volume": 0, "firm": 0, "other": 0}
    for e in talks:
        text = normalize(e.get("description", ""))
        stances["volume" if "engagement de volume" in text else "firm" if "tarif ferme" in text else "other"] += 1
    temper: Doc = {}
    for e in _context("supplier", sid):
        m = re.search(r"Fiabilité\*\* : (\S+) — souplesse (\S+) — (.+)", e.get("body") or "")
        if m:
            temper = {"reliability": _stars(m[1]), "flexibility": _stars(m[2]), "traits": [x.strip() for x in m[3].split(",")]}
    return {
        "spend12m": round2(spend), "spendPrev12m": round2(spend_prev), "trend": round(spend / spend_prev - 1, 3) if spend_prev > 0 else None,
        "orders12m": len(cur), "serviceRate": round(received / ordered, 3) if ordered else None,
        "leadTimeDays": supplier.get("leadTimeDays"), "paymentTermsDays": supplier.get("paymentTermsDays"), "minOrderAmount": supplier.get("minOrderAmount"),
        "products": products, "avgDrift": round(sum(drifts) / len(drifts), 3) if drifts else None,
        "soleSource": [p["name"] for p in products if p["main"] and not p["alternatives"]],
        "issues12m": len(issues), "shortages12m": sum(1 for e in issues if e["type"] == "shortage"),
        "incomplete12m": sum(1 for e in issues if e["type"] == "delivery_issue"), "quality12m": sum(1 for e in issues if e["type"] == "quality_issue"),
        "creditNotes12m": len(credit_notes), "creditNotesAmount12m": round2(sum(e.get("amount") or 0 for e in credit_notes)),
        "openIssues": [e["title"] for e in sorted(events, key=lambda e: e["at"], reverse=True) if e.get("status") == "open"][:5],
        "priceTalks": len(talks), "priceStances": stances, "temperament": temper, "events": len(events),
    }  # fmt: skip


def supplier_kpis(s: Doc) -> list[Doc]:
    trend, rate, drift = s.get("trend"), s.get("serviceRate"), s.get("avgDrift")
    return [
        {"label": "Achats 12 mois", "value": _eur0(s["spend12m"]), "hint": f"{_signed_pct(trend)} sur un an" if trend is not None else f"{s['orders12m']} commandes"},
        {"label": "Taux de service", "value": _pct(rate) if rate is not None else "—", "hint": "quantités reçues / commandées", "tone": "warning" if rate is not None and rate < 0.97 else None},
        {"label": "Incidents 12 mois", "value": str(s["issues12m"]), "hint": f"{s['shortages12m']} rupture(s), {s['quality12m']} qualité, {s['incomplete12m']} incomplète(s)",
         "tone": "warning" if s["issues12m"] >= 5 else None},
        {"label": "Dérive des prix", "value": _signed_pct(drift) if drift is not None else "—", "hint": "prix d'achat, premier → dernier bon sur 12 mois",
         "tone": "warning" if drift is not None and drift >= 0.05 else None},
        {"label": "Source unique", "value": f"{len(s['soleSource'])} produit(s)", "hint": f"sur {len(s['products'])} référencés", "tone": "warning" if s["soleSource"] else None},
        {"label": "Conditions", "value": f"J+{s.get('leadTimeDays', '?')} · {s.get('paymentTermsDays') or 0} j", "hint": f"minimum {_eur0(s.get('minOrderAmount') or 0)}"},
    ]  # fmt: skip


def supplier_levers(s: Doc) -> list[Doc]:
    out: list[Doc] = []
    st, n = s["priceStances"], s["priceTalks"]
    if n:
        why = f"{n} négociation(s) dans l'historique : {st['volume']} × hausse limitée contre un volume, {st['firm']} × tarif ferme"
        if st["volume"] >= st["firm"] and st["volume"]:
            out.append(_lever("price_stance", "negotiation", "Limite ses hausses quand on s'engage sur un volume : annoncer le volume avant de parler prix.", why))
        elif st["firm"]:
            out.append(_lever("price_stance", "negotiation", "Tarif ferme à chaque négociation : ne pas s'user sur le prix, négocier le service (délai, minimum, avoirs).", why))
    if s["spend12m"] > 0:
        out.append(_lever("volume", "negotiation", f"Nous lui achetons {_eur0(s['spend12m'])} par an" + (f" ({_signed_pct(s['trend'])} sur un an)" if s.get("trend") is not None else "")
                          + " : c'est notre premier argument, le chiffrer dès l'ouverture.", f"{s['orders12m']} commandes sur 12 mois"))  # fmt: skip
    cheaper = [(p, a) for p in s["products"] for a in p["alternatives"][:1] if a["delta"] <= -0.01]
    for p, a in cheaper[:3]:
        out.append(_lever(f"alt_{p['productId']}", "negotiation", f"Alternative moins chère sur « {p['name']} » : {a['name']} à {fmt_eur(a['price'])} contre {fmt_eur(p['price'])} chez lui ({_signed_pct(a['delta'])}).",
                          "listes de prix fournisseurs de l'ERP"))  # fmt: skip
    if s["soleSource"]:
        out.append(_lever("sole_source", "risks", f"Seule source pour {len(s['soleSource'])} produit(s) ({', '.join(s['soleSource'][:3])}{'…' if len(s['soleSource']) > 3 else ''}) : ne pas menacer de partir sur ces références.",
                          "aucun autre fournisseur référencé sur ces produits"))  # fmt: skip
    for p in [p for p in s["products"] if p["drift"] is not None and p["drift"] >= 0.05][:3]:
        out.append(_lever(f"drift_{p['productId']}", "negotiation", f"Prix de « {p['name']} » en hausse de {fr_num(round(p['drift'] * 100))} % sur 12 mois : demander ce qui la justifie.",
                          f"{fmt_eur(p['firstPrice'])} → {fmt_eur(p['lastPrice'])} sur nos bons de commande"))  # fmt: skip
    if s["issues12m"] >= 3:
        rate = f", taux de service {_pct(s['serviceRate'])}" if s.get("serviceRate") is not None else ""
        out.append(_lever("service_debt", "negotiation", f"{s['issues12m']} incidents en 12 mois ({s['shortages12m']} ruptures, {s['quality12m']} qualité, {s['incomplete12m']} livraisons incomplètes) : demander une contrepartie.",
                          f"{s['creditNotes12m']} avoir(s) reçu(s) pour {fmt_eur(s['creditNotesAmount12m'])}{rate}"))  # fmt: skip
    if (s.get("paymentTermsDays") or 0) >= 30:
        out.append(_lever("terms", "negotiation", f"Nous le payons à {s['paymentTermsDays']} jours : un règlement plus rapide est une contrepartie possible contre un prix.", "conditions de paiement de la fiche fournisseur"))
    if (s.get("temperament") or {}).get("reliability") == 1:
        out.append(_lever("unreliable", "risks", "Fiabilité faible d'après son profil : faire confirmer quantité, date et heure, et prévoir un plan B.", "profil fournisseur du pack de données"))
    return out


def digest(kpis: list[Doc]) -> str:
    """The figures as one line each, for a prompt."""
    return "\n".join(f"- {k['label']} : {k['value']}" + (f" ({k['hint']})" if k.get("hint") else "") for k in kpis)
