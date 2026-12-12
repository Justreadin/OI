"""Global, country-neutral profile preference validation."""
from __future__ import annotations
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re

def normalize_country(value: str | None):
    raw=(value or "").strip()
    if not raw: return "", ""
    import pycountry
    try: country=pycountry.countries.lookup(raw)
    except LookupError as exc: raise ValueError(f"Unknown ISO 3166 country: {raw}") from exc
    return country.name, country.alpha_2

def normalize_currency(value: str | None):
    raw=(value or "").strip().upper()
    if not raw: return ""
    if not re.fullmatch(r"[A-Z]{3}",raw): raise ValueError("Currency must be a three-letter ISO 4217 code")
    import pycountry
    currency=pycountry.currencies.get(alpha_3=raw)
    if not currency: raise ValueError(f"Unknown ISO 4217 currency code: {raw}")
    return currency.alpha_3

def validate_timezone(value: str | None):
    raw=(value or "").strip()
    if not raw: return ""
    try: ZoneInfo(raw)
    except ZoneInfoNotFoundError as exc: raise ValueError(f"Unknown IANA time zone: {raw}") from exc
    return raw

def normalize_country_list(value: str | None):
    raw=(value or "").strip()
    if not raw: return ""
    items=[]
    for part in raw.split(","):
        name,code=normalize_country(part)
        if code and code not in [x.split("|")[-1] for x in items]: items.append(f"{name}|{code}")
    return ",".join(items)


def assess_candidate_eligibility(geography: dict | None, preferences: dict | None) -> dict:
    """Evaluate only explicit, structured geographic evidence against candidate context.

    Returns `likely`, `restricted`, or `verify`. This is an information-quality
    assessment, not legal advice or a determination of immigration/work rights.
    """
    geography = geography if isinstance(geography, dict) else {}
    preferences = preferences if isinstance(preferences, dict) else {}

    def codes(values):
        result=set()
        for value in values or []:
            try:
                _, code=normalize_country(str(value))
                if code: result.add(code)
            except ValueError:
                continue
        return result

    residence=""
    try: residence=normalize_country(preferences.get("residence_country"))[1]
    except ValueError: pass
    citizenship=""
    try: citizenship=normalize_country(preferences.get("citizenship"))[1]
    except ValueError: pass
    authorised=codes(str(preferences.get("authorised_countries") or "").split(","))
    if preferences.get("work_authorisation_mode")=="residence_country" and residence:
        authorised.add(residence)
    candidate_locations={x for x in (residence,*authorised) if x}

    eligible=codes(geography.get("eligible_country_codes"))
    restricted=codes(geography.get("restricted_country_codes"))
    required_citizenship=codes(geography.get("required_citizenship_codes"))
    if required_citizenship:
        if not citizenship:
            return {"status":"verify","basis":"citizenship_restriction_present_candidate_citizenship_missing","matched_country_codes":[],"evidence_codes":sorted(required_citizenship)}
        if citizenship not in required_citizenship:
            return {"status":"restricted","basis":"candidate_citizenship_conflicts_with_explicit_requirement","matched_country_codes":[],"evidence_codes":sorted(required_citizenship)}
    requires_sponsorship=preferences.get("work_authorisation_mode")=="sponsorship_required"
    sponsorship_available=geography.get("sponsorship_available")
    if requires_sponsorship and sponsorship_available is False:
        return {"status":"restricted","basis":"candidate_requires_sponsorship_but_employer_explicitly_does_not_sponsor","matched_country_codes":[],"evidence_codes":[]}
    if requires_sponsorship and sponsorship_available is None:
        return {"status":"verify","basis":"candidate_requires_sponsorship_employer_policy_unknown","matched_country_codes":[],"evidence_codes":[]}
    status=str(geography.get("eligibility_status") or "unknown")
    worldwide=bool(geography.get("worldwide_claimed")) or status=="worldwide_claimed_unverified"

    if eligible:
        if not candidate_locations:
            return {"status":"verify","basis":"employer_country_allowlist_present_candidate_context_missing","matched_country_codes":[],"evidence_codes":sorted(eligible)}
        matched=candidate_locations & eligible
        if matched:
            return {"status":"likely","basis":"candidate_country_matches_explicit_employer_allowlist","matched_country_codes":sorted(matched),"evidence_codes":sorted(eligible)}
        return {"status":"restricted","basis":"candidate_country_not_in_explicit_employer_allowlist","matched_country_codes":[],"evidence_codes":sorted(eligible)}
    if restricted:
        conflict=candidate_locations & restricted
        if conflict:
            return {"status":"restricted","basis":"candidate_country_matches_explicit_restriction","matched_country_codes":sorted(conflict),"evidence_codes":sorted(restricted)}
        if candidate_locations:
            return {"status":"likely","basis":"candidate_country_not_in_explicit_restricted_country_list_only","matched_country_codes":sorted(candidate_locations),"evidence_codes":sorted(restricted)}
        return {"status":"verify","basis":"candidate_context_missing_for_restriction_check","matched_country_codes":[],"evidence_codes":sorted(restricted)}
    if status=="explicitly_eligible":
        if candidate_locations:
            return {"status":"likely","basis":"source_explicitly_marks_geography_eligible_but_candidate_scope_not_fully_resolved","matched_country_codes":sorted(candidate_locations),"evidence_codes":[]}
        return {"status":"verify","basis":"candidate_residence_and_work_authorisation_missing","matched_country_codes":[],"evidence_codes":[]}
    if status=="explicitly_restricted":
        return {"status":"verify","basis":"restriction_marked_without_structured_restricted_country_codes","matched_country_codes":[],"evidence_codes":[]}
    if worldwide:
        return {"status":"verify","basis":"worldwide_claim_requires_employer_level_verification","matched_country_codes":[],"evidence_codes":[]}
    return {"status":"verify","basis":"no_sufficient_structured_eligibility_evidence","matched_country_codes":[],"evidence_codes":[]}
