"""Explainable candidate-relative discovery intelligence.

Deterministic ranking primitives only: no hiring-probability claims, no inferred
citizenship/work authorisation, and no silent promotion of unknown eligibility.
"""
from __future__ import annotations
from datetime import datetime, timezone
from hashlib import sha256
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import re

TRACKING_KEYS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "gh_src", "source", "ref", "referrer", "fbclid", "gclid"}
STOP = {"the","and","for","with","from","that","this","you","your","our","are","will","who","what","how","all","any","job","role","work","team","new","about","have","has","their","they","into","across","years","year","using","use","ability","skills","experience","including","preferred","required"}

def tokens(value):
    return {t for t in re.findall(r"[a-z0-9][a-z0-9+#.-]{1,}", str(value or "").casefold()) if t not in STOP and len(t)>1}

def canonicalize_url(value: str) -> str:
    """Normalize public vacancy URLs without changing path semantics."""
    try:
        p=urlsplit(str(value or "").strip())
        if p.scheme.lower() not in {"http","https"} or not p.hostname: return ""
        host=p.hostname.lower().removeprefix("www.")
        port=f":{p.port}" if p.port and p.port not in (80,443) else ""
        path=re.sub(r"/{2,}","/",p.path or "/").rstrip("/") or "/"
        query=urlencode(sorted((k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if k.casefold() not in TRACKING_KEYS))
        return urlunsplit((p.scheme.lower(),host+port,path,query,""))
    except Exception: return ""

def vacancy_fingerprint(title, company, location, url=""):
    url_key=canonicalize_url(url)
    if url_key: basis="url:"+url_key
    else:
        norm=lambda x:" ".join(tokens(x))
        basis="|".join((norm(title),norm(company),norm(location)))
    return sha256(basis.encode()).hexdigest()

def _as_dt(value):
    if isinstance(value,datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    if value:
        try:
            d=datetime.fromisoformat(str(value).replace("Z","+00:00"))
            return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
        except Exception: return None
    return None

def freshness(row, now=None):
    now=now or datetime.now(timezone.utc)
    stamp=_as_dt(row.get("last_seen_at") or row.get("updated_at") or row.get("created_at"))
    age=None if stamp is None else max(0.0,(now-stamp).total_seconds()/86400)
    deadline=_as_dt(row.get("application_deadline") or row.get("closes_at") or row.get("deadline"))
    if deadline and deadline < now: state="expired"
    elif age is None: state="unknown"
    elif age<=3: state="very_fresh"
    elif age<=14: state="fresh"
    elif age<=30: state="aging"
    else: state="stale"
    # Recency score decays continuously; unknown is neutral-low, never fresh.
    recency=0 if age is None else round(100*(0.5 ** (age/21)),1)
    if state=="expired": recency=0
    return {"state":state,"age_days":None if age is None else round(age,1),"recency_score":recency,"deadline_state":"expired" if deadline and deadline<now else "open" if deadline else "unknown","deadline_at":deadline.isoformat() if deadline else None}

def semantic_relevance(row, profile):
    title=str(row.get("title") or ""); description=str(row.get("description") or "")
    company=str(row.get("company") or row.get("employer") or "")
    target_roles=profile.get("target_roles") or profile.get("preferred_roles") or []
    skills=profile.get("skills") or profile.get("target_skills") or []
    tracks=profile.get("career_tracks") or profile.get("preferred_tracks") or []
    if isinstance(target_roles,str): target_roles=[target_roles]
    if isinstance(skills,str): skills=[skills]
    if isinstance(tracks,str): tracks=[tracks]
    title_t=tokens(title); desc_t=tokens(description); role_t=tokens(" ".join(map(str,target_roles))); skill_t=tokens(" ".join(map(str,skills))); all_t=title_t|desc_t
    role_overlap=len(role_t & all_t)/max(1,len(role_t))
    title_overlap=len(role_t & title_t)/max(1,len(role_t))
    skill_overlap=len(skill_t & all_t)/max(1,len(skill_t))
    track=str(row.get("track") or "").casefold()
    track_match=bool(track and any(track==str(t).casefold() for t in tracks))
    # Exact target phrases carry more weight than loose token overlap.
    phrase_match=any(str(term).strip().casefold() in (title+" "+description).casefold() for term in target_roles if len(str(term).strip())>2)
    score=min(100,round(42*role_overlap+22*title_overlap+25*skill_overlap+(11 if track_match else 0)+(12 if phrase_match else 0)))
    matched_roles=sorted(role_t & title_t); matched_skills=sorted(skill_t & all_t)
    missing_skills=sorted(skill_t-all_t)
    return {"score":score,"role_term_coverage":round(role_overlap,3),"title_term_coverage":round(title_overlap,3),"skill_term_coverage":round(skill_overlap,3),"track_match":track_match,"target_phrase_match":phrase_match,"matched_role_terms":matched_roles[:20],"matched_skills":matched_skills[:30],"unobserved_skills":missing_skills[:30],"method":"weighted_token_and_phrase_evidence_v1","limitations":["Text overlap does not establish capability or hiring probability.","Missing skill terms may reflect incomplete vacancy descriptions.","A role or track match is a discovery signal, not a recommendation to apply."]}

def quality_assessment(row, fresh):
    title=bool(str(row.get("title") or "").strip()); desc=str(row.get("description") or "").strip(); company=bool(str(row.get("company") or row.get("employer") or "").strip())
    url=canonicalize_url(row.get("url") or row.get("apply_url") or row.get("canonical_url"))
    sources=row.get("source_names") or ([row.get("primary_source")] if row.get("primary_source") else [])
    comp=row.get("compensation") or {}
    components={"title":20 if title else 0,"description":min(25,round(len(desc)/40)) if desc else 0,"employer_identity":15 if company else 0,"source_provenance":15 if sources else 0,"canonical_apply_url":10 if url else 0,"geography":10 if row.get("geography") or row.get("location") else 0,"compensation":5 if any(comp.get(k) for k in ("amount","amount_min","amount_max")) else 0}
    score=sum(components.values())
    return {"score":score,"band":"high" if score>=80 else "moderate" if score>=55 else "limited","components":components,"source_count":len(set(map(str,sources))),"canonical_url_present":bool(url),"description_characters":len(desc),"limitations":["Quality measures record completeness and provenance, not employer legitimacy."]}

def rank_opportunity(row, profile=None, base_fit=0, eligibility="verify", now=None):
    profile=profile or {}; fresh=freshness(row,now); relevance=semantic_relevance(row,profile); quality=quality_assessment(row,fresh)
    source_count=quality["source_count"]
    corroboration=min(100,source_count*35)
    # Role relevance is the anchor; freshness, completeness and independent source
    # observations refine ordering. Eligibility is a separate gate, not a hidden fit.
    components={"existing_candidate_fit":round(max(0,min(100,base_fit))*.50),"semantic_relevance":round(relevance["score"]*.25),"freshness":round(fresh["recency_score"]*.12),"record_quality":round(quality["score"]*.08),"source_corroboration":round(corroboration*.05)}
    total=min(100,sum(components.values()))
    warnings=[]
    if fresh["state"] in {"stale","unknown"}: warnings.append("Source freshness is weak or unknown; recheck the original listing.")
    if fresh["deadline_state"]=="expired": warnings.append("The recorded deadline has passed; this should not be presented as an open opportunity.")
    if eligibility!="likely": warnings.append("Eligibility is not established as likely; inspect the employer's exact geographic and work-authorisation policy.")
    if quality["score"]<55: warnings.append("The opportunity record is incomplete; verify missing details at the original source.")
    return {"score":total,"components":components,"semantic_relevance":relevance,"freshness":fresh,"record_quality":quality,"source_corroboration":{"score":corroboration,"distinct_sources":source_count,"interpretation":"Multiple source records can corroborate presence but do not independently prove employer identity."},"eligibility_treatment":"separate_dimension_not_inferred_from_fit","warnings":warnings,"method":"candidate_discovery_rank_v2_5_explainable"}
