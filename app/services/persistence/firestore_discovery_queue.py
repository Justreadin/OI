"""Firestore queue for candidate-requested discovery refreshes."""

from __future__ import annotations

import logging
import uuid

from datetime import datetime, timedelta, timezone

from google.cloud import firestore

from app.services.persistence.firestore_discovery import discover_firestore


log = logging.getLogger("vardinal.discovery.queue")

COLLECTION = "discovery_requests"
REQUEST_LEASE = timedelta(hours=2)
RETRY_DELAY = timedelta(minutes=2)
PENDING_RESERVATION_TIMEOUT = timedelta(minutes=10)
TERMINAL_RETENTION = timedelta(days=14)


def _utc(value):
    if not value:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def reserve_discovery_request(
    db,
    *,
    request_id: str,
    uid: str,
    query: str | None = None,
    country_code: str | None = None,
):
    """Reserve an idempotent request before consuming its scan allowance."""
    ref = db.collection(COLLECTION).document(request_id)
    now = datetime.now(timezone.utc)
    transaction = db.transaction()

    @firestore.transactional
    def reserve(tx):
        snapshot = ref.get(transaction=tx)

        if snapshot.exists:
            return False, snapshot.to_dict() or {}

        data = {
            "request_id": request_id,
            "owner_uid": uid,
            "query": query,
            "country_code": country_code,
            "status": "billing_pending",
            "created_at": now,
            "updated_at": now,
            "billing_reservation_expires_at": (
                now + PENDING_RESERVATION_TIMEOUT
            ),
            "attempt_count": 0,
            "new_count": None,
            "run_id": None,
            "error": None,
        }

        tx.create(ref, data)
        return True, data

    return reserve(transaction)


def update_discovery_request(db, request_id: str, changes: dict):
    """Apply a state transition to a previously reserved request."""
    changes = {
        **changes,
        "updated_at": datetime.now(timezone.utc),
    }

    db.collection(COLLECTION).document(request_id).set(
        changes,
        merge=True,
    )


def get_discovery_request(db, request_id: str):
    snapshot = (
        db.collection(COLLECTION)
        .document(request_id)
        .get()
    )

    if not snapshot.exists:
        return None

    return {
        "id": snapshot.id,
        **(snapshot.to_dict() or {}),
    }


def _claim_request(db, snapshot, worker_id: str, now: datetime):
    """Claim a queued request, or reclaim one whose worker lease expired."""
    ref = snapshot.reference
    transaction = db.transaction()

    @firestore.transactional
    def claim(tx):
        current_snapshot = ref.get(transaction=tx)

        if not current_snapshot.exists:
            return False

        data = current_snapshot.to_dict() or {}
        status = data.get("status")

        if status == "queued":
            next_attempt = _utc(data.get("next_attempt_at"))
            if next_attempt and next_attempt > now:
                return False

        elif status == "running":
            lease_until = _utc(data.get("lease_until"))
            if lease_until and lease_until > now:
                return False

        else:
            return False

        tx.set(
            ref,
            {
                "status": "running",
                "worker_id": worker_id,
                "lease_until": now + REQUEST_LEASE,
                "started_at": data.get("started_at") or now,
                "updated_at": now,
                "attempt_count": int(data.get("attempt_count", 0)) + 1,
                "error": None,
            },
            merge=True,
        )

        return True

    return claim(transaction)


def _find_next_request(db, now: datetime):
    """Find the oldest eligible request without requiring a composite index."""
    candidates = []

    for snapshot in db.collection(COLLECTION).stream():
        data = snapshot.to_dict() or {}
        status = data.get("status")

        created_at = _utc(data.get("created_at")) or now

        if status == "billing_pending":
            expires_at = _utc(
                data.get("billing_reservation_expires_at")
            )

            if expires_at and expires_at <= now:
                snapshot.reference.set(
                    {
                        "status": "failed",
                        "error": (
                            "The billing reservation did not complete. "
                            "Please submit another scan request."
                        ),
                        "finished_at": now,
                        "updated_at": now,
                    },
                    merge=True,
                )
            continue

        if status in {"completed", "failed", "rejected"}:
            finished_at = _utc(data.get("finished_at"))

            if (
                finished_at
                and now - finished_at > TERMINAL_RETENTION
            ):
                snapshot.reference.delete()

            continue

        if status == "queued":
            next_attempt = _utc(data.get("next_attempt_at"))
            if next_attempt and next_attempt > now:
                continue

            candidates.append((created_at, snapshot))

        elif status == "running":
            lease_until = _utc(data.get("lease_until"))

            if not lease_until or lease_until <= now:
                candidates.append((created_at, snapshot))

    candidates.sort(key=lambda item: item[0])

    for _, snapshot in candidates:
        return snapshot

    return None


async def process_next_discovery_request(db):
    """Process at most one candidate-requested shared discovery refresh."""
    now = datetime.now(timezone.utc)
    snapshot = _find_next_request(db, now)

    if snapshot is None:
        return {"processed": False}

    worker_id = uuid.uuid4().hex

    if not _claim_request(db, snapshot, worker_id, now):
        return {"processed": False, "claim_conflict": True}

    request_id = snapshot.id
    request_ref = snapshot.reference

    try:
        # This is intentionally a normal, cooldown-respecting global refresh.
        # Candidate requests must never set force=True.
        result = await discover_firestore(db, force=False)

        if result.get("skipped"):
            retry_at = datetime.now(timezone.utc) + RETRY_DELAY

            update_discovery_request(
                db,
                request_id,
                {
                    "status": "queued",
                    "next_attempt_at": retry_at,
                    "lease_until": None,
                    "worker_id": None,
                    "last_worker_note": result["skipped"],
                },
            )

            return {
                "processed": True,
                "request_id": request_id,
                "status": "queued",
                "reason": result["skipped"],
            }

        completed_at = datetime.now(timezone.utc)
        new_count = int(result.get("new", 0) or 0)

        update_discovery_request(
            db,
            request_id,
            {
                "status": "completed",
                "new_count": new_count,
                "run_id": result.get("run_id"),
                "total_indexed_sample": result.get(
                    "total_indexed_sample"
                ),
                "finished_at": completed_at,
                "lease_until": None,
                "worker_id": None,
                "error": None,
            },
        )

        return {
            "processed": True,
            "request_id": request_id,
            "status": "completed",
            "new_count": new_count,
            "run_id": result.get("run_id"),
        }

    except Exception as exc:
        log.exception(
            "Worker failed to process discovery request %s",
            request_id,
        )

        update_discovery_request(
            db,
            request_id,
            {
                "status": "failed",
                "error": str(exc)[:1000],
                "finished_at": datetime.now(timezone.utc),
                "lease_until": None,
                "worker_id": None,
            },
        )

        return {
            "processed": True,
            "request_id": request_id,
            "status": "failed",
            "error": str(exc)[:500],
        }