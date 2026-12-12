
"""Public client configuration."""
from __future__ import annotations

from fastapi import APIRouter

from app.core.config import settings
from app.core.production import firebase_web_config

router = APIRouter(tags=["config"])


def _client_config() -> dict:
    """Return browser-safe Firebase and Paddle configuration.

    Paddle client-side tokens are designed for browser use.
    No provider API keys, webhook secrets, or service-account
    credentials are exposed.
    """
    return {
        **firebase_web_config(),
        "paddleClientSideToken": settings.paddle_client_side_token or "",
        "paddleEnvironment": settings.paddle_environment,
    }


@router.get("/api/v16/client-config")
def client_config_v16():
    return _client_config()


@router.get("/api/client-config", include_in_schema=False)
def client_config_legacy():
    return _client_config()
