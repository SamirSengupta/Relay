"""The per-lead multi-step workflow.

  Step 1 (LLM, function call) : plan_enrichment  - decide what to look up
  Step 2 (external API + retry): enrich          - query the enrichment provider
  Step 3 (LLM, function call) : submit_qualification - score & route the lead

Every step appends a human-readable line to `steps` so the UI can show the
agent "thinking" live, including retries and fallbacks.
"""
from __future__ import annotations

from time import perf_counter

from . import enrichment as enrich_api
from .config import settings
from .enrichment import CompanyNotFoundError, EnrichmentError
from .models import Enrichment, Lead, LeadResult
from .retry import RetryExhausted, call_with_retry


def process_lead(lead: Lead, llm) -> LeadResult:
    t0 = perf_counter()
    steps: list[str] = []
    if hasattr(llm, "reset"):
        llm.reset()

    def finish(**kw) -> LeadResult:
        return LeadResult(
            lead=lead,
            model_used=getattr(llm, "name", "llm"),
            used_fallback=bool(getattr(llm, "fell_back", False)),
            latency_ms=int((perf_counter() - t0) * 1000),
            steps=steps,
            **kw,
        )

    try:
        # Step 1 - LLM plans the enrichment (structured function call)
        plan = llm.plan(lead)
        steps.append(f"🧠 plan_enrichment → {plan.domain} (priority: {plan.priority})")

        # Step 2 - call the external enrichment API with retry/backoff
        def _do():
            return enrich_api.lookup(plan.domain)

        def _on_retry(attempt, exc, delay):
            steps.append(f"♻️ retry {attempt}: {exc} → backoff {delay:.2f}s")

        try:
            record, attempts = call_with_retry(
                _do,
                max_attempts=settings.max_attempts,
                base_delay=settings.retry_base_delay,
                max_delay=settings.retry_max_delay,
                on_retry=_on_retry,
            )
            enrichment = Enrichment(**record)
            steps.append(
                f"✅ enriched via {enrichment.source} in {attempts} attempt(s)"
            )
        except CompanyNotFoundError as exc:
            steps.append(f"⛔ {exc} (non-retryable) → enrichment failed")
            return finish(status="enrichment_failed", enrichment_attempts=1,
                          error=str(exc))
        except RetryExhausted as exc:
            steps.append(f"⛔ enrichment failed after {exc.attempts} attempts")
            return finish(status="enrichment_failed", enrichment_attempts=exc.attempts,
                          error=str(exc.last))

        # Step 3 - LLM qualifies the lead (structured function call)
        qual = llm.qualify(lead, enrichment)
        flag = " [mock fallback]" if getattr(llm, "fell_back", False) else ""
        steps.append(f"🎯 submit_qualification → Tier {qual.tier} · {qual.score}{flag}")

        return finish(status="processed", enrichment=enrichment,
                      qualification=qual, enrichment_attempts=attempts)

    except EnrichmentError as exc:  # defensive - shouldn't reach here
        steps.append(f"⛔ enrichment error: {exc}")
        return finish(status="enrichment_failed", error=str(exc))
    except Exception as exc:  # never let one bad lead kill the batch
        steps.append(f"💥 unexpected error: {exc}")
        return finish(status="error", error=str(exc))
