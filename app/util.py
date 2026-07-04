"""Small shared helpers."""
from __future__ import annotations

import re

from .models import Lead

GENERIC_EMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "proton.me",
    "aol.com",
}


def company_domain(lead: Lead) -> str:
    """Best-effort company domain for a lead: corporate email domain, else a
    slug derived from the company name."""
    email = (lead.email or "").lower().strip()
    if "@" in email:
        dom = email.split("@", 1)[1].strip()
        if dom and dom not in GENERIC_EMAIL_DOMAINS:
            return dom
    slug = re.sub(r"[^a-z0-9]", "", (lead.company or "").lower())
    return f"{slug or 'unknown'}.com"
