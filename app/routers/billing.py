
"""Public pricing and authenticated subscription endpoints."""

from __future__ import annotations

import logging
import os

from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.core.firebase import Principal
from app.routers.auth import get_active_principal, get_db

from app.services.billing.catalog import PRICING_VERSION
from app.services.billing.provider_repository import BillingProviderRepository
from app.services.billing.providers import (
    BillingProviderError,
    BillingProviderRequestError,
    BillingProviders,
)
from app.services.billing.service import (
    AccessCodeError,
    BillingService,
)
from app.services.candidate.regional_identity import (
    detect_regional_identity,
)


log = logging.getLogger("vardinal.billing.routes")

router = APIRouter(tags=["billing"])


# -------------------------------------------------------------
# Request models
# -------------------------------------------------------------

class TrialRequest(BaseModel):
    pass


class CheckoutRequest(BaseModel):
    plan_id: str = Field(
        pattern="^(plus|pro)$"
    )

    billing_interval: str = Field(
        pattern="^(monthly|quarterly|annual)$"
    )

    billing_country: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
    )

    billing_region: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
    )

    force_provider: str | None = Field(
        default=None,
        pattern="^(paystack|paddle)$",
    )


class CancelRequest(BaseModel):
    at_period_end: bool = True


class RedeemAccessCodeRequest(BaseModel):
    code: str = Field(
        min_length=8,
        max_length=128,
    )


class IssueAccessCodeRequest(BaseModel):
    plan_id: str = Field(
        pattern="^(plus|pro)$"
    )

    duration_days: int = Field(
        ge=1,
        le=3650,
    )

    expires_in_days: int = Field(
        default=30,
        ge=1,
        le=3650,
    )

    max_redemptions: int = Field(
        default=1,
        ge=1,
        le=10000,
    )

    note: str | None = Field(
        default=None,
        max_length=200,
    )


# -------------------------------------------------------------
# Regional and checkout helpers
# -------------------------------------------------------------

def _country_from_request(request: Request):
    identity = detect_regional_identity(
        request.headers
    )

    return identity.get("country_code")


def _valid_checkout_url(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False

    parsed = urlparse(value.strip())

    return (
        parsed.scheme == "https"
        and bool(parsed.netloc)
    )


def _assert_checkout_matches_price(
    checkout: dict,
    price: dict,
) -> None:
    """Fail closed if the provider adapter returns a different purchase."""

    expected = {
        "provider": price["provider"],
        "plan_id": price["plan_id"],
        "billing_interval": price["billing_interval"],
        "billing_country": price["billing_country"],
        "billing_region": price["billing_region"],
        "currency": price["currency"],
        "price_amount": price["price_amount"],
        "pricing_version": price["pricing_version"],
    }

    for field, expected_value in expected.items():
        if checkout.get(field) != expected_value:
            raise BillingProviderRequestError(
                "The payment provider returned checkout details that "
                "do not match Vardinal's authoritative catalogue "
                f"({field}).",
                provider=price["provider"],
                code="provider_checkout_mismatch",
                retryable=False,
                status_code=502,
            )

    if not checkout.get("provider_reference"):
        raise BillingProviderRequestError(
            "The payment provider did not return a checkout reference.",
            provider=price["provider"],
            code="provider_reference_missing",
            retryable=False,
            status_code=502,
        )

    if not _valid_checkout_url(
        checkout.get("checkout_url")
    ):
        raise BillingProviderRequestError(
            "The payment provider did not return a valid secure "
            "checkout URL.",
            provider=price["provider"],
            code="checkout_url_invalid",
            retryable=False,
            status_code=502,
        )


# -------------------------------------------------------------
# Billing operator authorization
# -------------------------------------------------------------

def _require_billing_operator(user: Principal):
    """Restrict access-code issuance and revocation to trusted operators."""

    claims = getattr(user, "claims", None) or {}

    roles = claims.get("roles") or []

    if isinstance(roles, str):
        roles = [roles]

    allowlist = {
        item.strip()
        for item in os.getenv(
            "VARDINAL_OPERATOR_UIDS",
            "",
        ).split(",")
        if item.strip()
    }

    allowed = (
        claims.get("admin") is True
        or claims.get("operator") is True
        or any(
            str(role).lower() in {"admin", "operator"}
            for role in roles
        )
        or user.uid in allowlist
    )

    if not allowed:
        raise HTTPException(
            status_code=403,
            detail=(
                "Access-code management is restricted "
                "to Vardinal operators."
            ),
        )

    return user


# -------------------------------------------------------------
# Public regional pricing
# -------------------------------------------------------------

@router.get("/api/billing/plans")
def get_plans(
    request: Request,
    billing_country: str | None = Query(
        default=None,
        min_length=2,
        max_length=2,
    ),
):
    """Public regional pricing. Browser/IP guesses are display hints only."""

    country = (
        billing_country
        or _country_from_request(request)
        or "US"
    ).upper()

    return BillingService.catalog_for_request(country)


# -------------------------------------------------------------
# Subscription
# -------------------------------------------------------------

@router.get("/api/billing/subscription")
def get_subscription(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    return BillingService(db).subscription(user.uid)


# -------------------------------------------------------------
# Access-code redemption
# -------------------------------------------------------------

@router.post("/api/billing/redeem")
def redeem_access_code(
    payload: RedeemAccessCodeRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Redeem an access code and activate its associated subscription."""

    try:
        result = BillingService(db).redeem_access_code(
            user.uid,
            payload.code,
        )

        log.info(
            "Subscription access code redeemed | uid=%s | plan=%s",
            user.uid,
            result.get("plan_id"),
        )

        return result

    except AccessCodeError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.code,
                "message": str(exc),
            },
        ) from exc

    except Exception as exc:
        log.exception(
            "Unexpected access-code redemption failure | uid=%s",
            user.uid,
        )

        raise HTTPException(
            status_code=503,
            detail={
                "code": "redemption_unavailable",
                "message": (
                    "The access code could not be processed. "
                    "Please try again."
                ),
            },
        ) from exc


# -------------------------------------------------------------
# Access-code issuance (operator only)
# -------------------------------------------------------------

@router.post("/api/billing/access-codes")
def issue_access_code(
    payload: IssueAccessCodeRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Issue a subscription access code. Operator-only."""

    _require_billing_operator(user)

    try:
        result = BillingService(db).create_access_code(
            plan_id=payload.plan_id,
            duration_days=payload.duration_days,
            expires_in_days=payload.expires_in_days,
            max_redemptions=payload.max_redemptions,
            created_by=user.uid,
            note=payload.note,
        )

        log.info(
            "Subscription access code issued | "
            "operator=%s | plan=%s | duration_days=%s | "
            "max_redemptions=%s",
            user.uid,
            payload.plan_id,
            payload.duration_days,
            payload.max_redemptions,
        )

        # The plaintext code is returned once and is not
        # persisted in the database.
        return {
            "status": "created",
            **result,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        log.exception(
            "Access-code issuance failed | operator=%s",
            user.uid,
        )

        raise HTTPException(
            status_code=503,
            detail="Could not issue the access code.",
        ) from exc


# -------------------------------------------------------------
# Access-code revocation (operator only)
# -------------------------------------------------------------

@router.post("/api/billing/access-codes/{code_id}/revoke")
def revoke_access_code(
    code_id: str,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Revoke an access code. Operator-only."""

    _require_billing_operator(user)

    service = BillingService(db)

    revoked = service.revoke_access_code(
        code_id,
        revoked_by=user.uid,
    )

    if not revoked:
        raise HTTPException(
            status_code=404,
            detail="Active access code not found.",
        )

    log.info(
        "Subscription access code revoked | "
        "operator=%s | code_id=%s",
        user.uid,
        code_id,
    )

    return {
        "status": "revoked",
        "code_id": code_id,
    }


# -------------------------------------------------------------
# Trial activation
# -------------------------------------------------------------

@router.post("/api/billing/trial")
def start_trial(
    payload: TrialRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    service = BillingService(db)

    service.ensure_trial(
        user.uid,
        user.email,
    )

    return service.subscription(user.uid)


# -------------------------------------------------------------
# Checkout
# -------------------------------------------------------------

@router.post("/api/billing/checkout")
def create_checkout(
    payload: CheckoutRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Create a provider checkout and persist its webhook correlation record.

    Prices are resolved exclusively by the server-side catalogue. The
    provider adapter independently resolves the same purchase and returns a
    normalized result; this route verifies that result before persisting it.

    A subscription is not activated here. Only a verified provider webhook
    can grant paid entitlements.
    """

    service = BillingService(db)

    current = service.repo.get_subscription(
        user.uid
    ) or {}

    # Billing jurisdiction is taken from the user's previously selected
    # billing country or the explicit checkout declaration. Request/IP
    # location is deliberately not treated as proof of billing residence.
    country = (
        current.get("billing_country")
        or payload.billing_country
        or ""
    ).upper() or None

    try:
        price = service.resolve_checkout_price(
            payload.plan_id,
            payload.billing_interval,
            country,
            payload.billing_region,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    if (
        payload.force_provider
        and payload.force_provider != price["provider"]
    ):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "provider_region_mismatch",
                "message": (
                    "The selected provider does not serve "
                    "this billing region."
                ),
                "required_provider": price["provider"],
            },
        )

    providers = BillingProviders()

    try:
        checkout = providers.create_checkout(
            uid=user.uid,
            email=user.email,
            plan_id=payload.plan_id,
            billing_interval=payload.billing_interval,
            billing_country=price["billing_country"],
            billing_region=price["billing_region"],
        )

        if not isinstance(checkout, dict):
            raise BillingProviderRequestError(
                "The payment provider returned an invalid checkout response.",
                provider=price["provider"],
                code="invalid_provider_response",
                retryable=False,
                status_code=502,
            )

        _assert_checkout_matches_price(
            checkout,
            price,
        )

    except BillingProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail(),
        ) from exc

    except Exception as exc:
        log.exception(
            "Unexpected provider checkout initialization failure "
            "for uid=%s",
            user.uid,
        )

        raise HTTPException(
            status_code=502,
            detail={
                "code": "provider_checkout_initialization_failed",
                "message": (
                    "Unable to initialize payment checkout. "
                    "Please try again."
                ),
            },
        ) from exc

    provider_repo = BillingProviderRepository(db)

    try:
        saved = provider_repo.save_checkout_session(
            uid=user.uid,
            provider=checkout["provider"],
            provider_reference=checkout["provider_reference"],
            checkout_url=checkout["checkout_url"],
            plan_id=price["plan_id"],
            billing_interval=price["billing_interval"],
            billing_country=price["billing_country"],
            billing_region=price["billing_region"],
            currency=price["currency"],
            price_amount=price["price_amount"],
            pricing_version=PRICING_VERSION,
            provider_status=checkout.get("provider_status"),
            metadata={
                "email": (
                    (user.email or "").strip().lower()
                ),
                "provider_plan_code": checkout.get("plan_code"),
            },
        )

    except ValueError as exc:
        log.exception(
            "Provider checkout reference collision for uid=%s "
            "provider=%s",
            user.uid,
            price["provider"],
        )

        raise HTTPException(
            status_code=409,
            detail={
                "code": "checkout_reference_conflict",
                "message": (
                    "The provider checkout reference conflicts "
                    "with an existing checkout."
                ),
            },
        ) from exc

    except Exception as exc:
        # Provider initialization has already succeeded. Do not report a
        # successful checkout because webhook correlation could not be
        # persisted. The provider session remains unactivated and expires
        # according to the provider's own checkout lifecycle.
        log.exception(
            "Could not persist provider checkout for uid=%s "
            "provider=%s reference=%s",
            user.uid,
            price["provider"],
            checkout.get("provider_reference"),
        )

        raise HTTPException(
            status_code=503,
            detail={
                "code": "checkout_persistence_failed",
                "message": (
                    "Checkout was initialized but could not be safely "
                    "recorded. No subscription access has been granted. "
                    "Contact support before retrying."
                ),
            },
            headers={"Retry-After": "30"},
        ) from exc

    return {
        "status": "checkout_created",
        "checkout_id": saved["checkout_id"],
        "provider": price["provider"],
        "provider_reference": checkout["provider_reference"],
        "checkout_url": checkout["checkout_url"],
        "plan_id": price["plan_id"],
        "billing_interval": price["billing_interval"],
        "billing_country": price["billing_country"],
        "billing_region": price["billing_region"],
        "currency": price["currency"],
        "price_amount": price["price_amount"],
        "pricing_version": price["pricing_version"],
        "created": saved["created"],
    }


# -------------------------------------------------------------
# Payment-provider portal and subscription management
# -------------------------------------------------------------

@router.post("/api/billing/portal")
def billing_portal(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    raise HTTPException(
        status_code=503,
        detail=(
            "The payment-provider customer portal "
            "is not configured yet."
        ),
    )


@router.post("/api/billing/cancel")
def cancel_subscription(
    payload: CancelRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    raise HTTPException(
        status_code=503,
        detail=(
            "Subscription cancellation will be enabled with "
            "the payment-provider integration."
        ),
    )


@router.post("/api/billing/resume")
def resume_subscription(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    raise HTTPException(
        status_code=503,
        detail=(
            "Subscription resumption will be enabled with "
            "the payment-provider integration."
        ),
    )
