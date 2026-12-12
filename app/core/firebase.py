
"""Firebase Admin initialization and verified request identity for Vardinal."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from typing import Any


@dataclass(frozen=True)
class Principal:
    """Verified identity extracted from a Firebase ID token."""

    uid: str
    email: str | None
    email_verified: bool
    provider: str | None
    claims: dict[str, Any]


@lru_cache(maxsize=1)
def firebase_app():
    """Return the initialized Firebase Admin application."""

    try:
        import firebase_admin
        from firebase_admin import credentials
    except ImportError as exc:
        raise RuntimeError(
            "firebase-admin is required for Firebase operations"
        ) from exc

    try:
        return firebase_admin.get_app()

    except ValueError:
        from app.core.config import settings

        if settings.firebase_service_account_json:
            credential_data = json.loads(
                settings.firebase_service_account_json
            )

            credential = credentials.Certificate(credential_data)

            return firebase_admin.initialize_app(
                credential,
                {"projectId": settings.firebase_project_id},
            )

        if settings.google_application_credentials:
            credential = credentials.Certificate(
                settings.google_application_credentials
            )

            return firebase_admin.initialize_app(
                credential,
                {"projectId": settings.firebase_project_id},
            )

        return firebase_admin.initialize_app(
            options={"projectId": settings.firebase_project_id}
        )


def verify_id_token(
    token: str,
    *,
    check_revoked: bool = True,
) -> Principal:
    """Verify a Firebase ID token and return its authenticated identity."""

    from firebase_admin import auth

    decoded = auth.verify_id_token(
        token,
        app=firebase_app(),
        check_revoked=check_revoked,
    )

    uid = decoded.get("uid") or decoded.get("sub")

    if not uid:
        raise ValueError("Firebase token has no subject")

    firebase = decoded.get("firebase") or {}
    identities = firebase.get("identities") or {}

    provider = (
        "google.com"
        if identities.get("google.com")
        else ("password" if decoded.get("email") else None)
    )

    return Principal(
        uid=str(uid),
        email=decoded.get("email"),
        email_verified=bool(decoded.get("email_verified")),
        provider=provider,
        claims=decoded,
    )
