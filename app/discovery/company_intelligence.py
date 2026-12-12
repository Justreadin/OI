"""Candidate-serving company identity and vacancy lifecycle intelligence.

This module stores evidence-backed observations. A discovered domain is not
implicitly verified, a missing vacancy is not automatically closed, and source
counts are not treated as independent proof.
"""
from __future__ import annotations
from datetime import datetime, timezone
from hashlib import sha256
from urllib.parse import urlsplit
import re

ATS_SIGNATURES = {
    "greenhouse": ("boards.greenhouse.io", "job-boards.greenhouse.io"),
    "lever": ("jobs.lever.co",),
    "ashby": ("jobs.ashbyhq.com",),
    "workable": ("apply.workable.com",),
    "smartrecruiters": ("jobs.smartrecruiters.com",),
    "recruitee": ("recruitee.com",),
    "personio": ("jobs.personio.",),
    "workday": ("myworkdayjobs.com",),
    "teamtailor": ("teamtailor.com",),
    "bamboohr": ("bamboohr.com",),
}

def canonical_domain(url: str) -> str:
    try:
        p = urlsplit(str(url or "").strip())
        if p.scheme.lower() not in {"https", "http"} or not p.hostname:
            return ""
        host = p.hostname.lower().rstrip(".").encode("idna").decode("ascii")
        if host.startswith("www."):
            host = host[4:]
        if host in {"localhost", "localhost.localdomain"} or re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host):
            return ""
        return host
    except Exception:
        return ""

def company_key(domain: str) -> str:
    value = canonical_domain(domain) or str(domain or "").strip().lower()
    return sha256(value.encode()).hexdigest()[:40] if value else ""

def detect_ats(url: str) -> dict:
    domain = canonical_domain(url)
    for provider, signatures in ATS_SIGNATURES.items():
        if any(domain == sig or domain.endswith("." + sig) or sig in domain for sig in signatures):
            return {"provider": provider, "confidence": "high", "evidence": "career_url_domain"}
    return {"provider": "unknown", "confidence": "none", "evidence": "no_known_domain_signature"}

def normalize_company(name: str, website: str, careers_url: str = "") -> dict:
    domain = canonical_domain(website) or canonical_domain(careers_url)
    if not domain:
        raise ValueError("A valid public company domain is required")
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:240]
    if not name:
        raise ValueError("Company name is required")
    ats = detect_ats(careers_url)
    return {"name": name, "canonical_domain": domain, "official_website": "https://" + domain,
            "career_url": str(careers_url or "")[:2000], "ats": ats,
            "identity_status": "discovered_unverified", "identity_confidence": 0,
            "verification_evidence": [], "aliases": [], "subsidiaries": [],
            "regional_presence": [], "first_observed_at": datetime.now(timezone.utc),
            "last_observed_at": datetime.now(timezone.utc)}

def record_company_observation(db, *, name: str, website: str, careers_url: str = "", source: str, evidence: dict | None = None):
    """Idempotently update a canonical company and append a source observation."""
    row = normalize_company(name, website, careers_url)
    key = company_key(row["canonical_domain"])
    now = datetime.now(timezone.utc)
    ref = db.collection("companies").document(key)
    snap = ref.get()
    observation_id = sha256((key + "|" + str(source) + "|" + str((evidence or {}).get("observed_url") or careers_url or website)).encode()).hexdigest()[:40]
    obs = {"company_id": key, "source": str(source)[:120], "observed_at": now,
           "evidence": evidence or {}, "identity_status": "discovered_unverified"}
    obs_ref = db.collection("company_observations").document(observation_id)
    if not obs_ref.get().exists:
        obs_ref.create(obs)
    if snap.exists:
        old = snap.to_dict() or {}
        sources = sorted(set(old.get("observation_sources", [])) | {str(source)[:120]})
        ref.set({"name": row["name"], "canonical_domain": row["canonical_domain"],
                 "official_website": row["official_website"],
                 "career_url": row["career_url"] or old.get("career_url", ""),
                 "ats": row["ats"] if row["ats"]["provider"] != "unknown" else old.get("ats", row["ats"]),
                 "observation_sources": sources, "last_observed_at": now,
                 "updated_at": now}, merge=True)
    else:
        ref.create({**row, "observation_sources": [str(source)[:120]], "created_at": now, "updated_at": now})
    return {"id": key, **(ref.get().to_dict() or {})}

def record_vacancy_lifecycle(db, *, opportunity_id: str, company_id: str, content_hash: str, status: str, source: str, observed_at=None):
    """Append a vacancy state observation; never close on a single missing crawl."""
    allowed = {"open_observed", "changed_observed", "closed_confirmed", "missing_unconfirmed", "deadline_passed"}
    if status not in allowed:
        raise ValueError("Unsupported vacancy lifecycle status")
    if not opportunity_id or not company_id or not content_hash:
        raise ValueError("opportunity_id, company_id and content_hash are required")
    stamp = observed_at or datetime.now(timezone.utc)
    event_id = sha256(f"{opportunity_id}|{content_hash}|{status}|{source}".encode()).hexdigest()[:40]
    payload = {"opportunity_id": opportunity_id, "company_id": company_id, "content_hash": content_hash,
               "status": status, "source": str(source)[:120], "observed_at": stamp,
               "closure_policy": "requires_explicit_source_confirmation_or_repeated_verified_absence"}
    ref = db.collection("vacancy_lifecycle_events").document(event_id)
    if not ref.get().exists:
        ref.create(payload)
    return {"id": event_id, **payload}

def coverage_summary(companies: list[dict], vacancies: list[dict]) -> dict:
    from collections import Counter
    ats = Counter(); identity = Counter(); countries = Counter()
    for c in companies:
        ats[(c.get("ats") or {}).get("provider", "unknown")] += 1
        identity[c.get("identity_status", "unknown")] += 1
        for code in c.get("regional_presence", []) or []:
            countries[str(code).upper()] += 1
    monitored = sum(1 for c in companies if c.get("monitoring_status") == "active")
    return {"company_records": len(companies), "companies_with_active_monitoring": monitored,
            "vacancy_records_sampled": len(vacancies), "ats_provider_counts": dict(ats),
            "identity_status_counts": dict(identity), "regional_presence_counts": dict(countries),
            "method": "bounded_registry_sample_v1",
            "warning": "Bounded registry sample only. Counts are not global market coverage or proof of active vacancies."}
