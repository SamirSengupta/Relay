"""LLM client with structured function calling.

Three interchangeable backends behind one interface:

  * MockLLM       - deterministic, offline, instant. The default + safety net.
  * RemoteLLM     - any OpenAI-compatible endpoint (covers most custom/proxy
                    APIs) or the Anthropic Messages API. Real tool calling.
  * SafeLLM       - wraps a remote backend and transparently falls back to the
                    mock on any error, so a flaky API never breaks the demo.

Each backend exposes two structured "function call" steps used by the
orchestrator: plan_enrichment(...) then submit_qualification(...).
"""
from __future__ import annotations

import json
from typing import Any, Dict

from .config import settings
from .models import Enrichment, EnrichmentPlan, Lead, Qualification
from .scoring import ACTIONS, score_lead
from .util import company_domain

# --- Tool (function) schemas -------------------------------------------------

PLAN_PARAMS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "domain": {"type": "string", "description": "Company domain to enrich."},
        "rationale": {"type": "string", "description": "Why this lead is worth enriching."},
        "priority": {"type": "string", "enum": ["low", "normal", "high"]},
    },
    "required": ["domain", "priority"],
}

QUALIFY_PARAMS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "tier": {"type": "string", "enum": ["A", "B", "C", "Disqualified"]},
        "score": {"type": "integer", "minimum": 0, "maximum": 100},
        "qualified": {"type": "boolean"},
        "reason": {"type": "string", "description": "ONE sentence (max ~25 words) naming the single strongest signal. Do NOT restate the tier or list generic ICP criteria."},
        "recommended_action": {"type": "string", "description": "ONE short sentence: the next step only (e.g. 'Route to AE for same-day outreach'). No multi-step playbooks."},
    },
    "required": ["tier", "score", "qualified", "reason", "recommended_action"],
}

SYSTEM_PROMPT = (
    "You are a Relay lead-qualification agent for a Communications Platform "
    "(CPaaS) company selling programmable voice, SMS, SIP trunking and "
    "verification APIs. You qualify inbound leads. Target verticals: SaaS, "
    "Fintech, Healthcare Tech, Logistics, Contact Center/Support, Telecom, "
    "E-commerce, IoT. Existing communications tech in the stack (Twilio, Plivo, "
    "Vonage, SIP, WebRTC, Genesys, Five9) is a strong buying signal. Favor "
    "decision-makers (C-level, VP, Director, Head, Founder) and companies in "
    "US/UK/EU/Canada/Australia. Tiers: A >=75 (AE same-day), B 55-74 (SDR "
    "sequence), C 35-54 (nurture), Disqualified <75 only if off-ICP or tiny. "
    "Be terse: `reason` is ONE sentence on the single strongest signal (no "
    "generic ICP recitation, no restating the tier); `recommended_action` is "
    "ONE short sentence."
)


def _lead_block(lead: Lead) -> str:
    return (
        f"Name: {lead.name}\nTitle: {lead.title}\nCompany: {lead.company}\n"
        f"Email: {lead.email}\nMessage: {lead.message}"
    )


# --- Mock backend ------------------------------------------------------------

class MockLLM:
    name = "mock-llm-v1"

    def plan(self, lead: Lead) -> EnrichmentPlan:
        domain = company_domain(lead)
        priority = "high" if any(
            t in lead.title.lower()
            for t in ("vp", "chief", "head", "director", "founder", "cto", "ceo", "coo")
        ) else "normal"
        return EnrichmentPlan(
            domain=domain,
            rationale=f"Enrich {lead.company} ({domain}) to assess ICP fit and intent.",
            priority=priority,
        )

    def qualify(self, lead: Lead, enr: Enrichment) -> Qualification:
        return score_lead(lead, enr)


# --- Remote backend (OpenAI-compatible or Anthropic) -------------------------

class RemoteLLM:
    def __init__(self, backend: str):
        self.backend = backend  # "openai" | "anthropic"
        self.api_key = settings.llm_api_key
        if not self.api_key:
            raise ValueError("No LLM_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY set")
        if backend == "anthropic":
            self.base_url = settings.llm_base_url or "https://api.anthropic.com"
            self.model = settings.llm_model or "claude-sonnet-4-6"
        else:  # openai-compatible
            self.base_url = settings.llm_base_url or "https://api.openai.com/v1"
            self.model = settings.llm_model or "gpt-4o-mini"
        self.name = f"{backend}:{self.model}"

    # -- public steps --
    def plan(self, lead: Lead) -> EnrichmentPlan:
        # The domain is deterministic from the email; only spend a (slow) LLM
        # round-trip on this step when explicitly enabled.
        if not settings.llm_plan_step:
            return MockLLM().plan(lead)
        user = (
            f"Inbound lead:\n{_lead_block(lead)}\n\n"
            "Call plan_enrichment with the company domain to look up and why."
        )
        args = self._tool_call("plan_enrichment", "Decide what company to enrich.",
                               PLAN_PARAMS, user)
        return EnrichmentPlan(**args)

    def qualify(self, lead: Lead, enr: Enrichment) -> Qualification:
        user = (
            f"Inbound lead:\n{_lead_block(lead)}\n\n"
            f"Enrichment data:\n{enr.model_dump_json(indent=2)}\n\n"
            "Call submit_qualification with your decision."
        )
        args = self._tool_call("submit_qualification", "Submit the qualification decision.",
                               QUALIFY_PARAMS, user)
        # Backfill any field the model omitted so we always get a valid object.
        args.setdefault("qualified", args.get("tier") in {"A", "B"})
        args.setdefault("recommended_action", ACTIONS.get(args.get("tier", "C"), ""))
        return Qualification(**args)

    # -- transport --
    def _tool_call(self, tool_name: str, desc: str, params: dict, user: str) -> dict:
        import httpx

        if self.backend == "anthropic":
            url = f"{self.base_url}/v1/messages"
            payload = {
                "model": self.model,
                "max_tokens": 1024,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": user}],
                "tools": [{"name": tool_name, "description": desc, "input_schema": params}],
                "tool_choice": {"type": "tool", "name": tool_name},
            }
            headers = {
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }
            with httpx.Client(timeout=settings.llm_timeout) as c:
                r = c.post(url, json=payload, headers=headers)
                r.raise_for_status()
                data = r.json()
            for block in data.get("content", []):
                if block.get("type") == "tool_use" and block.get("name") == tool_name:
                    return block.get("input", {})
            raise ValueError("No tool_use block in Anthropic response")

        # OpenAI-compatible
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user},
            ],
            "tools": [{"type": "function", "function": {
                "name": tool_name, "description": desc, "parameters": params}}],
            "tool_choice": {"type": "function", "function": {"name": tool_name}},
        }
        headers = {"Authorization": f"Bearer {self.api_key}",
                   "Content-Type": "application/json"}
        with httpx.Client(timeout=settings.llm_timeout) as c:
            r = c.post(url, json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()
        msg = data["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if not calls:
            raise ValueError("No tool_calls in OpenAI-compatible response")
        return json.loads(calls[0]["function"]["arguments"])


# --- Safety wrapper ----------------------------------------------------------

class SafeLLM:
    """Try the remote backend; fall back to the mock on any failure."""

    def __init__(self, primary, fallback: MockLLM):
        self.primary = primary
        self.fallback = fallback
        self.name = f"{primary.name} (+mock fallback)"
        self.fell_back = False

    def reset(self) -> None:
        self.fell_back = False

    def plan(self, lead: Lead) -> EnrichmentPlan:
        try:
            return self.primary.plan(lead)
        except Exception:
            self.fell_back = True
            return self.fallback.plan(lead)

    def qualify(self, lead: Lead, enr: Enrichment) -> Qualification:
        try:
            return self.primary.qualify(lead, enr)
        except Exception:
            self.fell_back = True
            return self.fallback.qualify(lead, enr)


def get_llm(backend: str | None = None):
    """Factory: pick a backend, always returning something usable.

    `backend` may be "mock", "openai", "anthropic", or None (use settings).
    """
    backend = backend or settings.resolve_backend()
    if backend == "mock":
        return MockLLM()
    try:
        remote = RemoteLLM(backend)
    except Exception:
        return MockLLM()
    return SafeLLM(remote, MockLLM())
