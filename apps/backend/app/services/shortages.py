"""Le Régulateur — shortages, allocation and the outbound call queue.

A product is short when a prepared order was short-picked (preparedQty well under qty) or when its
availability is negative (more reserved than on hand). For each short product we:

    1. list the demand lines that are affected and the supply that is coming (purchase orders);
    2. allocate the supply with a deterministic, explainable rule (score per client);
    3. build one *call brief* per call to make: one to the supplier, one per affected client,
       each with the only options the agent may offer;
    4. write the result of each call back into the ERP (order lines, back-orders, purchase orders,
       client / supplier history).

Everything the voice agent needs for a call is in the brief (GET /api/calls/{id}); it never has to search.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone

from app import crud
from app.core.activity import Ctx, log_event, now, today
from app.core.db import Doc, get_meta, transactional
from app.core.errors import bad_request, conflict
from app.core.utils import add_days, compact, fr_num, normalize, round2, round3
from app.services import client_events, orders, pricing, purchasing, routing, supplier_events
from app.services.fiche_store import learned_lines
from app.services.stock import stock_levels

SHORT_PICK_RATIO = 0.8  # a prepared line under 80 % of its ordered quantity was short-picked
OPEN_CALL = {"todo", "in_progress", "no_answer", "callback"}
PRICE_TOLERANCE = 1.10  # a purchase price above 110 % of the usual one needs the buyer's validation

UNIT_FR = {"kg": "kg", "piece": "pièce", "box": "colis", "dozen": "douzaine", "liter": "litre", "bunch": "botte"}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]  # fmt: skip


# ───────── Small helpers ─────────


def business_time() -> str:
    """HH:MM of the data pack's "now" in Paris time (meta.generatedAt), e.g. "06:30"."""
    raw = get_meta().get("generatedAt")
    if not raw:
        return "06:30"
    t = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    try:
        from zoneinfo import ZoneInfo

        t = t.astimezone(ZoneInfo("Europe/Paris"))
    except Exception:  # no tz database in the image: France is UTC+1 in winter
        t = t.astimezone(timezone(timedelta(hours=1)))
    return f"{t:%H:%M}"


def short_name(product: Doc) -> str:
    """"Pavé de cerf (noix) sous vide" → "pavé de cerf sous vide" (what one says on the phone)."""
    name = re.sub(r"\s+", " ", re.sub(r"\(.*?\)", "", product["name"])).strip()
    return name[:1].lower() + name[1:]


def fr_qty(qty: float, unit: str) -> str:
    """20 → "20 kg", 6 → "6 pièces"."""
    label = UNIT_FR.get(unit, unit)
    plural = "s" if label not in ("kg", "colis") and qty >= 2 else ""
    return f"{fr_num(round3(qty))} {label}{plural}"


def fr_date(iso: str) -> str:
    """ISO date → "aujourd'hui", "demain mercredi", "jeudi 26 novembre"."""
    t = today()
    d = date.fromisoformat(iso[:10])
    if iso[:10] == t:
        return "aujourd'hui"
    if iso[:10] == add_days(t, 1):
        return f"demain {JOURS[d.weekday()]}"
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}"


def floor_qty(qty: float, unit: str) -> float:
    """Whole pieces, half kilos."""
    if qty <= 0:
        return 0
    return float(math.floor(qty + 1e-9)) if unit != "kg" else math.floor(qty * 2 + 1e-9) / 2


# ───────── Client rules (from preferences, notes and context entries) ─────────


def client_profile(client: Doc) -> Doc:
    """What the agent must respect with this client: substitution rule, bon number, register, irritants."""
    text = normalize(" ".join([client.get("preferences") or "", *[n.get("text", "") for n in client.get("notes") or []]]))
    tags = client.get("tags") or []
    rules: list[str] = []
    if "refuse les substitutions" in text or "aucune substitution" in text:
        rules.append("no_substitution")
    elif "accepte les substitutions" in text:
        rules.append("accepts_equivalent")
    else:
        rules.append("substitution_unknown")
    if "numero de bon" in text:
        rules.append("quote_bon_number")
    if "surgele" in text and "jamais" in text:
        rules.append("no_frozen")
    if "gastro" in tags:
        rules.append("origin_matters")

    avoid: list[str] = []
    how: list[str] = []
    people = ""
    for e in crud.context_entries.rows.values():
        if e.get("entityType") != "client" or e.get("entityId") != client["id"]:
            continue
        lines = [l.strip(" -") for l in (e.get("body") or "").splitlines() if l.strip(" -")]
        if e.get("title") == "Ce qui les agace":
            avoid = lines
        elif e.get("title") == "Comment leur parler":
            how = lines
        elif e.get("kind") == "relationship":
            people = e.get("body") or ""
    # « tu » is between two people: only the first contact's own way of speaking counts (he is the one we phone),
    # not the vendeuse's two lines below him.
    talk = normalize(" ".join(how) + " " + people.split("\n- **")[0])
    register = "tu" if ("tutoie" in talk or "tutoyer" in talk) else "vous"

    contacts = [compact({"name": c.get("name"), "role": c.get("role"), "phone": c.get("phone")}) for c in client.get("contacts") or []]
    first = contacts[0] if contacts else {}
    return {
        "id": client["id"],
        "name": client["name"],
        "contact": first.get("name"),
        "role": first.get("role"),
        "phone": first.get("phone"),
        "contacts": contacts,
        "register": register,
        "rules": rules,
        "tags": tags,
        "avoid": avoid,
        "howToTalk": how,
        "salesRep": client.get("salesRep"),
        # what earlier calls taught us about him (fiche relation, services/fiche_store.py); absent until a call was analysed
        **({"learned": learned} if (learned := learned_lines("client", client["id"])) else {}),
    }


def client_score(profile: Doc) -> tuple[int, list[str]]:
    """Allocation priority: the higher, the earlier the client is served. Returns (score, reasons in French)."""
    score, why = 0, []
    if "no_substitution" in profile["rules"]:
        score += 3
        why.append("refuse les substitutions (+3)")
    if "grands-comptes" in profile["tags"]:
        score += 2
        why.append("grand compte (+2)")
    if "gastro" in profile["tags"]:
        score += 1
        why.append("table gastronomique (+1)")
    if "a-surveiller" in profile["tags"]:
        score -= 1
        why.append("compte à surveiller (−1)")
    return score, why


# ───────── Hours: when an arrival can leave again ─────────

HORIZON_DAYS = 1  # the Cellule rupture covers today's and tomorrow's deliveries: a client is called the day before at the latest
DEFAULT_ARRIVAL = "04:30"  # suppliers deliver by 04:30 at the latest (data/context/02-journee-type.md)
DEFAULT_DEPARTURE = "05:30"  # the first trucks leave at 05:30; each route has its own departureTime
HANDLING_MINUTES = 60  # an arrival needs an hour on the dock (reception, weighing, dispatch) before it can leave again


def parse_hour(text: str | None) -> str | None:
    """An explicit hour in what was said or written → "HH:MM". None when no hour is clearly stated (the default applies).
    « avant 5 h », « 14h30 », « à 2 heures de l'après-midi », « midi », « en fin de matinée », « dans l'après-midi »."""
    raw = re.search(r"\b(\d{1,2}):(\d{2})\b", text or "")  # « 14:00 »
    if raw:
        return f"{int(raw.group(1)):02d}:{raw.group(2)}" if int(raw.group(1)) < 24 and int(raw.group(2)) < 60 else None
    t = normalize(text or "")
    if not t:
        return None
    afternoon = "apres-midi" in t or "apres midi" in t or "soir" in t
    m = re.search(r"(\d{1,2})\s*(?:heures?|h)\s*(\d{2})?(\s*et demie?)?", t)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or (30 if m.group(3) else 0))
        if hour < 12 and afternoon:
            hour += 12
        return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None
    if "apres-midi" in t or "apres midi" in t:
        return "14:00"
    for word, hour in (("minuit", "00:00"), ("fin de matinee", "11:00"), ("midi", "12:00"), ("soir", "18:00")):
        if re.search(rf"\b{word}\b", t):
            return hour
    return None


def usable_from(date_: str, arrival: str) -> str:
    """"YYYY-MM-DDTHH:MM" from which goods arriving at `arrival` on `date_` can be loaded on a truck."""
    h, m = (int(x) for x in arrival.split(":"))
    total = h * 60 + m + HANDLING_MINUTES
    return f"{add_days(date_, total // 1440)}T{total % 1440 // 60:02d}:{total % 60:02d}"


def truck_key(date_: str, leaves: str | None) -> str:
    """"YYYY-MM-DDTHH:MM" at which the truck of a delivery leaves (the route's time, else the default)."""
    return f"{date_}T{leaves or DEFAULT_DEPARTURE}"


def po_arrival(po: Doc) -> tuple[str, bool]:
    """(arrival hour, is it the default?) of a purchase order: the hour the supplier gave on the phone (expectedTime),
    else an hour clearly written on the order (« livraison 14 h »), else the default."""
    explicit = po.get("expectedTime")
    if not explicit:
        m = re.search(r"(?:livraison|livre|livree|arrive|arrivee|a quai)[^.;·]{0,40}", normalize(po.get("note") or ""))
        explicit = parse_hour(m.group(0)) if m else None
    return (explicit, False) if explicit else (DEFAULT_ARRIVAL, True)


def fr_hour(hhmm: str) -> str:
    h, m = hhmm.split(":")
    return f"{int(h)} h" + (f" {m}" if m != "00" else "")


# ───────── Reading the situation ─────────


def _calls_for(product_id: str) -> list[Doc]:
    return [c for c in crud.calls.rows.values() if c.get("productId") == product_id]


def _stop_info(order: Doc) -> Doc:
    """Route, departure time and ETA of an order's stop; truckLeft compares with the pack's clock."""
    run = crud.route_runs.get(order.get("routeRunId") or "")
    route = crud.routes.get(run["routeId"]) if run else None
    if not route:
        client = crud.clients.get(order["clientId"]) or {}
        route = routing.route_for(client.get("zone", ""), order["deliveryDate"])
    stop = next((s for s in (run or {}).get("stops", []) if s["orderId"] == order["id"]), None)
    leaves = route["departureTime"] if route else None
    left = bool(leaves) and order["deliveryDate"] == today() and leaves <= business_time()
    return compact({
        "routeName": route["name"] if route else None,
        "driver": route.get("driver") if route else None,
        "truckLeaves": leaves,
        "eta": stop.get("eta") if stop else None,
        "truckLeft": left,
    })  # fmt: skip


def _incoming(product_id: str) -> tuple[list[Doc], list[Doc]]:
    """(expected supply, draft purchase orders) for a product, oldest expected date first. Expected = sent, partly
    received, and « à valider »: what a supplier committed to on the phone, recorded by the voice agent and waiting for the
    buyer, already counts for what can be promised (the promise itself waits for a person too)."""
    t = today()
    incoming, drafts = [], []
    for po in crud.purchase_orders.rows.values():
        if po["status"] not in ("draft", "to_validate", "sent", "partially_received"):
            continue
        for l in po["lines"]:
            if l["productId"] != product_id:
                continue
            outstanding = round3(max(0, l["qty"] - l["receivedQty"]))
            if outstanding <= 0:
                continue
            supplier = crud.suppliers.get(po["supplierId"]) or {}
            expected = max(po.get("expectedDate") or t, t)
            arrival, is_default = po_arrival(po)
            row = compact({
                "purchaseOrderId": po["id"],
                "number": po["number"],
                "lineId": l["id"],
                "supplierId": po["supplierId"],
                "supplierName": supplier.get("name", "?"),
                "status": po["status"],
                "qty": outstanding,
                "unitPrice": l["unitPrice"],
                "expectedDate": expected,
                "expectedTime": arrival, "timeIsDefault": is_default or None,
                "usableFrom": usable_from(expected, arrival),  # arrival + one hour on the dock
                "note": po.get("note"),
            })  # fmt: skip
            (drafts if po["status"] == "draft" else incoming).append(row)
    key = lambda r: (r["expectedDate"], r["number"])  # noqa: E731
    return sorted(incoming, key=key), sorted(drafts, key=key)


def _reason(product: Doc, drafts: list[Doc]) -> str | None:
    """Why the product is short, taken from the ERP (never invented): product context, draft PO note, supplier event."""
    for e in crud.context_entries.rows.values():
        if e.get("entityType") == "product" and e.get("entityId") == product["id"] and e.get("title") == "Rupture en cours":
            return (e.get("body") or "").strip() or None
    for d in drafts:
        if d.get("note"):
            return d["note"]
    for e in crud.supplier_events.rows.values():
        if e.get("status") == "open" and product["id"] in (e.get("productIds") or []):
            return e.get("description") or e.get("title")
    return None


CUT_CLASSES = {
    "noble": ("pave", "filet", "noix", "selle", "rable", "magret", "supreme"),
    "civet": ("civet",),
    "roti": ("cuissot", "epaule", "gigue"),
}


def _cut_class(product: Doc) -> str | None:
    words = normalize(short_name(product)).split()
    return next((k for k, names in CUT_CLASSES.items() if words and words[0] in names), None)


def _substitute_candidates(product: Doc) -> list[Doc]:
    """Products that may replace `product`, best first: the house's usual substitute (product context entries),
    then the same kind of cut in the same category (same animal first, then nearest price). Nothing else:
    a stew cut never replaces a steak cut, and a product without a known equivalent gets no substitute."""
    usual: list[str] = []
    for e in crud.context_entries.rows.values():
        if e.get("entityType") == "product" and e.get("entityId") == product["id"] and e.get("title") in ("Substitution habituelle", "Rupture en cours"):
            usual += re.findall(r"prd_\d+", e.get("body") or "")
            body = normalize(e.get("body") or "")
            usual += [p["id"] for p in crud.products.rows.values() if p["id"] != product["id"] and normalize(short_name(p)) in body]
    cut = _cut_class(product)
    words = {w for w in normalize(short_name(product)).split()[1:] if len(w) > 3 and w not in ("sous", "vide", "frais", "fraiche", "pare", "avec")}
    same = [
        p for p in crud.products.rows.values()
        if p["id"] != product["id"] and p["category"] == product["category"] and cut and _cut_class(p) == cut
    ]  # fmt: skip
    same.sort(key=lambda p: (not (words & set(normalize(short_name(p)).split())), abs(p["price"] - product["price"])))
    seen: list[str] = []
    for pid in [*usual, *[p["id"] for p in same]]:
        p = crud.products.get(pid)
        if p and p["active"] and pid != product["id"] and pid not in seen:
            seen.append(pid)
    return [crud.products.rows[pid] for pid in seen]


def _supply_by(product_id: str, by_key: str) -> float:
    """Stock free now + what purchase orders bring in time for a truck leaving at `by_key` (date + hour)."""
    level = stock_levels().get(product_id) or {"available": 0}
    incoming, _ = _incoming(product_id)
    return round3(max(0, level["available"]) + sum(r["qty"] for r in incoming if r["usableFrom"] <= by_key))


def _backorder_slot(client: Doc, not_before: str, after_date: str | None = None) -> tuple[str, str] | None:
    """(date, truck key) of the first tour of the client's zone, after today (and after `after_date`), that leaves once
    the goods usable from `not_before` (date + hour) can be on it."""
    t = today()
    zone = client.get("zone", "")
    for i in range(1, 15):
        d = add_days(t, i)
        if (after_date and d <= after_date) or not routing.zone_served_on(zone, d):
            continue
        route = routing.route_for(zone, d)
        key = truck_key(d, route.get("departureTime") if route else None)
        if key >= not_before:
            return d, key
    return None


def _analyse(product_id: str) -> Doc | None:
    """The full picture for one product: stock, supply, affected lines with their allocation. None if not short."""
    product = crud.products.get(product_id)
    if not product:
        return None
    t = today()
    level = stock_levels().get(product_id) or {"onHand": 0, "reserved": 0, "available": 0, "incoming": 0}
    incoming, drafts = _incoming(product_id)
    calls = _calls_for(product_id)
    done_lines = {(c["order"]["id"], c["order"]["lineId"]) for c in calls if c["kind"] == "client" and c["status"] == "done"}
    committed_orders = {c["outcome"]["backorderOrderId"] for c in calls if c.get("outcome", {}).get("backorderOrderId")}

    items: list[Doc] = []
    picked = 0.0
    horizon = add_days(t, HORIZON_DAYS)
    for o in crud.orders.rows.values():
        if o["status"] not in ("to_validate", "confirmed", "prepared") or o["deliveryDate"] < t:
            continue
        if o["deliveryDate"] > horizon and o["id"] not in committed_orders:
            continue  # further than tomorrow: La prévision handles it (services/forecast.py)
        for l in o["lines"]:
            if l["productId"] != product_id:
                continue
            prepared = l.get("preparedQty") if o["status"] == "prepared" else None
            if prepared is not None:
                picked += prepared
                if prepared >= l["qty"] * SHORT_PICK_RATIO:
                    continue  # picked normally
                kind, need = "short_picked", floor_qty(l["qty"] - prepared, product["unit"]) or round3(l["qty"] - prepared)
            else:
                kind, need = "unpicked", l["qty"]
            client = crud.clients.require(o["clientId"])
            profile = client_profile(client)
            score, why = client_score(profile)
            items.append({
                "orderId": o["id"], "number": o["number"], "lineId": l["id"], "clientId": client["id"], "clientName": client["name"],
                "status": o["status"], "deliveryDate": o["deliveryDate"], "kind": kind, "ordered": l["qty"],
                **({"prepared": prepared} if prepared is not None else {}),
                "need": need, "unitPrice": l["unitPrice"], "score": score, "scoreReasons": why,
                "committed": o["id"] in committed_orders, "settled": (o["id"], l["id"]) in done_lines,
                **_stop_info(o),
                "_client": client, "_profile": profile,
            })  # fmt: skip

    short_picked = [i for i in items if i["kind"] == "short_picked"]
    if not items or (not short_picked and level["available"] >= -1e-6):
        return None

    # Supply over time, to the hour: stock not yet picked today, then each purchase order from the moment it can leave
    # again (its arrival hour + one hour on the dock). A truck is served by what is usable when it leaves.
    free_now = round3(max(0, level["onHand"] - picked))
    supply = [(f"{t}T00:00", free_now)] + [(r["usableFrom"], r["qty"]) for r in incoming]
    first_supply = next((k for k, q in sorted(supply) if q > 0), None)

    todo = [i for i in items if not i["settled"]]
    for i in todo:
        if i["kind"] == "unpicked":
            i["target"], i["_key"] = i["deliveryDate"], truck_key(i["deliveryDate"], i.get("truckLeaves"))
        else:  # already left out of today's picking: the earliest we can deliver is a later tour
            slot = _backorder_slot(i["_client"], first_supply) if first_supply else None
            i["target"], i["_key"] = slot if slot else (None, None)
    keys = sorted({k for k, _ in supply} | {i["_key"] for i in todo if i.get("_key")})

    def cum(k: str) -> float:
        return sum(q for sk, q in supply if sk <= k)

    given: list[tuple[str, float]] = []

    def room(k: str) -> float:
        return min(cum(x) - sum(q for gk, q in given if gk <= x) for x in keys if x >= k)

    def worth(x: float, need: float) -> float:
        return 0 if x < min(need, max(0.5, need * 0.1)) else min(x, need)  # a crumb is not worth a delivery

    ranked = sorted(todo, key=lambda i: (not i["committed"], -i["score"], i["deliveryDate"], i["number"]))
    for rank, i in enumerate(ranked, start=1):
        i["rank"] = rank
        i["allocated"] = worth(floor_qty(min(i["need"], room(i["_key"])), product["unit"]), i["need"]) if i.get("_key") else 0
        if i["allocated"]:
            given.append((i["_key"], i["allocated"]))
    # Nothing in time for his truck, but goods arrive later (the supplier announced an hour after the departure, or a
    # later day): the same quantity can go on his next tour.
    for i in ranked:
        later = next((k for k, q in sorted(supply) if q > 0 and i.get("_key") and k > i["_key"]), None)
        rest = round3(i["need"] - i["allocated"])
        if i["kind"] != "unpicked" or rest <= 0 or not later:
            continue
        slot = _backorder_slot(i["_client"], later, after_date=i["deliveryDate"])
        if slot and slot[1] not in keys:
            keys = sorted([*keys, slot[1]])
        qty = worth(floor_qty(min(rest, room(slot[1])), product["unit"]), rest) if slot else 0
        if qty:
            i["later"] = {"date": slot[0], "qty": qty}
            given.append((slot[1], qty))
    for i in items:
        if i["settled"]:
            i["state"] = "settled"
        elif i["kind"] == "unpicked" and i["allocated"] >= i["need"]:
            i["state"] = "served"
        else:
            i["state"] = "to_call"

    supplier = crud.suppliers.get(product.get("mainSupplierId") or "") or {}
    demand_total = round3(sum(i["need"] for i in todo))
    supply_total = round3(sum(q for _, q in supply))
    return {
        "productId": product_id,
        "name": product["name"],
        "shortName": short_name(product),
        "unit": product["unit"],
        "origin": product.get("origin"),
        "price": product["price"],
        "onHand": level["onHand"],
        "reserved": level["reserved"],
        "available": level["available"],
        "freeNow": free_now,
        "incoming": incoming,
        "draftPurchaseOrders": drafts,
        "demand": demand_total,
        "supply": supply_total,
        "gap": round3(max(0, demand_total - supply_total)),
        "reason": _reason(product, drafts),
        "supplier": compact({"id": supplier.get("id"), "name": supplier.get("name"), "city": supplier.get("city")}),
        "lines": items,
        "_product": product,
        "_supplier": supplier,
    }


def _public(node):
    """Drop the private keys (leading underscore) before returning a document."""
    if isinstance(node, dict):
        return {k: _public(v) for k, v in node.items() if not k.startswith("_")}
    if isinstance(node, list):
        return [_public(x) for x in node]
    return node


def _short_product_ids() -> list[str]:
    t = today()
    levels = stock_levels()
    ids: set[str] = {pid for pid, lv in levels.items() if lv["available"] < -1e-6}
    for o in crud.orders.rows.values():
        if o["status"] != "prepared" or o["deliveryDate"] < t:
            continue
        for l in o["lines"]:
            p = l.get("preparedQty")
            if p is not None and p < l["qty"] * SHORT_PICK_RATIO:
                ids.add(l["productId"])
    return sorted(ids)


def list_shortages() -> list[Doc]:
    """GET /api/shortages — every short product with its affected lines, allocation and calls. Biggest gap first."""
    out = []
    for pid in _short_product_ids():
        s = _analyse(pid)
        if s:
            out.append({**_public(s), "calls": [call_summary(c) for c in sorted(_calls_for(pid), key=_call_order)]})
    return sorted(out, key=lambda s: -s["demand"] * s["price"])


def get_shortage(product_id: str) -> Doc:
    crud.products.require(product_id)
    s = _analyse(product_id)
    if not s:
        raise bad_request("not_short", f"{crud.products.rows[product_id]['name']} n'est pas en rupture")
    return {**_public(s), "calls": [call_summary(c) for c in sorted(_calls_for(product_id), key=_call_order)]}


# ───────── Building the call briefs ─────────


def _options(s: Doc, i: Doc) -> list[Doc]:
    """The only things the agent may offer on this call, in the order to offer them."""
    product, unit, profile = s["_product"], s["unit"], i["_profile"]
    options: list[Doc] = []
    need, alloc = i["need"], i["allocated"]
    if i["kind"] == "short_picked":
        if alloc > 0:
            full = alloc >= need
            options.append({
                "code": "backorder", "qty": alloc, "date": i["target"], "unitPrice": i["unitPrice"],
                "label": f"{fr_qty(alloc, unit)} de {s['shortName']} livrés {fr_date(i['target'])}" + ("" if full else f" (sur les {fr_qty(need, unit)} manquants)"),
            })  # fmt: skip
    else:
        if 0 < alloc < need:
            options.append({
                "code": "partial", "qty": alloc, "date": i["deliveryDate"], "unitPrice": i["unitPrice"],
                "label": f"{fr_qty(alloc, unit)} de {s['shortName']} au lieu de {fr_qty(need, unit)}, livrés {fr_date(i['deliveryDate'])}",
            })  # fmt: skip
        if i.get("later"):  # what we cannot put on his truck can go on a later tour, with an order he already has that day if any
            later = i["later"]
            uncovered = round3(need - alloc - later["qty"])  # what we cannot deliver at all, even later
            joins = next((o for o in _upcoming_orders(i["clientId"], i["orderId"]) if o["deliveryDate"] == later["date"]), None)
            options.append(compact({
                "code": "backorder", "qty": later["qty"], "date": later["date"], "unitPrice": i["unitPrice"],
                "withPartial": True if alloc > 0 else None, "joinsOrder": joins["number"] if joins else None,
                "notCovered": uncovered if uncovered > 0 else None,
                "label": f"{'le reste, ' if alloc > 0 and uncovered <= 0 else ''}{fr_qty(later['qty'], unit)} de {s['shortName']}{' de plus' if alloc > 0 and uncovered > 0 else ''} livrés {fr_date(later['date'])}"
                + (", avec sa commande déjà prévue ce jour-là" if joins else "")
                + (f" ; les {fr_qty(uncovered, unit)} restants, nous ne pourrons pas les livrer" if uncovered > 0 else ""),
            }))  # fmt: skip

    # A substitute only for clients who accept them, and only if it can still get on the truck.
    can_load = not (i["kind"] == "short_picked" and i.get("truckLeft"))
    if "no_substitution" not in profile["rules"] and can_load:
        missing = round3(need - (alloc if i["kind"] == "unpicked" else 0))
        for alt in _substitute_candidates(product):
            if len([o for o in options if o["code"] == "substitute"]) >= 2:
                break
            if "no_frozen" in profile["rules"] and alt["category"] == "surgeles":
                continue
            stock = _supply_by(alt["id"], truck_key(i["deliveryDate"], i.get("truckLeaves")))
            qty = floor_qty(min(missing, stock), alt["unit"])
            if qty < missing * 0.5 or qty <= 0:
                continue
            price = pricing.price_for(i["clientId"], alt["id"], qty)
            options.append({
                "code": "substitute", "productId": alt["id"], "productName": alt["name"], "qty": qty, "unitPrice": price,
                "date": i["deliveryDate"], "origin": alt.get("origin"),
                **({"askFirst": True} if "substitution_unknown" in profile["rules"] else {}),
                "label": f"{fr_qty(qty, alt['unit'])} de {short_name(alt)} à la place ({alt.get('origin') or 'origine à préciser'}, {fr_num(price)} € le {UNIT_FR.get(alt['unit'], alt['unit'])})",
            })  # fmt: skip
    options.append({
        "code": "remove",
        "label": f"on ne livre pas le {s['shortName']} cette fois, la ligne est déduite de la facture"
        if i["kind"] == "short_picked" else f"on retire le {s['shortName']} de la commande",
    })  # fmt: skip
    return options


def _upcoming_orders(client_id: str, exclude_id: str | None = None) -> list[Doc]:
    """The client's next orders (after today, not yet prepared), soonest first: where a remainder can be added."""
    t = today()
    rows = [
        {"id": o["id"], "number": o["number"], "deliveryDate": o["deliveryDate"], "status": o["status"], "lineCount": len(o["lines"])}
        for o in crud.orders.rows.values()
        if o["clientId"] == client_id and o["id"] != exclude_id and o["status"] in ("draft", "to_validate", "confirmed") and o["deliveryDate"] > t
    ]  # fmt: skip
    return sorted(rows, key=lambda o: o["deliveryDate"])[:3]


def _log_change(order_id: str, text: str) -> None:
    """Keep on the order itself what a call changed (quantity, product, delivery date), for whoever opens it later."""
    o = crud.orders.get(order_id)
    if o:
        orders._save({**o, "changes": [*(o.get("changes") or []), {"at": now(), "text": text[:1].upper() + text[1:]}]})


def _allocation_reason(s: Doc, i: Doc, n: int) -> str:
    why = ", ".join(i["scoreReasons"]) or "aucun critère particulier"
    unit = s["unit"]
    if i["allocated"] >= i["need"]:
        got = f"reçoit ses {fr_qty(i['need'], unit)} {fr_date(i['target'])}"
    elif i["allocated"] > 0:
        got = f"reçoit {fr_qty(i['allocated'], unit)} sur {fr_qty(i['need'], unit)} {fr_date(i['target'])}"
    elif i.get("later"):
        got = (f"rien pour son camion {fr_date(i['deliveryDate'])} (départ {fr_hour(i.get('truckLeaves') or DEFAULT_DEPARTURE)}, la marchandise "
               f"n'est chargeable qu'après) ; {fr_qty(i['later']['qty'], unit)} possibles {fr_date(i['later']['date'])}")  # fmt: skip
    elif s["supply"] > 0:
        got = f"rien d'attribué : les {fr_qty(s['supply'], unit)} disponibles vont aux clients prioritaires"
    else:
        got = "rien d'attribué : aucun arrivage confirmé"
    return f"Priorité {i['rank']} sur {n} ({why}) — {got}."


def _client_brief(s: Doc, i: Doc, n: int) -> Doc:
    product, order = s["_product"], crud.orders.require(i["orderId"])
    company = get_meta().get("company", "le grossiste")
    profile = i["_profile"]
    next_in = s["incoming"][0] if s["incoming"] else None
    when = fr_date(i["deliveryDate"])
    # What is really missing on the delivery day: what the client needs minus what we can still put on that truck.
    on_time = i["allocated"] if i["allocated"] and (i.get("target") or "9999") <= i["deliveryDate"] else 0
    short = round(i["need"] - on_time, 3)
    tu = profile.get("register") == "tu"
    first_name = ((profile.get("contacts") or [{}])[0].get("name") or "").split(" ")[0]
    day = "ce matin" if i["deliveryDate"] == today() else when
    you = "t'" if tu else "vous "
    if on_time > 0:
        can = f"On peut {you}en livrer {fr_qty(on_time, s['unit'])}."
    elif (i.get("prepared") or 0) >= 1:
        can = f"Il y en a {fr_qty(i['prepared'], s['unit'])} dans {'ta' if tu else 'votre'} livraison."
    else:
        can = f"On ne pourra pas {you}en livrer {day}."
    opening = (
        f"Bonjour{' ' + first_name if tu and first_name else ''}, c'est {company}. "
        f"{'Je t’appelle pour ta' if tu else 'Je vous appelle pour votre'} commande "
        f"{'de ce matin' if i['deliveryDate'] == today() else 'de ' + when} : "
        f"on n'a pas assez de {s['shortName']} pour {'te' if tu else 'vous'} livrer les {fr_qty(i['ordered'], s['unit'])}. {can}"
    )
    others = [crud.products.rows[l["productId"]]["name"] for l in order["lines"] if l["id"] != i["lineId"] and l["productId"] in crud.products.rows]
    return {
        "kind": "client",
        "productId": s["productId"],
        "client": profile,
        "order": compact({
            "id": order["id"], "number": order["number"], "lineId": i["lineId"], "status": order["status"],
            "deliveryDate": order["deliveryDate"], "totalHt": order["totalHt"], "unitPrice": i["unitPrice"],
            "routeName": i.get("routeName"), "driver": i.get("driver"), "truckLeaves": i.get("truckLeaves"),
            "eta": i.get("eta"), "truckLeft": i.get("truckLeft", False), "otherLines": others,
        }),  # fmt: skip
        "shortage": compact({
            "productId": product["id"], "name": product["name"], "shortName": s["shortName"], "unit": s["unit"],
            "origin": product.get("origin"), "ordered": i["ordered"], "prepared": i.get("prepared"), "missing": i["need"],
            "shortOnDelivery": short, "allocated": i["allocated"], "allocatedDate": i.get("target") if i["allocated"] else None, "reason": s["reason"],
            "nextArrival": compact({"qty": next_in["qty"], "date": next_in["expectedDate"], "supplierName": next_in["supplierName"]}) if next_in else None,
        }),  # fmt: skip
        "options": _options(s, i),
        "upcomingOrders": _upcoming_orders(i["clientId"], i["orderId"]),
        "score": i["score"],
        "allocationReason": _allocation_reason(s, i, n),
        "opening": opening,
    }


def _supplier_brief(s: Doc) -> Doc | None:
    product, supplier = s["_product"], s["_supplier"]
    if not supplier:
        return None
    company = get_meta().get("company", "le grossiste")
    contact = (supplier.get("contacts") or [{}])[0]
    sent = next((r for r in s["incoming"] if r["supplierId"] == supplier["id"]), None)
    draft = next((r for r in s["draftPurchaseOrders"] if r["supplierId"] == supplier["id"]), None)
    usual = purchasing.purchase_price(supplier["id"], product["id"])
    confirmed = sum(r["qty"] for r in s["incoming"])
    extra = floor_qty(max(0, s["demand"] - s["freeNow"] - confirmed) + (0.49 if s["unit"] == "kg" else 0.99), s["unit"])
    unit = s["unit"]
    if sent:
        need = f"vous nous confirmez les {fr_qty(sent['qty'], unit)} de {s['shortName']} pour {fr_date(sent['expectedDate'])} ?"
        if extra > 0:
            need += f" Et il nous en faudrait {fr_qty(extra, unit)} de plus."
        ref = f"notre commande {sent['number'][-3:]}"
    elif draft:
        need = f"est-ce que vous pouvez nous fournir {fr_qty(max(extra, draft['qty']), unit)} de {s['shortName']}, et pour quand ?"
        ref = "une commande à confirmer"
    else:
        need = f"il nous faudrait {fr_qty(extra, unit)} de {s['shortName']}, vous pouvez nous livrer quand ?"
        ref = "un besoin urgent"
    return {
        "kind": "supplier",
        "productId": s["productId"],
        "supplier": compact({
            "id": supplier["id"], "name": supplier["name"], "city": supplier.get("city"), "contact": contact.get("name"),
            "role": contact.get("role"), "phone": contact.get("phone"), "leadTimeDays": supplier.get("leadTimeDays"),
            "minOrderAmount": supplier.get("minOrderAmount"), "notes": supplier.get("notes"),
            "learned": learned_lines("supplier", supplier["id"]) or None,  # from earlier calls (fiche relation)
        }),  # fmt: skip
        "purchaseOrder": compact(sent) if sent else None,
        "draftPurchaseOrder": compact(draft) if draft else None,
        "shortage": compact({
            "productId": product["id"], "name": product["name"], "shortName": s["shortName"], "unit": unit,
            "demand": s["demand"], "freeNow": s["freeNow"], "confirmedIncoming": round3(confirmed), "gap": s["gap"],
            "clientsWaiting": len([i for i in s["lines"] if i["state"] == "to_call"]), "reason": s["reason"],
        }),  # fmt: skip
        "asks": compact({
            "confirmQty": sent["qty"] if sent else None,
            "confirmDate": sent["expectedDate"] if sent else None,
            "draftQty": max(draft["qty"], extra) if draft and not sent else None,
            "extraQty": extra if extra > 0 and (sent or not draft) else None,
            "usualPrice": usual,
            "maxPrice": round2(usual * PRICE_TOLERANCE),
        }),  # fmt: skip
        "score": 99,
        "opening": f"Bonjour{' ' + contact['name'].split()[0] if contact.get('name') else ''}, c'est {company}. Je vous appelle pour {ref} : {need}",
    }


def _call_order(c: Doc) -> tuple:
    """Queue order: supplier first, then clients whose truck has not left, then trucks on the road, then later days."""
    if c.get("trigger") == "forecast":  # early calls from the forecast (services/forecast.py) come after today's shortage calls
        f = c.get("forecast") or {}
        return (4, f.get("orderBy") or "", "", -int(f.get("valueAtRisk") or 0), c["id"])
    if c["kind"] == "supplier":
        return (0, "", "", 0, c["id"])
    o = c["order"]
    bucket = 1 if (o["deliveryDate"] == today() and not o.get("truckLeft")) else 2 if o["deliveryDate"] == today() else 3
    return (bucket, o["deliveryDate"], o.get("truckLeaves") or o.get("eta") or "", -c.get("score", 0), c["id"])


def call_summary(c: Doc) -> Doc:
    who = c["supplier"]["name"] if c["kind"] == "supplier" else c["client"]["name"]
    return compact({
        "id": c["id"], "kind": c["kind"], "status": c["status"], "productId": c["productId"], "who": who,
        "contact": (c.get("supplier") or c.get("client") or {}).get("contact"),
        "orderNumber": c.get("order", {}).get("number"), "truckLeaves": c.get("order", {}).get("truckLeaves"),
        "truckLeft": c.get("order", {}).get("truckLeft"), "deliveryDate": c.get("order", {}).get("deliveryDate"),
        "missing": c.get("shortage", {}).get("missing"), "allocated": c.get("shortage", {}).get("allocated"),
        "options": [o["code"] for o in c.get("options", [])] or None,
        "allocationReason": c.get("allocationReason"), "outcome": c.get("outcome"), "updatedAt": c.get("updatedAt"),
    })  # fmt: skip


def _upsert_call(existing: Doc | None, brief: Doc) -> Doc:
    if existing:
        return crud.calls.put({**existing, **brief, "id": existing["id"], "status": existing["status"], "updatedAt": now()})
    return crud.calls.put({"id": crud.calls.next_id("call_", 4), "status": "todo", **brief, "createdAt": now(), "updatedAt": now()})


def _plan(ctx: Ctx, product_id: str) -> Doc | None:
    """(Re)build the calls of one product. Finished calls are never touched; open ones are refreshed in place."""
    s = _analyse(product_id)
    existing = [c for c in _calls_for(product_id) if c.get("trigger") != "forecast"]  # early calls are managed by services/forecast.py
    if not s:
        for c in existing:
            if c["status"] in OPEN_CALL:
                crud.calls.put({**c, "status": "cancelled", "updatedAt": now()})
        return None
    to_call = [i for i in s["lines"] if i["state"] == "to_call"]
    n = len([i for i in s["lines"] if not i["settled"]])
    keep: set[str] = set()

    sup = _supplier_brief(s)
    sup_call = next((c for c in existing if c["kind"] == "supplier"), None)
    if sup and not (sup_call and sup_call["status"] == "done"):
        if s["gap"] > 0 or s["draftPurchaseOrders"] or sup_call:
            keep.add(_upsert_call(sup_call, sup)["id"])
    elif sup_call:
        keep.add(sup_call["id"])

    for i in to_call:
        current = next((c for c in existing if c["kind"] == "client" and c["order"]["id"] == i["orderId"] and c["order"]["lineId"] == i["lineId"]), None)
        if current and current["status"] in ("done", "escalated"):
            keep.add(current["id"])
            continue
        keep.add(_upsert_call(current, _client_brief(s, i, n))["id"])

    for c in existing:
        if c["id"] not in keep and c["status"] in OPEN_CALL:
            crud.calls.put({**c, "status": "cancelled", "updatedAt": now()})
    return s


@transactional
def plan_product(ctx: Ctx, product_id: str) -> Doc:
    """POST /api/shortages/{productId}/plan"""
    product = crud.products.require(product_id)
    s = _plan(ctx, product_id)
    if not s:
        raise bad_request("not_short", f"{product['name']} n'est pas en rupture")
    calls = sorted(_calls_for(product_id), key=_call_order)
    open_calls = [c for c in calls if c["status"] in OPEN_CALL]
    log_event(ctx, "shortage.planned", "product", product_id,
              f"Rupture {product['name']} : {fr_qty(s['demand'], s['unit'])} à servir, {fr_qty(s['supply'], s['unit'])} disponibles ou attendus, {len(open_calls)} appel(s) à passer")  # fmt: skip
    return {**_public(s), "calls": [call_summary(c) for c in calls]}


@transactional
def plan_all(ctx: Ctx) -> list[Doc]:
    """POST /api/shortages/plan — plan every short product (and close the calls of products no longer short)."""
    ids = set(_short_product_ids()) | {c["productId"] for c in crud.calls.rows.values() if c["status"] in OPEN_CALL}
    for pid in sorted(ids):
        _plan(ctx, pid)
    out = list_shortages()
    n = sum(1 for c in crud.calls.rows.values() if c["status"] in OPEN_CALL)
    log_event(ctx, "shortage.planned", "product", out[0]["productId"] if out else "-",
              f"Cellule rupture : {len(out)} produit(s) en rupture, {n} appel(s) à passer")  # fmt: skip
    return out


# ───────── The call queue ─────────


def list_calls(status: str | None = None, kind: str | None = None, product_id: str | None = None) -> list[Doc]:
    """GET /api/calls — full briefs, in the order to make the calls. status: comma list, or "open"."""
    wanted = OPEN_CALL if status == "open" else set(status.split(",")) if status else None
    rows = [
        c for c in crud.calls.rows.values()
        if (not wanted or c["status"] in wanted) and (not kind or c["kind"] == kind) and (not product_id or c["productId"] == product_id)
    ]  # fmt: skip
    rows = sorted(rows, key=_call_order)
    return [{**c, "priority": n} for n, c in enumerate(rows, start=1)]


def get_call(id: str) -> Doc:
    return crud.calls.require(id)


def _require_open(call: Doc, kind: str) -> None:
    if call["kind"] != kind:
        raise bad_request("wrong_call_kind", f"L'appel {call['id']} est un appel {call['kind']}, pas {kind}")
    if call["status"] not in OPEN_CALL:
        raise conflict("call_closed", f"L'appel {call['id']} est déjà {call['status']}")


@transactional
def set_outcome(ctx: Ctx, id: str, input: Doc) -> Doc:
    """POST /api/calls/{id}/outcome — in_progress | no_answer | callback | escalated | todo (nothing written to orders)."""
    call = crud.calls.require(id)
    entity, entity_id = ("supplier", call["supplier"]["id"]) if call["kind"] == "supplier" else ("client", call["client"]["id"])
    if call["status"] == "done":
        # The shortage is settled, but the other party asked for something else on the way out (a discount, a callback):
        # the call stays done and the request is kept for the team.
        if input["status"] not in ("callback", "escalated") or not input.get("note"):
            raise conflict("call_closed", f"L'appel {id} est déjà terminé")
        updated = crud.calls.put({**call, "followUp": input["note"], "updatedAt": now()})
        log_event(ctx, "call.follow_up", entity, entity_id, f"Suite à donner après l'appel {call_summary(call)['who']} : {input['note']}")
        return updated
    updated = crud.calls.put(compact({**call, "status": input["status"], "note": input.get("note") or call.get("note"), "updatedAt": now()}))
    who = call_summary(call)["who"]
    label = {"in_progress": "en cours", "no_answer": "sans réponse", "callback": "à rappeler", "escalated": "transmis à l'équipe", "todo": "à passer"}[input["status"]]
    log_event(ctx, "call.updated", entity, entity_id, f"Appel {who} : {label}" + (f" — {input['note']}" if input.get("note") else ""))
    return updated


# ───────── Supplier answer ─────────


@transactional
def supplier_answer(ctx: Ctx, id: str, input: Doc) -> Doc:
    """POST /api/calls/{id}/supplier-answer — what the supplier said: confirmedQty (of what was already ordered),
    date, extraQty (+ extraDate), price. Updates / creates purchase orders, logs the supplier event, re-plans the client calls."""
    call = crud.calls.require(id)
    _require_open(call, "supplier")
    product = crud.products.require(call["productId"])
    supplier = crud.suppliers.require(call["supplier"]["id"])
    unit = product["unit"]
    usual = purchasing.purchase_price(supplier["id"], product["id"])
    price = input.get("price")
    too_expensive = price is not None and price > usual * PRICE_TOLERANCE
    said: list[str] = []
    result: Doc = {}
    # The voice agent records, the buyer validates: what it « orders » here is a purchase order « à valider », which
    # already counts as expected supply (purchasing.send_purchase_order does not send when the agent asks).
    waits = orders.needs_person(ctx)
    ordered, to_validate = ("enregistrés", " (commande à valider par l'acheteur)") if waits else ("commandés", "")

    def edit_line(po: Doc, line_id: str, qty: float | None, date_: str | None, unit_price: float | None, note: str) -> Doc:
        lines = [
            {**l, **({"qty": round3(l["receivedQty"] + qty)} if qty is not None else {}), **({"unitPrice": round2(unit_price)} if unit_price is not None else {})}
            if l["id"] == line_id else l for l in po["lines"]
        ]  # fmt: skip
        lines = [l for l in lines if l["qty"] > 0 or l["id"] != line_id] or lines
        merged = {
            **po, "lines": lines, **({"expectedDate": date_} if date_ else {}), **({"expectedTime": hour} if hour else {}),
            "note": " · ".join(x for x in [po.get("note"), note] if x),
        }  # fmt: skip
        return purchasing._save(merged)

    def at(date_: str, hour_: str | None) -> str:
        """« pour demain mercredi (arrivée 14 h, chargeable à partir de 15 h) » — only when the supplier gave an hour."""
        if not hour_:
            return f"pour {fr_date(date_)}"
        ready = usable_from(date_, hour_)
        when_ready = fr_hour(ready[11:]) if ready[:10] == date_ else f"{fr_date(ready[:10])} {fr_hour(ready[11:])}"
        return f"pour {fr_date(date_)} (arrivée {fr_hour(hour_)}, chargeable à partir de {when_ready})"

    ref = call.get("purchaseOrder") or call.get("draftPurchaseOrder")
    po = crud.purchase_orders.get(ref["purchaseOrderId"]) if ref else None
    confirmed = input.get("confirmedQty")
    when = input.get("date")
    hour = parse_hour(input.get("time"))  # an hour clearly announced on the phone replaces the 04:30 default
    stamp = f"Confirmé par téléphone ({ctx.actor_name or 'agent vocal'})" + (f" : {input['time']}" if input.get("time") else "")

    if po and po["status"] in ("to_validate", "sent", "partially_received"):
        qty = confirmed if confirmed is not None and abs(confirmed - ref["qty"]) > 1e-6 else None
        before = purchasing.snapshot(po)
        edit_line(po, ref["lineId"], qty, when, None, stamp)
        result["purchaseOrderId"] = po["id"]
        said.append(f"{fr_qty(confirmed if confirmed is not None else ref['qty'], unit)} confirmés {at(when or ref['expectedDate'], hour)}")
        moved = qty is not None or (when and when != po.get("expectedDate")) or (hour and hour != po.get("expectedTime"))
        if moved and waits and po["status"] != "to_validate":  # a sent order changed on the supplier's word: for the buyer to validate
            purchasing.flag_pending(ctx, po["id"], f"{said[-1]}, annoncé par le fournisseur au téléphone", before)
            result["toValidate"] = True
            said[-1] += " (changement à valider par l'acheteur)"
        elif waits and po["status"] == "to_validate":
            result["toValidate"] = True
    elif po and po["status"] == "draft":
        qty = confirmed if confirmed is not None else input.get("extraQty")
        if qty and qty > 0 and not too_expensive:
            edit_line(po, ref["lineId"], qty, when, price, stamp)
            purchasing.send_purchase_order(ctx, po["id"])
            result["purchaseOrderId"] = po["id"]
            said.append(f"{fr_qty(qty, unit)} {ordered} {at(when or ref['expectedDate'], hour)}{to_validate}")
            if waits:
                result["toValidate"] = True
        elif qty and qty > 0:
            edit_line(po, ref["lineId"], qty, when, price, f"Prix annoncé {fr_num(price)} € : à valider par l'acheteur")
            result["needsValidation"] = po["id"]
            said.append(f"{fr_qty(qty, unit)} possibles à {fr_num(price)} €, au-dessus du prix habituel ({fr_num(usual)} €) : à valider")
        else:
            edit_line(po, ref["lineId"], None, None, None, "Fournisseur : pas de marchandise")
            said.append("pas de marchandise disponible")

    extra = input.get("extraQty") if not (po and po["status"] == "draft") else None
    if extra and extra > 0:
        created = purchasing.create_purchase_order(ctx, compact({
            "supplierId": supplier["id"],
            "expectedDate": input.get("extraDate") or when,
            "lines": [compact({"productId": product["id"], "qty": extra, "unitPrice": price})],
            "note": f"{'Commande anticipée (prévision)' if call.get('trigger') == 'forecast' else 'Complément rupture'}, commandé par téléphone ({ctx.actor_name or 'agent vocal'})",
        }))  # fmt: skip
        extra_hour = hour if not po or not input.get("extraDate") or input.get("extraDate") == when else None
        if extra_hour:  # the announced hour is the one of this delivery only if no other date was given for it
            created = purchasing._save({**created, "expectedTime": extra_hour})
        if too_expensive:
            result["needsValidation"] = created["id"]
            said.append(f"{fr_qty(extra, unit)} de plus possibles à {fr_num(price)} €, au-dessus du prix habituel ({fr_num(usual)} €) : brouillon à valider par l'acheteur")
        else:
            purchasing.send_purchase_order(ctx, created["id"])
            result["extraPurchaseOrderId"] = created["id"]
            said.append(f"{fr_qty(extra, unit)} de plus {ordered} {at(created['expectedDate'], extra_hour)}{to_validate}")
            if waits:
                result["toValidate"] = True
    if not said:
        said.append("rien de confirmé")

    summary = " ; ".join(said)
    ev = supplier_events.create_supplier_event(ctx, supplier["id"], compact({
        "type": "call",
        "title": f"Appel {'anticipé (prévision)' if call.get('trigger') == 'forecast' else 'rupture'} : {product['name']}",
        "description": f"{summary}." + (f" {input['note']}" if input.get("note") else ""),
        "channel": "phone",
        "purchaseOrderId": result.get("purchaseOrderId") or result.get("extraPurchaseOrderId") or result.get("needsValidation"),
        "productIds": [product["id"]],
    }))  # fmt: skip
    status = "escalated" if result.get("needsValidation") and len(result) == 1 else "done"
    if result.get("toValidate"):
        summary += ". Le fournisseur est prévenu dès que l'acheteur a validé"
    crud.calls.put({**call, "status": status, "outcome": compact({**result, "answer": compact(input), "summary": summary, "supplierEventId": ev["id"]}), "updatedAt": now()})
    _plan(ctx, product["id"])  # the supply changed: refresh the client calls
    return {
        "call": crud.calls.require(id),
        "shortage": (get_shortage(product["id"]) if _analyse(product["id"]) else None),
    }


# ───────── Client resolution ─────────


def _resolve_complaints(ctx: Ctx, client_id: str, order_id: str, product_id: str, resolution: str) -> list[str]:
    ids = []
    for e in list(crud.client_events.rows.values()):
        if e.get("clientId") == client_id and e.get("status") == "open" and e.get("orderId") == order_id and product_id in (e.get("productIds") or []):
            client_events.update_client_event(ctx, e["id"], {"status": "resolved", "resolution": resolution})
            ids.append(e["id"])
    return ids


def _patch_line(order: Doc, line_id: str, patch: Doc) -> Doc:
    """Edit a line whatever the order status (a prepared order only accepts preparedQty / note through the API)."""
    return orders._save({**order, "lines": [{**l, **patch} if l["id"] == line_id else l for l in order["lines"]]})


@transactional
def resolve(ctx: Ctx, id: str, input: Doc) -> Doc:
    """POST /api/calls/{id}/resolve — the client chose one of the brief's options: backorder | partial | substitute | remove.
    Writes the order change, creates the back-order, resolves the open complaint, closes the call."""
    call = crud.calls.require(id)
    _require_open(call, "client")
    code = input["optionCode"]
    offered = [o for o in call["options"] if o["code"] == code and (code != "substitute" or not input.get("productId") or o["productId"] == input["productId"])]
    if not offered:
        raise bad_request("option_not_offered", f"L'option « {code} » n'est pas proposée pour cet appel ({', '.join(o['code'] for o in call['options'])})")
    option = offered[0]
    qty = input.get("qty") if input.get("qty") is not None else option.get("qty")
    if qty is not None and (qty <= 0 or qty > option.get("qty", qty) + 1e-6):
        raise bad_request("invalid_qty", f"Quantité hors de l'option proposée (maximum {fr_num(option['qty'])})")

    order = crud.orders.require(call["order"]["id"])
    line = next((l for l in order["lines"] if l["id"] == call["order"]["lineId"]), None)
    if not line:
        raise conflict("line_gone", f"La ligne n'existe plus sur {order['number']}")
    product = crud.products.require(call["productId"])
    unit, name = product["unit"], short_name(product)
    client = crud.clients.require(order["clientId"])
    prepared = order["status"] == "prepared"
    result: Doc = {"optionCode": code}
    extra = f" {input['note']}" if input.get("note") else ""
    # The voice agent records, a person validates: its changes are applied (the allocation of the others depends on
    # them) and each order it touched is marked « modification à valider », with what it was before.
    waits = orders.needs_person(ctx)
    was: dict[str, tuple[Doc, int]] = {order["id"]: (orders.snapshot(order), orders.pending_count(order))}

    def later_delivery(q: float, date_: str) -> Doc:
        """Put `q` on the client's delivery of `date_`: on the order he already has that day, else on a new confirmed one."""
        joined = next((o for o in _upcoming_orders(client["id"], order["id"]) if o["deliveryDate"] == date_), None)
        new_line = {"productId": product["id"], "qty": q, "unitPrice": line["unitPrice"], "note": f"Reliquat de {order['number']}"}
        if joined:
            current = crud.orders.require(joined["id"])
            was[joined["id"]] = (orders.snapshot(current), orders.pending_count(current))
            orders.add_line(ctx, joined["id"], new_line)
            target = crud.orders.require(joined["id"])
        else:
            target = orders.create_order(ctx, {
                "clientId": client["id"], "deliveryDate": date_, "lines": [new_line],
                "note": f"Reliquat de {order['number']} (rupture {product['name']})", "source": "voice_agent" if ctx.actor == "voice_agent" else "phone",
            })  # fmt: skip
            orders.confirm_order(ctx, target["id"])  # asked by the voice agent: recorded « à valider », not confirmed
        pending.append((target["id"], f"{fr_qty(q, unit)} de {name} ajoutés : reliquat de {order['number']}, livraison déplacée de {fr_date(order['deliveryDate'])} à {fr_date(date_)}"))
        return target

    pending: list[tuple[str, str]] = []  # written on the orders once every other write of this call is done
    change = ""
    if code == "backorder":
        new = later_delivery(qty, option["date"])
        change = f"{name} : {fr_qty(qty, unit)} reportés de {fr_date(order['deliveryDate'])} à {fr_date(option['date'])} ({new['number']})"
        if prepared:
            _patch_line(order, line["id"], {"note": f"Rupture : reliquat de {fr_qty(qty, unit)} livré {fr_date(option['date'])} ({new['number']})"})
        elif len(order["lines"]) == 1:  # not prepared yet: the line moves to the later delivery
            orders.cancel_order(ctx, order["id"])
        else:
            orders.delete_line(ctx, order["id"], line["id"])
        result.update({"backorderOrderId": new["id"], "backorderNumber": new["number"], "qty": qty, "date": option["date"]})
        summary = f"reliquat de {fr_qty(qty, unit)} de {name} livré {fr_date(option['date'])} (commande {new['number']})"
    elif code == "partial":
        if prepared:
            _patch_line(order, line["id"], {"preparedQty": qty, "note": f"Rupture : {fr_qty(qty, unit)} au lieu de {fr_qty(line['qty'], unit)}, accord du client"})
        else:
            orders.update_line(ctx, order["id"], line["id"], {"qty": qty, "note": f"Rupture : {fr_qty(qty, unit)} au lieu de {fr_qty(line['qty'], unit)}, accord du client"})
        result.update({"qty": qty})
        summary = f"{fr_qty(qty, unit)} de {name} au lieu de {fr_qty(line['qty'], unit)}"
        change = f"{name} : {fr_qty(qty, unit)} au lieu de {fr_qty(line['qty'], unit)}, accord du client"
        rest = next((o for o in call["options"] if o["code"] == "backorder"), None) if input.get("restLater") else None
        if rest:  # he takes what we have now, and the rest on a later delivery
            new = later_delivery(rest["qty"], rest["date"])
            result.update({"backorderOrderId": new["id"], "backorderNumber": new["number"], "restQty": rest["qty"], "date": rest["date"]})
            gap = rest.get("notCovered") or 0  # part of the order nobody can deliver: said to the client, written on the order
            if gap > 0:
                result["notCovered"] = gap
                summary += f" ; {fr_qty(rest['qty'], unit)} de plus livrés {fr_date(rest['date'])} (commande {new['number']}) ; {fr_qty(gap, unit)} non livrés"
                change += f" ; {fr_qty(rest['qty'], unit)} de plus livrés {fr_date(rest['date'])} ({new['number']}) ; {fr_qty(gap, unit)} non livrés"
            else:
                summary += f" ; le reste, {fr_qty(rest['qty'], unit)}, livré {fr_date(rest['date'])} (commande {new['number']})"
                change += f" ; le reste ({fr_qty(rest['qty'], unit)}) reporté à {fr_date(rest['date'])} ({new['number']})"
    elif code == "substitute":
        alt = crud.products.require(option["productId"])
        new_line = orders._build_line(client["id"], {"productId": alt["id"], "qty": qty, "unitPrice": option.get("unitPrice"),
                                                    "substituteFor": product["id"], "note": f"Remplace {product['name']}, accord du client"})  # fmt: skip
        current = crud.orders.require(order["id"])
        if prepared:
            new_line["preparedQty"] = qty
            lines = [{**l, "note": f"Rupture : remplacé par {alt['name']}"} if l["id"] == line["id"] else l for l in current["lines"]]
        else:
            lines = [l for l in current["lines"] if l["id"] != line["id"]]
        orders._save({**current, "lines": [*lines, new_line]})
        result.update({"productId": alt["id"], "qty": qty, "unitPrice": new_line["unitPrice"]})
        summary = f"{name} remplacé par {fr_qty(qty, alt['unit'])} de {short_name(alt)} ({fr_num(new_line['unitPrice'])} €), accord du client"
        change = f"{name} remplacé par {fr_qty(qty, alt['unit'])} de {short_name(alt)}, accord du client"
    else:  # remove
        if prepared:
            _patch_line(order, line["id"], {"note": "Rupture : non livré, déduit de la facture, client prévenu par téléphone"})
        elif len(order["lines"]) == 1:
            orders.cancel_order(ctx, order["id"])
        else:
            orders.delete_line(ctx, order["id"], line["id"])
        summary = f"{name} non livré, ligne déduite, client prévenu"
        change = f"{name} retiré (rupture), client prévenu"

    for order_id, text in [(order["id"], change), *pending]:
        _log_change(order_id, text)
        if order_id in was:  # one sentence per order for this call, in place of the line-by-line ones of the writes above
            orders.flag_pending(ctx, order_id, text, was[order_id][0], keep=was[order_id][1])
    if waits:
        result["toValidate"] = True
        summary += " — enregistré, en attente de validation par l'équipe ; le client est prévenu dès que c'est validé"
    resolution = f"{'Noté' if waits else 'Réglé'} par téléphone : {summary}.{extra}"
    resolved = _resolve_complaints(ctx, client["id"], order["id"], product["id"], resolution)
    if not resolved:
        ev = client_events.create_client_event(ctx, client["id"], {
            "type": "call", "title": f"Rupture réglée par téléphone : {product['name']}", "description": resolution,
            "channel": "phone", "orderId": order["id"], "productIds": [product["id"]],
        })  # fmt: skip
        resolved = [ev["id"]]
    crud.calls.put({**call, "status": "done", "outcome": compact({**result, "summary": summary, "clientEventIds": resolved, "note": input.get("note")}), "updatedAt": now()})
    log_event(ctx, "call.resolved", "order", order["id"], f"Rupture réglée avec {client['name']} ({order['number']}) : {summary}")
    _plan(ctx, product["id"])  # what this client took changes what is left for the others
    return {"call": crud.calls.require(id), "order": orders.order_detail(order["id"])}
