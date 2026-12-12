
"""Shared, non-candidate Firestore records for discovery and opportunity intelligence.

Candidate decisions never live in these collections; they belong beneath
users/{uid}.
"""

from __future__ import annotations

import base64
import json
import re
import uuid

from datetime import datetime, timezone
from hashlib import sha256

from google.cloud import firestore

from app.services.intelligence.globalization import (
    normalize_country,
    normalize_currency,
)


def now():
    return datetime.now(timezone.utc)


def stable_hash(value):
    raw = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode()

    return sha256(raw).hexdigest()


class SharedOpportunityStore:
    """Canonical opportunity records, sources, employers and discovery history."""

    def __init__(self, db):
        self.db = db

    def _col(self, name):
        return self.db.collection(name)

    def upsert_employer(
        self,
        *,
        name,
        canonical_key,
        website="",
        careers_url="",
    ):
        ref = self._col("employers").document(canonical_key)
        snapshot = ref.get()
        stamp = now()

        data = {
            "name": name[:240],
            "canonical_key": canonical_key,
            "website": website,
            "careers_url": careers_url,
            "updated_at": stamp,
        }

        if snapshot.exists:
            ref.set(data, merge=True)
        else:
            ref.create({
                **data,
                "created_at": stamp,
            })

        return {
            "id": canonical_key,
            **data,
        }

    def upsert_opportunity(
        self,
        *,
        canonical_key,
        payload,
        source,
    ):
        ref = self._col("opportunities").document(canonical_key)
        snapshot = ref.get()
        stamp = now()

        clean = {
            key: value
            for key, value in payload.items()
            if key not in {
                "owner_uid",
                "created_at",
                "updated_at",
                "id",
            }
        }

        # Preserve raw source geography while adding normalized,
        # explicitly evidenced country/currency metadata.
        # Never infer country eligibility.
        geography = dict(clean.get("geography") or {})

        geography.setdefault(
            "location_text",
            str(clean.get("location") or ""),
        )
        geography.setdefault("country_codes", [])
        geography.setdefault("eligible_country_codes", [])
        geography.setdefault("eligibility_status", "unknown")

        if geography.get("country") or geography.get("country_code"):
            country_name, country_code = normalize_country(
                geography.get("country")
                or geography.get("country_code")
            )

            if (
                geography.get("country_code")
                and str(geography["country_code"]).upper()
                != country_code
            ):
                raise ValueError(
                    "Geography country and country_code do not match"
                )

            geography["country"] = country_name
            geography["country_code"] = country_code

        for field in (
            "country_codes",
            "eligible_country_codes",
        ):
            normalized = []

            for item in geography.get(field) or []:
                _, code = normalize_country(str(item))

                if code and code not in normalized:
                    normalized.append(code)

            geography[field] = normalized

        if geography.get("eligibility_status") not in {
            "unknown",
            "explicitly_eligible",
            "explicitly_restricted",
            "worldwide_claimed_unverified",
        }:
            geography["eligibility_status"] = "unknown"

        clean["geography"] = geography

        compensation = dict(clean.get("compensation") or {})

        if compensation.get("currency"):
            compensation["currency"] = normalize_currency(
                compensation["currency"]
            )

        if compensation:
            clean["compensation"] = compensation

        # Search tokens are deliberately simple exact tokens.
        # Firestore is not a full-text engine.
        searchable = " ".join(
            str(clean.get(key) or "")
            for key in (
                "title",
                "company",
                "location",
                "description",
                "source",
            )
        )

        clean["search_tokens"] = sorted(
            set(
                re.findall(
                    r"[a-z0-9]{2,}",
                    searchable.casefold(),
                )
            )
        )[:400]

        digest = stable_hash(clean)

        source_id = stable_hash({
            "canonical_key": canonical_key,
            "source": source.get("source"),
            "url": source.get("url"),
        })[:40]

        source_ref = self._col(
            "opportunity_sources"
        ).document(source_id)

        source_snapshot = source_ref.get()

        if not source_snapshot.exists:
            source_ref.create({
                "opportunity_id": canonical_key,
                "source": source,
                "first_observed_at": stamp,
                "last_observed_at": stamp,
                "observation_count": 1,
            })
        else:
            source_ref.set(
                {
                    "last_observed_at": stamp,
                    "observation_count": (
                        int(
                            (source_snapshot.to_dict() or {}).get(
                                "observation_count",
                                0,
                            )
                        ) + 1
                    ),
                },
                merge=True,
            )

        # Immutable content observations support historical
        # coverage and change measurement.
        observation_id = stable_hash({
            "source_ref": source_id,
            "content_hash": digest,
        })[:40]

        observation_ref = self._col(
            "opportunity_observations"
        ).document(observation_id)

        if not observation_ref.get().exists:
            observation_ref.create({
                "opportunity_id": canonical_key,
                "source_reference_id": source_id,
                "source": source,
                "content_hash": digest,
                "observed_at": stamp,
                "title": str(clean.get("title") or "")[:500],
                "company": str(clean.get("company") or "")[:300],
                "location": str(clean.get("location") or "")[:500],
                "canonical_url": str(
                    clean.get("canonical_url")
                    or clean.get("url")
                    or ""
                )[:2000],
            })

        if snapshot.exists:
            old = snapshot.to_dict() or {}

            prior_hash = old.get("content_hash")
            first_seen = (
                old.get("first_seen_at")
                or old.get("created_at")
                or stamp
            )

            source_names = sorted(
                set(old.get("source_names") or [])
                | {str(source.get("source") or "unknown")}
            )

            ref.set(
                {
                    **clean,
                    "canonical_key": canonical_key,
                    "content_hash": digest,
                    "content_changed_at": (
                        stamp
                        if prior_hash and prior_hash != digest
                        else old.get("content_changed_at")
                    ),
                    "first_seen_at": first_seen,
                    "last_seen_at": stamp,
                    "updated_at": stamp,
                    "source_count": (
                        int(old.get("source_count", 0))
                        + (0 if source_snapshot.exists else 1)
                    ),
                    "source_names": source_names,
                    "active": True,
                },
                merge=True,
            )

        else:
            ref.create({
                **clean,
                "canonical_key": canonical_key,
                "content_hash": digest,
                "created_at": stamp,
                "first_seen_at": stamp,
                "updated_at": stamp,
                "last_seen_at": stamp,
                "content_changed_at": stamp,
                "source_count": 1,
                "source_names": [
                    str(source.get("source") or "unknown")
                ],
                "active": True,
                "lifecycle_status": "open_unverified",
            })

        return {
            "id": canonical_key,
            "content_hash": digest,
        }

    def get_opportunity(self, key):
        snapshot = self._col(
            "opportunities"
        ).document(key).get()

        return (
            {
                "id": snapshot.id,
                **(snapshot.to_dict() or {}),
            }
            if snapshot.exists
            else None
        )

    def list_opportunities(
        self,
        *,
        limit=100,
        active_only=True,
    ):
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")

        query = self._col("opportunities")

        if active_only:
            query = query.where("active", "==", True)

        query = (
            query
            .order_by(
                "updated_at",
                direction=firestore.Query.DESCENDING,
            )
            .limit(limit)
        )

        return [
            {
                "id": snapshot.id,
                **(snapshot.to_dict() or {}),
            }
            for snapshot in query.stream()
        ]

    def search_opportunities(
        self,
        *,
        limit=50,
        cursor=None,
        query=None,
        country_code=None,
        eligibility=None,
        active_only=True,
    ):
        """Indexed, cursor-paginated opportunity query.

        Search is exact-token, not fuzzy.
        """
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")

        query_ref = self._col("opportunities")

        if active_only:
            query_ref = query_ref.where("active", "==", True)

        if country_code:
            code = str(country_code).strip().upper()

            if not re.fullmatch(r"[A-Z]{2}", code):
                raise ValueError(
                    "country_code must be ISO alpha-2"
                )

            query_ref = query_ref.where(
                "geography.country_code",
                "==",
                code,
            )

        if eligibility:
            if eligibility not in {
                "likely",
                "restricted",
                "verify",
                "unknown",
                "unassessed",
            }:
                raise ValueError(
                    "unsupported eligibility filter"
                )

            query_ref = query_ref.where(
                "eligibility",
                "==",
                eligibility,
            )

        tokens = re.findall(
            r"[a-z0-9]{2,}",
            str(query or "").casefold(),
        )

        token = tokens[0] if tokens else None

        if token:
            query_ref = query_ref.where(
                "search_tokens",
                "array_contains",
                token,
            )

        query_ref = (
            query_ref
            .order_by(
                "updated_at",
                direction=firestore.Query.DESCENDING,
            )
            .order_by(
                "__name__",
                direction=firestore.Query.ASCENDING,
            )
        )

        if cursor:
            try:
                padded_cursor = str(cursor) + (
                    "=" * ((4 - len(str(cursor)) % 4) % 4)
                )

                raw = base64.urlsafe_b64decode(
                    padded_cursor
                ).decode()

                document_id = raw.split("|", 1)[0]

                snapshot = (
                    self._col("opportunities")
                    .document(document_id)
                    .get()
                )

                if not snapshot.exists:
                    raise ValueError(
                        "cursor document no longer exists"
                    )

                query_ref = query_ref.start_after(snapshot)

            except Exception as exc:
                raise ValueError(
                    "invalid or expired opportunity cursor"
                ) from exc

        documents = list(
            query_ref.limit(limit + 1).stream()
        )

        has_more = len(documents) > limit
        documents = documents[:limit]

        rows = [
            {
                "id": document.id,
                **(document.to_dict() or {}),
            }
            for document in documents
        ]

        next_cursor = (
            base64.urlsafe_b64encode(
                (documents[-1].id + "|").encode()
            ).decode().rstrip("=")
            if has_more and documents
            else None
        )

        return {
            "items": rows,
            "next_cursor": next_cursor,
            "has_more": has_more,
            "page_size": len(rows),
            "search_mode": "exact_token" if token else "none",
        }

    def record_verification(self, opportunity_id, result):
        ref = self._col(
            "opportunity_verifications"
        ).document(uuid.uuid4().hex)

        row = {
            "opportunity_id": opportunity_id,
            "result": result,
            "recorded_at": now(),
        }

        ref.create(row)

        return ref.id

    def start_discovery(self, source_names):
        ref = self._col(
            "discovery_runs"
        ).document(uuid.uuid4().hex)

        ref.create({
            "status": "running",
            "sources": list(source_names),
            "started_at": now(),
            "indexed_count": 0,
            "error_count": 0,
        })

        return ref.id

    def finish_discovery(
        self,
        run_id,
        *,
        indexed_count,
        error_count=0,
        errors=None,
    ):
        self._col("discovery_runs").document(run_id).update({
            "status": (
                "complete"
                if not error_count
                else "complete_with_errors"
            ),
            "indexed_count": int(indexed_count),
            "error_count": int(error_count),
            "errors": (errors or [])[:100],
            "finished_at": now(),
        })

    def fail_discovery(self, run_id, error):
        self._col("discovery_runs").document(run_id).set(
            {
                "status": "failed",
                "error": str(error)[:2000],
                "finished_at": now(),
            },
            merge=True,
        )

    def recent_discovery_runs(self, limit=20):
        return [
            {
                "id": snapshot.id,
                **(snapshot.to_dict() or {}),
            }
            for snapshot in (
                self._col("discovery_runs")
                .order_by(
                    "started_at",
                    direction=firestore.Query.DESCENDING,
                )
                .limit(min(max(limit, 1), 100))
                .stream()
            )
        ]


class FirestoreGmailRepository:
    """Per-user encrypted Gmail credentials and append-only send records."""

    def __init__(self, db, uid):
        if not uid:
            raise ValueError("uid is required")

        self.db = db
        self.root = db.collection("users").document(uid)
        self.uid = uid

    def save_connection(
        self,
        encrypted_token,
        email,
        scopes,
        expires_at,
    ):
        self.root.collection("integrations").document("gmail").set(
            {
                "owner_uid": self.uid,
                "provider": "gmail",
                "email": email,
                "encrypted_token": encrypted_token,
                "scopes": list(scopes),
                "expires_at": expires_at,
                "status": "connected",
                "provider_revocation": "not_requested",
                "revocation_request_id": None,
                "updated_at": now(),
            },
            merge=True,
        )

    def connection(self):
        snapshot = (
            self.root
            .collection("integrations")
            .document("gmail")
            .get()
        )

        if not snapshot.exists:
            return None

        data = snapshot.to_dict() or {}

        if data.get("owner_uid") != self.uid:
            return None

        return data

    def reserve_send(self, idempotency_key, record):
        """Atomically reserve a send key before calling Gmail.

        Uncertain sends remain blocked until explicitly resolved.
        """
        if (
            not idempotency_key
            or len(idempotency_key) > 180
            or not re.fullmatch(
                r"[A-Za-z0-9._:-]+",
                idempotency_key,
            )
        ):
            raise ValueError(
                "A bounded URL-safe idempotency key is required"
            )

        ref = self.root.collection(
            "email_send_idempotency"
        ).document(idempotency_key)

        transaction = self.db.transaction()

        @firestore.transactional
        def reserve(tx):
            snapshot = ref.get(transaction=tx)

            if snapshot.exists:
                return False, snapshot.to_dict() or {}

            payload = {
                **record,
                "owner_uid": self.uid,
                "status": "sending",
                "idempotency_key": idempotency_key,
                "created_at": now(),
            }

            tx.create(ref, payload)

            return True, payload

        return reserve(transaction)

    def reserve_approved_application_send(
        self,
        idempotency_key,
        record,
        application_id,
        revision_id,
        revision_hash,
        to,
        subject,
        body,
    ):
        """Verify the current approved revision and reserve its one-time send."""
        if (
            not idempotency_key
            or len(idempotency_key) > 180
            or not re.fullmatch(
                r"[A-Za-z0-9._:-]+",
                idempotency_key,
            )
        ):
            raise ValueError(
                "A bounded URL-safe idempotency key is required"
            )

        app_ref = (
            self.root
            .collection("applications")
            .document(application_id)
        )

        revision_ref = (
            app_ref
            .collection("versions")
            .document(revision_id)
        )

        send_ref = (
            self.root
            .collection("email_send_idempotency")
            .document(idempotency_key)
        )

        transaction = self.db.transaction()

        @firestore.transactional
        def reserve(tx):
            app = app_ref.get(transaction=tx)
            revision = revision_ref.get(transaction=tx)
            existing = send_ref.get(transaction=tx)

            if existing.exists:
                return False, existing.to_dict() or {}

            if (
                not app.exists
                or (app.to_dict() or {}).get("owner_uid") != self.uid
                or not revision.exists
            ):
                raise ValueError(
                    "Application revision is no longer available"
                )

            application = app.to_dict() or {}
            version = revision.to_dict() or {}
            payload = version.get("payload") or {}

            if (
                application.get("studio_stage") != "ready"
                or application.get("approval_status") != "approved"
                or application.get("current_revision_id") != revision_id
                or application.get("approved_revision_id") != revision_id
                or application.get("approved_revision_hash") != revision_hash
                or version.get("payload_sha256") != revision_hash
            ):
                raise ValueError(
                    "The exact current application revision "
                    "is not approved and Ready"
                )

            if (
                str(payload.get("recipient", "")).strip().casefold()
                != to.strip().casefold()
                or payload.get("email_subject") != subject
                or payload.get("email_body") != body
            ):
                raise ValueError(
                    "Recipient, subject and body do not match "
                    "the approved revision"
                )

            value = {
                **record,
                "owner_uid": self.uid,
                "status": "sending",
                "idempotency_key": idempotency_key,
                "created_at": now(),
                "application_id": application_id,
                "revision_id": revision_id,
                "revision_hash": revision_hash,
            }

            tx.create(send_ref, value)

            return True, value

        return reserve(transaction)

    def finish_send(self, idempotency_key, changes):
        ref = (
            self.root
            .collection("email_send_idempotency")
            .document(idempotency_key)
        )

        event_ref = (
            self.root
            .collection("email_send_records")
            .document(uuid.uuid4().hex)
        )

        transaction = self.db.transaction()
        stamp = now()

        @firestore.transactional
        def finish(tx):
            snapshot = ref.get(transaction=tx)

            if (
                not snapshot.exists
                or (snapshot.to_dict() or {}).get("owner_uid")
                != self.uid
            ):
                raise KeyError("Send reservation not found")

            tx.update(
                ref,
                {
                    **changes,
                    "updated_at": stamp,
                },
            )

            tx.create(
                event_ref,
                {
                    **changes,
                    "owner_uid": self.uid,
                    "idempotency_key": idempotency_key,
                    "created_at": stamp,
                },
            )

        finish(transaction)

    def append_send(self, record):
        ref = (
            self.root
            .collection("email_send_records")
            .document(uuid.uuid4().hex)
        )

        ref.create({
            **record,
            "owner_uid": self.uid,
            "created_at": now(),
        })

        return ref.id

    def list_sends(self, limit=50):
        query = (
            self.root
            .collection("email_send_records")
            .order_by(
                "created_at",
                direction=firestore.Query.DESCENDING,
            )
            .limit(min(max(limit, 1), 100))
        )

        return [
            {
                "id": snapshot.id,
                **(snapshot.to_dict() or {}),
            }
            for snapshot in query.stream()
            if (snapshot.to_dict() or {}).get("owner_uid") == self.uid
        ]
