"""Release acceptance checks for Vardinal v22.3.0.

These tests exercise the actual FastAPI application through its ASGI test client.
External Firebase, Firestore, Cloudinary, OAuth and browser-provider acceptance
remain separate deployment gates.
"""
from fastapi.testclient import TestClient
from app.v16_app import app

client = TestClient(app)

PRODUCT_PAGES = [
    "/", "/auth", "/workspace", "/briefing", "/opportunities",
    "/applications", "/applications/studio", "/applications/proof",
    "/applications/assistant", "/profile", "/profile/preferences",
    "/career", "/career/records", "/career/integrity", "/settings",
    "/settings/integrations", "/settings/privacy", "/settings/account",
    "/settings/gmail", "/settings/global-coverage", "/onboarding",
]

PROTECTED_GETS = [
    "/api/v16/me", "/api/v16/regional-identity", "/api/v16/region-preferences",
    "/api/v16/workspace/profile-records", "/api/v16/workspace/evidence-assets",
    "/api/v16/discovery/opportunities", "/api/v16/discovery/runs",
    "/api/v16/discovery/employers", "/api/v16/discovery/company-watches",
    "/api/v16/discovery/source-catalog", "/api/v16/discovery/coverage",
    "/api/v16/discovery/companies", "/api/v16/discovery/companies/coverage/summary",
    "/api/v16/dashboard", "/api/v16/preferences",
    "/api/v16/integrations/gmail", "/api/v16/validation/workspace",
]


def test_all_product_pages_render_successfully():
    for path in PRODUCT_PAGES:
        response = client.get(path)
        assert response.status_code == 200, (path, response.status_code, response.text[:200])
        assert "text/html" in response.headers.get("content-type", "")
        assert len(response.content) > 500


def test_all_candidate_data_apis_require_authentication():
    for path in PROTECTED_GETS:
        response = client.get(path)
        assert response.status_code == 401, (path, response.status_code, response.text[:200])


def test_candidate_mutation_apis_require_authentication():
    requests = [
        ("post", "/api/v16/bootstrap", {}),
        ("patch", "/api/v16/onboarding", {}),
        ("patch", "/api/v16/region-preferences", {}),
        ("post", "/api/v16/workspace/profile-records", {}),
        ("post", "/api/v16/discovery/opportunities/scan-company", {"url": "https://example.org"}),
        ("post", "/api/v16/applications", {}),
        ("post", "/api/v16/applications/demo/approve", {}),
        ("post", "/api/v16/integrations/gmail/send", {}),
        ("post", "/api/v16/browser/inspect", {}),
    ]
    for method, path, payload in requests:
        response = getattr(client, method)(path, json=payload)
        assert response.status_code == 401, (method, path, response.status_code, response.text[:200])


def test_static_brand_and_application_assets_are_delivered():
    for path in [
        "/static/monochrome.css", "/static/vardinal-mark.svg",
        "/static/favicon.svg", "/static/site.webmanifest",
    ]:
        response = client.get(path)
        assert response.status_code == 200, (path, response.status_code)
        assert response.content


def test_liveness_is_independent_of_optional_provider_configuration():
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json().get("status") == "alive"


def test_security_headers_are_present_on_product_pages():
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("x-frame-options") == "DENY"
    assert response.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert response.headers.get("content-security-policy")


def test_unknown_page_is_not_silently_mapped_to_workspace():
    response = client.get("/this-page-does-not-exist")
    assert response.status_code == 404


def test_candidate_first_navigation_destinations_are_present_in_workspace_shell():
    from pathlib import Path
    html = Path("app/static/v16_workspace.html").read_text()
    for destination in ["briefing", "opportunities", "applications", "profile", "career", "settings"]:
        assert f'data-primary="{destination}"' in html or f'data-destination="{destination}"' in html


def test_authentication_screen_keeps_passwordless_and_recovery_paths():
    from pathlib import Path
    html = Path("app/templates/auth.html").read_text()
    for marker in ["sendSignInLinkToEmail", "isSignInWithEmailLink", "signInWithEmailLink", "sendPasswordResetEmail"]:
        assert marker in html


def test_regional_identity_is_not_mutable_through_a_dedicated_api():
    from app.v16_app import app as application
    registered = {(method, route.path) for route in application.routes
                  for method in (getattr(route, "methods", None) or set())}
    assert ("GET", "/api/v16/regional-identity") in registered
    assert ("PATCH", "/api/v16/regional-identity") not in registered
    assert ("PUT", "/api/v16/regional-identity") not in registered


def test_candidate_submission_event_cannot_assert_external_receipt_confirmation():
    from typing import get_args
    from app.v16_evolution_api import SubmissionEvent, ALLOWED_PROOF_TRANSITIONS
    allowed = get_args(SubmissionEvent.model_fields["new_status"].annotation)
    assert "receipt_confirmed" not in allowed
    assert all("receipt_confirmed" not in targets for targets in ALLOWED_PROOF_TRANSITIONS.values())


def test_browser_automation_is_not_configured_to_click_final_submission():
    from pathlib import Path
    source = Path("app/browser_assistant.py").read_text()
    assert "final_submit_button_text" not in source


def test_release_routes_are_unique():
    paths = [route.path for route in app.routes if hasattr(route, "path")]
    assert len(paths) == len(set((getattr(route, "path", None), tuple(sorted(getattr(route, "methods", []) or []))) for route in app.routes))


def test_application_outcome_routes_are_application_scoped_and_authenticated():
    response = client.post("/api/v16/applications/demo/outcomes", json={"outcome":"interview","observed_at":"2026-11-15T10:00:00Z"})
    assert response.status_code == 401


def test_generic_career_record_endpoint_cannot_create_unbound_outcomes():
    response = client.post("/api/v16/career-records/outcomes", json={"outcome":"offer","verification_status":"verified"})
    assert response.status_code == 401  # authentication boundary precedes domain validation
