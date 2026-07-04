"""Runtime configuration, loaded from environment variables (.env supported).

Everything has a safe default so the project runs with ZERO setup. Point the
LLM at a real backend by setting LLM_BASE_URL / LLM_API_KEY / LLM_MODEL.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # python-dotenv is optional
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
WEB_DIR = BASE_DIR / "web"
DB_PATH = str(DATA_DIR / "revops.db")


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return float(default)


def _i(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return int(default)


@dataclass
class Settings:
    # --- LLM backend ---------------------------------------------------------
    # "auto" picks a real backend if creds exist, else the offline mock.
    llm_backend: str = os.getenv("LLM_BACKEND", "auto").lower()
    llm_api_key: str = (
        os.getenv("LLM_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or os.getenv("ANTHROPIC_API_KEY")
        or ""
    )
    llm_base_url: str = os.getenv("LLM_BASE_URL", "").rstrip("/")
    llm_model: str = os.getenv("LLM_MODEL", "")
    llm_timeout: float = _f("LLM_TIMEOUT", 30.0)
    # When false, the (rule-derivable) plan_enrichment step skips the LLM and is
    # computed deterministically - halves real-LLM round-trips per lead.
    llm_plan_step: bool = os.getenv("LLM_PLAN_STEP", "false").lower() in {"1", "true", "yes"}
    # Concurrency used when running against a slow remote LLM.
    pipeline_concurrency: int = _i("PIPELINE_CONCURRENCY", 6)
    # Default cap on leads per live run (the dashboard can override per-request).
    live_lead_limit: int = _i("LIVE_LEAD_LIMIT", 5)

    # --- Mock enrichment API behavior (so retries/failures are demoable) -----
    transient_failure_rate: float = _f("ENRICH_TRANSIENT_FAIL_RATE", 0.25)
    enrich_min_latency_ms: float = _f("ENRICH_MIN_LATENCY_MS", 40.0)
    enrich_max_latency_ms: float = _f("ENRICH_MAX_LATENCY_MS", 160.0)

    # --- Retry policy --------------------------------------------------------
    max_attempts: int = _i("RETRY_MAX_ATTEMPTS", 5)
    retry_base_delay: float = _f("RETRY_BASE_DELAY", 0.15)
    retry_max_delay: float = _f("RETRY_MAX_DELAY", 1.0)

    def resolve_backend(self) -> str:
        if self.llm_backend in {"mock", "openai", "anthropic"}:
            return self.llm_backend
        # auto
        if self.llm_base_url and self.llm_api_key:
            return "openai"  # OpenAI-compatible covers most custom/proxy APIs
        if os.getenv("ANTHROPIC_API_KEY"):
            return "anthropic"
        if os.getenv("OPENAI_API_KEY"):
            return "openai"
        return "mock"


settings = Settings()


# Curated model choices shown in the Settings panel. (2 Anthropic, 2 Google,
# 1 OpenAI.) All are served by the OpenAI-compatible proxy.
MODEL_OPTIONS = [
    {
        "id": "claude-sonnet-4-6",
        "provider": "Anthropic",
        "label": "Claude Sonnet 4.6",
        "speed": "Fast",
        "reason": "Best all-round default. Strong reasoning and very reliable tool calling, but faster and cheaper than Opus. Use this for demos and everyday volume.",
    },
    {
        "id": "claude-opus-4-6-thinking",
        "provider": "Anthropic",
        "label": "Claude Opus 4.6 (thinking)",
        "speed": "Slow",
        "reason": "Deepest reasoning for borderline or high-value leads where judgment matters most. Highest quality, but the slowest and most expensive.",
    },
    {
        "id": "gemini-3.1-pro-low",
        "provider": "Google",
        "label": "Gemini 3.1 Pro",
        "speed": "Medium",
        "reason": "Google's capable model. Solid reasoning at lower cost, and a strong non-Anthropic option if you want provider diversity or a second opinion.",
    },
    {
        "id": "gemini-3-flash",
        "provider": "Google",
        "label": "Gemini 3 Flash",
        "speed": "Very fast",
        "reason": "Optimized for speed and cost. Best when you need to qualify a large volume of leads quickly and the calls are relatively simple.",
    },
    {
        "id": "gpt-oss-120b-medium",
        "provider": "OpenAI",
        "label": "GPT-OSS 120B",
        "speed": "Medium",
        "reason": "Open-weight GPT model. Useful for provider diversity, or self-hosted / on-prem setups where data cannot leave your own infrastructure.",
    },
]


def set_active_model(model_id: str) -> None:
    """Change the model used for live runs at runtime (session only)."""
    settings.llm_model = model_id
