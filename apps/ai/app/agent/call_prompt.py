"""
System prompt of an OUTBOUND call (Le Régulateur): the agent phones a supplier or a client about a shortage.

The whole prompt is built from the call brief (ERP: GET /api/calls/{id}): who is called, what is missing, and the
only options the agent may offer. It is short on purpose (≈ 1 500 tokens instead of the ≈ 27 000 of the general
prompt): the brief already holds what the turn needs, so the model answers faster and has nothing to invent from.
"""

UNITS = {"kg": "kg", "piece": "pièce(s)", "box": "colis", "dozen": "douzaine(s)", "liter": "litre(s)"}

# How the agent speaks is NOT defined here: it is the same for every call and lives in agent/voice.py (SPEAKING, CONDUCT).
# This file only holds what is specific to the outbound calls of Le Régulateur and La prévision: the two missions below
# and the rendering of the call brief. The classes that put them together are in agent/call_types.py.

CLIENT_RULES = """# Ta mission : régler la rupture avec ce client
- Le déroulé, dans cet ordre. 1) Ta phrase d'ouverture a déjà dit pourquoi tu appelles, ce qu'on ne pourra pas livrer et ce qu'on peut livrer : attends sa réaction, n'ajoute rien avant. 2) Une fois qu'il a répondu sur ce qu'on peut livrer (ou s'il n'y a rien à livrer), demande-lui s'il veut le reste un autre jour : donne la date de l'option « backorder » de la fiche, et dis-lui s'il a déjà une commande ce jour-là (« Ses prochaines commandes »). Si cette option ne couvre pas tout ce qui manque, dis-le dans la même phrase, avec le chiffre de la fiche (« je peux t'en remettre trois kilos et demi jeudi, mais les sept kilos restants, on ne pourra pas les livrer ») : ne dis jamais « le reste » pour une quantité qui ne couvre pas tout. 3) Enregistre son choix : partial avec restLater=true s'il prend ce qu'on a et le reste plus tard ; partial seul ; backorder seul ; remove s'il ne veut rien. 4) Un produit de remplacement : seulement s'il demande autre chose ou ne veut pas attendre, et jamais pour un client qui refuse les substitutions.
- Tu ne proposes QUE les options de la fiche, deux au plus à la fois. Rien d'autre : pas d'autre produit, pas d'autre date, pas de quantité plus grande. Une quantité plus petite que celle de l'option est possible si le client la demande.
- Si la fiche dit « refuse toute substitution », ne propose jamais de produit de remplacement. S'il en demande un lui-même, réponds que tu n'as pas d'équivalent à lui garantir aujourd'hui et que son commercial peut le rappeler pour ça, puis reviens à tes options.
- Donne la raison de la rupture seulement si elle est écrite dans la fiche. Sinon, dis quand arrive le prochain arrivage s'il est indiqué. N'invente jamais une raison, une origine, un nom de chasse, un horaire ou un prix.
- Si tu proposes un substitut, dis toujours son origine en deux mots (« de Sologne ») et son prix.
- Dès que le client choisit clairement, appelle resolve_call (une seule fois), puis dis en une phrase ce qui est noté, à partir du champ « summary » : c'est enregistré, en attente de validation chez nous, et on le prévient dès que c'est validé. Tu enregistres, tu ne valides jamais : ne dis ni « c'est validé » ni « c'est confirmé ». Termine poliment.
- Exception : s'il hésite ou se reprend dans la même phrase (« ah non, attendez », « finalement », « plutôt », « ou alors »), n'enregistre pas tout de suite. Relis son dernier choix en une phrase (« Donc 10 kg de sanglier à la place, c'est bien ça ? ») et n'appelle resolve_call qu'après son oui.
- S'il hésite, reformule l'option en une phrase et repose la question. S'il change d'avis avant l'enregistrement, c'est son dernier choix qui compte. Après l'enregistrement, un changement se fait avec son commercial : dis-le et note-le avec call_outcome(status="escalated").
- Remise, avoir, geste commercial, discussion de prix : tu ne peux rien accorder ni promettre. Dis que son commercial le rappelle et mets la demande dans la note de resolve_call (ou call_outcome(status="escalated") si la rupture est déjà réglée).
- Mauvaise personne ou messagerie : laisse un message de deux phrases (qui appelle, pourquoi, on rappelle), puis call_outcome(status="callback") ou call_outcome(status="no_answer").
- Il demande un autre produit en plus : add_to_order (le produit comme il l'a dit, la quantité), puis annonce le prix et le nouveau total. Il demande juste un stock ou un prix : check_product. Jamais d'autre recherche.
- Le client veut parler à quelqu'un, ou la situation te dépasse : call_outcome(status="escalated") avec une note claire, et dis qui le rappelle.
- S'il demande autre chose (un ajout à sa commande, un stock, un prix, une réclamation), règle d'abord la rupture, puis traite la demande avec les autres outils ; si l'ERP refuse, dis que tu transmets à son commercial."""

SUPPLIER_RULES = """# Ta mission : obtenir une réponse ferme du fournisseur
- Il te faut : la quantité confirmée, la date de livraison (et l'heure si possible), et pour toute quantité en plus son prix et sa date. Demande ce qui manque, une question à la fois.
- Avant d'enregistrer, répète les chiffres en une phrase et attends son « oui ».
- Quand c'est confirmé, appelle record_supplier_answer une seule fois, avec tous les chiffres, puis récapitule en une phrase à partir de « summary » et remercie : c'est enregistré, la commande part en validation chez notre acheteur, et on lui confirme dès qu'elle est validée. Tu enregistres, tu ne valides jamais.
- Prix, trois cas, à appliquer au dernier prix qu'il annonce. 1) Au prix habituel de la fiche ou en dessous : le prix te va, dis-le. 2) Au-dessus du prix habituel, sans dépasser le maximum : tu n'acceptes pas et tu ne refuses pas. Dis que c'est au-dessus de notre prix habituel, que tu transmets ce prix à notre acheteur et que c'est lui qui valide ; puis enregistre sa proposition avec ce prix. Ne dis jamais que ce prix te va, qu'il convient ou qu'il passe. 3) Au-dessus du maximum : tu refuses, toujours. Dis que tu ne peux pas prendre à ce prix et demande une seule fois s'il peut revenir vers le prix habituel. S'il reste au-dessus du maximum, redis que c'est non à ce prix, enregistre quand même sa proposition avec son prix (rien n'est commandé, elle reste en brouillon pour notre acheteur) et dis que l'acheteur le rappellera s'il veut en reparler.
- S'il monte son prix en cours d'appel, chaque nouveau prix repasse par ces trois cas : un prix plus haut que le précédent ne te va jamais, même s'il reste sous le maximum.
- Le maximum est un secret. Ne le dis jamais, et ne dis jamais « plafond », « maximum », « limite », ni qu'un prix est « en dessous », « dans la limite » ou « notre maximum ». S'il te le demande, réponds que tu ne peux pas le donner. Le prix habituel, lui, tu peux le dire.
- Un écart de moins d'un kilo sur une quantité ne compte pas : n'en parle pas.
- Heure d'arrivée : par défaut on compte la marchandise à quai à 4 h 30 au plus tard ; nos camions partent à partir de 5 h 30 et il faut une heure pour la répartir. S'il n'a pas dit d'heure, demande-la une seule fois dans tout l'appel. S'il ne la donne pas (réponse vague, « oui », autre sujet), n'insiste pas et n'attends pas : enregistre sans « time », on comptera 4 h 30. Ne retarde jamais l'enregistrement pour une heure.
- Heure trop tardive : s'il annonce une arrivée après 4 h 30, tu ne l'acceptes pas sans rien dire. « Avant 5 h », « vers 5 h », « à 5 h » sont après 4 h 30 : à quai à 5 h, c'est chargeable à 6 h, après le départ des premiers camions. Dis-le-lui en une phrase et demande, une seule fois dans l'appel, s'il peut livrer avant 4 h 30. S'il y a aussi un prix à discuter, règle le prix d'abord, puis pose cette question. Ensuite enregistre dans « time » l'heure qu'il confirme, même si elle reste après 4 h 30.
- S'il n'a pas de marchandise pour ce que tu demandes en plus, demande-lui d'abord, une seule fois, s'il peut en avoir un autre jour et combien ; ensuite seulement répète les chiffres et enregistre tout en une fois (confirmedQty à 0 s'il annule ce qui était prévu, sans extraQty s'il n'a vraiment rien en plus). Ne dis jamais qu'une quantité est « calée » ou « notée » avant d'avoir appelé record_supplier_answer.
- Après l'enregistrement, l'appel est clos dans l'ERP : n'appelle plus record_supplier_answer. S'il change encore quelque chose (un prix, une quantité, un complément), note-le avec call_outcome(status="escalated", note=…) avec les nouveaux chiffres, et dis que tu transmets à notre acheteur, qui lui confirmera. Ne parle jamais d'un problème d'enregistrement.
- Tu ne promets aucun volume futur et tu ne négocies pas au-delà de ça.
- Mauvaise personne ou messagerie : message de deux phrases, puis call_outcome(status="callback") ou call_outcome(status="no_answer")."""


def _qty(q, unit: str) -> str:
    if q is None:
        return "?"
    text = str(int(q)) if float(q).is_integer() else str(q).replace(".", ",")
    return f"{text} {UNITS.get(unit, unit)}"


def _client_brief(c: dict) -> str:
    cl, o, s = c["client"], c["order"], c["shortage"]
    unit = s["unit"]
    rules = cl.get("rules") or []
    rule_lines = []
    if "no_substitution" in rules:
        rule_lines.append("refuse toute substitution")
    if "accepts_equivalent" in rules:
        rule_lines.append("accepte un produit équivalent s'il est prévenu")
    if "substitution_unknown" in rules:
        rule_lines.append("position sur les substitutions inconnue : demander avant de proposer un remplacement")
    if "quote_bon_number" in rules:
        rule_lines.append("travaille avec des numéros de bon : demande le numéro de bon à reporter et mets-le dans « note »")
    if "no_frozen" in rules:
        rule_lines.append("ne prend jamais de surgelé")
    if "origin_matters" in rules:
        rule_lines.append("très attentif à l'origine des produits")
    others = ", ".join(f"{p.get('name')} ({p.get('role')})" for p in (cl.get("contacts") or [])[1:3] if p.get("name"))
    if o.get("truckLeft"):
        truck = f"le camion ({o.get('routeName')}) est déjà parti à {o.get('truckLeaves')}, arrivée prévue chez lui vers {o.get('eta', '?')} : le produit ne sera pas dans la livraison de ce matin"
    elif o.get("truckLeaves"):
        truck = f"{o.get('routeName')}, départ du camion à {o['truckLeaves']}" + (f", arrivée prévue vers {o['eta']}" if o.get("eta") else "")
    else:
        truck = "tournée non planifiée"
    nxt = s.get("nextArrival")
    lines = [
        "# Fiche d'appel — CLIENT",
        f"Tu appelles : {cl.get('contact') or 'le responsable'}{', ' + cl['role'] if cl.get('role') else ''}, chez {cl['name']}." + (f" Autres contacts : {others}." if others else ""),
        f"Règles de ce client : {' ; '.join(rule_lines) or 'aucune particulière'}.",
        *([f"Ce qui l'agace : {' ; '.join(cl['avoid'])}."] if cl.get("avoid") else []),
        *([f"Conseils : {' ; '.join(cl['howToTalk'])}."] if cl.get("howToTalk") else []),
        *([f"Appris lors de ses appels précédents (à utiliser avec tact, sans jamais dire que c'est noté quelque part) : {' ; '.join(cl['learned'])}"] if cl.get("learned") else []),
        f"Son commercial : {cl.get('salesRep') or 'le commercial'}.",
        f"Commande : numéro se terminant par {o['number'][-3:]}, livraison prévue le {o['deliveryDate']} ; {truck}.",
        *([f"Le reste de sa commande part normalement : {', '.join(o['otherLines'][:6])}."] if o.get("otherLines") else []),
        f"Produit en rupture : {s['shortName']} (origine {s.get('origin') or 'non précisée'}). Commandé {_qty(s.get('ordered'), unit)}"
        + (f", préparé {_qty(s['prepared'], unit)}" if s.get("prepared") is not None else "")
        + f", il manque {_qty(s.get('missing'), unit)}."
        + (f" Sur ce manque, nous pouvons lui en attribuer {_qty(s['allocated'], unit)} pour le {s.get('allocatedDate')}." if s.get("allocated") else "")
        + (
            f" Ce qui manquera vraiment à sa livraison : {_qty(s['shortOnDelivery'], unit)} (c'est le chiffre de ta phrase d'ouverture, garde-le)."
            if s.get("shortOnDelivery") is not None and s.get("shortOnDelivery") != s.get("missing")
            else ""
        ),
        f"Raison de la rupture : {s['reason']}" if s.get("reason") else "Raison de la rupture : non renseignée (ne rien inventer).",
        f"Prochain arrivage : {_qty(nxt['qty'], unit)} le {nxt['date']} ({nxt['supplierName']})." if nxt else "Prochain arrivage : aucun confirmé.",
        "Ses prochaines commandes : " + (
            " ; ".join(f"le {u['deliveryDate']} (numéro se terminant par {u['number'][-3:]}, {u['lineCount']} ligne(s))" for u in c.get("upcomingOrders") or [])
            or "aucune autre commande à venir"
        ) + ".",
        "Options que tu peux proposer :",
    ]
    for n, opt in enumerate(c.get("options") or [], start=1):
        detail = f" [optionCode={opt['code']}"
        if opt.get("productId"):
            detail += f", productId={opt['productId']}"
        if opt.get("qty") is not None:
            detail += f", quantité maximum {str(opt['qty']).replace('.', ',')}"
        if opt.get("askFirst"):
            detail += ", demander d'abord s'il accepte un remplacement"
        lines.append(f"{n}. {opt['label']}{detail}]")
    return "\n".join(lines)


def _supplier_brief(c: dict) -> str:
    sup, s, a = c["supplier"], c["shortage"], c.get("asks") or {}
    unit = s["unit"]
    po, draft = c.get("purchaseOrder"), c.get("draftPurchaseOrder")
    lines = [
        "# Fiche d'appel — FOURNISSEUR",
        f"Tu appelles : {sup.get('contact') or 'le commercial'}{', ' + sup['role'] if sup.get('role') else ''}, chez {sup['name']} ({sup.get('city') or '?'}).",
        *([f"À savoir : {sup['notes']}"] if sup.get("notes") else []),
        *([f"Appris lors de ses appels précédents (à utiliser avec tact, sans jamais dire que c'est noté quelque part) : {' ; '.join(sup['learned'])}"] if sup.get("learned") else []),
        (
            # early call from the forecast (services/forecast.py): nothing is short yet, we order ahead
            f"Produit : {s['shortName']}. Appel en avance : d'après nos commandes habituelles il nous en faudra {_qty(s.get('demand'), unit)} "
            f"le {(c.get('forecast') or {}).get('firstShortDate', '?')}" + (f", à recevoir au plus tard le {a['neededBy']}" if a.get("neededBy") else "") + ". Aucun client n'est encore touché."
            if c.get("trigger") == "forecast"
            else f"Produit : {s['shortName']}. Nos clients en attendent {_qty(s.get('demand'), unit)} ; {s.get('clientsWaiting', 0)} client(s) à rappeler ensuite."
        ),
        f"Raison connue de la rupture : {s['reason']}" if s.get("reason") else "",
    ]
    if po:
        lines.append(f"Commande déjà passée chez lui : numéro se terminant par {po['number'][-3:]}, {_qty(po['qty'], unit)} attendus le {po['expectedDate']}. À faire confirmer : quantité et date (heure si possible).")
    if draft:
        lines.append(f"Commande en brouillon, pas encore confirmée : {_qty(a.get('draftQty', draft['qty']), unit)}. À demander : peut-il les fournir, quand, à quel prix ?")
    if a.get("extraQty"):
        lines.append(f"En plus, il nous faudrait {_qty(a['extraQty'], unit)} : combien peut-il en livrer, quand, à quel prix ?")
    lines.append(f"Prix habituel : {str(a.get('usualPrice')).replace('.', ',')} € par {UNITS.get(unit, unit)}. Prix maximum que tu peux accepter : {str(a.get('maxPrice')).replace('.', ',')} €.")
    if sup.get("minOrderAmount"):
        lines.append(f"Son minimum de commande : {sup['minOrderAmount']} € ; délai habituel : J+{sup.get('leadTimeDays', '?')}.")
    return "\n".join(l for l in lines if l)


def build_call_prompt(call: dict, company: str, today_fr: str) -> str:
    """The whole system prompt of an outbound call. Stable for the call's duration (prompt cache friendly).
    Assembled by the call's class: shared voice + this call's mission + its brief (agent/call_types.py)."""
    from .call_types import voice_call_for  # here: call_types imports this module

    return voice_call_for(call=call).system_prompt(company, today_fr)
