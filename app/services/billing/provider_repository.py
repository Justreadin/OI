
"""Firestore persistence for payment-provider checkouts and webhooks.

This repository owns:
- Provider checkout session records.
- Provider reference lookup.
- Checkout lifecycle state.
- Idempotent webhook event claims.
- Webhook processing leases and completion records.

It does not verify webhook signatures or grant subscription entitlements.
Those responsibilities belong to the provider webhook service.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from google.cloud import firestore


CHECKOUT_COLLECTION = "billing_checkout_sessions"
WEBHOOK_COLLECTION = "billing_webhook_events"

DEFAULT_CHECKOUT_TTL_HOURS = 24
DEFAULT_WEBHOOK_LEASE_SECONDS = 120

CHECKOUT_STATES = {
    "pending",
    "completed",
    "expired",
    "failed",
    "cancelled",
}

WEBHOOK_STATES = {
    "processing",
    "processed",
    "failed",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _safe_component(value: str) -> str:
    """Create a stable Firestore document ID component."""

    return re.sub(
        r"[^a-zA-Z0-9_-]",
        "_",
        value.strip(),
    )[:80]


def _hash(value: str) -> str:
    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


def _provider_reference_id(
    provider: str,
    reference: str,
) -> str:
    return _hash(f"{provider}:{reference}")


def _webhook_event_id(
    provider: str,
    event_key: str,
) -> str:
    return _hash(f"{provider}:{event_key}")


class BillingProviderRepository:
    """Persistence operations for provider checkout and webhook state."""

    def __init__(self, db):
        self.db = db

    # ---------------------------------------------------------
    # Collection references
    # ---------------------------------------------------------

    def checkout_ref(self, provider: str, reference: str):
        document_id = _provider_reference_id(
            provider,
            reference,
        )

        return (
            self.db.collection(CHECKOUT_COLLECTION)
            .document(document_id)
        )

    def webhook_ref(self, provider: str, event_key: str):
        document_id = _webhook_event_id(
            provider,
            event_key,
        )

        return (
            self.db.collection(WEBHOOK_COLLECTION)
            .document(document_id)
        )

    def user_ref(self, uid: str):
        return self.db.collection("users").document(uid)

    def subscription_ref(self, uid: str):
        return (
            self.user_ref(uid)
            .collection("billing")
            .document("subscription")
        )

    # ---------------------------------------------------------
    # Checkout persistence
    # ---------------------------------------------------------

    def save_checkout_session(
        self,
        *,
        uid: str,
        provider: str,
        provider_reference: str,
        checkout_url: str,
        plan_id: str,
        billing_interval: str,
        billing_country: str | None,
        billing_region: str,
        currency: str,
        price_amount: int | float,
        pricing_version: str,
        provider_status: str | None = None,
        expires_in_hours: int = DEFAULT_CHECKOUT_TTL_HOURS,
        metadata: dict[str, Any] | None = None,
    ) -> dict:
        """Persist a provider checkout after successful initialization.

        The provider/reference combination is unique. Repeated writes for
        the same checkout return the existing record if it belongs to the
        same user and has matching plan details.
        """

        if not uid:
            raise ValueError("uid is required")

        if provider not in {"paddle", "paystack"}:
            raise ValueError("Unsupported payment provider")

        if not provider_reference:
            raise ValueError("provider_reference is required")

        if not checkout_url:
            raise ValueError("checkout_url is required")

        if plan_id not in {"plus", "pro"}:
            raise ValueError("Unsupported plan_id")

        if billing_interval not in {
            "monthly",
            "quarterly",
            "annual",
        }:
            raise ValueError("Unsupported billing interval")

        if expires_in_hours <= 0:
            raise ValueError("expires_in_hours must be positive")

        now = utcnow()
        expires_at = now + timedelta(
            hours=expires_in_hours
        )

        ref = self.checkout_ref(
            provider,
            provider_reference,
        )

        record = {
            "uid": uid,
            "provider": provider,
            "provider_reference": provider_reference,
            "checkout_url": checkout_url,
            "provider_status": provider_status,
            "plan_id": plan_id,
            "billing_interval": billing_interval,
            "billing_country": billing_country,
            "billing_region": billing_region,
            "currency": currency,
            "price_amount": price_amount,
            "pricing_version": pricing_version,
            "status": "pending",
            "expires_at": expires_at,
            "metadata": metadata or {},
            "created_at": now,
            "updated_at": now,
        }

        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            snapshot = ref.get(transaction=tx)

            if snapshot.exists:
                existing = snapshot.to_dict() or {}

                immutable_fields = (
                    "uid",
                    "provider",
                    "provider_reference",
                    "plan_id",
                    "billing_interval",
                    "pricing_version",
                )

                for field in immutable_fields:
                    if existing.get(field) != record.get(field):
                        raise ValueError(
                            "Provider reference is already associated "
                            f"with a different checkout: {field}"
                        )

                return existing, False

            tx.create(ref, record)
            return record, True

        saved, created = apply(transaction)

        return {
            **saved,
            "created": created,
            "checkout_id": ref.id,
        }

    def get_checkout(
        self,
        provider: str,
        provider_reference: str,
    ) -> dict | None:
        """Retrieve a checkout using its provider reference."""

        if not provider or not provider_reference:
            return None

        snapshot = self.checkout_ref(
            provider,
            provider_reference,
        ).get()

        if not snapshot.exists:
            return None

        return {
            **(snapshot.to_dict() or {}),
            "checkout_id": snapshot.id,
        }

    def get_checkout_for_user(
        self,
        *,
        uid: str,
        provider: str,
        provider_reference: str,
    ) -> dict | None:
        """Retrieve a checkout only if it belongs to the supplied user."""

        checkout = self.get_checkout(
            provider,
            provider_reference,
        )

        if not checkout or checkout.get("uid") != uid:
            return None

        return checkout

    def update_checkout_status(
        self,
        *,
        provider: str,
        provider_reference: str,
        status: str,
        provider_status: str | None = None,
        provider_subscription_id: str | None = None,
        failure_reason: str | None = None,
        additional_data: dict[str, Any] | None = None,
    ) -> dict | None:
        """Update checkout lifecycle state transactionally."""

        if status not in CHECKOUT_STATES:
            raise ValueError("Invalid checkout status")

        ref = self.checkout_ref(
            provider,
            provider_reference,
        )

        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            snapshot = ref.get(transaction=tx)

            if not snapshot.exists:
                return None

            existing = snapshot.to_dict() or {}

            current_status = existing.get("status")

            # A completed checkout must never be downgraded by a
            # later asynchronous cancellation or failure notification.
            if current_status == "completed" and status != "completed":
                return existing

            updates = {
                "status": status,
                "updated_at": utcnow(),
            }

            if provider_status is not None:
                updates["provider_status"] = provider_status

            if provider_subscription_id is not None:
                updates["provider_subscription_id"] = (
                    provider_subscription_id
                )

            if failure_reason is not None:
                updates["failure_reason"] = failure_reason[:1000]

            if additional_data:
                updates["provider_data"] = additional_data

            tx.set(ref, updates, merge=True)

            return {
                **existing,
                **updates,
            }

        return apply(transaction)

    def update_checkout_status_for_webhook(
        self,
        *,
        provider: str,
        provider_reference: str,
        event_key: str,
        lease_token: str,
        status: str,
        event_time: datetime | None = None,
        provider_status: str | None = None,
        provider_subscription_id: str | None = None,
        failure_reason: str | None = None,
        additional_data: dict[str, Any] | None = None,
    ) -> dict:
        """Update a checkout only while the calling webhook owns its lease.

        The event claim and checkout record are read and validated in the
        same Firestore transaction. This prevents a worker whose lease has
        expired or been reclaimed from changing checkout state. Provider
        event timestamps also prevent an older delivery from overwriting a
        newer checkout update.
        """

        if provider not in {"paddle", "paystack"}:
            raise ValueError("Unsupported payment provider")
        if not provider_reference:
            raise ValueError("provider_reference is required")
        if not event_key:
            raise ValueError("event_key is required")
        if not lease_token:
            raise ValueError("lease_token is required")
        if status not in CHECKOUT_STATES:
            raise ValueError("Invalid checkout status")

        event_ref = self.webhook_ref(provider, event_key)
        checkout_ref = self.checkout_ref(provider, provider_reference)
        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            # All transaction reads must occur before any writes.
            event_snapshot = event_ref.get(transaction=tx)
            checkout_snapshot = checkout_ref.get(transaction=tx)

            if not event_snapshot.exists:
                return {"status": "rejected", "reason": "webhook_claim_missing"}

            claim = event_snapshot.to_dict() or {}
            now = utcnow()
            lease_until = claim.get("lease_until")

            if (
                claim.get("status") != "processing"
                or claim.get("lease_token") != lease_token
                or not lease_until
                or lease_until <= now
            ):
                return {"status": "rejected", "reason": "webhook_lease_not_owned"}

            if not checkout_snapshot.exists:
                return {"status": "not_found", "provider_reference": provider_reference}

            existing = checkout_snapshot.to_dict() or {}
            last_event_time = existing.get("provider_event_occurred_at")

            if (
                event_time is not None
                and last_event_time is not None
                and event_time < last_event_time
            ):
                return {
                    "status": "ignored",
                    "reason": "stale_provider_event",
                    "checkout_id": checkout_ref.id,
                }

            current_status = existing.get("status")

            # Once payment is confirmed, no later non-completion event may
            # downgrade the checkout lifecycle state.
            if current_status == "completed" and status != "completed":
                return {
                    "status": "ignored",
                    "reason": "checkout_already_completed",
                    "checkout_id": checkout_ref.id,
                }

            updates: dict[str, Any] = {
                "status": status,
                "updated_at": now,
                "provider_event_key_hash": _hash(event_key),
            }

            if event_time is not None:
                updates["provider_event_occurred_at"] = event_time
            if provider_status is not None:
                updates["provider_status"] = provider_status
            if provider_subscription_id is not None:
                updates["provider_subscription_id"] = provider_subscription_id
            if failure_reason is not None:
                updates["failure_reason"] = failure_reason[:1000]
            if additional_data:
                updates["provider_data"] = additional_data

            tx.set(checkout_ref, updates, merge=True)

            return {
                "status": "updated",
                "checkout_id": checkout_ref.id,
                "provider_reference": provider_reference,
                "checkout_status": status,
            }

        return apply(transaction)

    # ---------------------------------------------------------
    # Webhook event idempotency
    # ---------------------------------------------------------

    def claim_webhook_event(
        self,
        *,
        provider: str,
        event_key: str,
        event_type: str,
        payload_hash: str,
        lease_seconds: int = DEFAULT_WEBHOOK_LEASE_SECONDS,
    ) -> dict:
        """Claim an event for processing.

        Returns one of:
        - claimed: this invocation owns the processing lease.
        - already_processed: the event was previously completed.
        - processing: another invocation currently owns a valid lease.

        Failed events and events with expired leases can be reclaimed.
        """

        if provider not in {"paddle", "paystack"}:
            raise ValueError("Unsupported payment provider")

        if not event_key:
            raise ValueError("event_key is required")

        if not event_type:
            raise ValueError("event_type is required")

        if not payload_hash:
            raise ValueError("payload_hash is required")

        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive")

        ref = self.webhook_ref(
            provider,
            event_key,
        )

        now = utcnow()
        lease_until = now + timedelta(
            seconds=lease_seconds
        )
        # Each successful claim receives a unique fencing token. A worker
        # whose lease expires cannot complete or fail a later worker's claim.
        lease_token = secrets.token_urlsafe(32)

        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            snapshot = ref.get(transaction=tx)

            if snapshot.exists:
                existing = snapshot.to_dict() or {}

                existing_hash = existing.get("payload_hash")

                if (
                    existing_hash
                    and existing_hash != payload_hash
                ):
                    raise ValueError(
                        "Webhook event key was reused with a "
                        "different payload."
                    )

                status = existing.get("status")

                if status == "processed":
                    return {
                        "status": "already_processed",
                        "event_id": ref.id,
                        "attempts": existing.get("attempts", 0),
                    }

                current_lease = existing.get("lease_until")

                if (
                    status == "processing"
                    and current_lease
                    and current_lease > now
                ):
                    return {
                        "status": "processing",
                        "event_id": ref.id,
                        "lease_until": current_lease,
                        "attempts": existing.get("attempts", 0),
                    }

                attempts = int(
                    existing.get("attempts", 0) or 0
                ) + 1

                tx.set(
                    ref,
                    {
                        "provider": provider,
                        "event_key_hash": _hash(event_key),
                        "event_type": event_type,
                        "payload_hash": payload_hash,
                        "status": "processing",
                        "attempts": attempts,
                        "lease_until": lease_until,
                        "lease_token": lease_token,
                        "last_error": None,
                        "updated_at": now,
                    },
                    merge=True,
                )

                return {
                    "status": "claimed",
                    "event_id": ref.id,
                    "attempts": attempts,
                    "lease_until": lease_until,
                    "lease_token": lease_token,
                }

            tx.create(
                ref,
                {
                    "provider": provider,
                    "event_key_hash": _hash(event_key),
                    "event_type": event_type,
                    "payload_hash": payload_hash,
                    "status": "processing",
                    "attempts": 1,
                    "lease_until": lease_until,
                    "lease_token": lease_token,
                    "last_error": None,
                    "created_at": now,
                    "updated_at": now,
                },
            )

            return {
                "status": "claimed",
                "event_id": ref.id,
                "attempts": 1,
                "lease_until": lease_until,
                "lease_token": lease_token,
            }

        return apply(transaction)

    def complete_webhook_event(
        self,
        *,
        provider: str,
        event_key: str,
        lease_token: str,
        result: dict[str, Any] | None = None,
    ) -> bool:
        """Complete an event only while this invocation owns its live lease.

        The lease token fences off workers whose leases expired and were
        reclaimed by another delivery. The expiry check also prevents a
        worker from completing after its lease elapsed but before a reclaim.
        """

        if not lease_token:
            raise ValueError("lease_token is required")

        ref = self.webhook_ref(
            provider,
            event_key,
        )

        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            snapshot = ref.get(transaction=tx)

            if not snapshot.exists:
                return False

            existing = snapshot.to_dict() or {}

            if existing.get("status") != "processing":
                return False

            if existing.get("lease_token") != lease_token:
                return False

            now = utcnow()
            lease_until = existing.get("lease_until")

            if not lease_until or lease_until <= now:
                return False

            tx.set(
                ref,
                {
                    "status": "processed",
                    "processed_at": now,
                    "lease_until": None,
                    "lease_token": None,
                    "last_error": None,
                    "result": result or {},
                    "updated_at": now,
                },
                merge=True,
            )

            return True

        return apply(transaction)

    def fail_webhook_event(
        self,
        *,
        provider: str,
        event_key: str,
        lease_token: str,
        error: str,
    ) -> bool:
        """Release a failed event only when this invocation owns its lease."""

        if not lease_token:
            raise ValueError("lease_token is required")

        ref = self.webhook_ref(
            provider,
            event_key,
        )

        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            snapshot = ref.get(transaction=tx)

            if not snapshot.exists:
                return False

            existing = snapshot.to_dict() or {}

            if existing.get("status") != "processing":
                return False

            if existing.get("lease_token") != lease_token:
                return False

            now = utcnow()
            lease_until = existing.get("lease_until")

            if not lease_until or lease_until <= now:
                return False

            tx.set(
                ref,
                {
                    "status": "failed",
                    "lease_until": None,
                    "lease_token": None,
                    "last_error": error[:2000],
                    "failed_at": now,
                    "updated_at": now,
                },
                merge=True,
            )

            return True

        return apply(transaction)

    # ---------------------------------------------------------
    # Atomic subscription event application
    # ---------------------------------------------------------

    def apply_subscription_webhook_event(
        self,
        *,
        uid: str,
        provider: str,
        event_key: str,
        lease_token: str,
        state: dict[str, Any],
        event_time: datetime | None,
    ) -> dict:
        """Apply a subscription event only under its live webhook lease.

        The subscription document and webhook claim are read and validated
        in one Firestore transaction. This fences expired workers and makes
        event-time ordering atomic with the subscription update.
        """

        if not uid:
            raise ValueError("uid is required")
        if provider not in {"paddle", "paystack"}:
            raise ValueError("Unsupported payment provider")
        if not event_key:
            raise ValueError("event_key is required")
        if not lease_token:
            raise ValueError("lease_token is required")

        subscription_ref = self.subscription_ref(uid)
        event_ref = self.webhook_ref(provider, event_key)
        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            # Firestore transactions require reads before writes.
            event_snapshot = event_ref.get(transaction=tx)
            subscription_snapshot = subscription_ref.get(transaction=tx)

            if not event_snapshot.exists:
                return {"status": "rejected", "reason": "webhook_claim_missing"}

            claim = event_snapshot.to_dict() or {}
            now = utcnow()
            lease_until = claim.get("lease_until")

            if (
                claim.get("status") != "processing"
                or claim.get("lease_token") != lease_token
                or not lease_until
                or lease_until <= now
            ):
                return {"status": "rejected", "reason": "webhook_lease_not_owned"}

            current = subscription_snapshot.to_dict() or {}
            last_event_time = current.get("provider_event_occurred_at")
            last_event_provider = (
                current.get("provider_event_provider")
                or current.get("provider")
            )

            # Event clocks are comparable only within the same provider.
            # A legitimate provider migration must not be rejected because
            # the previous provider's timestamp happens to be later.
            if (
                last_event_provider == provider
                and event_time is not None
                and last_event_time is not None
                and event_time < last_event_time
            ):
                return {"status": "ignored", "reason": "stale_provider_event"}

            updates = dict(state)
            if event_time is not None:
                updates["provider_event_occurred_at"] = event_time
                updates["provider_event_provider"] = provider

            updates["updated_at"] = now
            tx.set(subscription_ref, updates, merge=True)

            saved = {**current, **updates}
            return {
                "status": "synchronized",
                "uid": uid,
                "subscription_status": saved.get("status"),
                "plan_id": saved.get("plan_id"),
            }

        return apply(transaction)

    # ---------------------------------------------------------
    # Provider subscription references
    # ---------------------------------------------------------

    def save_provider_subscription(
        self,
        *,
        uid: str,
        provider: str,
        provider_customer_id: str | None,
        provider_subscription_id: str,
        plan_id: str,
        billing_interval: str,
        billing_country: str | None,
        billing_region: str,
        currency: str,
        price_amount: int | float,
        pricing_version: str,
        provider_status: str,
        event_key: str,
        lease_token: str,
        event_time: datetime | None = None,
        pending: bool = False,
    ) -> dict:
        """Persist provider subscription identifiers under a webhook lease.

        This method deliberately requires the event key and lease token.
        It cannot be used as an unfenced webhook write. Set ``pending=True``
        when recording a provider subscription before successful payment;
        this records identifiers only and does not grant entitlements.
        """

        if not uid:
            raise ValueError("uid is required")
        if provider not in {"paddle", "paystack"}:
            raise ValueError("Unsupported payment provider")
        if not provider_subscription_id:
            raise ValueError("provider_subscription_id is required")
        if plan_id not in {"plus", "pro"}:
            raise ValueError("Unsupported plan")

        state = {"provider": provider}

        if pending:
            state.update({
                "pending_provider_subscription_id": provider_subscription_id,
                "pending_provider_status": provider_status,
            })
            if provider_customer_id is not None:
                state["pending_provider_customer_id"] = provider_customer_id
        else:
            state.update({
                "provider_subscription_id": provider_subscription_id,
                "provider_status": provider_status,
            })
            if provider_customer_id is not None:
                state["provider_customer_id"] = provider_customer_id

        if not pending:
            state.update({
                "plan_id": plan_id,
                "billing_interval": billing_interval,
                "billing_country": billing_country,
                "billing_region": billing_region,
                "currency": currency,
                "price_amount": price_amount,
                "pricing_version": pricing_version,
            })

        result = self.apply_subscription_webhook_event(
            uid=uid,
            provider=provider,
            event_key=event_key,
            lease_token=lease_token,
            state=state,
            event_time=event_time,
        )

        if result.get("status") == "rejected":
            raise ValueError(
                "Provider subscription update rejected: webhook lease is not owned."
            )

        return result

    def get_subscription(self, uid: str) -> dict | None:
        snapshot = self.subscription_ref(uid).get()

        if not snapshot.exists:
            return None

        return snapshot.to_dict()
