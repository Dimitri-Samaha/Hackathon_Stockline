"""La prise de commande — end-to-end smoke test of the inbound order desk against a running ERP (stdlib only).

    python3 apps/backend/tests/intake_smoke.py [http://localhost:4000]     (or: make smoke-commande)

It RESETS the data pack, plays the order desk's rules (who is calling, stock that can be promised, substitutions,
changes, confirmation, blocked account, minimum order), checks what was written to the ERP, then resets again.
"""

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4000").rstrip("/")
NO_SUBST, EQUIV, BLOCKED, TU = "cli_0013", "cli_0027", "cli_0006", "cli_0029"  # Domaine de Sologne, Volaillerie de Loiret, Saint-Hubert de Tours, Auberge du Lac de Nançay
PAVE = "prd_0018"
failures: list[str] = []


def call(method: str, path: str, body: dict | None = None, actor: str = "voice_agent") -> tuple[int, dict]:
    """As the voice agent by default; actor="user" = a person of the team (the only one who can validate)."""
    req = urllib.request.Request(
        BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"content-type": "application/json", "x-actor": actor, "x-actor-name": "smoke"},
    )  # fmt: skip
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or "null")


def get(path: str, **query) -> dict:
    return call("GET", path + ("?" + urllib.parse.urlencode(query) if query else ""))[1]


def check(label: str, ok: bool, detail: object = "") -> None:
    print(("  ok   " if ok else "  FAIL ") + label + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(label)


def result(answer: dict, product_id: str) -> dict:
    return next((r for r in answer.get("results", []) if r.get("productId") == product_id), {})


call("POST", "/api/admin/reset")
call("POST", "/api/shortages/plan")
today = get("/api/meta")["today"]
tomorrow = get(f"/api/intake/clients/{EQUIV}")["delivery"]["slots"][0]["date"]

print("Qui appelle")
who = get("/api/intake/identify", q="Salut, c'est Monique du Domaine de Sologne, comme d'hab")
check("« Monique du Domaine de Sologne » → Domaine de Sologne", who.get("clientId") == NO_SUBST, who)
who = get("/api/intake/identify", q="Bonjour, le Saint-Hubert de Tours")
check("« le Saint-Hubert de Tours » → le compte bloqué, pas son homonyme", who.get("clientId") == BLOCKED, who)
who = get("/api/intake/identify", q="Bonjour, ici le Cheval Blanc")
check("« le Cheval Blanc » → pas de choix, plusieurs candidats", not who.get("clientId") and len(who["candidates"]) >= 2, who)
who = get("/api/intake/identify", q="Bonjour, je voudrais du faisan de Sologne")
check("une phrase sans nom de client n'identifie personne", not who.get("clientId"), who)

print("Fiche de l'appelant")
brief = get(f"/api/intake/clients/{NO_SUBST}")
check("règles du client (refuse les substitutions, numéro de bon)", {"no_substitution", "quote_bon_number"} <= set(brief["client"]["rules"]), brief["client"]["rules"])
check("panier habituel et phrase d'ouverture", len(brief["usual"]) >= 3 and "Monique" in brief["opening"], brief.get("opening"))
check("première livraison possible : demain", tomorrow > today and brief["delivery"]["slots"][0]["label"].startswith("demain"), brief["delivery"]["slots"][:1])
check("tutoiement repris de la fiche", get(f"/api/intake/clients/{TU}")["opening"].count("salut") == 1)

print("Stock promis avant d'accepter une ligne")
s, a = call("POST", f"/api/intake/clients/{EQUIV}/lines", {"deliveryDate": tomorrow, "items": [{"product": "pavé de cerf", "qty": 5}]})
r = result(a, PAVE)
check("pavé de cerf refusé : l'arrivage de demain est déjà promis", s == 200 and r.get("status") == "unavailable" and not a.get("orderId"), a)
check("client qui accepte un équivalent : substituts proposés avec origine et prix", len(r.get("substitutes") or []) >= 1 and all(x.get("unitPrice") for x in r["substitutes"]), r)
s, a = call("POST", f"/api/intake/clients/{NO_SUBST}/lines", {"deliveryDate": tomorrow, "items": [{"product": "pavé de cerf", "qty": 5}]})
r = result(a, PAVE)
check("client qui refuse les substitutions : aucun substitut", r.get("status") == "unavailable" and not r.get("substitutes") and "refuse toute substitution" in r.get("tell", ""), r)
s, a = call("POST", f"/api/intake/clients/{EQUIV}/lines", {"deliveryDate": tomorrow, "items": [{"product": "bécasse", "qty": 2}, {"product": "du homard", "qty": 1}, {"product": "marcassin entier", "qty": 18}]})
by = {r["asked"]: r["status"] for r in a["results"]}
check("bécasse refusée, homard inconnu, marcassin entier à 48 h", by == {"bécasse": "refused", "du homard": "unknown", "marcassin entier": "too_soon"}, by)
check("rien n'est écrit quand rien n'est possible", not a.get("orderId"), a.get("orderId"))
s, a = call("POST", f"/api/intake/clients/{EQUIV}/lines", {"deliveryDate": today, "items": [{"product": "faisan", "qty": 2}]})
check("pas de livraison aujourd'hui : camions chargés", s == 400 and a["error"]["code"] == "no_delivery", a)

print("Prise de commande, changements, validation")
s, a = call("POST", f"/api/intake/clients/{EQUIV}/lines", {"deliveryDate": tomorrow, "items": [{"product": "civet de sanglier", "qty": 4}, {"product": "filet de chevreuil", "qty": 3}]})
oid = a.get("orderId")
order = get(f"/api/orders/{oid}") if oid else {}
check("deux lignes écrites dans un brouillon de l'agent vocal", order.get("status") == "draft" and order.get("source") == "voice_agent" and len(order.get("lines", [])) == 2, order.get("status"))
s, a = call("POST", f"/api/intake/clients/{EQUIV}/change", {"orderId": oid, "product": "le civet", "qty": 6})
check("« le civet » : 6 kg au lieu de 4", a.get("changed") and any(l["qty"] == 6 for l in a["order"]["lines"]), a)
s, a = call("POST", f"/api/intake/clients/{EQUIV}/change", {"orderId": oid, "product": "sanglier", "qty": 60000})
check("quantité impossible : la ligne ne bouge pas", a.get("changed") is False and any(l["qty"] == 6 for l in a["order"]["lines"]), a)
s, a = call("POST", f"/api/intake/clients/{EQUIV}/change", {"orderId": oid, "product": "civet de sanglier", "replaceWith": "civet de chevreuil"})
names = [l["name"] for l in a.get("order", {}).get("lines", [])]
check("« finalement du chevreuil à la place »", a.get("changed") and "civet de chevreuil" in names and "civet de sanglier" not in names, names)
s, a = call("POST", f"/api/intake/clients/{EQUIV}/change", {"orderId": oid, "product": "civet", "replaceWith": "pavé de cerf"})
names = [l["name"] for l in a.get("order", {}).get("lines", [])]
check("remplacement par un produit en rupture : refusé, l'ancienne ligne reste", a.get("changed") is False and "civet de chevreuil" in names, a)
s, a = call("POST", f"/api/intake/clients/{EQUIV}/change", {"orderId": oid, "product": "filet de chevreuil", "remove": True})
check("ligne retirée", a.get("changed") and len(a["order"]["lines"]) == 1, a)
s, a = call("POST", f"/api/intake/clients/{EQUIV}/confirm", {"orderId": oid})
order = get(f"/api/orders/{oid}")
check("commande enregistrée « à valider » : l'agent vocal ne confirme pas", a.get("recorded") and a.get("toValidate") and not a.get("confirmed")
      and order["status"] == "to_validate" and not order.get("routeRunId"), a)
check("résumé à relire au client : en attente de validation, il sera prévenu", all(w in a.get("summary", "") for w in ("demain", "attente de validation", "prévenu")), a.get("summary"))
s, x = call("POST", f"/api/orders/{oid}/validate")
check("l'agent vocal ne peut pas valider (409)", s == 409 and x["error"]["code"] == "human_validation_required", x)
s, x = call("POST", f"/api/intake/clients/{EQUIV}/lines", {"items": [{"product": "faisan prêt à cuire", "qty": 1}]})
check("rappel avant validation : l'ajout va sur la commande à valider", x.get("orderId") == oid and x["order"]["status"] == "to_validate" and len(x["order"]["lines"]) == 2, x.get("order"))
s, x = call("POST", f"/api/intake/clients/{EQUIV}/change", {"orderId": oid, "product": "faisan", "remove": True})
s, x = call("POST", f"/api/orders/{oid}/validate", actor="user")
check("une personne valide : confirmée, tournée attribuée", s == 200 and x["status"] == "confirmed" and bool(x.get("routeRunId")) and bool(x.get("validatedAt")), x.get("status"))
events = get(f"/api/clients/{EQUIV}/events")
events = events["items"] if isinstance(events, dict) else events
check("… et le client est à prévenir (ligne ouverte dans son historique)", any(e["title"].startswith("À prévenir : commande validée") and e.get("status") == "open" for e in events), [e["title"] for e in events[:3]])
s, a = call("POST", f"/api/intake/clients/{EQUIV}/lines", {"items": [{"product": "faisan prêt à cuire", "qty": 2}]})
order = get(f"/api/orders/{oid}")
check("rappel : l'ajout va sur la commande déjà validée", a.get("orderId") == oid and len(a["order"]["lines"]) == 2, a.get("orderId"))
check("… appliqué, et la commande est marquée « modification à valider »", order["status"] == "confirmed" and len(a["order"].get("pendingChanges") or []) == 1
      and bool((order.get("pendingValidation") or {}).get("before")), order.get("pendingValidation"))
s, a = call("POST", f"/api/intake/clients/{EQUIV}/confirm", {"orderId": oid})
check("résumé : modification en attente de validation", a.get("toValidate") and not a.get("confirmed") and "Modification enregistrée" in a.get("summary", ""), a.get("summary"))
s, x = call("POST", f"/api/orders/{oid}/reject", {"reason": "plus de faisan"}, actor="user")
check("une personne refuse la modification : la commande revient à une ligne", s == 200 and len(x["lines"]) == 1 and not x.get("pendingValidation") and x["status"] == "confirmed", x.get("lines"))
s, a = call("POST", f"/api/intake/clients/{EQUIV}/change", {"cancel": True})
order = get(f"/api/orders/{oid}")
check("annulation de la commande par téléphone : appliquée, à valider", a.get("cancelled") and order["status"] == "cancelled" and bool(order.get("pendingValidation")), a)
s, x = call("POST", f"/api/orders/{oid}/reject", actor="user")
check("une personne refuse l'annulation : la commande revient, confirmée et sur sa tournée", s == 200 and x["status"] == "confirmed" and bool(x.get("routeRunId")) and not x.get("pendingValidation"), x.get("status"))
s, x = call("POST", f"/api/orders/{oid}/cancel", actor="user")

print("Ce qui attend la validation compte pour les promesses")
calls = {(c.get("client") or c.get("supplier"))["name"]: c for c in get("/api/calls")}
sup_call = next(c for c in calls.values() if c["kind"] == "supplier" and c["productId"] == PAVE)
later = next(sl["date"] for sl in get(f"/api/intake/clients/{EQUIV}")["delivery"]["slots"] if sl["date"] > tomorrow)
arrives = next(sl["date"] for sl in get(f"/api/intake/clients/{EQUIV}")["delivery"]["slots"] if sl["date"] >= tomorrow)
before = get("/api/intake/product", q=PAVE, clientId=EQUIV, date=later).get("available", 0)
s, a = call("POST", f"/api/calls/{sup_call['id']}/supplier-answer", {"confirmedQty": sup_call["asks"].get("confirmQty") or 50, "date": tomorrow, "extraQty": 90, "extraDate": arrives, "price": 25})
po_id = (a.get("call", {}).get("outcome") or {}).get("extraPurchaseOrderId")
after = get("/api/intake/product", q=PAVE, clientId=EQUIV, date=later).get("available", 0)
check("un fournisseur promet 90 kg au téléphone : bon d'achat « à valider », déjà compté dans ce qu'on peut promettre",
      s == 200 and get(f"/api/purchase-orders/{po_id}").get("status") == "to_validate" and after >= before + 20, (before, after))
qty = min(30, after)
s, a = call("POST", f"/api/intake/clients/{EQUIV}/lines", {"deliveryDate": later, "items": [{"product": PAVE, "qty": qty}]})
first = a.get("orderId")
check("un client peut alors commander dessus", result(a, PAVE).get("status") == "added", a.get("results"))
s, a = call("POST", f"/api/intake/clients/{EQUIV}/confirm", {"orderId": first})
check("sa commande attend la validation elle aussi", a.get("toValidate") and get(f"/api/orders/{first}")["status"] == "to_validate", a.get("summary"))
s, rec = call("POST", "/api/call-records", {"key": "smoke-desk", "partyType": "client", "partyId": EQUIV, "direction": "inbound", "purpose": "order", "orderId": first,
                                           "turns": [{"speaker": "them", "text": "Bonjour, du pavé de cerf."}], "actions": [{"tool": "order_add", "ok": True}, {"tool": "stock_price", "ok": True}]})  # fmt: skip
sheet = get(f"/api/call-sheets/{rec['id']}")
rows = {r["label"]: r["value"] for r in sheet.get("rows", [])}
check("fiche récapitulative d'une prise de commande : six lignes fixes, la commande et sa validation lues dans l'ERP",
      sheet.get("kind") == "order" and list(rows) == ["Commande", "Lignes", "Refusé par l'ERP", "Transmis à l'équipe", "Validation", "Suite à donner"]
      and rows["Validation"] == "Commande à valider" and rows["Refusé par l'ERP"] == "—" and "CMD-" in rows["Commande"], rows)
check("… importance calculée (à valider), et en bas ce qui n'est pas sur la fiche", sheet["importance"]["level"] in ("normale", "haute")
      and "à valider par l'équipe" in sheet["importance"]["reasons"] and any("question(s) de stock" in n for n in sheet.get("notes", [])), sheet.get("importance"))
left = get("/api/intake/product", q=PAVE, clientId=NO_SUBST, date=later).get("available", 0)
check("… et elle compte : le client suivant ne se voit pas promettre les mêmes kilos", abs(left - (after - qty)) < 0.6, (after, qty, left))
s, x = call("POST", f"/api/purchase-orders/{po_id}/reject", {"reason": "trop cher"}, actor="user")
gone = get("/api/intake/product", q=PAVE, clientId=NO_SUBST, date=later).get("available", 0)
check("l'acheteur refuse le bon d'achat : annulé, la promesse suivante retombe", s == 200 and x["status"] == "cancelled" and gone <= max(0, before - qty) + 1e-6, (before, left, gone))

print("Règles de la maison")
s, a = call("POST", f"/api/intake/clients/{BLOCKED}/lines", {"items": [{"product": "faisan", "qty": 2}]})
check("compte bloqué : commande refusée par l'ERP", s == 409 and a["error"]["code"] == "client_blocked", a)
s, a = call("POST", f"/api/intake/clients/{BLOCKED}/handover", {"topic": "blocked_account", "note": "veut 2 faisans pour demain"})
check("message transmis à la comptabilité", a.get("noted") and "comptabilité" in a.get("who", ""), a)
quiet = next(  # an active client outside Paris with no order in progress
    c["clientId"] for c in get("/api/intake/callers")
    if c["status"] == "active" and (b := get(f"/api/intake/clients/{c['clientId']}")) and not b["orders"] and b["delivery"]["minimumHt"] == 120
    and b["delivery"]["slots"][0]["date"] == tomorrow
)  # fmt: skip
s, a = call("POST", f"/api/intake/clients/{quiet}/lines", {"deliveryDate": tomorrow, "items": [{"product": "faisan prêt à cuire", "qty": 1}]})
small = a.get("orderId")
check("sous le minimum de commande : signalé avant la validation", bool((a.get("order") or {}).get("belowMinimum")), a.get("order"))
s, a = call("POST", f"/api/intake/clients/{quiet}/confirm", {"orderId": small})
check("enregistrée avec 18 € de frais de port notés sur la commande", a.get("recorded") and a.get("deliveryFee") == 18 and "Frais de port" in (get(f"/api/orders/{small}").get("note") or ""), a)
info = get("/api/intake/product", q="lièvre", clientId=NO_SUBST)
check("« vous avez du lièvre ? » : zéro, avec la raison de l'ERP", info.get("found") and info.get("available") == 0 and "Raison" in info.get("tell", ""), info)

print("Reconnaissance de l'appelant à son numéro")
people = get("/api/intake/callers")
multi = next(c for c in people if c["type"] == "client" and len(c["contacts"]) > 1)
second = multi["contacts"][1]
who = get("/api/intake/identify", phone=second["phone"].replace(" ", ""))
check("un numéro → le bon contact du bon client, quelle que soit l'écriture", who.get("clientId") == multi["clientId"] and who.get("contact") == second["name"], who)
b = get(f"/api/intake/clients/{multi['clientId']}", contact=second["name"], number=second["phone"])
check("l'agent salue la personne qui appelle, pas le premier contact", second["name"].split()[0] in b["opening"] and b["client"]["contact"] == second["name"], b.get("opening"))
check("numéro inconnu : personne, l'agent demandera", get("/api/intake/identify", phone="06 00 00 00 00") == {}, "")
vouvoie = next(  # « tu » is between two people: the vendeuse who says « vous » is not tutoyée because her boss is
    (c, p) for c in people if c["type"] == "client"
    for p in c["contacts"][1:] if "vouvoie" in (get(f"/api/intake/clients/{c['clientId']}", contact=p["name"])["client"].get("speaks") or "")
)
b = get(f"/api/intake/clients/{vouvoie[0]['clientId']}", contact=vouvoie[1]["name"])
check("le tutoiement est celui de la personne, pas de l'entreprise", b["client"]["register"] == "vous" and "bonjour" in b["opening"], b.get("opening"))
sup = next(c for c in people if c["type"] == "supplier" and c["contacts"])
who = get("/api/intake/identify", phone=sup["contacts"][0]["phone"])
check("un fournisseur est reconnu aussi", who.get("supplierId") == sup["supplierId"], who)
sb = get(f"/api/intake/suppliers/{sup['supplierId']}", contact=who.get("contact"))
check("fiche fournisseur : l'acheteur à prévenir et la phrase d'accueil", bool(sb.get("buyer")) and "bonjour" in sb.get("opening", ""), sb.get("opening"))
s, a = call("POST", f"/api/intake/suppliers/{sup['supplierId']}/message", {"subject": "delivery", "message": "livre jeudi au lieu de mercredi"})
check("message d'un fournisseur noté pour l'acheteur", s == 200 and a.get("noted"), a)
for sentence in ("Bonjour, je vous appelle pour une livraison.", "Vous avez du lièvre ?", "Passez-moi Sandrine.", "Les chasseurs m'ont demandé un civet."):
    check(f"« {sentence} » n'identifie personne", not get("/api/intake/identify", q=sentence).get("clientId"), get("/api/intake/identify", q=sentence))
who = get("/api/intake/identify", q=f"c'est {second['name'].split()[0]}, de {multi['name']}")
check("« c'est X, de telle maison » : le client et la personne qui parle", who.get("clientId") == multi["clientId"] and who.get("contact") == second["name"], who)
check("« c'est le Rendez-vous des Chasseurs » identifie", get("/api/intake/identify", q="c'est le Rendez-vous des Chasseurs").get("name") == "Le Rendez-vous des Chasseurs", "")

call("POST", "/api/admin/reset")
call("POST", "/api/shortages/plan")
print(f"\n{'OK' if not failures else 'ÉCHEC'} — {len(failures)} échec(s)" + (": " + "; ".join(failures) if failures else ""))
sys.exit(1 if failures else 0)
