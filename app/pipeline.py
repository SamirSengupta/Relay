"""Batch runner + metrics over all leads in the demo DB."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Iterator, List, Optional

from . import db
from .config import settings
from .llm import get_llm
from .models import LeadResult
from .orchestrator import process_lead


def compute_metrics(results: List[LeadResult]) -> Dict:
    total = len(results)
    enriched = [r for r in results if r.enrichment is not None]
    qualified = [r for r in results if r.qualification and r.qualification.qualified]
    tiers = {"A": 0, "B": 0, "C": 0, "Disqualified": 0}
    for r in results:
        if r.qualification:
            tiers[r.qualification.tier] = tiers.get(r.qualification.tier, 0) + 1
    total_retries = sum(max(0, r.enrichment_attempts - 1) for r in results)
    avg_latency = round(sum(r.latency_ms for r in results) / total) if total else 0
    return {
        "total": total,
        "enriched": len(enriched),
        "enrichment_failed": total - len(enriched),
        "enrichment_success_rate": round(len(enriched) / total * 100, 1) if total else 0.0,
        "qualified": len(qualified),
        "qualified_rate": round(len(qualified) / total * 100, 1) if total else 0.0,
        "tiers": tiers,
        "total_retries": total_retries,
        "avg_latency_ms": avg_latency,
    }


def _process_one(lead, backend: Optional[str]) -> LeadResult:
    # Fresh LLM instance per lead -> safe to run leads concurrently.
    return process_lead(lead, get_llm(backend))


def iter_pipeline(
    backend: Optional[str] = None,
    limit: Optional[int] = None,
    concurrency: int = 1,
) -> Iterator[LeadResult]:
    """Process leads, persisting and yielding each result as it completes.

    concurrency == 1 preserves deterministic top-to-bottom order (nice for the
    instant mock run); concurrency > 1 fans out across a thread pool (used to
    hide a slow remote LLM behind parallel requests) and yields out of order.
    """
    db.init_db()
    db.clear_results()
    leads = db.get_leads()
    if limit:
        leads = leads[:limit]

    if concurrency <= 1:
        for lead in leads:
            res = _process_one(lead, backend)
            db.save_result(res)
            yield res
        return

    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futures = {ex.submit(_process_one, lead, backend): lead for lead in leads}
        for fut in as_completed(futures):
            res = fut.result()
            db.save_result(res)  # only the generator thread writes -> sqlite-safe
            yield res


def run_pipeline(backend: Optional[str] = None, limit: Optional[int] = None,
                 concurrency: int = 1) -> Dict:
    """Run the whole batch and return aggregate metrics + results."""
    results = list(iter_pipeline(backend, limit, concurrency))
    return {"results": results, "metrics": compute_metrics(results)}
