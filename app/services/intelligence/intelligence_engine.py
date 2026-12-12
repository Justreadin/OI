"""Evidence-first employer, eligibility and longitudinal intelligence primitives."""
from __future__ import annotations
from urllib.parse import urlparse
from datetime import datetime, timezone
import re

ATS_HOSTS={"greenhouse.io","lever.co","ashbyhq.com","myworkdayjobs.com","workday.com","smartrecruiters.com","jobvite.com","icims.com","workable.com","bamboohr.com","recruitee.com","teamtailor.com","personio.com","applytojob.com"}

def _host(url):
    try:return (urlparse(str(url or "")).hostname or "").lower().removeprefix("www.")
    except Exception:return ""

def verify_employer_identity(company, listing_url="", careers_url="", source="", known_domains=None):
    """Corroborate signals without claiming legal identity/domain ownership verification."""
    listing=_host(listing_url); career=_host(careers_url); known={str(x).lower().removeprefix('www.') for x in (known_domains or []) if x}
    ats=any(listing==d or listing.endswith('.'+d) for d in ATS_HOSTS)
    same=bool(listing and career and (listing==career or listing.endswith('.'+career) or career.endswith('.'+listing)))
    known_match=bool(listing and (listing in known or any(listing.endswith('.'+d) for d in known)))
    signals=[]
    if ats:signals.append({"signal":"recognised_ats_host","host":listing,"weight":"supporting"})
    if same:signals.append({"signal":"listing_and_careers_domain_align","host":listing,"weight":"supporting"})
    if known_match:signals.append({"signal":"matches_configured_employer_domain","host":listing,"weight":"strong_supporting"})
    if career:signals.append({"signal":"careers_domain_supplied","host":career,"weight":"supporting"})
    mismatch=bool(listing and career and not same and not ats and not known_match)
    status="corroborated_signals" if (known_match or (same and ats)) else "signals_present" if signals else "insufficient_evidence"
    if mismatch:status="domain_mismatch_review"
    return {"company_name":str(company or 'Unknown')[:240],"status":status,"signals":signals,"listing_host":listing or None,"careers_host":career or None,"domain_mismatch":mismatch,"verified":False,"verification_scope":"automated_signal_corroboration_not_legal_identity_or_domain_ownership_verification","limitations":["ATS hosting does not prove an employer authorised a listing.","Domain alignment is a signal, not proof of ownership or legitimacy.","Human or trusted external corroboration is required before a verified-employer claim."]}

RULES=[
 ("country_restriction",r"\b(only applicants? (?:based|located|residing) in|must be based in|based exclusively in)\s+([^.;\n]{2,100})"),
 ("citizenship_requirement",r"\b(must be (?:a )?citizen of|citizenship (?:of|in) required|citizens only)\s*([^.;\n]{0,100})"),
 ("sponsorship_policy",r"\b(we (?:do not|don't) sponsor|visa sponsorship (?:is )?not (?:available|provided)|unable to sponsor|sponsorship available|will sponsor visas)\b"),
 ("timezone_restriction",r"\b(overlap with|working hours? aligned with|must work within|time zone overlap with)\s*([^.;\n]{0,100})"),
 ("work_authorisation",r"\b(existing|valid) work authori[sz]ation (?:is )?required|must be authorised to work in\s+([^.;\n]{0,100})"),
]
def extract_eligibility_policy(text):
    text=str(text or "")[:50000]; found=[]
    for kind,pattern in RULES:
        for m in re.finditer(pattern,text,re.I):
            quote=text[max(0,m.start()-80):min(len(text),m.end()+100)].strip()
            found.append({"type":kind,"matched_text":m.group(0)[:240],"evidence_quote":quote[:360],"confidence":"moderate","requires_review":True})
    # Sponsorship phrase itself is a policy signal; never infer its direction if ambiguous.
    unique=[]; seen=set()
    for item in found:
        key=(item['type'],item['matched_text'].casefold())
        if key not in seen:seen.add(key);unique.append(item)
    return {"policies":unique,"status":"evidence_found_review_required" if unique else "no_explicit_policy_extracted","interpretation":"Text extraction only. Absence of a match is not evidence that a candidate is eligible or sponsorship is available.","candidate_decision":"verify_with_employer"}

def market_snapshot(rows, now=None):
    now=now or datetime.now(timezone.utc); countries={}; employers={}; tracks={}; modes={}; sources={}
    for r in rows:
        geo=r.get('geography') or {}; country=geo.get('country_code') or geo.get('country') or 'unknown'
        for bucket,key in ((countries,str(country)),(employers,str(r.get('company') or r.get('employer') or 'unknown')),(tracks,str(r.get('track') or 'unclassified')),(modes,str(r.get('work_mode') or r.get('work_arrangement') or 'unknown')),(sources,str(r.get('primary_source') or r.get('source') or 'unknown'))):bucket[key]=bucket.get(key,0)+1
    def top(d):return sorted(({"label":k,"count":v} for k,v in d.items()),key=lambda x:(-x['count'],x['label']))[:30]
    return {"snapshot_at":now.isoformat(),"sample_size":len(rows),"by_country":top(countries),"by_employer":top(employers),"by_track":top(tracks),"by_work_mode":top(modes),"by_source":top(sources),"method":"descriptive_indexed_sample_snapshot_v1","limitations":["Snapshot reflects Vardinal's indexed sample, not the entire labour market.","Changes may reflect source coverage or crawl cadence as well as hiring activity.","Counts are not vacancy rates, demand estimates or hiring probabilities."]}
