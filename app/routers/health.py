"""Health and readiness endpoints. Connectivity probes only."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.production import production_config_errors

router = APIRouter(tags=["health"])
_log = logging.getLogger("oi.v16")

APP_VERSION = "22.8.0-opportunity-sharing-and-application-continuity"


@router.get("/health/live")
def liveness():
    return {"status": "alive", "version": APP_VERSION}


@router.get("/health/ready")
@router.get("/health")
def health():
    checks = {
        "persistence": "firestore_only",
        "firebase_project_configured": bool(settings.firebase_project_id),
        "cloudinary_configured": bool(
            settings.cloudinary_cloud_name
            and settings.cloudinary_api_key
            and settings.cloudinary_api_secret
        ),
    }
    errors = production_config_errors() if settings.app_env.lower() == "production" else []

    try:
        if not settings.firebase_project_id:
            raise RuntimeError("Firebase project ID is missing")
        from app.services.persistence.firebase_runtime import firebase_app
        from firebase_admin import firestore
        db = firestore.client(app=firebase_app())
        db.collection("_system").document("health").get()
        checks["firestore"] = "reachable"
    except Exception as exc:
        _log.warning("Readiness check failed: %s", exc)
        checks["firestore"] = "unavailable"
        errors.append("Firestore is unavailable")

    if settings.app_env.lower() == "production":
        try:
            import redis
            limiter = redis.Redis.from_url(
                os.getenv("REDIS_URL", ""),
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            limiter.ping()
            checks["distributed_rate_limiter"] = "healthy"
        except Exception:
            checks["distributed_rate_limiter"] = "unavailable"
            errors.append("Distributed rate limiter is unavailable")

    if not checks["cloudinary_configured"]:
        errors.append("Cloudinary configuration is incomplete")
    elif settings.app_env.lower() == "production":
        try:
            from app.services.integrations.cloudinary_storage import CloudinaryStorage
            cloud = CloudinaryStorage(
                settings.cloudinary_cloud_name,
                settings.cloudinary_api_key,
                settings.cloudinary_api_secret,
            )
            cloud.api.ping()
            checks["cloudinary"] = "reachable"
        except Exception:
            checks["cloudinary"] = "unavailable"
            errors.append("Cloudinary authenticated API probe failed")

    if settings.app_env.lower() == "production":
        try:
            root = Path(os.getenv("BROWSER_DATA_DIR", ""))
            root.mkdir(parents=True, exist_ok=True)
            probe = root / ".oi-readiness-probe"
            probe.write_text("ok")
            probe.unlink()
            checks["browser_volume"] = "writable"
        except Exception:
            checks["browser_volume"] = "unavailable"
            errors.append("Browser persistent volume is not writable")

        try:
            from urllib.parse import urlparse
            import socket
            proxy = urlparse(os.getenv("BROWSER_EGRESS_PROXY", ""))
            if not proxy.hostname:
                raise RuntimeError("invalid proxy URL")
            with socket.create_connection(
                (proxy.hostname, proxy.port or (443 if proxy.scheme == "https" else 8080)),
                timeout=3,
            ):
                pass
            checks["browser_egress_proxy"] = "reachable"
        except Exception:
            checks["browser_egress_proxy"] = "unavailable"
            errors.append("Browser egress proxy is unreachable")

        try:
            import socket
            with socket.create_connection(
                (os.getenv("CLAMAV_HOST", ""), int(os.getenv("CLAMAV_PORT", "3310"))),
                timeout=3,
            ):
                pass
            checks["clamav"] = "reachable"
        except Exception:
            checks["clamav"] = "unavailable"
            errors.append("ClamAV scanner is unreachable")

        try:
            from datetime import datetime, timezone
            worker = db.collection("system_workers").document("oi-v16-maintenance").get()
            wd = worker.to_dict() or {}
            max_age = int(os.getenv("WORKER_HEARTBEAT_MAX_AGE_SECONDS", "3900"))
            age = (
                datetime.now(timezone.utc)
                - wd.get("last_heartbeat_at", datetime.min.replace(tzinfo=timezone.utc))
            ).total_seconds()
            if wd.get("status") not in {"healthy", "running"} or age > max_age:
                raise RuntimeError("worker heartbeat stale")
            checks["maintenance_worker"] = "healthy"
        except Exception:
            checks["maintenance_worker"] = "unavailable"
            errors.append("Maintenance/discovery worker heartbeat is missing or stale")

    return JSONResponse(
        {
            "status": "ok" if not errors else "degraded",
            "checks": checks,
            "configuration_errors": errors,
            "readiness_scope": (
                "Connectivity/configuration probes only. Functional Cloudinary, "
                "ClamAV, egress-policy, Gmail and worker-recovery guarantees "
                "require scheduled staging canaries; see scripts/v17_provider_canary.py "
                "and scripts/v17_egress_proxy_conformance.py."
            ),
        },
        status_code=200 if not errors else 503,
    )