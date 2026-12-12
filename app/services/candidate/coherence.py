"""v15 Coherence: append-only outcome events and reproducible candidate analytics."""
from __future__ import annotations
import json, statistics
from collections import defaultdict
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.legacy.models import (Application, ApplicationOutcome, OutcomeEvidence, EvidenceItem,
                        Commitment, CompensationObservation, Job)

OUTCOME_STATES = {"acknowledged", "screening", "interview", "offer", "accepted", "declined", "rejected", "withdrawn", "closed"}
CONFIDENCE = {"confirmed", "reported", "unverified"}
TERMINAL = {"accepted", "declined", "rejected", "withdrawn", "closed"}
PROGRESSION = {"submitted": 0, "acknowledged": 1, "screening": 2, "interview": 3, "offer": 4, "accepted": 5, "declined": 5}

def parse_datetime(value):
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt

def record_outcome(db: Session, application: Application, state: str, occurred_at, confidence: str,
                   evidence_ids=None, notes=""):
    state = (state or "").strip().lower(); confidence = (confidence or "").strip().lower()
    if state not in OUTCOME_STATES:
        raise ValueError("Unsupported outcome state")
    if confidence not in CONFIDENCE:
        raise ValueError("A valid confidence level is required")
    evidence_ids = list(dict.fromkeys(int(x) for x in (evidence_ids or [])))
    if confidence == "confirmed" and not evidence_ids:
        raise ValueError("Confirmed outcomes require at least one evidence item")
    if confidence == "unverified" and evidence_ids:
        raise ValueError("Unverified outcomes cannot include evidence")
    if evidence_ids:
        found = {x[0] for x in db.query(EvidenceItem.id).filter(EvidenceItem.id.in_(evidence_ids)).all()}
        if found != set(evidence_ids):
            raise ValueError("One or more evidence items do not exist")
        from app.legacy.models import ProfileVersion
        for evidence_id in evidence_ids:
            evidence=db.get(EvidenceItem,evidence_id)
            version=db.get(ProfileVersion,evidence.current_version_id) if evidence and evidence.current_version_id else None
            if not version or version.status!="published":
                raise ValueError("Outcome evidence must be a published evidence item")
    if application.status != "submitted":
        raise ValueError("Outcomes can only be recorded after the application is marked submitted")
    occurred=parse_datetime(occurred_at)
    existing=db.query(ApplicationOutcome).filter_by(application_id=application.id).order_by(
        ApplicationOutcome.occurred_at.asc(),ApplicationOutcome.recorded_at.asc(),ApplicationOutcome.id.asc()).all()
    candidate={"state":state,"occurred_at":occurred,"recorded_at":datetime.now(timezone.utc)}
    def utc(value): return value.replace(tzinfo=timezone.utc) if value and value.tzinfo is None else value
    timeline=[{"state":e.state,"occurred_at":utc(e.occurred_at),"recorded_at":utc(e.recorded_at)} for e in existing]+[candidate]
    timeline.sort(key=lambda e:(e["occurred_at"],e["recorded_at"]))
    current="submitted"
    for item in timeline:
        next_state=item["state"]
        if current in TERMINAL:
            raise ValueError("An outcome cannot occur after a terminal application state")
        if next_state in {"accepted","declined"} and current!="offer":
            raise ValueError("Accepted or declined can only follow an offer")
        if next_state in {"rejected","withdrawn","closed"}:
            pass
        elif next_state not in PROGRESSION or PROGRESSION[next_state] <= PROGRESSION.get(current,0):
            raise ValueError(f"Invalid outcome transition: {current} → {next_state}")
        current=next_state
    event = ApplicationOutcome(application_id=application.id, state=state,
        occurred_at=occurred, confidence=confidence, notes=(notes or "")[:5000])
    db.add(event); db.flush()
    for evidence_id in evidence_ids:
        db.add(OutcomeEvidence(outcome_id=event.id, evidence_item_id=evidence_id))
    # Current state follows the event chronology, not the time at which an old event was entered.
    final_event=max(existing+[event],key=lambda e:(utc(e.occurred_at),utc(e.recorded_at),e.id or 0))
    application.current_outcome_state=final_event.state
    application.outcome_confidence=final_event.confidence
    db.commit(); db.refresh(event)
    return event

def outcome_history(db: Session, application_id: int):
    rows = db.query(ApplicationOutcome).filter_by(application_id=application_id).order_by(
        ApplicationOutcome.occurred_at.desc(), ApplicationOutcome.id.desc()).all()
    result=[]
    for row in rows:
        evidence=(db.query(EvidenceItem).join(OutcomeEvidence, OutcomeEvidence.evidence_item_id==EvidenceItem.id)
                  .filter(OutcomeEvidence.outcome_id==row.id).all())
        result.append({"id":row.id,"state":row.state,"occurred_at":row.occurred_at.isoformat(),
            "recorded_at":row.recorded_at.isoformat(),"confidence":row.confidence,"notes":row.notes,
            "evidence":[{"id":e.id,"title":e.title,"url":e.url,"file_path":e.file_path} for e in evidence]})
    return result

def _application_context(db: Session):
    rows = db.query(Application).join(Job).all()
    out=[]
    for app in rows:
        events=db.query(ApplicationOutcome).filter_by(application_id=app.id).order_by(
            ApplicationOutcome.occurred_at.asc(),ApplicationOutcome.id.asc()).all()
        latest=events[-1] if events else None
        out.append({"application":app,"job":app.job,"events":events,"latest":latest,
                    "state":latest.state if latest else ("submitted" if app.status=="submitted" else "not_submitted"),
                    "confidence":latest.confidence if latest else "no_outcome"})
    return out

def _ids(records): return [r["application"].id for r in records]
def _metric(records, predicate, label):
    selected=[r for r in records if predicate(r)]
    ids=_ids(selected)
    counts={k:sum(1 for r in selected if r["confidence"]==k) for k in ("confirmed","reported","unverified","no_outcome")}
    return {"label":label,"total":len(selected),"application_ids":ids,"confidence":counts}

def application_analytics(db: Session):
    records=_application_context(db)
    patterns=[]
    # Funnel transitions are cohort-based; denominator includes every submitted application in scope.
    submitted=[r for r in records if r["application"].submitted_at is not None or r["application"].status=="submitted"]
    funnel=[]
    for state in ("acknowledged","screening","interview","offer"):
        reached=[r for r in submitted if any(e.state==state for e in r["events"])]
        funnel.append({"transition":f"submitted → {state}","numerator":len(reached),"denominator":len(submitted),
            "rate":round(100*len(reached)/len(submitted),1) if submitted else None,
            "application_ids":_ids(submitted),"converted_application_ids":_ids(reached),
            "confidence":{k:sum(1 for r in submitted if r["confidence"]==k) for k in ("confirmed","reported","unverified","no_outcome")},
            "converted_confidence":{k:sum(1 for r in reached if any(e.state==state and e.confidence==k for e in r["events"])) for k in ("confirmed","reported","unverified")}})
    # Grouped conversion by track and discovery source: outcome reached interview or offer.
    for dimension in ("track","source","evidence_strength","cv_variant"):
        groups=defaultdict(list)
        for r in submitted:
            app=r["application"]; job=r["job"]
            if dimension=="track": key=app.track_at_submission or job.track or "Unspecified"
            elif dimension=="source": key=app.source_at_submission or job.source or "Unspecified"
            elif dimension=="cv_variant": key=app.cv_variant_key or "default"
            else:
                snap={}
                try: snap=json.loads(app.assessment_snapshot_json or "{}")
                except Exception: pass
                key=(snap.get("evidence_fit") or "unknown")
            groups[key].append(r)
        entries=[]
        for key, group in sorted(groups.items()):
            converted=[r for r in group if any(e.state in {"interview","offer","accepted"} for e in r["events"])]
            entries.append({"key":key,"total":len(group),"converted":len(converted),
                "conversion_rate":round(100*len(converted)/len(group),1) if group else None,
                "application_ids":_ids(group),"converted_application_ids":_ids(converted),
                "confidence":{k:sum(1 for r in group if r["confidence"]==k) for k in ("confirmed","reported","unverified","no_outcome")},
                "converted_confidence":{k:sum(1 for r in converted if next((e.confidence for e in r["events"] if e.state in {"interview","offer","accepted"}),"no_outcome")==k) for k in ("confirmed","reported","unverified")},
                "context_basis":{basis:sum(1 for r in group if (r["application"].submission_context_source or "unknown")==basis) for basis in ("live_at_submission","migration_baseline","unknown")}})
        patterns.append({"dimension":dimension,"entries":entries})
    # Time between successive events; descriptive only, never predictive.
    transitions=defaultdict(list); time_ids=defaultdict(set); time_confidence=defaultdict(lambda:defaultdict(int))
    for r in records:
        events=sorted(r["events"],key=lambda e:(e.occurred_at.replace(tzinfo=timezone.utc) if e.occurred_at.tzinfo is None else e.occurred_at,e.recorded_at.replace(tzinfo=timezone.utc) if e.recorded_at.tzinfo is None else e.recorded_at))
        submitted_at=r["application"].submitted_at
        if submitted_at:
            if submitted_at.tzinfo is None: submitted_at=submitted_at.replace(tzinfo=timezone.utc)
            previous_state="submitted"; previous_at=submitted_at
            for event in events:
                occurred=event.occurred_at.replace(tzinfo=timezone.utc) if event.occurred_at.tzinfo is None else event.occurred_at
                key=f"{previous_state} → {event.state}"
                days=max(0,(occurred-previous_at).total_seconds()/86400)
                transitions[key].append(days); time_ids[key].add(r["application"].id); time_confidence[key][event.confidence]+=1
                previous_state=event.state; previous_at=occurred
    timings=[]
    for key, values in sorted(transitions.items()):
        timings.append({"transition":key,"count":len(values),"median_days":round(statistics.median(values),1),
            "min_days":round(min(values),1),"max_days":round(max(values),1),"application_ids":sorted(time_ids[key]),
            "confidence":dict(time_confidence[key])})
    states=("not_submitted","submitted","acknowledged","screening","interview","offer","accepted","declined","rejected","withdrawn","closed")
    current_state_records={state:_ids([r for r in records if r["state"]==state]) for state in states}
    return {"application_count":len(records),"submitted_count":len(submitted),"funnel":funnel,"patterns":patterns,
            "time_to_outcome":timings,"current_states":{state:len(current_state_records[state]) for state in states},
            "current_state_records":current_state_records}

def personal_market_intelligence(db: Session):
    from app.legacy.models import ApplicationCompensationSnapshot, OpportunityDisposition
    observations=db.query(CompensationObservation).order_by(CompensationObservation.recorded_at.asc()).all()
    latest_observation={}
    for obs in observations: latest_observation[obs.opportunity_id]=obs
    applications={a.job_id:a for a in db.query(Application).all()}
    dispositions={d.opportunity_id:d for d in db.query(OpportunityDisposition).all()}
    snapshots={s.application_id:s for s in db.query(ApplicationCompensationSnapshot).all()}
    event_cache={}
    for app in applications.values():
        event_cache[app.id]=db.query(ApplicationOutcome).filter_by(application_id=app.id).order_by(ApplicationOutcome.occurred_at.asc(),ApplicationOutcome.id.asc()).all()
    groups=defaultdict(list); undisclosed=defaultdict(lambda:{"count":0,"application_ids":set(),"opportunity_ids":set()}); included=0
    jobs=db.query(Job).filter(Job.canonical_id.is_(None)).all()
    for job in jobs:
        app=applications.get(job.id)
        buckets=[]
        if app and app.status=="submitted":
            snap=snapshots.get(app.id); obs=latest_observation.get(job.id)
            lo=snap.advertised_min if snap else (obs.advertised_min if obs else None)
            hi=snap.advertised_max if snap else (obs.advertised_max if obs else None)
            currency=snap.currency if snap else (obs.currency if obs else "")
            frequency=snap.payment_frequency if snap else (obs.payment_frequency if obs else "unspecified")
            confidence=snap.confidence if snap else (obs.confidence if obs else "low")
            capture_basis=snap.capture_method if snap else ("opportunity_observation" if obs else "unknown")
            buckets=["applied"]
            states={e.state for e in event_cache.get(app.id,[])}
            if states & {"interview","offer","accepted","declined"}: buckets.append("interviews")
            if "rejected" in states: buckets.append("rejections")
        elif not app and dispositions.get(job.id) and dispositions[job.id].state=="skipped":
            obs=db.get(CompensationObservation,dispositions[job.id].compensation_observation_id) if dispositions[job.id].compensation_observation_id else latest_observation.get(job.id)
            lo=obs.advertised_min if obs else None; hi=obs.advertised_max if obs else None
            currency=obs.currency if obs else ""; frequency=obs.payment_frequency if obs else "unspecified"
            confidence=obs.confidence if obs else "low"
            capture_basis=obs.recorded_by if obs else "unknown"
            buckets=["skipped"]
        else:
            continue
        for bucket in buckets:
            included+=1
            key=(bucket,(currency or "UNDISCLOSED").upper(),frequency or "unspecified")
            if lo is None and hi is None:
                item=undisclosed[key]; item["count"]+=1; item["opportunity_ids"].add(job.id)
                item.setdefault("confidence",defaultdict(int))[confidence]+=1
                item.setdefault("capture_basis",defaultdict(int))[capture_basis]+=1
                if app: item["application_ids"].add(app.id)
                continue
            midpoint=(lo+hi)/2 if lo is not None and hi is not None else (lo if lo is not None else hi)
            groups[key].append((float(midpoint),app.id if app else None,job.id,confidence,capture_basis))
    output=[]
    for (bucket,currency,frequency), values in sorted(groups.items()):
        nums=[v[0] for v in values]
        output.append({"bucket":bucket,"currency":currency,"payment_frequency":frequency,"count":len(values),
            "median":round(statistics.median(nums),2),"p25":round(_percentile(nums,.25),2),"p75":round(_percentile(nums,.75),2),
            "application_ids":sorted({v[1] for v in values if v[1] is not None}),"opportunity_ids":sorted({v[2] for v in values}),
            "confidence":{"high":sum(1 for v in values if v[3]=="high"),"medium":sum(1 for v in values if v[3]=="medium"),"low":sum(1 for v in values if v[3]=="low")},
            "capture_basis":dict(__import__("collections").Counter(v[4] for v in values))})
    undisclosed_rows=[{"bucket":k[0],"currency":k[1],"payment_frequency":k[2],"count":v["count"],
        "application_ids":sorted(v["application_ids"]),"opportunity_ids":sorted(v["opportunity_ids"]),"confidence":dict(v.get("confidence",{})),
        "capture_basis":dict(v.get("capture_basis",{}))} for k,v in sorted(undisclosed.items())]
    return {"signals":output,"undisclosed":undisclosed_rows,"undisclosed_count":sum(x["count"] for x in undisclosed_rows),"observation_count":included}

def _percentile(values, p):
    values=sorted(values)
    if not values: return 0
    if len(values)==1: return values[0]
    pos=(len(values)-1)*p; lo=int(pos); hi=min(lo+1,len(values)-1); frac=pos-lo
    return values[lo]*(1-frac)+values[hi]*frac


def ensure_sqlite_immutability_triggers(engine):
    """Add database-level guards so raw SQL cannot rewrite historical v15 records."""
    if engine.dialect.name != "sqlite":
        return
    immutable_tables=("application_outcomes","outcome_evidence","compensation_observations",
        "application_compensation_snapshots","assessment_snapshots","profile_evolution_deltas","profile_evolution_runs")
    with engine.begin() as conn:
        for table in immutable_tables:
            conn.exec_driver_sql(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is immutable'); END")
            conn.exec_driver_sql(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is immutable'); END")
