"""Briefing aggregation over existing candidate-owned Vardinal records."""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
from typing import Any

def _dt(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.replace("Z","+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None

def _revision(repo, application):
    versions = repo.versions("applications", application["id"], 1) or []
    return (versions[0].get("payload") or {}) if versions else {}

def build_briefing(repo, *, now=None, horizon_days=30):
    now = now or datetime.now(timezone.utc)
    horizon = now + timedelta(days=horizon_days)
    applications = repo.list("applications", 100)
    commitments = repo.list("commitments", 100)
    opportunities = repo.list("saved_opportunities", 100)
    outcomes = repo.list("outcomes", 100)
    actions, deadlines, recent = [], [], []
    application_summaries = []
    for app in applications:
        payload = _revision(repo, app)
        title = app.get("title") or payload.get("title") or "Untitled application"
        employer = app.get("employer") or payload.get("employer") or "Employer not specified"
        due = _dt(payload.get("deadline") or payload.get("application_deadline"))
        follow_up = _dt(payload.get("next_follow_up_at") or payload.get("follow_up_at"))
        interview = _dt(payload.get("interview_at") or payload.get("assessment_at"))
        status = app.get("status","preparing")
        plan = payload.get("application_plan") or {}
        if due and now <= due <= horizon and status not in {"submitted","rejected","withdrawn","closed"}:
            deadlines.append({"type":"application_deadline","application_id":app["id"],"title":title,"employer":employer,"due_at":due.isoformat()})
        if follow_up and follow_up <= horizon:
            deadlines.append({"type":"application_follow_up","application_id":app["id"],"title":f"Follow up with {employer}","due_at":follow_up.isoformat()})
            if follow_up <= horizon:
                actions.append({"key":"application_follow_up","application_id":app["id"],"title":f"Follow up: {title}","description":"A follow-up date is recorded for this application.","priority":"high" if follow_up <= now else "normal"})
        if interview and now <= interview <= horizon:
            deadlines.append({"type":"interview_or_assessment","application_id":app["id"],"title":f"{title} interview or assessment","employer":employer,"due_at":interview.isoformat()})
        if status in {"preparing","draft","needs_attention"}:
            actions.append({"key":"continue_application","application_id":app["id"],"title":f"Continue {title}","description":f"Review outstanding application requirements for {employer}.","priority":"normal"})
        if app.get("approval_status") == "invalidated":
            actions.append({"key":"reapprove_application","application_id":app["id"],"title":f"Review changed application: {title}","description":"A material change invalidated the previous approval.","priority":"high"})
        if plan.get("destination_resolution",{}).get("state") in {"ambiguous","unresolved"}:
            actions.append({"key":"resolve_destination","application_id":app["id"],"title":f"Confirm destination for {title}","description":"The application destination is unresolved or ambiguous.","priority":"high"})
        resolution_date = _dt(plan.get("destination_resolution",{}).get("resolved_at"))
        if resolution_date and resolution_date < now - timedelta(days=7) and status not in {"submitted","rejected","withdrawn","closed"}:
            actions.append({"key":"reinspect_destination","application_id":app["id"],"title":f"Recheck application destination: {title}","description":"The saved destination resolution is older than seven days; verify that the vacancy is still available.","priority":"normal"})
        application_summaries.append({
            "id":app["id"],"title":title,"employer":employer,"status":status,
            "approval_status":app.get("approval_status","pending"),
            "submission_status":app.get("submission_status","not_started"),
            "updated_at":app.get("updated_at"),
        })
        updated = _dt(app.get("updated_at"))
        if updated:
            recent.append({"type":"application_updated","application_id":app["id"],"title":title,"employer":employer,"occurred_at":updated.isoformat()})
    for item in commitments:
        due = _dt(item.get("due_at") or item.get("deadline") or item.get("follow_up_at"))
        if due and due <= horizon:
            entry={"type":"commitment","id":item["id"],"title":item.get("title") or item.get("description") or "Follow-up commitment","due_at":due.isoformat(),"status":item.get("status","open")}
            deadlines.append(entry)
            if due <= horizon and item.get("status","open") not in {"completed","cancelled","closed"}:
                actions.append({"key":"complete_commitment","commitment_id":item["id"],"title":entry["title"],"description":"A recorded follow-up or career commitment is due.","priority":"high" if due <= now else "normal"})
    for item in opportunities:
        due = _dt(item.get("deadline") or item.get("application_deadline"))
        if due and now <= due <= horizon:
            deadlines.append({"type":"opportunity_deadline","opportunity_id":item.get("opportunity_id"),"title":item.get("title","Saved opportunity"),"due_at":due.isoformat()})
    for item in outcomes:
        occurred = _dt(item.get("observed_at") or item.get("created_at"))
        if occurred:
            recent.append({"type":"application_outcome","application_id":item.get("application_id"),"outcome":item.get("outcome"),"occurred_at":occurred.isoformat()})
    deadlines.sort(key=lambda x:x.get("due_at",""))
    recent.sort(key=lambda x:x.get("occurred_at",""),reverse=True)
    actions.sort(key=lambda x:0 if x.get("priority")=="high" else 1)
    return {
        "generated_at":now.isoformat(),
        "horizon_days":horizon_days,
        "summary":{
            "active_applications":sum(1 for a in applications if a.get("status") not in {"rejected","withdrawn","closed"}),
            "applications_needing_attention":len([a for a in actions if a["key"] in {"reapprove_application","resolve_destination"}]),
            "open_commitments":sum(1 for c in commitments if c.get("status","open") not in {"completed","cancelled","closed"}),
            "upcoming_deadlines":len(deadlines),
        },
        "recommended_actions":actions[:30],
        "upcoming_deadlines":deadlines[:50],
        "applications":application_summaries,
        "recent_activity":recent[:30],
        "data_sources":["applications","commitments","saved_opportunities","application_outcomes"],
        "limitations":["Briefing only surfaces dates and activity explicitly stored in Vardinal records; it does not infer employer deadlines or monitor external inboxes by itself."],
    }
