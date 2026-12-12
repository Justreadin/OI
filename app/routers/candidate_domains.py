
"""UID-scoped candidate-domain APIs for Vardinal."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.firebase import Principal
from app.models.application import RevisionPayload
from app.models.shared import RecordPayload, UpdatePayload
from app.routers.auth import get_active_principal, get_db
from app.services.persistence.firestore_candidate_domains import (
    CandidateDomainStore,
)


router = APIRouter(
    prefix="/api/candidate",
    tags=["Candidate domains"],
)


ALLOWED = {
    "saved_opportunities",
    "assessments",
    "applications",
    "commitments",
    "compensation_observations",
    "outcomes",
    "dispositions",
    "analytics",
    "profile_evolution",
}


def store(user, db):
    return CandidateDomainStore(db, user.uid)


@router.get("/{domain}")
def list_domain(
    domain: str,
    limit: int = Query(50, ge=1, le=100),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    if domain not in ALLOWED:
        raise HTTPException(404, "Domain not found")

    return {"records": store(user, db).list(domain, limit)}


@router.post("/{domain}")
def create_domain(
    domain: str,
    payload: RecordPayload,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    if domain not in ALLOWED:
        raise HTTPException(404, "Domain not found")

    try:
        repo = store(user, db)

        if domain == "applications":
            result = repo.create_application(payload.data)
        else:
            result = repo.create(domain, payload.data)

        return result

    except Exception as exc:
        raise HTTPException(
            409,
            "Unable to create candidate record",
        ) from exc


@router.get("/{domain}/{record_id}")
def get_domain(
    domain: str,
    record_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    if domain not in ALLOWED:
        raise HTTPException(404, "Domain not found")

    result = store(user, db).get(domain, record_id)

    if not result:
        raise HTTPException(404, "Record not found")

    return result


@router.patch("/{domain}/{record_id}")
def update_domain(
    domain: str,
    record_id: str,
    payload: UpdatePayload,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    if domain not in ALLOWED:
        raise HTTPException(404, "Domain not found")

    try:
        result = store(user, db).update(
            domain,
            record_id,
            payload.changes,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    if not result:
        raise HTTPException(404, "Record not found")

    return result


@router.get("/{domain}/{record_id}/versions")
def list_versions(
    domain: str,
    record_id: str,
    limit: int = Query(50, ge=1, le=100),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    if domain not in {
        "assessments",
        "applications",
        "analytics",
        "profile_evolution",
    }:
        raise HTTPException(404, "Version history not supported")

    rows = store(user, db).versions(domain, record_id, limit)

    if rows is None:
        raise HTTPException(404, "Record not found")

    return {"versions": rows}


@router.post("/applications/{record_id}/revisions")
def append_application_revision(
    record_id: str,
    payload: RevisionPayload,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    result = store(user, db).append_application_revision(
        record_id,
        payload.content,
    )

    if not result:
        raise HTTPException(404, "Application not found")

    return result
