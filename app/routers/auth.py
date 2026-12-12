
"""Firebase-authenticated account and onboarding API."""

from __future__ import annotations

import time

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from firebase_admin import auth
from google.cloud import firestore

from app.core.firebase import Principal, verify_id_token
from app.models.auth import (
    BootstrapRequest,
    DeleteAccountRequest,
    OnboardingRequest,
    RegionPreferencesRequest,
)
from app.services.candidate.region_intelligence import (
    normalize_region_preferences,
    regional_defaults,
)
from app.services.candidate.regional_identity import (
    detect_regional_identity,
    persist_regional_identity,
)
from app.services.billing.service import BillingService
from app.services.persistence.firestore_repositories import (
    FirestoreClient,
    UserRepository,
)


router = APIRouter(tags=["auth"])


def get_principal(
    authorization: str | None = Header(default=None),
) -> Principal:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            401,
            "Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return verify_id_token(authorization.split(" ", 1)[1])
    except Exception:
        raise HTTPException(
            401,
            "Invalid or expired authentication token",
        )


def get_db():
    try:
        return FirestoreClient().client
    except Exception:
        raise HTTPException(
            503,
            "Firebase services are not configured",
        )


def get_active_principal(
    authorization: str | None = Header(default=None),
) -> Principal:
    principal = get_principal(authorization)
    db = get_db()
    account = UserRepository(db).get(principal.uid)

    if not account:
        raise HTTPException(
            403,
            "Initialize your Vardinal workspace before accessing private records",
        )

    if account.get("account_status") in {
        "DISABLED",
        "DELETION_PENDING",
        "DELETED",
    }:
        raise HTTPException(403, "Account is not active")

    return principal


@router.get("/api/me")
def me(
    user: Principal = Depends(get_principal),
    db=Depends(get_db),
):
    data = UserRepository(db).get(user.uid)

    if not data:
        raise HTTPException(
            404,
            "Account workspace has not been initialized",
        )

    if data.get("account_status") in {
        "DISABLED",
        "DELETION_PENDING",
        "DELETED",
    }:
        raise HTTPException(403, "Account is not active")

    return {
        "uid": user.uid,
        "email": user.email,
        "email_verified": user.email_verified,
        "provider": user.provider,
        "account": data,
    }


@router.post("/api/bootstrap")
def bootstrap(
    payload: BootstrapRequest,
    request: Request,
    user: Principal = Depends(get_principal),
    db=Depends(get_db),
):
    data, created = UserRepository(db).ensure(
        user.uid,
        email=user.email,
        display_name=payload.display_name,
        email_verified=user.email_verified,
        provider=user.provider,
    )

    # Regional identity is private, system-managed and distinct
    # from candidate preferences.
    identity = persist_regional_identity(
        db.collection("users").document(user.uid),
        detect_regional_identity(request.headers),
    )

    # Billing trial initialisation.
    #
    # This operation is idempotent:
    # - First eligible bootstrap creates the seven-day trial.
    # - Subsequent bootstrap calls do not restart or extend it.
    # - Accounts that have already used their trial are not granted
    #   another trial.
    #
    # BillingService owns the subscription lifecycle and persistence.
    billing_state, trial_created = BillingService(db).ensure_trial(
        user.uid,
        user.email,
    )

    return {
        "created": created,
        "account": data,
        "onboarding_required": data.get("onboarding_status") != "completed",
        "regional_identity": {
            "status": identity.get("status"),
            "country_code": identity.get("country_code"),
            "user_editable": False,
        },
        "subscription": {
            "plan_id": billing_state.get("plan_id"),
            "status": billing_state.get("status"),
            "trial_ends_at": billing_state.get("trial_ends_at"),
        },
    }


@router.get("/api/regional-identity")
def get_regional_identity(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    """Read-only system inference. Candidate preferences are managed separately."""

    snap = (
        db.collection("users")
        .document(user.uid)
        .collection("regional_identity")
        .document("current")
        .get()
    )

    identity = snap.to_dict() or {
        "status": "unconfirmed",
        "country_code": None,
        "user_editable": False,
    }

    return {
        "regional_identity": identity,
        "correction": "controlled_verification_required",
        "editable": False,
        "pricing": "not_enabled_in_this_release",
    }


@router.patch("/api/onboarding")
def update_onboarding(
    payload: OnboardingRequest,
    user: Principal = Depends(get_principal),
    db=Depends(get_db),
):
    repo = UserRepository(db)
    account = repo.get(user.uid)

    if not account:
        raise HTTPException(404, "Workspace not initialized")

    repo.update_onboarding(
        user.uid,
        payload.step,
        payload.status,
    )

    return {
        "updated": True,
        "step": payload.step,
        "status": payload.status,
    }

@router.get("/api/account/deletion-request")
def get_account_deletion_request(
    user: Principal = Depends(get_principal),
    db=Depends(get_db),
):
    """Return the authenticated user's account deletion request status.

    This is deliberately separate from the POST endpoint:
    - GET only reads the deletion request.
    - POST creates and queues a deletion request.

    Use get_principal rather than get_active_principal so that a
    deletion-pending account can still retrieve its request status
    while its authentication session remains valid.
    """

    request_ref = (
        db.collection("account_deletion_requests")
        .document(user.uid)
    )

    snapshot = request_ref.get()

    if not snapshot.exists:
        return {"request": None}

    data = snapshot.to_dict() or {}

    requested_at = data.get("requested_at")
    if isinstance(requested_at, datetime):
        requested_at = requested_at.isoformat()

    created_at = data.get("created_at")
    if isinstance(created_at, datetime):
        created_at = created_at.isoformat()

    return {
        "request": {
            "status": data.get("status"),
            "requested_at": requested_at,
            "created_at": created_at,
        }
    }


@router.post("/api/account/deletion-request")
def request_account_deletion(
    payload: DeleteAccountRequest,
    user: Principal = Depends(get_principal),
    db=Depends(get_db),
):
    """Queue account deletion after a recent Firebase re-authentication.

    The API never performs a partial recursive delete inline. A worker must
    process the durable request across Firestore, Cloudinary and integrations.
    """

    if payload.confirmation != "DELETE MY ACCOUNT":
        raise HTTPException(
            400,
            "Exact confirmation phrase is required",
        )

    auth_time = int(user.claims.get("auth_time", 0) or 0)

    if not auth_time or time.time() - auth_time > 300:
        raise HTTPException(
            401,
            "Re-authenticate within the last five minutes before requesting deletion",
        )

    repo = UserRepository(db)
    account = repo.get(user.uid)

    if not account:
        raise HTTPException(404, "Account workspace not found")

    if account.get("account_status") == "DELETED":
        return {"status": "already_deleted"}

    request_ref = (
        db.collection("account_deletion_requests")
        .document(user.uid)
    )
    user_ref = db.collection("users").document(user.uid)
    stamp = datetime.now(timezone.utc)

    tx = db.transaction()

    @firestore.transactional
    def queue_delete(transaction):
        account_snap = user_ref.get(transaction=transaction)

        if not account_snap.exists:
            raise HTTPException(404, "Account workspace not found")

        state = (account_snap.to_dict() or {}).get("account_status")

        if state in {"DELETION_PENDING", "DELETED"}:
            return False

        transaction.set(
            request_ref,
            {
                "uid": user.uid,
                "status": "pending",
                "requested_at": stamp,
                "requested_by_uid": user.uid,
            },
            merge=True,
        )

        transaction.set(
            user_ref,
            {
                "account_status": "DELETION_PENDING",
                "deletion_lock": True,
                "updated_at": stamp,
            },
            merge=True,
        )

        return True

    queue_delete(tx)

    try:
        auth.revoke_refresh_tokens(user.uid)
        auth.update_user(user.uid, disabled=True)

    except Exception as exc:
        # Preserve the durable request; an operator/worker can retry
        # the Auth action.
        request_ref.set(
            {"auth_disable_error": str(exc)[:1000]},
            merge=True,
        )

    return {
        "status": "deletion_pending",
        "message": (
            "Access is being disabled. Data and external assets will be "
            "removed by the deletion worker after reconciliation."
        ),
    }


@router.get("/api/region-preferences")
def get_region_preferences(
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    snap = (
        db.collection("users")
        .document(user.uid)
        .collection("settings")
        .document("preferences")
        .get()
    )

    data = snap.to_dict() or {}
    code = data.get("residence_country")

    defaults = (
        regional_defaults(code)
        if code
        else {
            "country_code": "",
            "region": "global",
            "pricing_enabled": False,
            "pricing_policy": "not_configured",
            "currency": "",
            "tax_policy": "not_configured",
            "legal_review_required": True,
        }
    )

    return {
        "preferences": data,
        "regional_context": defaults,
        "location_inference": "disabled_candidate_declared_only",
    }


@router.patch("/api/region-preferences")
def update_region_preferences(
    payload: RegionPreferencesRequest,
    user: Principal = Depends(get_active_principal),
    db=Depends(get_db),
):
    try:
        changes = normalize_region_preferences(
            payload.model_dump(exclude_unset=True)
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    if not changes:
        raise HTTPException(
            400,
            "No supported regional preferences supplied",
        )

    ref = (
        db.collection("users")
        .document(user.uid)
        .collection("settings")
        .document("preferences")
    )

    ref.set(
        {
            **changes,
            "region_preferences_updated_at": datetime.now(timezone.utc),
        },
        merge=True,
    )

    return {
        "updated": True,
        "preferences": changes,
        "location_inference": "disabled_candidate_declared_only",
        "pricing": "not_enabled_in_this_release",
    }
