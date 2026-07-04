"""Mock external enrichment provider.

Stands in for a real vendor (Clearbit / Apollo / ZoomInfo). It deliberately
injects *transient* failures (HTTP 429 / 502) so the retry logic has something
to recover from, and returns a non-retryable 404 for companies it cannot find.
This is what lets the demo show graceful failure handling and a realistic
~95% enrichment success rate - live, not hard-coded.
"""
from __future__ import annotations

import random
import time

from .config import settings
from .seed_data import COMPANY_DB


class EnrichmentError(Exception):
    """Base class. `retryable` tells the retry layer whether to back off."""

    retryable = True
    status_code = 500


class RateLimitError(EnrichmentError):
    retryable = True
    status_code = 429

    def __init__(self, retry_after: float = 0.25):
        super().__init__("429 Too Many Requests")
        self.retry_after = retry_after


class UpstreamError(EnrichmentError):
    retryable = True
    status_code = 502

    def __init__(self, msg: str = "502 Bad Gateway"):
        super().__init__(msg)


class CompanyNotFoundError(EnrichmentError):
    """Non-retryable: the provider has no record for this domain."""

    retryable = False
    status_code = 404

    def __init__(self, domain: str):
        super().__init__(f"404 No enrichment record for '{domain}'")
        self.domain = domain


def lookup(domain: str) -> dict:
    """Single call to the provider. May raise transient or terminal errors.

    Mirrors a real HTTP client: network latency, then either an error or a
    200 with the firmographic payload.
    """
    # simulate network latency
    lo, hi = settings.enrich_min_latency_ms, settings.enrich_max_latency_ms
    time.sleep(random.uniform(lo, hi) / 1000.0)

    # transient failure injection (retryable) - happens to anyone
    if random.random() < settings.transient_failure_rate:
        if random.random() < 0.5:
            raise RateLimitError(retry_after=round(random.uniform(0.2, 0.5), 2))
        raise UpstreamError()

    # terminal failure: provider simply has no record (non-retryable)
    if domain not in COMPANY_DB:
        raise CompanyNotFoundError(domain)

    record = dict(COMPANY_DB[domain])
    record["domain"] = domain
    record["found"] = True
    record["source"] = "MockEnrichAPI"
    return record
