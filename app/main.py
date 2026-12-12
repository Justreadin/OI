"""Vardinal application entry point.

This module is the composition root. It is responsible for:

1. Creating the FastAPI application and attaching its lifespan.
2. Mounting the elevated frontend's static asset directory.
3. Registering application middleware.
4. Including API and frontend page routers.

HTML page handlers live in app/routers/frontend.py.
Domain API handlers remain in their respective router modules.
Infrastructure configuration belongs in app/core/.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException


# ---------------------------------------------------------------------------
# Infrastructure
# ---------------------------------------------------------------------------

from app.core.lifespan import lifespan
from app.core.limits import RequestSizeLimitMiddleware
from app.core.security import SecurityMiddleware


# ---------------------------------------------------------------------------
# Domain API routers
# ---------------------------------------------------------------------------

from app.routers.auth import router as auth_router
from app.routers.billing import router as billing_router
from app.routers.billing_webhooks import router as billing_webhooks_router
from app.routers.workspace import router as workspace_router
from app.routers.candidate_domains import router as candidate_router
from app.routers.shared_api import router as discovery_router
from app.routers.workflows import router as workflows_router
from app.routers.evolution import router as evolution_router
from app.routers.work_items import router as work_items_router


# ---------------------------------------------------------------------------
# Public API and application workflow routers
# ---------------------------------------------------------------------------

from app.routers.health import router as health_router
from app.routers.config import router as config_router
from app.routers.opportunities import router as opportunities_router
from app.routers.market import router as market_router
from app.routers.sharing import router as sharing_router
from app.routers.applications import router as applications_router
from app.routers.application_studio import (
    router as application_studio_router,
)
from app.routers.application_intelligence import (
    router as application_intelligence_router,
)
from app.routers.briefings import router as briefings_router
from app.routers.correspondence import router as correspondence_router


# ---------------------------------------------------------------------------
# Frontend page router
# ---------------------------------------------------------------------------

from app.routers.frontend import (
    router as frontend_router,
    frontend_http_exception_handler,
)


APP_VERSION = "22.8.0-opportunity-sharing-and-application-continuity"


# ---------------------------------------------------------------------------
# Frontend directories
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent

FRONTEND_DIR = BASE_DIR / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"
TEMPLATES_DIR = FRONTEND_DIR / "templates"
SEO_DIR = STATIC_DIR / "seo"


# ---------------------------------------------------------------------------
# Frontend installation validation
# ---------------------------------------------------------------------------

# Fail during startup if the frontend package has not been installed in
# the documented locations. Do not silently start with a broken frontend.

for required_dir in (
    STATIC_DIR,
    TEMPLATES_DIR,
    SEO_DIR,
):
    if not required_dir.is_dir():
        raise RuntimeError(
            f"Required Vardinal frontend directory does not exist: "
            f"{required_dir}"
        )


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Vardinal",
    version=APP_VERSION,
    description=(
        "Candidate-side, Firestore-native opportunity "
        "intelligence workspace"
    ),
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Static assets
# ---------------------------------------------------------------------------

# The elevated frontend is installed directly under frontend/static.
# This serves CSS, JavaScript, fonts, brand assets and the web manifest.

app.mount(
    "/static",
    StaticFiles(directory=str(STATIC_DIR)),
    name="static",
)


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

# Starlette applies middleware in reverse registration order.
# RequestSizeLimitMiddleware is therefore the outermost middleware.

app.add_middleware(
    SecurityMiddleware,
)

app.add_middleware(
    RequestSizeLimitMiddleware,
    max_bytes=25 * 1024 * 1024,
)


# ---------------------------------------------------------------------------
# API routers
# ---------------------------------------------------------------------------

# Public infrastructure and utility APIs.

app.include_router(health_router)
app.include_router(config_router)
app.include_router(sharing_router)


# Provider webhooks are public endpoints authenticated by provider
# signatures, not Firebase bearer tokens.

app.include_router(billing_webhooks_router)


# Application lifecycle and candidate workflow APIs.

app.include_router(applications_router)
app.include_router(application_studio_router)
app.include_router(application_intelligence_router)
app.include_router(work_items_router)
app.include_router(briefings_router)
app.include_router(correspondence_router)


# Authentication, billing and authenticated workspace APIs.

app.include_router(auth_router)
app.include_router(billing_router)
app.include_router(workspace_router)
app.include_router(candidate_router)
app.include_router(discovery_router)
app.include_router(workflows_router)
app.include_router(evolution_router)


# Opportunity and market APIs.

app.include_router(opportunities_router)
app.include_router(market_router)


# ---------------------------------------------------------------------------
# Frontend page routes
# ---------------------------------------------------------------------------

# Public website, account pages, candidate workspace pages, share pages,
# and SEO resources are served by the elevated frontend router.

app.include_router(frontend_router)


# ---------------------------------------------------------------------------
# Branded frontend 404 handling
# ---------------------------------------------------------------------------

# API 404 responses remain JSON. Unknown website routes use templates/404.html.
# Missing static assets also retain their normal JSON 404 response.

app.add_exception_handler(
    StarletteHTTPException,
    frontend_http_exception_handler,
)
