"""Authoritative Vardinal launch pricing and entitlement catalogue.

Amounts are major currency units. Provider adapters convert to the provider's
required minor-unit representation only at checkout time.
"""
from __future__ import annotations

from copy import deepcopy

PRICING_VERSION = "2026-11-launch-1"
TRIAL_DAYS = 7
INTERVALS = {
    "monthly": {"months": 1, "label": "Monthly"},
    "quarterly": {"months": 3, "label": "3 months"},
    "annual": {"months": 12, "label": "Annual"},
}

REGIONS = {
    "US": {"label": "United States and rest of world", "currency": "USD", "locale": "en-US", "provider": "paddle", "plus": {"monthly": 29, "quarterly": 75, "annual": 290}, "pro": {"monthly": 49, "quarterly": 125, "annual": 490}},
    "GB": {"label": "United Kingdom", "currency": "GBP", "locale": "en-GB", "provider": "paddle", "plus": {"monthly": 23, "quarterly": 59, "annual": 230}, "pro": {"monthly": 39, "quarterly": 99, "annual": 390}},
    "EU": {"label": "Europe (euro)", "currency": "EUR", "locale": "en-IE", "provider": "paddle", "plus": {"monthly": 27, "quarterly": 69, "annual": 270}, "pro": {"monthly": 45, "quarterly": 115, "annual": 450}},
    "BR": {"label": "Brazil", "currency": "BRL", "locale": "pt-BR", "provider": "paddle", "plus": {"monthly": 99, "quarterly": 249, "annual": 990}, "pro": {"monthly": 169, "quarterly": 429, "annual": 1690}},
    "ZA": {"label": "South Africa", "currency": "ZAR", "locale": "en-ZA", "provider": "paddle", "plus": {"monthly": 349, "quarterly": 890, "annual": 3490}, "pro": {"monthly": 599, "quarterly": 1520, "annual": 5990}},
    "NG": {"label": "Nigeria", "currency": "NGN", "locale": "en-NG", "provider": "paystack", "plus": {"monthly": 7500, "quarterly": 19000, "annual": 75000}, "pro": {"monthly": 12500, "quarterly": 31500, "annual": 125000}},
    "IN": {"label": "India", "currency": "INR", "locale": "en-IN", "provider": "paddle", "plus": {"monthly": 799, "quarterly": 1990, "annual": 7990}, "pro": {"monthly": 1299, "quarterly": 3290, "annual": 12990}},
}

COUNTRY_TO_REGION = {
    "US": "US", "CA": "US", "AU": "US", "GB": "GB", "NG": "NG", "IN": "IN", "BR": "BR", "ZA": "ZA",
    **{code: "EU" for code in "IE DE FR ES IT NL BE PT AT FI GR LU SK SI EE LV LT MT CY HR".split()},
}

RESOURCES = {
    "scans": {"label": "Opportunity scans", "period": "day"},
    "dream_companies": {"label": "Dream companies watched", "period": "active"},
    "ai_application_prep": {"label": "AI cover-letter drafts", "period": "month"},
    "ai_screening": {"label": "AI screening answers", "period": "month"},
    "ai_planning": {"label": "AI application plans", "period": "month"},
    "cv_variants": {"label": "CV variants stored", "period": "active"},
    "evidence_files": {"label": "Evidence files stored", "period": "active"},
    "emails_sent": {"label": "Emails sent through Gmail", "period": "month"},
    "share_links": {"label": "Active share links", "period": "active"},
}

LIMITS = {
    "trial": {
        "scans": {"limit": 1, "period": "day"}, "dream_companies": {"limit": 1, "period": "active"},
        "ai_application_prep": {"limit": 5, "period": "trial"}, "ai_screening": {"limit": 5, "period": "trial"},
        "ai_planning": {"limit": 3, "period": "trial"}, "cv_variants": {"limit": 2, "period": "active"},
        "evidence_files": {"limit": 10, "period": "active"}, "emails_sent": {"limit": 5, "period": "trial"},
        "share_links": {"limit": 3, "period": "active"},
    },
    "plus": {
        "scans": {"limit": 5, "period": "day"}, "dream_companies": {"limit": 10, "period": "active"},
        "ai_application_prep": {"limit": 30, "period": "month"}, "ai_screening": {"limit": 30, "period": "month"},
        "ai_planning": {"limit": 15, "period": "month"}, "cv_variants": {"limit": 5, "period": "active"},
        "evidence_files": {"limit": 50, "period": "active"}, "emails_sent": {"limit": 60, "period": "month"},
        "share_links": {"limit": 25, "period": "active"},
    },
    "pro": {
        "scans": {"limit": 15, "period": "day"}, "dream_companies": {"limit": 30, "period": "active"},
        "ai_application_prep": {"limit": 100, "period": "month"}, "ai_screening": {"limit": 100, "period": "month"},
        "ai_planning": {"limit": 50, "period": "month"}, "cv_variants": {"limit": 25, "period": "active"},
        "evidence_files": {"limit": 250, "period": "active"}, "emails_sent": {"limit": 300, "period": "month"},
        "share_links": {"limit": 100, "period": "active"},
    },
}

ALWAYS_INCLUDED = [
    "Unlimited opportunity browsing, search and details",
    "Unlimited applications and the full Application Studio",
    "Employer, eligibility and integrity checks",
    "Revision-bound approval and submission proof",
    "Professional Record, evidence versions and export",
    "Correspondence drafts linked to applications",
]


def region_for_country(country: str | None) -> str:
    code = (country or "").strip().upper()
    return COUNTRY_TO_REGION.get(code, "US")


def catalog_for_country(country: str | None) -> dict:
    detected = (country or "").strip().upper() or None
    region_code = region_for_country(detected)
    region = REGIONS[region_code]
    plans = []
    for plan_id in ("plus", "pro"):
        plans.append({
            "id": plan_id,
            "name": plan_id.title(),
            "prices": {
                interval: {"amount": amount, "currency": region["currency"]}
                for interval, amount in region[plan_id].items()
            },
        })
    return {
        "region": region_code,
        "detected_country": detected,
        "currency": region["currency"],
        "provider": region["provider"],
        "pricing_version": PRICING_VERSION,
        "intervals": deepcopy(INTERVALS),
        "plans": plans,
        "always_included": list(ALWAYS_INCLUDED),
    }


def resolve_price(plan_id: str, interval: str, country: str | None, region_override: str | None = None) -> dict:
    if plan_id not in {"plus", "pro"}:
        raise ValueError("plan_id must be 'plus' or 'pro'")
    if interval not in INTERVALS:
        raise ValueError("billing_interval must be monthly, quarterly or annual")
    region_code = (region_override or region_for_country(country)).strip().upper()
    if region_code not in REGIONS:
        raise ValueError("Unsupported billing_region")
    item = REGIONS[region_code]
    return {
        "plan_id": plan_id,
        "billing_interval": interval,
        "billing_region": region_code,
        "billing_country": (country or "").strip().upper() or None,
        "currency": item["currency"],
        "provider": item["provider"],
        "price_amount": item[plan_id][interval],
        "pricing_version": PRICING_VERSION,
    }
