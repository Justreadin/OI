
"""Firestore-native candidate profile and evidence asset APIs."""

from __future__ import annotations

import hashlib
import mimetypes
import os
import uuid

from datetime import datetime, timezone
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from fastapi.responses import RedirectResponse
from google.cloud import firestore

from app.core.config import settings
from app.core.firebase import Principal
from app.integrations.cloudinary_storage import CloudinaryStorage
from app.integrations.upload_security import (
    clamav_scan,
    validate_upload,
)
from app.models.profile import (
    ProfileCreate,
    ProfileDraft,
    PublishRequest,
)
from app.routers.auth import get_active_principal, get_db
from app.services.billing.service import BillingService, QuotaExceeded
from app.services.persistence.firestore_repositories import (
    FirestoreCandidateProfileRepository,
    FirestoreEvidenceAssetRepository,
)


router = APIRouter(
    prefix="/api/workspace",
    tags=["workspace"],
)


@router.get("/profile-records")
def list_profile_records(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    return {
        "records": FirestoreCandidateProfileRepository(
            db, user.uid
        ).list_records()
    }


@router.post("/profile-records")
def create_profile_record(
    payload: ProfileCreate,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    key = (payload.record_key or uuid.uuid4().hex)[:180]

    try:
        result = FirestoreCandidateProfileRepository(
            db, user.uid
        ).create(
            payload.record_type,
            payload.title,
            key,
            payload.content,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    return result


@router.put("/profile-records/{record_id}/draft")
def save_profile_draft(
    record_id: str,
    payload: ProfileDraft,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    try:
        return FirestoreCandidateProfileRepository(
            db, user.uid
        ).save_draft(
            record_id,
            payload.content,
            payload.title,
            payload.expected_draft_version_id,
        )
    except KeyError as exc:
        raise HTTPException(404, "Profile record not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/profile-records/{record_id}/publish")
def publish_profile_record(
    record_id: str,
    payload: PublishRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    try:
        return FirestoreCandidateProfileRepository(
            db, user.uid
        ).publish(
            record_id,
            payload.change_note,
            payload.expected_draft_version_id,
        )
    except KeyError as exc:
        raise HTTPException(404, "Profile record not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/evidence-assets")
def list_evidence(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = FirestoreEvidenceAssetRepository(db, user.uid)
    rows = repo.list_assets()

    return {
        "assets": [
            {key: value for key, value in row.items() if key != "owner_uid"}
            for row in rows
        ]
    }


@router.post("/evidence-assets")
async def upload_evidence(
    file: UploadFile = File(...),
    category: str = Form("supporting"),
    title: str | None = Form(None),
    cv_track: str = Form(""),
    cv_variant_key: str = Form(""),
    cv_variant_label: str = Form(""),
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    allowed = {
        "cv",
        "resume",
        "cover_letter",
        "portfolio",
        "transcript",
        "writing_sample",
        "certificate",
        "reference",
        "supporting",
    }

    if category not in allowed:
        raise HTTPException(400, "Unsupported evidence category")

    filename = Path(file.filename or "upload").name
    data = await file.read(20 * 1024 * 1024 + 1)

    if not data or len(data) > 20 * 1024 * 1024:
        raise HTTPException(
            413,
            "File must be between 1 byte and 20 MB",
        )

    mime = (
        file.content_type
        or mimetypes.guess_type(filename)[0]
        or "application/octet-stream"
    )

    try:
        mime = validate_upload(data, filename, mime)
        scan_host = os.getenv("CLAMAV_HOST", "").strip()

        if settings.app_env.lower() == "production" and not scan_host:
            raise RuntimeError(
                "CLAMAV_HOST must be configured before production "
                "evidence uploads are enabled"
            )

        scan_result = (
            clamav_scan(
                data,
                scan_host,
                int(os.getenv("CLAMAV_PORT", "3310")),
            )
            if scan_host
            else {"status": "not_scanned", "engine": None}
        )

    except ValueError as exc:
        raise HTTPException(415, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            503,
            "Evidence scanning is unavailable; upload was not accepted",
        ) from exc

    # The repository reuses an existing active CV asset when the same
    # cv_variant_key is supplied. Only genuinely new assets consume an
    # evidence-file slot; only genuinely new CV variants consume a CV slot.
    normalized_category = "cv" if category in {"cv", "resume"} else category
    existing_cv_variant = False

    if normalized_category == "cv" and cv_variant_key:
        existing_cv_assets = (
            db.collection("users")
            .document(user.uid)
            .collection("evidence_assets")
            .where("category", "==", "cv")
            .where("cv_variant_key", "==", cv_variant_key)
            .where("status", "==", "active")
            .limit(1)
            .stream()
        )
        existing_cv_variant = next(existing_cv_assets, None) is not None

    if not existing_cv_variant:
        billing = BillingService(db)

        try:
            billing.check_capacity(user.uid, "evidence_files")

            if normalized_category == "cv":
                billing.check_capacity(user.uid, "cv_variants")

        except QuotaExceeded as exc:
            raise HTTPException(402, detail=exc.detail()) from exc

    digest = hashlib.sha256(data).hexdigest()
    asset_id = uuid.uuid4().hex

    cloud = CloudinaryStorage(
        settings.cloudinary_cloud_name,
        settings.cloudinary_api_key,
        settings.cloudinary_api_secret,
    )

    ext = Path(filename).suffix.lower()
    key = (
        f"vardinal/users/{user.uid}/evidence/{asset_id}/"
        f"v1-{digest[:16]}{ext}"
    )

    operation_id = uuid.uuid4().hex

    op_ref = (
        db.collection("users")
        .document(user.uid)
        .collection("asset_upload_operations")
        .document(operation_id)
    )

    op_data = {
        "owner_uid": user.uid,
        "asset_id": asset_id,
        "storage_key": key,
        "sha256": digest,
        "filename": filename,
        "mime_type": mime,
        "size_bytes": len(data),
        "status": "upload_pending",
        "scan_status": scan_result["status"],
        "scan_engine": scan_result.get("engine"),
        "created_at": datetime.now(timezone.utc),
    }

    user_ref = db.collection("users").document(user.uid)
    tx = db.transaction()

    @firestore.transactional
    def reserve_upload(transaction):
        account = user_ref.get(transaction=transaction)

        if (
            not account.exists
            or (account.to_dict() or {}).get("account_status")
            in {"DELETION_PENDING", "DELETED"}
            or (account.to_dict() or {}).get("deletion_lock")
        ):
            raise PermissionError("Account deletion is in progress")

        transaction.create(op_ref, op_data)

    try:
        reserve_upload(tx)
    except PermissionError as exc:
        raise HTTPException(
            423,
            "Account deletion is in progress; "
            "new evidence uploads are disabled",
        ) from exc

    try:
        stored = cloud.put(
            data,
            key,
            resource_type="raw",
            content_type=mime,
        )
    except Exception as exc:
        op_ref.set(
            {
                "status": "cloudinary_failed",
                "error": str(exc)[:1000],
            },
            merge=True,
        )
        raise HTTPException(502, "Cloudinary upload failed") from exc

    op_ref.set(
        {
            "status": "cloudinary_uploaded",
            "cloudinary_public_id": stored.key,
        },
        merge=True,
    )

    try:
        result = FirestoreEvidenceAssetRepository(
            db, user.uid
        ).create_version(
            asset_id=asset_id,
            title=title or Path(filename).stem,
            category=normalized_category,
            filename=filename,
            mime_type=mime,
            stored=stored,
            cv_track=cv_track,
            cv_variant_key=cv_variant_key,
            cv_variant_label=cv_variant_label,
        )

        op_ref.set(
            {
                "status": "complete",
                "evidence_version_id": result.get("version_id"),
                "completed_at": datetime.now(timezone.utc),
            },
            merge=True,
        )

    except Exception as exc:
        # Leave Cloudinary binary and durable operation manifest
        # for reconciliation.
        op_ref.set(
            {
                "status": "metadata_failed",
                "error": str(exc)[:1000],
            },
            merge=True,
        )

        raise HTTPException(
            503,
            "File uploaded but metadata persistence failed; "
            "asset is pending reconciliation",
        ) from exc

    return {
        **result,
        "sha256": digest,
        "filename": filename,
        "mime_type": mime,
        "size_bytes": len(data),
        "operation_id": operation_id,
        "scan_status": scan_result["status"],
    }


@router.get("/evidence-assets/{asset_id}/versions")
def evidence_versions(
    asset_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = FirestoreEvidenceAssetRepository(db, user.uid)

    if not repo.get_asset(asset_id):
        raise HTTPException(404, "Evidence asset not found")

    return {"versions": repo.list_versions(asset_id)}


@router.post("/evidence-assets/{asset_id}/archive")
def archive_evidence(
    asset_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    archived = FirestoreEvidenceAssetRepository(
        db, user.uid
    ).archive(asset_id)

    if not archived:
        raise HTTPException(404, "Evidence asset not found")

    return {
        "archived": True,
        "asset_id": asset_id,
    }


@router.get(
    "/evidence-assets/{asset_id}/versions/{version_id}/download"
)
def download_evidence(
    asset_id: str,
    version_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = FirestoreEvidenceAssetRepository(db, user.uid)
    asset = repo.get_asset(asset_id)
    version = repo.get_version(asset_id, version_id)

    if (
        not asset
        or not version
        or version.get("owner_uid") != user.uid
    ):
        raise HTTPException(404, "Evidence file not found")

    cloud = CloudinaryStorage(
        settings.cloudinary_cloud_name,
        settings.cloudinary_api_key,
        settings.cloudinary_api_secret,
    )

    result = cloud.verify(
        version["storage_key"],
        version["sha256"],
        resource_type="raw",
    )

    if not result.get("ok"):
        raise HTTPException(
            409,
            "File integrity verification failed",
        )

    return RedirectResponse(
        cloud.signed_url(
            version["storage_key"],
            resource_type="raw",
        ),
        status_code=302,
    )


@router.get(
    "/evidence-assets/{asset_id}/versions/{version_id}/verify"
)
def verify_evidence(
    asset_id: str,
    version_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    repo = FirestoreEvidenceAssetRepository(db, user.uid)
    asset = repo.get_asset(asset_id)
    version = repo.get_version(asset_id, version_id)

    if (
        not asset
        or not version
        or version.get("owner_uid") != user.uid
    ):
        raise HTTPException(404, "Evidence file not found")

    cloud = CloudinaryStorage(
        settings.cloudinary_cloud_name,
        settings.cloudinary_api_key,
        settings.cloudinary_api_secret,
    )

    try:
        result = cloud.verify(
            version["storage_key"],
            version["sha256"],
            resource_type="raw",
        )
    except Exception as exc:
        raise HTTPException(
            502,
            "Unable to verify stored file",
        ) from exc

    return {
        "asset_id": asset_id,
        "version_id": version_id,
        **result,
    }
