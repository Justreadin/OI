"""Application Studio, submission proof and evidence-grounded career advice.

Private state is scoped to Firebase UID. Immutable snapshots and events
are append-only. Advice is deterministic and evidence-grounded; it does
not claim causal effects.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.core.firebase import Principal
from app.models.application import (
    StageTransition,
    SubmissionAttempt,
    SubmissionEvent,
)
from app.models.evidence import AttachEvidence
from app.routers.auth import get_active_principal, get_db
from app.services.persistence.firestore_candidate_domains import (
    CandidateDomainStore,
)
from app.services.persistence.firestore_repositories import (
    FirestoreEvidenceAssetRepository,
)


router = APIRouter(tags=["studio", "proof", "career-advice"])

STAGES = ("review", "evidence", "draft", "approval", "ready")

TRANSITIONS = {
    "review": "evidence",
    "evidence": "draft",
    "draft": "approval",
    "approval": "ready",
}

CONFIRMATION = "CONFIRM SUBMISSION ATTEMPT"


def now():
    return datetime.now(timezone.utc)


def store(user, db):
    return CandidateDomainStore(db, user.uid)


def _app_or_404(repo, app_id):
    app = repo.get("applications", app_id)
    if not app:
        raise HTTPException(404, "Application not found")
    return app


def _event_ref(db, uid, app_id):
    return (
        db.collection("users")
        .document(uid)
        .collection("applications")
        .document(app_id)
        .collection("studio_events")
    )


@router.get("/api/applications/{application_id}/studio")
def studio_state(
    application_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = store(user, db)
    app = _app_or_404(repo, application_id)

    versions = repo.versions("applications", application_id, 100) or []
    revision = next(
        (
            version
            for version in versions
            if version.get("version_id") == app.get("current_revision_id")
        ),
        None,
    )

    events = [
        {"id": snapshot.id, **(snapshot.to_dict() or {})}
        for snapshot in (
            _event_ref(db, user.uid, application_id)
            .order_by("created_at")
            .limit(100)
            .stream()
        )
    ]

    stage = app.get("studio_stage", "review")

    return {
        "application": app,
        "revision": revision,
        "stage": stage,
        "stages": list(STAGES),
        "events": events,
        "approval_current": bool(
            app.get("approval_status") == "approved"
            and app.get("approved_revision_id") == app.get("current_revision_id")
            and revision
            and app.get("approved_revision_hash") == revision.get("payload_sha256")
        ),
    }


@router.post("/api/applications/{application_id}/studio/evidence")
def attach_application_evidence(
    application_id: str,
    payload: AttachEvidence,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = store(user, db)
    app = _app_or_404(repo, application_id)

    if app.get("studio_stage", "review") != "evidence":
        raise HTTPException(
            409,
            "Move the application to the Evidence stage before attaching evidence",
        )

    assets = FirestoreEvidenceAssetRepository(db, user.uid)
    asset = assets.get_asset(payload.asset_id)
    version = assets.get_version(payload.asset_id, payload.version_id)

    if (
        not asset
        or asset.get("owner_uid") != user.uid
        or asset.get("status") != "active"
        or not version
        or version.get("owner_uid") != user.uid
    ):
        raise HTTPException(
            404,
            "Active evidence asset version not found in this workspace",
        )

    versions = repo.versions("applications", application_id, 100) or []
    current = next(
        (
            version
            for version in versions
            if version.get("version_id") == app.get("current_revision_id")
        ),
        None,
    )

    if not current:
        raise HTTPException(409, "Current application revision is missing")

    body = dict(current.get("payload") or {})
    refs = list(body.get("evidence_asset_refs") or [])

    ref = {
        "asset_id": payload.asset_id,
        "version_id": payload.version_id,
        "sha256": version.get("sha256"),
        "filename": version.get("original_filename"),
        "category": asset.get("category"),
    }

    if not any(
        item.get("asset_id") == payload.asset_id
        and item.get("version_id") == payload.version_id
        for item in refs
    ):
        refs.append(ref)

    body["evidence_asset_refs"] = refs

    try:
        revision = repo.append_application_revision(
            application_id,
            body,
            expected_revision_id=app.get("current_revision_id"),
        )
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc

    return {
        "revision_id": revision.get("version_id"),
        "evidence_asset_refs": refs,
        "approval_invalidated": True,
    }


@router.post("/api/applications/{application_id}/studio/transition")
def transition_studio(
    application_id: str,
    payload: StageTransition,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = store(user, db)
    app = _app_or_404(repo, application_id)
    current = app.get("studio_stage", "review")

    if payload.target_stage == current:
        return {"stage": current, "unchanged": True}

    if TRANSITIONS.get(current) != payload.target_stage:
        raise HTTPException(
            409,
            f"Invalid Studio transition: {current} -> {payload.target_stage}",
        )

    if payload.target_stage == "draft":
        versions = repo.versions("applications", application_id, 100) or []
        current_revision = next(
            (
                version
                for version in versions
                if version.get("version_id") == app.get("current_revision_id")
            ),
            None,
        )

        refs = (
            (current_revision or {}).get("payload") or {}
        ).get("evidence_asset_refs", [])

        if not refs and not payload.acknowledge_warnings:
            raise HTTPException(
                409,
                "No evidence is attached. Acknowledge the evidence gap to continue.",
            )

    if payload.target_stage == "approval":
        if not app.get("current_revision_id"):
            raise HTTPException(409, "An application revision is required")

    if payload.target_stage == "ready":
        versions = repo.versions("applications", application_id, 100) or []
        revision = next(
            (
                version
                for version in versions
                if version.get("version_id") == app.get("current_revision_id")
            ),
            None,
        )

        if (
            not revision
            or app.get("approval_status") != "approved"
            or app.get("approved_revision_id") != app.get("current_revision_id")
            or app.get("approved_revision_hash") != revision.get("payload_sha256")
        ):
            raise HTTPException(
                409,
                "The current application revision must be approved before it can be marked ready",
            )

    try:
        result = repo.transition_application_atomic(
            application_id,
            payload.target_stage,
            current,
            payload.note,
            payload.acknowledge_warnings,
        )
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc

    if not result:
        raise HTTPException(404, "Application not found")

    return {
        "stage": payload.target_stage,
        "application": repo.get("applications", application_id),
        "studio_version": result["studio_version"],
    }


@router.post("/api/applications/{application_id}/submission-attempts")
def create_submission_attempt(
    application_id: str,
    payload: SubmissionAttempt,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    if payload.confirmation != CONFIRMATION:
        raise HTTPException(400, "Exact confirmation phrase is required")

    repo = store(user, db)
    app = _app_or_404(repo, application_id)

    ref = (
        db.collection("users")
        .document(user.uid)
        .collection("applications")
        .document(application_id)
        .collection("submission_attempts")
        .document()
    )

    data = {
        "owner_uid": user.uid,
        "attempt_id": ref.id,
        "channel": payload.channel,
        "status": "attempted",
        "external_reference": payload.external_reference,
        "evidence_note": payload.evidence_note,
        "created_at": now(),
        "updated_at": now(),
        "sequence": 1,
    }

    event_ref = ref.collection("events").document("000001")

    head_ref = (
        db.collection("users")
        .document(user.uid)
        .collection("applications")
        .document(application_id)
    )

    def create_attempt(tx):
        head = head_ref.get(transaction=tx) if tx else head_ref.get()

        if (
            not head.exists
            or (head.to_dict() or {}).get("owner_uid") != user.uid
        ):
            raise LookupError("Application not found")

        head_data = head.to_dict() or {}
        revision_id = head_data.get("current_revision_id")

        revision_ref = head_ref.collection("versions").document(
            revision_id or "missing"
        )
        revision = (
            revision_ref.get(transaction=tx)
            if tx
            else revision_ref.get()
        )

        revision_data = (
            revision.to_dict() or {}
            if revision.exists
            else {}
        )

        if (
            not revision.exists
            or head_data.get("studio_stage") != "ready"
            or head_data.get("approval_status") != "approved"
            or head_data.get("approved_revision_id") != revision_id
            or head_data.get("approved_revision_hash")
            != revision_data.get("payload_sha256")
        ):
            raise ValueError(
                "Submission requires the exact current revision to be approved and marked ready"
            )

        data.update(
            {
                "revision_id": revision_id,
                "revision_hash": revision_data.get("payload_sha256"),
                "status_provenance": "candidate_assertion",
            }
        )

        event = {
            "owner_uid": user.uid,
            "sequence": 1,
            "previous_status": None,
            "new_status": "attempted",
            "note": payload.evidence_note,
            "evidence_reference": payload.external_reference,
            "provenance": "candidate_assertion",
            "asserted_by_uid": user.uid,
            "created_at": data["created_at"],
        }

        if tx:
            tx.create(ref, data)
            tx.create(event_ref, event)
        else:
            ref.create(data)
            event_ref.create(event)

    try:
        repo._run_transaction(create_attempt)
    except LookupError:
        raise HTTPException(404, "Application not found")
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    return data


ALLOWED_PROOF_TRANSITIONS = {
    "attempted": {
        "submitted",
        "submission_pending_verification",
        "failed",
        "withdrawn",
    },
    "submission_pending_verification": {
        "submitted",
        "failed",
        "withdrawn",
    },
    "submitted": {"withdrawn"},
    "failed": set(),
    "receipt_confirmed": set(),
    "withdrawn": set(),
}


@router.post(
    "/api/applications/{application_id}/submission-attempts/{attempt_id}/events"
)
def append_submission_event(
    application_id: str,
    attempt_id: str,
    payload: SubmissionEvent,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    ref = (
        db.collection("users")
        .document(user.uid)
        .collection("applications")
        .document(application_id)
        .collection("submission_attempts")
        .document(attempt_id)
    )

    repo = store(user, db)
    stamp = now()

    def append_event(tx):
        snapshot = ref.get(transaction=tx) if tx else ref.get()

        if (
            not snapshot.exists
            or (snapshot.to_dict() or {}).get("owner_uid") != user.uid
        ):
            return None

        data = snapshot.to_dict() or {}
        current = data.get("status")

        if payload.new_status not in ALLOWED_PROOF_TRANSITIONS.get(
            current, set()
        ):
            raise ValueError(
                f"Invalid proof transition: {current} -> {payload.new_status}"
            )

        sequence = int(data.get("sequence", 0)) + 1

        event = {
            "owner_uid": user.uid,
            "sequence": sequence,
            "previous_status": current,
            "new_status": payload.new_status,
            "evidence_reference": payload.evidence_reference,
            "note": payload.note,
            "provenance": "candidate_assertion",
            "asserted_by_uid": user.uid,
            "created_at": stamp,
        }

        event_ref = ref.collection("events").document(
            f"{sequence:06d}"
        )

        changes = {
            "status": payload.new_status,
            "sequence": sequence,
            "updated_at": stamp,
            "last_evidence_reference": payload.evidence_reference,
            "status_provenance": "candidate_assertion",
        }

        if tx:
            tx.create(event_ref, event)
            tx.update(ref, changes)
        else:
            event_ref.create(event)
            ref.update(changes)

        return event

    try:
        event = repo._run_transaction(append_event)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    if not event:
        raise HTTPException(404, "Submission attempt not found")

    return {
        "attempt_id": attempt_id,
        "status": event["new_status"],
        "sequence": event["sequence"],
    }


def record_verified_receipt(
    db,
    uid: str,
    application_id: str,
    attempt_id: str,
    *,
    evidence_id: str,
    verifier: str,
    verified_at=None,
):
    """Trusted server-side receipt confirmation. Never expose directly to candidate clients.

    evidence_id must identify an immutable, provider-verified acknowledgement record
    written by a trusted integration adapter (not a user-supplied URL or note).
    """
    if not evidence_id or not verifier or verifier == "candidate":
        raise ValueError(
            "Trusted verifier and immutable evidence ID are required"
        )

    repo = CandidateDomainStore(db, uid)

    attempt_ref = (
        db.collection("users")
        .document(uid)
        .collection("applications")
        .document(application_id)
        .collection("submission_attempts")
        .document(attempt_id)
    )

    evidence_ref = (
        db.collection("users")
        .document(uid)
        .collection("verified_receipts")
        .document(evidence_id)
    )

    stamp = verified_at or now()
    event_ref = attempt_ref.collection("events").document()

    def op(tx):
        attempt = attempt_ref.get(transaction=tx)
        evidence = evidence_ref.get(transaction=tx)

        if not attempt.exists or not evidence.exists:
            raise ValueError(
                "Submission attempt or verified receipt evidence not found"
            )

        attempt_data = attempt.to_dict() or {}
        evidence_data = evidence.to_dict() or {}

        if (
            attempt_data.get("owner_uid") != uid
            or evidence_data.get("owner_uid") != uid
            or evidence_data.get("verification_status") != "verified"
            or evidence_data.get("source_type")
            not in {"employer_email", "employer_portal", "trusted_api"}
        ):
            raise ValueError(
                "Receipt evidence is not independently verified"
            )

        if attempt_data.get("status") not in {
            "submitted",
            "submission_pending_verification",
        }:
            raise ValueError(
                "Attempt is not eligible for receipt confirmation"
            )

        sequence = int(attempt_data.get("sequence", 0)) + 1

        event = {
            "owner_uid": uid,
            "sequence": sequence,
            "previous_status": attempt_data.get("status"),
            "new_status": "receipt_confirmed",
            "evidence_id": evidence_id,
            "provenance": "trusted_verification",
            "verified_by": verifier,
            "created_at": stamp,
        }

        tx.create(event_ref, event)

        tx.update(
            attempt_ref,
            {
                "status": "receipt_confirmed",
                "status_provenance": "trusted_verification",
                "verified_receipt_id": evidence_id,
                "sequence": sequence,
                "updated_at": stamp,
            },
        )

        return event

    return repo._run_transaction(op)


@router.get("/api/applications/{application_id}/submission-attempts")
def list_submission_attempts(
    application_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    _app_or_404(store(user, db), application_id)

    collection = (
        db.collection("users")
        .document(user.uid)
        .collection("applications")
        .document(application_id)
        .collection("submission_attempts")
    )

    rows = []

    for snapshot in (
        collection.order_by("created_at", direction="DESCENDING")
        .limit(50)
        .stream()
    ):
        row = {
            "id": snapshot.id,
            **(snapshot.to_dict() or {}),
        }

        row["events"] = [
            {"id": event.id, **(event.to_dict() or {})}
            for event in (
                snapshot.reference.collection("events")
                .order_by("sequence")
                .limit(100)
                .stream()
            )
        ]

        rows.append(row)

    return {"attempts": rows}


@router.get("/api/advice")
def career_advice(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = store(user, db)

    apps = repo.list("applications", 100)
    assessments = repo.list("assessments", 100)
    saved = repo.list("saved_opportunities", 100)
    commitments = repo.list("commitments", 100)
    outcomes = repo.list("outcomes", 100)

    # The advice engine only emits observations grounded in stored records.
    recommendations = []

    if not assessments and saved:
        recommendations.append(
            {
                "id": "assess-saved-opportunities",
                "priority": "high",
                "title": "Turn saved opportunities into explicit decisions",
                "reason": (
                    "You have saved opportunities but no assessment snapshots "
                    "in this workspace. That leaves fit, eligibility uncertainty "
                    "and application effort without a durable decision record."
                ),
                "next_action": (
                    "Choose the strongest saved opportunity and complete an "
                    "assessment. Record the role requirements, evidence you can "
                    "show, unresolved eligibility questions and the reason to "
                    "proceed or pass."
                ),
                "evidence_refs": [
                    {
                        "domain": "saved_opportunities",
                        "count": len(saved),
                    }
                ],
                "confidence": "high",
                "limitation": (
                    "This reflects recorded workspace activity, not every "
                    "assessment you may have completed elsewhere."
                ),
            }
        )

    if apps and not outcomes:
        recommendations.append(
            {
                "id": "record-outcomes",
                "priority": "medium",
                "title": "Close the loop on application outcomes",
                "reason": (
                    "Applications are recorded, but no employer outcome records "
                    "are present. Without outcome records, Vardinal cannot build "
                    "a reliable history of response times, progression or "
                    "channel-level outcomes."
                ),
                "next_action": (
                    "Review your application list and add an outcome only where "
                    "you have direct evidence: acknowledgement, interview, "
                    "rejection, offer, withdrawal or still awaiting a response."
                ),
                "evidence_refs": [
                    {
                        "domain": "applications",
                        "count": len(apps),
                    },
                    {
                        "domain": "outcomes",
                        "count": 0,
                    },
                ],
                "confidence": "high",
                "limitation": (
                    "Absence of a record does not establish that an employer "
                    "has not responded."
                ),
            }
        )

    if commitments:
        overdue = []

        for item in commitments:
            due = item.get("due_at")

            if due:
                try:
                    due_datetime = datetime.fromisoformat(
                        str(due).replace("Z", "+00:00")
                    )

                    if due_datetime.tzinfo is None:
                        due_datetime = due_datetime.replace(
                            tzinfo=timezone.utc
                        )

                    if (
                        due_datetime < now()
                        and item.get("status", "open")
                        not in {"completed", "cancelled"}
                    ):
                        overdue.append(item)

                except Exception:
                    pass

        if overdue:
            recommendations.append(
                {
                    "id": "review-overdue-commitments",
                    "priority": "high",
                    "title": "Reconcile overdue career commitments",
                    "reason": (
                        f"{len(overdue)} recorded commitment(s) have due dates "
                        "in the past and are not marked completed or cancelled."
                    ),
                    "next_action": (
                        "Review each item. Mark completed work, update a "
                        "realistic due date, or cancel commitments that are no "
                        "longer relevant. Keep the note factual so your "
                        "timeline remains useful."
                    ),
                    "evidence_refs": [
                        {
                            "domain": "commitments",
                            "record_ids": [
                                item.get("id") for item in overdue
                            ],
                        }
                    ],
                    "confidence": "high",
                    "limitation": (
                        "Check whether the dates and completion states are current."
                    ),
                }
            )

    if outcomes and len(apps) < 5:
        recommendations.append(
            {
                "id": "interpret-early-outcomes-cautiously",
                "priority": "low",
                "title": "Treat early outcomes as signals, not patterns",
                "reason": (
                    f"The workspace contains {len(outcomes)} recorded outcome(s) "
                    f"across {len(apps)} application(s). This is useful history, "
                    "but too small a sample to infer a reliable application strategy."
                ),
                "next_action": (
                    "Keep recording outcomes with their dates and evidence. "
                    "Note role family, seniority, source and application channel "
                    "so a later comparison uses genuinely comparable cases."
                ),
                "evidence_refs": [
                    {
                        "domain": "applications",
                        "count": len(apps),
                    },
                    {
                        "domain": "outcomes",
                        "count": len(outcomes),
                    },
                ],
                "confidence": "high",
                "limitation": (
                    "These are candidate-recorded observations unless separately "
                    "verified. A small, selected sample cannot establish causation "
                    "or general hiring probabilities."
                ),
            }
        )

    if len(apps) >= 5 and outcomes:
        recommendations.append(
            {
                "id": "compare-outcomes-carefully",
                "priority": "low",
                "title": "Look for patterns in your application history",
                "reason": (
                    "The workspace contains multiple application and outcome "
                    "records. A descriptive review may reveal differences in "
                    "progression by role family, seniority or application channel "
                    "that are worth investigating."
                ),
                "next_action": (
                    "Compare outcomes by role family and channel, but treat the "
                    "result as a hypothesis. Check whether the records are "
                    "complete and whether the roles were comparable before "
                    "changing your strategy."
                ),
                "evidence_refs": [
                    {
                        "domain": "applications",
                        "count": len(apps),
                    },
                    {
                        "domain": "outcomes",
                        "count": len(outcomes),
                    },
                ],
                "confidence": "medium",
                "limitation": (
                    "These records do not establish causation; small samples, "
                    "selection effects and missing outcomes can distort comparisons."
                ),
            }
        )

    if not recommendations:
        recommendations.append(
            {
                "id": "build-evidence-base",
                "priority": "low",
                "title": "Build a decision history before optimising strategy",
                "reason": (
                    "There is not yet enough recorded activity to make a specific "
                    "career recommendation. A useful intelligence system needs "
                    "a traceable sequence from opportunity discovery through "
                    "assessment, application and observed outcome."
                ),
                "next_action": (
                    "For your next opportunity, save it, assess the evidence and "
                    "eligibility, record your decision, and later capture the "
                    "employer response. This creates a useful learning loop "
                    "without pretending the first few outcomes are statistically "
                    "conclusive."
                ),
                "evidence_refs": [
                    {
                        "domain": "applications",
                        "count": len(apps),
                    },
                    {
                        "domain": "assessments",
                        "count": len(assessments),
                    },
                    {
                        "domain": "saved_opportunities",
                        "count": len(saved),
                    },
                ],
                "confidence": "high",
                "limitation": (
                    "This is a data-completeness recommendation, not a judgement "
                    "about your capability."
                ),
            }
        )

    return {
        "generated_at": now().isoformat(),
        "method": "deterministic_record_grounded_v2",
        "recommendations": recommendations,
        "summary": {
            "applications": len(apps),
            "assessments": len(assessments),
            "saved_opportunities": len(saved),
            "outcomes": len(outcomes),
            "commitments": len(commitments),
        },
        "principles": [
            "Documented evidence is not the same as actual capability.",
            "Correlation is not causation.",
            "Every recommendation includes its supporting records and limitations.",
        ],
    }


@router.get("/api/validation/workspace")
def validate_workspace(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = store(user, db)

    apps = repo.list("applications", 100)
    assessments = repo.list("assessments", 100)

    checks = []
    issues = []

    for app in apps:
        versions = repo.versions("applications", app["id"], 100) or []

        current = next(
            (
                version
                for version in versions
                if version.get("version_id") == app.get("current_revision_id")
            ),
            None,
        )

        ok = bool(current)

        checks.append(
            {
                "check": "application_current_revision",
                "record_id": app["id"],
                "passed": ok,
            }
        )

        if not ok:
            issues.append(
                {
                    "severity": "high",
                    "record_id": app["id"],
                    "issue": "missing_current_revision",
                }
            )

        if app.get("approval_status") == "approved":
            valid = bool(
                current
                and app.get("approved_revision_id")
                == app.get("current_revision_id")
                and app.get("approved_revision_hash")
                == current.get("payload_sha256")
            )

            checks.append(
                {
                    "check": "approval_revision_binding",
                    "record_id": app["id"],
                    "passed": valid,
                }
            )

            if not valid:
                issues.append(
                    {
                        "severity": "critical",
                        "record_id": app["id"],
                        "issue": "stale_or_invalid_approval",
                    }
                )

        attempts = (
            db.collection("users")
            .document(user.uid)
            .collection("applications")
            .document(app["id"])
            .collection("submission_attempts")
            .stream()
        )

        for attempt in attempts:
            row = attempt.to_dict() or {}

            events = list(
                attempt.reference.collection("events")
                .order_by("sequence")
                .stream()
            )

            sequences = [
                (event.to_dict() or {}).get("sequence")
                for event in events
            ]

            valid = (
                sequences == list(range(1, len(sequences) + 1))
                and (not sequences or sequences[-1] == row.get("sequence"))
            )

            checks.append(
                {
                    "check": "submission_event_sequence",
                    "record_id": attempt.id,
                    "passed": valid,
                }
            )

            if not valid:
                issues.append(
                    {
                        "severity": "high",
                        "record_id": attempt.id,
                        "issue": "submission_event_sequence_gap",
                    }
                )

    return {
        "generated_at": now().isoformat(),
        "status": "PASS" if not issues else "ISSUES_FOUND",
        "checks": checks,
        "issues": issues,
        "counts": {
            "applications": len(apps),
            "assessments": len(assessments),
            "checks": len(checks),
            "issues": len(issues),
        },
        "scope": (
            "Workspace record integrity only; does not replace Firebase rules, "
            "provider integration, backup or security audits."
        ),
    }