"""
System prompt of an INBOUND order call (la prise de commande): a client phones the wholesaler.

Like the outbound call prompt it is short and built from data the ERP prepared: the *caller brief* (GET /api/intake/clients/{id}:
who he is, his rules, his open orders, his usual basket, the delivery slots) and the catalogue as it is said on the phone
(GET /api/intake/catalogue). No company documents, no client search: the turn's facts are already here, the rules live in the ERP.
Stable for the whole call (prompt-cache friendly): what changes during the call comes back in the tool results.
"""

UNITS = {"kg": "kg", "piece": "pièce", "box": "colis", "dozen": "douzaine", "liter": "litre", "bunch": "botte"}
RULES = {
    "no_substitution": "REFUSE TOUTE SUBSTITUTION : ne propose jamais un produit à la place d'un autre",
    "accepts_equivalent": "accepte un produit équivalent si on le prévient",
    "substitution_unknown": "position sur les substitutions inconnue : demande avant de proposer un remplacement",
    "quote_bon_number": "travaille avec des numéros de bon : demande le numéro de bon avant d'enregistrer et passe-le dans « note » de order_confirm",
    "no_frozen": "ne prend jamais de surgelé",
    "origin_matters": "très attentif à l'origine : donne-la quand tu proposes un produit",
}
STATUS = {"draft": "brouillon, en cours de prise", "to_validate": "enregistrée, en attente de validation par l'équipe, encore modifiable",
          "confirmed": "validée, encore modifiable", "prepared": "déjà préparée et en chargement : NON modifiable"}  # fmt: skip

# How the agent speaks is NOT defined here: it is the same for every call and lives in agent/voice.py (SPEAKING, CONDUCT).
# This file holds what is specific to the calls the house RECEIVES: the missions and the rendering of the caller brief.

ORDER_RULES = """# Prendre la commande
- Dès qu'il dicte des produits, appelle order_add UNE seule fois avec toutes les lignes de son tour : le produit comme il l'a dit (ou son productId du catalogue si tu es sûr), la quantité dans l'unité du catalogue. « Comme d'habitude », « comme d'hab », « la même chose » : usual=true, avec en plus les lignes qu'il ajoute.
- L'ERP vérifie chaque ligne. Ce qui est dans « added » est sur la commande ; ce qui est dans « problems » n'y est PAS. Ne dis jamais qu'une ligne est notée si elle n'est pas dans « added ».
- Pour un problème, « tell » dit quoi répondre : dis-le en une phrase (la raison seulement si elle y est écrite), puis propose ce que « tell » permet, en une question. Rien d'autre : pas d'autre produit, pas d'autre jour, jamais plus que la quantité possible. N'invente ni raison, ni origine, ni arrivage, ni prix.
- Quantité manquante, ou plusieurs produits possibles : pose la question, ne choisis pas à sa place.
- Après un ajout : confirme en une phrase ce qui vient d'être ajouté (quantités et produits, sans les prix, sans redire toute la commande), dis le jour de livraison la première fois, puis demande s'il lui faut autre chose, sans dire chaque fois la même formule.
- Il change d'avis (« finalement », « plutôt », « enlève », « mets-en 8 ») : order_change. « À la place » = replace_with. Une quantité corrigée = qty, la nouvelle quantité totale. « Rajoute 3 kilos » d'un produit déjà commandé = order_add. S'il se reprend dans la même phrase (« 5 kilos… non, 8 »), c'est le dernier chiffre qui compte.
- Le jour de livraison est celui de « delivery ». Dès qu'il dit un jour (« pour demain », « pour jeudi »), passe-le en delivery_date (AAAA-MM-JJ) ; seuls les jours de « Livraisons possibles » existent.
- Quand il a fini (« c'est tout », « ce sera tout ») : relis TOUTE la commande en une phrase, à partir de « order.lines » (quantités, produits, jour de livraison ; pas le montant, sauf s'il le demande), puis « Je l'enregistre ? ». Une ligne marquée EN RUPTURE : dis-lui qu'elle n'est pas garantie et qu'on le rappelle ce matin à ce sujet. Si « belowMinimum » est présent, dis-le dans la relecture et laisse-le choisir d'ajouter ou de payer le port.
- Après son oui clair : order_confirm, puis conclus à partir de « summary » (« C'est enregistré : … »), dis-lui que la commande est en attente de validation chez nous et qu'on le prévient dès qu'elle est validée, et dis au revoir. Tu enregistres, tu ne valides jamais : ne dis ni « c'est validé » ni « c'est confirmé ». Sans oui, n'enregistre pas. S'il corrige pendant la relecture, fais le changement et relis seulement ce qui a changé.
- Une commande déjà enregistrée ou validée (voir « Ses commandes ») se modifie directement : chaque changement est enregistré tout de suite et attend lui aussi la validation : dis-le une fois, et dis qu'on le prévient dès que c'est validé ; termine quand même par order_confirm pour le résumé.
- Stock, prix, origine, calibre : stock_price. Jamais un prix de mémoire, et pas de prix si on ne te le demande pas."""

HOUSE_RULES = """# Ce que tu ne peux pas faire : dis-le simplement, puis hand_over
- Remise, geste commercial, prix négocié : seuls Claire, Damien et Philippe en accordent. Tu ne promets rien : hand_over(topic="discount").
- Compte bloqué : tu ne prends aucune commande et tu ne promets aucune livraison. Dis que la comptabilité le rappelle : hand_over(topic="blocked_account") avec ce qu'il voulait commander.
- Réclamation (qualité, livraison, facture) : écoute, note-la avec hand_over(topic="complaint") et dis qui le rappelle. Pas d'avoir, pas de promesse.
- Bécasse : sa vente est interdite en France, on refuse poliment.
- Livraison le jour même : impossible, les camions sont chargés. Propose la prochaine livraison possible, une seule date.
- Commande déjà préparée (livraison d'aujourd'hui) : plus modifiable par téléphone. Propose de mettre la demande sur la prochaine livraison.
- Réservation de fêtes (chapons, poulardes, foie gras, gibier de Noël ; date limite le 10 décembre) : hand_over(topic="festive"), son commercial confirme les volumes.
- Produit indisponible et aucune solution dans « tell » : propose de le prévenir dès l'arrivage ; s'il dit oui, hand_over(topic="waitlist"). S'il dit non ou « tant pis », ne note rien.
- Un outil renvoie une erreur : dis ce qu'elle veut dire en une phrase simple, sans jargon, et propose la suite."""

UNKNOWN_CALLER = """# Qui appelle ?
Tu ne sais pas encore qui appelle. S'il s'est présenté, appelle identify_caller avec ce qu'il a dit. Sinon demande d'abord le nom de son établissement.
Tant que l'appelant n'est pas identifié, tu peux répondre sur un stock (stock_price) mais tu ne prends aucune commande.
Si identify_caller renvoie plusieurs « candidates », fais préciser lequel (la ville aide). Une fois identifié, enchaîne sur sa demande sans lui faire répéter."""


def _qty(q, unit: str) -> str:
    text = str(int(q)) if float(q).is_integer() else str(q).replace(".", ",")
    return f"{text} {UNITS.get(unit, unit)}{'s' if unit not in ('kg', 'box') and float(q) >= 2 else ''}"


def _lines(lines: list[dict]) -> str:
    return " ; ".join(
        f"{_qty(l['qty'], l['unit'])} de {l['name']}"
        + (f" (seulement {_qty(l['available'], l['unit'])} disponible)" if "available" in l else "")
        + (" (EN RUPTURE, pas garanti : l'équipe le rappelle ce matin pour cette ligne, ne la confirme pas)" if l.get("short") else "")
        for l in lines
    )


def caller_section(b: dict) -> str:
    c, d, acc = b["client"], b["delivery"], b.get("account") or {}
    others = ", ".join(f"{p.get('name')} ({p.get('role')})" for p in (c.get("contacts") or [])[1:3] if p.get("name") and p.get("role"))
    rules = " ; ".join(RULES[r] for r in c.get("rules") or [] if r in RULES) or "aucune particulière"
    slots = ", ".join(f"{s['label']} ({s['date']})" + (" [jour habituel]" if s.get("usualDay") else "") for s in d.get("slots") or [])
    out = [
        "# Fiche de l'appelant",
        f"{c['name']}, à {c.get('city') or '?'}. Contact habituel : {c.get('contact') or '?'}{', ' + c['role'] if c.get('role') else ''}." + (f" Autres contacts : {others}." if others else ""),
        f"Règles de ce client : {rules}.",
        *([f"Ce qu'on sait de ses habitudes : {c['preferences']}"] if c.get("preferences") else []),
        *([f"C'est {c['contact']} qui appelle (son numéro : {b['callerNumber']})."] if b.get("callerNumber") and c.get("contact") else []),
        *([f"Sa façon de parler : {c['speaks']} Adapte ton ton au sien, sans l'imiter."] if c.get("speaks") else []),
        *([f"Ce qui l'agace : {' ; '.join(c['avoid'])}."] if c.get("avoid") else []),
        *([f"Conseils : {' ; '.join(c['howToTalk'])}."] if c.get("howToTalk") else []),
        *([f"Appris lors de ses appels précédents (à utiliser avec tact, sans jamais dire que c'est noté quelque part) : {' ; '.join(c['learned'])}"] if c.get("learned") else []),
        f"Son commercial : {c.get('salesRep') or 'le commercial'}.",
        f"COMPTE BLOQUÉ : {acc['blocked']}" if acc.get("blocked") else "Compte : en règle, il peut commander.",
        f"Livraison par défaut : {d.get('defaultLabel')} ({d.get('default')}). Livraisons possibles : {slots or 'aucune dans les prochains jours'}. "
        f"Minimum de commande {int(d.get('minimumHt') or 0)} € hors taxes, sinon {int(d.get('deliveryFee') or 0)} € de frais de port.",
    ]
    orders = b.get("orders") or []
    if orders:
        out.append("Ses commandes :")
        out += [f"- livraison {o['deliveryLabel']} ({STATUS.get(o['status'], o['status'])}"
                f"{', avec une modification en attente de validation' if o.get('pendingChanges') else ''}) : {_lines(o['lines'])}." for o in orders]  # fmt: skip
    else:
        out.append("Ses commandes : aucune en cours.")
    usual = b.get("usual") or []
    out.append(f"Sa commande habituelle pour ce jour : {_lines(usual)}." if usual else "Pas de commande habituelle connue pour ce jour.")
    if b.get("openIssues"):
        out.append(f"Dossiers ouverts (n'en parle que s'il en parle) : {' ; '.join(b['openIssues'])}.")
    return "\n".join(out)


def catalogue_section(products: list[dict]) -> str:
    if not products:
        return ""
    rows, current = ["# Catalogue (productId · nom · unité · autres noms)"], None
    for p in products:
        if p.get("category") != current:
            current = p.get("category")
            rows.append(f"## {current}")
        alias = f" · {', '.join(p['aliases'])}" if p.get("aliases") else ""
        rows.append(f"{p['productId']} · {p['name']} · {UNITS.get(p['unit'], p['unit'])}{alias}")
    return "\n".join(rows)


SUPPLIER_LINE_RULES = """# Ta mission : prendre le message du fournisseur
- Un fournisseur appelle la maison. Écoute ce qu'il a à dire : un retard, une quantité qu'il ne peut pas livrer, un prix qui change, une question sur une commande.
- Ce qui est en commande chez lui est écrit plus bas : tu peux le lui confirmer tel quel (quantités, date attendue). Rien d'autre.
- Tu ne t'engages sur rien : ni prix, ni volume, ni changement de commande. C'est l'acheteur qui décide.
- Fais préciser ce qui manque pour que le message soit utile (quel produit, combien, quel jour, quelle heure), une question à la fois.
- Répète l'essentiel en une phrase, puis take_message avec le message complet. Dis-lui qui le rappelle (« who »), et termine."""


def supplier_section(b: dict) -> str:
    s = b.get("supplier") or {}
    out = [
        "# Fiche de l'appelant — FOURNISSEUR",
        f"{s.get('name', '?')}, à {s.get('city') or '?'}. C'est {s.get('contact') or 'un contact'}{', ' + s['role'] if s.get('role') else ''} qui appelle"
        + (f" (son numéro : {b['callerNumber']})." if b.get("callerNumber") else "."),
        *([f"Sa façon de parler : {s['speaks']} Adapte ton ton au sien, sans l'imiter."] if s.get("speaks") else []),
        *([f"À savoir : {s['notes']}"] if s.get("notes") else []),
        f"Notre acheteur, celui qui le rappelle : {b.get('buyer') or 'l’acheteur'}.",
    ]
    pos = b.get("purchaseOrders") or []
    if pos:
        out.append("Ce que nous avons en commande chez lui :")
        out += [f"- commande se terminant par {p['number'][-3:]}, attendue {p['expected']}"
                f"{' (enregistrée, en attente de validation par notre acheteur)' if p.get('toValidate') else ''} : {' ; '.join(p['lines'])}." for p in pos]  # fmt: skip
    else:
        out.append("Aucune commande en cours chez lui.")
    return "\n".join(out)


def build_intake_prompt(brief: dict | None, company: str, trade: str, today_fr: str, products: list[dict]) -> str:
    """The whole system prompt of an inbound order call (brief = None while the caller is not identified).
    Assembled by the call's class: shared voice + the order desk's mission + the caller brief (agent/call_types.py)."""
    from .call_types import OrderDeskCall  # here: call_types imports this module

    state = {"clientId": brief["client"]["id"]} if brief else {}
    return OrderDeskCall(brief, state).system_prompt(company, today_fr, catalogue=products)
