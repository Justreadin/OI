"""Persistent, user-editable candidate intelligence profile.

Verified project/evidence records remain in profile.py. This module stores candidate
facts and preferences supplied or confirmed by the user, without inventing them.
"""
import copy, json, os
from app.services.candidate.profile import PROFILE
from app.core.config import settings
from app.legacy.database import backend

PATH = os.getenv('CANDIDATE_PROFILE_PATH', './data/candidate_profile.json')
DEFAULTS = {
    'name': PROFILE['name'], 'headline': PROFILE['headline'],
    'email': PROFILE['contact']['email'], 'phone': '',
    'location': PROFILE['location'], 'website': PROFILE['links']['portfolio'],
    'linkedin': '', 'github': PROFILE['links']['github'],
    'summary': '', 'skills': '', 'education_notes': '',
    'experience_notes': '', 'project_notes': '', 'achievements': '',
    'career_interests': '', 'languages': '', 'additional_context': ''
}

def _load_versioned_profile(version_map=None):
    """Read only published candidate record versions; drafts never feed applications."""
    try:
        from app.legacy.database import engine, SessionLocal
        if engine is None: return {}
        from app.legacy.models import ProfileRecord, ProfileVersion
        db=SessionLocal()
        try:
            records=db.query(ProfileRecord).all()
            out={"identity":{},"summary":{},"education":None,"experience":[],"achievement":[],"project":[],"evidence":[]}
            selected=[]
            if version_map is not None:
                seen_version_ids=set()
                for _,version_id in sorted(version_map.items()):
                    if version_id in seen_version_ids: continue
                    seen_version_ids.add(version_id)
                    version=db.get(ProfileVersion,int(version_id))
                    if not version or version.status not in {"published","archived"}: continue
                    record=db.get(ProfileRecord,version.record_id)
                    if record: selected.append((record,version))
            else:
                for record in records:
                    version=db.get(ProfileVersion,record.current_version_id) if record.current_version_id else None
                    if version and version.status in {"published","archived"}: selected.append((record,version))
            for record,version in selected:
                try: content=json.loads(version.snapshot_json or "{}")
                except Exception: content={}
                if record.record_type in {"identity","summary"}: out[record.record_type]=content
                elif record.record_type=="education": out["education"]=content.get("education") or content
                elif record.record_type in {"experience","achievement","project","evidence"}:
                    out[record.record_type].append({"key":record.record_key,"title":content.get("_record_title",record.title),"content":content,"version_id":version.id})
            return out
        finally: db.close()
    except Exception:
        return {}

def get_candidate_profile(profile_version_map=None):
    if backend == 'firestore':
        from app.services.persistence.firestore_database import get_workspace_document
        saved = get_workspace_document('candidates', 'primary', {})
    else:
        try:
            with open(PATH, encoding='utf-8') as f: saved = json.load(f)
        except (OSError, ValueError, TypeError): saved = {}
    data = {**DEFAULTS, **{k: str(v) for k, v in saved.items() if k in DEFAULTS}}
    configured_path=os.getenv('CANDIDATE_PROFILE_PATH', './data/candidate_profile.json')
    versioned=_load_versioned_profile(profile_version_map) if (profile_version_map is not None or PATH==configured_path) else {}
    data.update({k:str(v) for k,v in versioned.get("identity",{}).items() if k in DEFAULTS and v is not None})
    data.update({k:str(v) for k,v in versioned.get("summary",{}).items() if k in DEFAULTS and v is not None})
    if versioned:
        # Legacy free-text fields are no longer an unversioned side channel. Their
        # migrated record versions are the only source used for application copy.
        for field in ("education_notes","experience_notes","project_notes","achievements"):
            data[field]=""
        if versioned.get("education") and isinstance(versioned.get("education"),dict):
            data["education_notes"]=str(versioned["education"].get("notes", ""))
        for record_type,field in (("experience","experience_notes"),("project","project_notes"),("achievement","achievements")):
            notes=[str(item["content"].get("notes")) for item in versioned.get(record_type,[]) if item["content"].get("notes")]
            data[field]="\n".join(notes)
    profile = copy.deepcopy(PROFILE)
    profile['name'] = data['name']; profile['headline'] = data['headline']; profile['location'] = data['location']
    profile['contact']['email'] = data['email']; profile['contact']['phone'] = data['phone']
    profile['contact']['website'] = data['website']; profile['links']['portfolio'] = data['website']
    profile['links']['github'] = data['github']; profile['links']['linkedin'] = data['linkedin']
    if versioned.get("education"):
        profile['education']=versioned['education'] if isinstance(versioned['education'],list) else profile['education']
    # Once v14 records exist, their published state is the application-generation
    # source of truth. Preserve all claim wording and verification labels.
    versioned_evidence=[]
    by_key={}
    for item in versioned.get("experience",[]):
        c=item["content"]; facts=list(c.get("facts",[]) or [])
        for field in ("responsibilities","contributions","outcomes"):
            value=c.get(field)
            if value: facts.append({"claim":str(value),"status":"user_reported","use":"candidate-published record; verify before submission"})
        row={"id":item["key"],"name":c.get("organisation") or item["title"],"role":c.get("position") or c.get("role",""),
             "tracks":c.get("skills",[]) if isinstance(c.get("skills",[]),list) else [x.strip() for x in str(c.get("skills","")).split(",") if x.strip()],"facts":facts}
        versioned_evidence.append(row); by_key[item["key"]]=row
    for item in versioned.get("achievement",[]):
        c=item["content"]; organisation=c.get("organisation","")
        target=next((v for v in versioned_evidence if str(v.get("name","")).lower()==str(organisation).lower()),None)
        claim=c.get("contribution") or c.get("outcome") or ""
        if target and claim:
            target.setdefault("facts",[]).append({"claim":claim,"status":c.get("verification_status","user_reported"),"use":c.get("use_constraint","")})
        elif claim:
            versioned_evidence.append({"id":item["key"],"name":organisation or item["title"],"role":c.get("role","Achievement"),"tracks":[],"facts":[{"claim":claim,"status":c.get("verification_status","user_reported"),"use":c.get("use_constraint","")}]})
    for item in versioned.get("project",[]):
        c=item["content"]; desc=c.get("description","")
        versioned_evidence.append({"id":item["key"],"name":c.get("name") or item["title"],"role":c.get("role","Project"),"tracks":[],
          "facts":[{"claim":desc,"status":"user_reported","use":"project description; verify before submission"}] if desc else []})
    if versioned_evidence: profile['evidence']=versioned_evidence
    profile['candidate_details'] = data
    profile['profile_versioned'] = bool(versioned_evidence or versioned.get("identity"))
    return profile

def save_candidate_profile(values):
    clean = {k: str(values.get(k, '')).strip()[:12000] for k in DEFAULTS if k in values}
    if backend == 'firestore':
        from app.services.persistence.firestore_database import get_workspace_document, set_workspace_document
        current = {**DEFAULTS, **get_workspace_document('candidates', 'primary', {})}
        current.update(clean); return set_workspace_document('candidates', 'primary', current)
    os.makedirs(os.path.dirname(PATH) or '.', exist_ok=True)
    current = {**DEFAULTS}
    try:
        with open(PATH, encoding='utf-8') as f: current.update(json.load(f))
    except (OSError, ValueError, TypeError): pass
    current.update(clean)
    with open(PATH, 'w', encoding='utf-8') as f: json.dump(current, f, ensure_ascii=False, indent=2)
    return current
