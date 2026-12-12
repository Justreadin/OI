from app.firestore_discovery import FirestoreDiscoveryAdapter

class FakeStore:
    def __init__(self): self.rows={}; self.calls=[]
    def get_opportunity(self,key): return self.rows.get(key)
    def upsert_opportunity(self,**kwargs):
        self.calls.append(kwargs); self.rows[kwargs['canonical_key']]=kwargs['payload']; return {'id':kwargs['canonical_key']}

class FakeDB:
    def collection(self,name): raise AssertionError('not needed for ingestion unit test')

def test_firestore_discovery_adapter_ingests_without_orm_or_candidate_scoring(monkeypatch):
    from app import scoring, application_channels
    monkeypatch.setattr(scoring,'classify_opportunity_type',lambda *a,**k:'Full-time')
    monkeypatch.setattr(application_channels,'classify_application_channel',lambda *a,**k:{'method':'ats','confidence':'high','recipient':'','evidence':'career page'})
    adapter=FirestoreDiscoveryAdapter(FakeDB()); adapter.store=FakeStore()
    first=adapter.ingest('Board','id-1','Example Co','Product Analyst','Remote','Role details','https://example.com/jobs/1')
    second=adapter.ingest('Board','id-1','Example Co','Product Analyst','Remote','Role details','https://example.com/jobs/1')
    assert first==1 and second==0
    assert len(adapter.store.calls)==2
    # Candidate-specific fit and eligibility must not be written into shared records.
    assert adapter.store.calls[0]['payload']['qualification']=='unassessed'
    assert adapter.store.calls[0]['payload']['score'] is None
    assert adapter.store.calls[0]['source']['url']=='https://example.com/jobs/1'
