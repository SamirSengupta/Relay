# Relay - Inbound Lead Qualification Orchestrator

A multi-step LLM workflow that qualifies inbound leads by enriching them against
an external data provider, scoring them against an Ideal Customer Profile (ICP),
and routing each one to the right sales motion. Built with **Python + FastAPI**,
with **structured function calling** and **retry/backoff** that yields a live,
measured **~95% enrichment success rate**.

> Scenario: we sell a Communications Platform / CPaaS (programmable voice, SMS,
> SIP, verification APIs). These are inbound "Contact Sales" leads.

---

## Quickstart (Windows / PowerShell)

```powershell
cd C:\Samir\Telnyx\revops-agent

# 1. install (already done if you followed setup)
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2a. run the web dashboard  ->  open http://127.0.0.1:8077
.\.venv\Scripts\python.exe -m uvicorn app.api:app --port 8077

# 2b. ...or run the CLI report (no browser needed)
.\.venv\Scripts\python.exe run_demo.py
```

It runs **fully offline** out of the box (deterministic mock LLM). Nothing to
sign up for, no keys, nothing to fail on stage.

### Point it at your real / custom LLM API

Copy `.env.example` → `.env` and set three vars. Any **OpenAI-compatible**
endpoint works (covers most custom, proxy, and self-hosted gateways):

```env
LLM_BASE_URL=https://your-custom-api.example.com/v1
LLM_API_KEY=sk-...
LLM_MODEL=your-model-name
```

If the live API ever errors or rate-limits mid-demo, the agent **transparently
falls back to the mock** for that lead (you'll see a `used mock fallback` note in
the trace) - the run never dies.

### Mock vs Live in the dashboard

The dashboard has a **Mock / Live** toggle:

- **Mock · all 20 · instant** - the deterministic engine. Runs the whole queue in
  ~9s with the live **95%** headline. This is your main demo surface.
- **Live LLM · subset** - routes through your configured `LLM_BASE_URL` (e.g. a
  local CLIProxyAPI) on a small, capped batch so the interviewer sees *real* calls
  to *your* endpoint with genuine reasoning in the expandable trace.

**Why a subset for live?** A "thinking" model behind a proxy runs ~15-18s/call.
To keep a live run watchable I (a) skip the rule-derivable `plan_enrichment` LLM
call so it's **one call per lead** (`LLM_PLAN_STEP=false`), and (b) **fan the
calls out concurrently** (`PIPELINE_CONCURRENCY=6`) - so 5 leads finish in ~one
15s wave instead of 75s. Tune `LIVE_LEAD_LIMIT` / the dropdown to taste.

---

## How it maps to the résumé bullets

| Résumé claim | Where it lives |
| --- | --- |
| "orchestrates a multi-step LLM workflow" | [`app/orchestrator.py`](app/orchestrator.py) - plan → enrich → qualify |
| "qualify inbound leads by querying external enrichment APIs" | [`app/enrichment.py`](app/enrichment.py) (provider) + [`app/scoring.py`](app/scoring.py) (ICP) |
| "structured function calling" | [`app/llm.py`](app/llm.py) - forced tool calls `plan_enrichment` / `submit_qualification` |
| "retry logic to gracefully handle rate limits and upstream API failures" | [`app/retry.py`](app/retry.py) - exp. backoff + jitter, honors `Retry-After`, skips non-retryable |
| "~95% successful enrichment rate" | computed **live** in [`app/pipeline.py`](app/pipeline.py) from real run outcomes |

---

## The workflow (per lead)

```
            ┌─ Step 1 ──────────────┐   ┌─ Step 2 ──────────────┐   ┌─ Step 3 ──────────────┐
 inbound →  │ LLM: plan_enrichment  │ → │ Enrichment API        │ → │ LLM: submit_          │ → routed
   lead     │ (structured tool call)│   │ + retry / backoff     │   │ qualification (tool)  │   to sales
            └───────────────────────┘   └───────────────────────┘   └───────────────────────┘
                                              │
                                  429 / 502 → retry w/ jitter
                                  404       → non-retryable, fail fast
```

- **Tier A** (≥75) → Route to AE, same-day  ·  **Tier B** (55-74) → SDR sequence
- **Tier C** (35-54) → Nurture  ·  **Disqualified** (<35 or off-ICP) → self-serve

---

## Talking points for the interview

**"Walk me through the architecture."**
Three decoupled layers. The **orchestrator** runs a per-lead state machine:
the LLM makes a structured `plan_enrichment` call, we hit the external
enrichment provider through a **retry layer**, then the LLM makes a
`submit_qualification` call. The interface (FastAPI/SSE here, Slack in the
original) is just a thin entry point - `process_lead()` doesn't know or care who
called it. That separation is why swapping Slack for a web UI was a one-file change.

**"Why structured function calling instead of parsing text?"**
The model is *forced* to return a tool call whose arguments are validated against
a JSON schema (and again by Pydantic). No regex, no "the model returned prose
this time" failures. If a field is missing we backfill deterministically. That's
what makes an LLM step safe to put in a pipeline.

**"How do you get 95% reliability talking to a flaky third party?"**
Two ideas. First, classify errors: 429/502 are **transient** → exponential
backoff with full jitter (and I respect a server `Retry-After`); a 404 "no
record" is **terminal** → I fail fast instead of burning retries. Second, the
number is *measured, not asserted* - the provider injects ~25% transient failures
per call, retries recover almost all of them, and one company genuinely has no
record, so the run lands at 19/20 = **95%** every time. I'd rather show a real
95% than claim 100%.

**"The model takes 15 seconds a call - how is this usable?"**
I separated *latency* from *throughput*. The proxy adds a fixed ~15s per call I
can't shrink, so instead I shrink the number of calls and the wall-clock: one LLM
call per lead (the enrichment-planning step is rule-derivable, so I don't spend a
round-trip on it), and I fan calls out concurrently - I verified the proxy handles
parallelism, so 5 leads complete in one ~15s wave instead of 75s. The full-queue
demo runs on the deterministic engine; the live engine proves the integration on a
capped subset. In production this is exactly where you'd move to an async queue.

**"What's mocked and what's real?"**
The enrichment vendor is mocked so the demo is deterministic and offline - but
it behaves like a real HTTP client (latency, 429s, 502s, 404s). The retry logic,
the scoring, the orchestration, the persistence, and the function-calling
contract are all real. Point `LLM_BASE_URL` at a live model and the LLM steps
become real calls with zero code changes.

**"How would you put Slack back on top of this?"**
A Slack Bolt handler on a `message`/slash-command event would call the exact same
`process_lead()` / `run_pipeline()`, then post the tier + recommended action back
to the channel as a Block Kit message. The core never changes.

**"How would you take this to production?"**
Swap the mock provider for a real client (Clearbit/Apollo/Telnyx Lookup), move
retries to a task queue (Celery/RQ) for async + idempotency, add a per-provider
circuit breaker, cache enrichment by domain, log every tool call for eval/audit,
and track enrichment-rate + tier-distribution as live metrics (the dashboard is
the seed of that).

---

## Project layout

```
revops-agent/
├─ app/
│  ├─ orchestrator.py   # per-lead multi-step workflow
│  ├─ llm.py            # mock + OpenAI-compatible + Anthropic backends, tool calling
│  ├─ enrichment.py     # mock external provider (429/502/404 + latency)
│  ├─ retry.py          # exponential backoff + jitter
│  ├─ scoring.py        # ICP scoring → tier / score / reason
│  ├─ pipeline.py       # batch runner + live metrics
│  ├─ db.py             # SQLite (leads + qualified outbound records)
│  ├─ seed_data.py      # 20 demo inbound leads + firmographics
│  └─ api.py            # FastAPI + SSE streaming
├─ web/index.html       # live dashboard (vanilla JS, EventSource)
├─ run_demo.py          # CLI report
└─ requirements.txt
```

## API

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/` | dashboard |
| GET | `/api/health` | active LLM backend |
| GET | `/api/leads` | seeded inbound leads |
| GET | `/api/run/stream` | **SSE** - one event per lead, then aggregate metrics |
| POST | `/api/run` | non-streaming batch (results + metrics) |
| GET | `/api/results` | persisted outbound records + metrics |
| POST | `/api/reset` | re-seed the demo DB |

Project write-up: https://www.samcodeman.com/work/relay
