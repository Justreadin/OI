
"""Verified and idempotent payment-provider webhook processing.

Responsibilities:
- Verify Paddle and Paystack webhook signatures against raw request bytes.
- Reject expired or forged webhook requests.
- Deduplicate provider events through Firestore.
- Synchronize Vardinal subscription state from verified provider events.
- Protect against stale event deliveries.
- Recover failed webhook processing through provider retries.

This module does not expose HTTP routes. The billing router will call
BillingWebhookService from dedicated public webhook endpoints.
"""

from __future__ import annotations

import calendar
import hashlib
import hmac
import json
import logging
import re
import time
from contextvars import ContextVar

from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import settings
from app.services.billing.catalog import (
    PRICING_VERSION,
    resolve_price,
)
from app.services.billing.providers import BillingProviders
from app.services.billing.provider_repository import (
    BillingProviderRepository,
)
from app.services.billing.repository import BillingRepository


log = logging.getLogger("vardinal.billing.webhooks")


PADDLE_SIGNATURE_TOLERANCE_SECONDS = 5
PAYSTACK_SIGNATURE_TOLERANCE_SECONDS = 300
WEBHOOK_LEASE_SECONDS = 300

_ACTIVE_WEBHOOK_CLAIM: ContextVar[tuple[str, str, str] | None] = ContextVar(
    "vardinal_active_webhook_claim",
    default=None,
)

SUPPORTED_PAYSTACK_EVENTS = {
    "charge.success",
    "subscription.create",
    "subscription.not_renew",
    "subscription.disable",
    "invoice.payment_failed",
}

SUPPORTED_PADDLE_EVENTS = {
    "transaction.completed",
    "subscription.created",
    "subscription.updated",
    "subscription.canceled",
    "subscription.paused",
    "subscription.resumed",
}


class WebhookError(RuntimeError):
    """Base exception for webhook processing failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "webhook_error",
        status_code: int = 400,
    ):
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class WebhookSignatureError(WebhookError):
    """Raised when webhook signature verification fails."""

    def __init__(self, message: str = "Invalid webhook signature."):
        super().__init__(
            message,
            code="invalid_webhook_signature",
            status_code=401,
        )


class WebhookConfigurationError(WebhookError):
    """Raised when a webhook cannot be verified due to configuration."""

    def __init__(self, message: str):
        super().__init__(
            message,
            code="webhook_configuration_error",
            status_code=503,
        )


class WebhookProcessingError(WebhookError):
    """Raised when a verified webhook cannot be processed."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "webhook_processing_failed",
    ):
        super().__init__(
            message,
            code=code,
            status_code=500,
        )


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _setting(name: str) -> str:
    value = getattr(settings, name, "")
    return str(value or "").strip()


def _parse_datetime(value: Any) -> datetime | None:
    """Normalize provider timestamps to timezone-aware UTC datetimes."""

    if value is None or value == "":
        return None

    if isinstance(value, datetime):
        result = value

    elif isinstance(value, (int, float)):
        try:
            result = datetime.fromtimestamp(
                value,
                tz=timezone.utc,
            )
        except (ValueError, OverflowError, OSError):
            return None

    elif isinstance(value, str):
        normalized = value.strip()

        if not normalized:
            return None

        try:
            result = datetime.fromisoformat(
                normalized.replace("Z", "+00:00")
            )
        except ValueError:
            return None

    else:
        return None

    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)

    return result.astimezone(timezone.utc)


def _sha256(raw_body: bytes) -> str:
    return hashlib.sha256(raw_body).hexdigest()


def _json_object(raw_body: bytes) -> dict:
    try:
        result = json.loads(raw_body)

    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise WebhookError(
            "Webhook body is not valid JSON.",
            code="invalid_webhook_body",
        ) from exc

    if not isinstance(result, dict):
        raise WebhookError(
            "Webhook body must contain a JSON object.",
            code="invalid_webhook_body",
        )

    return result


def _month_add(value: datetime, months: int) -> datetime:
    """Add calendar months while preserving a valid calendar day."""

    month_index = value.month - 1 + months

    year = value.year + month_index // 12
    month = month_index % 12 + 1

    day = min(
        value.day,
        calendar.monthrange(year, month)[1],
    )

    return value.replace(
        year=year,
        month=month,
        day=day,
    )


def _money_minor_units(amount: Any) -> int:
    try:
        return int(round(float(amount) * 100))
    except (TypeError, ValueError, OverflowError) as exc:
        raise WebhookProcessingError(
            "Provider returned an invalid payment amount.",
            code="invalid_provider_amount",
        ) from exc


def _paddle_signature_valid(
    raw_body: bytes,
    signature_header: str | None,
    secret: str,
) -> bool:
    """Verify Paddle-Signature using the unmodified request body."""

    if not signature_header or not secret:
        return False

    parts: dict[str, list[str]] = {}

    for component in signature_header.split(";"):
        if "=" not in component:
            continue

        key, value = component.strip().split("=", 1)

        parts.setdefault(key.strip(), []).append(
            value.strip()
        )

    timestamps = parts.get("ts", [])
    signatures = parts.get("h1", [])

    if len(timestamps) != 1 or not signatures:
        return False

    timestamp = timestamps[0]

    if not timestamp.isdigit():
        return False

    event_time = int(timestamp)

    if abs(int(time.time()) - event_time) > (
        PADDLE_SIGNATURE_TOLERANCE_SECONDS
    ):
        return False

    signed_payload = (
        timestamp.encode("utf-8")
        + b":"
        + raw_body
    )

    expected = hmac.new(
        secret.encode("utf-8"),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()

    return any(
        hmac.compare_digest(expected, received)
        for received in signatures
    )


def _paystack_signature_valid(
    raw_body: bytes,
    *,
    modern_signature: str | None,
    legacy_signature: str | None,
    webhook_secret: str,
    api_secret: str,
) -> bool:
    """Verify modern Paystack-Signature or legacy X-Paystack-Signature."""

    # Modern Paystack webhook signing secret.
    # Header format:
    # t=timestamp,v1=key_id:hex_signature

    if modern_signature:
        if not webhook_secret:
            return False

        timestamp = None
        signatures = []

        for component in modern_signature.split(","):
            component = component.strip()

            if "=" not in component:
                continue

            key, value = component.split("=", 1)
            key = key.strip()
            value = value.strip()

            if key == "t":
                timestamp = value

            elif key == "v1":
                signatures.append(value)

        if (
            not timestamp
            or not timestamp.isdigit()
            or not signatures
        ):
            return False

        event_time = int(timestamp)

        if abs(int(time.time()) - event_time) > (
            PAYSTACK_SIGNATURE_TOLERANCE_SECONDS
        ):
            return False

        signed_payload = (
            timestamp.encode("utf-8")
            + b"."
            + raw_body
        )

        expected = hmac.new(
            webhook_secret.encode("utf-8"),
            signed_payload,
            hashlib.sha512,
        ).hexdigest()

        for item in signatures:
            if ":" not in item:
                continue

            key_id, received = item.split(":", 1)

            if not key_id.startswith("whk_"):
                continue

            if not re.fullmatch(r"[0-9a-fA-F]{128}", received):
                continue

            if hmac.compare_digest(
                expected,
                received.lower(),
            ):
                return True

        return False

    # Legacy Paystack signature.
    # It uses the Paystack API secret and raw request body.

    if not legacy_signature or not api_secret:
        return False

    if not re.fullmatch(
        r"[0-9a-fA-F]{128}",
        legacy_signature,
    ):
        return False

    expected = hmac.new(
        api_secret.encode("utf-8"),
        raw_body,
        hashlib.sha512,
    ).hexdigest()

    return hmac.compare_digest(
        expected,
        legacy_signature.lower(),
    )


class BillingWebhookService:
    """Processes authenticated Paddle and Paystack webhook events."""

    def __init__(self, db):
        self.db = db

        self.provider_repo = BillingProviderRepository(db)
        self.billing_repo = BillingRepository(db)
        self.providers = BillingProviders()

    # ---------------------------------------------------------
    # Public provider handlers
    # ---------------------------------------------------------

    def handle_paddle(
        self,
        *,
        raw_body: bytes,
        signature: str | None,
    ) -> dict:
        secret = _setting("paddle_notification_secret")

        if not secret:
            raise WebhookConfigurationError(
                "PADDLE_NOTIFICATION_SECRET is not configured."
            )

        if not _paddle_signature_valid(
            raw_body,
            signature,
            secret,
        ):
            raise WebhookSignatureError(
                "Paddle webhook signature verification failed."
            )

        event = _json_object(raw_body)

        event_id = event.get("event_id")
        event_type = event.get("event_type")

        if not event_id or not event_type:
            raise WebhookError(
                "Paddle event is missing event_id or event_type.",
                code="invalid_paddle_event",
            )

        return self._claim_and_process(
            provider="paddle",
            event_key=event_id,
            event_type=event_type,
            raw_body=raw_body,
            handler=lambda: self._dispatch_paddle(event),
        )

    def handle_paystack(
        self,
        *,
        raw_body: bytes,
        modern_signature: str | None,
        legacy_signature: str | None,
    ) -> dict:
        webhook_secret = _setting("paystack_webhook_secret")
        api_secret = _setting("paystack_secret_key")

        if not webhook_secret and not api_secret:
            raise WebhookConfigurationError(
                "Paystack webhook signing credentials are not configured."
            )

        if not _paystack_signature_valid(
            raw_body,
            modern_signature=modern_signature,
            legacy_signature=legacy_signature,
            webhook_secret=webhook_secret,
            api_secret=api_secret,
        ):
            raise WebhookSignatureError(
                "Paystack webhook signature verification failed."
            )

        event = _json_object(raw_body)

        event_type = event.get("event")
        data = event.get("data")

        if not isinstance(event_type, str) or not isinstance(data, dict):
            raise WebhookError(
                "Paystack event is missing its event type or data object.",
                code="invalid_paystack_event",
            )

        event_key = self._paystack_event_key(
            event_type,
            data,
            raw_body,
        )

        return self._claim_and_process(
            provider="paystack",
            event_key=event_key,
            event_type=event_type,
            raw_body=raw_body,
            handler=lambda: self._dispatch_paystack(
                event_type,
                data,
            ),
        )

    # ---------------------------------------------------------
    # Idempotent event processing
    # ---------------------------------------------------------

    def _claim_and_process(
        self,
        *,
        provider: str,
        event_key: str,
        event_type: str,
        raw_body: bytes,
        handler,
    ) -> dict:
        """Claim, process and complete one provider event.

        A repeated event is acknowledged without applying its state
        transition again.

        If processing fails, the event is released for provider retry.
        """

        claim = self.provider_repo.claim_webhook_event(
            provider=provider,
            event_key=event_key,
            event_type=event_type,
            payload_hash=_sha256(raw_body),
            lease_seconds=WEBHOOK_LEASE_SECONDS,
        )

        claim_status = claim.get("status")

        if claim_status == "already_processed":
            return {
                "received": True,
                "processed": False,
                "duplicate": True,
                "event_id": claim.get("event_id"),
            }

        if claim_status == "processing":
            return {
                "received": True,
                "processed": False,
                "duplicate": True,
                "processing": True,
                "event_id": claim.get("event_id"),
            }

        if claim_status != "claimed":
            raise WebhookProcessingError(
                "Unable to acquire the webhook processing claim."
            )

        lease_token = claim.get("lease_token")

        if not lease_token:
            raise WebhookProcessingError(
                "Webhook claim did not return a processing lease token."
            )

        claim_context_token = _ACTIVE_WEBHOOK_CLAIM.set(
            (provider, event_key, lease_token)
        )

        try:
            try:
                result = handler()
            finally:
                _ACTIVE_WEBHOOK_CLAIM.reset(claim_context_token)

            completed = self.provider_repo.complete_webhook_event(
                provider=provider,
                event_key=event_key,
                lease_token=lease_token,
                result=result or {},
            )

            if not completed:
                raise WebhookProcessingError(
                    "Webhook event processing could not be completed."
                )

            return {
                "received": True,
                "processed": True,
                "duplicate": False,
                "event_id": claim.get("event_id"),
                "result": result or {},
            }

        except Exception as exc:
            try:
                self.provider_repo.fail_webhook_event(
                    provider=provider,
                    event_key=event_key,
                    lease_token=lease_token,
                    error=str(exc),
                )
            except Exception:
                log.exception(
                    "Unable to release failed %s webhook event",
                    provider,
                )

            log.exception(
                "Failed to process %s webhook event %s",
                provider,
                event_type,
            )

            if isinstance(exc, WebhookError):
                raise

            raise WebhookProcessingError(
                f"Unable to process {provider} event {event_type}."
            ) from exc

    @staticmethod
    def _paystack_event_key(
        event_type: str,
        data: dict,
        raw_body: bytes,
    ) -> str:
        """Create a stable event key for Paystack's event payloads."""

        if event_type == "charge.success":
            reference = data.get("reference")

            if reference:
                return f"charge.success:{reference}"

        subscription = data.get("subscription")

        if isinstance(subscription, dict):
            subscription_code = (
                subscription.get("subscription_code")
                or subscription.get("code")
            )
        else:
            subscription_code = (
                data.get("subscription_code")
                or subscription
            )

        if subscription_code:
            discriminator = (
                data.get("updatedAt")
                or data.get("updated_at")
                or data.get("next_payment_date")
                or data.get("nextPaymentDate")
                or data.get("start")
                or data.get("createdAt")
                or data.get("created_at")
                or data.get("status")
                or _sha256(raw_body)
            )

            return (
                f"{event_type}:{subscription_code}:"
                f"{discriminator}"
            )

        invoice_id = (
            data.get("invoice_code")
            or data.get("invoice_id")
            or data.get("id")
        )

        if invoice_id:
            return f"{event_type}:{invoice_id}"

        return f"{event_type}:{_sha256(raw_body)}"

    # ---------------------------------------------------------
    # Identity and mapping
    # ---------------------------------------------------------

    def _find_uid_by_subscription(
        self,
        provider: str,
        subscription_id: str | None,
    ) -> str | None:
        if not subscription_id:
            return None

        for field in (
            "provider_subscription_id",
            "pending_provider_subscription_id",
        ):
            rows = (
                self.db.collection_group("billing")
                .where(field, "==", subscription_id)
                .stream()
            )

            for row in rows:
                state = row.to_dict() or {}

                if state.get("provider") != provider:
                    continue

                user_ref = row.reference.parent.parent

                if user_ref:
                    return user_ref.id

        return None

    def _find_uid_by_customer(
        self,
        provider: str,
        customer_id: str | None,
    ) -> str | None:
        if not customer_id:
            return None

        for field in (
            "provider_customer_id",
            "pending_provider_customer_id",
        ):
            rows = (
                self.db.collection_group("billing")
                .where(field, "==", customer_id)
                .stream()
            )

            for row in rows:
                state = row.to_dict() or {}

                if state.get("provider") != provider:
                    continue

                user_ref = row.reference.parent.parent

                if user_ref:
                    return user_ref.id

        return None

    def _find_pending_paystack_checkout(
        self,
        *,
        email: str | None,
        plan_code: str | None,
    ) -> dict | None:
        if not email:
            return None

        manifest = self.providers.manifest
        plan_map = manifest["paystack"]["plans"]

        expected_key = next(
            (
                key
                for key, value in plan_map.items()
                if value == plan_code
            ),
            None,
        )

        if not expected_key:
            return None

        normalized_email = email.strip().lower()

        rows = (
            self.db.collection("billing_checkout_sessions")
            .where("provider", "==", "paystack")
            .stream()
        )

        for row in rows:
            checkout = row.to_dict() or {}
            metadata = checkout.get("metadata") or {}

            checkout_email = str(
                metadata.get("email") or ""
            ).strip().lower()

            if (
                checkout.get("status") == "pending"
                and checkout_email == normalized_email
                and (
                    f"{checkout.get('plan_id')}_"
                    f"{checkout.get('billing_interval')}"
                ) == expected_key
            ):
                return {
                    **checkout,
                    "checkout_id": row.id,
                }

        return None

    def _paystack_plan_details(
        self,
        plan_code: str | None,
    ) -> tuple[str, str] | None:
        if not plan_code:
            return None

        plans = self.providers.manifest["paystack"]["plans"]

        for key, value in plans.items():
            if value != plan_code:
                continue

            plan_id, interval = key.split("_", 1)

            return plan_id, interval

        return None

    def _paddle_price_details(
        self,
        price_id: str | None,
    ) -> tuple[str, str] | None:
        if not price_id:
            return None

        prices = self.providers.manifest["paddle"]["prices"]

        for key, value in prices.items():
            if value != price_id:
                continue

            plan_id, interval = key.split("_", 1)

            return plan_id, interval

        return None

    # ---------------------------------------------------------
    # Subscription synchronization
    # ---------------------------------------------------------

    def _save_subscription_state(
        self,
        *,
        uid: str,
        state: dict,
        event_time: datetime | None,
    ) -> dict:
        """Apply state through the active, fenced webhook claim."""

        claim = _ACTIVE_WEBHOOK_CLAIM.get()
        if not claim:
            raise WebhookProcessingError(
                "Subscription state can only be changed during a claimed webhook."
            )

        provider, event_key, lease_token = claim
        state = dict(state)
        state["pricing_version"] = PRICING_VERSION

        result = self.provider_repo.apply_subscription_webhook_event(
            uid=uid,
            provider=provider,
            event_key=event_key,
            lease_token=lease_token,
            state=state,
            event_time=event_time,
        )

        if result.get("status") == "rejected":
            raise WebhookProcessingError(
                "Subscription update was rejected because the webhook lease is no longer valid.",
                code="webhook_lease_lost",
            )

        return result

    def _update_checkout_status(
        self,
        *,
        provider: str,
        provider_reference: str,
        status: str,
        event_time: datetime | None = None,
        provider_status: str | None = None,
        provider_subscription_id: str | None = None,
        failure_reason: str | None = None,
        additional_data: dict | None = None,
    ) -> dict:
        """Update a checkout through the active fenced webhook claim."""

        claim = _ACTIVE_WEBHOOK_CLAIM.get()
        if not claim:
            raise WebhookProcessingError(
                "Checkout state can only be changed during a claimed webhook."
            )

        claimed_provider, event_key, lease_token = claim
        if claimed_provider != provider:
            raise WebhookProcessingError(
                "Webhook provider does not match the checkout provider.",
                code="webhook_provider_mismatch",
            )

        result = self.provider_repo.update_checkout_status_for_webhook(
            provider=provider,
            provider_reference=provider_reference,
            event_key=event_key,
            lease_token=lease_token,
            status=status,
            event_time=event_time,
            provider_status=provider_status,
            provider_subscription_id=provider_subscription_id,
            failure_reason=failure_reason,
            additional_data=additional_data,
        )

        if result.get("status") == "rejected":
            raise WebhookProcessingError(
                "Checkout update was rejected because the webhook lease is no longer valid.",
                code="webhook_lease_lost",
            )

        return result

    # ---------------------------------------------------------
    # Paddle event handling
    # ---------------------------------------------------------

    def _dispatch_paddle(self, event: dict) -> dict:
        event_type = event["event_type"]
        data = event.get("data") or {}

        if event_type == "transaction.completed":
            return self._paddle_transaction_completed(data, event)

        if event_type in {
            "subscription.created",
            "subscription.updated",
            "subscription.canceled",
            "subscription.paused",
            "subscription.resumed",
        }:
            return self._paddle_subscription_event(
                event_type,
                data,
                event,
            )

        return {
            "status": "ignored",
            "reason": "unsupported_event_type",
            "event_type": event_type,
        }

    def _paddle_transaction_completed(
        self,
        data: dict,
        event: dict,
    ) -> dict:
        transaction_id = data.get("id")

        if not transaction_id:
            raise WebhookProcessingError(
                "Paddle transaction.completed is missing its transaction ID."
            )

        checkout = self.provider_repo.get_checkout(
            "paddle",
            transaction_id,
        )

        if not checkout:
            raise WebhookProcessingError(
                "No Vardinal checkout matches the Paddle transaction.",
                code="checkout_not_found",
            )

        self._update_checkout_status(
            provider="paddle",
            provider_reference=transaction_id,
            status="completed",
            event_time=_parse_datetime(event.get("occurred_at")),
            provider_status=data.get("status"),
            additional_data={
                "transaction_id": transaction_id,
                "currency_code": data.get("currency_code"),
                "origin": data.get("origin"),
            },
        )

        return {
            "status": "checkout_completed",
            "uid": checkout.get("uid"),
            "transaction_id": transaction_id,
        }

    def _paddle_subscription_event(
        self,
        event_type: str,
        data: dict,
        event: dict,
    ) -> dict:
        custom_data = data.get("custom_data") or {}

        subscription_id = data.get("id")
        transaction_id = data.get("transaction_id")

        checkout = None

        if transaction_id:
            checkout = self.provider_repo.get_checkout(
                "paddle",
                transaction_id,
            )

        uid = (
            custom_data.get("vardinal_uid")
            or (checkout or {}).get("uid")
            or self._find_uid_by_subscription(
                "paddle",
                subscription_id,
            )
        )

        if not uid:
            raise WebhookProcessingError(
                "Unable to associate Paddle subscription with a Vardinal user.",
                code="subscription_user_not_found",
            )

        plan_id = (
            custom_data.get("plan_id")
            or (checkout or {}).get("plan_id")
        )

        interval = (
            custom_data.get("billing_interval")
            or (checkout or {}).get("billing_interval")
        )

        price_id = None

        items = data.get("items") or []

        for item in items:
            price = item.get("price") or {}

            if price.get("id"):
                price_id = price["id"]
                break

        if not plan_id or not interval:
            details = self._paddle_price_details(price_id)

            if details:
                plan_id, interval = details

        if not plan_id or not interval:
            raise WebhookProcessingError(
                "Unable to resolve Paddle subscription plan and interval.",
                code="subscription_plan_not_found",
            )

        country = (
            custom_data.get("billing_country")
            or (checkout or {}).get("billing_country")
        )

        region = (
            custom_data.get("billing_region")
            or (checkout or {}).get("billing_region")
        )

        price = resolve_price(
            plan_id,
            interval,
            country,
            region,
        )

        provider_status = str(
            data.get("status") or ""
        ).lower()

        status_map = {
            "active": "active",
            "trialing": "trialing",
            "past_due": "past_due",
            "canceled": "cancelled",
            "paused": "expired",
        }

        status = status_map.get(provider_status)

        if event_type == "subscription.paused":
            status = "expired"

        elif event_type == "subscription.resumed":
            status = "active"

        elif event_type == "subscription.canceled":
            status = "cancelled"

        if not status:
            raise WebhookProcessingError(
                f"Unsupported Paddle subscription status: "
                f"{provider_status or 'missing'}."
            )

        billing_period = data.get("current_billing_period") or {}

        period_start = _parse_datetime(
            billing_period.get("starts_at")
        )

        period_end = _parse_datetime(
            billing_period.get("ends_at")
        )

        scheduled_change = data.get("scheduled_change") or {}

        cancel_at_period_end = (
            scheduled_change.get("action") == "cancel"
        )

        event_time = _parse_datetime(
            event.get("occurred_at")
        )

        state = {
            "plan_id": plan_id,
            "status": status,
            "provider": "paddle",
            "provider_customer_id": data.get("customer_id"),
            "provider_subscription_id": subscription_id,
            "provider_transaction_id": transaction_id,
            "provider_price_id": price_id,
            "provider_status": provider_status,
            "billing_interval": interval,
            "billing_country": price["billing_country"],
            "billing_region": price["billing_region"],
            "currency": price["currency"],
            "price_amount": price["price_amount"],
            "current_period_start": period_start,
            "current_period_end": period_end,
            "cancel_at_period_end": cancel_at_period_end,
            "pricing_version": PRICING_VERSION,
            "provider_event_id": event.get("event_id"),
            "provider_event_type": event_type,
        }

        result = self._save_subscription_state(
            uid=uid,
            state=state,
            event_time=event_time,
        )

        if transaction_id:
            self._update_checkout_status(
                provider="paddle",
                provider_reference=transaction_id,
                status="completed",
                event_time=event_time,
                provider_status=provider_status,
                provider_subscription_id=subscription_id,
            )

        return result

    # ---------------------------------------------------------
    # Paystack event handling
    # ---------------------------------------------------------

    def _dispatch_paystack(
        self,
        event_type: str,
        data: dict,
    ) -> dict:
        if event_type not in SUPPORTED_PAYSTACK_EVENTS:
            return {
                "status": "ignored",
                "reason": "unsupported_event_type",
                "event_type": event_type,
            }

        if event_type == "charge.success":
            return self._paystack_charge_success(data)

        if event_type == "subscription.create":
            return self._paystack_subscription_created(data)

        if event_type == "subscription.not_renew":
            return self._paystack_subscription_not_renew(data)

        if event_type == "subscription.disable":
            return self._paystack_subscription_disabled(data)

        if event_type == "invoice.payment_failed":
            return self._paystack_invoice_failed(data)

        return {
            "status": "ignored",
            "event_type": event_type,
        }

    @staticmethod
    def _paystack_subscription_data(data: dict) -> dict:
        subscription = data.get("subscription")

        if isinstance(subscription, dict):
            return subscription

        return {}

    @staticmethod
    def _paystack_customer_data(data: dict) -> dict:
        customer = data.get("customer")

        if isinstance(customer, dict):
            return customer

        return {}

    @staticmethod
    def _paystack_plan_code(data: dict) -> str | None:
        plan = data.get("plan")

        if isinstance(plan, dict):
            return plan.get("plan_code")

        if isinstance(plan, str):
            return plan

        return None

    def _paystack_charge_success(
        self,
        data: dict,
    ) -> dict:
        reference = data.get("reference")

        if not reference:
            raise WebhookProcessingError(
                "Paystack charge.success is missing its transaction reference."
            )

        checkout = self.provider_repo.get_checkout(
            "paystack",
            reference,
        )

        customer = self._paystack_customer_data(data)
        subscription = self._paystack_subscription_data(data)

        plan_code = self._paystack_plan_code(data)

        if checkout:
            uid = checkout.get("uid")
            plan_id = checkout.get("plan_id")
            interval = checkout.get("billing_interval")

            expected_plan_code = self.providers.manifest[
                "paystack"
            ]["plans"].get(
                f"{plan_id}_{interval}"
            )

            if expected_plan_code != plan_code:
                raise WebhookProcessingError(
                    "Paystack plan code does not match the pending checkout.",
                    code="paystack_plan_mismatch",
                )

            country = checkout.get("billing_country")
            region = checkout.get("billing_region")

        else:
            customer_code = customer.get("customer_code")

            uid = self._find_uid_by_customer(
                "paystack",
                customer_code,
            )

            if not uid:
                raise WebhookProcessingError(
                    "Paystack renewal cannot be associated with a Vardinal user.",
                    code="subscription_user_not_found",
                )

            details = self._paystack_plan_details(plan_code)

            if not details:
                raise WebhookProcessingError(
                    "Paystack renewal contains an unknown plan code.",
                    code="subscription_plan_not_found",
                )

            plan_id, interval = details

            country = "NG"
            region = "NG"

        price = resolve_price(
            plan_id,
            interval,
            country or "NG",
            region or "NG",
        )

        currency = str(
            data.get("currency") or ""
        ).upper()

        amount = data.get("amount")

        expected_amount = _money_minor_units(
            price["price_amount"]
        )

        if currency != "NGN" or int(amount or -1) != expected_amount:
            raise WebhookProcessingError(
                "Paystack payment amount or currency does not match "
                "Vardinal's authoritative pricing catalogue.",
                code="payment_amount_mismatch",
            )

        paid_at = (
            _parse_datetime(data.get("paid_at"))
            or _parse_datetime(data.get("transaction_date"))
            or _parse_datetime(data.get("created_at"))
            or utcnow()
        )

        next_payment_date = (
            _parse_datetime(subscription.get("next_payment_date"))
            or _parse_datetime(data.get("next_payment_date"))
        )

        if not next_payment_date:
            next_payment_date = _month_add(
                paid_at,
                {
                    "monthly": 1,
                    "quarterly": 3,
                    "annual": 12,
                }[interval],
            )

        customer_code = customer.get("customer_code")

        subscription_code = (
            subscription.get("subscription_code")
            or data.get("subscription_code")
        )

        state = {
            "plan_id": plan_id,
            "status": "active",
            "provider": "paystack",
            "provider_customer_id": customer_code,
            "provider_subscription_id": subscription_code,
            "provider_transaction_reference": reference,
            "provider_plan_code": plan_code,
            "provider_status": subscription.get("status") or "active",
            "billing_interval": interval,
            "billing_country": price["billing_country"] or "NG",
            "billing_region": price["billing_region"],
            "currency": "NGN",
            "price_amount": price["price_amount"],
            "current_period_start": paid_at,
            "current_period_end": next_payment_date,
            "cancel_at_period_end": False,
            "pricing_version": PRICING_VERSION,
            "last_successful_payment_at": paid_at,
        }

        result = self._save_subscription_state(
            uid=uid,
            state=state,
            event_time=paid_at,
        )

        if checkout:
            self._update_checkout_status(
                provider="paystack",
                provider_reference=reference,
                status="completed",
                event_time=paid_at,
                provider_status="success",
                provider_subscription_id=subscription_code,
            )

        return result

    def _paystack_subscription_created(
        self,
        data: dict,
    ) -> dict:
        """Associate a new Paystack subscription without granting access.

        Paystack sends subscription.create and charge.success for a
        subscription created through a plan-based transaction.

        The successful charge is the payment confirmation used to
        activate Vardinal access. This event records the provider
        subscription identifiers for subsequent lifecycle events.
        """

        subscription = self._paystack_subscription_data(data)
        customer = self._paystack_customer_data(data)

        subscription_code = (
            subscription.get("subscription_code")
            or data.get("subscription_code")
        )

        customer_code = customer.get("customer_code")

        plan_code = (
            (
                subscription.get("plan", {}).get("plan_code")
                or self._paystack_plan_code(data)
            )
            if isinstance(subscription.get("plan"), dict)
            else self._paystack_plan_code(data)
        )

        email = customer.get("email")

        uid = (
            self._find_uid_by_subscription(
                "paystack",
                subscription_code,
            )
            or self._find_uid_by_customer(
                "paystack",
                customer_code,
            )
        )

        checkout = None

        if not uid:
            checkout = self._find_pending_paystack_checkout(
                email=email,
                plan_code=plan_code,
            )

            if checkout:
                uid = checkout.get("uid")

        if not uid:
            raise WebhookProcessingError(
                "Unable to associate the Paystack subscription.create "
                "event with a pending Vardinal checkout.",
                code="subscription_user_not_found",
            )

        association_result = None
        if subscription_code or customer_code:
            subscription_created_at = (
                _parse_datetime(subscription.get("createdAt"))
                or _parse_datetime(subscription.get("created_at"))
                or _parse_datetime(data.get("createdAt"))
                or _parse_datetime(data.get("created_at"))
            )

            pending_state = {
                "provider": "paystack",
                "pending_provider_status": subscription.get("status"),
                "pending_provider_plan_code": plan_code,
            }
            if subscription_code:
                pending_state["pending_provider_subscription_id"] = subscription_code
            if customer_code:
                pending_state["pending_provider_customer_id"] = customer_code

            association_result = self._save_subscription_state(
                uid=uid,
                state=pending_state,
                event_time=subscription_created_at,
            )

        synchronized = (
            association_result is None
            or association_result.get("status") == "synchronized"
        )

        return {
            "status": (
                "provider_subscription_recorded"
                if synchronized
                else association_result.get("status")
            ),
            "uid": uid,
            "subscription_id_recorded": bool(subscription_code) and synchronized,
            "customer_id_recorded": bool(customer_code) and synchronized,
            "access_granted": False,
            "sync_reason": (
                association_result.get("reason")
                if association_result and not synchronized
                else None
            ),
        }

    def _paystack_subscription_not_renew(
        self,
        data: dict,
    ) -> dict:
        subscription = self._paystack_subscription_data(data)

        subscription_code = (
            subscription.get("subscription_code")
            or data.get("subscription_code")
        )

        uid = self._find_uid_by_subscription(
            "paystack",
            subscription_code,
        )

        if not uid:
            raise WebhookProcessingError(
                "Paystack non-renewal event has no matching Vardinal subscription.",
                code="subscription_user_not_found",
            )

        event_time = (
            _parse_datetime(data.get("updatedAt"))
            or _parse_datetime(data.get("updated_at"))
            or utcnow()
        )

        return self._save_subscription_state(
            uid=uid,
            state={
                "cancel_at_period_end": True,
                "provider_status": "non-renewing",
            },
            event_time=event_time,
        )

    def _paystack_subscription_disabled(
        self,
        data: dict,
    ) -> dict:
        subscription = self._paystack_subscription_data(data)

        subscription_code = (
            subscription.get("subscription_code")
            or data.get("subscription_code")
        )

        uid = self._find_uid_by_subscription(
            "paystack",
            subscription_code,
        )

        if not uid:
            raise WebhookProcessingError(
                "Paystack subscription.disable event has no matching Vardinal subscription.",
                code="subscription_user_not_found",
            )

        current = self.billing_repo.get_subscription(uid) or {}

        next_payment_date = (
            _parse_datetime(subscription.get("next_payment_date"))
            or _parse_datetime(data.get("next_payment_date"))
            or _parse_datetime(current.get("current_period_end"))
        )

        provider_status = str(
            subscription.get("status")
            or data.get("status")
            or ""
        ).lower()

        status = (
            "expired"
            if provider_status == "complete"
            or not next_payment_date
            or next_payment_date <= utcnow()
            else "cancelled"
        )

        event_time = (
            _parse_datetime(data.get("updatedAt"))
            or _parse_datetime(data.get("updated_at"))
            or utcnow()
        )

        return self._save_subscription_state(
            uid=uid,
            state={
                "status": status,
                "provider_status": provider_status or "disabled",
                "cancel_at_period_end": False,
                "current_period_end": next_payment_date,
            },
            event_time=event_time,
        )

    def _paystack_invoice_failed(
        self,
        data: dict,
    ) -> dict:
        subscription = self._paystack_subscription_data(data)

        subscription_code = (
            subscription.get("subscription_code")
            or data.get("subscription_code")
        )

        uid = self._find_uid_by_subscription(
            "paystack",
            subscription_code,
        )

        if not uid:
            customer = self._paystack_customer_data(data)

            uid = self._find_uid_by_customer(
                "paystack",
                customer.get("customer_code"),
            )

        if not uid:
            raise WebhookProcessingError(
                "Paystack invoice.payment_failed event has no matching user.",
                code="subscription_user_not_found",
            )

        event_time = (
            _parse_datetime(data.get("updatedAt"))
            or _parse_datetime(data.get("updated_at"))
            or utcnow()
        )

        return self._save_subscription_state(
            uid=uid,
            state={
                "status": "past_due",
                "provider_status": "payment_failed",
                "last_payment_failed_at": event_time,
            },
            event_time=event_time,
        )
