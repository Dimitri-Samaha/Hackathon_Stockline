"""Le Régulateur — end-to-end smoke test against a running ERP (stdlib only).

    python3 apps/backend/tests/regulateur_smoke.py [http://localhost:4000]     (or: make smoke)

It RESETS the data pack, plays one full shortage (supplier call, re-plan, client calls), checks what was
written to the ERP, then resets again. Run it after every backend change.
"""

import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4000").rstrip("/")
PAVE, CEPE = "prd_0018", "prd_0038"
failures: list[str] = []


def call(method: str, path: str, body: dict | None = None, actor: str = "voice_agent") -> tuple[int, object]:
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


def check(label: str, ok: bool, detail: object = "") -> None:
    print(("  ok   " if ok else "  FAIL ") + label + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(label)


def by_name() -> dict[str, dict]:
    return {(c.get("client") or c.get("supplier"))["name"]: c for c in call("GET", "/api/calls")[1]}


call("POST", "/api/admin/reset")
status, shortages = call("GET", "/api/shortages")
names = {s["productId"]: s for s in shortages}
check("two short products detected (pavé de cerf, cèpes)", status == 200 and set(names) == {PAVE, CEPE}, list(names))
check("pavé de cerf: 5 affected orders, 50 kg incoming", len(names[PAVE]["lines"]) == 5 and names[PAVE]["supply"] == 50, names[PAVE]["supply"])

status, _ = call("POST", "/api/shortages/plan")
calls = by_name()
check("plan builds 9 calls (2 suppliers, 7 clients)", status == 200 and len(calls) == 9, len(calls))
domaine, loiret, marco = calls["Domaine de Sologne"], calls["La Volaillerie de Loiret"], calls["L'Atelier de Marco"]
check("a client who refuses substitutions is never offered one", all(o["code"] != "substitute" for o in domaine["options"] + marco["options"]))
check("a client who accepts equivalents is offered one", any(o["code"] == "substitute" for o in loiret["options"]))
check("Paris truck already left, Sologne truck not yet", marco["order"]["truckLeft"] and not domaine["order"]["truckLeft"])
check("every brief has an opening sentence", all(c.get("opening") for c in calls.values()))

sup = calls["Venaisons d'Europe Import"]
status, res = call("POST", f"/api/calls/{sup['id']}/supplier-answer", {"confirmedQty": 50, "date": "2026-11-25", "extraQty": 30, "price": 25.5})
check("supplier answer accepted, extra purchase order recorded", status == 200 and res["call"]["status"] == "done" and "extraPurchaseOrderId" in res["call"]["outcome"], res)
extra_po = res["call"]["outcome"].get("extraPurchaseOrderId") if status == 200 else None
po = call("GET", f"/api/purchase-orders/{extra_po}")[1] if extra_po else {}
check("the voice agent does not send it: purchase order « à valider », the summary says so", po.get("status") == "to_validate" and res["call"]["outcome"].get("toValidate")
      and "à valider" in res["call"]["outcome"]["summary"], (po.get("status"), res["call"]["outcome"].get("summary")))
check("supply is now 80 kg: what waits for validation already counts", res["shortage"]["supply"] == 80, res["shortage"]["supply"])

status, res = call("POST", f"/api/calls/{sup['id']}/supplier-answer", {"confirmedQty": 50})
check("a closed call cannot be answered twice (409)", status == 409, status)

status, res = call("POST", f"/api/calls/{marco['id']}/resolve", {"optionCode": "substitute"})
check("an option that was not offered is refused (400)", status == 400 and res["error"]["code"] == "option_not_offered", res)

status, res = call("POST", f"/api/calls/{domaine['id']}/resolve", {"optionCode": "backorder"})
back = res["call"]["outcome"] if status == 200 else {}
check("back-order created for Domaine de Sologne", status == 200 and back.get("backorderOrderId"), res)
if back.get("backorderOrderId"):
    order = call("GET", f"/api/orders/{back['backorderOrderId']}")[1]
    check("back-order recorded « à valider », at the client's negotiated price", order["status"] == "to_validate" and order["lines"][0]["unitPrice"] == domaine["order"]["unitPrice"], (order["status"], order["lines"]))
    check("the summary read to the client says it waits for validation and that he will be told", "attente de validation" in back.get("summary", "") and "prévenu" in back.get("summary", ""), back.get("summary"))
check("the open complaint was resolved", bool(back.get("clientEventIds")))

sub = next(o for o in loiret["options"] if o["code"] == "substitute")
status, res = call("POST", f"/api/calls/{loiret['id']}/resolve", {"optionCode": "substitute", "productId": sub["productId"], "qty": 10})
lines = res["order"]["lines"] if status == 200 else []
check("substitute added to a prepared order", status == 200 and any(l.get("substituteFor") == PAVE and l.get("preparedQty") == 10 for l in lines), res)
changed = res["order"] if status == 200 else {}
check("… applied, the order stays prepared and is marked « modification à valider »", changed.get("status") == "prepared" and len((changed.get("pendingValidation") or {}).get("changes") or []) == 1, changed.get("pendingValidation"))

# ── The voice agent records, a person validates.
if back.get("backorderOrderId") and extra_po and changed:
    bid = back["backorderOrderId"]
    status, res = call("POST", f"/api/orders/{bid}/validate")
    check("the voice agent cannot validate an order (409)", status == 409 and res["error"]["code"] == "human_validation_required", res)
    status, res = call("POST", f"/api/orders/{bid}/confirm")
    check("… and its « confirm » leaves it « à valider »", status == 200 and res["status"] == "to_validate", res.get("status"))
    listed = call("GET", "/api/orders?status=to_validate&limit=50", actor="user")[1]
    ids = {o["id"] for o in (listed["items"] if isinstance(listed, dict) else listed)}
    check("« à valider » lists the new order and the validated one the agent changed", {bid, changed["id"]} <= ids, len(ids))
    status, res = call("POST", f"/api/orders/{bid}/validate", actor="user")
    check("a person validates: confirmed, on a route", status == 200 and res["status"] == "confirmed" and bool(res.get("routeRunId")) and bool(res.get("validatedAt")), res.get("status"))
    events = call("GET", f"/api/clients/{domaine['client']['id']}/events", actor="user")[1]
    events = events["items"] if isinstance(events, dict) else events
    check("… and the client is to be told (open line in his history)", any(e["title"].startswith("À prévenir : commande validée") and e.get("status") == "open" for e in events), [e["title"] for e in events[:3]])
    status, res = call("POST", f"/api/purchase-orders/{extra_po}/validate", actor="user")
    check("the buyer validates the purchase order: sent", status == 200 and res["status"] == "sent" and bool(res.get("validatedAt")), res.get("status"))
    status, res = call("POST", f"/api/orders/{changed['id']}/reject", {"reason": "pas de sanglier pour lui"}, actor="user")
    undone = res.get("lines", []) if status == 200 else []
    check("a person refuses the substitute: the order is back to what it was", status == 200 and not res.get("pendingValidation") and res["status"] == "prepared"
          and not any(l.get("substituteFor") for l in undone), res)

status, res = call("POST", f"/api/calls/{marco['id']}/outcome", {"status": "no_answer", "note": "messagerie"})
check("no answer recorded, call stays open", status == 200 and res["status"] == "no_answer", res)

nancay = call("GET", f"/api/calls/{calls[chr(76) + chr(39) + 'Auberge du Lac de Nançay']['id']}")[1]
check("freed stock serves the next client: his call is cancelled", nancay["status"] == "cancelled", nancay["status"])

status, res = call("POST", f"/api/calls/{calls['Les Jardins et Bois de Sologne']['id']}/supplier-answer", {"confirmedQty": 0, "note": "Saison terminée."})
check("supplier with nothing to sell: call closed, no purchase order sent", status == 200 and "purchaseOrderId" not in res["call"]["outcome"], res)

# ── La fiche récapitulative: same rows in the same order for the same kind of call, built by code.
def record(c: dict, party: str) -> dict:
    who = c[party]
    body = {"key": f"smoke-{c['id']}", "partyType": party, "partyId": who["id"], "direction": "outbound", "purpose": "shortage", "callId": c["id"],
            "contact": who.get("contact"), "turns": [{"speaker": "us", "text": "Bonjour."}, {"speaker": "them", "text": "Oui, bonjour."}]}  # fmt: skip
    return call("POST", "/api/call-records", body)[1]


rec_client, rec_sup, rec_open = record(domaine, "client"), record(sup, "supplier"), record(marco, "client")
status, sheet = call("GET", f"/api/call-sheets/{rec_client['id']}")
check("client sheet: the change on the prepared order still waits, the sheet says so", next(r["value"] for r in sheet["rows"] if r["label"] == "Validation") == "À valider par l'équipe", sheet.get("rows"))
call("POST", f"/api/orders/{domaine['order']['id']}/validate", actor="user")  # the back-order was validated above: now the order itself
status, sheet = call("GET", f"/api/call-sheets/{rec_client['id']}")
labels = [r["label"] for r in sheet.get("rows", [])] if status == 200 else []
CLIENT_ROWS = ["Commande", "Produit en rupture", "Décision du client", "Écrit dans l'ERP", "Validation", "Suite à donner"]
check("client sheet: the six rows of a shortage call, in order", sheet.get("kind") == "client_shortage" and labels == CLIENT_ROWS, labels)
values = {r["label"]: r["value"] for r in sheet.get("rows", [])}
check("… the decision and what was written come from the ERP (back-order, validated by a person)",
      values.get("Décision du client", "").startswith("Reliquat") and "reliquat CMD-" in values.get("Écrit dans l'ERP", "") and values.get("Validation") == "Validé", values)
status, other = call("GET", f"/api/call-sheets/{rec_open['id']}")
check("a call with no decision has the same rows, and a higher importance", [r["label"] for r in other.get("rows", [])] == CLIENT_ROWS
      and other["importance"]["score"] > sheet["importance"]["score"] and other["importance"]["reasons"], other.get("importance"))
status, ssheet = call("GET", f"/api/call-sheets/{rec_sup['id']}")
slabels = [r["label"] for r in ssheet.get("rows", [])] if status == 200 else []
check("supplier sheet: its own seven rows, purchase orders named with their status", ssheet.get("kind") == "supplier_shortage"
      and slabels == ["Produit", "Déjà commandé", "En plus", "Prix annoncé", "Bons d'achat", "Reste à couvrir", "Suite à donner"]
      and "ACH-" in next(r["value"] for r in ssheet["rows"] if r["label"] == "Bons d'achat"), ssheet.get("rows"))
status, listed = call("GET", f"/api/call-sheets?partyType=client&partyId={domaine['client']['id']}")
check("the sheets of a client's calls are listed", status == 200 and [s["recordId"] for s in listed] == [rec_client["id"]], listed)

# ── A part now, the rest on a later delivery; the change is written on the order itself.
call("POST", "/api/admin/reset")
call("POST", "/api/shortages/plan")
calls = by_name()
AUB = chr(76) + chr(39) + "Auberge du Lac de Nançay"
call("POST", f"/api/calls/{calls[sup['supplier']['name']]['id']}/supplier-answer", {"confirmedQty": 50, "date": "2026-11-25", "extraQty": 40, "extraDate": "2026-11-26", "price": 25})
aub = call("GET", f"/api/calls/{calls[AUB]['id']}")[1]
codes = [o["code"] for o in aub["options"]]
rest = next((o for o in aub["options"] if o["code"] == "backorder"), {})
check("opening says why we call and what we can still deliver", "on n'a pas assez de" in aub["opening"] and "en livrer" in aub["opening"], aub["opening"])
check("a part tomorrow and the rest on a later tour are both offered", codes[:2] == ["partial", "backorder"] and rest.get("withPartial") and rest["date"] > "2026-11-25", aub["options"])
status, res = call("POST", f"/api/calls/{aub['id']}/resolve", {"optionCode": "partial", "restLater": True})
out = res["call"]["outcome"] if status == 200 else {}
kept = next((l for l in res["order"]["lines"] if l["productId"] == PAVE), {}) if status == 200 else {}
check("partial + rest later: the line is reduced and the rest is ordered for the later date", status == 200 and kept.get("qty") == aub["options"][0]["qty"] and out.get("restQty") == rest.get("qty") and bool(out.get("backorderOrderId")), out)
check("the order shows what the call changed", bool(res.get("order", {}).get("changes")) and "au lieu de" in res["order"]["changes"][-1]["text"], res.get("order", {}).get("changes"))
moved = call("GET", f"/api/orders/{out.get('backorderOrderId')}")[1] if out.get("backorderOrderId") else {}
check("the later order says where the quantity comes from", any("livraison déplacée" in c["text"] for c in moved.get("changes") or []), moved.get("changes"))

# ── Hours: suppliers deliver by 04:30 and trucks leave from 05:30 by default; an arrival needs one hour on the dock.
call("POST", "/api/admin/reset")
call("POST", "/api/shortages/plan")
calls = by_name()
AUBERGE = chr(76) + chr(39) + "Auberge du Lac de Nançay"
po = call("GET", "/api/shortages")[1]
po = next(s for s in po if s["productId"] == PAVE)["incoming"][0]
check("default arrival 04:30, loadable from 05:30", po["expectedTime"] == "04:30" and po.get("timeIsDefault") and po["usableFrom"].endswith("T05:30"), po)
before = call("GET", f"/api/calls/{calls['Domaine de Sologne']['id']}")[1]
first = next(o for o in before["options"] if o["code"] == "backorder")
check("default hours: tomorrow's arrival leaves on tomorrow's truck", first["date"] == "2026-11-25", first)
status, res = call("POST", f"/api/calls/{calls[sup['supplier']['name']]['id']}/supplier-answer",
                   {"confirmedQty": 50, "date": "2026-11-25", "time": "vers 14 h", "extraQty": 47, "price": 24})
late = next(s for s in call("GET", "/api/shortages")[1] if s["productId"] == PAVE)
check("hour announced on the phone is kept on the purchase orders", status == 200 and all(p["expectedTime"] == "14:00" and p["usableFrom"] == "2026-11-25T15:00" for p in late["incoming"]), late["incoming"])
check("the summary says when the goods can leave", "chargeable à partir de 15 h" in res["call"]["outcome"]["summary"], res["call"]["outcome"]["summary"])
moved_on = call("GET", f"/api/calls/{calls['Domaine de Sologne']['id']}")[1]
second = next(o for o in moved_on["options"] if o["code"] == "backorder")
check("arrival at 14:00 misses tomorrow's trucks: the back-order moves to a later tour", second["date"] > "2026-11-25", second)
line = next(l for l in late["lines"] if l["clientName"] == AUBERGE)
after = call("GET", f"/api/calls/{calls[AUBERGE]['id']}")[1]
offer = next((o for o in after["options"] if o["code"] == "backorder"), None)
check("arrival at 14:00: nothing for a truck that left at 06:45, offered on the next tour instead",
      not line.get("allocated") and bool(line.get("later")) and offer is not None and offer["date"] > "2026-11-25", {"line": line.get("later"), "options": after["options"]})
if offer:
    status, res = call("POST", f"/api/calls/{after['id']}/resolve", {"optionCode": "backorder"})
    moved = call("GET", f"/api/orders/{res['call']['outcome']['backorderOrderId']}")[1] if status == 200 else {}
    old = call("GET", f"/api/orders/{after['order']['id']}")
    still = old[0] == 200 and old[1]["status"] != "cancelled" and any(l["productId"] == PAVE for l in old[1]["lines"])
    check("the line moves to the later delivery (no double order)", status == 200 and moved.get("deliveryDate") == offer["date"] and not still, res)

call("POST", "/api/admin/reset")
check("reset empties the call queue", call("GET", "/api/calls")[1] == [])
print("\nALL GOOD" if not failures else f"\n{len(failures)} FAILURE(S): " + "; ".join(failures))
sys.exit(1 if failures else 0)
