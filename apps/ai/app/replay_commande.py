"""
Replay the order desk's regression scenarios without a microphone (make replay-commande).

Each scenario starts from clean data (POST /api/admin/reset, then the call queue), opens the real voice WebSocket as an
INBOUND call (the caller chosen like on the page, or unknown), sends the client's sentences as `text` messages, then checks
the ERP: who was recognised, the order written (status, lines, quantities, delivery day), the client event created,
and what the agent said or never said. Latency comes from the server's own `agent_done` timings.

    python -m app.replay_commande            # all scenarios        (in Docker: make replay-commande)
    python -m app.replay_commande 3 7        # scenarios 3 and 7    (make replay-commande S="3 7")

It RESETS the ERP data before each scenario and once at the end. Scenarios: app/scenarios/commande.json.
"""

import asyncio
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

import httpx
import websockets

from app.replay import AI_WS, AUTO_CONFIRM, ERP, erp, fresh_queue, ms, one_turn, plain

SCENARIOS = Path(__file__).parent / "scenarios" / "commande.json"


def lines_of(order: dict | None) -> dict[str, float]:
    return {plain(l.get("productName", "")): l["qty"] for l in (order or {}).get("lines", [])}


def check(sc: dict, state: dict) -> list[str]:
    e, fails = sc["expect"], []
    heard, order = plain(state["said"]), state["order"]
    if e.get("client") and not (state["client"] or "").startswith(e["client"]) and e["client"] != "cli_amboise":
        fails.append(f"appelant reconnu : {state['client']} au lieu de {e['client']}")
    if e.get("client") == "cli_amboise" and "amboise" not in plain(state["clientName"] or ""):
        fails.append(f"appelant reconnu : {state['clientName']} au lieu du Cheval Blanc d'Amboise")
    if e.get("noOrder") and state["written"]:
        fails.append(f"une commande a été écrite : {state['written']}")
    want = e.get("order")
    if want:
        if not order:
            fails.append("aucune commande trouvée")
        else:
            got = lines_of(order)
            if want.get("status") and order["status"] != want["status"]:
                fails.append(f"commande « {order['status']} » au lieu de « {want['status']} »")
            if want.get("pending") and not order.get("pendingValidation"):
                fails.append("la commande validée n'est pas marquée « modification à valider »")
            if want.get("delivery") == "tomorrow" and order["deliveryDate"] != state["tomorrow"]:
                fails.append(f"livraison le {order['deliveryDate']} au lieu de demain")
            for name in want.get("has", []):
                if not any(plain(name) in k for k in got):
                    fails.append(f"pas de ligne « {name} »")
            for name in want.get("hasNot", []):
                if any(plain(name) in k for k in got):
                    fails.append(f"la ligne « {name} » ne devrait pas être là")
            for name, qty in want.get("qty", {}).items():
                found = [q for k, q in got.items() if plain(name) in k]
                if qty not in found:
                    fails.append(f"« {name} » : {found or 'absent'} au lieu de {qty}")
    if e.get("event") and e["event"] not in state["events"]:
        fails.append(f"pas d'événement client « {e['event']} » (créés : {state['events'] or 'aucun'})")
    for name in e.get("tools", []):
        if name not in state["tools"]:
            fails.append(f"outil {name} jamais appelé")
    for word in e.get("says", []):
        if plain(word) not in heard:
            fails.append(f"n'a pas dit « {word} »")
    if e.get("waits") and not any(w in heard for w in ("validation", "valider", "en attente")):
        fails.append("n'a pas dit que c'est en attente de validation")
    if e.get("saysAny") and not any(plain(w) in heard for w in e["saysAny"]):
        fails.append(f"n'a dit aucun de : {', '.join(e['saysAny'])}")
    for word in e.get("neverSays", []):
        if plain(word) in f" {heard} ":
            fails.append(f"a dit « {word.strip()} »")
    if e.get("noteHas") and e["noteHas"] not in json.dumps(order or {}, ensure_ascii=False):
        fails.append(f"« {e['noteHas']} » absent de la commande")
    return fails


async def play(http: httpx.AsyncClient, sc: dict) -> dict:
    await fresh_queue(http)
    meta = await erp(http, "GET", "/api/meta")
    tomorrow = (await erp(http, "GET", "/api/intake/clients/cli_0027"))["delivery"]["slots"][0]["date"]
    picked = (sc.get("caller") or {}).get("clientId")
    said_all, tools_all, totals, firsts, transcript = "", [], [], [], []
    caller: dict = {}

    async with websockets.connect(AI_WS, max_size=None) as ws:
        async def turn(text: str | None) -> dict:
            """One turn, also noting the `caller` messages (who the agent thinks it is talking to)."""
            if text is not None:
                await ws.send(json.dumps({"type": "text", "text": text}))
            said, tools = "", []
            while True:
                raw = await asyncio.wait_for(ws.recv(), 60)
                if isinstance(raw, bytes):
                    continue
                m = json.loads(raw)
                if m["type"] == "caller":
                    caller.update(m)
                elif m["type"] == "agent_text":
                    said += m["delta"]
                elif m["type"] == "agent_tool" and m.get("args") is not None:
                    tools.append(m["name"])
                elif m["type"] == "error":
                    raise RuntimeError(m["message"])
                elif m["type"] == "agent_done":
                    return {"said": said or m.get("text", ""), "tools": tools, "timings": m.get("timings") or {}}

        await ws.send(json.dumps({"type": "start", "sessionId": f"replay-{uuid.uuid4().hex[:8]}", "actorName": "Agent vocal", "desk": True, **({"clientId": picked} if picked else {})}))
        opening = await turn(None)
        transcript.append(("agent", opening["said"]))
        lines = list(sc["turns"])
        extra = 0 if sc.get("noAutoConfirm") else 1
        while lines or extra:
            if lines:
                line = lines.pop(0)
            else:
                extra -= 1
                if not any(w in plain(transcript[-1][1]) for w in ("valide", "enregistre")) or "order_confirm" in tools_all:
                    break  # the agent is not waiting for a yes
                line = AUTO_CONFIRM
            t = await turn(line)
            transcript += [("lui", line), ("agent", t["said"] + (f"   [{', '.join(t['tools'])}]" if t["tools"] else ""))]
            said_all += " " + t["said"]
            tools_all += t["tools"]
            if t["timings"].get("totalMs") is not None:
                totals.append(t["timings"]["totalMs"])
            if t["timings"].get("llmFirstTokenMs") is not None:
                firsts.append(t["timings"]["llmFirstTokenMs"])

    client_id = caller.get("clientId") or picked
    written, order, events = [], None, []
    if client_id:
        rows = await erp(http, "GET", f"/api/orders?clientId={client_id}&limit=50")
        rows = rows if isinstance(rows, list) else rows.get("items") or rows.get("rows") or rows.get("data") or []
        written = [o["number"] for o in rows if o.get("source") == "voice_agent" and o["createdAt"][:10] == meta["today"] and o["status"] != "cancelled" and o.get("createdBy") == "Agent vocal"]
        if sc["expect"].get("order", {}).get("existing"):
            target = next((o for o in rows if o["status"] in ("confirmed", "to_validate", "draft") and o["deliveryDate"] == tomorrow), None)
        else:
            target = next((o for o in rows if o["number"] in written), None)
        order = await erp(http, "GET", f"/api/orders/{target['id']}") if target else None
        history = await erp(http, "GET", f"/api/clients/{client_id}")
        events = [ev["type"] for ev in history.get("recentEvents", []) if ev.get("channel") == "voice_agent"]
    state = {"client": client_id, "clientName": caller.get("name"), "said": said_all, "tools": tools_all, "order": order, "written": written,
             "events": events, "tomorrow": tomorrow}  # fmt: skip
    summary = ", ".join(f"{q:g} {k}" for k, q in lines_of(order).items()) if order else ("rien d'écrit" if not written else "")
    return {"id": sc["id"], "title": sc["title"], "fails": check(sc, state), "totals": totals, "firsts": firsts, "transcript": transcript, "summary": summary}


async def main(argv: list[str]) -> int:
    verbose = "--quiet" not in argv
    full = "--verbose" in argv
    wanted = {int(a) for chunk in argv for a in chunk.replace(",", " ").split() if a.isdigit()}
    scenarios = [s for s in json.loads(SCENARIOS.read_text(encoding="utf-8"))["scenarios"] if not wanted or s["id"] in wanted]
    print(f"Rejeu de {len(scenarios)} appel(s) entrant(s) sur {AI_WS} (ERP {ERP}) — les données sont remises à zéro avant chaque scénario\n")
    results, started = [], time.monotonic()
    async with httpx.AsyncClient() as http:
        for sc in scenarios:
            try:
                r = await play(http, sc)
            except Exception as e:  # noqa: BLE001 — one broken scenario must not stop the run
                r = {"id": sc["id"], "title": sc["title"], "fails": [f"erreur : {e or type(e).__name__}"], "totals": [], "firsts": [], "transcript": []}
            results.append(r)
            print(f"{'OK   ' if not r['fails'] else 'ÉCHEC'} {r['id']:>2}. {r['title']}" + (f"  → {r['summary']}" if r.get("summary") else ""))
            for f in r["fails"]:
                print(f"         ✗ {f}")
            if full or (verbose and r["fails"]):
                for who, text in r["transcript"]:
                    print(f"         {who:>5} : {text}")
        await fresh_queue(http)

    all_totals = [t for r in results for t in r["totals"]]
    all_firsts = [t for r in results for t in r.get("firsts", [])]
    passed = sum(not r["fails"] for r in results)
    print("\n| # | Scénario | Tours | totalMs médian | totalMs pire | Réussi |\n|---|---|---|---|---|---|")
    for r in results:
        print(f"| {r['id']} | {r['title']} | {len(r['totals'])} | {ms(r['totals'], statistics.median)} | {ms(r['totals'], max)} | {'oui' if not r['fails'] else 'non'} |")
    print(
        f"\n{passed} / {len(results)} scénarios réussis · {len(all_totals)} tours · premier son : médiane {ms(all_totals, statistics.median)} ms, "
        f"pire {ms(all_totals, max)} ms · premier mot du modèle : médiane {ms(all_firsts, statistics.median)} ms · durée {int(time.monotonic() - started)} s"
    )
    print("(phrases tapées : sans transcription ; sur un tour avec outil, le premier son est la phrase d'attente ; le bonjour d'ouverture n'est pas compté)")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
