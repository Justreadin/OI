"""Global source operations: employer resolution, health telemetry and coverage diagnostics."""
from __future__ import annotations
import hashlib, re, urllib.parse
from collections import Counter
from datetime import datetime, timezone

ATS_RULES = [
    ("Greenhouse", re.compile(r"(?:boards|job-boards)\.greenhouse\.io/([^/?#\s<>]+)", re.I), "employer_board_slug"),
    ("Ashby", re.compile(r"jobs\.ashbyhq\.com/([^/?#\s<>]+)", re.I), "employer_board_slug"),
    ("Lever", re.compile(r"jobs(?:\.eu)?\.lever\.co/([^/?#\s<>]+)", re.I), "employer_board_slug"),
    ("SmartRecruiters", re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([^/?#\s<>]+)", re.I), "employer_company_slug"),
    ("Recruitee", re.compile(r"([a-z0-9-]+)\.recruitee\.com", re.I), "employer_subdomain"),
    ("Workable", re.compile(r"apply\.workable\.com/([^/?#\s<>]+)", re.I), "employer_account_slug"),
    ("Personio", re.compile(r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)", re.I), "employer_account_slug"),
    ("Workday", re.compile(r"([a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com/([^/?#\s<>]+)", re.I), "tenant_site_host"),
    ("BambooHR", re.compile(r"([a-z0-9-]+)\.bamboohr\.com", re.I), "employer_subdomain"),
    ("Breezy HR", re.compile(r"([a-z0-9-]+)\.breezy\.hr", re.I), "employer_board_slug"),
    ("Teamtailor", re.compile(r"([a-z0-9-]+)\.teamtailor\.com", re.I), "public_rss_feed_url"),
    ("Rippling", re.compile(r"ats\.rippling\.com/([^/?#\s<>]+)", re.I), "employer_board_slug"),
]

def canonical_domain(url: str) -> str:
    p=urllib.parse.urlparse(url if "://" in url else "https://"+url)
    host=(p.hostname or "").lower().removeprefix("www.")
    return host

def detect_ats(url: str, html: str = "") -> dict:
    haystack=f"{url}\n{html}"
    for vendor,pattern,mode in ATS_RULES:
        match=pattern.search(haystack)
        if match:
            parts=tuple(x.strip("\"\'") if isinstance(x,str) else x for x in match.groups())
            result={"vendor":vendor,"integration_mode":mode,"board_identifier":parts[0],"confidence":"high","evidence_url":match.group(0)}
            if vendor=="Workday": result.update(site=parts[1],host=urllib.parse.urlparse(url if "://" in url else "https://"+url).hostname or "")
            if vendor=="Teamtailor": result["feed_url"]=f"https://{parts[0]}.teamtailor.com/jobs.rss"
            if vendor=="Personio": result["feed_url"]=f"https://{parts[0]}.jobs.personio.de/xml"
            return result
    return {"vendor":"unknown","integration_mode":"manual_review","board_identifier":"","confidence":"none","evidence_url":""}

def stable_employer_key(name: str, website: str) -> str:
    domain=canonical_domain(website)
    basis=domain or re.sub(r"[^a-z0-9]+","-",name.lower()).strip("-")
    return hashlib.sha256(basis.encode()).hexdigest()[:32]

def record_source_health(db, source: str, result, *, vacancy_count=0, country_counts=None, configured=True):
    """Persist explicit scan outcomes; zero results are not failures by themselves."""
    stamp=datetime.now(timezone.utc)
    if not configured:
        status="not_configured"
    elif isinstance(result,dict):
        status=str(result.get("status") or "unknown")
    elif isinstance(result,str) and result.startswith("error:"):
        status="failed"
    elif isinstance(result,str) and result.startswith("skipped:"):
        status="skipped"
    elif isinstance(result,int):
        status="healthy_with_results" if result>0 else "healthy_zero_results"
    else:
        status="unknown"
    if status not in {"healthy_with_results","healthy_zero_results","partial_failure","failed","rate_limited","not_configured","skipped","provider_unavailable","unknown"}:
        status="unknown"
    attempted=status not in {"not_configured","skipped"}
    success=status in {"healthy_with_results","healthy_zero_results"}
    failed=status in {"partial_failure","failed","rate_limited","provider_unavailable"}
    ref=db.collection("source_health").document(hashlib.sha256(source.encode()).hexdigest()[:32])
    previous=ref.get().to_dict() or {}
    attempts=int(previous.get("attempt_count",0))+(1 if attempted else 0)
    failures=int(previous.get("failure_count",0))+(1 if failed else 0)
    successes=int(previous.get("success_count",0))+(1 if success else 0)
    error=(result.get("error") if isinstance(result,dict) else result[7:500] if isinstance(result,str) and result.startswith("error:") else "")
    payload={"source":source,"status":status,"last_attempt_at":stamp if attempted else previous.get("last_attempt_at"),
      "last_success_at":stamp if success else previous.get("last_success_at"),
      "last_error":str(error or "")[:500] if failed else ("" if success else previous.get("last_error","")),
      "configuration_required":not configured,"last_new_vacancies":int(result.get("new_records",0)) if isinstance(result,dict) else int(result) if isinstance(result,int) else 0,
      "last_completed_units":int(result.get("completed_units",0)) if isinstance(result,dict) else None,
      "last_failed_units":int(result.get("failed_units",0)) if isinstance(result,dict) else (1 if failed else 0),
      "last_observation_complete":bool(result.get("observation_complete",success)) if isinstance(result,dict) else bool(success),
      "vacancy_count_sample":int(vacancy_count),"country_counts_sample":dict(country_counts or {}),
      "attempt_count":attempts,"success_count":successes,"failure_count":failures,
      "success_rate":round(successes/attempts,4) if attempts else None,
      "last_execution_status":status,"updated_at":stamp}
    ref.set(payload,merge=True)
    return payload

def coverage_diagnostics(rows, catalogue):
    country_counts=Counter(); role_counts=Counter(); source_counts=Counter()
    for row in rows:
        geo=row.get("geography") or {}; code=geo.get("country_code")
        if code: country_counts[code]+=1
        role=(row.get("opportunity_type") or "Other").strip(); role_counts[role]+=1
        for name in row.get("source_names",[]) or [row.get("primary_source","Unknown")]: source_counts[str(name)]+=1
    catalog_countries=sorted({x["country_code"] for x in catalogue if x.get("country_code") not in {"INT","EU"}})
    observed=set(country_counts)
    gaps=[{"country_code":c,"indexed_vacancies":country_counts.get(c,0),"coverage":"no_observed_records" if c not in observed else "thin_sample" if country_counts[c]<5 else "observed_sample"} for c in catalog_countries]
    from app.services.classification.scoring import OPPORTUNITY_TYPES
    role_gaps=[{"role_category":r,"indexed_vacancies":role_counts.get(r,0),"coverage":"no_observed_records" if role_counts.get(r,0)==0 else "thin_sample" if role_counts[r]<5 else "observed_sample"} for r in OPPORTUNITY_TYPES]
    return {"method":"bounded_latest_sample_not_market_completeness","sample_size":len(rows),"country_counts":dict(country_counts),"role_counts":dict(role_counts),"source_counts":dict(source_counts),"country_gaps":gaps,"role_gaps":role_gaps}
