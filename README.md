# Le Régulateur

**A voice agent that resolves stock shortages by phone before the trucks leave: it negotiates with the supplier,
allocates scarce stock across clients with an explainable rule, then calls each affected client. Every decision is
written back to the ERP.**

Built in 24 hours by **Les Régulateurs** (team 13) at the Stockline voice-AI hackathon (23–24 November 2026), on top of an ERP and voice
harness provided by the organisers. The company and its three years of data are synthetic.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![React](https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

## Results at a glance

| What | Before | After | How it was measured |
|---|---|---|---|
| Voice latency, end of speech → first audio | 6.7 s (kit baseline) | **1.42 s median, 2.51 s worst** | 20 turns over 10 replayed scenarios, server-side timing, typed input |
| Shortage days flagged at supplier-order time | 1 % (orders already entered) | **74 % recall** (94 % on the top product) | Rolling-origin backtest over 3 years, 357 shortage days |
| Scripted call scenarios passing end to end | 8 / 10 on first run | **10 / 10** | `make replay`: each scenario replayed on fresh data, ERP state asserted afterwards |
| Prompt size per call turn | ≈ 27 000 tokens, 16 tools | **≈ 1 500 tokens, 4 tools** | Call-specific prompt built from a precomputed call brief |

## The problem, from the data

A game wholesaler logs shortage complaints around 05:00. Trucks leave at 05:30–07:00, and the phone desk opens at
07:00, so nobody calls before the goods are gone.

- 143 shortage complaints in 3 years, 141 of which needed a call before departure.
- On the demo morning: 97.5 kg of venison ordered, 0.4 kg in stock, 50 kg confirmed for tomorrow (≈ €3,100 at list price).
- 36 of 86 clients refuse any substitution and 40 accept one only if warned: a wrong call costs a client.
- Short deliveries are driven by supplier lead time, not supplier reliability (< 1 % of supplier lines arrive incomplete):

| Supplier lead time | Order lines | Lines delivered short | Value not delivered (3 yrs) |
|---|---|---|---|
| D+1 | 16,140 | 0.12 % | €6k |
| D+2 | 27,313 | 1.53 % | €158k |
| D+3 | 1,776 | 19.1 % | €204k |

## Design principle: the model talks, code decides

The language model is never trusted with a number, a price or an allocation. It holds the conversation; deterministic
code computes every decision and validates every write.

```mermaid
flowchart LR
    subgraph backend [ERP backend - FastAPI, SQLite]
        fc[Forecast: demand and stock projection] --> alloc[Allocation engine: score, rank, reason]
        alloc --> brief[Call brief: allowed options and limits]
        guard[Guardrails: reject any write not in the brief]
    end
    subgraph ai [AI service]
        stt[Streaming STT] --> llm[LLM turn: short prompt, 4 tools] --> tts[TTS: numbers spelled by code]
    end
    brief --> llm
    llm -->|tool call| guard
    guard -->|orders, POs, complaints| db[(ERP state)]
    db --> alloc
```

- **Allocation engine** ([`shortages.py`](apps/backend/app/services/shortages.py)). Each affected client gets a score
  (+3 refuses substitutes, +2 key account, +1 fine dining, −1 account under watch), ties broken by delivery date;
  already-promised backorders go first. Supply is allocated hour by hour: an arrival only counts for a truck if it is
  on the dock one hour before departure. Every rank carries a readable reason, e.g. *"Priority 3 of 5 (key account
  +2, account under watch −1): receives its 21.5 kg tomorrow."* When a supplier confirms a new quantity mid-call,
  the whole table is recomputed and calls that are no longer needed are cancelled.
- **Call brief.** The backend precomputes what each call is allowed to offer (backorder, partial, substitute, remove),
  the price ceiling, and who to ask for. The agent speaks from it instead of searching the ERP.
- **Guardrails in code, not in the prompt.** An option not in the brief returns `400 option_not_offered`; quantities above
  the allocation, discounts and unconfirmed stock are refused server-side. Writes by the agent land as *to validate*:
  a human approves them in one click.

## Forecasting: seeing the shortage two days earlier

The buyer places supplier orders at 06:00, two or three days ahead, before any client order for that day exists.
[`forecast.py`](apps/backend/app/services/forecast.py) projects stock day by day so the buyer can act at that moment.

- **Demand model.** Per client × product × weekday: mean of the last 6 same weekdays, zeros included. An order already
  entered replaces that client's forecast. Deliberately simple, so it can be audited line by line.
- **Stock projection.** FEFO lots with expiry dates, confirmed arrivals at their announced hour, known and forecast
  demand, truck by truck.
- **Backtest** ([`prevision_backtest.py`](scripts/prevision_backtest.py), pandas). At each supplier-order time over three
  years, would the alert have flagged the shortage on delivery day? No look-ahead: only data available at 06:00 on
  that day is used.

| Scope | Shortage days | Recall, forecast | Recall, entered orders only | Precision |
|---|---|---|---|---|
| All products (> 200 lines) | 357 | 74 % | 1 % | 23 % |
| D+2 and D+3 suppliers | 345 | 76 % | 1 % | 29 % |
| Venison steak | 127 | 94 % | 2 % | 46 % |
| Bresse chicken | 129 | 78 % | 0 % | 36 % |

**Limitations.** One alert in four is followed by a real shortage. That trade-off is acceptable here because a false
alarm costs a phone call while a miss costs an incomplete truck, but it was not optimised. In December the 6-week
mean underestimates demand by about half and needs a seasonal coefficient. The data is generated, so the method
matters more than the 74 %.

## Latency engineering

Measured on every change, with per-turn timings for STT, first LLM token, first TTS byte and audio played.

| Change | First audio (perceived) |
|---|---|
| Kit baseline: general prompt, 16 tools | 6.7 s |
| Call-specific prompt (27k → 1.5k tokens) and 4 call tools | 2.2 s |
| Small fast model for call turns, large model kept for chat | 1.2 s (turn without tool) |
| Filler phrase spoken as soon as the model starts a tool call, not when it ends | 0.9–1.2 s (turn with tool) |
| Composite tools (search + stock + client price + add in one call) | 12 s / 5 calls → 1.3 s / 1 call |

With real speech, three quarters of the remaining delay is transcription (≈ 1.5 s). Responding on the partial
transcript cut that to 0.5 s but dropped the last words of a sentence, which on a quantity is an order error: the
option exists (`STT_FINAL_WAIT_MS`) and is off by default. Speech-to-speech models were tried and dropped because they
lose control over the numbers spoken and the ERP writes. Full log with dated measurements: [DECISIONS.md](DECISIONS.md).

## Evaluation

| Suite | What it checks | Command |
|---|---|---|
| Call replay | 10 outbound scenarios (supplier price above ceiling, client refusing substitutes, wrong person on the line, mind changed twice…) replayed over the real `/voice` WebSocket on fresh data; asserts call status, ERP writes, and phrases the agent must or must never say | `make replay` |
| Inbound orders replay | 10 client-initiated order calls | `make replay-commande` |
| Allocation end to end | 19 checks on the shortage engine and call queue | `make smoke` |
| Forecast end to end | 28 checks, including arrival-hour edge cases | `make smoke-prevision` |
| Unit tests | Spoken numbers, voice session, call tools, coach | `make test` |

## What is ours and what came with the kit

The organisers provided the ERP (clients, orders, stock, pricing), the agent loop and provider adapters, the push-to-talk
voice harness and the web shell ([KIT.md](KIT.md)). The team added about 14,000 lines across 116 files, including:

| Area | Files |
|---|---|
| Shortage engine, call queue, call briefs | `apps/backend/app/services/shortages.py`, `call_sheets.py`, `routers/shortages.py` |
| Forecast and backtest | `apps/backend/app/services/forecast.py`, `scripts/prevision_backtest.py` |
| Inbound order desk with stock checks | `apps/backend/app/services/intake.py`, `apps/ai/app/tools/intake.py` |
| Call agent: prompts, tools, spoken numbers | `apps/ai/app/agent/call_prompt.py`, `voice.py`, `spoken.py`, `apps/ai/app/tools/calls.py` |
| Live coach and post-call summary | `apps/ai/app/services/coach.py`, `fiche_analyst.py`, `apps/backend/app/services/fiches.py` |
| Replay harness and tests | `apps/ai/app/replay.py`, `replay_commande.py`, `apps/ai/tests/`, `apps/backend/tests/` |
| Web pages | `apps/web/src/pages/shortages/`, `forecast/`, `call-sheets/`, `features/regulateur/`, `features/fiche/` |

## Run it

Requires Docker (on Windows, inside WSL). The company dataset (`data/seed/`) and API keys (`.env`) are not in the repo:
they were distributed to each team.

```bash
make setup     # build and start ERP (:4000), AI service (:4100), web (:5173)
make demo      # reset data and build the call queue
make replay    # run the 10 call scenarios
```

Without keys, all providers fall back to deterministic mocks that still call the real ERP. Step-by-step install, in
French: [SETUP.md](SETUP.md).

## Documentation

Project documents are in French.

| Document | Content |
|---|---|
| [DECISIONS.md](DECISIONS.md) | Every technical choice with its measurement, including what was tried and abandoned |
| [REGULATEUR-API.md](REGULATEUR-API.md) | Allocation rule, call lifecycle, API contracts |
| [PREVISION.md](PREVISION.md) | Forecast method, backtest, limits |
| [COMMANDE.md](COMMANDE.md) | Inbound order desk |
| [FICHES.md](FICHES.md) | Post-call summaries |
| [DEMO.md](DEMO.md) | 4-minute live demo script |
| [KIT.md](KIT.md) | The organisers' kit: architecture, configuration, how to add a tool |
