
"""Payment provider adapters for Vardinal.

Responsibilities:
- Load and validate the provisioned provider catalog manifest.
- Enforce provider environment and credential consistency.
- Resolve provider resource IDs from Vardinal's authoritative pricing catalog.
- Initialize Paddle and Paystack checkout sessions.
- Normalize provider responses for the billing application.

This module does not:
- Activate subscriptions.
- Grant entitlements.
- Process webhooks.
- Persist subscription state.

Those responsibilities belong to the billing domain and verified webhook
processing layer.
"""

from __future__ import annotations

import json
import logging
import secrets

from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.config import settings
from app.services.billing.catalog import (
    PRICING_VERSION,
    resolve_price,
)


log = logging.getLogger("vardinal.billing.providers")


PADDLE_SANDBOX_URL = "https://sandbox-api.paddle.com"
PADDLE_PRODUCTION_URL = "https://api.paddle.com"

PAYSTACK_API_URL = "https://api.paystack.co"

PADDLE_API_VERSION = "1"

# Paystack previously returned Cloudflare Error 1010 when requests
# used Python's default urllib User-Agent. This is the browser-style
# User-Agent that successfully passed the user's sandbox provisioning.
PAYSTACK_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/51.0.2704.103 Safari/537.36"
)

SUPPORTED_PROVIDERS = {"paddle", "paystack"}

SUPPORTED_INTERVALS = {
    "monthly",
    "quarterly",
    "annual",
}


class BillingProviderError(RuntimeError):
    """Base exception for payment provider failures."""

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        code: str = "billing_provider_error",
        retryable: bool = False,
        status_code: int = 502,
    ):
        self.provider = provider
        self.code = code
        self.retryable = retryable
        self.status_code = status_code

        super().__init__(message)

    def detail(self) -> dict:
        return {
            "code": self.code,
            "provider": self.provider,
            "message": str(self),
            "retryable": self.retryable,
        }


class BillingProviderConfigurationError(BillingProviderError):
    """Raised when provider configuration is missing or invalid."""

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
    ):
        super().__init__(
            message,
            provider=provider,
            code="payment_provider_not_configured",
            retryable=False,
            status_code=503,
        )


class BillingProviderRequestError(BillingProviderError):
    """Raised when a payment provider rejects or fails a request."""


def _setting(name: str, default: str = "") -> str:
    """Read a setting without requiring every deployment to define it."""

    value = getattr(settings, name, default)

    if value is None:
        return default

    return str(value).strip()


def _project_root() -> Path:
    """Return the Vardinal project root."""

    return Path(__file__).resolve().parents[3]


def _manifest_path() -> Path:
    configured = _setting(
        "billing_provider_manifest_path",
        "billing_provider_catalog_sandbox.json",
    )

    path = Path(configured).expanduser()

    if not path.is_absolute():
        path = _project_root() / path

    return path.resolve()


def _load_manifest() -> dict:
    """Load and validate the provider resource manifest."""

    path = _manifest_path()

    if not path.is_file():
        raise BillingProviderConfigurationError(
            "The provider catalog manifest does not exist. "
            f"Expected: {path}"
        )

    try:
        manifest = json.loads(
            path.read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise BillingProviderConfigurationError(
            "The provider catalog manifest could not be read."
        ) from exc

    if not isinstance(manifest, dict):
        raise BillingProviderConfigurationError(
            "The provider catalog manifest has an invalid structure."
        )

    manifest_version = manifest.get("pricing_version")

    if manifest_version != PRICING_VERSION:
        raise BillingProviderConfigurationError(
            "The provider catalog manifest does not match "
            f"the active pricing version. Expected "
            f"{PRICING_VERSION}; received {manifest_version!r}."
        )

    paddle = manifest.get("paddle")
    paystack = manifest.get("paystack")

    if not isinstance(paddle, dict):
        raise BillingProviderConfigurationError(
            "Paddle catalog mapping is missing from the manifest.",
            provider="paddle",
        )

    if not isinstance(paystack, dict):
        raise BillingProviderConfigurationError(
            "Paystack catalog mapping is missing from the manifest.",
            provider="paystack",
        )

    paddle.setdefault("products", {})
    paddle.setdefault("prices", {})
    paystack.setdefault("plans", {})

    for section, key in (
        (paddle, "products"),
        (paddle, "prices"),
        (paystack, "plans"),
    ):
        if not isinstance(section.get(key), dict):
            raise BillingProviderConfigurationError(
                f"Invalid provider manifest section: {key}."
            )

    return manifest


def _request_json(
    *,
    provider: str,
    base_url: str,
    path: str,
    method: str,
    token: str,
    payload: dict | None = None,
) -> dict:
    """Perform an authenticated JSON request to a payment provider."""

    url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"

    body = None

    if payload is not None:
        body = json.dumps(
            payload,
            separators=(",", ":"),
        ).encode("utf-8")

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

    if provider == "paddle":
        headers["Paddle-Version"] = PADDLE_API_VERSION

    elif provider == "paystack":
        headers["User-Agent"] = PAYSTACK_USER_AGENT

    request = Request(
        url,
        data=body,
        headers=headers,
        method=method,
    )

    try:
        with urlopen(request, timeout=30) as response:
            raw = response.read().decode("utf-8")

    except HTTPError as exc:
        response_body = exc.read().decode(
            "utf-8",
            errors="replace",
        )

        log.warning(
            "%s API returned HTTP %s for %s %s",
            provider,
            exc.code,
            method,
            path,
        )

        raise BillingProviderRequestError(
            f"{provider.title()} rejected the request "
            f"with HTTP {exc.code}: {response_body[:1000]}",
            provider=provider,
            code=f"{provider}_api_error",
            retryable=exc.code >= 500 or exc.code == 429,
            status_code=502,
        ) from exc

    except (URLError, TimeoutError) as exc:
        log.exception(
            "%s API connection failed",
            provider,
        )

        raise BillingProviderRequestError(
            f"Unable to reach {provider.title()}.",
            provider=provider,
            code=f"{provider}_connection_error",
            retryable=True,
        ) from exc

    try:
        result = json.loads(raw)

    except json.JSONDecodeError as exc:
        raise BillingProviderRequestError(
            f"{provider.title()} returned invalid JSON.",
            provider=provider,
            code=f"{provider}_invalid_response",
        ) from exc

    if not isinstance(result, dict):
        raise BillingProviderRequestError(
            f"{provider.title()} returned an unexpected response.",
            provider=provider,
            code=f"{provider}_invalid_response",
        )

    if provider == "paystack" and result.get("status") is not True:
        raise BillingProviderRequestError(
            result.get("message") or "Paystack rejected the request.",
            provider=provider,
            code="paystack_request_rejected",
        )

    if provider == "paddle" and not isinstance(
        result.get("data"),
        dict,
    ):
        raise BillingProviderRequestError(
            "Paddle returned a response without a data object.",
            provider=provider,
            code="paddle_invalid_response",
        )

    return result


class BillingProviders:
    """Coordinates Vardinal's Paddle and Paystack adapters."""

    def __init__(self):
        self._manifest: dict | None = None

    @property
    def manifest(self) -> dict:
        if self._manifest is None:
            self._manifest = _load_manifest()

        return self._manifest

    # ---------------------------------------------------------
    # Environment validation
    # ---------------------------------------------------------

    @staticmethod
    def _paddle_environment() -> str:
        environment = _setting(
            "paddle_environment",
            "sandbox",
        ).lower()

        if environment not in {"sandbox", "production"}:
            raise BillingProviderConfigurationError(
                "PADDLE_ENVIRONMENT must be sandbox or production.",
                provider="paddle",
            )

        return environment

    @staticmethod
    def _paddle_credentials() -> tuple[str, str]:
        environment = BillingProviders._paddle_environment()

        api_key = _setting("paddle_api_key")

        if not api_key:
            raise BillingProviderConfigurationError(
                "PADDLE_API_KEY is not configured.",
                provider="paddle",
            )

        expected_prefix = (
            "pdl_sdbx_apikey_"
            if environment == "sandbox"
            else "pdl_live_apikey_"
        )

        if not api_key.startswith(expected_prefix):
            raise BillingProviderConfigurationError(
                "The Paddle API key does not match the configured "
                f"{environment} environment.",
                provider="paddle",
            )

        base_url = (
            PADDLE_SANDBOX_URL
            if environment == "sandbox"
            else PADDLE_PRODUCTION_URL
        )

        return api_key, base_url

    @staticmethod
    def _paystack_credentials() -> str:
        secret_key = _setting("paystack_secret_key")

        if not secret_key:
            raise BillingProviderConfigurationError(
                "PAYSTACK_SECRET_KEY is not configured.",
                provider="paystack",
            )

        if not secret_key.startswith(("sk_test_", "sk_live_")):
            raise BillingProviderConfigurationError(
                "PAYSTACK_SECRET_KEY must be a valid Paystack "
                "test or live secret key.",
                provider="paystack",
            )

        return secret_key

    def validate_environment(self) -> dict:
        """Validate configured credentials without making API requests."""

        paddle_environment = self._paddle_environment()

        paddle_key = _setting("paddle_api_key")
        paystack_key = _setting("paystack_secret_key")

        if paddle_key:
            self._paddle_credentials()

        if paystack_key:
            self._paystack_credentials()

        if paddle_key and paystack_key:
            paddle_is_live = paddle_environment == "production"
            paystack_is_live = paystack_key.startswith("sk_live_")

            if paddle_is_live != paystack_is_live:
                raise BillingProviderConfigurationError(
                    "Paddle and Paystack credentials are configured "
                    "for different environments."
                )

        return {
            "paddle": {
                "configured": bool(paddle_key),
                "environment": paddle_environment,
            },
            "paystack": {
                "configured": bool(paystack_key),
                "environment": (
                    "live"
                    if paystack_key.startswith("sk_live_")
                    else "test"
                    if paystack_key
                    else None
                ),
            },
            "pricing_version": PRICING_VERSION,
        }

    # ---------------------------------------------------------
    # Catalog resolution
    # ---------------------------------------------------------

    def _price_key(
        self,
        plan_id: str,
        billing_interval: str,
    ) -> str:
        if plan_id not in {"plus", "pro"}:
            raise ValueError("Unsupported Vardinal plan.")

        if billing_interval not in SUPPORTED_INTERVALS:
            raise ValueError("Unsupported billing interval.")

        return f"{plan_id}_{billing_interval}"

    def get_provider_resource(
        self,
        *,
        provider: str,
        plan_id: str,
        billing_interval: str,
    ) -> str:
        """Resolve a provisioned provider price or plan identifier."""

        key = self._price_key(
            plan_id,
            billing_interval,
        )

        if provider == "paddle":
            resource = self.manifest["paddle"]["prices"].get(key)

        elif provider == "paystack":
            resource = self.manifest["paystack"]["plans"].get(key)

        else:
            raise ValueError("Unsupported payment provider.")

        if not resource:
            raise BillingProviderConfigurationError(
                f"No provisioned {provider} resource exists for {key}.",
                provider=provider,
            )

        return resource

    # ---------------------------------------------------------
    # Checkout orchestration
    # ---------------------------------------------------------

    def create_checkout(
        self,
        *,
        uid: str,
        email: str,
        plan_id: str,
        billing_interval: str,
        billing_country: str | None = None,
        billing_region: str | None = None,
    ) -> dict:
        """Initialize checkout for a Vardinal subscription.

        The authoritative price and provider are resolved server-side.
        The caller cannot submit a provider price or plan identifier.
        """

        if not uid or not uid.strip():
            raise ValueError("An authenticated user ID is required.")

        if not email or "@" not in email:
            raise ValueError(
                "A valid account email address is required for checkout."
            )

        price = resolve_price(
            plan_id=plan_id,
            interval=billing_interval,
            country=billing_country,
            region_override=billing_region,
        )

        provider = price["provider"]

        if provider not in SUPPORTED_PROVIDERS:
            raise BillingProviderConfigurationError(
                f"Unsupported provider: {provider}."
            )

        # Validate that the selected provider resource exists before
        # making any external API request.
        self.get_provider_resource(
            provider=provider,
            plan_id=plan_id,
            billing_interval=billing_interval,
        )

        if provider == "paddle":
            return self._create_paddle_checkout(
                uid=uid,
                email=email,
                price=price,
            )

        return self._create_paystack_checkout(
            uid=uid,
            email=email,
            price=price,
        )

    # ---------------------------------------------------------
    # Paddle
    # ---------------------------------------------------------

    def _create_paddle_checkout(
        self,
        *,
        uid: str,
        email: str,
        price: dict[str, Any],
    ) -> dict:
        api_key, base_url = self._paddle_credentials()

        price_id = self.get_provider_resource(
            provider="paddle",
            plan_id=price["plan_id"],
            billing_interval=price["billing_interval"],
        )

        checkout_url = _setting("paddle_checkout_url")

        custom_data = {
            "vardinal_uid": uid,
            "plan_id": price["plan_id"],
            "billing_interval": price["billing_interval"],
            "billing_country": price.get("billing_country"),
            "billing_region": price["billing_region"],
            "pricing_version": PRICING_VERSION,
        }

        payload = {
            "items": [
                {
                    "price_id": price_id,
                    "quantity": 1,
                }
            ],
            "custom_data": custom_data,
        }

        # Optional account-approved Paddle payment-link URL.
        # This is a Paddle checkout page URL, not a post-payment
        # redirect URL.
        if checkout_url:
            payload["checkout"] = {
                "url": checkout_url,
            }

        result = _request_json(
            provider="paddle",
            base_url=base_url,
            path="/transactions",
            method="POST",
            token=api_key,
            payload=payload,
        )

        transaction = result["data"]

        transaction_id = transaction.get("id")
        checkout = transaction.get("checkout") or {}
        authorization_url = checkout.get("url")

        if not transaction_id:
            raise BillingProviderRequestError(
                "Paddle did not return a transaction ID.",
                provider="paddle",
                code="paddle_transaction_missing_id",
            )

        if not authorization_url:
            raise BillingProviderConfigurationError(
                "Paddle created a transaction but did not return a "
                "checkout URL. Configure a default payment link in "
                "Paddle or set PADDLE_CHECKOUT_URL to an approved "
                "checkout page.",
                provider="paddle",
            )

        return {
            "provider": "paddle",
            "checkout_url": authorization_url,
            "provider_reference": transaction_id,
            "provider_status": transaction.get("status"),
            "plan_id": price["plan_id"],
            "billing_interval": price["billing_interval"],
            "billing_country": price.get("billing_country"),
            "billing_region": price["billing_region"],
            "currency": price["currency"],
            "price_amount": price["price_amount"],
            "pricing_version": PRICING_VERSION,
        }

    # ---------------------------------------------------------
    # Paystack
    # ---------------------------------------------------------

    def _create_paystack_checkout(
        self,
        *,
        uid: str,
        email: str,
        price: dict[str, Any],
    ) -> dict:
        secret_key = self._paystack_credentials()

        if price["currency"] != "NGN":
            raise BillingProviderConfigurationError(
                "Paystack checkout is only configured for NGN.",
                provider="paystack",
            )

        plan_code = self.get_provider_resource(
            provider="paystack",
            plan_id=price["plan_id"],
            billing_interval=price["billing_interval"],
        )

        callback_url = _setting(
            "billing_checkout_success_url"
        )

        if not callback_url:
            raise BillingProviderConfigurationError(
                "BILLING_CHECKOUT_SUCCESS_URL is required.",
                provider="paystack",
            )

        if not callback_url.startswith(("https://", "http://")):
            raise BillingProviderConfigurationError(
                "The Paystack callback URL must be an absolute HTTP URL.",
                provider="paystack",
            )

        # Paystack references allow alphanumeric characters and
        # hyphens. The reference is unique to this checkout attempt.
        reference = f"vdr-{secrets.token_hex(16)}"

        metadata = {
            "vardinal_uid": uid,
            "plan_id": price["plan_id"],
            "billing_interval": price["billing_interval"],
            "billing_country": price.get("billing_country"),
            "billing_region": price["billing_region"],
            "pricing_version": PRICING_VERSION,
            "checkout_reference": reference,
        }

        payload = {
            "email": email,
            "plan": plan_code,
            "reference": reference,
            "callback_url": callback_url,
            "metadata": json.dumps(
                metadata,
                separators=(",", ":"),
            ),
        }

        result = _request_json(
            provider="paystack",
            base_url=PAYSTACK_API_URL,
            path="/transaction/initialize",
            method="POST",
            token=secret_key,
            payload=payload,
        )

        transaction = result.get("data") or {}

        authorization_url = transaction.get("authorization_url")
        returned_reference = transaction.get("reference")
        access_code = transaction.get("access_code")

        if not authorization_url or not returned_reference:
            raise BillingProviderRequestError(
                "Paystack did not return a valid checkout response.",
                provider="paystack",
                code="paystack_checkout_incomplete",
            )

        if returned_reference != reference:
            raise BillingProviderRequestError(
                "Paystack returned a transaction reference that "
                "does not match the initiated checkout.",
                provider="paystack",
                code="paystack_reference_mismatch",
            )

        return {
            "provider": "paystack",
            "checkout_url": authorization_url,
            "provider_reference": returned_reference,
            "access_code": access_code,
            "plan_code": plan_code,
            "plan_id": price["plan_id"],
            "billing_interval": price["billing_interval"],
            "billing_country": price.get("billing_country"),
            "billing_region": price["billing_region"],
            "currency": price["currency"],
            "price_amount": price["price_amount"],
            "pricing_version": PRICING_VERSION,
        }
