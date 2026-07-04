"""CLI demo runner.

    py run_demo.py

Runs the full pipeline over the demo DB and prints a qualification report.
Handy as a backup if you'd rather not show the web UI live.
"""
from __future__ import annotations

from app import db
from app.config import settings
from app.pipeline import compute_metrics, iter_pipeline

TIER_LABEL = {"A": "A", "B": "B", "C": "C", "Disqualified": "DQ"}


def main() -> None:
    db.init_db()
    print("=" * 78)
    print("  Relay - Inbound Lead Qualification")
    print(f"  LLM backend: {settings.resolve_backend()}    "
          f"model: {settings.llm_model or '(default)'}")
    print("=" * 78)
    print(f"  {'#':>2}  {'Company':<20} {'Tier':<5} {'Score':>5}  {'Att':>3}  "
          f"{'ms':>5}  Status")
    print("-" * 78)

    results = []
    for res in iter_pipeline():
        results.append(res)
        q = res.qualification
        tier = TIER_LABEL.get(q.tier, "-") if q else "-"
        score = q.score if q else "-"
        status = res.status if res.status != "processed" else (
            "QUALIFIED" if (q and q.qualified) else "passed")
        print(f"  {res.lead.id:>2}  {res.lead.company[:20]:<20} {tier:<5} "
              f"{str(score):>5}  {res.enrichment_attempts:>3}  {res.latency_ms:>5}  {status}")

    m = compute_metrics(results)
    print("-" * 78)
    print(f"  Leads processed       : {m['total']}")
    print(f"  Successfully enriched : {m['enriched']}/{m['total']}  "
          f"({m['enrichment_success_rate']}%)   <-- enrichment success rate")
    print(f"  Qualified (Tier A/B)  : {m['qualified']}  ({m['qualified_rate']}%)")
    print(f"  Tier breakdown        : {m['tiers']}")
    print(f"  Transient retries     : {m['total_retries']} recovered")
    print(f"  Avg latency / lead    : {m['avg_latency_ms']} ms")
    print("=" * 78)


if __name__ == "__main__":
    main()
