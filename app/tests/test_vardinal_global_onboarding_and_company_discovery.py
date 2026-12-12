import pytest
from app.region_intelligence import normalize_region_preferences, regional_defaults
from app.company_site_discovery import parse_company_page

def test_region_preferences_normalize_candidate_declared_context():
    result=normalize_region_preferences({"residence_country":"NG","citizenship_country":"NG","preferred_countries":["GB","US","GB"],"preferred_currency":"NGN","timezone":"Africa/Lagos","work_authorisation_mode":"sponsorship_required","relocation_willingness":"case_by_case"})
    assert result["residence_country"]=="NG"
    assert result["preferred_countries"]==["GB","US"]
    assert result["preferred_currency"]=="NGN"
    assert result["timezone"]=="Africa/Lagos"

def test_region_preferences_reject_invalid_country_and_timezone():
    with pytest.raises(ValueError): normalize_region_preferences({"residence_country":"XX"})
    with pytest.raises(ValueError): normalize_region_preferences({"timezone":"Mars/Olympus"})

def test_region_defaults_do_not_enable_pricing_or_infer_location():
    result=regional_defaults("NG")
    assert result["region"]=="africa"
    assert result["pricing_enabled"] is False
    assert result["pricing_policy"]=="not_configured"

def test_company_page_extracts_same_site_career_links_and_jobposting_jsonld():
    html='''<html><head><title>Example Ltd</title><meta name="description" content="We build tools"><script type="application/ld+json">{"@context":"https://schema.org","@type":"JobPosting","title":"Product Engineer","hiringOrganization":{"name":"Example Ltd"},"url":"https://example.com/jobs/engineer","datePosted":"2026-11-01"}</script></head><body><a href="/careers">Careers</a><a href="https://other.example/jobs">Other</a></body></html>'''
    result=parse_company_page(html,"https://example.com/")
    assert result["page_title"]=="Example Ltd"
    assert result["career_links"]==["https://example.com/careers"]
    assert result["job_postings"][0]["title"]=="Product Engineer"
    assert result["job_postings"][0]["structured_data"] is True

def test_landing_page_communicates_candidate_side_and_real_feature_boundaries():
    from pathlib import Path
    html=Path("app/static/landing.html").read_text()
    assert "Opportunity intelligence for the candidate side" in html
    assert "Six connected rooms" in html
    assert "not a complete census of vacancies" in html
    assert "Paid plans and regional pricing are not active" in html

def test_global_region_and_company_scan_routes_are_registered():
    from app.v16_app import app
    paths={route.path for route in app.routes}
    assert "/api/v16/region-preferences" in paths
    assert "/api/v16/discovery/employers/scan-site" in paths
    assert "/onboarding" in paths

def test_landing_social_urls_are_host_derived_at_request_time():
    from fastapi.testclient import TestClient
    from app.v16_app import app
    response=TestClient(app).get("/",headers={"host":"vardinal.example"})
    assert response.status_code==200
    assert "http://vardinal.example/static/vardinal-social-preview.png" in response.text
    assert "__PUBLIC_BASE_URL__" not in response.text


def test_onboarding_page_has_optional_global_context_and_candidate_control():
    from fastapi.testclient import TestClient
    from app.v16_app import app
    response=TestClient(app).get("/onboarding")
    assert response.status_code==200
    assert "Go to my workspace" in response.text
    assert "We never infer citizenship or work rights" in response.text
    assert "Save preferences" in response.text

def test_sitemap_parser_only_returns_same_host_job_and_career_urls():
    from app.company_site_discovery import parse_sitemap_xml
    xml='''<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/careers</loc></url><url><loc>https://example.com/jobs/123</loc></url><url><loc>https://other.example/jobs/456</loc></url><url><loc>https://example.com/about</loc></url></urlset>'''
    result=parse_sitemap_xml(xml,"https://example.com/")
    assert result["urls"]==["https://example.com/careers","https://example.com/jobs/123"]


def test_authentication_routes_verified_candidates_directly_to_workspace():
    from pathlib import Path
    source=Path("app/templates/auth.html").read_text()
    assert "location.replace(safe)" in source
    assert "account.onboarding_required?'/onboarding" not in source
    assert "regional setup is optional" in source

def test_workspace_offers_non_blocking_regional_setup():
    from pathlib import Path
    source=Path("app/static/v16_workspace.html").read_text()
    assert 'id="regional-setup-prompt"' in source
    assert 'id="dismiss-regional-setup"' in source
    assert 'Set my context' in source

def test_company_site_discovery_is_candidate_facing_and_uid_scoped():
    from pathlib import Path
    source=Path("app/shared_api.py").read_text()
    assert '@router.post("/opportunities/scan-company")' in source
    assert 'collection("users").document(user.uid).collection("company_site_scans")' in source
    assert 'purpose":"candidate_opportunity_discovery' in source

def test_candidate_opportunity_workspace_contains_company_site_discovery():
    from pathlib import Path
    source=Path("app/static/v16_workspace.html").read_text()
    opportunities=source.split('<section id="opportunities"',1)[1].split('</section>',1)[0]
    source_ops=source.split('<section id="source-ops"',1)[1].split('</section>',1)[0]
    assert 'Find opportunities directly on company websites' in opportunities
    assert 'company-site-scan' not in source_ops


def test_company_source_suggestion_is_present_in_candidate_opportunities_not_ops():
    from pathlib import Path
    source=Path("app/static/v16_workspace.html").read_text()
    opportunities=source.split('<section id="opportunities"',1)[1].split('</section>',1)[0]
    source_ops=source.split('<section id="source-ops"',1)[1].split('</section>',1)[0]
    assert 'Suggest a company source for candidate discovery' in opportunities
    assert 'employer-discover' not in source_ops
    assert 'company-site-scan' not in source_ops

def test_candidate_source_suggestion_uses_candidate_discovery_endpoint_and_queue():
    from pathlib import Path
    api=Path("app/shared_api.py").read_text()
    ui=Path("app/static/v16_workspace.html").read_text()
    assert '@router.post("/opportunities/suggest-source")' in api
    assert 'collection("candidate_source_submissions")' in api
    assert "'/api/v16/discovery/opportunities/suggest-source'" in ui
