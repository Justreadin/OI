"""Public, signature-verified payment-provider webhook endpoints.

These endpoints intentionally do not require Firebase authentication. Paddle
and Paystack authenticate deliveries using their respective webhook
signatures, which are verified by BillingWebhookService against raw bytes.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from app.services.billing.webhooks import (
    BillingWebhookService,
    WebhookError,
)
from app.services.persistence.firestore_repositories import FirestoreClient


log = logging.getLogger("vardinal.billing.webhook_routes")

router = APIRouter(
    prefix="/api/webhooks",
    tags=["billing-webhooks"],
)

MAX_WEBHOOK_BODY_BYTES = 1 * 1024 * 1024


def _get_db():
    """Return the configured Firestore client without user authentication."""

    try:
        return FirestoreClient().client
    except Exception as exc:
        log.exception("Firestore is unavailable for billing webhook processing")
        raise HTTPException(
            status_code=503,
            detail={
                "code": "billing_webhook_storage_unavailable",
                "message": "Billing webhook processing is temporarily unavailable.",
            },
            headers={"Retry-After": "30"},
        ) from exc


async def _read_raw_body(request: Request) -> bytes:
    """Read exact request bytes and enforce a webhook-specific size limit."""

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            declared_length = int(content_length)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_content_length"},
            ) from exc

        if declared_length < 0 or declared_length > MAX_WEBHOOK_BODY_BYTES:
            raise HTTPException(
                status_code=413,
                detail={"code": "webhook_body_too_large"},
            )

    raw_body = await request.body()

    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        raise HTTPException(
            status_code=413,
            detail={"code": "webhook_body_too_large"},
        )

    if not raw_body:
        raise HTTPException(
            status_code=400,
            detail={"code": "empty_webhook_body"},
        )

    return raw_body


def _raise_webhook_http_error(exc: WebhookError) -> None:
    headers = {"Retry-After": "30"} if exc.status_code >= 500 else None
    raise HTTPException(
        status_code=exc.status_code,
        detail={
            "code": exc.code,
            "message": str(exc),
        },
        headers=headers,
    ) from exc


def _response(result: dict) -> JSONResponse:
    """Return 503 for an event currently owned by another live worker.

    A completed duplicate is safely acknowledged with 200. A concurrent
    delivery still being processed is not acknowledged permanently, so the
    provider can retry if the current worker subsequently fails.
    """

    if result.get("processing"):
        return JSONResponse(
            status_code=503,
            content={
                "received": True,
                "processed": False,
                "retry": True,
                "event_id": result.get("event_id"),
                "message": "This webhook event is already being processed.",
            },
            headers={"Retry-After": "15"},
        )

    return JSONResponse(status_code=200, content=result)


@router.post("/paddle")
async def paddle_webhook(
    request: Request,
    paddle_signature: str | None = Header(
        default=None,
        alias="Paddle-Signature",
    ),
):
    """Receive and verify Paddle webhook deliveries."""

    raw_body = await _read_raw_body(request)
    service = BillingWebhookService(_get_db())

    try:
        result = service.handle_paddle(
            raw_body=raw_body,
            signature=paddle_signature,
        )
    except WebhookError as exc:
        _raise_webhook_http_error(exc)

    return _response(result)


@router.post("/paystack")
async def paystack_webhook(
    request: Request,
    paystack_signature: str | None = Header(
        default=None,
        alias="Paystack-Signature",
    ),
    legacy_signature: str | None = Header(
        default=None,
        alias="x-paystack-signature",
    ),
):
    """Receive and verify modern or legacy Paystack webhook deliveries."""

    raw_body = await _read_raw_body(request)
    service = BillingWebhookService(_get_db())

    try:
        result = service.handle_paystack(
            raw_body=raw_body,
            modern_signature=paystack_signature,
            legacy_signature=legacy_signature,
        )
    except WebhookError as exc:
        _raise_webhook_http_error(exc)

    return _response(result)
