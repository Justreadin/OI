"""System-managed regional identity inferred only from trusted edge evidence.

This is deliberately separate from candidate-declared residence, citizenship,
work authorisation, opportunity preferences and billing jurisdiction.
"""
from __future__ import annotations
import os
from datetime import datetime, timezone

EDGE_COUNTRY_HEADERS = ("cf-ipcountry", "x-vercel-ip-country")


def detect_regional_identity(headers) -> dict:
    """Return a cautious inference. Edge country headers require explicit proxy trust."""
    trusted = os.getenv("VARDINAL_TRUST_EDGE_COUNTRY_HEADERS", "false").lower() in {"1", "true", "yes"}
    country_code = None
    evidence = []
    if trusted:
        for key in EDGE_COUNTRY_HEADERS:
            value = headers.get(key)
            if value:
                value = str(value).strip().upper()
                if len(value) == 2 and value.isalpha() and value != "XX":
                    country_code = value
                    evidence.append({"signal": "trusted_edge_country", "source": key})
                    break
    locale = headers.get("accept-language", "")[:80]
    if locale:
        evidence.append({"signal": "browser_locale", "value": locale})
    # Locale is supporting context only. It never establishes a country.
    return {
        "country_code": country_code,
        "status": "confirmed" if country_code else "unconfirmed",
        "confidence": 0.95 if country_code else 0.0,
        "evidence": evidence,
        "method": "trusted_edge_ip_country" if country_code else "insufficient_trusted_evidence",
        "detected_at": datetime.now(timezone.utc),
        "user_editable": False,
        "citizenship_inferred": False,
        "work_authorisation_inferred": False,
        "billing_jurisdiction_established": False,
    }


def persist_regional_identity(user_ref, detected: dict) -> dict:
    """Save first detection; only append a change when a new confirmed country exists."""
    ref = user_ref.collection("regional_identity").document("current")
    snap = ref.get()
    previous = snap.to_dict() if snap.exists else None
    if previous and previous.get("status") == "confirmed":
        if detected.get("country_code") != previous.get("country_code"):
            # A changed edge observation is evidence for review, not an automatic move.
            ref.set({"pending_observation": detected, "last_observed_at": detected["detected_at"]}, merge=True)
        return previous
    if detected.get("status") == "confirmed":
        ref.set(detected, merge=True)
        user_ref.collection("regional_identity_history").document(detected["detected_at"].strftime("%Y%m%dT%H%M%S%fZ")).set(detected)
        return detected
    if not previous:
        ref.set(detected, merge=True)
        return detected
    return previous
