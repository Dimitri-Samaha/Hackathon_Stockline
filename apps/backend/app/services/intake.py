"""La prise de commande — the inbound order desk: a client phones to order, add, change or remove something.

The voice agent does not decide alone here either. For a caller it gets a *caller brief* (who he is, his rules, his
open orders, his usual basket for the delivery day, the delivery slots) and it writes through four operations that
carry the house rules IN CODE, not in the prompt:

    add_lines     every line is checked against what can still be PROMISED for the delivery day
                  (stock + arrivals in time for the truck − what is already reserved, or promised by Le Régulateur).
                  A line that cannot be served is NOT written: the answer says why and what is possible instead
                  (a smaller quantity, a later delivery, a substitute the client's profile allows).
    change_order  quantity, replacement, removal, delivery day, cancellation — same check.
    confirm       blocked account, credit limit, minimum order, a last stock check, then the order is recorded
                  « à valider » (to_validate): the voice agent records, a person validates. A change on an order a person
                  had already validated is applied and marked « modification à valider » (orders.flag_pending).
                  What waits for validation counts for the promises: orders « à valider » are demand, purchase orders
                  « à valider » (a supplier's word on the phone) are supply.
    handover      what the agent may not settle (discount, complaint, blocked account…) goes to the right person.

Routes: apps/backend/app/routers/intake.py. Nothing in this file calls a model.
"""

from __future__ import annotations

import difflib
import re

from app import crud
from app.core.activity import Ctx, today
from app.core.db import Doc, get_meta, per_data_version, transactional
from app.core.errors import bad_request, conflict
from app.core.utils import add_days, compact, fr_num, normalize, round2, round3, weekday_of
from app.services import client_events, clients, forecast, orders, pricing, routing, search, supplier_events
from app.services import shortages as rg
from app.services.stock import line_qty, stock_levels

MIN_ORDER, MIN_ORDER_PARIS, DELIVERY_FEE = 120.0, 250.0, 18.0  # data/context/05-prix-et-credit.md
CUTOFF, CUTOFF_PARIS = "16:00", "12:00"  # order before this hour for a delivery the next morning (02-journee-type.md)
SPECIAL_LEAD_DAYS = 2  # whole pieces of big game and special cuts: 48 h ahead
EDITABLE = ("draft", "to_validate", "confirmed")
VALIDATED = ("confirmed", "prepared")  # a person validated it: what the voice agent changes on it waits for a person again
WAITING = "en attente de validation par l'équipe"
FORBIDDEN = {"becasse": "La bécasse ne se commercialise pas en France : la maison n'en vend pas."}
SPECIAL_CUT_WORDS = ("denerve", "desosse", "pare ", "paree", "ficele", "decoupe", "tranche")

# Who the agent hands a subject over to (data/context/01-entreprise.md, Équipe).
HANDOVER = {
    "discount": ("price_negotiation", "Demande de remise ou de prix", None),
    "complaint": ("complaint", "Réclamation", "Josiane, à l'administration des ventes"),
    "blocked_account": ("late_payment", "Compte bloqué : le client veut commander", "Sandrine, à la comptabilité"),
    "credit": ("late_payment", "Commande en attente : plafond d'encours dépassé", "Sandrine, à la comptabilité"),
    "waitlist": ("special_request", "Produit indisponible : à rappeler dès l'arrivage", None),
    "festive": ("special_request", "Réservation de fêtes", None),
    "other": ("call", "Demande à reprendre", None),
}


# ───────── Small helpers ─────────


def _is_paris(client: Doc) -> bool:
    return "paris" in normalize(client.get("zone") or "")


def _minimum(client: Doc) -> float:
    return MIN_ORDER_PARIS if _is_paris(client) else MIN_ORDER


def _round_qty(qty: float, unit: str) -> float:
    """A usual quantity one can say: whole pieces, half kilos."""
    return max(1.0, float(round(qty))) if unit != "kg" else max(0.5, round(qty * 2) / 2)


def _first_name(profile: Doc) -> str | None:
    return (profile.get("contact") or "").split(" ")[0] or None


def _route(client: Doc, d: str) -> Doc | None:
    return routing.route_for(client.get("zone", ""), d)


def _truck_key(client: Doc, d: str) -> str:
    route = _route(client, d)
    return rg.truck_key(d, route.get("departureTime") if route else None)


# ───────── Delivery slots ─────────


def _slot_problem(client: Doc, d: str) -> str | None:
    """Why an order cannot be taken now for a delivery on `d` (None = it can)."""
    t = today()
    if d <= t:
        return "les camions d'aujourd'hui sont déjà chargés"
    if not routing.zone_served_on(client.get("zone", ""), d):
        return f"pas de tournée {client.get('zone') or 'dans cette zone'} {rg.fr_date(d)}"
    if d == add_days(t, 1):
        cutoff = CUTOFF_PARIS if _is_paris(client) else CUTOFF
        if rg.business_time() >= cutoff:
            return f"les commandes pour demain sont closes depuis {rg.fr_hour(cutoff)}"
    return None


def delivery_slots(client: Doc, limit: int = 4) -> list[Doc]:
    """The next deliveries an order can still be taken for: date, spoken label, route, departure, usual day or not."""
    t, out = today(), []
    usual_days = client.get("deliveryDays") or []
    for i in range(1, 15):
        d = add_days(t, i)
        if _slot_problem(client, d):
            continue
        route = _route(client, d) or {}
        out.append(compact({
            "date": d, "label": rg.fr_date(d), "routeName": route.get("name"), "truckLeaves": route.get("departureTime"),
            "usualDay": (weekday_of(d) in usual_days) or None,
        }))  # fmt: skip
        if len(out) >= limit:
            break
    return out


def _default_date(client: Doc) -> str:
    slots = delivery_slots(client, 6)
    usual = next((s for s in slots if s.get("usualDay")), None)
    return (usual or (slots[0] if slots else {"date": clients.next_delivery_date(client)}))["date"]


# ───────── What can still be promised (ATP) ─────────


@per_data_version
def _open_demand() -> dict[str, list[tuple[str, float, str]]]:
    """productId → [(delivery date, quantity, order id)] of the orders « à valider », confirmed and prepared, not yet
    delivered. An order waiting for validation is demand like the others: two callers are not promised the same goods."""
    out: dict[str, list[tuple[str, float, str]]] = {}
    for o in crud.orders.rows.values():
        if o["status"] not in ("to_validate", "confirmed", "prepared"):
            continue
        for l in o["lines"]:
            q = line_qty(l)
            if q > 0:
                out.setdefault(l["productId"], []).append((o["deliveryDate"], q, o["id"]))
    return out


def _regulateur_promises(product_id: str) -> list[tuple[str, float]]:
    """[(date, quantity)] Le Régulateur has allocated to clients short-picked this morning and not yet written as orders:
    a new caller must not be sold what is about to be offered to them."""
    try:
        s = rg.get_shortage(product_id)
    except Exception:  # not short
        return []
    return [
        (i["target"], i["allocated"])
        for i in s.get("lines", [])
        if i.get("kind") == "short_picked" and not i.get("settled") and i.get("allocated") and i.get("target")
    ]


def promise(product: Doc, client: Doc, d: str, exclude_order_id: str | None = None) -> Doc:
    """How much of `product` can still be promised to `client` for a delivery on `d`.

    free = the lowest, from the truck of `d` onwards, of: (stock on hand + purchase orders usable before that truck)
           − (everything already reserved or promised up to that day).
    Looking at the later days too keeps a new order from eating an arrival that later orders rely on."""
    pid = product["id"]
    on_hand = (stock_levels().get(pid) or {}).get("onHand", 0)
    incoming, _drafts = rg._incoming(pid)
    demand = [(dd, q) for (dd, q, oid) in _open_demand().get(pid, []) if oid != exclude_order_id] + _regulateur_promises(pid)

    def free_at(day: str, key: str) -> float:
        supply = on_hand + sum(r["qty"] for r in incoming if r["usableFrom"] <= key)
        return supply - sum(q for dd, q in demand if dd <= day)

    points = [(d, _truck_key(client, d))] + [(dd, rg.truck_key(dd, None)) for dd in sorted({dd for dd, _ in demand if dd > d})]
    free = rg.floor_qty(max(0.0, min(free_at(day, key) for day, key in points)), product["unit"])
    arrivals = [r for r in incoming if r["usableFrom"] > rg.truck_key(today(), None)]
    return {"free": free, "arrivals": arrivals}


def _later(product: Doc, client: Doc, qty: float, after: str, exclude_order_id: str | None) -> Doc | None:
    """The first later delivery on which `qty` (else the most one can get) can be promised."""
    best = None
    for s in delivery_slots(client, 8):
        if s["date"] <= after:
            continue
        free = promise(product, client, s["date"], exclude_order_id)["free"]
        if free >= qty:
            return {"date": s["date"], "label": s["label"], "qty": qty}
        if free > 0 and (best is None or free > best["qty"]):
            best = {"date": s["date"], "label": s["label"], "qty": free}
    return best


def _substitutes(product: Doc, client: Doc, profile: Doc, qty: float, d: str, exclude_order_id: str | None) -> list[Doc]:
    """Up to two replacements the client's profile allows and that can be promised for `d` (never for a no-substitution client)."""
    if "no_substitution" in profile["rules"]:
        return []
    out = []
    for p in rg._substitute_candidates(product):
        if "no_frozen" in profile["rules"] and "surgel" in normalize(f"{p['category']} {p['name']}"):
            continue
        if promise(p, client, d, exclude_order_id)["free"] < qty:
            continue
        out.append(compact({
            "productId": p["id"], "name": rg.short_name(p), "origin": p.get("origin"), "unit": p["unit"],
            "unitPrice": round2(pricing.price_for(client["id"], p["id"], qty)),
        }))  # fmt: skip
        if len(out) == 2:
            break
    return out


# ───────── Finding the product that was said ─────────


def _words(text: str) -> list[str]:
    return [w for w in normalize(text).split() if len(w) > 2 and w not in search.STOPWORDS]


def _habit_ids(client: Doc | None) -> set[str]:
    return {l["productId"] for l in clients.usual_basket(client["id"])} if client else set()


def find_product(text: str, client: Doc | None = None) -> Doc:
    """{"product": …} or {"choices": [products]} or {"refused": reason} or {} (unknown) — from what the caller said
    (« le pavé », « du cerf », an alias) or a product id. An inactive product is returned too: the caller is told."""
    text = (text or "").strip()
    if text.startswith("prd_"):
        p = crud.products.get(text)
        return {"product": p} if p else {}
    plain = normalize(text)
    for word, why in FORBIDDEN.items():
        if word in plain:
            return {"refused": why}
    # 1. an alias or the name said exactly
    exact = [p for p in crud.products.rows.values() if plain in {normalize(a) for a in [p["name"], rg.short_name(p), *p.get("aliases", [])]}]
    exact = [p for p in exact if p["active"]] or exact
    if len(exact) == 1:
        return {"product": exact[0]}
    # 2. the fuzzy search of the ERP (names, SKUs, aliases; active products only)
    hits = [crud.products.rows[h["id"]] for h in search.search(text, ["product"], limit=6)]
    words = _words(text)
    full = [p for p in hits if all(w in normalize(f"{p['name']} {' '.join(p.get('aliases', []))}") for w in words)] if words else []
    best = exact or full or hits[:1]
    if not best:  # 3. out of season or withdrawn: say so instead of "unknown"
        gone = [p for p in crud.products.rows.values() if not p["active"] and words and all(w in normalize(f"{p['name']} {' '.join(p.get('aliases', []))}") for w in words)]
        return {"product": gone[0]} if gone else {}
    if len(best) > 1:
        usual = [p for p in best if p["id"] in _habit_ids(client)]
        if len(usual) == 1:  # « du faisan » from a client who always takes the same one
            return {"product": usual[0], "fromHabits": True}
        return {"choices": best[:4]}
    return {"product": best[0]}


def _needs_48h(product: Doc, note: str | None) -> bool:
    name = normalize(product["name"])
    whole = product.get("category") == "venaison" and "entier" in name
    return whole or any(w in normalize(note or "") + " " for w in SPECIAL_CUT_WORDS)


# ───────── Reading: who is calling, what he usually takes, his orders ─────────

SKIP = set("le la les de du des et au aux chez un une sur en vous nous bon".split())
# Words of a client's name that are also said in any call to a game wholesaler (« du lièvre », « les chasseurs »,
# « passez-moi Sandrine », « je vous appelle ») : one of them alone never identifies a client. Product names and the
# team's names are added to it (_everyday).
EVERYDAY = set(
    "rendez petit petite grand grande fine rue domaine boutique delices terroir gourmand gourmet chasse chasseur chasseurs "
    "gibier gibiers loire marche halles saveurs volaille volailles ferme comptoir cuisine".split()
)
STAFF = "Philippe Brossier Claire Brossier Damien Leroux Josiane Pelletier Marc Gaudry Gilbert Rousseau Sandrine Moulin"


@per_data_version
def _everyday() -> set[str]:
    out = set(EVERYDAY) | set(normalize(STAFF).split())
    for p in crud.products.rows.values():
        out.update(normalize(p.get("name") or "").split())
    for c in crud.clients.rows.values():
        out.update(normalize(c.get("salesRep") or "").split())
    return out
GENERIC = set("restaurant maison bistrot auberge hotel traiteur epicerie boucherie cafe brasserie chateau relais table atelier".split())


@per_data_version
def _name_index() -> tuple[dict[str, list[str]], dict[str, int]]:
    """client id → the words of its name, and in how many client names each word appears (a rare word identifies)."""
    words: dict[str, list[str]] = {}
    df: dict[str, int] = {}
    for c in crud.clients.rows.values():
        tokens = [t for t in normalize(c["name"]).split() if t not in SKIP and len(t) > 1]
        words[c["id"]] = tokens
        for t in set(tokens):
            df[t] = df.get(t, 0) + 1
    return words, df


SURE = 85  # score from which a client is recognised without asking (« le Cheval Blanc », four clients, stays under it)


def _said(token: str, heard: list[str]) -> bool:
    return token in heard or (len(token) >= 5 and any(difflib.SequenceMatcher(None, token, h).ratio() >= 0.84 for h in heard if len(h) >= 4))


def identify(text: str) -> Doc:
    """Who is calling, from his first sentence (« c'est Monique du Domaine de Sologne », « ici le Grand Veneur »).
    {"clientId"} when one client clearly stands out, else {"candidates": […]} (possibly empty).
    Each word of a client name weighs the inverse of how many clients share it (« Sologne » alone identifies nobody);
    between two names that both fit, the one that explains more of what was said wins (« le Saint-Hubert de Tours »)."""
    heard = normalize(text).split()
    words, df = _name_index()
    everyday = _everyday()

    def rare(t: str) -> bool:  # a word only this client has, and that is not said in every other call
        return df[t] == 1 and t not in GENERIC and t not in everyday

    def weight(t: str) -> float:
        return (0.15 if t in GENERIC else 1.0) / df[t]

    scored = []
    for c in crud.clients.rows.values():
        key = words.get(c["id"]) or []
        hit = [t for t in key if _said(t, heard)]
        mass = sum(weight(t) for t in hit)
        cover = mass / (sum(weight(t) for t in key) or 1)
        score = 100 * cover
        if len(hit) < 2 and not any(rare(t) for t in hit):  # one shared or everyday word (« Sologne », « gibier ») identifies nobody
            score = min(score, 50)
        if any(rare(t) and t in heard for t in hit):  # a word only this client has (« Veneur »)
            score = max(score, SURE)
        for ct in c.get("contacts") or []:
            parts = normalize(ct.get("name") or "").split()
            if not parts or parts[0] == "service":
                continue
            first, last = parts[0] in heard, len(parts) > 1 and parts[-1] in heard
            if first and last:
                score, mass = max(score, 100), mass + 2
            elif first and hit:
                score, mass = max(score, 60 + 40 * cover), mass + 0.5
            elif last:
                score = max(score, 55)
            elif first:
                score = max(score, 40)
        if score >= 20:
            scored.append((score, mass, c))
    scored.sort(key=lambda x: (x[0] >= SURE, x[1] if x[0] >= SURE else 0, x[0]), reverse=True)
    cands = [
        compact({"clientId": c["id"], "name": c["name"], "city": c.get("city"), "contact": (c.get("contacts") or [{}])[0].get("name"), "score": round(s)})
        for s, _m, c in scored[:4]
    ]  # fmt: skip
    if scored and scored[0][0] >= SURE:
        top, second = scored[0], scored[1] if len(scored) > 1 else (0, 0, None)
        if second[0] < SURE and top[0] - second[0] >= 10 or second[0] >= SURE and top[1] - second[1] >= 0.15:
            # « c'est Yannick, du Domaine de Sologne » : which of the client's contacts is on the line (his own greeting and register)
            said = next((ct["name"] for ct in top[2].get("contacts") or []
                         if (parts := normalize(ct.get("name") or "").split()) and parts[0] != "service" and parts[0] in heard), None)  # fmt: skip
            return compact({"clientId": top[2]["id"], "name": top[2]["name"], "contact": said, "candidates": cands})
    return {"candidates": cands}


# ───────── Caller ID: a phone line knows the number that is calling ─────────

BUYER = "Gilbert Rousseau"  # collector and buyer (data/context/01-entreprise.md): the one a supplier's message is for


def _digits(phone: str | None) -> str:
    """The last nine digits of a number, whatever its writing: « 06 13 65 58 06 », « +33 6 13 65 58 06 », « 0613655806 »."""
    d = re.sub(r"\D", "", phone or "")
    return d[-9:] if len(d) >= 9 else d


@per_data_version
def _phone_index() -> dict[str, Doc]:
    """number → the client or supplier contact it belongs to (152 client contacts and the suppliers' have one)."""
    out: dict[str, Doc] = {}
    for kind, key, table in (("supplier", "supplierId", crud.suppliers), ("client", "clientId", crud.clients)):
        for doc in table.rows.values():
            for ct in doc.get("contacts") or []:
                if ct.get("phone"):
                    out[_digits(ct["phone"])] = compact({"type": kind, key: doc["id"], "name": doc["name"], "contact": ct.get("name"),
                                                         "role": ct.get("role"), "phone": ct["phone"]})  # fmt: skip
    return out


def identify_number(phone: str) -> Doc:
    """GET /api/intake/identify?phone= — whose number this is: {type: client|supplier, clientId|supplierId, name, contact,
    role}. {} when the number is unknown: the agent then asks who is calling."""
    return dict(_phone_index().get(_digits(phone)) or {})


def _contact(contacts: list[Doc], name: str | None) -> Doc | None:
    return next((c for c in contacts if name and normalize(c.get("name") or "") == normalize(name)), None)


def _contact_style(entity_type: str, entity_id: str, contact: str | None) -> str | None:
    """« Comment il/elle parle » of ONE person, from the relationship entry of the context table (never his tics:
    they are there to recognise him, not to imitate him)."""
    if not contact:
        return None
    for e in crud.context_entries.rows.values():
        if e.get("entityType") == entity_type and e.get("entityId") == entity_id and e.get("kind") == "relationship":
            m = re.search(rf"\*\*{re.escape(contact)}\*\*[^\n]*\n\s*- Comment il/elle parle : ([^\n]+)", e.get("body") or "")
            if m:
                return m.group(1).strip()
    return None


def callers() -> list[Doc]:
    """GET /api/intake/callers — everyone who may phone, with their numbers, for the « Qui appelle ? » picker of the Voice
    page: the clients' contacts, then the suppliers'."""
    out = []
    for c in crud.clients.rows.values():
        profile = rg.client_profile(c)
        out.append(compact({
            "type": "client", "clientId": c["id"], "name": c["name"], "contact": profile.get("contact"), "city": c.get("city"),
            "status": c["status"], "rules": profile["rules"], "register": profile["register"],
            "contacts": [ct for ct in profile["contacts"] if ct.get("phone")],
        }))  # fmt: skip
    out.sort(key=lambda c: normalize(c["name"]))
    suppliers = [
        compact({"type": "supplier", "supplierId": s["id"], "name": s["name"], "city": s.get("city"), "status": "supplier",
                 "contact": (s.get("contacts") or [{}])[0].get("name"),
                 "contacts": [compact({"name": ct.get("name"), "role": ct.get("role"), "phone": ct.get("phone")}) for ct in s.get("contacts") or [] if ct.get("phone")]})
        for s in crud.suppliers.rows.values()
    ]  # fmt: skip
    return out + sorted(suppliers, key=lambda s: normalize(s["name"]))


def supplier_brief(supplier_id: str, contact: str | None = None, number: str | None = None) -> Doc:
    """GET /api/intake/suppliers/{id} — what the agent knows when a supplier phones: who he is, what we have on order with
    him, and whether we were trying to reach him (openCallId: the session then resumes that call of Le Régulateur)."""
    s = crud.suppliers.require(supplier_id)
    contacts = [compact({"name": ct.get("name"), "role": ct.get("role"), "phone": ct.get("phone")}) for ct in s.get("contacts") or []]
    who = _contact(contacts, contact) or (contacts[0] if contacts else {})
    waiting = sorted(
        (c for c in crud.calls.rows.values() if c.get("kind") == "supplier" and (c.get("supplier") or {}).get("id") == supplier_id and c.get("status") in rg.OPEN_CALL),
        key=lambda c: c.get("priority") or 0,
    )  # fmt: skip
    pos = []
    for po in crud.purchase_orders.rows.values():
        if po["supplierId"] != supplier_id or po["status"] not in ("to_validate", "sent", "partially_received"):
            continue
        lines = [f"{rg.fr_qty(max(0, l['qty'] - l['receivedQty']), (crud.products.get(l['productId']) or {}).get('unit', 'kg'))} de "
                 f"{rg.short_name(crud.products.rows[l['productId']])}" for l in po["lines"] if l["qty"] - l["receivedQty"] > 0 and l["productId"] in crud.products.rows]  # fmt: skip
        if lines:
            pos.append(compact({"number": po["number"], "expected": rg.fr_date(max(po.get("expectedDate") or today(), today())), "lines": lines[:6],
                                "toValidate": (po["status"] == "to_validate" or bool(po.get("pendingValidation"))) or None}))
    first = (who.get("name") or "").split(" ")[0]
    company = get_meta().get("company") or "Bonjour"
    return compact({
        "supplier": compact({"id": s["id"], "name": s["name"], "city": s.get("city"), "contact": who.get("name"), "role": who.get("role"),
                             "contacts": contacts, "register": "vous", "notes": s.get("notes"),
                             "speaks": _contact_style("supplier", supplier_id, who.get("name"))}),
        "buyer": BUYER,
        "purchaseOrders": sorted(pos, key=lambda p: p["number"])[-4:],
        "openCallId": waiting[0]["id"] if waiting else None,
        "callerNumber": number,
        "opening": f"{company}, bonjour {first}." if first else f"{company}, bonjour.",
    })  # fmt: skip


@transactional
def supplier_message(ctx: Ctx, supplier_id: str, input: Doc) -> Doc:
    """POST /api/intake/suppliers/{id}/message — {subject, message}: what a supplier said on the phone, written in his
    history for the buyer. Nothing else is written: no purchase order changes from an inbound call."""
    s = crud.suppliers.require(supplier_id)
    kind = {"delivery": "delivery_issue", "shortage": "shortage", "price": "price_change", "quality": "quality_issue"}.get(input.get("subject") or "", "call")
    supplier_events.create_supplier_event(ctx, supplier_id, compact({
        "type": kind, "title": f"Message de {s['name']} pris par l'agent vocal", "description": input.get("message") or "",
        "channel": "voice_agent", "tags": ["agent-vocal", "a-reprendre"],
    }))  # fmt: skip
    return {"noted": True, "who": f"{BUYER}, l'acheteur"}


def _usual_lines(client: Doc, d: str) -> tuple[list[Doc], str]:
    """« Comme d'habitude » for a delivery on `d`: what he takes on that weekday (La prévision), else his usual basket."""
    lines, source = [], "weekday"
    try:
        exp = forecast.client_expected(client["id"], d)
        lines = [{"productId": l["productId"], "qty": l["usualQty"]} for l in exp.get("usual") or []]
    except Exception:  # date out of the forecast horizon
        lines = []
    if not lines:
        source = "basket"
        lines = [{"productId": l["productId"], "qty": l["avgQty"]} for l in clients.usual_basket(client["id"]) if l["frequency"] >= 0.5]
    out = []
    for l in lines[:10]:
        p = crud.products.get(l["productId"])
        if p and p["active"]:
            out.append({"productId": p["id"], "name": rg.short_name(p), "qty": _round_qty(l["qty"], p["unit"]), "unit": p["unit"]})
    return out, source


def _upcoming(client_id: str) -> list[Doc]:
    t = today()
    rows = [o for o in crud.orders.rows.values() if o["clientId"] == client_id and o["status"] in ("draft", "to_validate", "confirmed", "prepared") and o["deliveryDate"] >= t]
    return sorted(rows, key=lambda o: (o["deliveryDate"], o["createdAt"]))


def _short_lines(o: Doc) -> set[str]:
    """Line ids of `o` that Le Régulateur still has to settle (short product, client not called yet): the order desk
    must not read them back as if they were sure to be delivered."""
    out: set[str] = set()
    if o["status"] not in ("to_validate", "confirmed", "prepared"):
        return out
    try:
        short = set(rg._short_product_ids())
        for pid in {l["productId"] for l in o["lines"]} & short:
            out |= {i["lineId"] for i in rg.get_shortage(pid).get("lines", []) if i.get("orderId") == o["id"] and i.get("state") == "to_call"}
    except Exception:
        pass
    return out


def order_view(o: Doc) -> Doc:
    """An order the way the agent reads it back: short names, the delivery in words, the minimum."""
    client = crud.clients.require(o["clientId"])
    route = _route(client, o["deliveryDate"]) or {}
    lines, at_risk = [], _short_lines(o)
    for l in o["lines"]:
        p = crud.products.get(l["productId"]) or {"name": "?", "unit": ""}
        lines.append(compact({"lineId": l["id"], "productId": l["productId"], "name": rg.short_name(p), "qty": l["qty"], "unit": p["unit"],
                              "unitPrice": l["unitPrice"], "note": l.get("note"), "short": (l["id"] in at_risk) or None}))  # fmt: skip
    total, minimum = o.get("totalHt") or 0, _minimum(client)
    below = o["status"] in EDITABLE and bool(lines) and total < minimum
    waiting = (o.get("pendingValidation") or {}).get("changes")
    return compact({
        "orderId": o["id"], "number": o["number"], "status": o["status"], "editable": o["status"] in EDITABLE or None,
        "pendingChanges": waiting or None,  # changed by the voice agent since a person validated it: still to validate
        "deliveryDate": o["deliveryDate"], "deliveryLabel": rg.fr_date(o["deliveryDate"]),
        "routeName": route.get("name"), "truckLeaves": route.get("departureTime"),
        "lines": lines, "totalHt": total,
        "belowMinimum": {"minimum": minimum, "missing": round2(minimum - total), "deliveryFee": DELIVERY_FEE} if below else None,
    })  # fmt: skip


def _working_order(client: Doc, order_id: str | None, d: str | None) -> Doc | None:
    """The order this call writes to: the one already opened in the call, else the caller's editable order for that
    delivery (the earliest upcoming one when no day was said). None = a new draft will be created."""
    if order_id:
        o = crud.orders.get(order_id)
        if o and o["clientId"] == client["id"] and o["status"] in EDITABLE and (not d or o["deliveryDate"] == d):
            return o
    rows = [o for o in _upcoming(client["id"]) if o["status"] in EDITABLE and o["deliveryDate"] > today() and (not d or o["deliveryDate"] == d)]
    return rows[0] if rows else None


def caller_brief(client_id: str, contact: str | None = None, number: str | None = None) -> Doc:
    """GET /api/intake/clients/{id}?contact=&number= — everything the agent knows when this client phones (no search needed
    after that). `contact` = the person the calling number belongs to: the agent greets HIM and gets his way of speaking."""
    client = crud.clients.require(client_id)
    profile = rg.client_profile(client)
    if who := _contact(profile["contacts"], contact):  # not the first contact of the client: the one who is calling
        profile = {**profile, "contact": who.get("name"), "role": who.get("role"), "phone": who.get("phone")}
    speaks = _contact_style("client", client_id, profile.get("contact"))
    if who and who is not profile["contacts"][0]:  # « tu » is between two people: another contact has his own register
        profile["register"] = "tu" if re.search(r"tuto[iy]", normalize(speaks or "")) else "vous"
    slots = delivery_slots(client)
    working = _working_order(client, None, None)
    d = working["deliveryDate"] if working else _default_date(client)
    usual, source = _usual_lines(client, d)
    for l in usual:
        free = promise(crud.products.rows[l["productId"]], client, d, working["id"] if working else None)["free"]
        if free < l["qty"]:
            l["available"] = free  # only said when it is short
    blocked = client["status"] == "blocked"
    issues = sorted(
        (e for e in crud.client_events.rows.values() if e.get("clientId") == client_id and e.get("status") == "open"),
        key=lambda e: e.get("at") or "", reverse=True,
    )  # fmt: skip
    first = _first_name(profile)
    company = get_meta().get("company") or "Bonjour"
    hello = f"salut {first} !" if first and profile["register"] == "tu" else f"bonjour {first}." if first else "bonjour."
    return compact({
        "client": compact({**profile, "status": client["status"], "city": client.get("city"), "zone": client.get("zone"),
                           "type": client.get("type"), "preferences": client.get("preferences"), "speaks": speaks}),
        "callerNumber": number,
        "account": compact({
            "canOrder": not blocked,
            "blocked": "Compte bloqué pour impayés : aucune commande ni livraison sans l'accord de la comptabilité (Sandrine) ou de Philippe Brossier." if blocked else None,
            "watch": ("a-surveiller" in (client.get("tags") or [])) or None,
        }),
        "delivery": {"default": d, "defaultLabel": rg.fr_date(d), "slots": slots, "minimumHt": _minimum(client), "deliveryFee": DELIVERY_FEE,
                     "cutoff": CUTOFF_PARIS if _is_paris(client) else CUTOFF},
        "orders": [order_view(o) for o in _upcoming(client_id)[:3]],
        "workingOrderId": working["id"] if working else None,
        "usual": usual, "usualSource": source,
        "openIssues": [e["title"] for e in issues[:3]] or None,
        "opening": f"{company}, {hello}",
    })  # fmt: skip


def catalogue() -> list[Doc]:
    """GET /api/intake/catalogue — the active products the way they are said on the phone (for the agent's prompt)."""
    cats = {c["id"]: c["label"] for c in get_meta().get("categories", [])}
    out = []
    for p in crud.products.rows.values():
        if p["active"]:
            out.append(compact({"productId": p["id"], "name": rg.short_name(p), "unit": p["unit"], "aliases": p.get("aliases") or None,
                                "category": cats.get(p["category"], p["category"]), "origin": p.get("origin")}))  # fmt: skip
    return sorted(out, key=lambda p: (p["category"], p["name"]))


def product_info(client_id: str | None, text: str, qty: float | None = None, d: str | None = None) -> Doc:
    """GET /api/intake/product — « vous avez du… ? », « c'est combien ? »: stock that can be promised, price for this client."""
    client = crud.clients.require(client_id) if client_id else None
    found = find_product(text, client)
    if found.get("refused"):
        return {"found": False, "refused": found["refused"]}
    if found.get("choices"):
        return {"found": False, "choices": [{"productId": p["id"], "name": rg.short_name(p)} for p in found["choices"]]}
    p = found.get("product")
    if not p:
        return {"found": False}
    if not p["active"]:
        return {"found": True, "name": rg.short_name(p), "inactive": "Hors saison ou retiré du catalogue : pas en vente en ce moment."}
    who = client or {"id": None, "zone": "", "deliveryDays": []}
    day = d or (_default_date(client) if client else add_days(today(), 1))
    got = promise(p, who, day)
    price = pricing.price_for(client["id"], p["id"], qty or 1) if client else p["price"]
    nxt = got["arrivals"][0] if got["arrivals"] else None
    short = None
    if client and got["free"] < (qty or 1e-9):  # nothing (or not enough) to promise: the reason and what is possible instead
        short = _unavailable(p, client, rg.client_profile(client), qty or 1, day, got["free"], got["arrivals"], None)
    elif got["free"] <= 0:
        _in, drafts = rg._incoming(p["id"])
        short = compact({"tell": rg._reason(p, drafts)})
    return compact({
        "found": True, "productId": p["id"], "name": rg.short_name(p), "unit": p["unit"], "origin": p.get("origin"), "caliber": p.get("caliber"),
        "unitPrice": round2(price), "forDelivery": rg.fr_date(day), "available": got["free"],
        "nextArrival": f"{rg.fr_qty(nxt['qty'], p['unit'])} {rg.fr_date(nxt['expectedDate'])}" if nxt else None,
        **({k: v for k, v in (short or {}).items() if k in ("later", "substitutes", "tell")}),
    })  # fmt: skip


# ───────── Writing: lines, changes, confirmation, handover ─────────


def _guard_account(client: Doc) -> None:
    if client["status"] == "blocked":
        raise conflict("client_blocked", f"Compte de {client['name']} bloqué pour impayés : aucune commande sans l'accord de la comptabilité. "
                       "Prendre le message (handover blocked_account), ne rien promettre.")  # fmt: skip


def _check_date(client: Doc, d: str | None) -> None:
    if d and (problem := _slot_problem(client, d)):
        slots = ", ".join(s["label"] for s in delivery_slots(client, 3))
        raise bad_request("no_delivery", f"Livraison impossible {rg.fr_date(d)} : {problem}. Prochaines livraisons possibles : {slots}.")


def _unavailable(p: Doc, client: Doc, profile: Doc, qty: float, d: str, free: float, arrivals: list[Doc], exclude: str | None) -> Doc:
    """What to tell the caller when `qty` cannot be promised for `d`, and what he can have instead."""
    name, unit = rg.short_name(p), p["unit"]
    later = _later(p, client, qty, d, exclude)
    if later and later["qty"] <= free:
        later = None  # waiting brings nothing more
    subs = _substitutes(p, client, profile, qty, d, exclude)
    _incoming, drafts = rg._incoming(p["id"])
    reason = rg._reason(p, drafts)
    tell = [f"Seulement {rg.fr_qty(free, unit)} de {name} disponibles pour {rg.fr_date(d)}." if free > 0 else f"Pas de {name} disponible pour {rg.fr_date(d)}."]
    if reason:
        tell.append(f"Raison : {reason}")
    if arrivals:
        a = arrivals[0]
        taken = not later or later["qty"] < min(qty, a["qty"])
        tell.append(f"Arrivage de {rg.fr_qty(a['qty'], unit)} {rg.fr_date(a['expectedDate'])}" + (", presque entièrement réservé." if taken else "."))
    elif not later:
        tell.append("Aucun arrivage confirmé.")
    options = []
    if free > 0:
        options.append(f"{rg.fr_qty(free, unit)} pour {rg.fr_date(d)}")
    if later:
        options.append(f"{rg.fr_qty(later['qty'], unit)} livrés {later['label']}")
    for s in subs:
        options.append(f"{s['name']} à la place ({s.get('origin') or 'origine non précisée'}, {fr_num(s['unitPrice'])} € par {rg.UNIT_FR.get(s['unit'], s['unit'])})")
    if "no_substitution" in profile["rules"]:
        tell.append("Ce client refuse toute substitution : ne propose aucun produit de remplacement.")
    elif subs and "substitution_unknown" in profile["rules"]:
        tell.append("Demande d'abord s'il accepte un remplacement.")
    tell.append("Possible : " + " ; ou ".join(options) + "." if options else "Rien d'autre à proposer : mettre en liste d'attente (handover waitlist).")
    return compact({"available": free, "canHave": free or None, "later": later, "substitutes": subs or None, "tell": " ".join(tell)})


def _check_item(client: Doc, profile: Doc, item: Doc, d: str, order: Doc | None, taken: dict[str, float]) -> Doc:
    """One requested line → {"status": added|…, …}. Nothing is written here; `ok` lines are written by the caller."""
    asked, qty, note = item.get("product") or "", item.get("qty"), item.get("note")
    found = find_product(asked, client)
    base = {"asked": asked}
    if found.get("refused"):
        return {**base, "status": "refused", "tell": found["refused"]}
    if found.get("choices"):
        names = [rg.short_name(p) for p in found["choices"]]
        return {**base, "status": "ambiguous", "choices": [{"productId": p["id"], "name": rg.short_name(p)} for p in found["choices"]],
                "tell": "Plusieurs produits correspondent, fais préciser : " + ", ".join(names) + "."}  # fmt: skip
    p = found.get("product")
    if not p:
        return {**base, "status": "unknown", "tell": f"« {asked} » n'est pas au catalogue : fais répéter ou préciser le produit."}
    name, unit = rg.short_name(p), p["unit"]
    base = compact({**base, "productId": p["id"], "name": name, "unit": unit, "fromHabits": found.get("fromHabits")})
    if not p["active"]:
        return {**base, "status": "inactive", "tell": f"Le {name} n'est pas en vente en ce moment (hors saison ou retiré du catalogue)."}
    if not qty or qty <= 0:
        return {**base, "status": "need_qty", "tell": f"Quelle quantité de {name} ? Il se vend {'au kilo' if unit == 'kg' else 'à la ' + rg.UNIT_FR.get(unit, unit)}."}
    if unit != "kg" and abs(qty - round(qty)) > 1e-6:
        return {**base, "status": "need_qty", "tell": f"Le {name} se vend à la {rg.UNIT_FR.get(unit, unit)} entière : fais préciser le nombre."}
    if _needs_48h(p, note) and d < add_days(today(), SPECIAL_LEAD_DAYS):
        return {**base, "status": "too_soon", "tell": f"Le {name} (pièce entière ou découpe spéciale) se commande 48 h à l'avance : "
                f"au plus tôt {rg.fr_date(add_days(today(), SPECIAL_LEAD_DAYS))}."}  # fmt: skip
    exclude = order["id"] if order else None
    on_order = sum(l["qty"] for l in (order or {}).get("lines", []) if l["productId"] == p["id"])
    got = promise(p, client, d, exclude)
    free = round3(got["free"] - on_order - taken.get(p["id"], 0))
    if free + 1e-9 < qty:
        return {**base, "status": "unavailable", "qty": qty, **_unavailable(p, client, profile, qty, d, max(0.0, rg.floor_qty(free, unit)), got["arrivals"], exclude)}
    return compact({**base, "status": "ok", "qty": qty, "note": note, "alreadyOnOrder": on_order or None})


def _replan(ctx: Ctx, product_ids: set[str]) -> None:
    """A change on a short product moves Le Régulateur's allocation: refresh its calls (only if a queue exists)."""
    try:
        short = set(rg._short_product_ids())
        for pid in product_ids & short:
            if any(c.get("productId") == pid for c in crud.calls.rows.values()):
                rg.plan_product(ctx, pid)
    except Exception:  # the order is written; the queue is rebuilt at the next « plan »
        pass


@transactional
def add_lines(ctx: Ctx, client_id: str, input: Doc) -> Doc:
    """POST /api/intake/clients/{id}/lines — {items: [{product, qty, note?}], usual?, orderId?, deliveryDate?}.
    Writes the lines that can be promised (on the call's order, the caller's open order for that day, or a new draft)
    and answers, line by line, what was written and what was not, with the reason and the alternatives."""
    client = crud.clients.require(client_id)
    _guard_account(client)
    profile = rg.client_profile(client)
    d = input.get("deliveryDate")
    _check_date(client, d)
    order = _working_order(client, input.get("orderId"), d)
    was, n0 = (orders.snapshot(order) if order and order["status"] in VALIDATED else None), orders.pending_count(order)
    day = order["deliveryDate"] if order else (d or _default_date(client))
    items = [dict(i) for i in input.get("items") or []]
    usual_note = None
    if input.get("usual"):
        usual, _src = _usual_lines(client, day)
        have = {l["productId"] for l in (order or {}).get("lines", [])}
        fresh = [{"product": l["productId"], "qty": l["qty"], "usual": True} for l in usual if l["productId"] not in have]
        if not usual:
            usual_note = "Pas de commande habituelle connue pour ce jour : demande ce qu'il lui faut."
        elif not fresh:
            usual_note = "Sa commande habituelle est déjà sur la commande de ce jour-là : ne l'ajoute pas une deuxième fois, dis-le-lui."
        items = fresh + items
    if not items and not usual_note:
        raise bad_request("no_items", "Aucune ligne à ajouter")

    results, taken, touched = [], {}, set()
    for item in items:
        r = _check_item(client, profile, item, day, order, taken)
        if item.get("usual"):
            r["usual"] = True
        if r["status"] == "ok":
            pid, qty = r["productId"], r["qty"]
            taken[pid] = taken.get(pid, 0) + qty
            if order is None:
                detail = orders.create_order(ctx, compact({"clientId": client_id, "deliveryDate": day, "source": "voice_agent",
                                                           "lines": [compact({"productId": pid, "qty": qty, "note": r.get("note")})]}))  # fmt: skip
            else:
                line = next((l for l in order["lines"] if l["productId"] == pid), None)
                if line:
                    detail = orders.update_line(ctx, order["id"], line["id"], {"qty": round3(line["qty"] + qty)})
                else:
                    detail = orders.add_line(ctx, order["id"], compact({"productId": pid, "qty": qty, "note": r.get("note")}))
            order = crud.orders.require(detail["id"])
            taken[pid] = 0  # now on the order itself
            line = next(l for l in order["lines"] if l["productId"] == pid)
            r.update({"status": "added", "unitPrice": line["unitPrice"], "onOrder": line["qty"]})
            r.pop("alreadyOnOrder", None)
            touched.add(pid)
        if r["status"] == "unavailable" and any(x.get("productId") == r["productId"] and x["status"] == "unavailable" for x in results):
            continue  # already answered for this product (usual basket + an explicit line)
        results.append(r)
    if order and touched and was:  # a validated order changed by the voice agent: applied, and for a person to validate
        added = ", ".join(f"{rg.fr_qty(r['qty'], r['unit'])} de {r['name']}" for r in results if r["status"] == "added")
        orders.flag_pending(ctx, order["id"], f"Ajouté par téléphone : {added}", was, keep=n0)
        order = crud.orders.require(order["id"])
    if order and order["status"] in ("to_validate", "confirmed") and touched:
        _replan(ctx, touched)
    return compact({
        "orderId": order["id"] if order else None,
        "order": order_view(order) if order else None,
        "deliveryLabel": rg.fr_date(day),
        "results": results,
        "note": usual_note,
    })  # fmt: skip


def _line_for(order: Doc, text: str, client: Doc) -> Doc | None:
    """The line of `order` the caller is talking about (« le cerf », « les faisans », a product id)."""
    if text.startswith("lin_"):
        return next((l for l in order["lines"] if l["id"] == text), None)
    if text.startswith("prd_"):
        return next((l for l in order["lines"] if l["productId"] == text), None)
    words = _words(text)
    hits = []
    for l in order["lines"]:
        p = crud.products.get(l["productId"]) or {}
        hay = normalize(f"{p.get('name', '')} {' '.join(p.get('aliases', []))}")
        if words and all(w in hay or any(difflib.SequenceMatcher(None, w, h).ratio() >= 0.84 for h in hay.split()) for w in words):
            hits.append(l)
    if len(hits) > 1:  # « le civet de sanglier » when the frozen one is on the order too: the name with the fewest extra words
        extra = sorted((len([w for w in _words(rg.short_name(crud.products.rows[l["productId"]])) if w not in words]), i) for i, l in enumerate(hits))
        if extra[0][0] < extra[1][0]:
            return hits[extra[0][1]]
    if len(hits) == 1:
        return hits[0]
    p = find_product(text, client).get("product")
    return next((l for l in order["lines"] if p and l["productId"] == p["id"]), None)


@transactional
def change_order(ctx: Ctx, client_id: str, input: Doc) -> Doc:
    """POST /api/intake/clients/{id}/change — one change on the caller's order:
    {product, qty} new quantity · {product, replaceWith, qty?} another product instead · {product, remove: true} ·
    {deliveryDate} another day · {cancel: true} the whole order. `orderId` = the call's order (else the caller's open one)."""
    client = crud.clients.require(client_id)
    _guard_account(client)
    profile = rg.client_profile(client)
    order = _working_order(client, input.get("orderId"), None)
    if not order:
        prepared = [o for o in _upcoming(client_id) if o["status"] == "prepared"]
        if prepared:
            raise conflict("order_prepared", f"La commande {rg.fr_date(prepared[0]['deliveryDate'])} est déjà préparée et en cours de chargement : "
                           "elle ne peut plus être modifiée par téléphone. Propose de mettre la demande sur la prochaine livraison, ou transmets (handover).")  # fmt: skip
        raise bad_request("no_order", "Ce client n'a aucune commande modifiable : utilise add_lines pour en ouvrir une.")
    oid, day = order["id"], order["deliveryDate"]
    done: Doc = {}
    touched: set[str] = set()
    was, n0 = (orders.snapshot(order) if order["status"] in VALIDATED else None), orders.pending_count(order)
    waits = orders.needs_person(ctx) and (was is not None or order["status"] == "to_validate")
    tail = f" C'est enregistré, {WAITING} ; le client est prévenu dès que c'est validé." if waits else ""

    if input.get("cancel"):
        orders.cancel_order(ctx, oid)
        orders.flag_pending(ctx, oid, "Commande annulée à la demande du client, par téléphone", was, keep=n0)
        touched = {l["productId"] for l in order["lines"]}
        _replan(ctx, touched)
        return {"orderId": oid, "cancelled": True, "summary": f"Commande {rg.fr_date(day)} annulée.{tail}"}

    if input.get("deliveryDate") and input["deliveryDate"] != day:
        new_day = input["deliveryDate"]
        _check_date(client, new_day)
        blocking = []
        for l in order["lines"]:
            p = crud.products.rows[l["productId"]]
            if promise(p, client, new_day, oid)["free"] < l["qty"] or (_needs_48h(p, l.get("note")) and new_day < add_days(today(), SPECIAL_LEAD_DAYS)):
                blocking.append(rg.short_name(p))
        if blocking:
            return {"orderId": oid, "changed": False, "order": order_view(order),
                    "tell": f"Impossible de livrer {rg.fr_date(new_day)} : pas assez de {', '.join(blocking)} pour ce jour-là. La commande reste {rg.fr_date(day)}."}  # fmt: skip
        orders.update_order(ctx, oid, {"deliveryDate": new_day})
        day = new_day
        touched |= {l["productId"] for l in order["lines"]}
        done["summary"] = f"Livraison déplacée à {rg.fr_date(new_day)}."

    if input.get("product"):
        order = crud.orders.require(oid)
        line = _line_for(order, input["product"], client)
        if not line:
            names = ", ".join(l["name"] for l in order_view(order)["lines"]) or "aucune ligne"
            return {"orderId": oid, "changed": False, "order": order_view(order),
                    "tell": f"« {input['product']} » n'est pas sur la commande ({names}). Pour l'ajouter : add_lines."}  # fmt: skip
        old = crud.products.rows[line["productId"]]
        old_name = rg.short_name(old)
        if input.get("remove"):
            if len(order["lines"]) == 1:
                orders.cancel_order(ctx, oid)
                orders.flag_pending(ctx, oid, f"{old_name.capitalize()} retiré à la demande du client : c'était la seule ligne, commande annulée", was, keep=n0)
                _replan(ctx, {old["id"]})
                return {"orderId": oid, "cancelled": True, "summary": f"Le {old_name} était la seule ligne : la commande {rg.fr_date(day)} est annulée.{tail}"}
            orders.delete_line(ctx, oid, line["id"])
            touched.add(old["id"])
            done["summary"] = f"{old_name.capitalize()} retiré de la commande."
        elif input.get("replaceWith"):
            qty = input.get("qty") or line["qty"]
            r = _check_item(client, profile, {"product": input["replaceWith"], "qty": qty}, day, order, {})
            if r["status"] != "ok":
                return {"orderId": oid, "changed": False, "order": order_view(order), "result": r,
                        "tell": f"Le {old_name} reste sur la commande tant que le remplacement n'est pas possible. " + r.get("tell", "")}  # fmt: skip
            same = next((l for l in order["lines"] if l["productId"] == r["productId"] and l["id"] != line["id"]), None)
            if same:  # the replacement is already a line: add to it, drop the old one
                orders.update_line(ctx, oid, same["id"], {"qty": round3(same["qty"] + qty)})
                orders.delete_line(ctx, oid, line["id"])
            else:
                orders.update_line(ctx, oid, line["id"], {"productId": r["productId"], "qty": qty})
            touched |= {old["id"], r["productId"]}
            done["summary"] = f"{rg.fr_qty(qty, r['unit'])} de {r['name']} à la place du {old_name}."
        elif input.get("qty") is not None:
            qty = input["qty"]
            if qty <= 0:
                raise bad_request("invalid_qty", "Quantité nulle : pour enlever la ligne, remove = true")
            if old["unit"] != "kg" and abs(qty - round(qty)) > 1e-6:
                raise bad_request("invalid_qty", f"Le {old_name} se vend à la {rg.UNIT_FR.get(old['unit'], old['unit'])} entière")
            if qty > line["qty"]:
                got = promise(old, client, day, oid)
                others = sum(l["qty"] for l in order["lines"] if l["productId"] == old["id"] and l["id"] != line["id"])
                free = rg.floor_qty(max(0.0, got["free"] - others), old["unit"])
                if free + 1e-9 < qty:
                    extra = _unavailable(old, client, profile, qty, day, free, got["arrivals"], oid)
                    return {"orderId": oid, "changed": False, "order": order_view(order), "result": extra,
                            "tell": f"La ligne reste à {rg.fr_qty(line['qty'], old['unit'])}. " + extra["tell"]}  # fmt: skip
            orders.update_line(ctx, oid, line["id"], {"qty": qty})
            touched.add(old["id"])
            done["summary"] = f"{old_name.capitalize()} : {rg.fr_qty(qty, old['unit'])} au lieu de {rg.fr_qty(line['qty'], old['unit'])}."
        else:
            raise bad_request("no_change", "Rien à changer : donne qty, replaceWith ou remove")
    elif not done:
        raise bad_request("no_change", "Rien à changer : donne product (avec qty, replaceWith ou remove), deliveryDate ou cancel")

    orders.flag_pending(ctx, oid, f"Par téléphone : {done.get('summary', 'commande modifiée')}", was, keep=n0)
    order = crud.orders.require(oid)
    if order["status"] in ("to_validate", "confirmed"):
        _replan(ctx, touched)
    if done.get("summary"):
        done["summary"] += tail
    return {"orderId": oid, "changed": True, **done, "order": order_view(order)}


@transactional
def confirm(ctx: Ctx, client_id: str, input: Doc) -> Doc:
    """POST /api/intake/clients/{id}/confirm — after the caller's « oui » on the read-back.
    Blocked account → refused. Stock moved since → not recorded, the lines to settle are listed. Credit limit
    exceeded → the order stays a draft for the accounting to validate. Under the minimum → delivery fee noted.
    Asked by the voice agent, the order is recorded « à valider » (`recorded`, `toValidate`): a person validates it
    and the client is told then. `confirmed` is true only when a person's own call confirmed it."""
    client = crud.clients.require(client_id)
    _guard_account(client)
    order = _working_order(client, input.get("orderId"), None)
    if not order:
        raise bad_request("no_order", "Aucune commande en cours pour ce client")
    oid, day = order["id"], order["deliveryDate"]
    if order["status"] == "confirmed":  # an order that was already confirmed: the changes were applied as they came
        view = order_view(order)
        text = f"{len(view['lines'])} ligne(s), livraison {view['deliveryLabel']}" + (f" par la {view['routeName']}." if view.get("routeName") else ".")
        if view.get("pendingChanges"):  # … by the voice agent: they wait for a person
            return {"orderId": oid, "confirmed": False, "recorded": True, "toValidate": True, "order": view,
                    "summary": f"Modification enregistrée, {WAITING} : {text} Le client est prévenu dès que c'est validé."}  # fmt: skip
        return {"orderId": oid, "confirmed": True, "order": view, "summary": f"Commande à jour : {text}"}
    if order["status"] == "to_validate":  # already recorded (an earlier call, or the changes of this one): it still waits
        view = order_view(order)
        text = f"{len(view['lines'])} ligne(s), livraison {view['deliveryLabel']}."
        if input.get("note"):
            orders.update_order(ctx, oid, {"note": f"{order['note']} · {input['note']}" if order.get("note") else input["note"]})
        return {"orderId": oid, "confirmed": False, "recorded": True, "toValidate": True, "order": view,
                "summary": f"Commande enregistrée, {WAITING} : {text} Le client est prévenu dès qu'elle est validée."}  # fmt: skip
    if not order["lines"]:
        raise conflict("empty_order", "La commande n'a aucune ligne")
    _check_date(client, day)
    short = []
    for l in order["lines"]:
        p = crud.products.rows[l["productId"]]
        free = promise(p, client, day, oid)["free"]
        if free + 1e-9 < l["qty"]:
            short.append(f"{rg.short_name(p)} ({rg.fr_qty(free, p['unit'])} disponibles pour {rg.fr_qty(l['qty'], p['unit'])} demandés)")
    if short:
        return {"orderId": oid, "confirmed": False, "order": order_view(order),
                "tell": "Le stock a bougé pendant l'appel, à régler avant de valider : " + " ; ".join(short) + "."}  # fmt: skip

    if input.get("note"):  # bon number, delivery instruction: kept on the order whatever happens next
        orders.update_order(ctx, oid, {"note": f"{order['note']} · {input['note']}" if order.get("note") else input["note"]})
        order = crud.orders.require(oid)
    view = order_view(order)
    if any(w["code"] == "credit_limit" for w in orders.order_warnings(order)):
        _handover(ctx, client, "credit", f"Commande {order['number']} ({fr_num(order['totalHt'])} € HT, livraison {day}) prise par l'agent vocal, laissée en brouillon : plafond d'encours dépassé.", oid)
        return {"orderId": oid, "confirmed": False, "pending": "credit", "order": view,
                "tell": "La commande est enregistrée mais pas validée : elle doit être validée par la comptabilité, qui rappelle le client dans la matinée. Ne promets pas la livraison."}  # fmt: skip
    fee = view.get("belowMinimum")
    if fee:
        note = f"Frais de port {fr_num(DELIVERY_FEE)} € : commande sous le minimum de {fr_num(fee['minimum'])} € HT."
        orders.update_order(ctx, oid, {"note": f"{order['note']} · {note}" if order.get("note") else note})
    orders.confirm_order(ctx, oid)  # asked by the voice agent: recorded « à valider », a person confirms
    order = crud.orders.require(oid)
    view = order_view(order)
    _replan(ctx, {l["productId"] for l in order["lines"]})
    waits = order["status"] == "to_validate"
    summary = f"Commande {f'enregistrée, {WAITING}' if waits else 'validée'} : {len(view['lines'])} ligne(s), {fr_num(view['totalHt'])} € hors taxes, livraison {view['deliveryLabel']}"
    summary += f" par la {view['routeName']}." if view.get("routeName") else "."
    if fee:
        summary += f" Sous le minimum de {fr_num(fee['minimum'])} € : {fr_num(DELIVERY_FEE)} € de frais de port."
    if waits:
        summary += " Le client est prévenu dès qu'elle est validée."
    return compact({"orderId": oid, "confirmed": not waits, "recorded": True, "toValidate": waits or None, "order": view,
                    "deliveryFee": DELIVERY_FEE if fee else None, "summary": summary})  # fmt: skip


def _handover(ctx: Ctx, client: Doc, topic: str, note: str, order_id: str | None = None) -> str:
    """Log the request in the client's history for the person who must take it; returns who that is, in words."""
    kind, title, who = HANDOVER.get(topic, HANDOVER["other"])
    rep = client.get("salesRep")
    who = who or (f"{rep}, qui suit son compte" if rep else "le commercial qui suit son compte")
    client_events.create_client_event(ctx, client["id"], compact({
        "type": kind, "title": title, "description": note, "channel": "voice_agent", "status": "open", "orderId": order_id,
        "tags": ["agent-vocal", "a-reprendre"],
    }))  # fmt: skip
    return who


@transactional
def handover(ctx: Ctx, client_id: str, input: Doc) -> Doc:
    """POST /api/intake/clients/{id}/handover — {topic, note}: what the agent cannot settle, for a human to call back."""
    client = crud.clients.require(client_id)
    who = _handover(ctx, client, input.get("topic") or "other", input.get("note") or "", input.get("orderId"))
    return {"noted": True, "who": who}
