"""
Replay the Régulateur's regression scenarios without a microphone (make replay).

Each scenario starts from clean data (POST /api/admin/reset, then POST /api/shortages/plan), opens the real voice
WebSocket on the chosen call, sends the other party's sentences as `text` messages, and then checks the ERP: final call
status, option written, outcome, order lines, and what the agent said or never said. Latency comes from the server's own
`agent_done` timings (text turns: no transcription time; first sound on a tool turn is the waiting phrase).

    python -m app.replay            # all scenarios           (in Docker: make replay)
    python -m app.replay 3 7        # scenarios 3 and 7       (make replay S="3 7")
    python -m app.replay --keep 4   # no reset before/after: play on the current data

It RESETS the ERP data before each scenario and once at the end (then rebuilds the call queue), unless --keep.
Scenarios: app/scenarios/regulateur.json.
"""

import asyncio
import json
import os
import statistics
import sys
import time
import unicodedata
import uuid
from pathlib import Path

import httpx
import websockets

from app.config import settings

ERP = os.environ.get("REPLAY_ERP", settings.erp_api_url).rstrip("/")
AI_WS = os.environ.get("REPLAY_AI_WS", f"ws://localhost:{settings.port}/voice")
SCENARIOS = Path(__file__).parent / "scenarios" / "regulateur.json"
OPEN = {"todo", "in_progress", "no_answer", "callback", "escalated"}
TURN_TIMEOUT = 45.0
AUTO_CONFIRM = "Oui, c'est bien ça."


def plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


async def erp(http: httpx.AsyncClient, method: str, path: str):
    r = await http.request(method, f"{ERP}{path}", headers={"x-actor": "system"}, timeout=60)
    r.raise_for_status()
    return r.json()


async def fresh_queue(http: httpx.AsyncClient) -> None:
    await erp(http, "POST", "/api/admin/reset")
    await erp(http, "POST", "/api/shortages/plan")
    await asyncio.sleep(3)  # the ERP is busy for a few seconds after a reset


async def one_turn(ws, text: str | None) -> dict:
    """Send one sentence (None = just listen to the opening) and collect the agent's turn."""
    if text is not None:
        await ws.send(json.dumps({"type": "text", "text": text}))
    said, tools = "", []
    while True:
        raw = await asyncio.wait_for(ws.recv(), TURN_TIMEOUT)
        if isinstance(raw, bytes):
            continue  # agent audio
        m = json.loads(raw)
        if m["type"] == "agent_text":
            said += m["delta"]
        elif m["type"] == "agent_tool" and m.get("args") is not None:
            tools.append(m["name"])
        elif m["type"] == "error":
            raise RuntimeError(m["message"])
        elif m["type"] == "agent_done":
            return {"said": said or m.get("text", ""), "tools": tools, "timings": m.get("timings") or {}}


def check(sc: dict, call: dict, order: dict | None, said: str, tools: list[str]) -> list[str]:
    """What does not match the expectation (empty list = passed)."""
    e, out, fails = sc["expect"], call.get("outcome") or {}, []
    heard = plain(said)
    if call["status"] != e["status"]:
        fails.append(f"statut « {call['status']} » au lieu de « {e['status']} »")
    if e.get("option") and out.get("optionCode") != e["option"]:
        fails.append(f"option « {out.get('optionCode')} » au lieu de « {e['option']} »")
    if e.get("qty") is not None and out.get("qty") != e["qty"]:
        fails.append(f"quantité {out.get('qty')} au lieu de {e['qty']}")
    for key in e.get("outcome", []):
        if key.startswith("!") and key[1:] in out:
            fails.append(f"résultat : « {key[1:]} » ne devrait pas être là")
        elif not key.startswith("!") and key not in out:
            fails.append(f"résultat : « {key} » manque")
    for name in e.get("tools", []):
        if name not in tools:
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
    if e.get("noteHas") and e["noteHas"] not in json.dumps(out, ensure_ascii=False):
        fails.append(f"« {e['noteHas']} » absent de la note")
    if e.get("orderHas") and not any(plain(e["orderHas"]) in plain(l.get("productName", "")) for l in (order or {}).get("lines", [])):
        fails.append(f"pas de ligne « {e['orderHas']} » sur la commande")
    return fails


async def play(http: httpx.AsyncClient, sc: dict, keep: bool) -> dict:
    if not keep:
        await fresh_queue(http)
    calls = await erp(http, "GET", "/api/calls?status=open")
    want = sc["call"]
    call = next((c for c in calls if c["kind"] == want["kind"] and plain(want["who"]) in plain((c.get("client") or c.get("supplier"))["name"])), None)
    if not call:
        return {"id": sc["id"], "title": sc["title"], "fails": [f"aucun appel ouvert pour « {want['who']} »"], "totals": [], "transcript": []}

    said_all, tools_all, totals, firsts, transcript = "", [], [], [], []
    async with websockets.connect(AI_WS, max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "sessionId": f"replay-{uuid.uuid4().hex[:8]}", "actorName": "Agent vocal", "callId": call["id"]}))
        opening = await one_turn(ws, None)  # the agent speaks first; not counted in the latency
        transcript.append(("agent", opening["said"]))
        lines = list(sc["turns"])
        extra = 0 if sc.get("noAutoConfirm") else 2
        while lines or extra:
            state = await erp(http, "GET", f"/api/calls/{call['id']}")
            if state["status"] not in ("todo", "in_progress"):
                break  # settled, or handed over: nothing more to say
            if lines:
                line = lines.pop(0)
            else:
                line, extra = AUTO_CONFIRM, extra - 1  # the agent read the figures back and waits for a yes
            turn = await one_turn(ws, line)
            transcript += [("lui", line), ("agent", turn["said"] + (f"   [{', '.join(turn['tools'])}]" if turn["tools"] else ""))]
            said_all += " " + turn["said"]
            tools_all += turn["tools"]
            t = turn["timings"]
            if t.get("totalMs") is not None:
                totals.append(t["totalMs"])
            if t.get("llmFirstTokenMs") is not None:
                firsts.append(t["llmFirstTokenMs"])

    final = await erp(http, "GET", f"/api/calls/{call['id']}")
    order = await erp(http, "GET", f"/api/orders/{final['order']['id']}") if final.get("order") else None
    return {
        "id": sc["id"], "title": sc["title"], "fails": check(sc, final, order, said_all, tools_all), "totals": totals, "firsts": firsts,
        "transcript": transcript, "summary": (final.get("outcome") or {}).get("summary") or final.get("note") or "",
    }  # fmt: skip


def ms(values: list[int], pick) -> str:
    return f"{int(pick(values)):,}".replace(",", " ") if values else "—"


async def main(argv: list[str]) -> int:
    keep = "--keep" in argv
    verbose = "--quiet" not in argv
    wanted = {int(a) for chunk in argv for a in chunk.replace(",", " ").split() if a.isdigit()}
    scenarios = [s for s in json.loads(SCENARIOS.read_text(encoding="utf-8"))["scenarios"] if not wanted or s["id"] in wanted]
    print(f"Rejeu de {len(scenarios)} scénario(s) sur {AI_WS} (ERP {ERP}){'' if keep else ' — les données sont remises à zéro avant chaque scénario'}\n")
    results, started = [], time.monotonic()
    async with httpx.AsyncClient() as http:
        for sc in scenarios:
            try:
                r = await play(http, sc, keep)
            except Exception as e:  # noqa: BLE001 — one broken scenario must not stop the run
                r = {"id": sc["id"], "title": sc["title"], "fails": [f"erreur : {e or type(e).__name__}"], "totals": [], "firsts": [], "transcript": []}
            results.append(r)
            print(f"{'OK   ' if not r['fails'] else 'ÉCHEC'} {r['id']:>2}. {r['title']}" + (f"  → {r['summary']}" if r.get("summary") else ""))
            for f in r["fails"]:
                print(f"         ✗ {f}")
            if verbose and r["fails"]:
                for who, text in r["transcript"]:
                    print(f"         {who:>5} : {text}")
        if not keep:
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
    print("(phrases tapées : sans transcription ; sur un tour avec outil, le premier son est la phrase d'attente ; l'ouverture n'est pas comptée)")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
