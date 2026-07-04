"""ICP (Ideal Customer Profile) scoring.

Encodes who a CPaaS / communications-API company wants to talk to, and turns
firmographics into a 0-100 fit score, a tier, and a human-readable rationale.

The mock LLM uses this directly; the real-LLM path uses it as a deterministic
fallback so the demo can never produce an empty decision.
"""
from __future__ import annotations

from .models import Enrichment, Lead, Qualification

# Vertical fit weights (1.0 == bullseye). Anything not listed is off-ICP.
TARGET_INDUSTRIES = {
    "saas": 1.0,
    "fintech": 1.0,
    "healthcare tech": 1.0,
    "logistics": 1.0,
    "contact center": 1.0,
    "customer support": 1.0,
    "telecom": 1.0,
    "e-commerce": 0.9,
    "iot": 0.9,
    "media": 0.8,
    "martech": 0.8,
    "data/ai": 0.7,
}

# Tech that signals existing communications spend → high intent / displaceable.
COMMS_SIGNALS = {
    "twilio", "plivo", "vonage", "sip", "voip", "webrtc",
    "genesys", "five9", "sendgrid", "mqtt",
}

# Where we can sell / support today.
TARGET_REGIONS = {
    "united states", "canada", "united kingdom", "germany",
    "netherlands", "france", "ireland", "australia",
}

# Decision-maker signals in the contact's title ("manager" alone is too weak).
SENIOR_TITLE_TOKENS = [
    "chief", "cto", "ceo", "coo", "cio", "cfo",
    "vp", "vice president", "head", "director", "founder",
]

ACTIONS = {
    "A": "Route to AE - same-day outreach",
    "B": "Assign to SDR sequence",
    "C": "Add to nurture campaign",
    "Disqualified": "Disqualify - route to self-serve",
}


def _size_score(emp: int | None) -> int:
    if not emp:
        return 0
    if emp < 25:
        return 5
    if emp < 100:
        return 12
    if emp < 250:
        return 20
    if emp < 1000:
        return 28
    return 35


def _revenue_score(rev: int | None) -> int:
    if not rev:
        return 0
    if rev < 1_000_000:
        return 2
    if rev < 10_000_000:
        return 8
    if rev < 50_000_000:
        return 15
    if rev < 200_000_000:
        return 22
    return 25


def _industry_fit(industry: str | None) -> float:
    if not industry:
        return 0.0
    return TARGET_INDUSTRIES.get(industry.strip().lower(), 0.0)


def _has_comms_signal(stack: list[str]) -> list[str]:
    found = []
    for t in stack or []:
        if t.strip().lower() in COMMS_SIGNALS:
            found.append(t)
    return found


def _is_decision_maker(title: str) -> bool:
    t = (title or "").lower()
    return any(tok in t for tok in SENIOR_TITLE_TOKENS)


def _tier_for(score: int) -> str:
    if score >= 75:
        return "A"
    if score >= 55:
        return "B"
    if score >= 35:
        return "C"
    return "Disqualified"


def score_lead(lead: Lead, enr: Enrichment) -> Qualification:
    """Deterministic ICP scoring used to produce a structured Qualification."""
    industry_fit = _industry_fit(enr.industry)
    comms = _has_comms_signal(enr.tech_stack)
    decision_maker = _is_decision_maker(lead.title)
    region_ok = (enr.country or "").strip().lower() in TARGET_REGIONS

    size = _size_score(enr.employee_count)
    revenue = _revenue_score(enr.annual_revenue_usd)
    industry = round(industry_fit * 15)
    comms_score = 15 if comms else 0
    title_score = 10 if decision_maker else 3

    score = size + revenue + industry + comms_score + title_score
    if not region_ok:
        score = int(score * 0.85)  # sellable but lower priority

    # Off-ICP vertical caps the score regardless of size/revenue.
    off_icp = industry_fit == 0.0
    if off_icp:
        score = min(score, 45)

    score = max(0, min(100, score))
    tier = _tier_for(score)
    qualified = tier in {"A", "B"}

    # Build an explanation that reads like a model wrote it.
    bits = []
    if enr.industry:
        fit_word = "target vertical" if industry_fit >= 0.9 else (
            "adjacent vertical" if industry_fit > 0 else "off-ICP vertical"
        )
        bits.append(f"{enr.industry} ({fit_word})")
    if enr.employee_count:
        bits.append(f"{enr.employee_count:,} employees")
    if enr.annual_revenue_usd:
        bits.append(f"${enr.annual_revenue_usd / 1_000_000:,.0f}M revenue")
    if comms:
        bits.append(f"existing comms stack ({', '.join(comms)}) → high intent")
    bits.append(
        f"decision-maker contact ({lead.title})"
        if decision_maker
        else f"non-decision-maker contact ({lead.title})"
    )
    if not region_ok and enr.country:
        bits.append(f"{enr.country} is outside core sales regions")
    if off_icp:
        bits.append("capped: vertical is outside ICP")

    reason = "; ".join(bits) + "."
    return Qualification(
        tier=tier,
        score=score,
        qualified=qualified,
        reason=reason,
        recommended_action=ACTIONS[tier],
    )
