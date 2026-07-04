"""Retry with exponential backoff + jitter.

Honors `retryable` on the raised error (so a 404 short-circuits immediately
instead of wasting attempts) and respects a server-provided `retry_after`.
"""
from __future__ import annotations

import random
import time
from typing import Callable, Optional, Tuple, TypeVar

from .enrichment import EnrichmentError, RateLimitError

T = TypeVar("T")


class RetryExhausted(Exception):
    def __init__(self, attempts: int, last: Exception):
        super().__init__(f"Exhausted after {attempts} attempt(s): {last}")
        self.attempts = attempts
        self.last = last


def call_with_retry(
    fn: Callable[[], T],
    *,
    max_attempts: int,
    base_delay: float,
    max_delay: float,
    on_retry: Optional[Callable[[int, Exception, float], None]] = None,
) -> Tuple[T, int]:
    """Call `fn` until it succeeds or attempts run out.

    Returns (result, attempts_used). Raises the original error if it is
    non-retryable, or RetryExhausted if every attempt failed.
    """
    last: Optional[Exception] = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn(), attempt
        except EnrichmentError as exc:
            last = exc
            if not getattr(exc, "retryable", False):
                raise  # e.g. 404 - don't burn attempts
            if attempt >= max_attempts:
                raise RetryExhausted(attempt, exc)
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            delay += random.uniform(0, base_delay)  # full jitter
            if isinstance(exc, RateLimitError):
                delay = max(delay, exc.retry_after)
            if on_retry:
                on_retry(attempt, exc, delay)
            time.sleep(delay)
    # unreachable, but keeps type-checkers happy
    raise RetryExhausted(max_attempts, last or RuntimeError("unknown"))
