#!/usr/bin/env python3
"""Idempotent SQLite migration and baseline capture for Opportunity Intelligence v15.

Run locally against a COPY first. In production, stop the service and run this once
against the mounted persistent-volume database before starting the v15 release.
"""
from __future__ import annotations
import json, os, sqlite3, sys
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import inspect, text

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.config import settings
from app.database import engine, Base, backend, SessionLocal
from app.models import (Job, Application, CompensationObservation, ApplicationCompensationSnapshot,
                        ApplicationOutcome, CompensationSignal)
from app.compensation import extract_advertised_compensation
from app.coherence import ensure_sqlite_immutability_triggers


def sqlite_path():
    if engine is None or not settings.database_url.startswith("sqlite"):
        raise RuntimeError("v15 migration utility requires DATABASE_BACKEND=sqlite and a SQLite DATABASE_URL")
    raw=engine.url.database
    if not raw or raw==":memory:":
        raise RuntimeError("Refusing to migrate an in-memory SQLite database")
    path=Path(raw)
    return path if path.is_absolute() else (Path.cwd()/path).resolve()


def backup(path: Path):
    directory=Path(os.getenv("OI_BACKUP_DIR","./backups")); directory.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target=directory/f"{path.stem}-pre-v15-{stamp}{path.suffix}"
    source=sqlite3.connect(str(path)); destination=sqlite3.connect(str(target))
    try: source.backup(destination)
    finally: destination.close(); source.close()
    # Verify the backup can be opened and has an application table.
    check=sqlite3.connect(f"file:{target}?mode=ro",uri=True)
    try:
        result=check.execute("PRAGMA integrity_check").fetchone()[0]
        if result!="ok": raise RuntimeError(f"Backup integrity check failed: {result}")
        check.execute("SELECT COUNT(*) FROM applications").fetchone()
    finally: check.close()
    return target


def ensure_columns():
    additions={
      "jobs":{"application_deadline":"TIMESTAMP"},
      "applications":{
        "current_outcome_state":"VARCHAR(30) DEFAULT 'no_outcome'",
        "outcome_confidence":"VARCHAR(20) DEFAULT 'no_outcome'",
        "commitments_count":"INTEGER DEFAULT 0",
        "last_commitment_due_at":"TIMESTAMP",
        "cv_variant_key":"VARCHAR(120) DEFAULT 'default'",
        "track_at_submission":"VARCHAR(100) DEFAULT ''",
        "source_at_submission":"VARCHAR(100) DEFAULT ''",
        "submission_context_source":"VARCHAR(30) DEFAULT 'migration_baseline'"
      },
      "compensation_observations":{"confidence":"VARCHAR(20) DEFAULT 'medium'"},
      "application_compensation_snapshots":{"confidence":"VARCHAR(20) DEFAULT 'medium'","capture_method":"VARCHAR(30) DEFAULT 'submission'"},
      "profile_evolution_deltas":{"assessment_confidence_before":"VARCHAR(20) DEFAULT 'low'","assessment_confidence_after":"VARCHAR(20) DEFAULT 'low'"},
      "profile_evolution_runs":{"published_version_label":"VARCHAR(40) DEFAULT ''","confidence_high":"INTEGER DEFAULT 0","confidence_medium":"INTEGER DEFAULT 0","confidence_low":"INTEGER DEFAULT 0"},
      "opportunity_dispositions":{"compensation_observation_id":"INTEGER"}
    }
    for table, columns in additions.items():
        existing={c["name"] for c in inspect(engine).get_columns(table)}
        for name,ddl in columns.items():
            if name not in existing:
                with engine.begin() as conn: conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def main():
    path=sqlite_path()
    if not path.exists(): raise RuntimeError(f"Database file does not exist: {path}")
    probe=sqlite3.connect(str(path))
    try:
        tables={r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        required_tables={"profile_records","profile_versions","evidence_items","assessment_dimensions","opportunity_verification"}
        missing_tables=required_tables-tables
        if missing_tables: raise RuntimeError("v14 prerequisite is not complete. Missing tables: "+", ".join(sorted(missing_tables)))
        required_jobs={"verification_status","canonical_id","source_references_json","last_seen_at"}
        required_apps={"profile_snapshot_hash","profile_version_map","assessment_snapshot_json","evidence_mapping_snapshot_json"}
        job_columns={r[1] for r in probe.execute("PRAGMA table_info(jobs)").fetchall()}
        app_columns={r[1] for r in probe.execute("PRAGMA table_info(applications)").fetchall()}
        if required_jobs-job_columns or required_apps-app_columns:
            raise RuntimeError("v14 prerequisite is not complete. Run and validate the v14 migration before v15.")
    finally: probe.close()
    backup_path=backup(path)
    Base.metadata.create_all(bind=engine)
    ensure_columns()
    ensure_sqlite_immutability_triggers(engine)
    db=SessionLocal()
    try:
        jobs=db.query(Job).filter(Job.canonical_id.is_(None)).all()
        created_observations=0
        for job in jobs:
            observation=db.query(CompensationObservation).filter_by(opportunity_id=job.id).order_by(CompensationObservation.recorded_at.asc()).first()
            if observation is None:
                app_for_job=db.query(Application).filter_by(job_id=job.id).first()
                legacy_signal=db.query(CompensationSignal).filter_by(application_id=app_for_job.id).first() if app_for_job else None
                signal=extract_advertised_compensation(job.description or "")
                observation=CompensationObservation(opportunity_id=job.id,
                    advertised_min=legacy_signal.advertised_min if legacy_signal else signal.get("minimum"),
                    advertised_max=legacy_signal.advertised_max if legacy_signal else signal.get("maximum"),
                    currency=(legacy_signal.currency if legacy_signal else signal.get("currency")) or "",
                    payment_frequency=(legacy_signal.payment_frequency if legacy_signal else signal.get("period")) or "unspecified",
                    confidence="medium" if legacy_signal else "high" if signal.get("minimum") is not None and signal.get("maximum") is not None and signal.get("currency") and signal.get("period")!="unspecified" else "medium" if signal.get("minimum") is not None or signal.get("maximum") is not None else "low",
                    source_reference=(legacy_signal.source if legacy_signal else job.canonical_url or job.url),recorded_by="v15_migration_baseline")
                db.add(observation); db.flush(); created_observations+=1
        db.commit()
        applications=db.query(Application).all(); snapshots_created=0; context_backfilled=0
        for application in applications:
            job=db.get(Job,application.job_id)
            if not job: continue
            if application.status=="submitted":
                if application.current_outcome_state in (None,"","no_outcome"):
                    application.current_outcome_state="submitted"
                if not application.outcome_confidence: application.outcome_confidence="no_outcome"
                if not application.track_at_submission:
                    application.track_at_submission=job.track or ""; context_backfilled+=1
                if not application.source_at_submission:
                    application.source_at_submission=job.source or ""; context_backfilled+=1
                application.submission_context_source="migration_baseline"
                if not db.query(ApplicationCompensationSnapshot).filter_by(application_id=application.id).first():
                    observation=db.query(CompensationObservation).filter_by(opportunity_id=job.id).order_by(CompensationObservation.recorded_at.asc()).first()
                    if observation:
                        db.add(ApplicationCompensationSnapshot(application_id=application.id,observation_id=observation.id,
                            advertised_min=observation.advertised_min,advertised_max=observation.advertised_max,
                            currency=observation.currency,payment_frequency=observation.payment_frequency,confidence=observation.confidence,
                            source_reference=observation.source_reference,capture_method="migration_baseline"))
                        snapshots_created+=1
            elif not application.current_outcome_state:
                application.current_outcome_state="no_outcome"
        db.commit()
        report={"version":"15.0.0","database":str(path),"backup":str(backup_path),"canonical_opportunities":len(jobs),
            "compensation_observations_created":created_observations,"applications":len(applications),
            "application_compensation_snapshots_created":snapshots_created,"submission_context_fields_backfilled":context_backfilled,
            "outcomes_imported":db.query(ApplicationOutcome).count(),
            "note":"v14 historical outcomes and true submission-time compensation/context cannot be reconstructed. Baseline snapshots are labelled migration_baseline; no outcomes are inferred."}
        print(json.dumps(report,indent=2))
    finally: db.close()

if __name__=="__main__": main()
