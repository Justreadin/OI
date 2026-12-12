
"""Explicit, bounded Firestore repositories for Vardinal.

Firestore is the primary persistence layer. Repositories operate directly
on Firestore documents and subcollections; no ORM emulation is used.
"""

from __future__ import annotations

import uuid

from datetime import datetime, timezone
from typing import Any

from firebase_admin import firestore as firebase_firestore
from google.cloud.firestore import Query

from app.core.firebase import firebase_app


class FirestoreUnavailable(RuntimeError):
    """Raised when the Firestore client cannot be initialized."""


class FirestoreClient:
    """Small wrapper around the Firebase Admin Firestore client."""

    def __init__(self, client=None):
        if client is not None:
            self.client = client
            return

        try:
            self.client = firebase_firestore.client(app=firebase_app())
        except Exception as exc:
            raise FirestoreUnavailable(str(exc)) from exc


class UserRepository:
    """Repository for top-level user workspace documents."""

    def __init__(self, db):
        self.db = db

    def get(self, uid: str):
        snapshot = (
            self.db.collection("users")
            .document(uid)
            .get()
        )

        return snapshot.to_dict() if snapshot.exists else None

    def ensure(
        self,
        uid: str,
        *,
        email: str | None,
        display_name: str | None,
        email_verified: bool,
        provider: str | None,
    ):
        ref = self.db.collection("users").document(uid)
        snapshot = ref.get()
        now = datetime.now(timezone.utc)

        if snapshot.exists:
            data = snapshot.to_dict() or {}

            updates = {
                "last_login_at": now,
                "email_verified": bool(email_verified),
                "workspace_status": "ready",
            }

            if not data.get("workspace_created_at"):
                updates["workspace_created_at"] = (
                    data.get("created_at") or now
                )

            if not data.get("onboarding_step"):
                updates["onboarding_step"] = "optional_context"

            if (
                email_verified
                and data.get("account_status") == "PENDING_VERIFICATION"
            ):
                updates["account_status"] = "ACTIVE"

            if provider and provider not in (
                data.get("auth_providers") or []
            ):
                updates["auth_providers"] = (
                    data.get("auth_providers") or []
                ) + [provider]

            if email:
                updates["primary_email"] = email

            if display_name and not data.get("display_name"):
                updates["display_name"] = display_name

            ref.set(updates, merge=True)

            return {**data, **updates}, False

        data = {
            "uid": uid,
            "primary_email": email,
            "display_name": display_name or "",
            "email_verified": bool(email_verified),
            "auth_providers": [provider] if provider else [],
            "account_status": (
                "ACTIVE" if email_verified else "PENDING_VERIFICATION"
            ),
            "workspace_status": "ready",
            "workspace_created_at": now,
            "onboarding_status": "not_started",
            "onboarding_step": "optional_context",
            "created_at": now,
            "updated_at": now,
            "last_login_at": now,
        }

        ref.set(data, merge=True)

        ref.collection("settings").document("preferences").set(
            {
                "minimum_fit_score": 65,
                "residence_country": "",
                "citizenship": "",
                "work_authorisation_mode": "unknown",
                "compensation_currency": "",
                "timezone": "",
                "locale": "en",
                "tracks": [],
                "created_at": now,
            }
        )

        ref.collection("candidate_profile").document("current").set(
            {
                "status": "empty",
                "current_version_id": None,
                "updated_at": now,
            }
        )

        return data, True

    def update_onboarding(self, uid: str, step: str, status: str):
        self.db.collection("users").document(uid).set(
            {
                "onboarding_step": step,
                "onboarding_status": status,
                "updated_at": datetime.now(timezone.utc),
            },
            merge=True,
        )


class UserScopedRepository:
    """Base repository rooted beneath one authenticated Firebase UID."""

    PROTECTED_UPDATE_FIELDS = {
        "owner_uid",
        "created_at",
        "id",
    }

    def __init__(self, db, uid: str, collection: str):
        if not uid:
            raise ValueError("uid is required")

        self.db = db
        self.uid = uid
        self.collection = collection

    @property
    def ref(self):
        return (
            self.db.collection("users")
            .document(self.uid)
            .collection(self.collection)
        )

    def get(self, document_id: str):
        snapshot = self.ref.document(document_id).get()

        if not snapshot.exists:
            return None

        data = snapshot.to_dict() or {}

        if data.get("owner_uid") != self.uid:
            return None

        return {"id": snapshot.id, **data}

    def create(
        self,
        data: dict[str, Any],
        document_id: str | None = None,
    ):
        key = document_id or uuid.uuid4().hex
        now = datetime.now(timezone.utc)

        payload = {
            **data,
            "owner_uid": self.uid,
            "created_at": now,
            "updated_at": now,
        }

        self.ref.document(key).create(payload)

        return key

    def list(
        self,
        *,
        limit: int = 50,
        order_by: str = "created_at",
        descending: bool = True,
    ):
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")

        direction = (
            Query.DESCENDING if descending else Query.ASCENDING
        )

        query = (
            self.ref
            .order_by(order_by, direction=direction)
            .limit(limit)
        )

        results = []

        for snapshot in query.stream():
            data = snapshot.to_dict() or {}

            if data.get("owner_uid") != self.uid:
                continue

            results.append({
                "id": snapshot.id,
                **data,
            })

        return results

    def update(self, document_id: str, data: dict[str, Any]):
        ref = self.ref.document(document_id)
        snapshot = ref.get()

        if not snapshot.exists:
            return False

        existing = snapshot.to_dict() or {}

        if existing.get("owner_uid") != self.uid:
            return False

        clean = {
            key: value
            for key, value in data.items()
            if key not in self.PROTECTED_UPDATE_FIELDS
        }

        clean["updated_at"] = datetime.now(timezone.utc)

        ref.update(clean)

        return True

    def delete(self, document_id: str):
        ref = self.ref.document(document_id)
        snapshot = ref.get()

        if not snapshot.exists:
            return False

        existing = snapshot.to_dict() or {}

        if existing.get("owner_uid") != self.uid:
            return False

        ref.delete()

        return True


class CandidateProfileRepository(UserScopedRepository):
    def __init__(self, db, uid):
        super().__init__(db, uid, "candidate_profile_records")


class ApplicationRepository(UserScopedRepository):
    def __init__(self, db, uid):
        super().__init__(db, uid, "applications")


class AssessmentRepository(UserScopedRepository):
    def __init__(self, db, uid):
        super().__init__(db, uid, "assessments")


class EvidenceRepository(UserScopedRepository):
    def __init__(self, db, uid):
        super().__init__(db, uid, "evidence_assets")


class IntegrationRepository(UserScopedRepository):
    def __init__(self, db, uid):
        super().__init__(db, uid, "integrations")


class FirestoreCandidateProfileRepository:
    """UID-scoped profile records with immutable version documents."""

    ALLOWED_TYPES = {
        "identity",
        "summary",
        "experience",
        "achievement",
        "project",
        "evidence",
        "education",
    }

    SINGLETON_TYPES = {
        "identity",
        "summary",
        "education",
    }

    def __init__(self, db, uid):
        if not uid:
            raise ValueError("uid is required")

        self.db = db
        self.uid = uid

        self.root = (
            db.collection("users")
            .document(uid)
            .collection("candidate_profile_records")
        )

    def list_records(self):
        rows = []

        for snapshot in self.root.order_by("record_type").stream():
            data = snapshot.to_dict() or {}
            data["id"] = snapshot.id

            current_id = (
                data.get("current_version_id")
                or data.get("draft_version_id")
            )

            version = None

            if current_id:
                version_snapshot = (
                    self.root
                    .document(snapshot.id)
                    .collection("versions")
                    .document(current_id)
                    .get()
                )

                version = (
                    version_snapshot.to_dict()
                    if version_snapshot.exists
                    else None
                )

            data["current_version"] = version
            rows.append(data)

        return rows

    def create(self, record_type, title, record_key, content):
        if record_type not in self.ALLOWED_TYPES:
            raise ValueError("Unsupported profile record type")

        if not record_key:
            raise ValueError("record_key is required")

        ref = self.root.document(record_key)
        now = datetime.now(timezone.utc)
        version_id = uuid.uuid4().hex

        version_ref = (
            ref.collection("versions")
            .document(version_id)
        )

        payload = {
            "owner_uid": self.uid,
            "version_id": version_id,
            "version_number": 1,
            "state": "draft",
            "content": content,
            "title": title[:300],
            "created_at": now,
        }

        def operation(transaction):
            existing = (
                ref.get(transaction=transaction)
                if transaction
                else ref.get()
            )

            if existing.exists:
                raise ValueError(
                    "A record with this key already exists"
                )

            if record_type in self.SINGLETON_TYPES:
                query = (
                    self.root
                    .where("record_type", "==", record_type)
                    .limit(1)
                )

                rows = (
                    list(query.stream(transaction=transaction))
                    if transaction
                    else list(query.stream())
                )

                if rows:
                    raise ValueError(
                        "This is a singleton profile record"
                    )

            data = {
                "owner_uid": self.uid,
                "record_type": record_type,
                "record_key": record_key,
                "title": title[:300],
                "status": "draft",
                "created_at": now,
                "updated_at": now,
                "current_version_id": None,
                "draft_version_id": version_id,
                "version_counter": 1,
            }

            if transaction:
                transaction.create(ref, data)
                transaction.create(version_ref, payload)
            else:
                ref.create(data)
                version_ref.create(payload)

            return {
                "id": record_key,
                "version_id": version_id,
                "version_number": 1,
            }

        return self._run_transaction(operation)

    def _run_transaction(self, callback):
        if not hasattr(self.db, "transaction"):
            # Lightweight repository doubles used by unit tests.
            import threading

            lock = getattr(self, "_test_lock", None)

            if lock is None:
                lock = threading.RLock()
                self._test_lock = lock

            with lock:
                return callback(None)

        transaction = self.db.transaction()

        @firebase_firestore.transactional
        def wrapped(tx):
            return callback(tx)

        return wrapped(transaction)

    def save_draft(
        self,
        record_id,
        content,
        title=None,
        expected_draft_version_id=None,
    ):
        if not expected_draft_version_id:
            raise ValueError(
                "expected_draft_version_id is required "
                "to prevent stale profile overwrites"
            )

        ref = self.root.document(record_id)
        version_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc)

        version_ref = (
            ref.collection("versions")
            .document(version_id)
        )

        def operation(transaction):
            snapshot = (
                ref.get(transaction=transaction)
                if transaction
                else ref.get()
            )

            if (
                not snapshot.exists
                or (snapshot.to_dict() or {}).get("owner_uid")
                != self.uid
            ):
                raise KeyError("Profile record not found")

            data = snapshot.to_dict() or {}
            current_draft = data.get("draft_version_id")

            if current_draft != expected_draft_version_id:
                raise ValueError(
                    "Profile draft changed concurrently; "
                    "reload before saving"
                )

            number = int(data.get("version_counter", 0)) + 1

            payload = {
                "owner_uid": self.uid,
                "version_id": version_id,
                "version_number": number,
                "state": "draft",
                "content": content,
                "title": (title or data.get("title") or "")[:300],
                "created_at": now,
            }

            changes = {
                "draft_version_id": version_id,
                "title": payload["title"],
                "updated_at": now,
                "status": "draft",
                "version_counter": number,
            }

            if transaction:
                transaction.create(version_ref, payload)
                transaction.update(ref, changes)
            else:
                version_ref.create(payload)
                ref.update(changes)

            return {
                "id": record_id,
                "version_id": version_id,
                "version_number": number,
            }

        return self._run_transaction(operation)

    def publish(
        self,
        record_id,
        change_note="",
        expected_draft_version_id=None,
    ):
        if not expected_draft_version_id:
            raise ValueError(
                "expected_draft_version_id is required "
                "to publish the exact reviewed draft"
            )

        ref = self.root.document(record_id)
        now = datetime.now(timezone.utc)

        def operation(transaction):
            snapshot = (
                ref.get(transaction=transaction)
                if transaction
                else ref.get()
            )

            if (
                not snapshot.exists
                or (snapshot.to_dict() or {}).get("owner_uid")
                != self.uid
            ):
                raise KeyError("Profile record not found")

            data = snapshot.to_dict() or {}
            draft_id = data.get("draft_version_id")

            if not draft_id:
                raise ValueError("No draft version to publish")

            if draft_id != expected_draft_version_id:
                raise ValueError(
                    "Profile draft changed concurrently; "
                    "reload before publishing"
                )

            version_ref = (
                ref.collection("versions")
                .document(draft_id)
            )

            version_snapshot = (
                version_ref.get(transaction=transaction)
                if transaction
                else version_ref.get()
            )

            if not version_snapshot.exists:
                raise ValueError("Draft version is missing")

            version = version_snapshot.to_dict() or {}

            if (
                version.get("owner_uid") != self.uid
                or version.get("state") != "draft"
            ):
                raise ValueError(
                    "The selected profile version is not "
                    "a publishable draft"
                )

            version_changes = {
                "state": "published",
                "published_at": now,
                "change_note": change_note[:1000],
            }

            parent_changes = {
                "current_version_id": draft_id,
                "draft_version_id": None,
                "status": "published",
                "updated_at": now,
            }

            if transaction:
                transaction.update(version_ref, version_changes)
                transaction.update(ref, parent_changes)
            else:
                version_ref.update(version_changes)
                ref.update(parent_changes)

            return {
                "record_id": record_id,
                "version_id": draft_id,
                "version_number": version.get("version_number"),
                "published_at": now,
            }

        return self._run_transaction(operation)


class FirestoreEvidenceAssetRepository:
    """UID-scoped evidence assets and immutable binary-version metadata."""

    def __init__(self, db, uid):
        if not uid:
            raise ValueError("uid is required")

        self.db = db
        self.uid = uid

        self.root = (
            db.collection("users")
            .document(uid)
            .collection("evidence_assets")
        )

    def create_version(
        self,
        *,
        asset_id,
        title,
        category,
        filename,
        mime_type,
        stored,
        extracted_text="",
        page_count=None,
        cv_track="",
        cv_variant_key="",
        cv_variant_label="",
        provenance_type="user_uploaded",
    ):
        now = datetime.now(timezone.utc)

        if category == "cv" and cv_variant_key:
            matches = list(
                self.root
                .where("category", "==", "cv")
                .where("cv_variant_key", "==", cv_variant_key)
                .where("status", "==", "active")
                .limit(1)
                .stream()
            )

            if matches:
                asset_id = matches[0].id

        ref = self.root.document(asset_id)
        snapshot = ref.get()

        if not snapshot.exists:
            ref.create({
                "owner_uid": self.uid,
                "asset_id": asset_id,
                "title": title[:500],
                "category": category,
                "status": "active",
                "provenance_type": provenance_type,
                "cv_track": cv_track[:100],
                "cv_variant_key": cv_variant_key,
                "cv_variant_label": cv_variant_label[:180],
                "created_at": now,
                "updated_at": now,
                "current_version_id": None,
            })

        else:
            current = snapshot.to_dict() or {}

            if current.get("owner_uid") != self.uid:
                raise PermissionError(
                    "Evidence asset does not belong to this user"
                )

            if current.get("status") == "archived":
                raise ValueError(
                    "Cannot add a version to an archived evidence asset"
                )

        versions = ref.collection("versions")

        latest = list(
            versions
            .order_by(
                "version_number",
                direction=Query.DESCENDING,
            )
            .limit(1)
            .stream()
        )

        if (
            latest
            and (latest[0].to_dict() or {}).get("sha256")
            == stored.sha256
        ):
            return {
                "asset_id": asset_id,
                "version_id": latest[0].id,
                "duplicate": True,
            }

        number = (
            int((latest[0].to_dict() or {}).get("version_number", 0)) + 1
            if latest
            else 1
        )

        version_id = uuid.uuid4().hex

        version = {
            "owner_uid": self.uid,
            "asset_id": asset_id,
            "version_id": version_id,
            "version_number": number,
            "original_filename": filename[:500],
            "mime_type": mime_type,
            "storage_backend": (
                "cloudinary"
                if stored.backend == "cloudinary"
                else stored.backend
            ),
            "storage_key": stored.key,
            "sha256": stored.sha256,
            "file_size_bytes": stored.size_bytes,
            "extracted_text": (extracted_text or "")[:100000],
            "page_count": page_count,
            "created_at": now,
            "extraction_status": (
                "completed"
                if extracted_text
                else "empty_or_unsupported"
            ),
        }

        versions.document(version_id).create(version)

        ref.set(
            {
                "current_version_id": version_id,
                "updated_at": now,
            },
            merge=True,
        )

        return {
            "asset_id": asset_id,
            "version_id": version_id,
            "version_number": number,
            "duplicate": False,
        }

    def list_assets(self, limit=100):
        limit = min(max(limit, 1), 100)
        output = []

        query = (
            self.root
            .where("status", "==", "active")
            .order_by(
                "updated_at",
                direction=Query.DESCENDING,
            )
            .limit(limit)
        )

        for snapshot in query.stream():
            data = snapshot.to_dict() or {}

            if data.get("owner_uid") != self.uid:
                continue

            data["asset_id"] = snapshot.id
            output.append(data)

        return output

    def get_asset(self, asset_id):
        snapshot = self.root.document(asset_id).get()

        if not snapshot.exists:
            return None

        data = snapshot.to_dict() or {}

        if data.get("owner_uid") != self.uid:
            return None

        return data

    def get_version(self, asset_id, version_id):
        asset = self.get_asset(asset_id)

        if not asset:
            return None

        snapshot = (
            self.root
            .document(asset_id)
            .collection("versions")
            .document(version_id)
            .get()
        )

        if not snapshot.exists:
            return None

        data = snapshot.to_dict() or {}

        if data.get("owner_uid") != self.uid:
            return None

        return data

    def list_versions(self, asset_id):
        asset = self.get_asset(asset_id)

        if not asset:
            return []

        query = (
            self.root
            .document(asset_id)
            .collection("versions")
            .order_by(
                "version_number",
                direction=Query.DESCENDING,
            )
        )

        return [
            {
                "version_id": snapshot.id,
                **(snapshot.to_dict() or {}),
            }
            for snapshot in query.stream()
            if (snapshot.to_dict() or {}).get("owner_uid") == self.uid
        ]

    def archive(self, asset_id):
        ref = self.root.document(asset_id)
        snapshot = ref.get()

        if not snapshot.exists:
            return False

        data = snapshot.to_dict() or {}

        if data.get("owner_uid") != self.uid:
            return False

        ref.update({
            "status": "archived",
            "updated_at": datetime.now(timezone.utc),
        })

        return True
