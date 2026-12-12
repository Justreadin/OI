
"""Billing domain services: trial lifecycle, pricing, access codes and quotas."""

from __future__ import annotations

import hashlib
import re
import secrets

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.billing.catalog import (
    LIMITS,
    RESOURCES,
    TRIAL_DAYS,
    catalog_for_country,
    resolve_price,
)
from app.services.billing.repository import BillingRepository


def _timezone(value: str | None):
    try:
        return ZoneInfo(value or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _as_utc(value):
    if not isinstance(value, datetime):
        return None

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def _effective_status(
    subscription: dict,
    now: datetime | None = None,
) -> dict:
    result = dict(subscription)
    now = now or datetime.now(timezone.utc)

    status = result.get("status", "none")

    if status == "trialing":
        end = _as_utc(result.get("trial_ends_at"))

        if end and end <= now:
            result["status"] = "expired"
            result["plan_id"] = None

    elif status == "cancelled":
        end = _as_utc(result.get("current_period_end"))

        if end and end <= now:
            result["status"] = "expired"
            result["plan_id"] = None

    elif (
        status == "active"
        and result.get("provider") == "access_code"
    ):
        # Access-code subscriptions have a finite validity period.
        # This does not change payment-provider subscription handling.
        end = _as_utc(result.get("current_period_end"))

        if end and end <= now:
            result["status"] = "expired"
            result["plan_id"] = None
            result["cancel_at_period_end"] = False

    return result


def _period_window(
    period: str,
    now: datetime,
    tz_name: str | None,
    trial_start=None,
    trial_end=None,
):
    if period == "trial":
        return trial_start, trial_end

    if period == "active":
        return None, None

    local = now.astimezone(_timezone(tz_name))

    if period == "day":
        start_local = local.replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        end_local = start_local + timedelta(days=1)

    else:
        start_local = local.replace(
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )

        if start_local.month == 12:
            end_local = start_local.replace(
                year=start_local.year + 1,
                month=1,
            )
        else:
            end_local = start_local.replace(
                month=start_local.month + 1,
            )

    return (
        start_local.astimezone(timezone.utc),
        end_local.astimezone(timezone.utc),
    )


def _usage_key(
    resource: str,
    period: str,
    start: datetime | None,
    trial_start=None,
):
    anchor = start or trial_start

    stamp = (
        anchor.astimezone(timezone.utc).strftime(
            "%Y%m%dT%H%M%SZ"
        )
        if anchor
        else "active"
    )

    return f"{resource}_{period}_{stamp}"


class AccessCodeError(Exception):
    """Expected access-code validation or redemption failure."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
    ):
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class BillingService:
    def __init__(self, db):
        self.db = db
        self.repo = BillingRepository(db)

    # ---------------------------------------------------------
    # Trial lifecycle
    # ---------------------------------------------------------

    def ensure_trial(
        self,
        uid: str,
        email: str | None = None,
    ):
        prefs_snap = (
            self.db.collection("users")
            .document(uid)
            .collection("settings")
            .document("preferences")
            .get()
        )

        prefs = (
            prefs_snap.to_dict()
            if prefs_snap.exists
            else {}
        )

        return self.repo.ensure_trial(
            uid,
            email=email,
            billing_timezone=prefs.get("timezone") or "UTC",
        )

    # ---------------------------------------------------------
    # Pricing
    # ---------------------------------------------------------

    def catalog(self, billing_country: str | None):
        return catalog_for_country(billing_country)

    @staticmethod
    def catalog_for_request(
        billing_country: str | None,
    ):
        return catalog_for_country(billing_country)

    @staticmethod
    def resolve_checkout_price(
        plan_id: str,
        interval: str,
        country: str | None,
        region_override: str | None = None,
    ):
        return resolve_price(
            plan_id,
            interval,
            country,
            region_override,
        )

    # ---------------------------------------------------------
    # Access-code normalization and hashing
    # ---------------------------------------------------------

    @staticmethod
    def normalize_access_code(code: str) -> str:
        if not isinstance(code, str):
            raise AccessCodeError(
                "invalid_code_format",
                "Enter a valid access code.",
                422,
            )

        normalized = re.sub(
            r"\s+",
            "",
            code,
        ).upper()

        if not re.fullmatch(
            r"[A-Z0-9_-]{8,128}",
            normalized,
        ):
            raise AccessCodeError(
                "invalid_code_format",
                "Enter a valid access code.",
                422,
            )

        return normalized

    @classmethod
    def hash_access_code(cls, code: str) -> str:
        normalized = cls.normalize_access_code(code)

        return hashlib.sha256(
            normalized.encode("utf-8")
        ).hexdigest()

    # ---------------------------------------------------------
    # Access-code issuance
    # ---------------------------------------------------------

    def create_access_code(
        self,
        *,
        plan_id: str,
        duration_days: int,
        expires_in_days: int,
        max_redemptions: int,
        created_by: str,
        note: str | None = None,
    ) -> dict:
        """Issue a new access code.

        The returned plaintext code is shown only once.
        Firestore stores only its SHA-256 hash.
        """

        if plan_id not in {"plus", "pro"} or plan_id not in LIMITS:
            raise ValueError(
                "Access codes can only grant the Plus or Pro plan."
            )

        if not 1 <= duration_days <= 3650:
            raise ValueError(
                "duration_days must be between 1 and 3650."
            )

        if not 1 <= expires_in_days <= 3650:
            raise ValueError(
                "expires_in_days must be between 1 and 3650."
            )

        if not 1 <= max_redemptions <= 10000:
            raise ValueError(
                "max_redemptions must be between 1 and 10000."
            )

        now = datetime.now(timezone.utc)

        # High-entropy, randomly generated code.
        plaintext_code = (
            "VARDINAL-"
            + secrets.token_hex(12).upper()
        )

        code_hash = self.hash_access_code(
            plaintext_code
        )

        expires_at = now + timedelta(
            days=expires_in_days
        )

        record = {
            "plan_id": plan_id,
            "duration_days": duration_days,
            "max_redemptions": max_redemptions,
            "redemption_count": 0,
            "valid_from": now,
            "expires_at": expires_at,
            "status": "active",
            "note": (note or "").strip()[:200],
            "created_by": created_by,
            "created_at": now,
            "updated_at": now,
        }

        self.repo.create_access_code(
            code_hash,
            record,
        )

        return {
            "code": plaintext_code,
            "code_id": code_hash,
            "plan_id": plan_id,
            "duration_days": duration_days,
            "max_redemptions": max_redemptions,
            "expires_at": expires_at,
        }

    def revoke_access_code(
        self,
        code_id: str,
        *,
        revoked_by: str,
    ) -> bool:
        if not re.fullmatch(r"[a-f0-9]{64}", code_id):
            return False

        return self.repo.revoke_access_code(
            code_id,
            revoked_by=revoked_by,
        )

    # ---------------------------------------------------------
    # Access-code redemption
    # ---------------------------------------------------------

    def redeem_access_code(
        self,
        uid: str,
        code: str,
    ) -> dict:
        code_hash = self.hash_access_code(code)

        result = self.repo.redeem_access_code(
            uid,
            code_hash,
        )

        status = result.get("status")

        failures = {
            "invalid_code": (
                "invalid_code",
                "This access code is not valid.",
                404,
            ),
            "already_redeemed": (
                "already_redeemed",
                "You have already redeemed this access code.",
                409,
            ),
            "revoked": (
                "code_revoked",
                "This access code has been revoked.",
                410,
            ),
            "expired": (
                "code_expired",
                "This access code has expired.",
                410,
            ),
            "not_yet_valid": (
                "code_not_yet_valid",
                "This access code is not active yet.",
                409,
            ),
            "redemption_limit_reached": (
                "redemption_limit_reached",
                "This access code has reached its redemption limit.",
                409,
            ),
            "already_subscribed": (
                "subscription_already_active",
                (
                    "You already have an active subscription. "
                    "Your existing subscription has not been changed."
                ),
                409,
            ),
            "different_access_code_plan_active": (
                "different_access_code_plan_active",
                (
                    "You currently have an active access-code subscription "
                    "on a different plan. It has not been changed."
                ),
                409,
            ),
        }

        if status in failures:
            code_name, message, http_status = failures[status]

            raise AccessCodeError(
                code_name,
                message,
                http_status,
            )

        if status != "redeemed":
            raise AccessCodeError(
                "redemption_failed",
                "The access code could not be redeemed.",
                400,
            )

        # Re-read the authoritative subscription through the regular
        # billing path so the response includes the current entitlements
        # and usage limits.
        subscription = self.subscription(uid)

        return {
            "status": "redeemed",
            "message": (
                f"{result['plan_id'].title()} access activated successfully."
            ),
            "plan_id": result["plan_id"],
            "duration_days": result["duration_days"],
            "period_start": result["period_start"],
            "period_end": result["period_end"],
            "subscription": subscription,
        }

    # ---------------------------------------------------------
    # Subscription and entitlements
    # ---------------------------------------------------------

    def subscription(
        self,
        uid: str,
        *,
        billing_country: str | None = None,
    ):
        raw = self.repo.get_subscription(uid)

        if not raw:
            raw = {
                "plan_id": None,
                "status": "none",
                "cancel_at_period_end": False,
            }

        state = _effective_status(raw)

        plan_id = state.get("plan_id")
        limit_plan = (
            plan_id
            if plan_id in LIMITS
            else None
        )

        user_snap = (
            self.db.collection("users")
            .document(uid)
            .get()
        )

        user_data = (
            user_snap.to_dict()
            if user_snap.exists
            else {}
        )

        prefs_snap = (
            self.db.collection("users")
            .document(uid)
            .collection("settings")
            .document("preferences")
            .get()
        )

        prefs = (
            prefs_snap.to_dict()
            if prefs_snap.exists
            else {}
        )

        tz_name = (
            state.get("billing_timezone")
            or prefs.get("timezone")
            or "UTC"
        )

        now = datetime.now(timezone.utc)

        entitlements = {}
        usage = {}

        for resource in RESOURCES:
            definition = (
                LIMITS.get(limit_plan, {}).get(resource)
            )

            limit = (
                definition["limit"]
                if definition
                else 0
            )

            period = (
                definition["period"]
                if definition
                else RESOURCES[resource]["period"]
            )

            start, end = _period_window(
                period,
                now,
                tz_name,
                state.get("trial_started_at"),
                state.get("trial_ends_at"),
            )

            key = _usage_key(
                resource,
                period,
                start,
                state.get("trial_started_at"),
            )

            if period == "active":
                count = {
                    "used": self._active_count(
                        uid,
                        resource,
                    )
                }
            else:
                count = self.repo.get_usage(
                    uid,
                    key,
                )

            entitlements[resource] = {
                "limit": limit,
                "period": period,
            }

            usage[resource] = {
                "used": int(count.get("used", 0) or 0),
                "limit": limit,
                "period": period,
                "resets_at": (
                    end.isoformat().replace("+00:00", "Z")
                    if end
                    else None
                ),
            }

        result = {
            **state,
            "plan_id": state.get("plan_id"),
            "status": state.get("status", "none"),
            "cancel_at_period_end": bool(
                state.get("cancel_at_period_end", False)
            ),
            "billing_country": (
                state.get("billing_country")
                or billing_country
            ),
            "entitlements": entitlements,
            "usage": usage,
        }

        return result

    # ---------------------------------------------------------
    # Active-object counting
    # ---------------------------------------------------------

    def _active_count(
        self,
        uid: str,
        resource: str,
    ) -> int:
        user_ref = (
            self.db.collection("users")
            .document(uid)
        )

        now = datetime.now(timezone.utc)

        if resource == "dream_companies":
            rows = (
                user_ref.collection("company_watches")
                .stream()
            )

            return sum(
                1
                for row in rows
                if (row.to_dict() or {}).get("enabled", True)
            )

        if resource in {"cv_variants", "evidence_files"}:
            rows = (
                user_ref.collection("evidence_assets")
                .where("status", "==", "active")
                .stream()
            )

            assets = [
                (row.id, row.to_dict() or {})
                for row in rows
            ]

            if resource == "evidence_files":
                return len(assets)

            return len({
                data.get("cv_variant_key")
                or data.get("asset_id")
                or doc_id
                for doc_id, data in assets
                if data.get("category") == "cv"
            })

        if resource == "share_links":
            rows = (
                self.db.collection("opportunity_share_links")
                .where("owner_uid", "==", uid)
                .stream()
            )

            return sum(
                1
                for row in rows
                if (
                    not (row.to_dict() or {}).get("revoked_at")
                    and (row.to_dict() or {}).get("expires_at")
                    and (
                        (row.to_dict() or {}).get("expires_at") > now
                    )
                )
            )

        return 0

    # ---------------------------------------------------------
    # Capacity and quota enforcement
    # ---------------------------------------------------------

    def check_capacity(
        self,
        uid: str,
        resource: str,
        *,
        active_count: int | None = None,
    ):
        """Check an active-object cap before creating a durable object."""

        if resource not in RESOURCES:
            raise ValueError("Unknown billing resource")

        state = _effective_status(
            self.repo.get_subscription(uid)
            or {
                "status": "none",
                "plan_id": None,
            }
        )

        status = state.get("status", "none")

        plan = (
            state.get("plan_id")
            if status in {
                "trialing",
                "active",
                "past_due",
                "cancelled",
            }
            else None
        )

        definition = LIMITS.get(plan or "", {}).get(resource)

        if not definition:
            raise QuotaExceeded(
                resource,
                0,
                0,
                None,
                plan,
                code="subscription_required",
            )

        if definition["period"] != "active":
            raise ValueError(
                "check_capacity only applies to active-object limits"
            )

        used = int(
            active_count
            if active_count is not None
            else self._active_count(uid, resource)
        )

        if used >= definition["limit"]:
            raise QuotaExceeded(
                resource,
                definition["limit"],
                used,
                None,
                plan,
            )

        return {
            "allowed": True,
            "used": used,
            "limit": definition["limit"],
            "period": "active",
        }

    def consume(
        self,
        uid: str,
        resource: str,
        *,
        active_count: int | None = None,
    ):
        if resource not in RESOURCES:
            raise ValueError("Unknown billing resource")

        state = _effective_status(
            self.repo.get_subscription(uid)
            or {
                "status": "none",
                "plan_id": None,
            }
        )

        status = state.get("status", "none")

        plan = (
            state.get("plan_id")
            if status in {
                "trialing",
                "active",
                "past_due",
                "cancelled",
            }
            else None
        )

        definition = LIMITS.get(plan or "", {}).get(resource)

        if not definition:
            raise QuotaExceeded(
                resource,
                0,
                0,
                None,
                plan,
                code="subscription_required",
            )

        limit = definition["limit"]
        period = definition["period"]

        if period == "active":
            used = int(
                active_count
                if active_count is not None
                else self._active_count(uid, resource)
            )

            if used >= limit:
                raise QuotaExceeded(
                    resource,
                    limit,
                    used,
                    None,
                    plan,
                )

            return {
                "allowed": True,
                "used": used,
                "limit": limit,
                "period": period,
            }

        user_snap = (
            self.db.collection("users")
            .document(uid)
            .get()
        )

        prefs_snap = (
            self.db.collection("users")
            .document(uid)
            .collection("settings")
            .document("preferences")
            .get()
        )

        prefs = (
            prefs_snap.to_dict()
            if prefs_snap.exists
            else {}
        )

        tz_name = (
            state.get("billing_timezone")
            or prefs.get("timezone")
            or "UTC"
        )

        now = datetime.now(timezone.utc)

        start, end = _period_window(
            period,
            now,
            tz_name,
            state.get("trial_started_at"),
            state.get("trial_ends_at"),
        )

        key = _usage_key(
            resource,
            period,
            start,
            state.get("trial_started_at"),
        )

        result = self.repo.consume(
            uid,
            key=key,
            resource=resource,
            limit=limit,
            period=period,
            resets_at=end,
        )

        if not result["allowed"]:
            raise QuotaExceeded(
                resource,
                limit,
                result["used"],
                end,
                plan,
            )

        return {
            **result,
            "period": period,
            "resets_at": end,
        }


class QuotaExceeded(Exception):
    def __init__(
        self,
        resource,
        limit,
        used,
        resets_at,
        plan_id,
        code="quota_exceeded",
    ):
        self.resource = resource
        self.limit = limit
        self.used = used
        self.resets_at = resets_at
        self.plan_id = plan_id
        self.code = code

        super().__init__(
            f"Quota exceeded for {resource}"
        )

    def detail(self):
        return {
            "code": self.code,
            "resource": self.resource,
            "limit": self.limit,
            "used": self.used,
            "resets_at": (
                self.resets_at.isoformat().replace("+00:00", "Z")
                if self.resets_at
                else None
            ),
            "plan_id": self.plan_id,
        }
