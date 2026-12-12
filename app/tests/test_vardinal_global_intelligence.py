from app.globalization import assess_candidate_eligibility
from app.scoring import explain_score_components, score_job_detailed


def test_explicit_country_allowlist_matches_candidate_residence():
    result = assess_candidate_eligibility(
        {"eligible_country_codes": ["GB", "CA"], "eligibility_status": "explicitly_eligible"},
        {"residence_country": "Canada", "work_authorisation_mode": "unknown"},
    )
    assert result["status"] == "likely"
    assert result["matched_country_codes"] == ["CA"]


def test_explicit_country_allowlist_rejects_nonmatching_candidate_location():
    result = assess_candidate_eligibility(
        {"eligible_country_codes": ["GB", "CA"]},
        {"residence_country": "Japan", "work_authorisation_mode": "unknown"},
    )
    assert result["status"] == "restricted"


def test_worldwide_marketing_claim_is_not_eligibility_proof():
    result = assess_candidate_eligibility(
        {"eligibility_status": "worldwide_claimed_unverified", "worldwide_claimed": True},
        {"residence_country": "Germany"},
    )
    assert result["status"] == "verify"
    assert "verification" in result["basis"]


def test_missing_candidate_context_never_defaults_to_eligible():
    result = assess_candidate_eligibility(
        {"eligible_country_codes": ["US"]},
        {},
    )
    assert result["status"] == "verify"


def test_citizenship_restriction_uses_declared_citizenship():
    result = assess_candidate_eligibility(
        {"required_citizenship_codes": ["US"]},
        {"citizenship": "United States"},
    )
    assert result["status"] == "verify"
    conflict = assess_candidate_eligibility(
        {"required_citizenship_codes": ["US"]},
        {"citizenship": "Canada"},
    )
    assert conflict["status"] == "restricted"


def test_sponsorship_policy_is_respected_when_candidate_requires_sponsorship():
    result = assess_candidate_eligibility(
        {"sponsorship_available": False},
        {"residence_country": "France", "work_authorisation_mode": "sponsorship_required"},
    )
    assert result["status"] == "restricted"


def test_score_explanation_components_reconcile_to_score():
    args = ("Product Analyst Intern", "Remote", "Remote internship for early career candidates")
    score, *_ = score_job_detailed(*args, {"residence_country": "Canada"})
    detail = explain_score_components(*args, {"residence_country": "Canada"})
    assert detail["score"] == score
    assert sum(x["points"] for x in detail["components"]) == score
    assert detail["scale"] == "heuristic_0_100_not_probability"
    assert detail["limitations"]


def test_standalone_app_exposes_global_intelligence_and_analytics_routes():
    from app.v16_app import app
    paths={route.path for route in app.routes}
    assert "/api/v17/intelligence/opportunities" in paths
    assert "/api/v17/analytics/overview" in paths
    assert "/" in paths


def test_score_explanation_clamp_adjustment_reconciles_extreme_restriction():
    detail = explain_score_components(
        "Senior Director",
        "On-site",
        "Director role requiring 10+ years",
        {"tracks": ["Policy & Government"]},
    )
    assert sum(item["points"] for item in detail["components"]) == detail["score"]


def test_structured_geography_can_override_unverified_textual_remote_claim():
    detail = explain_score_components(
        "Product Analyst",
        "Worldwide remote",
        "Work from anywhere",
        {"residence_country": "Canada"},
        eligibility_override="verify",
    )
    assert detail["eligibility"] == "verify"
    assert "not a probability" in detail["limitations"][0]


def test_frontend_is_branded_as_vardinal_and_has_command_workspace_controls():
    from pathlib import Path
    html = (Path(__file__).parents[1] / "app" / "static" / "v16_workspace.html").read_text()
    assert "VARDINAL" in html
    assert "VARDINAL" in html and "primary-tabs" in html and "workspace-sidebar" in html
    assert "GLOBAL OPPORTUNITY RADAR" in html
    assert 'id="analytics-overview"' in html
    assert 'id="opp-eligibility"' in html
