"""Independent work-item API.

Work items are private to the authenticated candidate. They may be
created before an application exists and associated with an application
later.

This router records work-item intent and associations. It does not
execute opportunity inspection, browser automation, AI generation,
or email delivery.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.firebase import Principal
from app.models.work_item import (
    WorkItemAssociation,
    WorkItemCreate,
)
from app.routers.auth import get_active_principal, get_db
from app.services.persistence.firestore_candidate_domains import (
    CandidateDomainStore,
)


router = APIRouter(
    prefix="/api/work-items",
    tags=["work-items"],
)


SUPPORTED_KINDS = {
    "opportunity_inspection",
    "application_form_inspection",
    "screening_question",
    "correspondence",
    "application_preparation",
}


def _store(user: Principal, db) -> CandidateDomainStore:
    return CandidateDomainStore(db, user.uid)


def _validate_work_item(payload: WorkItemCreate) -> None:
    """Validate the minimum input required for each work-item type."""

    if payload.kind not in SUPPORTED_KINDS:
        raise HTTPException(422, "Unsupported work-item type")

    if payload.kind in {
        "opportunity_inspection",
        "application_form_inspection",
    } and not payload.source_url:
        raise HTTPException(
            422,
            "A source_url is required for this work-item type",
        )

    if payload.kind == "screening_question" and not payload.input_text.strip():
        raise HTTPException(
            422,
            "Question text is required for a screening-question work item",
        )

    if payload.kind == "correspondence":
        if not payload.input_text.strip() and not payload.context:
            raise HTTPException(
                422,
                "Provide message text or correspondence context",
            )

    if payload.kind == "application_preparation":
        if not payload.source_url and not payload.context:
            raise HTTPException(
                422,
                "Provide an opportunity URL or opportunity context",
            )


@router.post("", status_code=201)
def create_work_item(
    payload: WorkItemCreate,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Create an independent work item."""

    _validate_work_item(payload)

    repo = _store(user, db)

    record = {
        "schema_version": 1,
        "kind": payload.kind,
        "title": payload.title.strip(),
        "source_url": (
            str(payload.source_url)
            if payload.source_url is not None
            else None
        ),
        "input_text": payload.input_text,
        "context": payload.context,
        "execution_status": "not_started",
        "association": None,
        "recorded_at": datetime.now(timezone.utc),
    }

    created = repo.create("work_items", record)

    return {
        "work_item": created,
        "message": (
            "Work item recorded. Its capability has not been executed."
        ),
    }


@router.get("")
def list_work_items(
    limit: int = Query(default=50, ge=1, le=100),
    kind: str | None = Query(default=None),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """List the authenticated candidate's work items."""

    if kind is not None and kind not in SUPPORTED_KINDS:
        raise HTTPException(422, "Unsupported work-item type")

    rows = _store(user, db).list("work_items", limit)

    if kind is not None:
        rows = [
            row for row in rows
            if row.get("kind") == kind
        ]

    return {
        "items": rows,
        "count": len(rows),
    }


@router.get("/{work_item_id}")
def get_work_item(
    work_item_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Retrieve one candidate-owned work item."""

    record = _store(user, db).get("work_items", work_item_id)

    if not record:
        raise HTTPException(404, "Work item not found")

    return {"work_item": record}


@router.post("/{work_item_id}/associate")
def associate_work_item(
    work_item_id: str,
    payload: WorkItemAssociation,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Atomically associate a work item with one candidate-owned application."""

    from google.cloud import firestore

    repo = _store(user, db)

    work_ref = repo._col("work_items").document(work_item_id)
    application_ref = repo._col("applications").document(
        payload.application_id
    )

    transaction = db.transaction()

    @firestore.transactional
    def associate(tx):
        work_snapshot = work_ref.get(transaction=tx)
        application_snapshot = application_ref.get(transaction=tx)

        if not work_snapshot.exists:
            return "work_item_not_found", None

        if not application_snapshot.exists:
            return "application_not_found", None

        work_data = work_snapshot.to_dict() or {}
        application_data = application_snapshot.to_dict() or {}

        if work_data.get("owner_uid") != user.uid:
            return "work_item_not_found", None

        if application_data.get("owner_uid") != user.uid:
            return "application_not_found", None

        existing = work_data.get("association")

        if existing:
            if existing.get("application_id") == payload.application_id:
                return "already_associated", {
                    "id": work_snapshot.id,
                    **work_data,
                }

            return "conflict", None

        stamp = datetime.now(timezone.utc)

        association = {
            "application_id": payload.application_id,
            "associated_at": stamp,
        }

        tx.update(
            work_ref,
            {
                "association": association,
                "updated_at": stamp,
            },
        )

        return "associated", {
            "id": work_snapshot.id,
            **work_data,
            "association": association,
            "updated_at": stamp,
        }

    result, record = associate(transaction)

    if result == "work_item_not_found":
        raise HTTPException(404, "Work item not found")

    if result == "application_not_found":
        raise HTTPException(404, "Application not found")

    if result == "conflict":
        raise HTTPException(
            409,
            "This work item is already associated with another application",
        )

    return {
        "work_item": record,
        "associated": True,
        "already_associated": result == "already_associated",
    }