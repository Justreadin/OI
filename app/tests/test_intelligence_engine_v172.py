from app.intelligence_engine import verify_employer_identity, extract_eligibility_policy, market_snapshot

def test_employer_domain_alignment_is_signal_not_verification():
    result=verify_employer_identity('Acme','https://jobs.acme.com/role','https://acme.com/careers')
    assert result['domain_mismatch'] is False
    assert result['verified'] is False
    mismatch=verify_employer_identity('Acme','https://acme-careers.example/role','https://acme.com/jobs')
    assert mismatch['status']=='domain_mismatch_review'

def test_policy_extraction_preserves_evidence_and_uncertainty():
    result=extract_eligibility_policy('Applicants must be based in Germany. We do not sponsor visas. Must work within UTC+1 to UTC+3.')
    kinds={x['type'] for x in result['policies']}
    assert 'country_restriction' in kinds
    assert 'sponsorship_policy' in kinds
    assert 'timezone_restriction' in kinds
    assert result['candidate_decision']=='verify_with_employer'

def test_empty_policy_is_not_eligibility_confirmation():
    result=extract_eligibility_policy('We are an equal opportunity employer.')
    assert result['status']=='no_explicit_policy_extracted'
    assert 'not evidence' in result['interpretation']

def test_market_snapshot_is_descriptive():
    result=market_snapshot([{'company':'Acme','track':'Product','geography':{'country_code':'DE'},'work_mode':'remote','source':'ATS'}])
    assert result['sample_size']==1
    assert result['by_country'][0]=={'label':'DE','count':1}
    assert 'not the entire labour market' in result['limitations'][0]
