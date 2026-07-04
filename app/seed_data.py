"""Demo dataset.

Single source of truth for both the SQLite seed (inbound leads) and the mock
enrichment provider (firmographics keyed by company domain).

Scenario: we sell a Communications Platform / CPaaS (voice, SMS, SIP, verify
APIs). These are inbound "Contact Sales" leads - well-known companies that plug
texting/calling into their own apps. Firmographics below are illustrative demo
data, not real figures. One lead (Stealth Labs) has no domain in the provider's
database, so it is permanently un-enrichable - that is what keeps the measured
enrichment success rate honest at ~95%.
"""
from __future__ import annotations

# domain -> firmographics returned by the enrichment provider
COMPANY_DB = {
    "uber.com": dict(industry="Logistics", employee_count=5000, annual_revenue_usd=1_000_000_000, country="United States", funding_stage="Public", tech_stack=["Twilio", "AWS", "SIP"]),
    "coinbase.com": dict(industry="Fintech", employee_count=3000, annual_revenue_usd=800_000_000, country="United States", funding_stage="Public", tech_stack=["Plivo", "Stripe"]),
    "doordash.com": dict(industry="Logistics", employee_count=4000, annual_revenue_usd=900_000_000, country="United States", funding_stage="Public", tech_stack=["Twilio"]),
    "airbnb.com": dict(industry="E-commerce", employee_count=6000, annual_revenue_usd=900_000_000, country="United States", funding_stage="Public", tech_stack=["Twilio", "WebRTC"]),
    "instacart.com": dict(industry="Logistics", employee_count=3000, annual_revenue_usd=700_000_000, country="United States", funding_stage="Public", tech_stack=["Twilio", "SIP"]),
    "lyft.com": dict(industry="Logistics", employee_count=3000, annual_revenue_usd=400_000_000, country="United States", funding_stage="Public", tech_stack=["Twilio"]),
    "zoom.us": dict(industry="Telecom", employee_count=7000, annual_revenue_usd=1_000_000_000, country="United States", funding_stage="Public", tech_stack=["WebRTC", "SIP"]),
    "twitch.tv": dict(industry="Media", employee_count=2000, annual_revenue_usd=300_000_000, country="United States", funding_stage="Public", tech_stack=["WebRTC", "SIP"]),
    "shopify.com": dict(industry="E-commerce", employee_count=8000, annual_revenue_usd=1_000_000_000, country="Canada", funding_stage="Public", tech_stack=["Twilio"]),
    "goodrx.com": dict(industry="Healthcare Tech", employee_count=900, annual_revenue_usd=750_000_000, country="United States", funding_stage="Public", tech_stack=["Twilio", "HIPAA"]),
    "notion.so": dict(industry="SaaS", employee_count=500, annual_revenue_usd=100_000_000, country="United States", funding_stage="Series C", tech_stack=["React", "AWS"]),
    "calendly.com": dict(industry="SaaS", employee_count=400, annual_revenue_usd=40_000_000, country="United States", funding_stage="Series B", tech_stack=["Google Cloud"]),
    "grammarly.com": dict(industry="SaaS", employee_count=900, annual_revenue_usd=180_000_000, country="United States", funding_stage="Series C", tech_stack=["AWS"]),
    "webflow.com": dict(industry="SaaS", employee_count=300, annual_revenue_usd=30_000_000, country="United States", funding_stage="Series B", tech_stack=["GCP"]),
    "starbucks.com": dict(industry="Food & Beverage", employee_count=380000, annual_revenue_usd=32_000_000_000, country="United States", funding_stage="Public", tech_stack=["Square"]),
    "walmart.com": dict(industry="Retail", employee_count=2100000, annual_revenue_usd=600_000_000_000, country="United States", funding_stage="Public", tech_stack=["SAP"]),
    "joescoffee.com": dict(industry="Food & Beverage", employee_count=8, annual_revenue_usd=400_000, country="United States", funding_stage="Bootstrapped", tech_stack=["Square"]),
    "dailymoneyblog.com": dict(industry="Media", employee_count=2, annual_revenue_usd=80_000, country="United States", funding_stage="Bootstrapped", tech_stack=["WordPress"]),
    "janedoedesign.com": dict(industry="Design", employee_count=1, annual_revenue_usd=60_000, country="United States", funding_stage="Bootstrapped", tech_stack=[]),
    # NOTE: stealthlabs.ai is intentionally absent -> permanent 404 (not retryable)
}

# Inbound leads. (name, email, company, title, message)
_RAW_LEADS = [
    ("Maya Patel", "maya.patel@uber.com", "Uber", "VP of Engineering", "We need calls and texts for driver and rider updates."),
    ("Daniel Kim", "d.kim@coinbase.com", "Coinbase", "Head of Security", "Looking for text message login codes (2FA)."),
    ("Sara Lopez", "sara@doordash.com", "DoorDash", "Director of Product", "Need delivery texts and driver phone calls."),
    ("James Carter", "james.c@airbnb.com", "Airbnb", "Head of Product", "Want in-app calling and messaging between hosts and guests."),
    ("Priya Shah", "priya@instacart.com", "Instacart", "VP of Operations", "Need texts and calls between shoppers and customers."),
    ("Marcus Bell", "m.bell@lyft.com", "Lyft", "Director of Engineering", "Want private (masked) calling for drivers and riders."),
    ("Emily Zhang", "emily@zoom.us", "Zoom", "VP of Engineering", "Exploring SIP for large-scale call routing."),
    ("Ryan Cooper", "ryan@twitch.tv", "Twitch", "VP of Engineering", "Need call-in audio for live streams."),
    ("Olivia Brown", "olivia@shopify.com", "Shopify", "Director of Platform", "Want order and shipping update texts for our merchants."),
    ("Nina Reddy", "nina@goodrx.com", "GoodRx", "Director of Product", "Need appointment reminder texts and calls."),
    ("Tom Fisher", "tom@notion.so", "Notion", "Product Manager", "Curious about SMS alerts for account activity."),
    ("Grace Lee", "grace@calendly.com", "Calendly", "Growth Manager", "Want text reminders for scheduled meetings."),
    ("Alex Novak", "alex@grammarly.com", "Grammarly", "Product Lead", "Interested in SMS notifications for users."),
    ("Sam Rivera", "sam@webflow.com", "Webflow", "Product Manager", "Exploring texts for form and billing alerts."),
    ("Laura Mills", "laura@starbucks.com", "Starbucks", "Marketing Manager", "Want to text customers about deals and rewards."),
    ("Robert Dean", "r.dean@walmart.com", "Walmart", "Procurement Manager", "Asking about bulk texts for store pickup notices."),
    ("Joe Romano", "joe@joescoffee.com", "Joe's Coffee", "Owner", "Can I text my regulars about daily specials?"),
    ("Casey Ford", "casey@dailymoneyblog.com", "Daily Money Blog", "Blogger", "Can I send my newsletter as a text?"),
    ("Jane Doe", "jane@janedoedesign.com", "Jane Doe Design", "Freelancer", "Freelancer here, just checking pricing."),
    ("Leo Marsh", "leo@stealthlabs.ai", "Stealth Labs", "Co-Founder", "Building something new, exploring our options."),
]


def leads_seed():
    """Return list of lead dicts ready to insert into the DB."""
    rows = []
    for i, (name, email, company, title, message) in enumerate(_RAW_LEADS, start=1):
        rows.append(
            dict(
                id=i,
                name=name,
                email=email,
                company=company,
                title=title,
                message=message,
                source="inbound_form",
                created_at="2026-06-29",
            )
        )
    return rows
