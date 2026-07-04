"""FastAPI app: serves the dashboard and streams the pipeline live over SSE."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from . import db
from .config import MODEL_OPTIONS, WEB_DIR, set_active_model, settings
from .models import LeadResult
from .pipeline import compute_metrics, iter_pipeline

app = FastAPI(title="Relay", version="0.1.0")


def _result_row(res: LeadResult) -> dict:
    enr = res.enrichment
    q = res.qualification
    return {
        "lead_id": res.lead.id,
        "name": res.lead.name,
        "company": res.lead.company,
        "title": res.lead.title,
        "email": res.lead.email,
        "message": res.lead.message,
        "status": res.status,
        "tier": q.tier if q else None,
        "score": q.score if q else None,
        "qualified": bool(q.qualified) if q else False,
        "reason": q.reason if q else None,
        "recommended_action": q.recommended_action if q else None,
        "enrichment_attempts": res.enrichment_attempts,
        "latency_ms": res.latency_ms,
        "model_used": res.model_used,
        "used_fallback": res.used_fallback,
        "error": res.error,
        "steps": res.steps,
        "industry": enr.industry if enr else None,
        "employee_count": enr.employee_count if enr else None,
        "country": enr.country if enr else None,
        "tech_stack": enr.tech_stack if enr else [],
    }


@app.on_event("startup")
def _startup() -> None:
    db.init_db()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(WEB_DIR / "index.html"))


@app.get("/api/health")
def health() -> dict:
    configured = settings.resolve_backend()
    return {
        "status": "ok",
        "llm_backend": configured,
        "llm_model": settings.llm_model or "(default)",
        "live_available": configured != "mock",
        "live_lead_limit": settings.live_lead_limit,
    }


def _resolve_request(backend: Optional[str], limit: Optional[int]):
    """Map a UI request to (backend, limit, concurrency, label)."""
    if backend == "live":
        resolved = settings.resolve_backend()  # e.g. "openai", or "mock" if no creds
        if resolved == "mock":
            return "mock", limit, 1, "mock (no live backend configured)"
        return (resolved,
                limit or settings.live_lead_limit,
                max(1, settings.pipeline_concurrency),
                f"{resolved}:{settings.llm_model}")
    return "mock", limit, 1, "mock"


@app.get("/api/leads")
def leads() -> JSONResponse:
    return JSONResponse([l.model_dump() for l in db.get_leads()])


@app.get("/api/results")
def results() -> JSONResponse:
    rows = [_result_row(r) for r in db.get_results()]
    metrics = compute_metrics(db.get_results())
    return JSONResponse({"results": rows, "metrics": metrics})


@app.post("/api/reset")
def reset() -> JSONResponse:
    db.reset_db()
    return JSONResponse({"ok": True, "leads": len(db.get_leads())})


def _live_model_ids() -> Optional[set]:
    """Ask the proxy which models it actually serves (None if we can't tell)."""
    if not (settings.llm_base_url and settings.llm_api_key):
        return None
    try:
        import httpx

        headers = {"Authorization": f"Bearer {settings.llm_api_key}"}
        with httpx.Client(timeout=5.0) as c:
            r = c.get(f"{settings.llm_base_url}/models", headers=headers)
            r.raise_for_status()
            return {m.get("id") for m in r.json().get("data", [])}
    except Exception:
        return None


@app.get("/api/models")
def models() -> JSONResponse:
    """Curated model options + which ones the proxy is actually serving."""
    available = _live_model_ids()
    active = settings.llm_model
    options = [
        {
            **m,
            "active": m["id"] == active,
            "available": (available is None) or (m["id"] in available),
        }
        for m in MODEL_OPTIONS
    ]
    return JSONResponse({
        "options": options,
        "active": active,
        "backend": settings.resolve_backend(),
        "live_available": settings.resolve_backend() != "mock",
        "checked_live": available is not None,
    })


class ModelChoice(BaseModel):
    model: str


@app.post("/api/settings")
def update_settings(choice: ModelChoice) -> JSONResponse:
    if choice.model not in {m["id"] for m in MODEL_OPTIONS}:
        return JSONResponse({"ok": False, "error": "unknown model"}, status_code=400)
    set_active_model(choice.model)
    return JSONResponse({"ok": True, "active": settings.llm_model})


@app.get("/api/run/stream")
def run_stream(backend: Optional[str] = None, limit: Optional[int] = None) -> StreamingResponse:
    """Server-Sent Events: one message per lead, then a 'done' event with
    aggregate metrics. `backend=live` uses the configured remote LLM on a
    capped, concurrent subset; otherwise the instant mock runs all leads."""
    be, lim, conc, label = _resolve_request(backend, limit)

    def gen():
        collected = []
        meta = {"backend": label, "limit": lim, "concurrency": conc}
        yield f"event: start\ndata: {json.dumps(meta)}\n\n"
        for res in iter_pipeline(backend=be, limit=lim, concurrency=conc):
            collected.append(res)
            yield f"data: {json.dumps(_result_row(res))}\n\n"
        metrics = compute_metrics(collected)
        yield f"event: done\ndata: {json.dumps(metrics)}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/run")
def run_batch(backend: Optional[str] = None, limit: Optional[int] = None) -> JSONResponse:
    """Non-streaming variant: run and return results + metrics."""
    be, lim, conc, _ = _resolve_request(backend, limit)
    results_list = list(iter_pipeline(backend=be, limit=lim, concurrency=conc))
    return JSONResponse({
        "results": [_result_row(r) for r in results_list],
        "metrics": compute_metrics(results_list),
    })
