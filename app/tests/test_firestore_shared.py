from app.firestore_shared import SharedOpportunityStore, FirestoreGmailRepository

class Snap:
    def __init__(self, ref, data): self.ref,self.data=ref,data
    @property
    def exists(self): return self.data is not None
    @property
    def id(self): return self.ref.key
    def to_dict(self): return dict(self.data or {})
class Query:
    def __init__(self, col, limit=None): self.col,self.n=col,limit
    def where(self,*a,**k): return self
    def order_by(self,*a,**k): return self
    def limit(self,n): self.n=n; return self
    def stream(self):
        rows=[Snap(Ref(self.col.db,self.col.path,k),v) for (p,k),v in self.col.db.data.items() if p==self.col.path]
        return iter(rows[:self.n])
class Ref:
    def __init__(self,db,path,key): self.db,self.path,self.key=db,path,key
    def get(self): return Snap(self,self.db.data.get((self.path,self.key)))
    def create(self,data):
        k=(self.path,self.key)
        if k in self.db.data: raise ValueError('already exists')
        self.db.data[k]=dict(data)
    def set(self,data,merge=False):
        k=(self.path,self.key); self.db.data[k]={**(self.db.data.get(k,{}) if merge else {}),**data}
    def update(self,data): self.db.data[(self.path,self.key)].update(data)
    def collection(self,name): return Collection(self.db,self.path+'/'+self.key+'/'+name)
class Collection(Query):
    def __init__(self,db,path): self.db,self.path=db,path; self.n=None
    def document(self,key): return Ref(self.db,self.path,key)
    def order_by(self,*a,**k): return self
    def stream(self):
        rows=[Snap(Ref(self.db,self.path,k),v) for (p,k),v in self.db.data.items() if p==self.path]
        return iter(rows[:self.n])
class DB:
    def __init__(self): self.data={}
    def collection(self,name): return Collection(self,name)

def test_shared_opportunity_is_deduplicated_and_source_preserved():
    db=DB(); repo=SharedOpportunityStore(db)
    first=repo.upsert_opportunity(canonical_key='opp-1',payload={'title':'Engineer','company':'A'},source={'source':'board-a','url':'https://a/1'})
    second=repo.upsert_opportunity(canonical_key='opp-1',payload={'title':'Engineer II','company':'A'},source={'source':'board-b','url':'https://b/2'})
    assert first['id']==second['id']=='opp-1'
    assert repo.get_opportunity('opp-1')['title']=='Engineer II'
    assert len([k for k in db.data if k[0]=='opportunity_sources'])==2

def test_gmail_connection_and_send_records_are_uid_scoped():
    db=DB(); a=FirestoreGmailRepository(db,'a'); b=FirestoreGmailRepository(db,'b')
    a.save_connection('encrypted','a@example.com',['gmail.send'],123)
    assert a.connection()['encrypted_token']=='encrypted'
    assert b.connection() is None
    a.append_send({'application_id':'app-1','status':'accepted_by_gmail'})
    assert len(a.list_sends())==1
    assert b.list_sends()==[]

def test_shared_source_count_does_not_inflate_on_repeat_scan():
    db=DB(); repo=SharedOpportunityStore(db)
    source={'source':'board-a','url':'https://a/1'}
    repo.upsert_opportunity(canonical_key='opp-1',payload={'title':'Engineer'},source=source)
    repo.upsert_opportunity(canonical_key='opp-1',payload={'title':'Engineer'},source=source)
    assert repo.get_opportunity('opp-1')['source_count']==1
