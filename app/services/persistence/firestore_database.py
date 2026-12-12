
"""Native Firestore database access for Vardinal.

Firestore is the application's primary persistence layer.

Firebase Admin initialization and authentication are managed by
app.core.firebase. This module provides Firestore client access and
small persistence utilities.

Domain-specific data operations belong in repository modules.
This module deliberately contains no ORM or SQLAlchemy compatibility layer.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.core.firebase import firebase_app


@lru_cache(maxsize=1)
def get_firestore_client():
    """Return the cached Firestore client for the Firebase application."""

    from firebase_admin import firestore

    return firestore.client(app=firebase_app())


def get_collection(collection_name: str):
    """Return a Firestore collection reference."""

    if not collection_name or not collection_name.strip():
        raise ValueError("A Firestore collection name is required.")

    return get_firestore_client().collection(collection_name)


def get_document(collection_name: str, document_id: str):
    """Return a Firestore document reference."""

    if not document_id or not str(document_id).strip():
        raise ValueError("A Firestore document ID is required.")

    return get_collection(collection_name).document(str(document_id))


def get_workspace_document(
    collection: str,
    document_id: str,
    default: Any = None,
) -> Any:
    """Retrieve a workspace document or return the supplied default."""

    snapshot = get_document(collection, document_id).get()

    if not snapshot.exists:
        return default

    return snapshot.to_dict()


def set_workspace_document(
    collection: str,
    document_id: str,
    value: dict[str, Any],
    *,
    merge: bool = False,
) -> dict[str, Any]:
    """Create or update a workspace document."""

    if not isinstance(value, dict):
        raise TypeError("Firestore document data must be a dictionary.")

    get_document(collection, document_id).set(
        value,
        merge=merge,
    )

    return value


def delete_workspace_document(
    collection: str,
    document_id: str,
) -> None:
    """Delete a workspace document."""

    get_document(collection, document_id).delete()


def run_transaction(callback, *, max_attempts: int = 5):
    """Execute a callback inside a Firestore transaction.

    The callback receives the transaction object and should perform
    transaction-aware reads and writes.

    Firestore may retry the callback when a transaction encounters
    contention. Keep external side effects outside the callback.
    """

    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1.")

    from google.cloud import firestore as google_firestore

    client = get_firestore_client()

    @google_firestore.transactional
    def execute(transaction):
        return callback(transaction)

    transaction = client.transaction(max_attempts=max_attempts)

    return execute(transaction)


def commit_batch(
    operations: list[dict[str, Any]],
) -> int:
    """Commit a collection of native Firestore batch operations.

    Supported operation shapes:

        {"operation": "set", "collection": "...", "document_id": "...", "data": {...}}
        {"operation": "update", "collection": "...", "document_id": "...", "data": {...}}
        {"operation": "delete", "collection": "...", "document_id": "..."}

    Firestore batches support at most 500 writes.
    """

    if not operations:
        return 0

    if len(operations) > 500:
        raise ValueError(
            "A Firestore batch cannot contain more than 500 operations."
        )

    client = get_firestore_client()
    batch = client.batch()

    for item in operations:
        operation = item.get("operation")
        reference = get_document(
            item.get("collection", ""),
            item.get("document_id", ""),
        )

        if operation == "set":
            data = item.get("data")

            if not isinstance(data, dict):
                raise TypeError("Set operations require dictionary data.")

            batch.set(
                reference,
                data,
                merge=bool(item.get("merge", False)),
            )

        elif operation == "update":
            data = item.get("data")

            if not isinstance(data, dict):
                raise TypeError("Update operations require dictionary data.")

            batch.update(reference, data)

        elif operation == "delete":
            batch.delete(reference)

        else:
            raise ValueError(
                f"Unsupported Firestore batch operation: {operation!r}"
            )

    batch.commit()

    return len(operations)
