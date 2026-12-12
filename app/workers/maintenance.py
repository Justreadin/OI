
"""Maintenance jobs for Vardinal.

These functions are invoked by the standalone Firestore worker.
Nothing runs automatically at import time.
"""

from __future__ import annotations

import logging
import os
import shutil
import uuid

from datetime import datetime, timezone, timedelta

from firebase_admin import auth

from app.core.config import settings
from app.integrations.cloudinary_storage import CloudinaryStorage
from app.integrations.gmail_service import decrypt_token, revoke_token


log = logging.getLogger("vardinal.maintenance")


def reconcile_user_cloudinary_assets(user_ref, cloud, uid: str):
    """Delete every private Cloudinary object discoverable from user manifests.

    Upload operation intents are authoritative for in-flight or partial
    uploads. Their deterministic storage keys are written before upload.

    This function is safe to retry after a crash and raises on uncertain
    provider responses.
    """

    operations = user_ref.collection(
        "asset_upload_operations"
    ).stream()

    for op in operations:
        data = op.to_dict() or {}
        key = data.get("storage_key")

        if not key:
            if data.get("status") not in {
                "cancelled",
                "cloudinary_failed",
                "reconciled_deleted",
            }:
                raise RuntimeError(
                    f"Upload operation {op.id} has no storage_key; "
                    "deletion is paused for manual reconciliation"
                )
            continue

        if data.get("status") == "reconciled_deleted":
            continue

        if cloud.exists(key, resource_type="raw"):
            result = cloud.delete(key, resource_type="raw")

            if (
                isinstance(result, dict)
                and result.get("result") not in {"ok", "not found"}
            ):
                raise RuntimeError(
                    "Cloudinary did not confirm deletion for "
                    f"upload operation {op.id}"
                )

        op.reference.set(
            {
                "status": "reconciled_deleted",
                "reconciled_at": datetime.now(timezone.utc),
                "deletion_request_uid": uid,
            },
            merge=True,
        )

    for asset in user_ref.collection("evidence_assets").stream():
        for version in asset.reference.collection("versions").stream():
            data = version.to_dict() or {}
            key = data.get("storage_key")

            if key and cloud.exists(key, resource_type="raw"):
                result = cloud.delete(key, resource_type="raw")

                if (
                    isinstance(result, dict)
                    and result.get("result") not in {"ok", "not found"}
                ):
                    raise RuntimeError(
                        "Cloudinary did not confirm deletion for "
                        f"asset {asset.id} version {version.id}"
                    )

    unresolved = []

    for op in user_ref.collection("asset_upload_operations").stream():
        data = op.to_dict() or {}

        if data.get("status") not in {
            "reconciled_deleted",
            "cancelled",
            "cloudinary_failed",
        }:
            unresolved.append(op.id)

    if unresolved:
        raise RuntimeError(
            "Unreconciled Cloudinary upload operations remain: "
            + ", ".join(unresolved[:20])
        )


def process_account_deletion_requests(db, *, limit=20):
    """Delete user assets, Firestore workspace and Firebase Auth identity.

    A request remains durable and retryable until every required external
    operation has succeeded. Shared opportunity intelligence is never
    traversed or deleted.
    """

    cloud = CloudinaryStorage(
        settings.cloudinary_cloud_name,
        settings.cloudinary_api_key,
        settings.cloudinary_api_secret,
    )

    requests = (
        db.collection("account_deletion_requests")
        .where(
            "status",
            "in",
            ["pending", "processing", "failed"],
        )
        .limit(limit)
        .stream()
    )

    results = []

    for snap in requests:
        uid = snap.id
        ref = snap.reference
        started = datetime.now(timezone.utc)
        request_data = snap.to_dict() or {}

        if (
            request_data.get("next_retry_at")
            and request_data["next_retry_at"] > started
        ):
            continue

        attempts = int(request_data.get("attempt_count", 0)) + 1

        if attempts > 8:
            ref.set(
                {
                    "status": "dead_letter",
                    "attempt_count": attempts - 1,
                    "dead_lettered_at": started,
                },
                merge=True,
            )

            results.append({
                "uid": uid,
                "status": "dead_letter",
            })
            continue

        try:
            ref.set(
                {
                    "status": "processing",
                    "started_at": started,
                    "attempt_count": attempts,
                    "updated_at": started,
                },
                merge=True,
            )

            user_ref = db.collection("users").document(uid)

            user_ref.set(
                {
                    "account_status": "DELETION_PENDING",
                    "deletion_lock": True,
                    "updated_at": started,
                },
                merge=True,
            )

            # Revoke Google OAuth before deleting the encrypted credential.
            # If provider revocation fails, retain the encrypted token in
            # the durable revocation queue.
            gmail_ref = (
                user_ref
                .collection("integrations")
                .document("gmail")
            )

            gmail_snap = gmail_ref.get()
            pending_provider_revocation = False

            if gmail_snap.exists:
                gmail_data = gmail_snap.to_dict() or {}
                encrypted = gmail_data.get("encrypted_token")

                if (
                    encrypted
                    and gmail_data.get("provider_revocation") != "revoked"
                ):
                    try:
                        token = decrypt_token(encrypted)
                        revoke_token(token)

                        gmail_ref.set(
                            {
                                "provider_revocation": "revoked",
                                "provider_revoked_at": (
                                    datetime.now(timezone.utc)
                                ),
                                "encrypted_token": "",
                                "status": "disconnected",
                            },
                            merge=True,
                        )

                    except Exception as revoke_error:
                        queue_ref = (
                            db.collection("gmail_revocation_requests")
                            .document(uuid.uuid4().hex)
                        )

                        queue_ref.create(
                            {
                                "owner_uid": uid,
                                "account_deletion_uid": uid,
                                "encrypted_token": encrypted,
                                "status": "pending",
                                "attempt_count": 0,
                                "last_error": str(revoke_error)[:500],
                                "created_at": datetime.now(timezone.utc),
                            }
                        )

                        pending_provider_revocation = True

                        gmail_ref.set(
                            {
                                "provider_revocation": "pending",
                                "encrypted_token": "",
                                "status": "disconnected",
                            },
                            merge=True,
                        )

            # Remove outstanding UID-bound OAuth state and PKCE records.
            for oauth_state in (
                db.collection("gmail_oauth_states")
                .where("uid", "==", uid)
                .limit(1000)
                .stream()
            ):
                oauth_state.reference.delete()

            # Remove UID-specific persistent browser profiles.
            browser_root = os.getenv(
                "BROWSER_DATA_DIR",
                "./browser_sessions",
            )

            for profile in user_ref.collection("browser_profiles").stream():
                key = (
                    profile.to_dict() or {}
                ).get("profile_key", profile.id)

                if key and os.path.basename(key) == key:
                    shutil.rmtree(
                        os.path.join(browser_root, key),
                        ignore_errors=True,
                    )

            # Do not recursively delete manifests until every external
            # binary has been reconciled.
            reconcile_user_cloudinary_assets(
                user_ref,
                cloud,
                uid,
            )

            db.recursive_delete(user_ref)

            # Include any revocation queued by an earlier user-initiated
            # disconnect.
            pending_revocations = list(
                db.collection("gmail_revocation_requests")
                .where("owner_uid", "==", uid)
                .where("status", "==", "pending")
                .limit(20)
                .stream()
            )

            pending_provider_revocation = (
                pending_provider_revocation
                or bool(pending_revocations)
            )

            try:
                auth.delete_user(uid)
            except auth.UserNotFoundError:
                pass

            final_status = (
                "provider_revocation_pending"
                if pending_provider_revocation
                else "complete"
            )

            ref.set(
                {
                    "status": final_status,
                    "completed_at": datetime.now(timezone.utc),
                    "provider_revocation": (
                        "pending"
                        if pending_provider_revocation
                        else "revoked_or_not_connected"
                    ),
                    "error": None,
                    "next_retry_at": None,
                },
                merge=True,
            )

            results.append({
                "uid": uid,
                "status": final_status,
            })

        except Exception as exc:
            delay = min(
                24 * 60,
                5 * (2 ** min(attempts - 1, 8)),
            )

            ref.set(
                {
                    "status": "failed",
                    "error": str(exc)[:1500],
                    "attempt_count": attempts,
                    "next_retry_at": (
                        datetime.now(timezone.utc)
                        + timedelta(minutes=delay)
                    ),
                    "updated_at": datetime.now(timezone.utc),
                },
                merge=True,
            )

            results.append({
                "uid": uid,
                "status": "failed",
                "retry_in_minutes": delay,
                "error": str(exc)[:300],
            })

    return results


def process_gmail_revocation_requests(db, *, limit=100):
    """Retry provider-side Google OAuth revocation."""

    rows = (
        db.collection("gmail_revocation_requests")
        .where("status", "==", "pending")
        .limit(limit)
        .stream()
    )

    results = []

    for snap in rows:
        ref = snap.reference
        data = snap.to_dict() or {}
        uid = data.get("owner_uid")

        try:
            encrypted = data.get("encrypted_token")

            if not encrypted:
                raise RuntimeError(
                    "Revocation queue record has no encrypted token"
                )

            revoke_token(decrypt_token(encrypted))

            ref.set(
                {
                    "status": "revoked",
                    "encrypted_token": "",
                    "revoked_at": datetime.now(timezone.utc),
                    "last_error": None,
                },
                merge=True,
            )

            if data.get("account_deletion_uid"):
                deletion_uid = data["account_deletion_uid"]

                remaining = list(
                    db.collection("gmail_revocation_requests")
                    .where("owner_uid", "==", deletion_uid)
                    .where("status", "==", "pending")
                    .limit(20)
                    .stream()
                )

                if not remaining:
                    db.collection("account_deletion_requests").document(
                        deletion_uid
                    ).set(
                        {
                            "status": "complete",
                            "provider_revocation": "revoked",
                            "provider_revoked_at": (
                                datetime.now(timezone.utc)
                            ),
                            "completed_at": datetime.now(timezone.utc),
                        },
                        merge=True,
                    )

            elif uid:
                integration = (
                    db.collection("users")
                    .document(uid)
                    .collection("integrations")
                    .document("gmail")
                )

                current = integration.get()
                current_data = (
                    current.to_dict() or {}
                    if current.exists
                    else {}
                )

                # Do not let an old queued grant revoke or clear a newer
                # Gmail connection.
                if (
                    current_data.get("revocation_request_id") == snap.id
                    and current_data.get("status") == "disconnected"
                ):
                    integration.set(
                        {
                            "status": "disconnected",
                            "encrypted_token": "",
                            "provider_revocation": "revoked",
                            "revocation_request_id": None,
                            "provider_revoked_at": (
                                datetime.now(timezone.utc)
                            ),
                        },
                        merge=True,
                    )

            results.append({
                "id": snap.id,
                "status": "revoked",
            })

        except Exception as exc:
            attempts = int(data.get("attempt_count", 0)) + 1
            status = "pending" if attempts < 20 else "dead_letter"

            ref.set(
                {
                    "status": status,
                    "attempt_count": attempts,
                    "last_error": str(exc)[:500],
                    "last_attempt_at": datetime.now(timezone.utc),
                },
                merge=True,
            )

            results.append({
                "id": snap.id,
                "status": status,
                "error": str(exc)[:200],
            })

    return results


def reconcile_asset_uploads(db, *, limit=100):
    """Report pending Cloudinary/Firestore upload operations."""

    rows = []
    users = db.collection("users").stream()

    for user in users:
        if len(rows) >= limit:
            break

        operations = (
            user.reference
            .collection("asset_upload_operations")
            .where(
                "status",
                "in",
                [
                    "upload_pending",
                    "cloudinary_uploaded",
                    "metadata_failed",
                    "cloudinary_failed",
                ],
            )
            .limit(limit - len(rows))
            .stream()
        )

        for op in operations:
            data = op.to_dict() or {}

            rows.append({
                "uid": user.id,
                "operation_id": op.id,
                "status": data.get("status"),
                "asset_id": data.get("asset_id"),
                "storage_key": data.get("storage_key"),
                "sha256": data.get("sha256"),
            })

    return rows
