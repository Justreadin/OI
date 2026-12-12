"""Deterministic global-market intelligence primitives. No guessed employer or eligibility claims."""
from __future__ import annotations
from urllib.parse import urlparse
import re

OFFICIAL_HOST_HINTS = {"greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "workday.com", "smartrecruiters.com", "jobvite.com", "icims.com", "workable.com", "bamboohr.com"}

def employer_evidence(company: str, job_url: str = "", careers_url: str = "", source: str = "") -> dict:
    """Return a transparent evidence classification, never a binary legitimacy verdict."""
    hosts=[]
    for value in (job_url, careers_url):
        try:
            host=(urlparse(value).hostname or "").lower().removeprefix("www.")
            if host and host not in hosts: hosts.append(host)
        except Exception: pass
    ats=[h for h in hosts if any(h==d or h.endswith("."+d) for d in OFFICIAL_HOST_HINTS)]
    source_l=(source or "").casefold()
    if ats:
        status="ats_hosted"; confidence="moderate"; basis="Recognised applicant-tracking host; this does not independently verify the employer."
    elif careers_url and hosts and urlparse(careers_url).scheme=="https":
        status="employer_careers_url_supplied"; confidence="limited"; basis="A public HTTPS careers URL was supplied; domain ownership and employer identity remain unverified."
    elif any(x in source_l for x in ("greenhouse","lever","ashby")):
        status="structured_ats_source"; confidence="moderate"; basis="Listing was collected through a structured ATS source; employer identity still requires corroboration."
    else:
        status="insufficient_evidence"; confidence="low"; basis="No sufficient employer-domain evidence is available."
    return {"status":status,"confidence":confidence,"company_name":(company or "Unknown")[:240],"observed_hosts":hosts,"basis":basis,"verified":False,"verification_scope":"source_and_domain_signal_only"}

def interpret_eligibility(geography: dict|None, preferences: dict|None) -> dict:
    """Explain candidate-relative eligibility with explicit evidence and missing inputs."""
    from app.services.intelligence.globalization import assess_candidate_eligibility
    geo=geography or {}; prefs=preferences or {}
    result=assess_candidate_eligibility(geo,prefs)
    missing=[]
    if not prefs.get("residence_country"): missing.append("residence_country")
    if not prefs.get("citizenship"): missing.append("citizenship")
    if prefs.get("work_authorisation_mode") in (None,"","unknown"): missing.append("work_authorisation_mode")
    evidence=[]
    for key in ("eligible_country_codes","restricted_country_codes","required_citizenship_codes","eligibility_status","location_policy"):
        if geo.get(key) not in (None,"",[]): evidence.append({"field":key,"value":geo[key]})
    status=result.get("status","verify")
    explanation={"likely":"Available structured evidence is consistent with the declared candidate context; confirm employer policy before applying.","restricted":"Available evidence indicates a geographic or authorisation conflict. Review the exact restriction before deciding.","verify":"The available evidence is insufficient to establish eligibility. Do not treat remote or worldwide wording as permission."}.get(status,"Eligibility requires verification.")
    return {**result,"explanation":explanation,"evidence":evidence,"missing_candidate_inputs":missing,"decision_standard":"explicit_evidence_only","not_a_legal_determination":True}

def aggregate_market(rows: list[dict]) -> dict:
    """Descriptive aggregates over the supplied indexed sample; no extrapolation."""
    by_country={}; by_track={}; by_mode={}; by_source={}; by_employer={}; freshness={"fresh":0,"aging":0,"stale":0,"unknown":0}
    for r in rows:
        geo=r.get("geography") or {}
        countries=geo.get("country_codes") or ([geo.get("country_code")] if geo.get("country_code") else [])
        for c in countries: by_country[str(c)]=by_country.get(str(c),0)+1
        track=str(r.get("track") or "unclassified"); by_track[track]=by_track.get(track,0)+1
        mode=str(r.get("work_mode") or r.get("work_arrangement") or "unknown"); by_mode[mode]=by_mode.get(mode,0)+1
        source=str(r.get("primary_source") or r.get("source") or "unknown"); by_source[source]=by_source.get(source,0)+1
        employer=str(r.get("company") or r.get("employer") or "Unknown"); by_employer[employer]=by_employer.get(employer,0)+1
        age=r.get("last_seen_age_days")
        bucket="unknown" if age is None else "fresh" if age<=14 else "aging" if age<=45 else "stale"
        freshness[bucket]+=1
    top=lambda d: sorted(({"label":k,"count":v} for k,v in d.items()),key=lambda x:(-x["count"],x["label"]))[:20]
    return {"sample_size":len(rows),"by_country":top(by_country),"by_track":top(by_track),"by_work_mode":top(by_mode),"by_source":top(by_source),"top_employers":top(by_employer),"freshness":freshness,"method":"descriptive_indexed_sample_v1","limitations":["Counts describe only the indexed sample returned by Vardinal, not the full global labour market.","Source coverage, crawl frequency and employer participation vary by market.","A missing country or work mode is unclassified, not evidence of absence.","Counts are not hiring demand, vacancy rates, or probability of employment."]}
