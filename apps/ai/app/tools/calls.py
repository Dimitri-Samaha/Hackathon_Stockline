"""
Tools of an OUTBOUND call (Le Régulateur). They only exist during a call: the call id comes from the session
(ToolContext.call_id), never from the model, so it cannot write to the wrong call. Business rules live in the ERP
(apps/backend/app/services/shortages.py): an option that is not in the brief is refused there.
"""

from typing import Literal

from pydantic import Field

from .erp import enc
from .history import without_none
from .registry import TOOLS, Tool, ToolContext, tool

CALL_TOOL_NAMES = ("resolve_call", "record_supplier_answer", "call_outcome", "check_product", "add_to_order")
# Client calls get two composite tools for side requests (one ERP round trip each for the model, instead of search +
# stock + price + add). Nothing else: the brief already holds the client, the order and the options.
CLIENT_EXTRAS = ("check_product", "add_to_order")
SUPPLIER_EXTRAS = ()


def _call_id(ctx: ToolContext) -> str:
    if not ctx.call_id:
        raise ValueError("Aucun appel sortant en cours : cet outil ne sert que pendant un appel de la cellule rupture")
    return enc(ctx.call_id)


@tool
async def resolve_call(
    ctx: ToolContext,
    option_code: Literal["backorder", "partial", "substitute", "remove"] = Field(description="Le optionCode de l'option choisie, tel qu'écrit dans la fiche"),
    qty: float | None = Field(None, description="Quantité voulue si elle est plus petite que celle de l'option (jamais plus grande)"),
    product_id: str | None = Field(None, description="Pour substitute : le productId du substitut choisi, tel qu'écrit dans la fiche"),
    rest_later: bool = Field(False, description="Avec optionCode=partial : true si le client prend AUSSI le reste à la date de l'option backorder de la fiche"),
    note: str | None = Field(None, description="Ce que le client a ajouté et que l'équipe doit savoir : numéro de bon, demande de rappel, remarque"),
) -> dict:
    """
    Enregistre le choix du client pour l'appel en cours : écrit la commande (reliquat, quantité partielle, substitut ou retrait),
    résout la réclamation ouverte et clôt l'appel. À appeler une seule fois, dès que le client a clairement choisi une option de la fiche.
    Ce que tu enregistres attend la validation d'une personne de l'équipe (« waitsForValidation ») : le client est prévenu à ce moment-là.
    Renvoie « summary » : ce qui a été noté, à reprendre pour le dire au client.
    """
    body = {"optionCode": option_code, "qty": qty, "productId": product_id, "restLater": rest_later or None, "note": note}
    r = await ctx.erp.post(f"/api/calls/{_call_id(ctx)}/resolve", without_none(body))
    out = r["call"].get("outcome") or {}
    return without_none({
        "done": True,
        "waitsForValidation": True if out.get("toValidate") else None,
        "summary": out.get("summary"),
        "backorderNumber": (out.get("backorderNumber") or "")[-3:] or None,
        "date": out.get("date"),
        "qty": out.get("qty"),
    })  # fmt: skip


@tool
async def record_supplier_answer(
    ctx: ToolContext,
    confirmed_qty: float | None = Field(None, description="Quantité que le fournisseur confirme sur ce qui était déjà commandé ou prévu (0 s'il ne peut rien livrer)"),
    date: str | None = Field(None, description="Date de livraison confirmée, YYYY-MM-DD"),
    time: str | None = Field(None, description="Heure d'arrivée à notre quai qu'il annonce, avec le chiffre : « avant 5 h », « 14 h ». Vide s'il ne donne pas d'heure : 4 h 30 par défaut"),
    extra_qty: float | None = Field(None, description="Quantité EN PLUS qu'il peut livrer"),
    extra_date: str | None = Field(None, description="Date de livraison de ce complément, YYYY-MM-DD, si différente"),
    price: float | None = Field(None, description="Prix unitaire annoncé pour le complément (ou pour la commande en brouillon), en euros"),
    note: str | None = Field(None, description="Autre information utile donnée par le fournisseur"),
) -> dict:
    """
    Enregistre la réponse du fournisseur pour l'appel en cours : met à jour ou crée les commandes d'achat, note l'appel dans son
    historique et recalcule ce que chaque client peut recevoir. À appeler une seule fois, quand il a confirmé les chiffres que tu as répétés.
    Ce que tu enregistres attend la validation de l'acheteur (« waitsForValidation ») : le fournisseur est prévenu à ce moment-là.
    Renvoie « summary » à reprendre pour le récapitulatif ; « needsValidation » = le prix dépasse le maximum, l'acheteur doit d'abord l'accepter.
    """
    body = {"confirmedQty": confirmed_qty, "date": date, "time": time, "extraQty": extra_qty, "extraDate": extra_date, "price": price, "note": note}
    r = await ctx.erp.post(f"/api/calls/{_call_id(ctx)}/supplier-answer", without_none(body))
    out = r["call"].get("outcome") or {}
    shortage = r.get("shortage") or {}
    return without_none({
        "done": True,
        "waitsForValidation": True if out.get("toValidate") else None,
        "summary": out.get("summary"),
        "needsValidation": bool(out.get("needsValidation")),  # False = price within the maximum, purchase order recorded
        "stillMissing": gap if (gap := shortage.get("gap") or 0) >= 1 else None,  # under a kilo: not worth a sentence
    })  # fmt: skip


@tool
async def call_outcome(
    ctx: ToolContext,
    status: Literal["no_answer", "callback", "escalated"] = Field(description="no_answer : messagerie ou personne ; callback : à rappeler plus tard ; escalated : à reprendre par un humain de l'équipe"),
    note: str | None = Field(None, description="Une phrase courte, quinze mots au plus : qui a répondu et ce qu'il a demandé. Ne recopie pas la fiche d'appel, l'équipe l'a déjà."),
) -> dict:
    """
    Note que l'appel en cours n'a pas abouti, sans rien modifier dans les commandes : messagerie, mauvaise personne, rappel demandé,
    ou demande qui doit être reprise par un commercial, l'acheteur ou la direction. L'appel reste dans la file de l'équipe.
    """
    r = await ctx.erp.post(f"/api/calls/{_call_id(ctx)}/outcome", without_none({"status": status, "note": note}))
    return {"noted": True, "status": r.get("status")}


async def _find_product(ctx: ToolContext, product: str) -> tuple[dict | None, list[dict]]:
    """A product from what was said (or a productId). Returns (product, other candidates to choose from)."""
    if product.startswith("prd_"):
        return await ctx.erp.get(f"/api/products/{enc(product)}"), []
    hits = await ctx.erp.get("/api/search", {"q": product, "types": "product"})
    if not hits:
        return None, []
    words = [w for w in _plain(product).split() if len(w) > 2]
    exact = [h for h in hits if all(w in _plain(h.get("label") or "") for w in words)]
    best = exact or hits[:1]
    if len(best) > 1:  # several products match what was said: the caller must choose
        return None, [{"productId": h["id"], "name": h.get("label"), "detail": h.get("sublabel")} for h in best[:4]]
    return await ctx.erp.get(f"/api/products/{enc(best[0]['id'])}"), []


def _plain(text: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


async def _product_for_client(ctx: ToolContext, call: dict, p: dict, qty: float | None) -> dict:
    price = await ctx.erp.get("/api/prices/resolve", without_none({"clientId": call["client"]["id"], "productId": p["id"], "qty": f"{qty:g}" if qty else None}))
    return without_none({
        "productId": p["id"], "name": p["name"], "unit": p["unit"], "origin": p.get("origin"),
        "available": p.get("available"), "priceForThisClient": price.get("price"),
    })  # fmt: skip


@tool
async def check_product(
    ctx: ToolContext,
    product: str = Field(description="Le produit tel que le client l'a dit (« filet de sanglier ») ou un productId de la fiche"),
) -> dict:
    """
    Pendant un appel client : retrouve un produit du catalogue et renvoie d'un coup son stock disponible, son origine et son prix
    pour CE client. À utiliser quand le client demande « vous avez du… ? » ou « c'est combien ? » pour un produit hors fiche.
    """
    call = await ctx.erp.get(f"/api/calls/{_call_id(ctx)}")
    p, choices = await _find_product(ctx, product)
    if not p:
        return {"found": False, "choices": choices} if choices else {"found": False}
    return {"found": True, **await _product_for_client(ctx, call, p, None)}


@tool
async def add_to_order(
    ctx: ToolContext,
    product: str = Field(description="Le produit tel que le client l'a dit (« filet de sanglier ») ou un productId"),
    qty: float = Field(description="Quantité dans l'unité du produit"),
    note: str | None = Field(None, description="Consigne du client pour cette ligne"),
) -> dict:
    """
    Pendant un appel client : ajoute un produit EN PLUS à la commande dont on parle (le client profite de l'appel pour commander
    autre chose). Ne sert pas à régler la rupture : pour ça, resolve_call. Renvoie le prix et le nouveau total, ou « choices » si
    plusieurs produits correspondent (fais choisir le client), ou « added: false » avec la raison.
    """
    call = await ctx.erp.get(f"/api/calls/{_call_id(ctx)}")
    order = call.get("order") or {}
    if order.get("status") == "prepared":
        return {"added": False, "reason": "La commande est déjà préparée : l'ajout passe par le commercial (call_outcome escalated avec la demande)."}
    p, choices = await _find_product(ctx, product)
    if not p:
        return {"added": False, "choices": choices} if choices else {"added": False, "reason": "Produit introuvable au catalogue."}
    info = await _product_for_client(ctx, call, p, qty)
    if (p.get("available") or 0) < qty:
        return {"added": False, "reason": "Pas assez de stock disponible.", **info}
    o = await ctx.erp.post(f"/api/orders/{enc(order['id'])}/lines", without_none({"productId": p["id"], "qty": qty, "note": note}))
    line = next((l for l in reversed(o["lines"]) if l["productId"] == p["id"]), {})
    waits = o.get("status") == "to_validate" or bool(o.get("pendingValidation"))  # the voice agent records, a person validates
    return without_none({
        "added": True, "waitsForValidation": waits or None, "name": p["name"], "qty": qty, "unit": p["unit"], "unitPrice": line.get("unitPrice"),
        "orderTotalHt": o.get("totalHt"), "warnings": o.get("warnings") or None,
    })  # fmt: skip


def call_tools(kind: str) -> list[Tool]:
    """The (short) tool list of an outbound call: fewer tools = a faster, more reliable model."""
    names = (
        ("resolve_call", "call_outcome", *CLIENT_EXTRAS) if kind == "client" else ("record_supplier_answer", "call_outcome", *SUPPLIER_EXTRAS)
    )
    return [TOOLS[n] for n in names if n in TOOLS]
