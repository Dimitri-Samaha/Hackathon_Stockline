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


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(
        BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"content-type": "application/json", "x-actor": "voice_agent", "x-actor-name": "smoke"},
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
check("commande confirmée dans l'ERP, tournée attribuée", a.get("confirmed") and order["status"] == "confirmed" and bool(order.get("routeRunId")), a)
check("résumé à relire au client", "demain" in a.get("summary", ""), a.get("summary"))
s, a = call("POST", f"/api/intake/clients/{EQUIV}/lines", {"items": [{"product": "faisan prêt à cuire", "qty": 2}]})
check("rappel : l'ajout va sur la commande déjà confirmée", a.get("orderId") == oid and len(a["order"]["lines"]) == 2, a.get("orderId"))
s, a = call("POST", f"/api/intake/clients/{EQUIV}/change", {"cancel": True})
check("annulation de la commande", a.get("cancelled") and get(f"/api/orders/{oid}")["status"] == "cancelled", a)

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
check("validée avec 18 € de frais de port notés sur la commande", a.get("confirmed") and a.get("deliveryFee") == 18 and "Frais de port" in (get(f"/api/orders/{small}").get("note") or ""), a)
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
