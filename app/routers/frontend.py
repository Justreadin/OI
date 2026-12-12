
"""Vardinal public website and candidate workspace page routes.

The elevated frontend is installed in:

    frontend/
        templates/
        static/
            assets/
            css/
            fonts/
            js/
            seo/

HTML templates are complete documents. Shared CSS, JavaScript, fonts,
brand assets and SEO resources are served through the /static mount.

SEO resources are also exposed at their conventional domain-root URLs:
    /robots.txt
    /sitemap.xml
    /llms.txt
    /site.webmanifest
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


router = APIRouter(tags=["Frontend"])

PROJECT_ROOT = Path(__file__).resolve().parents[2]

FRONTEND_DIR = PROJECT_ROOT / "frontend"
TEMPLATES_DIR = FRONTEND_DIR / "templates"
STATIC_DIR = FRONTEND_DIR / "static"
SEO_DIR = STATIC_DIR / "seo"


# Explicit allow-list: user-controlled slugs must never become filesystem paths.
LEARN_PAGES: dict[str, str] = {
    "application-studio": "learn-application-studio.html",
    "correspondence": "learn-correspondence.html",
    "dream-companies": "learn-dream-companies.html",
    "evidence-and-profile": "learn-evidence-and-profile.html",
    "share-opportunities": "learn-share-opportunities.html",
}


# ---------------------------------------------------------------------------
# Response helpers
# ---------------------------------------------------------------------------

def _page(
    filename: str,
    status_code: int = 200,
) -> FileResponse:
    """Return a frontend HTML document."""

    path = TEMPLATES_DIR / filename

    if not path.is_file():
        raise RuntimeError(
            f"Required Vardinal template is missing: {path}"
        )

    return FileResponse(
        path=path,
        media_type="text/html",
        status_code=status_code,
    )


def _seo_file(
    filename: str,
    media_type: str,
) -> FileResponse:
    """Return an SEO or crawler resource from frontend/static/seo."""

    path = SEO_DIR / filename

    if not path.is_file():
        raise RuntimeError(
            f"Required Vardinal SEO asset is missing: {path}"
        )

    return FileResponse(
        path=path,
        media_type=media_type,
    )


# ---------------------------------------------------------------------------
# Public website
# ---------------------------------------------------------------------------

@router.get("/", include_in_schema=False)
async def landing_page():
    return _page("landing.html")


@router.get("/pricing", include_in_schema=False)
async def pricing_page():
    return _page("pricing.html")


@router.get("/how-it-works", include_in_schema=False)
async def how_it_works_page():
    return _page("how-it-works.html")


@router.get("/opportunities", include_in_schema=False)
async def public_opportunities_page():
    return _page("opportunities.html")


@router.get("/faq", include_in_schema=False)
async def faq_page():
    return _page("faq.html")


@router.get("/trust", include_in_schema=False)
async def trust_page():
    return _page("trust.html")


@router.get("/contact", include_in_schema=False)
async def contact_page():
    return _page("contact.html")


@router.get("/privacy", include_in_schema=False)
async def privacy_page():
    return _page("privacy.html")


@router.get("/terms", include_in_schema=False)
async def terms_page():
    return _page("terms.html")


@router.get("/cookies", include_in_schema=False)
async def cookies_page():
    return _page("cookies.html")


# ---------------------------------------------------------------------------
# Learning centre
# ---------------------------------------------------------------------------

@router.get("/learn", include_in_schema=False)
async def learn_index_page():
    return _page("learn.html")


@router.get("/learn/{slug}", include_in_schema=False)
async def learn_article_page(slug: str):
    filename = LEARN_PAGES.get(slug)

    if filename is None:
        return _page("404.html", status_code=404)

    return _page(filename)


# ---------------------------------------------------------------------------
# Authentication and account pages
# ---------------------------------------------------------------------------

@router.get("/auth", include_in_schema=False)
async def auth_page():
    return _page("auth.html")


@router.get("/forgot-password", include_in_schema=False)
async def forgot_password_page():
    return _page("forgot-password.html")


@router.get("/verify-email", include_in_schema=False)
async def verify_email_page():
    return _page("verify-email.html")


@router.get("/onboarding", include_in_schema=False)
async def onboarding_page():
    return _page("onboarding.html")


# ---------------------------------------------------------------------------
# Candidate workspace
#
# These routes serve the application shell.
#
# Firebase authentication and protected API access remain enforced by the
# existing frontend authentication flow and backend dependencies.
#
# Serving a workspace page does not itself grant access to candidate data.
# ---------------------------------------------------------------------------

@router.get("/briefing", include_in_schema=False)
async def briefing_page():
    return _page("index.html")


@router.get("/explore", include_in_schema=False)
async def explore_page():
    return _page("explore.html")


@router.get("/opportunity", include_in_schema=False)
async def opportunity_page():
    return _page("opportunity.html")


@router.get("/applications", include_in_schema=False)
async def applications_page():
    return _page("applications.html")


@router.get("/application-studio", include_in_schema=False)
async def application_studio_page():
    return _page("application-studio.html")


@router.get("/correspondence", include_in_schema=False)
async def correspondence_page():
    return _page("correspondence.html")


@router.get("/profile", include_in_schema=False)
async def profile_page():
    return _page("profile.html")


@router.get("/settings", include_in_schema=False)
async def settings_page():
    return _page("settings.html")


# ---------------------------------------------------------------------------
# Public opportunity sharing and notification pages
# ---------------------------------------------------------------------------

@router.get(
    "/share/{opportunity_id}/{token}",
    include_in_schema=False,
)
async def shared_opportunity_page(
    opportunity_id: str,
    token: str,
):
    # The share document resolves the opportunity and validates the token.
    # This route only serves the frontend document.
    return _page("share.html")


@router.get(
    "/share/{token}",
    include_in_schema=False,
)
async def shared_opportunity_token_page(token: str):
    # Supports token-only URLs where the opportunity ID is supplied through
    # the query string, as documented by the share frontend.
    return _page("share.html")


@router.get("/unsubscribe", include_in_schema=False)
async def unsubscribe_page():
    return _page("unsubscribe.html")


# ---------------------------------------------------------------------------
# SEO and crawler resources
#
# The source files remain in frontend/static/seo/.
# These routes expose them at the conventional domain-root URLs.
# ---------------------------------------------------------------------------

@router.get("/robots.txt", include_in_schema=False)
async def robots_txt():
    return _seo_file(
        "robots.txt",
        "text/plain",
    )


@router.get("/sitemap.xml", include_in_schema=False)
async def sitemap_xml():
    return _seo_file(
        "sitemap.xml",
        "application/xml",
    )


@router.get("/llms.txt", include_in_schema=False)
async def llms_txt():
    return _seo_file(
        "llms.txt",
        "text/plain",
    )


@router.get("/site.webmanifest", include_in_schema=False)
async def site_manifest():
    return _seo_file(
        "site.webmanifest",
        "application/manifest+json",
    )


# ---------------------------------------------------------------------------
# Error pages
# ---------------------------------------------------------------------------

@router.get("/404", include_in_schema=False)
async def not_found_page():
    return _page(
        "404.html",
        status_code=404,
    )


@router.get("/error", include_in_schema=False)
async def error_page():
    return _page("error.html")


# ---------------------------------------------------------------------------
# HTTP exception handling
# ---------------------------------------------------------------------------

# Paths that must retain their normal API, framework or static-file behaviour.
NON_WEBSITE_404_PREFIXES = (
    "/api/",
    "/static/",
    "/docs",
    "/redoc",
)

NON_WEBSITE_404_PATHS = {
    "/openapi.json",
}


async def frontend_http_exception_handler(
    request: Request,
    exc: StarletteHTTPException,
):
    """Render branded website 404s without changing API error responses."""

    path = request.url.path

    is_api_or_framework_path = (
        path.startswith(NON_WEBSITE_404_PREFIXES)
        or path in NON_WEBSITE_404_PATHS
    )

    if (
        exc.status_code == 404
        and not is_api_or_framework_path
    ):
        return _page(
            "404.html",
            status_code=404,
        )

    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=exc.headers,
    )
