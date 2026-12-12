"""Rules-based integrity services for OI v14.0.

No generative inference is used here. Outputs are deterministic and preserve the
source material from which they were derived.
"""
from __future__ import annotations
import hashlib, json, re, uuid
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode
from app.legacy.models import (ProfileRecord, ProfileVersion, OpportunityDeduplication,
    RequirementExtraction, EvidenceMapping, AssessmentDimension, EvidenceItem)


def canonical_json(value):
    def clean(x):
        if isinstance(x, dict): return {str(k): clean(v) for k,v in sorted(x.items(), key=lambda z:str(z[0]))}
        if isinstance(x, list): return [clean(v) for v in x]
        if isinstance(x, str): return re.sub(r"\s+", " ", x).strip()
        return x
    return json.dumps(clean(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def sha256(value):
    raw=value if isinstance(value,bytes) else canonical_json(value).encode("utf-8")
    return "sha256:"+hashlib.sha256(raw).hexdigest()

def normalise_text(value):
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()

def opportunity_hash(title, company, location):
    return hashlib.sha256("|".join(normalise_text(x) for x in (title,company,location)).encode()).hexdigest()

def canonical_url(url):
    try:
        p=urlparse(url or "")
        if not p.scheme or not p.netloc: return url or ""
        query=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith("utm_") and k.lower() not in {"ref","source","fbclid","gclid"}]
        return urlunparse((p.scheme.lower(),p.netloc.lower(),p.path.rstrip("/"),"",urlencode(sorted(query)),""))
    except Exception: return url or ""


def ensure_profile_bootstrap(db):
    """Create initial published records from the existing candidate source of truth.

    The migration only carries forward supplied fields and claims; it never fabricates
    dates, outcomes, or verification status.
    """
    if db.query(ProfileRecord).count(): return
    from app.services.candidate.candidate_profile import get_candidate_profile
    from app.services.candidate.profile import PROFILE
    candidate=get_candidate_profile(); details=candidate.get("candidate_details",{})
    base=[
      ("identity","identity", "Identity & Contact", {k:details.get(k,"") for k in ("name","headline","email","phone","location","website","linkedin","github")}),
      ("summary","summary", "Professional Summary", {k:details.get(k,"") for k in ("summary","skills","languages","career_interests","additional_context")}),
      ("education","education", "Education", {"education":PROFILE.get("education",[]),"notes":details.get("education_notes","")}),
    ]
    for rtype,key,title,payload in base:
        _create_initial_record(db,rtype,key,title,payload)
    for item in PROFILE.get("evidence",[]):
        key=item.get("id") or normalise_text(item.get("name"))
        payload={"organisation":item.get("name",""),"position":item.get("role",""),
          "employment_type":"Not specified","start_date":"","end_date":"",
          "responsibilities":"","contributions":"","outcomes":"",
          "skills":item.get("tracks",[]),"facts":item.get("facts",[]),"evidence_ids":[],
          "provenance":"Existing candidate evidence catalogue; preserve attribution and verification labels."}
        _create_initial_record(db,"experience",key,item.get("name","Experience"),payload)
        # Product/research projects are represented separately where the existing
        # source explicitly identifies them as products or publications.
        if item.get("id") in {"payla","nexahealth","layla","src"}:
            _create_initial_record(db,"project",key,item.get("name","Project"),{
              "name":item.get("name",""),"role":item.get("role",""),
              "description":" ".join(f.get("claim","") for f in item.get("facts",[])),
              "technology":"","status":"Not specified","evidence_ids":[]})
        for idx,fact in enumerate(item.get("facts",[]),1):
            claim=fact.get("claim","")
            if not claim: continue
            _create_initial_record(db,"achievement",f"{key}-claim-{idx}",f"{item.get('name','')} · Evidence {idx}",{
              "organisation":item.get("name",""),"role":item.get("role",""),
              "contribution":claim,"outcome":"","verification_status":fact.get("status","user_reported"),
              "use_constraint":fact.get("use","") ,"evidence_ids":[]})
    # Preserve free-text legacy profile sections as explicit records rather than
    # silently discarding or guessing their structure.
    for field,rtype,key,title in [
        ("experience_notes","experience","legacy-experience-notes","Legacy experience notes"),
        ("project_notes","project","legacy-project-notes","Legacy project notes"),
        ("achievements","achievement","legacy-achievements","Legacy achievement notes")]:
        value=details.get(field,"")
        if value:
            payload={"notes":value,"provenance":"Migrated verbatim from the previous candidate profile form; structure and attribution require candidate review."}
            _create_initial_record(db,rtype,key,title,payload)
    links=PROFILE.get("links",{})
    for key,url in links.items():
        if not isinstance(url,str) or not url.startswith(("http://","https://")): continue
        evidence_key=f"profile-link:{key}"
        evidence_item=db.query(EvidenceItem).filter_by(evidence_key=evidence_key).first()
        if not evidence_item:
            evidence_item=EvidenceItem(evidence_key=evidence_key,evidence_type="url",title=key.replace("_"," ").title(),url=url,provenance="Existing candidate profile link; ownership/content not independently verified.")
            db.add(evidence_item); db.flush()
        _,evidence_version=_create_initial_record(db,"evidence",evidence_key,key.replace("_"," ").title(),{"title":key.replace("_"," ").title(),"url":url,"provenance":"Existing candidate profile link; ownership/content not independently verified."})
        evidence_item.current_version_id=evidence_version.id
    db.commit()

def _create_initial_record(db, rtype, key, title, payload):
    record=ProfileRecord(record_type=rtype,record_key=key,title=title)
    db.add(record); db.flush()
    payload={**payload,"_record_title":title}
    content=canonical_json(payload)
    version=ProfileVersion(record_id=record.id,version_label="1.0",version_number=10,status="published",
        snapshot_json=content,content_hash=sha256(payload),published_at=datetime.now(timezone.utc),change_note="Initial v14.0 migration from existing candidate source data.")
    db.add(version); db.flush(); record.current_version_id=version.id
    return record,version


def record_snapshot(version):
    try: return json.loads(version.snapshot_json or "{}")
    except Exception: return {}

def save_record_draft(db, record, payload):
    """Draft is mutable working copy; published versions remain immutable."""
    payload={**payload,"_record_title":record.title}
    draft=db.get(ProfileVersion,record.draft_version_id) if record.draft_version_id else None
    if draft and draft.status=="draft":
        draft.snapshot_json=canonical_json(payload); draft.content_hash=sha256(payload); draft.created_at=datetime.now(timezone.utc)
    else:
        draft=ProfileVersion(record_id=record.id,version_label="draft",version_number=0,status="draft",
            snapshot_json=canonical_json(payload),content_hash=sha256(payload),change_note="Working draft")
        db.add(draft); db.flush(); record.draft_version_id=draft.id
    record.updated_at=datetime.now(timezone.utc); db.commit(); return draft

def publish_record(db, record, change_note=""):
    draft=db.get(ProfileVersion,record.draft_version_id) if record.draft_version_id else None
    if not draft or draft.status!="draft": raise ValueError("No draft exists to publish.")
    previous=db.get(ProfileVersion,record.current_version_id) if record.current_version_id else None
    next_number=(previous.version_number+1) if previous else 10
    major,minor=divmod(next_number,10)
    new_content=record_snapshot(draft)
    previous_content=record_snapshot(previous) if previous else {}
    draft.diff_json=canonical_json(_dict_diff(previous_content,new_content))
    draft.version_number=next_number; draft.version_label=f"{major}.{minor}"; draft.status="published"
    draft.published_at=datetime.now(timezone.utc); draft.change_note=(change_note or "Published profile update")[:1000]
    if previous: previous.status="archived"
    record.current_version_id=draft.id; record.draft_version_id=None; record.updated_at=datetime.now(timezone.utc)
    if record.record_type=="evidence":
        evidence=db.query(EvidenceItem).filter_by(evidence_key=record.record_key).first()
        if evidence:
            evidence_payload=record_snapshot(draft)
            evidence.title=str(evidence_payload.get("title") or record.title)[:500]
            evidence.url=str(evidence_payload.get("url") or evidence.url)[:2000]
            evidence.file_path=str(evidence_payload.get("file_path") or evidence.file_path)[:2000]
            evidence.provenance=str(evidence_payload.get("provenance") or evidence.provenance)
            evidence.current_version_id=draft.id
    if record.record_type in {"experience","achievement","project"}:
        new_payload=record_snapshot(draft); new_ids=set(new_payload.get("evidence_ids",[]) or [])
        previous_payload=record_snapshot(previous) if previous else {}; old_ids=set(previous_payload.get("evidence_ids",[]) or [])
        for evidence_key in old_ids|new_ids:
            evidence=db.query(EvidenceItem).filter_by(evidence_key=str(evidence_key)).first()
            if not evidence: continue
            try: linked=set(json.loads(evidence.linked_record_ids or "[]"))
            except Exception: linked=set()
            if evidence_key in new_ids: linked.add(record.id)
            else: linked.discard(record.id)
            evidence.linked_record_ids=canonical_json(sorted(linked))
    db.commit(); return draft

def current_profile_map(db):
    result={}; content={}
    for record in db.query(ProfileRecord).order_by(ProfileRecord.record_type,ProfileRecord.record_key).all():
        version=db.get(ProfileVersion,record.current_version_id) if record.current_version_id else None
        if not version or version.status!="published": continue
        key=f"{record.record_type}:{record.record_key}" if record.record_type not in {"identity","summary","education"} else record.record_type
        result[key]=version.id; content[key]={"version_id":version.id,"version_label":version.version_label,"content":record_snapshot(version)}
    return result,content

def profile_content_for_map(db, version_map):
    content={}
    for key,version_id in (version_map or {}).items():
        version=db.get(ProfileVersion,int(version_id))
        if not version or version.status not in {"published","archived"}:
            raise ValueError(f"Application profile map references a non-published version: {version_id}")
        record=db.get(ProfileRecord,version.record_id)
        if not record: continue
        content[key]={"version_id":version.id,"version_label":version.version_label,"content":record_snapshot(version)}
    return content

def build_application_snapshot(db, application, assessment=None, mapping=None, profile_version_map=None):
    if application.profile_snapshot_hash:
        raise ValueError("Application preparation snapshots are immutable and cannot be recomputed.")
    if profile_version_map is None:
        version_map,content=current_profile_map(db)
    else:
        version_map=profile_version_map
        content=profile_content_for_map(db,version_map)
    assessment=assessment or {}; mapping=mapping or []
    payload={"version_map":version_map,"versions":content,"assessment":assessment,"evidence_mapping":mapping}
    application.profile_version_map=canonical_json(version_map)
    application.assessment_snapshot_json=canonical_json(assessment)
    application.evidence_mapping_snapshot_json=canonical_json(mapping)
    application.profile_snapshot_hash=sha256(payload)
    application.profile_snapshot_created_at=datetime.now(timezone.utc)
    db.commit(); return payload

def audit_application_snapshot(db, application, live_assessment=None, live_mapping=None):
    try: saved_map=json.loads(application.profile_version_map or "{}")
    except Exception: saved_map={}
    current_map,live_content=current_profile_map(db)
    changes=[]
    for key,version_id in saved_map.items():
        current=live_content.get(key)
        if not current:
            changes.append({"record":key,"change":"record_missing"}); continue
        if current["version_id"]!=version_id:
            old=db.get(ProfileVersion,version_id); old_content=record_snapshot(old) if old else {}
            changes.append({"record":key,"prepared_version":old.version_label if old else str(version_id),
                "current_version":current["version_label"],"change":"version_changed",
                "diff":_dict_diff(old_content,current["content"])})
    for key,current in live_content.items():
        if key not in saved_map: changes.append({"record":key,"change":"added_after_preparation","current_version":current["version_label"]})
    saved_assessment=json.loads(application.assessment_snapshot_json or "{}")
    saved_mapping=json.loads(application.evidence_mapping_snapshot_json or "[]")
    live_assessment=live_assessment if live_assessment is not None else saved_assessment
    live_mapping=live_mapping if live_mapping is not None else saved_mapping
    current_payload={"version_map":current_map,"versions":live_content,"assessment":live_assessment,"evidence_mapping":live_mapping}
    current_hash=sha256(current_payload)
    return {"hash":application.profile_snapshot_hash,"current_hash":current_hash,"hash_matches":current_hash==application.profile_snapshot_hash,
      "profile_changed":bool(changes),"changed_records":changes,
      "assessment_changed":canonical_json(live_assessment)!=canonical_json(saved_assessment),
      "evidence_mapping_changed":canonical_json(live_mapping)!=canonical_json(saved_mapping),
      "prepared_at":application.profile_snapshot_created_at.isoformat() if application.profile_snapshot_created_at else None}

def _dict_diff(old,new,prefix=""):
    out=[]
    for key in sorted(set(old)|set(new)):
        a,b=old.get(key),new.get(key); path=f"{prefix}.{key}" if prefix else key
        if isinstance(a,dict) and isinstance(b,dict): out.extend(_dict_diff(a,b,path))
        elif canonical_json(a)!=canonical_json(b): out.append({"field":path,"before":a,"after":b})
    return out[:30]


REQUIREMENT_CATEGORIES={
 "leadership":["leadership","manage a team","people management","cross-functional","stakeholder management","team lead"],
 "campaigns":["campaign","demand generation","outbound","acquisition","lifecycle","growth marketing"],
 "analytics":["analytics","data analysis","metrics","experimentation","crm","reporting","sql"],
 "product":["product management","roadmap","product strategy","user research","product operations","discovery"],
 "technical":["python","fastapi","api","software","engineering","firebase","cloud infrastructure"],
 "research":["research","due diligence","market analysis","investment analysis","financial modelling","valuation"],
 "domain":["enterprise","b2b","international marketing","healthcare","fintech","financial services"],
 "communication":["communication","writing","presentation","client-facing","partner relationships"],
}
def extract_requirements(description, limit=15):
    text=re.sub(r"\s+"," ",description or "").strip()
    if not text: return []
    sentences=re.split(r"(?<=[.!?])\s+|\s*[•●▪]\s*|\s*[-–]\s+",text)
    out=[]; seen=set()
    for sentence in sentences:
        sentence=sentence.strip(" .;:-")
        if len(sentence)<18 or len(sentence)>450: continue
        low=sentence.lower()
        is_requirement=bool(re.search(r"\b(require|must|should|experience|proven|ability|knowledge|proficiency|responsib|minimum|years|degree|strong|excellent|familiarity|demonstrated)\b",low))
        cats=[cat for cat,terms in REQUIREMENT_CATEGORIES.items() if any(term in low for term in terms)]
        if not is_requirement and not cats: continue
        if not cats: cats=["experience"]
        key=normalise_text(sentence)
        if key in seen: continue
        seen.add(key)
        preferred=any(x in low for x in ("preferred","nice to have","bonus","desirable","advantage"))
        out.append({"key":hashlib.sha1(key.encode()).hexdigest()[:16],"text":sentence[:450],"type":"preferred" if preferred else "essential","category":cats[0],"source_excerpt":sentence[:450]})
        if len(out)>=limit: break
    # If no requirement phrasing exists, retain a few category-bearing bullets/sentences.
    return out

def candidate_evidence_corpus(db, profile_version_map=None):
    corpus=[]
    if profile_version_map is None:
        selected=[(record,db.get(ProfileVersion,record.current_version_id) if record.current_version_id else None) for record in db.query(ProfileRecord).order_by(ProfileRecord.record_type,ProfileRecord.record_key).all()]
    else:
        selected=[]
        seen_version_ids=set()
        for _,version_id in sorted(profile_version_map.items()):
            if version_id in seen_version_ids: continue
            seen_version_ids.add(version_id)
            version=db.get(ProfileVersion,int(version_id))
            record=db.get(ProfileRecord,version.record_id) if version else None
            if record: selected.append((record,version))
    for record,version in selected:
        if not version or version.status not in {"published","archived"}: continue
        payload=record_snapshot(version)
        if record.record_type in {"experience","achievement","project","summary","education","evidence"}:
            corpus.append({"key":f"profile:{record.record_type}:{record.record_key}","title":payload.get("_record_title",record.title),
              "text":canonical_json(payload),"version_id":version.id,"status":"published"})
    if profile_version_map is None:
        for item in db.query(EvidenceItem).all():
            version=db.get(ProfileVersion,item.current_version_id) if item.current_version_id else None
            if not version or version.status not in {"published","archived"}: continue
            corpus.append({"key":f"evidence:{item.evidence_key}","title":item.title,"text":f"{item.title} {item.provenance} {item.url}","version_id":item.current_version_id,"status":"evidence"})
    return corpus

def map_requirements(db, opportunity_id, persist=True, profile_version_map=None):
    from app.legacy.models import Job
    job=db.get(Job,opportunity_id)
    if not job: return []
    reqs=extract_requirements(job.description)
    # Keep one canonical set per opportunity; mapping runs are append-only, live flags move.
    existing=db.query(RequirementExtraction).filter_by(opportunity_id=opportunity_id).all()
    if not existing:
        for req in reqs:
            db.add(RequirementExtraction(opportunity_id=opportunity_id,requirement_key=req["key"],text=req["text"],requirement_type=req["type"],category=req["category"],source_excerpt=req["source_excerpt"]))
        db.flush(); existing=db.query(RequirementExtraction).filter_by(opportunity_id=opportunity_id).all()
    run_id=uuid.uuid4().hex
    if profile_version_map is None:
        mapping_version_map,mapping_version_content=current_profile_map(db)
    else:
        mapping_version_map=profile_version_map
        mapping_version_content=profile_content_for_map(db,profile_version_map)
    mapping_profile_hash=sha256({"version_map":mapping_version_map,"versions":mapping_version_content})
    if persist:
        for row in db.query(EvidenceMapping).filter_by(opportunity_id=opportunity_id,is_live=True).all(): row.is_live=False
    corpus=candidate_evidence_corpus(db,profile_version_map)
    result=[]
    for req in existing:
        req_terms=set(normalise_text(req.text).split())
        matches=[]
        for evidence in corpus:
            ev_terms=set(normalise_text(evidence["text"]).split())
            meaningful={t for t in req_terms if len(t)>3}
            overlap=len(meaningful & ev_terms)/max(1,len(meaningful))
            category_terms=set(REQUIREMENT_CATEGORIES.get(req.category,[]))
            category_hit=any(term in evidence["text"].lower() for term in category_terms)
            strength=min(1.0,overlap+(0.15 if category_hit else 0))
            if strength>=0.34: assessment="supported"
            elif strength>=0.16: assessment="partial"
            elif strength>=0.08: assessment="potential_match"
            else: continue
            matches.append((strength,evidence,assessment))
        matches.sort(key=lambda x:x[0],reverse=True)
        if matches:
            for strength,evidence,assessment in matches[:3]:
                explanation=f"Matched against {evidence['title']} ({evidence['key']}). Rule-based text overlap; verify the underlying claim before submission."
                result.append({"requirement_id":req.id,"requirement":req.text,"category":req.category,"type":req.requirement_type,
                    "evidence_key":evidence["key"],"evidence_title":evidence["title"],"evidence_text":evidence["text"][:1200],
                    "assessment":assessment,"explanation":explanation,"strength":round(strength,3),"mapping_profile_hash":mapping_profile_hash,"mapping_stale":False})
                if persist: db.add(EvidenceMapping(opportunity_id=opportunity_id,requirement_id=req.id,evidence_key=evidence["key"],evidence_text=evidence["text"][:4000],assessment=assessment,explanation=explanation,match_strength=strength,mapping_run_id=run_id,mapping_profile_hash=mapping_profile_hash,is_live=True))
        else:
            explanation="No sufficiently specific candidate evidence was found in the current published profile and evidence library."
            result.append({"requirement_id":req.id,"requirement":req.text,"category":req.category,"type":req.requirement_type,
                "evidence_key":"","evidence_title":"None found","evidence_text":"","assessment":"gap",
                "explanation":explanation,"strength":0,"mapping_profile_hash":mapping_profile_hash,"mapping_stale":False})
            if persist: db.add(EvidenceMapping(opportunity_id=opportunity_id,requirement_id=req.id,evidence_key="",evidence_text="",assessment="gap",explanation=explanation,match_strength=0,mapping_run_id=run_id,mapping_profile_hash=mapping_profile_hash,is_live=True))
    if persist: db.commit()
    return result

def compute_assessment(db, opportunity_id, application=None, persist=True, profile_version_map=None):
    from app.legacy.models import Job
    job=db.get(Job,opportunity_id)
    if not job: return {}
    existing_live=live_mapping_payload(db,opportunity_id)
    if profile_version_map is not None:
        mapping=map_requirements(db,opportunity_id,persist=persist,profile_version_map=profile_version_map)
    else:
        mapping=existing_live if existing_live else map_requirements(db,opportunity_id,persist=persist)
    req_count=len({x["requirement_id"] for x in mapping})
    by_req={}
    for item in mapping:
        current=by_req.setdefault(item["requirement_id"],item["assessment"])
        rank={"supported":4,"partial":3,"potential_match":2,"gap":1}
        if rank.get(item["assessment"],0)>rank.get(current,0): by_req[item["requirement_id"]]=item["assessment"]
    vals=list(by_req.values())
    supported=vals.count("supported"); partial=vals.count("partial"); potential=vals.count("potential_match"); gaps=vals.count("gap")
    ratio=(supported+0.5*partial+0.25*potential)/max(1,len(vals))
    evidence_fit="strong" if ratio>=0.75 else "partial" if ratio>=0.45 else "weak" if ratio>0 else "gap"
    eligibility=job.eligibility if job.eligibility in {"likely","verify","restricted","ineligible"} else "verify"
    has_materials=bool(application and (application.cv_text or "").strip() and (application.cover_letter or "").strip())
    readiness="blocked" if eligibility=="ineligible" else "ready" if has_materials and gaps==0 else "needs_work"
    mapping_stale=any(x.get("mapping_stale") for x in mapping)
    desc_len=len(job.description or "")
    confidence="low" if mapping_stale else "high" if desc_len>=1200 and req_count>=5 else "medium" if desc_len>=350 and req_count>=2 else "low"
    payload={"opportunity_fit":round(float(job.score or 0),1),"evidence_fit":evidence_fit,"eligibility":eligibility,
      "application_readiness":readiness,"assessment_confidence":confidence,
      "explanation":{"requirements":len(vals),"supported":supported,"partial":partial,"potential_match":potential,"gaps":gaps,
        "mapping_stale":mapping_stale,
        "basis":"Rules-based extraction and lexical evidence matching. This is a review aid, not a legal or hiring decision."}}
    if persist:
        row=db.query(AssessmentDimension).filter_by(opportunity_id=opportunity_id).order_by(AssessmentDimension.assessed_at.desc()).first()
        if row is None: row=AssessmentDimension(opportunity_id=opportunity_id); db.add(row)
        row.opportunity_fit=payload["opportunity_fit"]; row.evidence_fit=evidence_fit; row.eligibility=eligibility
        row.application_readiness=readiness; row.assessment_confidence=confidence; row.explanation_json=canonical_json(payload["explanation"])
        row.assessed_at=datetime.now(timezone.utc)
        db.commit()
    return payload

def live_mapping_payload(db, opportunity_id):
    rows=db.query(EvidenceMapping).filter_by(opportunity_id=opportunity_id,is_live=True).all()
    reqs={r.id:r for r in db.query(RequirementExtraction).filter_by(opportunity_id=opportunity_id).all()}
    current_map,current_content=current_profile_map(db)
    current_profile_hash=sha256({"version_map":current_map,"versions":current_content})
    out=[]
    for row in rows:
        req=reqs.get(row.requirement_id)
        if req:
            title=row.evidence_key or "None found"
            if row.evidence_key.startswith("profile:"):
                parts=row.evidence_key.split(":",2)
                if len(parts)==3:
                    record=db.query(ProfileRecord).filter_by(record_type=parts[1],record_key=parts[2]).first()
                    if record:
                        current=db.get(ProfileVersion,record.current_version_id) if record.current_version_id else None
                        title=record_snapshot(current).get("_record_title",record.title) if current else record.title
            elif row.evidence_key.startswith("evidence:"):
                evidence=db.query(EvidenceItem).filter_by(evidence_key=row.evidence_key.split(":",1)[1]).first()
                if evidence: title=evidence.title
            out.append({"requirement_id":req.id,"requirement":req.text,"category":req.category,"type":req.requirement_type,
              "evidence_key":row.evidence_key,"evidence_title":title,"evidence_text":row.evidence_text,"assessment":row.assessment,"explanation":row.explanation,"strength":row.match_strength,
              "mapping_profile_hash":row.mapping_profile_hash,"mapping_stale":bool(not row.mapping_profile_hash or row.mapping_profile_hash!=current_profile_hash)})
    return out

def mark_stale_opportunities(db, days=14):
    from app.legacy.models import Job, OpportunityVerification
    cutoff=datetime.now(timezone.utc)-timedelta(days=days)
    count=0
    for job in db.query(Job).filter(Job.canonical_id.is_(None)).all():
        checked=job.last_verified_at or job.discovered_at
        if checked and checked.tzinfo is None: checked=checked.replace(tzinfo=timezone.utc)
        if checked and checked<cutoff and job.verification_status not in {"closed","removed","expired","stale"}:
            job.verification_status="stale"
            db.add(OpportunityVerification(opportunity_id=job.id,status="stale",verified_at=None,
                verification_source="",notes=f"Automatically marked stale after {days} days without verification."))
            count+=1
    if count: db.commit()
    return count


def deduplicate_opportunities(db):
    from app.legacy.models import Job, Application, OpportunityVerification
    jobs=db.query(Job).order_by(Job.discovered_at.asc(),Job.id.asc()).all()
    groups={}
    for job in jobs:
        h=opportunity_hash(job.title,job.company,job.location); job.dedup_hash=h
        job.canonical_url=canonical_url(job.url)
        if not job.primary_source: job.primary_source=job.source
        try: existing_refs=json.loads(job.source_references_json or "[]")
        except Exception: existing_refs=[]
        own_ref={"source":job.source,"url":canonical_url(job.url),"discovered_at":job.discovered_at.isoformat() if job.discovered_at else None}
        if not any(x.get("source")==own_ref["source"] and x.get("url")==own_ref["url"] for x in existing_refs): existing_refs.append(own_ref)
        job.source_references_json=canonical_json(existing_refs)
        # Existing aliases remain aliases on subsequent migration runs. Their
        # canonical relationship is stable and they are not reconsidered as roots.
        if job.canonical_id is None: groups.setdefault(h,[]).append(job)
    for h,group in groups.items():
        if len(group)<2: continue
        def _sort_date(item):
            value=item.discovered_at
            if value is None: return (datetime.max.replace(tzinfo=timezone.utc),item.id or 0)
            return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value,item.id or 0)
        group.sort(key=_sort_date)
        canonical=group[0]
        refs=[]
        earliest=min((j.discovered_at for j in group if j.discovered_at),default=canonical.discovered_at)
        latest=max((j.last_seen_at for j in group if j.last_seen_at),default=canonical.last_seen_at)
        for item in group:
            src_refs=[]
            try: src_refs=json.loads(item.source_references_json or "[]")
            except Exception: pass
            src_refs += [{"source":item.source,"url":canonical_url(item.url),"discovered_at":item.discovered_at.isoformat() if item.discovered_at else None}]
            refs.extend(src_refs)
            if item.id==canonical.id: continue
            item.canonical_id=canonical.id
            for verification in db.query(OpportunityVerification).filter_by(opportunity_id=item.id).all():
                verification.opportunity_id=canonical.id
            # Preserve an existing application by moving it to the canonical job
            # when the canonical record has no application. If both have an
            # application, retain both records rather than overwriting either.
            alias_app=db.query(Application).filter_by(job_id=item.id).first()
            canonical_app=db.query(Application).filter_by(job_id=canonical.id).first()
            if alias_app and not canonical_app:
                alias_app.job_id=canonical.id
            if not db.query(OpportunityDeduplication).filter_by(canonical_id=canonical.id,source_reference_id=item.id).first():
                db.add(OpportunityDeduplication(canonical_id=canonical.id,source_reference_id=item.id,dedup_hash=h))
        unique={(x.get("source"),x.get("url")):x for x in refs}
        canonical.source_references_json=canonical_json(list(unique.values()))
        canonical.discovered_at=earliest; canonical.last_seen_at=latest; canonical.canonical_url=canonical_url(canonical.url)
        earliest_source=group[0]
        canonical.primary_source=earliest_source.source; canonical.source=earliest_source.source
        best_desc=max(group,key=lambda j:len(j.description or ""))
        canonical.description=best_desc.description or canonical.description
        verification_rows=db.query(OpportunityVerification).filter_by(opportunity_id=canonical.id).order_by(OpportunityVerification.recorded_at.desc()).all()
        authoritative=[row for row in verification_rows if row.status in {"active","verified","closed","removed","expired"}]
        chosen=(authoritative or verification_rows)
        if chosen:
            latest=chosen[0]
            canonical.verification_status=latest.status
            canonical.last_verified_at=latest.verified_at
            canonical.verification_source=latest.verification_source
            canonical.verification_notes=latest.notes
            canonical.active=latest.status not in {"closed","removed","expired"}
        try:
            from app.services.classification.scoring import score_job_detailed
            from app.services.candidate.preferences import get_preferences
            score,track,eligibility,reasons,evidence=score_job_detailed(canonical.title,canonical.location,canonical.description,get_preferences())
            canonical.score=score; canonical.track=track; canonical.eligibility=eligibility; canonical.reasons=reasons
            canonical.eligibility_evidence=json.dumps(evidence)
        except Exception: pass
    for job in db.query(Job).filter(Job.canonical_id.is_(None)).all():
        if not db.query(OpportunityVerification).filter_by(opportunity_id=job.id).first():
            db.add(OpportunityVerification(opportunity_id=job.id,status=job.verification_status or "new",notes="Initial v14.0 status; not independently verified."))
    db.commit()
    canonical_count=db.query(Job).filter(Job.canonical_id.is_(None)).count()
    duplicate_count=db.query(Job).filter(Job.canonical_id.is_not(None)).count()
    return {"indexed":len(jobs),"canonical":canonical_count,"duplicates_merged":duplicate_count}

