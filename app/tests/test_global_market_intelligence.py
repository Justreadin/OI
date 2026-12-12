from app.global_market import employer_evidence, interpret_eligibility, aggregate_market


def test_employer_signal_never_claims_verified():
    result = employer_evidence('Acme', 'https://boards.greenhouse.io/acme/jobs/1')
    assert result['status'] == 'ats_hosted'
    assert result['verified'] is False
    assert result['confidence'] == 'moderate'


def test_employer_without_domain_evidence_is_low_confidence():
    result = employer_evidence('Acme', 'https://unknown.example/jobs/1')
    assert result['status'] == 'insufficient_evidence'
    assert result['confidence'] == 'low'


def test_eligibility_keeps_missing_candidate_context_as_verify():
    result = interpret_eligibility({'eligible_country_codes': ['GB']}, {})
    assert result['status'] == 'verify'
    assert 'residence_country' in result['missing_candidate_inputs']
    assert result['not_a_legal_determination'] is True


def test_eligibility_reports_explicit_candidate_match():
    result = interpret_eligibility({'eligible_country_codes': ['GB']}, {
        'residence_country': 'United Kingdom', 'work_authorisation_mode': 'residence_country'
    })
    assert result['status'] == 'likely'
    assert result['matched_country_codes'] == ['GB']


def test_market_analytics_are_descriptive_and_country_neutral():
    result = aggregate_market([
        {'company': 'Acme', 'track': 'Product', 'primary_source': 'Adzuna · GB',
         'geography': {'country_codes': ['GB']}, 'work_mode': 'remote', 'last_seen_age_days': 4},
        {'company': 'Beta', 'track': 'Research', 'primary_source': 'Ashby',
         'geography': {'country_codes': ['SG']}, 'work_mode': 'hybrid', 'last_seen_age_days': 60},
    ])
    assert result['sample_size'] == 2
    assert {x['label'] for x in result['by_country']} == {'GB', 'SG'}
    assert result['freshness']['fresh'] == 1 and result['freshness']['stale'] == 1
    assert 'not the full global labour market' in result['limitations'][0]
