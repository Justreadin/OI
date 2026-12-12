from datetime import datetime, timezone, timedelta
import pytest
from app.company_intelligence import (
    canonical_domain, company_key, detect_ats, normalize_company,
    record_company_observation, record_vacancy_lifecycle, coverage_summary,
)

class Snap:
    def __init__(self, ref): self.ref=ref; self.id=ref.key
    @property
    def exists(self): return self.ref.key in self.ref.store
    def to_dict(self): return self.ref.store.get(self.ref.key)
class Ref:
    def __init__(self, store, key): self.store=store; self.key=key
    def get(self): return Snap(self)
    @property
    def exists(self): return self.key in self.store
    def create(self, data):
        if self.exists: raise ValueError('already exists')
        self.store[self.key]=dict(data)
    def set(self, data, merge=False): self.store[self.key]=({**self.store.get(self.key,{ }),**data} if merge else dict(data))
class Col:
    def __init__(self): self.store={}
    def document(self,key): return Ref(self.store,key)
class DB:
    def __init__(self): self.cols={}
    def collection(self,name): return self.cols.setdefault(name,Col())

def test_domain_normalization_and_idna():
    assert canonical_domain('https://WWW.Example.com:443/careers?x=1') == 'example.com'
    assert canonical_domain('https://münich.example/jobs') == 'xn--mnich-kva.example'
    assert canonical_domain('http://127.0.0.1/admin') == ''
    assert canonical_domain('file:///etc/passwd') == ''

def test_company_key_is_stable_for_domain_variants():
    assert company_key('https://www.example.com/jobs') == company_key('https://example.com')

def test_ats_detection_is_evidence_based():
    assert detect_ats('https://boards.greenhouse.io/acme')['provider'] == 'greenhouse'
    assert detect_ats('https://jobs.lever.co/acme')['provider'] == 'lever'
    assert detect_ats('https://jobs.ashbyhq.com/acme')['provider'] == 'ashby'
    assert detect_ats('https://careers.example.com')['confidence'] == 'none'

def test_company_normalization_never_claims_verification():
    row=normalize_company(' Acme  Inc ', 'https://www.acme.example', 'https://boards.greenhouse.io/acme')
    assert row['name']=='Acme Inc'
    assert row['canonical_domain']=='acme.example'
    assert row['identity_status']=='discovered_unverified'
    assert row['identity_confidence']==0
    assert row['ats']['provider']=='greenhouse'

def test_company_observations_are_idempotent_and_append_source_evidence():
    db=DB()
    first=record_company_observation(db,name='Acme',website='https://acme.example',careers_url='https://boards.greenhouse.io/acme',source='candidate_site_scan')
    second=record_company_observation(db,name='Acme Ltd',website='https://www.acme.example',source='ats_discovery')
    assert first['id']==second['id']
    assert set(second['observation_sources'])=={'candidate_site_scan','ats_discovery'}
    assert len(db.collection('company_observations').store)==2
    assert second['identity_status']=='discovered_unverified'

def test_vacancy_lifecycle_requires_explicit_supported_state_and_is_append_only():
    db=DB()
    event=record_vacancy_lifecycle(db,opportunity_id='job1',company_id='co1',content_hash='abc',status='missing_unconfirmed',source='career_page')
    assert event['status']=='missing_unconfirmed'
    assert 'not' not in event['closure_policy'] or 'requires' in event['closure_policy']
    with pytest.raises(ValueError):
        record_vacancy_lifecycle(db,opportunity_id='job1',company_id='co1',content_hash='abc',status='closed',source='career_page')
    record_vacancy_lifecycle(db,opportunity_id='job1',company_id='co1',content_hash='def',status='closed_confirmed',source='employer_api')
    assert len(db.collection('vacancy_lifecycle_events').store)==2

def test_coverage_summary_is_explicitly_bounded_and_distinguishes_monitored():
    result=coverage_summary([
        {'ats':{'provider':'greenhouse'},'identity_status':'discovered_unverified','monitoring_status':'active','regional_presence':['NG']},
        {'ats':{'provider':'unknown'},'identity_status':'verified'},
    ],[{'id':'1'},{'id':'2'}])
    assert result['company_records']==2
    assert result['companies_with_active_monitoring']==1
    assert result['vacancy_records_sampled']==2
    assert result['regional_presence_counts']=={'NG':1}
    assert 'not global market coverage' in result['warning']

def test_company_page_discovery_exposes_domain_and_conservative_ats_hint():
    from app.company_site_discovery import parse_company_page
    html='''<html><head><title>Acme Careers</title></head><body><a href="https://boards.greenhouse.io/acme">Careers</a></body></html>'''
    result=parse_company_page(html,'https://www.acme.example')
    assert result['canonical_domain']=='acme.example'
    assert result['identity_status']=='discovered_unverified'
    assert result['ats_detection']['provider']=='greenhouse'
