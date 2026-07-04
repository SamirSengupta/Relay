"""Pydantic schemas shared across the pipeline and the API layer."""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class Lead(BaseModel):
    """An inbound lead, e.g. a "Contact Sales" / "Request a demo" form fill."""

    id: int
    name: str
    email: str
    company: str
    title: str
    message: str = ""
    source: str = "inbound_form"
    created_at: Optional[str] = None


class Enrichment(BaseModel):
    """Firmographic data returned by the (mock) external enrichment API."""

    domain: Optional[str] = None
    industry: Optional[str] = None
    employee_count: Optional[int] = None
    annual_revenue_usd: Optional[int] = None
    country: Optional[str] = None
    funding_stage: Optional[str] = None
    tech_stack: List[str] = Field(default_factory=list)
    found: bool = True
    source: str = "MockEnrichAPI"


class EnrichmentPlan(BaseModel):
    """Output of the LLM's first function call: what/why to enrich."""

    domain: str
    rationale: str = ""
    priority: str = "normal"  # low | normal | high


class Qualification(BaseModel):
    """Output of the LLM's second function call: the qualification decision."""

    tier: str  # "A" | "B" | "C" | "Disqualified"
    score: int = Field(ge=0, le=100)
    qualified: bool
    reason: str
    recommended_action: str


class LeadResult(BaseModel):
    """The full outcome of running one lead through the pipeline."""

    lead: Lead
    enrichment: Optional[Enrichment] = None
    qualification: Optional[Qualification] = None
    status: str = "pending"  # processed | enrichment_failed | error
    enrichment_attempts: int = 0
    model_used: str = ""
    used_fallback: bool = False
    latency_ms: int = 0
    error: Optional[str] = None
    steps: List[str] = Field(default_factory=list)
