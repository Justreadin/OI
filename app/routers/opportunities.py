
# app/routers/opportunities.py
"""Vardinal opportunity discovery, verification, dream companies, and analytics."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException

from app.routers.auth import get_active_principal, get_db
from app.integrations.browser_assistant import validate_public_url
from app.services.persistence.firestore_shared import SharedOpportunityStore
from app.services.intelligence.global_market import (
    employer_evidence as get_employer_evidence,
    interpret_eligibility,
)
from app.services.intelligence.globalization import (
    assess_candidate_eligibility,
    normalize_country,
)
from app.services.intelligence.intelligence_engine import (
    extract_eligibility_policy,
    verify_employer_identity,
)
from app.services.classification.scoring import explain_score_components
from app.discovery.discovery_intelligence import rank_opportunity
from app.services.persistence.firestore_candidate_domains import CandidateDomainStore
from app.services.billing.service import BillingService, QuotaExceeded

router = APIRouter(tags=["opportunities"])

# ---------------------------------------------------------------------------
# Opportunity search
# ---------------------------------------------------------------------------

@router.get("/api/intelligence/opportunities")
def global_opportunity_intelligence(
    q: str = "", track: str = "", country: str = "", work_mode: str = "",
    eligibility: str = "", min_score: int = 0, limit: int = 100,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    """Candidate-relative, explainable opportunity discovery."""
    if len(q) > 160 or len(track) > 80 or len(work_mode) > 40 or len(eligibility) > 20:
        raise HTTPException(422, "One or more search filters exceed their allowed length")
    if not 1 <= int(limit) <= 200 or not 0 <= int(min_score) <= 100:
        raise HTTPException(422, "limit must be 1–200 and min_score must be 0–100")
    if eligibility and eligibility not in {"likely", "restricted", "verify"}:
        raise HTTPException(422, "Unsupported eligibility filter")
    if country:
        try:
            country = normalize_country(country)[1]
        except ValueError as exc:
            raise HTTPException(422, "country must be a valid ISO country name or code") from exc

    prefs_snap = db.collection("users").document(principal.uid).collection("settings").document("preferences").get()
    prefs = prefs_snap.to_dict() if prefs_snap.exists else {}

    try:
        rows = SharedOpportunityStore(db).list_opportunities(limit=int(limit))
    except Exception as exc:
        raise HTTPException(503, "Opportunity intelligence is temporarily unavailable") from exc

    needle = q.casefold().strip()
    results = []

    for row in rows:
        title = str(row.get("title") or "")
        company = str(row.get("company") or row.get("employer") or "")
        description = str(row.get("description") or "")
        location = str(row.get("location") or "")
        hay = " ".join((title, company, description, location)).casefold()
        if needle and needle not in hay:
            continue

        geo = row.get("geography") or {}
        comp = row.get("compensation") or {}

        structured_eligibility = assess_candidate_eligibility(geo, prefs)
        has_structured_geo = bool(
            geo.get("eligible_country_codes")
            or geo.get("restricted_country_codes")
            or geo.get("required_citizenship_codes")
            or geo.get("eligibility_status") in {
                "explicitly_eligible",
                "explicitly_restricted",
                "worldwide_claimed_unverified",
            }
        )
        breakdown = explain_score_components(
            title, location, description, prefs,
            eligibility_override=structured_eligibility["status"] if has_structured_geo else None,
        )
        base_score = breakdown["score"]
        inferred_track = breakdown["track"]
        inferred_eligibility = breakdown["eligibility"]
        rationale = breakdown["rationale"]
        evidence = breakdown["evidence_quotes"]

        mode = str(row.get("work_mode") or row.get("work_arrangement") or "unknown").casefold()
        if work_mode and work_mode.casefold() not in mode:
            continue
        if track and track.casefold() != str(row.get("track") or inferred_track).casefold():
            continue
        if eligibility and eligibility != inferred_eligibility:
            continue
        if country and country.upper() not in set(geo.get("country_codes") or []) | set(geo.get("eligible_country_codes") or []):
            continue
        if base_score < max(0, min(int(min_score), 100)):
            continue

        source_count = int(row.get("source_count") or 0)
        last_seen = row.get("last_seen_at") or row.get("updated_at")
        age_days = None
        if hasattr(last_seen, "timestamp"):
            age_days = max(0, int((datetime.now(timezone.utc) - last_seen).total_seconds() / 86400))

        deadline = row.get("application_deadline") or row.get("closes_at") or row.get("deadline")
        deadline_status = "unknown"
        if deadline:
            try:
                deadline_dt = deadline if hasattr(deadline, "tzinfo") else datetime.fromisoformat(str(deadline).replace("Z", "+00:00"))
                if deadline_dt.tzinfo is None:
                    deadline_dt = deadline_dt.replace(tzinfo=timezone.utc)
                deadline_status = "expired" if deadline_dt < datetime.now(timezone.utc) else "open"
            except Exception:
                deadline_status = "unparseable"

        quality = {
            "source_count": source_count,
            "last_seen_age_days": age_days,
            "geography_status": geo.get("eligibility_status", "unknown"),
            "compensation_status": "advertised" if comp.get("amount_min") or comp.get("amount_max") or comp.get("amount") else "not_disclosed",
            "freshness": "unknown" if age_days is None else "fresh" if age_days <= 14 else "aging" if age_days <= 45 else "stale",
            "description_present": bool(description.strip()),
            "source_provenance_present": source_count > 0,
            "employer_present": bool(company.strip()),
            "source_verification_status": str(row.get("verification_status") or row.get("source_status") or "unknown"),
            "deadline_status": deadline_status,
        }

        employer_signal = get_employer_evidence(
            company,
            row.get("url") or row.get("apply_url") or "",
            row.get("careers_url") or "",
            row.get("source") or row.get("primary_source") or "",
        )
        eligibility_detail = interpret_eligibility(geo, prefs)
        intelligence = rank_opportunity(row, prefs, base_fit=base_score, eligibility=inferred_eligibility)

        results.append({
            "id": row.get("id") or row.get("canonical_key"),
            "title": title,
            "company": company,
            "location": location,
            "url": row.get("url") or row.get("apply_url"),
            "description": description[:1800],
            "score": intelligence["score"],
            "base_fit_score": base_score,
            "score_explanation": breakdown,
            "discovery_intelligence": intelligence,
            "track": row.get("track") or inferred_track,
            "eligibility": inferred_eligibility,
            "eligibility_detail": eligibility_detail,
            "employer_evidence": employer_signal,
            "rationale": rationale,
            "evidence": evidence,
            "quality": quality,
            "geography": geo,
            "structured_eligibility": structured_eligibility,
            "compensation": comp,
            "work_mode": mode or "unknown",
            "opportunity_type": row.get("opportunity_type") or "unspecified",
        })

    results.sort(key=lambda x: (
        x["quality"]["deadline_status"] == "expired",
        x["eligibility"] != "likely",
        -x["score"],
        x["discovery_intelligence"]["freshness"]["state"] in {"stale", "unknown"},
    ))

    return {
        "opportunities": results,
        "count": len(results),
        "method": "candidate_discovery_rank_v2_5_explainable",
        "interpretation": (
            "The combined score is a transparent discovery ordering signal, "
            "not a probability of hiring or a recommendation to apply. "
            "Eligibility is separate from professional fit. Verify employer "
            "policy and source details before applying."
        ),
        "candidate_context": {
            "residence_country": prefs.get("residence_country") or None,
            "citizenship": prefs.get("citizenship") or None,
            "work_authorisation_mode": prefs.get("work_authorisation_mode") or "unknown",
        },
        "ranking_disclosure": {
            "weights": {
                "existing_candidate_fit": 0.50,
                "semantic_relevance": 0.25,
                "freshness": 0.12,
                "record_quality": 0.08,
                "source_corroboration": 0.05,
            },
            "eligibility_is_separate": True,
            "source_count_is_not_verification": True,
            "freshness_is_last_observed_not_employer_confirmation": True,
        },
    }


# ---------------------------------------------------------------------------
# Analytics overview
# ---------------------------------------------------------------------------

@router.get("/api/analytics/overview")
def analytics_overview(user=Depends(get_active_principal), db=Depends(get_db)):
    """Descriptive candidate-workspace analytics with explicit coverage limitations."""
    repo = CandidateDomainStore(db, user.uid)
    applications = repo.list("applications", 100)
    assessments = repo.list("assessments", 100)
    saved = repo.list("saved_opportunities", 100)
    outcomes = repo.list("outcomes", 100)
    commitments = repo.list("commitments", 100)

    by_state = {}
    for item in applications:
        state = str(item.get("status") or item.get("studio_stage") or "preparing")
        by_state[state] = by_state.get(state, 0) + 1

    by_outcome = {}
    provenance = {"trusted_verification": 0, "employer_reported": 0, "candidate_reported": 0, "unknown": 0}
    for item in outcomes:
        state = str(item.get("outcome") or item.get("status") or "unspecified")
        by_outcome[state] = by_outcome.get(state, 0) + 1
        source = str(item.get("provenance") or item.get("source") or "unknown")
        bucket = (
            "trusted_verification" if source in {"trusted_verification", "employer_api", "employer_email_verified"}
            else "employer_reported" if source in {"employer_reported", "candidate_forwarded_employer_email"}
            else "candidate_reported" if source in {"candidate_assertion", "candidate_reported"}
            else "unknown"
        )
        provenance[bucket] += 1

    overdue = []
    now = datetime.now(timezone.utc)
    for item in commitments:
        if item.get("status") in {"completed", "cancelled"}:
            continue
        raw = item.get("due_at")
        if not raw:
            continue
        try:
            due = raw if hasattr(raw, "tzinfo") else datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            if due.tzinfo is None:
                due = due.replace(tzinfo=timezone.utc)
            if due < now:
                overdue.append(item.get("id"))
        except Exception:
            pass

    return {
        "generated_at": now.isoformat(),
        "counts": {
            "opportunities_saved": len(saved),
            "assessments": len(assessments),
            "applications": len(applications),
            "outcome_records": len(outcomes),
            "commitments": len(commitments),
            "overdue_commitments": len(overdue),
        },
        "application_states": by_state,
        "outcome_states": by_outcome,
        "outcome_provenance": provenance,
        "coverage": {
            "applications_with_outcome_record": len({str(x.get("application_id")) for x in outcomes if x.get("application_id")}),
            "applications_without_recorded_outcome": max(0, len(applications) - len({str(x.get("application_id")) for x in outcomes if x.get("application_id")})),
            "outcome_record_count": len(outcomes),
        },
        "method": "descriptive_candidate_workspace_v1",
        "limitations": [
            "These metrics describe records captured in this workspace, not all activity outside Vardinal.",
            "Missing outcomes are not failures and do not imply an employer did not respond.",
            "Candidate-reported outcomes are not equivalent to independently verified employer outcomes.",
            "Small samples and selection effects prevent causal conclusions.",
        ],
    }


# ---------------------------------------------------------------------------
# Employer verification and eligibility policy
# ---------------------------------------------------------------------------

@router.get("/api/intelligence/employer-verification/{opportunity_id}")
def employer_identity_signals(
    opportunity_id: str,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    row = SharedOpportunityStore(db).get_opportunity(opportunity_id)
    if not row:
        raise HTTPException(404, "Opportunity not found")
    return verify_employer_identity(
        row.get("company") or row.get("employer"),
        row.get("url"),
        row.get("careers_url"),
        row.get("primary_source") or row.get("source"),
        row.get("employer_domains") or [],
    )


@router.get("/api/intelligence/eligibility-policy/{opportunity_id}")
def opportunity_eligibility_policy(
    opportunity_id: str,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    row = SharedOpportunityStore(db).get_opportunity(opportunity_id)
    if not row:
        raise HTTPException(404, "Opportunity not found")
    return extract_eligibility_policy(row.get("description") or "")


# ---------------------------------------------------------------------------
# Employer evidence
# ---------------------------------------------------------------------------

@router.get("/api/intelligence/employer/{opportunity_id}")
def employer_evidence_endpoint(
    opportunity_id: str,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    row = SharedOpportunityStore(db).get_opportunity(opportunity_id)
    if not row:
        raise HTTPException(404, "Opportunity not found")
    return get_employer_evidence(
        row.get("company") or row.get("employer") or "Unknown",
        row.get("url") or "",
        row.get("careers_url") or "",
        row.get("source") or row.get("primary_source") or "",
    )


# ---------------------------------------------------------------------------
# Dream companies
# ---------------------------------------------------------------------------

@router.get("/api/dream-companies")
def list_dream_companies(principal=Depends(get_active_principal), db=Depends(get_db)):
    rows = (
        db.collection("users")
        .document(principal.uid)
        .collection("company_watches")
        .order_by("updated_at", direction="DESCENDING")
        .limit(200)
        .stream()
    )
    return {"companies": [{"id": s.id, **(s.to_dict() or {})} for s in rows]}


@router.post("/api/dream-companies")
def create_dream_company(
    payload: dict,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    name = str(payload.get("name") or "").strip()
    url = str(payload.get("career_url") or "").strip()
    if not name or len(name) > 240:
        raise HTTPException(422, "Company name is required (max 240 characters)")
    if not url or len(url) > 2000:
        raise HTTPException(422, "A public careers URL is required")
    try:
        validate_public_url(url)
    except Exception as exc:
        raise HTTPException(422, "Career page must be a public HTTPS URL") from exc

    roles = payload.get("target_roles") or []
    countries = payload.get("preferred_countries") or []
    if not isinstance(roles, list) or len(roles) > 30 or any(not isinstance(x, str) or len(x) > 100 for x in roles):
        raise HTTPException(422, "target_roles must contain at most 30 short strings")
    if not isinstance(countries, list) or len(countries) > 50 or any(not isinstance(x, str) or len(x) > 80 for x in countries):
        raise HTTPException(422, "preferred_countries must contain at most 50 country names or codes")

    # Server-side Dream Companies entitlement enforcement.
    # This is an active-object cap: editing, pausing, resuming, matching,
    # and deleting an existing record do not consume another slot.
    try:
        BillingService(db).check_capacity(principal.uid, "dream_companies")
    except QuotaExceeded as exc:
        raise HTTPException(402, detail=exc.detail()) from exc

    now = datetime.now(timezone.utc)
    key = uuid.uuid4().hex
    host = (urlparse(url).hostname or "").lower()
    ats = (
        "greenhouse" if "greenhouse.io" in host
        else "lever" if "lever.co" in host
        else "ashby" if "ashbyhq.com" in host
        else "smartrecruiters" if "smartrecruiters.com" in host
        else "workday" if "myworkdayjobs.com" in host
        else "unknown"
    )

    data = {
        "name": name,
        "career_url": url,
        "career_domain": host,
        "ats_platform_detected": ats,
        "identity_status": "candidate_supplied_unverified",
        "identity_confidence": "unverified",
        "enabled": bool(payload.get("enabled", True)),
        "owner_uid": principal.uid,
        "target_roles": roles,
        "preferred_countries": countries,
        "priority": str(payload.get("priority") or "normal") if payload.get("priority") in {"low", "normal", "high"} else "normal",
        "notes": str(payload.get("notes") or "")[:2000],
        "created_at": now,
        "updated_at": now,
        "last_scanned_at": None,
        "last_error": "",
        "last_matched_at": None,
        "last_paused_at": None,
        "last_resumed_at": None,
        "total_opportunities_matched": 0,
        "total_opportunities_applied": 0,
        "record_type": "dream_company",
    }

    company_ref = (
        db.collection("users").document(principal.uid)
        .collection("company_watches").document(key)
    )
    company_ref.create(data)
    company_ref.collection("history").document().create({
        "event": "created",
        "occurred_at": now,
        "priority": data["priority"],
    })
    return {"id": key, **data}


@router.patch("/api/dream-companies/{company_id}")
def update_dream_company(
    company_id: str,
    payload: dict,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    ref = (
        db.collection("users").document(principal.uid)
        .collection("company_watches").document(company_id)
    )
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(404, "Dream company not found")
    old = snap.to_dict() or {}

    allowed = {"name", "enabled", "target_roles", "preferred_countries", "priority", "notes"}
    changes = {k: v for k, v in payload.items() if k in allowed}

    if "career_url" in payload:
        try:
            validate_public_url(str(payload["career_url"]))
        except Exception as exc:
            raise HTTPException(422, "Career page must be a public HTTPS URL") from exc
        changes["career_url"] = str(payload["career_url"])
    if "name" in changes and (not str(changes["name"]).strip() or len(str(changes["name"])) > 240):
        raise HTTPException(422, "Invalid company name")
    if "priority" in changes and changes["priority"] not in {"low", "normal", "high"}:
        raise HTTPException(422, "Invalid priority")
    for field, limit in (("target_roles", 30), ("preferred_countries", 50)):
        if field in changes and (not isinstance(changes[field], list) or len(changes[field]) > limit):
            raise HTTPException(422, "Invalid " + field)
    if "notes" in changes:
        changes["notes"] = str(changes["notes"])[:2000]
    if not changes:
        raise HTTPException(400, "No supported changes supplied")

    now = datetime.now(timezone.utc)
    changes["updated_at"] = now
    if "enabled" in changes and bool(changes["enabled"]) != bool(old.get("enabled", True)):
        event_type = "resumed" if changes["enabled"] else "paused"
        changes["last_resumed_at" if changes["enabled"] else "last_paused_at"] = now
        ref.collection("history").document().create({
            "event": event_type,
            "occurred_at": now,
            "priority": old.get("priority", "normal"),
        })
    ref.update(changes)
    return {"id": company_id, **old, **changes}


@router.delete("/api/dream-companies/{company_id}")
def delete_dream_company(
    company_id: str,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    ref = (
        db.collection("users").document(principal.uid)
        .collection("company_watches").document(company_id)
    )
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(404, "Dream company not found")
    ref.delete()
    return {"deleted": True, "id": company_id}


@router.get("/api/dream-companies/{company_id}/matches")
def dream_company_matches(
    company_id: str,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    user_ref = db.collection("users").document(principal.uid)
    ref = user_ref.collection("company_watches").document(company_id)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(404, "Dream company not found")

    company = snap.to_dict() or {}
    name = str(company.get("name") or "").casefold()
    terms = [str(x).strip() for x in company.get("target_roles") or [] if str(x).strip()]
    rows = SharedOpportunityStore(db).list_opportunities(limit=200)
    matches = []
    now = datetime.now(timezone.utc)

    for row in rows:
        employer = str(row.get("company") or row.get("employer") or "").casefold()
        title = str(row.get("title") or "")
        description = str(row.get("description") or "")
        if not name or name not in employer:
            continue
        haystack = (title + " " + description).casefold()
        matched = [term for term in terms if term.casefold() in haystack]
        missing = [term for term in terms if term.casefold() not in haystack]

        title_tokens = set(re.findall(r"[a-z0-9]{2,}", title.casefold()))
        target_tokens = set(re.findall(r"[a-z0-9]{2,}", " ".join(terms).casefold()))
        overlap = round(100 * len(title_tokens & target_tokens) / max(1, len(target_tokens))) if target_tokens else 0
        exact_phrase = bool(matched)
        role_relevance = min(100, max(0, int(0.75 * (100 if exact_phrase else 0) + 0.25 * overlap))) if terms else None
        identity_confidence = "name_match_unverified" if name and name in employer else "weak_name_match"

        last_seen = row.get("last_seen_at")
        try:
            age_days = max(0, (now - last_seen.replace(tzinfo=timezone.utc) if last_seen.tzinfo is None else now - last_seen).days)
            freshness = "recent" if age_days <= 7 else "aging" if age_days <= 30 else "stale"
        except Exception:
            age_days = None
            freshness = "unknown"

        opportunity_id = str(row.get("id") or row.get("canonical_key") or "")
        relationship_id = hashlib.sha256(opportunity_id.encode()).hexdigest() if opportunity_id else ""
        if relationship_id:
            match_ref = ref.collection("matched_opportunities").document(relationship_id)
            if not match_ref.get().exists:
                match_ref.create({
                    "opportunity_id": opportunity_id,
                    "title": title,
                    "matched_at": now,
                    "matched_keywords": matched,
                    "missing_keywords": missing,
                })
                matched_total = sum(1 for _ in ref.collection("matched_opportunities").stream())
                ref.update({
                    "total_opportunities_matched": matched_total,
                    "last_matched_at": now,
                    "updated_at": now,
                })

        matches.append({
            "id": opportunity_id,
            "dream_company_id": company_id,
            "company": row.get("company") or row.get("employer"),
            "title": title,
            "location": row.get("location"),
            "url": row.get("url"),
            "matched_keywords": matched,
            "missing_keywords": missing,
            "keyword_states": [{"keyword": term, "state": "matched" if term in matched else "expected_unmatched"} for term in terms],
            "role_match": "all_matched" if terms and not missing else "partial_match" if matched else "no_target_keyword_match",
            "last_seen_at": row.get("last_seen_at"),
            "freshness": freshness,
            "age_days": age_days,
            "source_count": row.get("source_count", 0),
            "priority": company.get("priority", "normal"),
            "role_relevance_score": role_relevance,
            "role_relevance_method": "exact_target_phrase_plus_title_token_overlap_v1",
            "employer_identity_confidence": identity_confidence,
        })

    applied_ids = set()
    try:
        apps = user_ref.collection("applications").limit(500).stream()
        matched_ids = {m["id"] for m in matches}
        for app_snap in apps:
            app_data = app_snap.to_dict() or {}
            if app_data.get("opportunity_id") in matched_ids:
                applied_ids.add(app_data.get("opportunity_id"))
        ref.update({"total_opportunities_applied": len(applied_ids)})
    except Exception:
        applied_ids = set()

    return {
        "company_id": company_id,
        "company": company.get("name"),
        "matches": matches,
        "count": len(matches),
        "total_opportunities_matched": company.get("total_opportunities_matched", len(matches)),
        "total_opportunities_applied": len(applied_ids),
        "priority": company.get("priority", "normal"),
        "priority_affects_opportunity_ranking": False,
        "interpretation": (
            "Employer-name match is unverified. Role relevance uses exact target phrase "
            "matching plus title-token overlap; it is a transparent lexical heuristic, not "
            "semantic understanding or a probability. Freshness reflects last_seen_at, not "
            "employer confirmation. Priority is organisational metadata and does not change "
            "the global opportunity fit score."
        ),
    }


@router.get("/api/dream-companies/{company_id}/history")
def dream_company_history(
    company_id: str,
    principal=Depends(get_active_principal),
    db=Depends(get_db),
):
    ref = (
        db.collection("users").document(principal.uid)
        .collection("company_watches").document(company_id)
    )
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(404, "Dream company not found")
    data = snap.to_dict() or {}
    events = (
        ref.collection("history")
        .order_by("occurred_at", direction="DESCENDING")
        .limit(100)
        .stream()
    )
    return {
        "company_id": company_id,
        "created_at": data.get("created_at"),
        "last_matched_at": data.get("last_matched_at"),
        "last_paused_at": data.get("last_paused_at"),
        "last_resumed_at": data.get("last_resumed_at"),
        "total_opportunities_matched": data.get("total_opportunities_matched", 0),
        "total_opportunities_applied": data.get("total_opportunities_applied", 0),
        "events": [{"id": e.id, **(e.to_dict() or {})} for e in events],
    }
