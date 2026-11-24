"""
Tools of the INBOUND order desk (la prise de commande): a client phones to order, add, change or remove something.

They only exist in a desk session. Who is calling and which order is being written come from the session
(ToolContext.intake: {"clientId", "orderId", "brief"}), never from the model, so it cannot write to the wrong client.
Every house rule is applied by the ERP (apps/backend/app/services/intake.py): stock that can still be promised,
substitutions the client's profile allows, blocked account, credit limit, minimum order, cut-off hours. A line the ERP
does not accept is not written, and the answer carries « tell »: what to say and the only alternatives to offer.
One tool = one ERP round trip for the model.
"""

import re
import unicodedata
from datetime import date, timedelta
from typing import Literal

from pydantic import Field

from .erp import enc
from .history import without_none
from .registry import TOOLS, Tool, ToolArgs, ToolContext, tool

INTAKE_TOOL_NAMES = ("identify_caller", "order_add", "order_change", "order_confirm", "stock_price", "hand_over", "take_message")
UNITS = {"kg": "kg", "piece": "pièce(s)", "box": "colis", "dozen": "douzaine(s)", "liter": "litre(s)", "bunch": "botte(s)"}
STATUS = {"draft": "en cours de prise", "to_validate": "enregistrée, en attente de validation par l'équipe", "confirmed": "validée",
          "prepared": "déjà préparée (non modifiable)"}  # fmt: skip


WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def date_said(text: str, today: str) -> str | None:
    """The delivery day the caller said, as YYYY-MM-DD: « pour demain », « après-demain », « jeudi ». Deterministic code:
    a fast model sometimes hears « pour demain » and forgets to pass the date (seen in the replay: the order went to the
    client's usual day instead). None when no day was said (« ce matin » is not a possible delivery: the agent refuses it)."""
    try:
        d0 = date.fromisoformat(today[:10])
    except ValueError:
        return None
    t = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn").replace("-", " ")
    if "apres demain" in t:
        return (d0 + timedelta(days=2)).isoformat()
    if re.search(r"\bdemain\b", t):
        return (d0 + timedelta(days=1)).isoformat()
    for i, name in enumerate(WEEKDAYS):
        if re.search(rf"\b{name}\b(?! derni)", t):
            return (d0 + timedelta(days=(i - d0.weekday()) % 7 or 7)).isoformat()
    return None


def _desk(ctx: ToolContext) -> dict:
    if ctx.intake is None:
        raise ValueError("Cet outil ne sert que pendant un appel entrant de prise de commande")
    return ctx.intake


def _client(ctx: ToolContext) -> str:
    client_id = _desk(ctx).get("clientId")
    if not client_id:
        raise ValueError("Appelant pas encore identifié : demande le nom de l'établissement, puis appelle identify_caller.")
    return enc(client_id)


def _num(n) -> str:
    return (str(int(n)) if float(n).is_integer() else str(round(float(n), 2))).replace(".", ",")


SHORT = " (EN RUPTURE, pas garanti : l'équipe le rappelle ce matin pour cette ligne, ne la confirme pas)"


def _line(l: dict) -> str:
    return f"{_num(l['qty'])} {UNITS.get(l['unit'], l['unit'])} de {l['name']}" + (SHORT if l.get("short") else "")


def slim_order(o: dict | None) -> dict | None:
    """An order the way the model reads it back: one string per line, the delivery in words."""
    if not o:
        return None
    below = o.get("belowMinimum")
    return without_none({
        "status": STATUS.get(o["status"], o["status"]),
        "toValidate": "modification enregistrée, en attente de validation par l'équipe : dis-le, et dis qu'on le prévient dès que c'est validé" if o.get("pendingChanges") else None,
        "delivery": o.get("deliveryLabel"),
        "lines": [_line(l) for l in o.get("lines", [])],
        "totalHt": o.get("totalHt"),
        "belowMinimum": f"Il manque {_num(below['missing'])} € pour le minimum de {_num(below['minimum'])} € hors taxes : sinon {_num(below['deliveryFee'])} € de frais de port."
        if below else None,
    })  # fmt: skip


def brief_for_model(b: dict) -> dict:
    """What identify_caller gives back mid-turn (the next turns get the full brief in the system prompt)."""
    c, d = b["client"], b["delivery"]
    return without_none({
        "client": c["name"], "contact": c.get("contact"), "register": "tutoiement" if c.get("register") == "tu" else "vouvoiement",
        "rules": c.get("rules"), "accountBlocked": (b.get("account") or {}).get("blocked"),
        "defaultDelivery": d.get("defaultLabel"),
        "usual": [_line(l) + (f" (seulement {_num(l['available'])} disponible)" if "available" in l else "") for l in b.get("usual", [])] or None,
        "orders": [slim_order(o) for o in b.get("orders", [])] or None,
    })  # fmt: skip


class Item(ToolArgs):
    product: str = Field(description="Le produit comme le client l'a dit (« pavé de cerf », « les faisans en plumes ») ou son productId du catalogue")
    qty: float | None = Field(None, description="Quantité dans l'unité du produit (kg, ou nombre de pièces). Absente si le client ne l'a pas dite.")
    note: str | None = Field(None, description="Consigne du client pour cette ligne (« bien parés », « pour samedi soir »)")


@tool
async def identify_caller(
    ctx: ToolContext,
    name: str = Field(description="Ce que l'appelant a dit pour se présenter : nom de l'établissement, et son nom s'il l'a donné"),
) -> dict:
    """
    Retrouve le client qui appelle à partir de ce qu'il a dit (« c'est Monique du Domaine de Sologne »). À appeler une fois,
    seulement si l'appelant n'est pas encore identifié. Renvoie sa fiche (règles, commandes en cours, commande habituelle)
    ou « candidates » quand plusieurs établissements correspondent : fais alors préciser lequel (la ville aide).
    """
    desk = _desk(ctx)
    found = {"clientId": name} if name.startswith("cli_") else await ctx.erp.get("/api/intake/identify", {"q": name})
    if not found.get("clientId"):
        cands = [without_none({"name": c["name"], "city": c.get("city"), "contact": c.get("contact")}) for c in found.get("candidates", [])[:4]]
        return {"identified": False, "candidates": cands} if cands else {"identified": False, "tell": "Aucun client à ce nom : fais répéter le nom de l'établissement."}
    brief = await ctx.erp.get(f"/api/intake/clients/{enc(found['clientId'])}")
    desk.update({"clientId": found["clientId"], "brief": brief, "orderId": brief.get("workingOrderId"), "identifiedBy": "tool"})
    return {"identified": True, **brief_for_model(brief)}


def _answer(desk: dict, r: dict) -> dict:
    """Common shape of the write tools' results; keeps the call's order id in the session."""
    if r.get("cancelled"):
        desk["orderId"] = None
    elif r.get("orderId"):
        desk["orderId"] = r["orderId"]
    return r


@tool
async def order_add(
    ctx: ToolContext,
    items: list[Item] | None = Field(None, description="Les lignes dictées par le client dans ce tour, toutes ensemble"),
    usual: bool = Field(False, description="true quand le client dit « comme d'habitude », « comme d'hab », « la même chose que d'habitude »"),
    delivery_date: str | None = Field(None, description="AAAA-MM-JJ, seulement si le client demande un autre jour que celui par défaut (un jour de la liste des livraisons possibles)"),
) -> dict:
    """
    Ajoute des lignes à la commande de l'appelant (sa commande en cours pour ce jour de livraison, sinon une nouvelle). Chaque
    ligne est vérifiée par l'ERP : stock encore disponible pour ce jour, règles du client, règles de la maison. Renvoie « added »
    (ce qui est écrit), « problems » (ce qui ne l'est PAS, avec « tell » : quoi dire et les seules alternatives à proposer) et
    « order » (la commande complète, pour la relecture). Une ligne absente de « added » n'est pas sur la commande.
    """
    desk = _desk(ctx)
    # the day the caller said, when the model did not pass it and the call has no order yet (voice session: date_said)
    said = desk.get("saidDate") if not desk.get("orderId") else None
    body = {"items": [i.model_dump(by_alias=True, exclude_none=True) for i in items or []], "usual": usual or None,
            "orderId": desk.get("orderId"), "deliveryDate": delivery_date or said}  # fmt: skip
    r = _answer(desk, await ctx.erp.post(f"/api/intake/clients/{_client(ctx)}/lines", without_none(body)))
    added, problems = [], []
    for x in r.get("results", []):
        if x["status"] == "added":
            added.append(f"{_num(x['qty'])} {UNITS.get(x['unit'], x['unit'])} de {x['name']}" + (" (habituel)" if x.get("usual") else "")
                         + (f", total sur la commande {_num(x['onOrder'])}" if x.get("onOrder") and x["onOrder"] != x["qty"] else ""))  # fmt: skip
        else:
            problems.append(without_none({"product": x.get("name") or x.get("asked"), "why": x["status"], "tell": x.get("tell"),
                                          "choices": [c["name"] for c in x.get("choices", [])] or None}))  # fmt: skip
    return without_none({"added": added or None, "problems": problems or None, "note": r.get("note"), "order": slim_order(r.get("order")),
                         "delivery": r.get("deliveryLabel")})  # fmt: skip


@tool
async def order_change(
    ctx: ToolContext,
    product: str | None = Field(None, description="La ligne concernée, comme le client la nomme (« le cerf », « les faisans »)"),
    qty: float | None = Field(None, description="La NOUVELLE quantité totale de cette ligne (pas la différence)"),
    replace_with: str | None = Field(None, description="Le produit à mettre À LA PLACE (« finalement du chevreuil ») ; qty = sa quantité si elle change"),
    remove: bool = Field(False, description="true pour retirer la ligne"),
    delivery_date: str | None = Field(None, description="AAAA-MM-JJ : déplacer toute la commande à un autre jour de livraison possible"),
    cancel_order: bool = Field(False, description="true pour annuler toute la commande, seulement si le client le demande clairement"),
) -> dict:
    """
    Modifie la commande de l'appelant quand il change d'avis : nouvelle quantité, autre produit à la place, ligne retirée, autre
    jour de livraison, ou annulation. Un seul changement par appel. Même vérification de stock que order_add : si « changed » est
    false, rien n'a bougé et « tell » dit quoi répondre. Renvoie « summary » (ce qui a changé) et « order » (la commande à jour).
    """
    desk = _desk(ctx)
    body = {"orderId": desk.get("orderId"), "product": product, "qty": qty, "replaceWith": replace_with, "remove": remove or None,
            "deliveryDate": delivery_date, "cancel": cancel_order or None}  # fmt: skip
    r = _answer(desk, await ctx.erp.post(f"/api/intake/clients/{_client(ctx)}/change", without_none(body)))
    return without_none({"changed": bool(r.get("changed") or r.get("cancelled")), "cancelled": r.get("cancelled"), "summary": r.get("summary"),
                         "tell": r.get("tell"), "order": slim_order(r.get("order"))})  # fmt: skip


@tool
async def order_confirm(
    ctx: ToolContext,
    note: str | None = Field(None, description="Consigne de livraison ou numéro de bon donné par le client, à écrire sur la commande"),
) -> dict:
    """
    Enregistre la commande de l'appelant. Tu ne valides jamais toi-même : la commande part « en attente de validation », une
    personne de l'équipe la valide et le client est prévenu à ce moment-là. À appeler seulement après avoir relu toute la
    commande et entendu son « oui ». L'ERP vérifie le compte, l'encours, le minimum de commande et une dernière fois le stock.
    Renvoie « summary » à dire pour conclure ; si « recorded » est false, « tell » dit pourquoi et quoi répondre.
    """
    desk = _desk(ctx)
    r = _answer(desk, await ctx.erp.post(f"/api/intake/clients/{_client(ctx)}/confirm", without_none({"orderId": desk.get("orderId"), "note": note})))
    recorded = bool(r.get("recorded") or r.get("confirmed"))
    return without_none({"recorded": recorded, "waitsForValidation": True if recorded and not r.get("confirmed") else None,
                         "summary": r.get("summary"), "tell": r.get("tell"), "order": slim_order(r.get("order"))})  # fmt: skip


@tool
async def stock_price(
    ctx: ToolContext,
    product: str = Field(description="Le produit comme il a été dit, ou son productId du catalogue"),
    qty: float | None = Field(None, description="Quantité envisagée, si le client l'a dite"),
) -> dict:
    """
    Sans rien écrire : ce qu'on peut promettre d'un produit pour la prochaine livraison de l'appelant, son prix POUR CE CLIENT, son
    origine et son calibre. Pour « vous avez du… ? », « il vous en reste ? », « c'est combien ? », « ça vient d'où ? ».
    """
    desk = _desk(ctx)
    r = await ctx.erp.get("/api/intake/product", {"q": product, "clientId": desk.get("clientId"), "qty": f"{qty:g}" if qty else None})
    if r.get("choices"):
        r["choices"] = [c["name"] for c in r["choices"]]
    r.pop("productId", None)
    if "substitutes" in r:
        r.pop("substitutes")  # already worded in « tell »
    return r


@tool
async def hand_over(
    ctx: ToolContext,
    topic: Literal["discount", "complaint", "blocked_account", "waitlist", "festive", "other"] = Field(
        description="discount : remise ou prix ; complaint : réclamation ; blocked_account : compte bloqué ; waitlist : produit indisponible, "
        "à rappeler à l'arrivage ; festive : réservation de fêtes ; other : toute autre demande que tu ne peux pas régler"
    ),
    note: str = Field(description="Ce que le client demande, en une phrase précise (produit, quantité, date, numéro de commande s'il le dit)"),
) -> dict:
    """
    Transmet à la bonne personne de l'équipe ce que tu ne peux pas régler toi-même et l'écrit dans l'historique du client.
    Renvoie « who » : qui va le rappeler, à dire au client. Ne promets rien d'autre que ce rappel.
    """
    desk = _desk(ctx)
    r = await ctx.erp.post(f"/api/intake/clients/{_client(ctx)}/handover", without_none({"topic": topic, "note": note, "orderId": desk.get("orderId")}))
    return {"noted": True, "who": r.get("who")}


@tool
async def take_message(
    ctx: ToolContext,
    subject: Literal["delivery", "shortage", "price", "quality", "other"] = Field(
        description="delivery : retard ou horaire de livraison ; shortage : il ne peut pas livrer tout ou partie ; price : un prix change ; quality : qualité ; other : le reste"
    ),
    message: str = Field(description="Le message complet du fournisseur, en une ou deux phrases précises : produit, quantité, jour, heure, numéro de commande s'il l'a donné"),
) -> dict:
    """
    Quand un fournisseur appelle : écrit son message dans son historique, pour l'acheteur. Rien d'autre n'est modifié.
    À appeler une fois, quand tu as répété l'essentiel et qu'il a confirmé. Renvoie « who » : qui le rappelle.
    """
    supplier_id = _desk(ctx).get("supplierId")
    if not supplier_id:
        raise ValueError("Cet outil ne sert que lorsqu'un fournisseur appelle")
    r = await ctx.erp.post(f"/api/intake/suppliers/{enc(supplier_id)}/message", {"subject": subject, "message": message})
    return {"noted": True, "who": r.get("who")}


def intake_tools(identified: bool = False) -> list[Tool]:
    """The (short) tool list of an inbound order call. Once the caller is known, identify_caller is taken out: a fast
    model calls it again « to be sure », which costs a round trip and would re-point the call at another order."""
    return [TOOLS[n] for n in INTAKE_TOOL_NAMES if n in TOOLS and n != "take_message" and not (identified and n == "identify_caller")]
