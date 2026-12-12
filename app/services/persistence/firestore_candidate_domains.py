
"""UID-scoped Firestore persistence for Vardinal candidate domains.

Firestore is the source of truth. Candidate records are stored beneath
users/{uid}, and application workflow invariants are enforced through
Firestore transactions.

Application revisions are immutable. The application head contains the
authoritative current_revision_id and current_revision_hash pointers.
Screening question and answer mutations update their work item and append
the corresponding application revision atomically.
"""

from __future__ import annotations

import copy
import hashlib
import json
import threading
import uuid

from datetime import datetime, timezone
from typing import Any


from app.services.persistence.firestore_database import get_firestore_client


_TEST_LOCKS: dict[int, threading.RLock] = {}
_TEST_LOCKS_GUARD = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(value: Any) -> str:
    serialized = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(serialized.encode()).hexdigest()


class CandidateDomainStore:
    """Firestore repository for UID-scoped candidate domain records."""

    COLLECTIONS = {
        "saved_opportunities": "saved_opportunities",
        "assessments": "assessments",
        "applications": "applications",
        "commitments": "commitments",
        "compensation_observations": "compensation_observations",
        "outcomes": "application_outcomes",
        "dispositions": "opportunity_dispositions",
        "analytics": "analytics_snapshots",
        "profile_evolution": "profile_evolution_runs",
        "work_items": "work_items",
        "submission_authorisations": "submission_authorisations",
        "submission_attempts": "submission_attempts",
        "correspondence": "correspondence",
    }

    APPLICATION_SERVER_FIELDS = {
        "studio_stage",
        "studio_stage_updated_at",
        "studio_note",
        "studio_version",
        "approval_status",
        "approved_revision_id",
        "approved_revision_hash",
        "approved_at",
        "current_revision_id",
        "current_revision_hash",
        "revision_number",
        "status",
        "submission_status",
        "submission_attempt_id",
        "sent_at",
    }

    def __init__(self, db=None, uid: str | None = None):
        # Preserve CandidateDomainStore(db, uid), while allowing the shared
        # Firestore client to be used directly.
        if not uid:
            raise ValueError("Authenticated Firebase UID is required")

        self.db = db if db is not None else get_firestore_client()
        self.uid = uid
        self.user = self.db.collection("users").document(uid)

    # ------------------------------------------------------------------
    # Collection and transaction helpers
    # ------------------------------------------------------------------

    def _col(self, domain: str):
        collection = self.COLLECTIONS.get(domain)

        if collection is None:
            raise ValueError(
                f"Unsupported candidate domain: {domain}"
            )

        return self.user.collection(collection)

    def _run_transaction(self, callback):
        """Run a callback transactionally.

        The lock fallback is intended only for lightweight in-memory test
        doubles that do not implement Firestore transactions.
        """

        if callable(getattr(self.db, "transaction", None)):
            from google.cloud import firestore

            transaction = self.db.transaction()

            @firestore.transactional
            def wrapped(tx):
                return callback(tx)

            return wrapped(transaction)

        key = id(self.db)

        with _TEST_LOCKS_GUARD:
            lock = _TEST_LOCKS.setdefault(
                key,
                threading.RLock(),
            )

        with lock:
            return callback(None)

    @staticmethod
    def _read(reference, transaction=None):
        if transaction is not None:
            return reference.get(transaction=transaction)

        return reference.get()

    @staticmethod
    def _create(reference, payload, transaction=None):
        if transaction is not None:
            transaction.create(reference, payload)
        else:
            reference.create(payload)

    @staticmethod
    def _update(reference, changes, transaction=None):
        if transaction is not None:
            transaction.update(reference, changes)
        else:
            reference.update(changes)

    def _owned_head(self, snapshot):
        if not snapshot.exists:
            return None

        data = snapshot.to_dict() or {}

        if data.get("owner_uid") != self.uid:
            return None

        return data

    def _revision_reference(self, application_ref, revision_id):
        if not revision_id:
            return None

        return (
            application_ref
            .collection("versions")
            .document(revision_id)
        )

    def _validate_current_revision(
        self,
        head: dict,
        revision: dict,
    ):
        """Verify the pointed revision and its digest against the head."""

        revision_id = head.get("current_revision_id")
        expected_hash = head.get("current_revision_hash")

        if not revision_id:
            raise RuntimeError(
                "Application has no current revision pointer"
            )

        if not revision:
            raise RuntimeError(
                "The current application revision is missing"
            )

        if revision.get("version_id") != revision_id:
            raise RuntimeError(
                "Application revision pointer is inconsistent"
            )

        actual_hash = revision.get("payload_sha256")

        if not expected_hash or actual_hash != expected_hash:
            raise RuntimeError(
                "Application revision hash does not match its head pointer"
            )

        payload = revision.get("payload")

        if not isinstance(payload, dict):
            raise RuntimeError(
                "Current application revision payload is invalid"
            )

        return payload

    def _build_application_revision(
        self,
        application_ref,
        body: dict,
        expected_revision_id: str | None,
        transaction=None,
    ):
        """Prepare an immutable revision and its head changes.

        The caller must have read the application head and verified
        ownership before calling this helper.
        """

        version_id = uuid.uuid4().hex
        stamp = _now()
        immutable_body = copy.deepcopy(body)
        digest = _hash(immutable_body)

        version = {
            "owner_uid": self.uid,
            "version_id": version_id,
            "kind": "application_revision",
            "payload": immutable_body,
            "payload_sha256": digest,
            "created_at": stamp,
        }

        version_ref = (
            application_ref
            .collection("versions")
            .document(version_id)
        )

        return {
            "version_id": version_id,
            "version_ref": version_ref,
            "version": version,
            "digest": digest,
            "stamp": stamp,
            "expected_revision_id": expected_revision_id,
        }

    def _application_revision_head_changes(
        self,
        current_head: dict,
        revision: dict,
    ):
        stage = current_head.get("studio_stage", "review")

        if stage in {"approval", "ready"}:
            stage = "draft"

        return {
            "current_revision_id": revision["version_id"],
            "current_revision_hash": revision["digest"],
            "revision_number": (
                int(current_head.get("revision_number", 0)) + 1
            ),
            "approval_status": "invalidated",
            "approved_revision_id": None,
            "approved_revision_hash": None,
            "approved_at": None,
            "studio_stage": stage,
            "status": "preparing",
            "updated_at": revision["stamp"],
        }

    # ------------------------------------------------------------------
    # Generic candidate-domain operations
    # ------------------------------------------------------------------

    def create(
        self,
        domain: str,
        data: dict,
        document_id: str | None = None,
    ):
        key = document_id or uuid.uuid4().hex
        stamp = _now()

        payload = {
            **data,
            "owner_uid": self.uid,
            "created_at": stamp,
            "updated_at": stamp,
        }

        self._col(domain).document(key).create(payload)

        return {
            "id": key,
            **payload,
        }

    def get(self, domain: str, key: str):
        snapshot = self._col(domain).document(key).get()

        if not snapshot.exists:
            return None

        data = snapshot.to_dict() or {}

        if data.get("owner_uid") != self.uid:
            return None

        return {
            "id": snapshot.id,
            **data,
        }

    def list(self, domain: str, limit: int = 50):
        if not 1 <= limit <= 100:
            raise ValueError(
                "limit must be between 1 and 100"
            )

        rows = (
            self._col(domain)
            .order_by(
                "created_at",
                direction="DESCENDING",
            )
            .limit(limit)
            .stream()
        )

        results = []

        for snapshot in rows:
            data = snapshot.to_dict() or {}

            if data.get("owner_uid") == self.uid:
                results.append(
                    {
                        "id": snapshot.id,
                        **data,
                    }
                )

        return results

    def update(
        self,
        domain: str,
        key: str,
        changes: dict,
    ):
        if domain == "applications":
            forbidden = (
                self.APPLICATION_SERVER_FIELDS.intersection(changes)
            )

            if forbidden:
                raise ValueError(
                    "Protected application workflow fields require a "
                    "dedicated transition service: "
                    + ", ".join(sorted(forbidden))
                )

        reference = self._col(domain).document(key)
        snapshot = reference.get()

        if (
            not snapshot.exists
            or (snapshot.to_dict() or {}).get("owner_uid") != self.uid
        ):
            return None

        clean = {
            field: value
            for field, value in changes.items()
            if field not in {
                "owner_uid",
                "created_at",
                "id",
            }
        }

        clean["updated_at"] = _now()

        reference.update(clean)

        return self.get(domain, key)

    # ------------------------------------------------------------------
    # Generic immutable snapshots
    # ------------------------------------------------------------------

    def append_snapshot(
        self,
        domain: str,
        key: str,
        snapshot: dict,
        kind: str = "snapshot",
    ):
        """Append an immutable version and update its parent atomically."""

        version_id = uuid.uuid4().hex
        stamp = _now()
        digest = _hash(snapshot)

        head_ref = self._col(domain).document(key)
        version_ref = (
            head_ref
            .collection("versions")
            .document(version_id)
        )

        payload = {
            "owner_uid": self.uid,
            "version_id": version_id,
            "kind": kind,
            "payload": snapshot,
            "payload_sha256": digest,
            "created_at": stamp,
        }

        def operation(tx):
            head = self._read(head_ref, tx)
            head_data = self._owned_head(head)

            if head_data is None:
                return None

            changes = {
                "current_version_id": version_id,
                "current_version_hash": digest,
                "updated_at": stamp,
            }

            self._create(version_ref, payload, tx)
            self._update(head_ref, changes, tx)

            return payload

        return self._run_transaction(operation)

    def versions(
        self,
        domain: str,
        key: str,
        limit: int = 50,
    ):
        if not self.get(domain, key):
            return None

        bounded_limit = min(
            max(limit, 1),
            100,
        )

        snapshots = (
            self._col(domain)
            .document(key)
            .collection("versions")
            .order_by(
                "created_at",
                direction="DESCENDING",
            )
            .limit(bounded_limit)
            .stream()
        )

        return [
            {
                "id": snapshot.id,
                **(snapshot.to_dict() or {}),
            }
            for snapshot in snapshots
        ]

    # ------------------------------------------------------------------
    # Application creation and revision history
    # ------------------------------------------------------------------

    def create_application(
        self,
        data: dict,
        document_id: str | None = None,
    ):
        body = {
            key: value
            for key, value in data.items()
            if key not in {
                "owner_uid",
                "created_at",
                "updated_at",
            }
        }

        app_id = document_id or uuid.uuid4().hex
        version_id = uuid.uuid4().hex
        stamp = _now()
        digest = _hash(body)

        head = {
            "owner_uid": self.uid,
            "created_at": stamp,
            "updated_at": stamp,
            "status": "preparing",
            "studio_stage": "review",
            "approval_status": "pending",
            "current_revision_id": version_id,
            "current_revision_hash": digest,
            "revision_number": 1,
            "studio_version": 0,
            "opportunity_id": body.get("opportunity_id"),
            "title": body.get("title", ""),
            "employer": body.get("employer", ""),
        }

        version = {
            "owner_uid": self.uid,
            "version_id": version_id,
            "kind": "application_revision",
            "payload": body,
            "payload_sha256": digest,
            "created_at": stamp,
        }

        head_ref = self._col("applications").document(app_id)
        version_ref = (
            head_ref
            .collection("versions")
            .document(version_id)
        )

        def operation(tx):
            self._create(head_ref, head, tx)
            self._create(version_ref, version, tx)

        self._run_transaction(operation)

        return self.get("applications", app_id)

    def get_current_application_revision(
        self,
        key: str,
    ):
        """Return the exact current revision referenced by the app head.

        This deliberately does not use a created_at sort. Timestamp ordering
        is not a reliable way to identify the authoritative revision.
        """

        application = self.get("applications", key)

        if not application:
            return None

        revision_id = application.get("current_revision_id")

        if not revision_id:
            raise RuntimeError(
                "Application has no current revision pointer"
            )

        revision_ref = (
            self._col("applications")
            .document(key)
            .collection("versions")
            .document(revision_id)
        )

        snapshot = revision_ref.get()

        if not snapshot.exists:
            raise RuntimeError(
                "The current application revision is missing"
            )

        data = snapshot.to_dict() or {}

        if data.get("owner_uid") != self.uid:
            raise RuntimeError(
                "Application revision ownership is invalid"
            )

        self._validate_current_revision(
            application,
            data,
        )

        return {
            "id": snapshot.id,
            **data,
        }

    def append_application_revision_atomic(
        self,
        key: str,
        body: dict,
        expected_revision_id: str | None = None,
    ):
        head_ref = self._col("applications").document(key)

        def operation(tx):
            head_snapshot = self._read(head_ref, tx)
            current = self._owned_head(head_snapshot)

            if current is None:
                return None

            current_id = current.get("current_revision_id")

            if (
                expected_revision_id is not None
                and current_id != expected_revision_id
            ):
                raise RuntimeError(
                    "Application changed concurrently; "
                    "reload before editing"
                )

            revision = self._build_application_revision(
                head_ref,
                body,
                current_id,
                tx,
            )

            changes = self._application_revision_head_changes(
                current,
                revision,
            )

            self._create(
                revision["version_ref"],
                revision["version"],
                tx,
            )
            self._update(
                head_ref,
                changes,
                tx,
            )

            return revision["version"]

        return self._run_transaction(operation)

    def append_application_revision(
        self,
        key: str,
        body: dict,
        expected_revision_id: str | None = None,
    ):
        application = self.get("applications", key)

        if not application:
            return None

        expected = (
            expected_revision_id
            if expected_revision_id is not None
            else application.get("current_revision_id")
        )

        return self.append_application_revision_atomic(
            key,
            body,
            expected,
        )

    # ------------------------------------------------------------------
    # Atomic screening question and answer persistence
    # ------------------------------------------------------------------

    def create_screening_question_atomic(
        self,
        application_id: str,
        record: dict,
    ):
        """Create a screening work item and revision in one transaction."""

        application_ref = (
            self._col("applications")
            .document(application_id)
        )

        work_item_id = uuid.uuid4().hex
        work_item_ref = (
            self._col("work_items")
            .document(work_item_id)
        )

        stamp = _now()

        work_item = {
            **copy.deepcopy(record),
            "id": work_item_id,
            "owner_uid": self.uid,
            "application_id": application_id,
            "kind": "screening_question",
            "answer": record.get("answer", ""),
            "answer_status": record.get(
                "answer_status",
                "not_started",
            ),
            "candidate_reviewed": bool(
                record.get("candidate_reviewed", False)
            ),
            "created_at": stamp,
            "updated_at": stamp,
        }

        def operation(tx):
            # Read all required documents before performing writes.
            head_snapshot = self._read(
                application_ref,
                tx,
            )
            head = self._owned_head(head_snapshot)

            if head is None:
                return None

            current_revision_id = head.get(
                "current_revision_id"
            )

            if not current_revision_id:
                raise RuntimeError(
                    "Application has no current revision pointer"
                )

            current_revision_ref = self._revision_reference(
                application_ref,
                current_revision_id,
            )

            current_revision_snapshot = self._read(
                current_revision_ref,
                tx,
            )

            if not current_revision_snapshot.exists:
                raise RuntimeError(
                    "The current application revision is missing"
                )

            current_revision = (
                current_revision_snapshot.to_dict() or {}
            )

            body = copy.deepcopy(
                self._validate_current_revision(
                    head,
                    current_revision,
                )
            )

            screening_answers = list(
                body.get("screening_answers") or []
            )

            screening_answers.append(
                {
                    "work_item_id": work_item_id,
                    "question": work_item.get("input_text", ""),
                    "context": copy.deepcopy(
                        work_item.get("context") or {}
                    ),
                    "answer": work_item.get("answer", ""),
                    "answer_status": work_item.get(
                        "answer_status",
                        "not_started",
                    ),
                    "candidate_reviewed": False,
                    "missing_information": [],
                    "created_at": stamp,
                    "updated_at": stamp,
                }
            )

            body["screening_answers"] = screening_answers

            revision = self._build_application_revision(
                application_ref,
                body,
                current_revision_id,
                tx,
            )

            head_changes = (
                self._application_revision_head_changes(
                    head,
                    revision,
                )
            )

            # All reads are complete. Commit the work item, immutable
            # revision and authoritative head update together.
            self._create(
                work_item_ref,
                work_item,
                tx,
            )
            self._create(
                revision["version_ref"],
                revision["version"],
                tx,
            )
            self._update(
                application_ref,
                head_changes,
                tx,
            )

            return {
                "work_item": {
                    "id": work_item_id,
                    **work_item,
                },
                "revision_id": revision["version_id"],
                "revision_hash": revision["digest"],
                "plan": body.get("application_plan") or {},
            }

        result = self._run_transaction(operation)

        if result is None:
            return None

        return result

    def update_screening_answer_atomic(
        self,
        application_id: str,
        work_item_id: str,
        changes: dict,
    ):
        """Update a screening work item and its revision atomically.

        The method verifies ownership and application association, updates
        the work item, updates the corresponding screening_answers snapshot,
        appends a new immutable revision and invalidates prior approval.
        """

        application_ref = (
            self._col("applications")
            .document(application_id)
        )

        work_item_ref = (
            self._col("work_items")
            .document(work_item_id)
        )

        stamp = _now()

        clean_changes = {
            field: value
            for field, value in changes.items()
            if field not in {
                "id",
                "owner_uid",
                "application_id",
                "kind",
                "created_at",
            }
        }

        def operation(tx):
            # Read all required documents before performing writes.
            head_snapshot = self._read(
                application_ref,
                tx,
            )
            head = self._owned_head(head_snapshot)

            if head is None:
                return None

            work_item_snapshot = self._read(
                work_item_ref,
                tx,
            )

            if not work_item_snapshot.exists:
                return None

            current_item = (
                work_item_snapshot.to_dict() or {}
            )

            if (
                current_item.get("owner_uid") != self.uid
                or current_item.get("application_id") != application_id
                or current_item.get("kind") != "screening_question"
            ):
                return None

            current_revision_id = head.get(
                "current_revision_id"
            )

            if not current_revision_id:
                raise RuntimeError(
                    "Application has no current revision pointer"
                )

            current_revision_ref = self._revision_reference(
                application_ref,
                current_revision_id,
            )

            current_revision_snapshot = self._read(
                current_revision_ref,
                tx,
            )

            if not current_revision_snapshot.exists:
                raise RuntimeError(
                    "The current application revision is missing"
                )

            current_revision = (
                current_revision_snapshot.to_dict() or {}
            )

            body = copy.deepcopy(
                self._validate_current_revision(
                    head,
                    current_revision,
                )
            )

            updated_item = {
                **current_item,
                **copy.deepcopy(clean_changes),
                "updated_at": stamp,
            }

            screening_answers = list(
                body.get("screening_answers") or []
            )

            matching_index = None

            for index, entry in enumerate(screening_answers):
                if (
                    entry.get("work_item_id")
                    == work_item_id
                ):
                    matching_index = index
                    break

            if matching_index is None:
                # Recover a missing snapshot entry from the owned work item.
                # This keeps the revision consistent without trusting a
                # caller-provided question or answer.
                screening_answers.append(
                    {
                        "work_item_id": work_item_id,
                        "question": current_item.get(
                            "input_text",
                            "",
                        ),
                        "context": copy.deepcopy(
                            current_item.get("context") or {}
                        ),
                        "answer": current_item.get("answer", ""),
                        "answer_status": current_item.get(
                            "answer_status",
                            "not_started",
                        ),
                        "candidate_reviewed": bool(
                            current_item.get("candidate_reviewed")
                        ),
                        "missing_information": (
                            current_item.get("missing_information")
                            or []
                        ),
                    }
                )
                matching_index = len(screening_answers) - 1

            screening_answers[matching_index] = {
                **screening_answers[matching_index],
                "question": updated_item.get(
                    "input_text",
                    current_item.get("input_text", ""),
                ),
                "context": copy.deepcopy(
                    updated_item.get(
                        "context",
                        current_item.get("context") or {},
                    )
                ),
                "answer": updated_item.get("answer", ""),
                "answer_status": updated_item.get(
                    "answer_status",
                    "not_started",
                ),
                "candidate_reviewed": bool(
                    updated_item.get("candidate_reviewed")
                ),
                "missing_information": (
                    updated_item.get("missing_information")
                    or []
                ),
                "updated_at": stamp,
            }

            body["screening_answers"] = screening_answers

            revision = self._build_application_revision(
                application_ref,
                body,
                current_revision_id,
                tx,
            )

            head_changes = (
                self._application_revision_head_changes(
                    head,
                    revision,
                )
            )

            # All reads are complete. Persist the mutable work item and
            # immutable revision/head pointer as a single transaction.
            self._update(
                work_item_ref,
                {
                    **{
                        key: value
                        for key, value in clean_changes.items()
                    },
                    "updated_at": stamp,
                },
                tx,
            )

            self._create(
                revision["version_ref"],
                revision["version"],
                tx,
            )

            self._update(
                application_ref,
                head_changes,
                tx,
            )

            return {
                "work_item": {
                    "id": work_item_id,
                    **updated_item,
                },
                "revision_id": revision["version_id"],
                "revision_hash": revision["digest"],
            }

        return self._run_transaction(operation)

    # ------------------------------------------------------------------
    # Application approval
    # ------------------------------------------------------------------

    def approve_application_atomic(
        self,
        key: str,
        expected_revision_id: str,
        expected_revision_hash: str,
    ):
        head_ref = self._col("applications").document(key)

        version_ref = (
            head_ref
            .collection("versions")
            .document(expected_revision_id)
        )

        stamp = _now()

        def operation(tx):
            head_snapshot = self._read(head_ref, tx)
            version_snapshot = self._read(version_ref, tx)

            head = self._owned_head(head_snapshot)

            if head is None:
                return None

            if not version_snapshot.exists:
                raise RuntimeError(
                    "Application revision not found"
                )

            revision = version_snapshot.to_dict() or {}

            if (
                head.get("current_revision_id")
                != expected_revision_id
                or revision.get("payload_sha256")
                != expected_revision_hash
                or head.get("current_revision_hash")
                != expected_revision_hash
            ):
                raise RuntimeError(
                    "Application changed concurrently; "
                    "reload before approving"
                )

            if head.get("studio_stage") != "approval":
                raise RuntimeError(
                    "Application must be in the Approval stage"
                )

            changes = {
                "approval_status": "approved",
                "approved_revision_id": expected_revision_id,
                "approved_revision_hash": expected_revision_hash,
                "approved_at": stamp,
                "status": "approved",
                "updated_at": stamp,
            }

            self._update(head_ref, changes, tx)

            return {
                "approved": True,
                "revision_id": expected_revision_id,
                "revision_hash": expected_revision_hash,
            }

        return self._run_transaction(operation)

    # ------------------------------------------------------------------
    # Application Studio stage transitions
    # ------------------------------------------------------------------

    def transition_application_atomic(
        self,
        key: str,
        target_stage: str,
        expected_stage: str,
        note: str = "",
        acknowledge_warnings: bool = False,
    ):
        head_ref = self._col("applications").document(key)

        stamp = _now()
        event_id = uuid.uuid4().hex

        event_ref = (
            head_ref
            .collection("studio_events")
            .document(event_id)
        )

        def operation(tx):
            head_snapshot = self._read(head_ref, tx)
            current = self._owned_head(head_snapshot)

            if current is None:
                return None

            if current.get(
                "studio_stage",
                "review",
            ) != expected_stage:
                raise RuntimeError(
                    "Application stage changed concurrently; "
                    "reload Studio"
                )

            revision_id = current.get("current_revision_id")

            if target_stage in {
                "draft",
                "approval",
                "ready",
            }:
                revision_ref = self._revision_reference(
                    head_ref,
                    revision_id,
                )

                revision_snapshot = self._read(
                    revision_ref,
                    tx,
                )

                if not revision_snapshot.exists:
                    raise RuntimeError(
                        "Current application revision is missing"
                    )

                revision_data = (
                    revision_snapshot.to_dict() or {}
                )

                self._validate_current_revision(
                    current,
                    revision_data,
                )

                if target_stage == "draft":
                    refs = (
                        revision_data.get("payload") or {}
                    ).get("evidence_asset_refs", [])

                    if not refs and not acknowledge_warnings:
                        raise RuntimeError(
                            "No evidence is attached; "
                            "acknowledge the evidence gap"
                        )

                if target_stage == "ready":
                    if (
                        current.get("approval_status") != "approved"
                        or current.get("approved_revision_id")
                        != revision_id
                        or current.get("approved_revision_hash")
                        != revision_data.get("payload_sha256")
                    ):
                        raise RuntimeError(
                            "The exact current revision must be "
                            "approved before Ready"
                        )

            version = int(
                current.get("studio_version", 0)
            ) + 1

            changes = {
                "studio_stage": target_stage,
                "studio_stage_updated_at": stamp,
                "studio_note": note,
                "studio_version": version,
                "updated_at": stamp,
            }

            event = {
                "owner_uid": self.uid,
                "event_id": event_id,
                "from_stage": expected_stage,
                "to_stage": target_stage,
                "note": note,
                "warnings_acknowledged": acknowledge_warnings,
                "created_at": stamp,
                "studio_version": version,
            }

            self._update(head_ref, changes, tx)
            self._create(event_ref, event, tx)

            return {
                "stage": target_stage,
                "studio_version": version,
            }

        return self._run_transaction(operation)
