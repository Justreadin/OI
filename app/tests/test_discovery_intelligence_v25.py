from datetime import datetime, timedelta, timezone
from app.discovery_intelligence import canonicalize_url, vacancy_fingerprint, freshness, semantic_relevance, quality_assessment, rank_opportunity


def test_canonical_url_removes_tracking_and_fragment_but_preserves_meaningful_query():
    assert canonicalize_url('https://www.Example.com/jobs/123/?utm_source=x&team=research#apply') == 'https://example.com/jobs/123?team=research'


def test_vacancy_fingerprint_uses_canonical_url_when_available():
    a=vacancy_fingerprint('Research Analyst','Acme','London','https://example.com/job/1?utm_source=a')
    b=vacancy_fingerprint('Different title','Other employer','Remote','https://www.example.com/job/1?utm_campaign=b')
    assert a==b


def test_freshness_is_time_aware_and_deadline_sensitive():
    now=datetime(2026,11,15,tzinfo=timezone.utc)
    assert freshness({'last_seen_at':now-timedelta(days=1)},now)['state']=='very_fresh'
    assert freshness({'last_seen_at':now-timedelta(days=50)},now)['state']=='stale'
    assert freshness({'last_seen_at':now,'application_deadline':now-timedelta(days=1)},now)['state']=='expired'
    assert freshness({},now)['state']=='unknown'


def test_semantic_relevance_explains_matched_and_unobserved_skills():
    row={'title':'Product Analyst','description':'SQL, experimentation, stakeholder research and dashboard design.'}
    result=semantic_relevance(row,{'target_roles':['Product Analyst'],'skills':['SQL','Python','experimentation']})
    assert result['score']>0
    assert 'sql' in result['matched_skills']
    assert 'python' in result['unobserved_skills']
    assert result['method']=='weighted_token_and_phrase_evidence_v1'


def test_rank_keeps_eligibility_separate_and_discloses_uncertainty():
    row={'title':'Product Analyst','company':'Acme','description':'SQL and experimentation','url':'https://acme.example/jobs/1','primary_source':'Acme Careers','source_names':['Acme Careers'],'last_seen_at':datetime.now(timezone.utc)}
    result=rank_opportunity(row,{'target_roles':['Product Analyst'],'skills':['SQL']},base_fit=80,eligibility='verify')
    assert result['score']>0
    assert result['eligibility_treatment']=='separate_dimension_not_inferred_from_fit'
    assert any('Eligibility' in x for x in result['warnings'])
    assert result['method']=='candidate_discovery_rank_v2_5_explainable'


def test_quality_measures_record_completeness_not_legitimacy():
    result=quality_assessment({'title':'Analyst','company':'Acme','description':'A detailed role description','url':'https://acme.example/jobs/1','source_names':['careers']},freshness({}))
    assert result['score']>=55
    assert 'not employer legitimacy' in result['limitations'][0]
