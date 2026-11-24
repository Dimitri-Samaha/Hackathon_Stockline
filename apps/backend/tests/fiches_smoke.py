"""Fiche relation — end-to-end smoke test against a running ERP (stdlib only).

    python3 apps/backend/tests/fiches_smoke.py [http://localhost:4000]     (or: make smoke-fiches)

It RESETS the data pack, reads a client and a supplier fiche, records a call the way the voice session does, applies
the operations an analyst would send (one of them with a quote that was never said), checks what the ERP kept, then
resets again. No model involved: this checks the storage, the figures and the guard on quotes.
"""

import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4000").rstrip("/")
CLIENT, SUPPLIER = "cli_0001", "sup_0001"
failures: list[str] = []


def call(method: str, path: str, body: dict | None = None, actor: str = "voice_agent") -> tuple[int, object]:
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


def items(fiche: dict, section: str) -> list[dict]:
    return next(s["items"] for s in fiche["sections"] if s["id"] == section)


def main() -> None:
    call("POST", "/api/admin/reset")

    print("1. The fiche before any call")
    st, f = call("GET", f"/api/fiches/client/{CLIENT}")
    check("client fiche is served", st == 200, f)
    check("version 0, nothing learned yet", f["version"] == 0 and f["basis"]["learned"] == 0 and f["basis"]["calls"] == 0)
    check("six figures", len(f["kpis"]) == 6 and all(k["value"] for k in f["kpis"]))
    check("house notes are sorted into the sections", len(items(f, "talk")) >= 3 and len(items(f, "irritants")) >= 2)
    nego = items(f, "negotiation")
    check("levers are computed from the ERP, with the numbers behind them", sum(1 for i in nego if i["origin"] == "computed" and i.get("why")) >= 3, nego)
    check("the price stance comes from past price talks", any(i["id"] == "calc:price_stance" for i in nego))
    check("a two-sentence brief exists without any model", len(f["brief"]) > 40)
    st, s = call("GET", f"/api/fiches/supplier/{SUPPLIER}")
    check("supplier fiche is served", st == 200 and len(s["kpis"]) == 6, s)
    check("supplier levers: sole source, alternatives, service", any(i["id"] == "calc:sole_source" for i in items(s, "risks")) and any(i["id"] == "calc:service_debt" for i in items(s, "negotiation")))
    st, _ = call("GET", "/api/fiches/client/cli_9999")
    check("unknown client: 404", st == 404)

    print("2. A call is recorded turn by turn")
    turns = [
        {"speaker": "us", "text": "Gibiers de Sologne, bonjour Chef."},
        {"speaker": "them", "text": "Bonjour. Dites, votre perdreau de la semaine dernière, il y avait encore des plombs. Si ça recommence je vais voir chez Lhuillier."},
        {"speaker": "us", "text": "Je le note pour Claire, elle vous rappelle ce matin."},
    ]
    body = {"key": "smoke:1", "partyType": "client", "partyId": CLIENT, "direction": "inbound", "purpose": "order", "turns": turns[:2]}
    st, rec = call("POST", "/api/call-records", body)
    check("record created on the first turn", st == 200 and rec["status"] == "live" and rec["turnCount"] == 2, rec)
    turns.append({"speaker": "them", "text": "Bon. Et pour les fêtes, je vous confirme les faisanes avant vendredi, je préfère qu'on m'appelle le matin avant dix heures."})
    st, rec2 = call("POST", "/api/call-records", {**body, "turns": turns, "actions": [{"tool": "hand_over", "ok": True, "summary": "Réclamation transmise à Claire"}]})
    check("same key = same record", rec2["id"] == rec["id"] and rec2["turnCount"] == 4 and rec2["actionCount"] == 1, rec2)
    st, done = call("POST", f"/api/call-records/{rec['id']}/finish")
    check("record closed", done["status"] == "ended" and done.get("endedAt"), done)
    st, full = call("GET", f"/api/call-records/{rec['id']}")
    check("every turn is kept with its time", len(full["turns"]) == 4 and all(t.get("at") for t in full["turns"]))
    st, inp = call("GET", f"/api/fiches/client/{CLIENT}/analysis-input?recordId={rec['id']}")
    check("the analyst gets the fiche, the figures and the call", st == 200 and len(inp["turns"]) == 4 and inp["insights"] and "CA 12 mois" in inp["figures"], inp)

    print("3. The fiche is updated from the call, quotes checked")
    known = next(i for i in items(f, "irritants") if "plombs" in i["text"].lower())
    ops = [
        {"op": "reinforce", "id": known["id"], "quote": "il y avait encore des plombs"},
        {"op": "add", "section": "negotiation", "text": "Cite Maison Lhuillier comme alternative quand la qualité baisse : répondre sur la qualité, pas sur le prix.", "quote": "je vais voir chez Lhuillier", "strength": 2},
        {"op": "add", "section": "talk", "text": "Préfère être rappelé le matin avant 10 h.", "quote": "je préfère qu'on m'appelle le matin avant dix heures"},
        {"op": "add", "section": "commitments", "text": "Il confirme les faisanes des fêtes avant vendredi.", "quote": "je vous confirme les faisanes avant vendredi"},
        {"op": "add", "section": "negotiation", "text": "Accepte une hausse de 10 % sans discuter.", "quote": "dix pour cent de plus, aucun problème pour moi"},
        {"op": "retire", "id": "calc:price_stance", "quote": "il y avait encore des plombs"},
    ]
    st, res = call("POST", f"/api/fiches/client/{CLIENT}/apply", {
        "source": "call", "recordId": rec["id"], "summary": "Laurent signale des plombs dans le perdreau et menace d'aller chez un concurrent ; il confirmera les faisanes des fêtes avant vendredi.",
        "outcome": "Réclamation transmise à Claire", "mood": "irritated", "brief": "Laurent est agacé par des plombs dans le perdreau : commencer par là. Le rappeler le matin avant 10 h.",
        "ops": ops, "engine": "llm", "model": "smoke",
    })  # fmt: skip
    e = res.get("entry", {}) if st == 200 else {}
    check("operations applied", st == 200 and res["version"] == 1, res)
    check("three lines learned, one confirmed", len(e.get("added", [])) == 3 and len(e.get("reinforced", [])) == 1, e)
    check("the invented quote is refused", any("citation" in r["reason"] for r in e.get("rejected", [])) and not any("10 %" in a["text"] for a in e.get("added", [])), e.get("rejected"))
    check("a computed line cannot be retired by the model", any(r.get("id") == "calc:price_stance" for r in e.get("rejected", [])))
    st, f2 = call("GET", f"/api/fiches/client/{CLIENT}")
    learned = [i for s_ in f2["sections"] for i in s_["items"] if i["origin"] == "call"]
    check("the fiche shows what was learned, each line with its quote", len(learned) == 3 and all(i["evidence"][0].get("quote") and i["evidence"][0]["ref"] == rec["id"] for i in learned), learned)
    check("learned lines come first in their section", items(f2, "talk")[0]["origin"] == "call")
    again = next(i for i in items(f2, "irritants") if i["id"] == known["id"])
    check("the confirmed line is stronger and seen twice", again["seen"] == 2 and again["strength"] == 3, again)
    check("brief rewritten by the call, change log kept", f2["briefSource"] == "call" and f2["changelog"][0]["recordId"] == rec["id"] and f2["basis"]["calls"] == 1)
    check("the call is marked analysed with its mood", f2["calls"][0]["status"] == "analysed" and f2["calls"][0]["analysis"]["mood"] == "irritated", f2["calls"][0])
    st, hist = call("GET", f"/api/clients/{CLIENT}/events?type=call&limit=3")
    rows = hist["items"] if isinstance(hist, dict) else hist
    check("the call lands in the relationship history", st == 200 and any("plombs" in (x.get("description") or "") for x in rows), rows[:1])
    st, twice = call("POST", f"/api/fiches/client/{CLIENT}/apply", {"source": "call", "recordId": rec["id"], "ops": ops[:1]})
    check("a call is applied only once", st == 400, twice)
    st, br = call("GET", f"/api/fiches/client/{CLIENT}/brief")
    check("the brief leads with what calls taught", st == 200 and br["lines"][0].startswith("[appris]"), br)
    st, brief = call("GET", f"/api/intake/clients/{CLIENT}")
    check("the next call brief carries the learned lines", st == 200 and any("10 h" in x for x in brief["client"].get("learned", [])), brief.get("client"))

    print("4. A salesperson's call and a manual correction")
    st, imp = call("POST", "/api/call-records/import", {
        "partyType": "supplier", "partyId": SUPPLIER, "agent": "Gilbert (achats)", "direction": "outbound",
        "text": "Nous : Robert, il me faut vingt lièvres pour jeudi.\nRobert : Jeudi j'en aurai douze, pas plus. Si tu me prends aussi les colverts je te les laisse au prix de la semaine dernière.\nNous : D'accord pour les colverts.",
    }, actor="user")  # fmt: skip
    check("pasted transcript split into turns", st == 200 and [t["speaker"] for t in imp["turns"]] == ["us", "them", "us"] and imp["byAgent"] is False, imp)
    st, res = call("POST", f"/api/fiches/supplier/{SUPPLIER}/apply", {"source": "call", "recordId": imp["id"], "summary": "Robert n'aura que douze lièvres jeudi.", "ops": [
        {"op": "add", "section": "negotiation", "text": "Tient son prix si on lui prend aussi les colverts : grouper les achats pour bloquer une hausse.", "quote": "Si tu me prends aussi les colverts je te les laisse au prix de la semaine dernière"},
    ]}, actor="ai_chat")  # fmt: skip
    check("supplier fiche learns from a human call", st == 200 and len(res["entry"]["added"]) == 1, res)
    st, res = call("POST", f"/api/fiches/client/{CLIENT}/insights", {"section": "values", "text": "Vient au marché de Rungis le premier lundi du mois."}, actor="user")
    check("a person adds a line", st == 200 and len(res["entry"]["added"]) == 1, res)
    st, res = call("DELETE", f"/api/fiches/client/{CLIENT}/insights/{res['entry']['added'][0]['id']}", actor="user")
    check("…and retires it", st == 200 and len(res["entry"]["retired"]) == 1, res)
    st, res = call("DELETE", f"/api/fiches/client/{CLIENT}/insights/calc:price_stance", actor="user")
    check("computed lines are not editable", st == 400)
    st, h = call("GET", f"/api/fiches/supplier/{SUPPLIER}/analysis-input")
    check("history pass: events with a reference to quote from", st == 200 and len(h["events"]) >= 10 and all(x["ref"] and x["text"] for x in h["events"]), h)
    ev = h["events"][0]
    st, res = call("POST", f"/api/fiches/supplier/{SUPPLIER}/apply", {"source": "history", "ops": [
        {"op": "add", "section": "risks", "text": "Dernier événement à garder en tête avant d'appeler.", "ref": ev["ref"], "quote": " ".join(ev["text"].split()[:6])},
        {"op": "add", "section": "risks", "text": "Inventé de toutes pièces pour le test.", "ref": ev["ref"], "quote": "cette phrase n'existe nulle part ailleurs"},
    ]}, actor="ai_chat")  # fmt: skip
    check("history operations are checked against the event they cite", st == 200 and len(res["entry"]["added"]) == 1 and len(res["entry"]["rejected"]) == 1, res)

    call("POST", "/api/admin/reset")
    st, f3 = call("GET", f"/api/fiches/client/{CLIENT}")
    check("a reset empties what was learned", f3["version"] == 0 and f3["basis"]["calls"] == 0)
    print(f"\n{'ALL GOOD' if not failures else str(len(failures)) + ' FAILED: ' + ', '.join(failures)}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
