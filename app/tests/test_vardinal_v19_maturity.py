from app.global_source_registry import source_catalog


def test_global_source_registry_has_multiple_regions_and_clear_integration_status():
    rows=source_catalog()
    regions={row['region'] for row in rows}
    assert {'africa','europe','asia_pacific','middle_east','americas','global'} <= regions
    assert len(rows) >= 50
    assert all(row['integration_status']=='catalogued_not_integrated' for row in rows)
    assert all(row['url'].startswith('https://') for row in rows)


def test_source_registry_does_not_claim_measured_market_coverage():
    rows=source_catalog()
    assert all('not yet measured' in row['coverage_claim'] for row in rows)


def test_firestore_search_method_is_cursor_paginated_and_explicit_about_search_mode():
    from pathlib import Path
    source=(Path(__file__).parents[1]/'app'/'firestore_shared.py').read_text()
    assert 'def search_opportunities' in source
    assert 'start_after(snap)' in source
    assert 'array_contains' in source
    assert 'exact_token' in source


def test_discovery_registers_smartrecruiters_and_recruitee_sources():
    from pathlib import Path
    source=(Path(__file__).parents[1]/'app'/'firestore_discovery.py').read_text()
    assert 'smartrecruiters(adapter' in source
    assert 'recruitee(adapter' in source


def test_dream_company_match_exposes_relevance_and_identity_limits():
    from pathlib import Path
    source=(Path(__file__).parents[1]/'app'/'v16_app.py').read_text()
    assert 'role_relevance_score' in source
    assert 'employer_identity_confidence' in source
    assert 'candidate_supplied_unverified' in source
