"""La prévision — end-to-end smoke test against a running ERP (stdlib only).

    python3 apps/backend/tests/prevision_smoke.py [http://localhost:4000]     (or: make smoke-prevision)

It RESETS the data pack, reads the purchase sheet, builds the early supplier calls, checks that they live next to
Le Régulateur's calls without disturbing them, plays three supplier answers, then resets again.
"""

import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4000").rstrip("/")
failures: list[str] = []


def call(method: str, path: str, body: dict | None = None, raw: bool = False):
    req = urllib.request.Request(
        BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"content-type": "application/json", "x-actor": "voice_agent", "x-actor-name": "smoke"},
    )  # fmt: skip
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
            return r.status, (data.decode("utf-8") if raw else json.loads(data or "null"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or "null")


def check(label: str, ok: bool, detail: object = "") -> None:
    print(("  ok   " if ok else "  FAIL ") + label + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(label)


def sheet_lines() -> dict[str, dict]:
    status, sheet = call("GET", "/api/forecast/purchase-sheet")
    return {l["sku"]: l for g in sheet["suppliers"] for l in g["lines"]} if status == 200 else {}


call("POST", "/api/admin/reset")
status, sheet = call("GET", "/api/forecast/purchase-sheet")
lines = {l["sku"]: l for g in sheet["suppliers"] for l in g["lines"]} if status == 200 else {}
check("purchase sheet: lines grouped by supplier, each with a reason", status == 200 and len(lines) >= 5 and all(l["reason"] and l["status"] != "ok" for l in lines.values()), status)
bresse, lievre, pave, coq = lines.get("PLT-BRE", {}), lines.get("LIE-PL", {}), lines.get("BIC-PAV", {}), lines.get("COQ-VIN", {})
check("poulet de Bresse (J+3): short tomorrow, a normal order is too late → to call", bresse.get("status") == "appeler" and bresse.get("lateShort", 0) > 0, bresse.get("status"))
check("coq à vin (J+2): order deadline is today", coq.get("status") == "commander" and coq.get("orderBy") == sheet["today"], coq.get("status"))
check("lièvre: no stock, a draft purchase order is waiting", lievre.get("firstShort") and lievre.get("draftPurchaseOrders"), lievre.get("status"))
check("pavé de cerf is left to the shortage desk", pave.get("status") == "en_rupture", pave.get("status"))
check("proposed quantities are whole pieces or half kilos", all((l["proposedQty"] * 2) % 1 == 0 for l in lines.values()))

# Hours: an arrival serves a truck only if it is on the dock one hour before the truck leaves (04:30 and 05:30 by default).
inc = bresse["incoming"][0]
po_id, arr = inc["purchaseOrderId"], inc["expectedDate"]


def bresse_now() -> tuple[dict, dict]:
    row = call("GET", f"/api/forecast/products/{bresse['productId']}")[1]
    return row, next(x for x in row["days"] if x["date"] == arr)


row, day = bresse_now()
check("default hours: arrival 04:30, usable from 05:30, in time for that day's trucks", inc["expectedTime"] == "04:30" and inc["usableFrom"] == f"{arr}T05:30" and day["short"] == 0 and not day.get("lateArrivals"), inc)
call("PATCH", f"/api/purchase-orders/{po_id}", {"note": "Livraison à 14 h"})
row, late = bresse_now()
check("an hour written on the order (14 h): usable from 15:00, after the trucks have left → that day runs short",
      row["incoming"][0]["expectedTime"] == "14:00" and row["incoming"][0]["usableFrom"] == f"{arr}T15:00" and late["short"] > 0 and late.get("lateArrivals", 0) > 0 and "14 h" in row["reason"], (row["incoming"][0], late, row["reason"]))
call("PATCH", f"/api/purchase-orders/{po_id}", {"note": "Livraison à 5 h 15"})
row, mid = bresse_now()
check("05:15 → usable 06:15: too late for the 05:30 truck only, the later trucks are served", row["incoming"][0]["usableFrom"] == f"{arr}T06:15" and mid.get("lateArrivals", 0) > 0 and mid["short"] < late["short"], mid)
call("PATCH", f"/api/purchase-orders/{po_id}", {"note": "Livraison à 3 h"})
check("an earlier hour (3 h) changes nothing", bresse_now()[1]["short"] == 0)
call("PATCH", f"/api/purchase-orders/{po_id}", {"note": ""})
check("without an hour the default applies again", bresse_now()[0]["incoming"][0].get("timeIsDefault") is True)

status, csv = call("GET", "/api/forecast/purchase-sheet.csv", raw=True)
check("CSV export opens in Excel (BOM, semicolons)", status == 200 and csv.startswith("﻿Fournisseur;") and csv.count("\r\n") == len(lines) + 1, csv[:60])

status, plan = call("POST", "/api/forecast/plan")
early = {c["shortage"]["name"]: c for c in plan["calls"]} if status == 200 else {}
ids = {c["productId"] for c in early.values()}
check("plan adds early supplier calls with an opening sentence", status == 200 and plan["created"] == len(early) >= 2 and all(c["kind"] == "supplier" and c["trigger"] == "forecast" and c["opening"] for c in early.values()), plan)
check("early calls cover Bresse and lièvre, never a product already in shortage", {bresse["productId"], lievre["productId"]} <= ids and pave["productId"] not in ids, ids)

status, _ = call("POST", "/api/shortages/plan")
queue = call("GET", "/api/calls?status=open")[1]
n_early = len([c for c in queue if c.get("trigger") == "forecast"])
check("the shortage desk still builds its 9 calls and leaves the early calls open", status == 200 and len(queue) - n_early == 9 and n_early == len(early), (len(queue), n_early))
check("early calls come last in the queue", all(c.get("trigger") == "forecast" for c in queue[-n_early:]) and not any(c.get("trigger") == "forecast" for c in queue[:-n_early]))

status, again = call("POST", "/api/forecast/plan")
check("planning twice creates nothing new", status == 200 and again["created"] == 0 and again["refreshed"] == len(early), again)

hare = next(c for c in early.values() if c["productId"] == lievre["productId"])
status, res = call("POST", f"/api/calls/{hare['id']}/supplier-answer", {"confirmedQty": 42, "date": "2026-11-26", "time": "avant 4 h"})
po = call("GET", f"/api/purchase-orders/{res['call']['outcome'].get('purchaseOrderId', '-')}")[1] if status == 200 else {}
check("lièvre: the supplier confirms → the draft purchase order is recorded « à valider » (the voice agent does not send it)",
      status == 200 and res["call"]["status"] == "done" and po.get("status") == "to_validate" and res["call"]["outcome"].get("toValidate"), po.get("status"))
check("lièvre is now covered and off the sheet: what waits for validation counts (on the dock at 4 h, loadable at 5 h, before the 05:30 truck)", "LIE-PL" not in sheet_lines())

br = next(c for c in early.values() if c["productId"] == bresse["productId"])
status, res = call("POST", f"/api/calls/{br['id']}/supplier-answer",
                   {"confirmedQty": br["asks"]["confirmQty"], "date": br["asks"]["confirmDate"], "extraQty": br["asks"]["extraQty"], "extraDate": "2026-11-25", "price": br["asks"]["usualPrice"]})  # fmt: skip
check("Bresse: extra quantity ordered for tomorrow", status == 200 and "extraPurchaseOrderId" in res["call"]["outcome"], res)
check("Bresse is no longer short tomorrow", sheet_lines().get("PLT-BRE", {}).get("status") != "appeler")

cq = next(c for c in early.values() if c["productId"] == coq["productId"])
status, res = call("POST", f"/api/calls/{cq['id']}/supplier-answer", {"extraQty": cq["asks"]["extraQty"], "extraDate": "2026-11-26", "price": cq["asks"]["maxPrice"] + 2})
held = call("GET", f"/api/purchase-orders/{res['call']['outcome'].get('needsValidation', '-')}")[1] if status == 200 else {}
check("a price above 110 % of the usual one goes to the buyer: the extra order stays a draft", status == 200 and held.get("status") == "draft" and "extraPurchaseOrderId" not in res["call"]["outcome"], res)

status, again = call("POST", "/api/forecast/plan")
left = {c["productId"] for c in again["calls"]} if status == 200 else set()
check("an answered call is never re-created", status == 200 and again["created"] == 0 and not ({hare["productId"], br["productId"], cq["productId"]} & left), again)

status, exp = call("GET", "/api/forecast/expected-orders")
check("regulars expected tomorrow, with those who have not ordered yet", status == 200 and exp["regulars"] >= exp["waiting"] > 0 and all(c["ordersOn"] >= 5 for c in exp["clients"]), exp if status != 200 else (exp["regulars"], exp["waiting"]))
waiting = next((c for c in exp["clients"] if not c["ordered"]), None) if status == 200 else None
if waiting:
    status, basket = call("GET", f"/api/forecast/clients/{waiting['clientId']}?date={exp['date']}")
    check("a regular's usual basket for that weekday", status == 200 and basket["regular"] and basket["usual"] and all(l["times"] * 2 >= l["outOf"] for l in basket["usual"]), basket)

status, bad = call("GET", "/api/forecast/clients/cli_0001?date=2027-03-01")
check("a date outside the horizon is refused (400)", status == 400 and bad["error"]["code"] == "out_of_horizon", bad)

target = next((g for g in sheet["suppliers"] if g["proposedAmount"] > 0 and not any(l["sku"] in ("PLT-BRE", "COQ-VIN", "LIE-PL") for l in g["lines"])), None)
if target:
    status, draft = call("POST", f"/api/forecast/purchase-sheet/{target['supplier']['id']}/draft")
    check("the sheet turns into a draft purchase order (nothing sent)", status == 201 and draft["status"] == "draft" and len(draft["lines"]) >= 1, draft)

call("POST", "/api/admin/reset")
check("reset empties the call queue", call("GET", "/api/calls")[1] == [])

print("\nALL GOOD" if not failures else f"\n{len(failures)} FAILURE(S): " + "; ".join(failures))
sys.exit(1 if failures else 0)
