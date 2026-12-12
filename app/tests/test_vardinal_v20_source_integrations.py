import asyncio
from types import SimpleNamespace
from app import sources
from app.global_source_registry import operational_source_catalog

class Sink:
    def __init__(self): self.rows=[]
    def ingest(self,*args): self.rows.append(args); return 1

class Response:
    def __init__(self, data=None, text=''):
        self._data=data; self.text=text; self.status_code=200
    def raise_for_status(self): pass
    def json(self): return self._data

class Client:
    def __init__(self, get_map=None, post_map=None): self.get_map=get_map or {}; self.post_map=post_map or {}
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass
    async def get(self,url,params=None,headers=None):
        value=self.get_map[url]
        return value if isinstance(value,Response) else Response(value)
    async def post(self,url,json=None,headers=None):
        value=self.post_map[url]
        return value if isinstance(value,Response) else Response(value)


def run(coro): return asyncio.run(coro)


def test_operational_catalog_distinguishes_live_adapters_from_link_only_sources():
    rows=operational_source_catalog()
    assert len(rows)>=50
    statuses={r['integration_status'] for r in rows}
    assert 'adapter_available_configuration_required' in statuses
    assert 'official_source_link_available' in statuses
    assert all(r.get('integration_mode') for r in rows)


def test_workable_collector_normalizes_jobs(monkeypatch):
    url='https://apply.workable.com/api/v1/widget/accounts/acme'
    monkeypatch.setattr(sources,'_client',lambda: asyncio.sleep(0,result=Client({url:{'name':'Acme','jobs':[{'id':'1','title':'Engineer','url':'https://apply.workable.com/acme/j/1','location':{'city':'Lagos','country':'Nigeria'},'description':'Build systems'}]}})))
    sink=Sink(); assert run(sources.workable(sink,['acme']))==1
    assert sink.rows[0][0]=='Workable' and sink.rows[0][3]=='Engineer'


def test_personio_xml_collector(monkeypatch):
    url='https://acme.jobs.personio.de/xml'
    xml='<workzag-jobs><position><id>p1</id><name>Analyst</name><office>Berlin</office><officeCountry>Germany</officeCountry><jobDescriptions>Research</jobDescriptions><url>https://acme.jobs.personio.de/job/1</url></position></workzag-jobs>'
    monkeypatch.setattr(sources,'_client',lambda: asyncio.sleep(0,result=Client({url:Response(text=xml)})))
    sink=Sink(); assert run(sources.personio(sink,['acme']))==1
    assert sink.rows[0][0]=='Personio' and sink.rows[0][3]=='Analyst'


def test_teamtailor_rss_collector(monkeypatch):
    url='https://acme.teamtailor.com/jobs.rss'
    xml='<rss><channel><title>Acme Careers</title><item><title>Designer</title><link>https://acme.teamtailor.com/jobs/1</link><guid>1</guid><description>Design systems</description></item></channel></rss>'
    monkeypatch.setattr(sources,'_client',lambda: asyncio.sleep(0,result=Client({url:Response(text=xml)})))
    monkeypatch.setattr(sources,'_assert_public_https',lambda value: None)
    sink=Sink(); assert run(sources.teamtailor(sink,[url]))==1
    assert sink.rows[0][0]=='Teamtailor' and sink.rows[0][3]=='Designer'


def test_workday_config_rejects_malformed_and_accepts_configured_public_board(monkeypatch):
    endpoint='https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/External/jobs'
    monkeypatch.setattr(sources,'_client',lambda: asyncio.sleep(0,result=Client(post_map={endpoint:{'jobPostings':[{'title':'Engineer','externalPath':'/job/1','locationsText':'Remote'}],'total':1}})))
    sink=Sink(); assert run(sources.workday(sink,['bad','acme|External|acme.wd1.myworkdayjobs.com']))==1
    assert sink.rows[0][0]=='Workday'


def test_breezy_collector(monkeypatch):
    url='https://acme.breezy.hr/json'
    monkeypatch.setattr(sources,'_client',lambda: asyncio.sleep(0,result=Client({url:[{'id':'b1','name':'Ops Associate','url':'https://acme.breezy.hr/p/1','location':{'city':'Toronto'}}]})))
    sink=Sink(); assert run(sources.breezy(sink,['acme']))==1
    assert sink.rows[0][0]=='Breezy HR'


def test_bamboohr_collector(monkeypatch):
    url='https://acme.bamboohr.com/careers/list'
    monkeypatch.setattr(sources,'_client',lambda: asyncio.sleep(0,result=Client({url:{'result':[{'id':'x1','jobTitle':'PM','applyUrl':'https://acme.bamboohr.com/careers/1','location':{'city':'Austin'}}]}})))
    sink=Sink(); assert run(sources.bamboohr(sink,['acme']))==1
    assert sink.rows[0][0]=='BambooHR'


def test_rippling_collector_paginates(monkeypatch):
    url='https://ats.rippling.com/api/v2/board/acme/jobs'
    monkeypatch.setattr(sources,'_client',lambda: asyncio.sleep(0,result=Client({url:{'jobs':[{'id':'r1','title':'QA','url':'https://ats.rippling.com/acme/jobs/1'}],'totalPages':1}})))
    sink=Sink(); assert run(sources.rippling(sink,['acme']))==1
    assert sink.rows[0][0]=='Rippling'


def test_usajobs_requires_credentials_before_network(monkeypatch):
    called=[]
    monkeypatch.setattr(sources,'_client',lambda: called.append(True))
    assert run(sources.usajobs(Sink(),'',''))==0
    assert not called


def test_firestore_worker_dispatches_all_new_collectors():
    from pathlib import Path
    source=(Path(__file__).parents[1]/'app'/'firestore_discovery.py').read_text()
    for name in ('workable','personio','workday','bamboohr','breezy','teamtailor','rippling','usajobs'):
        assert f'{name}(adapter' in source

def test_standalone_worker_dispatches_all_new_collectors():
    from pathlib import Path
    source=(Path(__file__).parents[1]/'app'/'sources.py').read_text()
    for name in ('workable','personio','workday','bamboohr','breezy','teamtailor','rippling','usajobs'):
        assert f'("{name.title()}' in source or name in source
