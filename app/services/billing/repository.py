
"""Firestore persistence for billing state, quota counters and access codes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def utcnow():
    return datetime.now(timezone.utc)


def _as_utc(value):
    if not isinstance(value, datetime):
        return None

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


class BillingRepository:
    def __init__(self, db):
        self.db = db

    def user_ref(self, uid: str):
        return self.db.collection("users").document(uid)

    def subscription_ref(self, uid: str):
        return (
            self.user_ref(uid)
            .collection("billing")
            .document("subscription")
        )

    def get_subscription(self, uid: str) -> dict | None:
        snap = self.subscription_ref(uid).get()
        return snap.to_dict() if snap.exists else None

    def ensure_trial(
        self,
        uid: str,
        *,
        email: str | None = None,
        billing_timezone: str = "UTC",
    ) -> tuple[dict, bool]:
        user_ref = self.user_ref(uid)
        subscription_ref = self.subscription_ref(uid)

        from google.cloud import firestore

        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            user_snap = user_ref.get(transaction=tx)
            sub_snap = subscription_ref.get(transaction=tx)

            now = utcnow()
            existing = sub_snap.to_dict() if sub_snap.exists else None

            if existing:
                return existing, False

            user_data = user_snap.to_dict() if user_snap.exists else {}
            already_started = bool(
                user_data.get("billing_trial_started_at")
            )

            if already_started:
                state = {
                    "plan_id": None,
                    "status": "expired",
                    "trial_started_at": user_data.get(
                        "billing_trial_started_at"
                    ),
                    "trial_ends_at": user_data.get(
                        "billing_trial_ends_at"
                    ),
                    "created_at": now,
                    "updated_at": now,
                }

                tx.set(subscription_ref, state)
                return state, True

            from datetime import timedelta

            end = now + timedelta(days=7)

            state = {
                "plan_id": "trial",
                "status": "trialing",
                "trial_started_at": now,
                "trial_ends_at": end,
                "current_period_start": now,
                "current_period_end": end,
                "cancel_at_period_end": False,
                "billing_interval": None,
                "billing_country": None,
                "billing_region": None,
                "billing_timezone": billing_timezone or "UTC",
                "currency": None,
                "price_amount": None,
                "provider": None,
                "pricing_version": None,
                "email": email,
                "created_at": now,
                "updated_at": now,
            }

            tx.set(subscription_ref, state)

            tx.set(
                user_ref,
                {
                    "billing_trial_started_at": now,
                    "billing_trial_ends_at": end,
                    "billing_trial_used": True,
                },
                merge=True,
            )

            return state, True

        return apply(transaction)

    def set_subscription(
        self,
        uid: str,
        data: dict[str, Any],
        *,
        merge: bool = True,
    ):
        data = {
            **data,
            "updated_at": utcnow(),
        }

        self.subscription_ref(uid).set(
            data,
            merge=merge,
        )

        return self.get_subscription(uid)

    # ---------------------------------------------------------
    # Access codes
    # ---------------------------------------------------------

    def access_code_ref(self, code_hash: str):
        return (
            self.db.collection("billing_access_codes")
            .document(code_hash)
        )

    def create_access_code(
        self,
        code_hash: str,
        data: dict[str, Any],
    ):
        """Create a hashed access-code record. The plaintext is never stored."""

        self.access_code_ref(code_hash).create({
            **data,
            "code_hash": code_hash,
            "redemption_count": 0,
            "status": "active",
            "created_at": utcnow(),
            "updated_at": utcnow(),
        })

        return self.access_code_ref(code_hash).get().to_dict()

    def revoke_access_code(
        self,
        code_hash: str,
        *,
        revoked_by: str,
    ) -> bool:
        ref = self.access_code_ref(code_hash)
        snapshot = ref.get()

        if not snapshot.exists:
            return False

        data = snapshot.to_dict() or {}

        if data.get("status") != "active":
            return False

        ref.update({
            "status": "revoked",
            "revoked_at": utcnow(),
            "revoked_by": revoked_by,
            "updated_at": utcnow(),
        })

        return True

    def redeem_access_code(
        self,
        uid: str,
        code_hash: str,
    ) -> dict:
        """Atomically redeem a code and activate its subscription.

        The transaction:
        - validates code status, validity dates and global redemption limit;
        - prevents the same user redeeming the code more than once;
        - prevents an access code from replacing an active paid subscription;
        - writes the subscription and redemption record together.
        """

        from google.cloud import firestore

        code_ref = self.access_code_ref(code_hash)
        subscription_ref = self.subscription_ref(uid)
        redemption_ref = (
            code_ref.collection("redemptions")
            .document(uid)
        )

        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            # All reads happen before any writes.
            code_snap = code_ref.get(transaction=tx)
            redemption_snap = redemption_ref.get(transaction=tx)
            subscription_snap = subscription_ref.get(transaction=tx)

            if not code_snap.exists:
                return {"status": "invalid_code"}

            if redemption_snap.exists:
                return {"status": "already_redeemed"}

            code = code_snap.to_dict() or {}

            if code.get("status") != "active":
                if code.get("status") == "revoked":
                    return {"status": "revoked"}

                return {"status": "invalid_code"}

            now = utcnow()

            valid_from = _as_utc(code.get("valid_from"))
            expires_at = _as_utc(code.get("expires_at"))

            if valid_from and now < valid_from:
                return {"status": "not_yet_valid"}

            if expires_at and now >= expires_at:
                return {"status": "expired"}

            try:
                max_redemptions = int(
                    code.get("max_redemptions", 1)
                )
                redemption_count = int(
                    code.get("redemption_count", 0)
                )
                duration_days = int(code.get("duration_days", 0))
            except (TypeError, ValueError):
                return {"status": "invalid_code"}

            if (
                max_redemptions < 1
                or redemption_count >= max_redemptions
            ):
                return {"status": "redemption_limit_reached"}

            if duration_days < 1:
                return {"status": "invalid_code"}

            plan_id = str(code.get("plan_id") or "").strip()

            if plan_id not in {"plus", "pro"}:
                return {"status": "invalid_code"}

            existing = (
                subscription_snap.to_dict()
                if subscription_snap.exists
                else {}
            )

            existing_status = str(
                existing.get("status") or "none"
            ).lower()

            existing_provider = str(
                existing.get("provider") or ""
            ).lower()

            existing_plan = existing.get("plan_id")

            existing_end = _as_utc(
                existing.get("current_period_end")
            )

            # Do not replace an active subscription from a payment
            # provider with an access-code subscription.
            if (
                existing_provider != "access_code"
                and existing_status in {
                    "active",
                    "past_due",
                    "cancelled",
                }
                and (
                    existing_end is None
                    or existing_end > now
                )
            ):
                return {"status": "already_subscribed"}

            period_start = now

            # Multiple codes for the same plan extend an existing
            # access-code subscription instead of shortening it.
            if (
                existing_provider == "access_code"
                and existing_status == "active"
                and existing_end
                and existing_end > now
            ):
                if existing_plan != plan_id:
                    return {
                        "status": "different_access_code_plan_active"
                    }

                period_start = existing_end

            from datetime import timedelta

            period_end = period_start + timedelta(
                days=duration_days
            )

            subscription = {
                **existing,
                "plan_id": plan_id,
                "status": "active",
                "provider": "access_code",
                "billing_interval": "access_code",
                "current_period_start": period_start,
                "current_period_end": period_end,
                "cancel_at_period_end": False,
                "access_code_hash": code_hash,
                "access_code_redeemed_at": now,
                "access_code_duration_days": duration_days,
                "updated_at": now,
            }

            if not existing.get("created_at"):
                subscription["created_at"] = now

            redemption = {
                "owner_uid": uid,
                "code_hash": code_hash,
                "plan_id": plan_id,
                "duration_days": duration_days,
                "redeemed_at": now,
                "period_start": period_start,
                "period_end": period_end,
            }

            tx.set(
                subscription_ref,
                subscription,
                merge=False,
            )

            tx.set(
                redemption_ref,
                redemption,
                merge=False,
            )

            tx.set(
                code_ref,
                {
                    "redemption_count": redemption_count + 1,
                    "last_redeemed_at": now,
                    "updated_at": now,
                },
                merge=True,
            )

            return {
                "status": "redeemed",
                "plan_id": plan_id,
                "duration_days": duration_days,
                "period_start": period_start,
                "period_end": period_end,
            }

        return apply(transaction)

    # ---------------------------------------------------------
    # Usage counters
    # ---------------------------------------------------------

    def usage_ref(self, uid: str, key: str):
        return (
            self.user_ref(uid)
            .collection("billing_usage")
            .document(key)
        )

    def get_usage(self, uid: str, key: str) -> dict:
        snap = self.usage_ref(uid, key).get()
        return snap.to_dict() if snap.exists else {"used": 0}

    def consume(
        self,
        uid: str,
        *,
        key: str,
        resource: str,
        limit: int,
        period: str,
        resets_at: datetime | None,
    ) -> dict:
        """Atomically increment one period counter, refusing over-limit writes."""

        ref = self.usage_ref(uid, key)

        from google.cloud import firestore

        transaction = self.db.transaction()

        @firestore.transactional
        def apply(tx):
            snap = ref.get(transaction=tx)

            data = (
                snap.to_dict()
                if snap.exists
                else {"used": 0}
            )

            used = int(data.get("used", 0) or 0)

            if used >= limit:
                return {
                    "allowed": False,
                    "used": used,
                    "limit": limit,
                }

            now = utcnow()

            next_data = {
                "resource": resource,
                "period": period,
                "used": used + 1,
                "limit": limit,
                "resets_at": resets_at,
                "updated_at": now,
            }

            if not snap.exists:
                next_data["created_at"] = now

            tx.set(
                ref,
                next_data,
                merge=True,
            )

            return {
                "allowed": True,
                "used": used + 1,
                "limit": limit,
            }

        return apply(transaction)
