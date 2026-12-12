from datetime import datetime, timezone
from app.source_operations import detect_ats, stable_employer_key, coverage_diagnostics


def test_ats_resolution_supports_known_board_patterns():
    cases = [
        ('https://boards.greenhouse.io/acme', 'Greenhouse', 'acme'),
        ('https://jobs.ashbyhq.com/acme', 'Ashby', 'acme'),
        ('https://jobs.lever.co/acme', 'Lever', 'acme'),
        ('https://apply.workable.com/acme', 'Workable', 'acme'),
        ('https://acme.jobs.personio.de/', 'Personio', 'acme'),
        ('https://acme.wd5.myworkdayjobs.com/External', 'Workday', 'acme'),
        ('https://acme.bamboohr.com/careers', 'BambooHR', 'acme'),
        ('https://acme.breezy.hr/', 'Breezy HR', 'acme'),
        ('https://ats.rippling.com/acme/jobs', 'Rippling', 'acme'),
    ]
    for url, vendor, slug in cases:
        result = detect_ats(url)
        assert result['vendor'] == vendor
        assert result['board_identifier'] == slug
        assert result['confidence'] == 'high'


def test_ats_resolution_extracts_vendor_link_from_careers_page_html():
    result = detect_ats('https://careers.acme.example', '<a href="https://jobs.ashbyhq.com/acme">View jobs</a>')
    assert result['vendor'] == 'Ashby'
    assert result['board_identifier'] == 'acme'


def test_employer_key_is_stable_by_canonical_domain():
    assert stable_employer_key('Acme', 'https://www.acme.example') == stable_employer_key('ACME Ltd', 'https://acme.example/')


def test_coverage_diagnostics_identifies_zero_and_thin_sample_gaps():
    rows=[{'geography':{'country_code':'NG'},'opportunity_type':'Internship','source_names':['Remote OK']}]
    catalog=[{'country_code':'NG'},{'country_code':'GB'},{'country_code':'INT'}]
    result=coverage_diagnostics(rows,catalog)
    gaps={x['country_code']:x['coverage'] for x in result['country_gaps']}
    assert gaps == {'GB':'no_observed_records','NG':'thin_sample'}
    assert result['role_gaps'][0]['role_category'] == 'Internship'
    assert result['role_gaps'][0]['coverage'] == 'thin_sample'
    assert {x['role_category'] for x in result['role_gaps']} == {'Internship','Fellowship','Graduate Programme','Research Opportunity','Early-Career Programme','Part-Time Employment','Full-Time Employment','Other'}
    assert result['method'] == 'bounded_latest_sample_not_market_completeness'


def test_coverage_role_taxonomy_matches_classifier_vocabulary():
    from app.scoring import OPPORTUNITY_TYPES
    result=coverage_diagnostics([],[])
    assert [x["role_category"] for x in result["role_gaps"]] == list(OPPORTUNITY_TYPES)


def test_source_health_distinguishes_zero_results_from_failure():
    from app.source_operations import record_source_health
    class Snapshot:
        def __init__(self,ref): self.ref=ref; self.exists=bool(ref.payload)
        def to_dict(self): return self.ref.payload or {}
    class Ref:
        def __init__(self): self.payload={}
        def get(self): return Snapshot(self)
        def set(self,payload,merge=True): self.payload={**self.payload,**payload}
    class Collection:
        def __init__(self): self.ref=Ref()
        def document(self,key): return self.ref
    class DB:
        def __init__(self): self.col=Collection()
        def collection(self,name): return self.col
    db=DB()
    zero=record_source_health(db,"Test Provider",0)
    assert zero["status"] == "healthy_zero_results"
    failed=record_source_health(db,"Test Provider","error: timeout")
    assert failed["status"] == "failed"
    assert failed["success_rate"] == 0.5
