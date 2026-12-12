#!/usr/bin/env python3
"""Idempotent v13.6.0 -> v14.0.0 integrity migration.

Creates a timestamped SQLite backup before importing the application (which creates
new schema objects). Legacy application snapshots are anchored to the v14 migration
baseline; their exact historical candidate state cannot be reconstructed retroactively.
"""
from __future__ import annotations
import os, re, sqlite3, shutil, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0,str(ROOT))
from app.config import settings

def sqlite_path(url):
    if not url.startswith("sqlite:///"):
        raise RuntimeError("This migration script currently supports SQLite only. No database was modified.")
    raw=url.replace("sqlite:///", "", 1)
    path=Path(raw)
    return path if path.is_absolute() else ROOT/path

def backup_database(path):
    if not path.exists(): return None
    stamp=datetime.now().strftime("%Y%m%d-%H%M%S")
    backup=path.with_name(path.stem+f".pre-v14-{stamp}"+path.suffix)
    src=sqlite3.connect(str(path)); dst=sqlite3.connect(str(backup))
    try: src.backup(dst)
    finally: dst.close(); src.close()
    return backup

def main():
    if (settings.database_backend or "sqlite").lower()!="sqlite":
        raise RuntimeError("The v13-to-v14 migration utility currently supports DATABASE_BACKEND=sqlite only. No database was modified.")
    path=sqlite_path(settings.database_url)
    backup=backup_database(path)
    # Import only after backup: main applies additive schema migration and bootstraps
    # candidate records. It does not delete or rewrite the existing database rows.
    import app.main  # noqa: F401
    from app.database import SessionLocal
    from app.models import (Job, Application, ProfileRecord, ProfileVersion, CandidateDocument,
        EvidenceItem, AssessmentDimension, CompensationSignal, RequirementExtraction, OpportunityVerification)
    from app.integrity import (ensure_profile_bootstrap, deduplicate_opportunities,
        map_requirements, compute_assessment, live_mapping_payload, build_application_snapshot,
        mark_stale_opportunities)
    from app.compensation import extract_advertised_compensation
    db=SessionLocal()
    try:
        ensure_profile_bootstrap(db)
        # Convert pre-existing uploaded documents into evidence library records.
        for doc in db.query(CandidateDocument).filter_by(active=True).all():
            key=f"document:{doc.id}"
            evidence_item=db.query(EvidenceItem).filter_by(evidence_key=key).first()
            if not evidence_item:
                evidence_item=EvidenceItem(evidence_key=key,evidence_type="file",title=doc.original_name,
                    file_path=doc.stored_path,provenance=f"Existing candidate upload ({doc.category}); extracted text present: {bool(doc.extracted_text)}.")
                db.add(evidence_item); db.flush()
            evidence_record=db.query(ProfileRecord).filter_by(record_type="evidence",record_key=key).first()
            if not evidence_record:
                evidence_record,evidence_version=_create_initial_record(db,"evidence",key,doc.original_name,{"title":doc.original_name,"category":doc.category,
                    "file_path":doc.stored_path,"extracted_text":(doc.extracted_text or "")[:20000],"provenance":"Migrated candidate-uploaded document; review the original file before relying on extracted text."})
            else:
                evidence_item.current_version_id=evidence_record.current_version_id
        db.commit()
        dedup=deduplicate_opportunities(db)
        for job in db.query(Job).filter(Job.canonical_id.is_(None)).all():
            if not job.verification_status: job.verification_status="new"
            if not job.canonical_url: job.canonical_url=job.url
            if not db.query(OpportunityVerification).filter_by(opportunity_id=job.id).first():
                db.add(OpportunityVerification(opportunity_id=job.id,status=job.verification_status,verified_at=None,
                    verification_source="",notes="Initial v14.0 migration status; not independently verified."))
        db.commit()
        stale=mark_stale_opportunities(db,14)
        shortlist=db.query(Job).filter(Job.canonical_id.is_(None),Job.active.is_(True)).order_by(Job.score.desc()).limit(50).all()
        mapped=0
        for job in shortlist:
            existing_live=live_mapping_payload(db,job.id)
            if not existing_live or any(item.get("mapping_stale") for item in existing_live):
                mapping=map_requirements(db,job.id,persist=True)
            else:
                mapping=existing_live
            mapped+=len(mapping)
            compute_assessment(db,job.id,application=job.application,persist=True)
        # Assessment dimensions for all other canonical opportunities are explicit
        # but low-confidence until requirement mapping is run for them.
        assessed_ids={x.opportunity_id for x in db.query(AssessmentDimension).all()}
        for job in db.query(Job).filter(Job.canonical_id.is_(None)).all():
            if job.id not in assessed_ids:
                db.add(AssessmentDimension(opportunity_id=job.id,opportunity_fit=float(job.score or 0),
                    evidence_fit="gap",eligibility=job.eligibility if job.eligibility in {"likely","verify","restricted","ineligible"} else "verify",
                    application_readiness="needs_work",assessment_confidence="low",
                    explanation_json='{"basis":"Backfilled v14 baseline. Requirement mapping has not yet been run for this opportunity."}'))
        db.commit()
        # Backfill applications with a stable baseline snapshot. Existing legacy
        # applications cannot be reconstructed to the exact historical profile state.
        backfilled=0
        for app in db.query(Application).all():
            if app.profile_snapshot_hash: continue
            job=db.get(Job,app.job_id)
            assessment_row=db.query(AssessmentDimension).filter_by(opportunity_id=job.id).order_by(AssessmentDimension.assessed_at.desc()).first() if job else None
            if assessment_row:
                import json
                assessment={"opportunity_fit":assessment_row.opportunity_fit,"evidence_fit":assessment_row.evidence_fit,
                  "eligibility":assessment_row.eligibility,"application_readiness":assessment_row.application_readiness,
                  "assessment_confidence":assessment_row.assessment_confidence,"explanation":json.loads(assessment_row.explanation_json or "{}")}
            else: assessment={}
            mapping=live_mapping_payload(db,job.id) if job else []
            build_application_snapshot(db,app,assessment,mapping); backfilled+=1
        # Preserve only explicitly advertised compensation signals.
        comp_count=0
        for app in db.query(Application).all():
            if db.query(CompensationSignal).filter_by(application_id=app.id).first(): continue
            job=db.get(Job,app.job_id)
            signal=extract_advertised_compensation(job.description if job else "")
            if signal.get("status")=="advertised":
                db.add(CompensationSignal(application_id=app.id,advertised_min=signal.get("minimum"),
                    advertised_max=signal.get("maximum"),currency=signal.get("currency") or "",
                    payment_frequency=signal.get("period") or "unspecified",source=signal.get("source") or ""))
                comp_count+=1
        db.commit()
        print("Migration v13.6.0 → v14.0.0 complete")
        print(f"  Backup: {backup if backup else 'No existing SQLite database found'}")
        print(f"  Profile records: {db.query(ProfileRecord).count()}")
        print(f"  Published versions: {db.query(ProfileVersion).filter_by(status='published').count()} + archived {db.query(ProfileVersion).filter_by(status='archived').count()}")
        print(f"  Applications backfilled: {backfilled}")
        print(f"  Opportunities indexed: {dedup['indexed']} → {dedup['canonical']} canonical")
        print(f"  Duplicates merged: {dedup['duplicates_merged']}")
        print(f"  Verification statuses: {db.query(Job).filter(Job.canonical_id.is_(None)).count()}")
        print(f"  Stale opportunities: {stale}")
        print(f"  Shortlist requirement mapping rows: {mapped}")
        print(f"  Assessment dimensions: {db.query(AssessmentDimension).count()}")
        print(f"  Compensation signals preserved: {comp_count}")
        print("  NOTE: Legacy applications are anchored to the migration baseline, not a reconstructed historical profile.")
    finally: db.close()

if __name__=="__main__": main()
