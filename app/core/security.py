
# app/core/security.py
"""Vardinal security middleware: host validation, rate limiting, security headers, and CSP."""

from __future__ import annotations

import logging
import os
import threading
import time

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings


_RATE_BUCKETS: dict[str, list[float]] = {}
_RATE_LOCK = threading.Lock()
_REDIS_LIMITER = None

_log = logging.getLogger("vardinal.security")


def _client_ip(request: Request) -> str:
    """Resolve the client IP, trusting Cloudflare only when explicitly configured."""
    if os.getenv("TRUST_CLOUDFLARE_PROXY", "false").lower() in {
        "1",
        "true",
        "yes",
    }:
        candidate = request.headers.get("cf-connecting-ip", "").strip()
        if candidate:
            return candidate

    return request.client.host if request.client else "unknown"


def _distributed_limit(
    key: str,
    limit: int = 20,
    window: int = 60,
) -> bool:
    """Apply a Redis-backed distributed rate limit.

    In non-production environments, use an in-memory fallback.
    Production requires Redis to avoid silently using per-process limits.
    """
    global _REDIS_LIMITER

    redis_url = os.getenv("REDIS_URL", "").strip()

    if redis_url:
        if _REDIS_LIMITER is None:
            import redis

            _REDIS_LIMITER = redis.Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )

        script = (
            "local n=redis.call('INCR',KEYS[1]); "
            "if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]); end; "
            "return n"
        )

        count = _REDIS_LIMITER.eval(script, 1, key, window)
        return int(count) <= limit

    if settings.app_env.lower() == "production":
        raise RuntimeError(
            "REDIS_URL is required for distributed rate limiting"
        )

    now = time.monotonic()

    with _RATE_LOCK:
        bucket = [
            timestamp
            for timestamp in _RATE_BUCKETS.get(key, [])
            if now - timestamp < window
        ]

        if len(bucket) >= limit:
            _RATE_BUCKETS[key] = bucket
            return False

        bucket.append(now)
        _RATE_BUCKETS[key] = bucket

        return True


class SecurityMiddleware(BaseHTTPMiddleware):
    """Apply request protections and security headers.

    The CSP permits the frontend's required Firebase, Google,
    Paddle Billing, and FastAPI Swagger UI resources.
    """

    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        # Production host validation and request-body size enforcement.
        if settings.app_env.lower() == "production":
            hosts = {
                value.strip().lower()
                for value in os.getenv("ALLOWED_HOSTS", "").split(",")
                if value.strip()
            }

            host = request.headers.get("host", "").split(":")[0].lower()

            if not hosts or host not in hosts:
                return JSONResponse(
                    {"detail": "Host not allowed"},
                    status_code=400,
                )

            try:
                size = int(request.headers.get("content-length", "0"))

                if size > 25 * 1024 * 1024:
                    return JSONResponse(
                        {"detail": "Request body too large"},
                        status_code=413,
                    )

            except ValueError:
                return JSONResponse(
                    {"detail": "Invalid content length"},
                    status_code=400,
                )

        # Existing rate-limited endpoint patterns retained.
        if path.startswith((
            "/api/v16/integrations/gmail",
            "/api/v16/browser",
            "/api/v16/discovery/run",
            "/api/v16/discovery/share/",
            "/api/v16/account",
            "/api/v16/discovery/employers/scan-site",
        )):
            ip = _client_ip(request)

            key = (
                f"vardinal:ratelimit:{ip}:"
                f"{path.split('/')[1:5].__str__()}"
            )

            try:
                allowed = _distributed_limit(
                    key,
                    limit=10 if path.endswith("/scan-site") else 20,
                )

            except Exception:
                _log.exception(
                    "Distributed rate limiter unavailable"
                )

                return JSONResponse(
                    {"detail": "Rate limiting service unavailable"},
                    status_code=503,
                )

            if not allowed:
                return JSONResponse(
                    {"detail": "Rate limit exceeded; retry later"},
                    status_code=429,
                    headers={"Retry-After": "60"},
                )

        response = await call_next(request)

        # Standard security headers.
        response.headers.setdefault(
            "X-Content-Type-Options",
            "nosniff",
        )

        response.headers.setdefault(
            "X-Frame-Options",
            "DENY",
        )

        response.headers.setdefault(
            "Referrer-Policy",
            "strict-origin-when-cross-origin",
        )

        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )

        # Content Security Policy.
        #
        # Firebase / Google:
        # - www.gstatic.com: Firebase SDK resources.
        # - apis.google.com: Google authentication SDK.
        # - accounts.google.com: Google authentication frames.
        # - identitytoolkit.googleapis.com: Firebase Authentication.
        # - securetoken.googleapis.com: Firebase token refresh.
        # - oauth2.googleapis.com: OAuth token services.
        # - www.googleapis.com: Google API services.
        #
        # Paddle:
        # - cdn.paddle.com: Paddle.js and checkout stylesheet.
        # - *.paddle.com: Paddle checkout frames and API connections.
        # - *.paddle.io: Paddle service connections and frames.
        #
        # jsDelivr:
        # - Required by FastAPI's default Swagger UI assets.
        #
        # Note: The Paddle allowances are deliberately restricted to
        # the Paddle domains rather than permitting arbitrary HTTPS
        # scripts, frames, or connections.

        csp = (
            "default-src 'self'; "

            "script-src 'self' 'unsafe-inline' "
            "https://www.gstatic.com "
            "https://apis.google.com "
            "https://cdn.jsdelivr.net "
            "https://cdn.paddle.com; "

            "style-src 'self' 'unsafe-inline' "
            "https://fonts.googleapis.com "
            "https://cdn.jsdelivr.net "
            "https://cdn.paddle.com "
            "https://sandbox-cdn.paddle.com; "

            "font-src 'self' "
            "https://fonts.gstatic.com "
            "https://cdn.paddle.com "
            "https://sandbox-cdn.paddle.com; "

            "connect-src 'self' "
            "https://identitytoolkit.googleapis.com "
            "https://securetoken.googleapis.com "
            "https://oauth2.googleapis.com "
            "https://www.googleapis.com "
            "https://www.gstatic.com "
            "https://apis.google.com "
            "https://accounts.google.com "
            "https://*.paddle.com "
            "https://*.paddle.io; "

            "frame-src 'self' "
            "https://*.firebaseapp.com "
            "https://accounts.google.com "
            "https://*.paddle.com "
            "https://*.paddle.io; "

            "img-src 'self' data: https:; "

            "object-src 'none'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'"
        )

        # This middleware owns the application CSP. Assign directly
        # so an earlier response header cannot silently preserve an
        # outdated policy.
        response.headers["Content-Security-Policy"] = csp

        # HSTS for HTTPS connections.
        if request.url.scheme == "https":
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )

        return response
