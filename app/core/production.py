"""Production configuration validation."""
from __future__ import annotations

import os

from app.core.config import settings


def production_config_errors() -> list[str]:
    errors = []
    if not settings.oi_v16_foundation_enabled:
        errors.append("OI_V16_FOUNDATION_ENABLED must be true")
    if not settings.firebase_project_id:
        errors.append("FIREBASE_PROJECT_ID is required")
    if not all([settings.firebase_web_api_key, settings.firebase_auth_domain, settings.firebase_app_id]):
        errors.append("Firebase Web app configuration is incomplete")
    if not (settings.firebase_service_account_json or settings.google_application_credentials or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")):
        errors.append("Firebase Admin credentials or workload identity are required")
    if not all([settings.cloudinary_cloud_name, settings.cloudinary_api_key, settings.cloudinary_api_secret]):
        errors.append("Cloudinary credentials are required")
    if os.getenv("FIRESTORE_EMULATOR_HOST") or os.getenv("FIREBASE_AUTH_EMULATOR_HOST"):
        errors.append("Firebase emulator endpoints must not be set in production")
    if not os.getenv("APP_BASE_URL", "").startswith("https://"):
        errors.append("APP_BASE_URL must use HTTPS")
    if len(settings.secret_key) < 32 or settings.secret_key == "change-me-too":
        errors.append("SECRET_KEY must be replaced with a random value of at least 32 characters")
    if not os.getenv("BROWSER_DATA_DIR"):
        errors.append("BROWSER_DATA_DIR must point to a persistent volume")
    if not os.getenv("BROWSER_EGRESS_PROXY"):
        errors.append("BROWSER_EGRESS_PROXY is required for connection-time SSRF protection")
    if os.getenv("BROWSER_ENABLED", "false").lower() in {"1", "true", "yes"} and os.getenv("BROWSER_EGRESS_PROXY_VERIFIED", "false").lower() not in {"1", "true", "yes"}:
        errors.append("Browser automation cannot be enabled until the egress proxy passes the SSRF conformance suite")
    if not os.getenv("REDIS_URL"):
        errors.append("REDIS_URL is required for distributed application rate limiting")
    if os.getenv("EDGE_RATE_LIMITING_VERIFIED", "false").lower() not in {"1", "true", "yes"}:
        errors.append("EDGE_RATE_LIMITING_VERIFIED must be set only after ingress/WAF rate limits and origin bypass protection are tested")
    if not os.getenv("CLAMAV_HOST"):
        errors.append("CLAMAV_HOST is required before accepting evidence uploads")
    if not os.getenv("ALLOWED_HOSTS"):
        errors.append("ALLOWED_HOSTS must explicitly list public application hosts")
    if not os.getenv("WORKER_HEARTBEAT_MAX_AGE_SECONDS"):
        errors.append("WORKER_HEARTBEAT_MAX_AGE_SECONDS must be configured")
    if os.getenv("GMAIL_ENABLED", "false").lower() in {"1", "true", "yes"}:
        if not (os.getenv("GOOGLE_OAUTH_CLIENT_CONFIG") or os.getenv("GOOGLE_OAUTH_CLIENT_FILE")):
            errors.append("Gmail is enabled but Google OAuth client configuration is missing")
        if not os.getenv("GMAIL_TOKEN_ENCRYPTION_KEY"):
            errors.append("Gmail is enabled but token encryption key is missing")
        if not os.getenv("GMAIL_REDIRECT_URI", "").startswith("https://"):
            errors.append("GMAIL_REDIRECT_URI must use HTTPS when Gmail is enabled")
    return errors


def firebase_web_config() -> dict:
    """The Firebase web config, safe to expose publicly.

    Returns exactly the four fields the browser needs to initialize the
    Firebase SDK. No service-account secrets, no Cloudinary credentials.
    """
    return {
        "apiKey": settings.firebase_web_api_key,
        "authDomain": settings.firebase_auth_domain,
        "projectId": settings.firebase_project_id,
        "appId": settings.firebase_app_id,
    }