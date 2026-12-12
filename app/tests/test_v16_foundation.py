from datetime import datetime, timezone
import hashlib
import pytest
from app.firestore_repositories import UserScopedRepository, UserRepository
from app.firebase_runtime import Principal
from app.cloudinary_storage import CloudinaryStorage

class Snap:
    def __init__(self, exists=False, data=None): self.exists=exists; self._data=data or {}
    def to_dict(self): return self._data
class Doc:
    def __init__(self, store, key): self.store=store; self.key=key; self.sub={}
    def get(self): return Snap(self.key in self.store,self.store.get(self.key))
    def create(self,data):
        if self.key in self.store: raise ValueError('exists')
        self.store[self.key]=data
    def set(self,data,merge=False): self.store[self.key]={**(self.store.get(self.key,{}) if merge else {}),**data}
    def update(self,data): self.store[self.key].update(data)
    def delete(self): self.store.pop(self.key,None)
    def collection(self,name): return Collection(self.store.setdefault(self.key+'::'+name,{}))
class Collection:
    def __init__(self,store): self.store=store
    def document(self,key): return Doc(self.store,key)
class FakeDB:
    def __init__(self): self.store={}
    def collection(self,name): return Collection(self.store.setdefault(name,{}))

def test_user_repository_bootstrap_is_repeatable():
    db=FakeDB(); repo=UserRepository(db)
    first,created=repo.ensure('uid-a',email='a@example.com',display_name='A',email_verified=True,provider='google.com')
    second,created_again=repo.ensure('uid-a',email='a@example.com',display_name='A',email_verified=True,provider='google.com')
    assert created is True and created_again is False
    assert first['uid']=='uid-a' and second['uid']=='uid-a'
    assert db.store['users']['uid-a']['account_status']=='ACTIVE'

def test_user_scoped_repository_never_uses_caller_supplied_owner():
    db=FakeDB(); repo=UserScopedRepository(db,'uid-a','applications')
    key=repo.create({'title':'Application','owner_uid':'uid-b'})
    assert repo.get(key)['owner_uid']=='uid-a'
    assert UserScopedRepository(db,'uid-b','applications').get(key) is None

def test_user_scoped_repo_requires_uid():
    with pytest.raises(ValueError): UserScopedRepository(FakeDB(),'','applications')

class FakeUploader:
    def __init__(self): self.calls=[]
    def upload(self,*args,**kwargs):
        self.calls.append(kwargs); return {'public_id':kwargs['public_id'],'bytes':4,'secure_url':'https://cloudinary.test/private','resource_type':kwargs['resource_type']}
class FakeAPI: pass

def test_cloudinary_upload_uses_authenticated_asset_and_hash():
    uploader=FakeUploader(); storage=CloudinaryStorage('cloud','key','secret',uploader=uploader,api=FakeAPI())
    data=b'test'; obj=storage.put(data,'oi/users/uid-a/evidence/asset/version')
    assert obj.sha256==hashlib.sha256(data).hexdigest()
    assert obj.backend=='cloudinary' and obj.size_bytes==4
    assert uploader.calls[0]['type']=='authenticated'
    assert uploader.calls[0]['overwrite'] is False
    assert uploader.calls[0]['context']['oi_sha256']==obj.sha256

def test_principal_is_uid_centric():
    principal=Principal('uid-a','a@example.com',True,'google.com',{})
    assert principal.uid=='uid-a' and principal.email_verified

def test_passwordless_email_link_flow_is_present_in_auth_screen():
    from pathlib import Path
    source=Path('app/templates/auth.html').read_text()
    assert 'sendSignInLinkToEmail' in source
    assert 'isSignInWithEmailLink' in source
    assert 'signInWithEmailLink' in source
    assert 'oiEmailForSignIn' in source
    assert 'email-link' in source

def test_workspace_api_uses_uid_scoped_firestore_repositories():
    from pathlib import Path
    source=Path('app/workspace_api.py').read_text()
    assert 'FirestoreCandidateProfileRepository(db,user.uid)' in source
    assert 'FirestoreEvidenceAssetRepository(db,user.uid)' in source
    assert 'CloudinaryStorage' in source
    assert 'sha256' in source


def test_user_repository_marks_workspace_ready_without_requiring_profile_completion():
    db=FakeDB(); repo=UserRepository(db)
    account,created=repo.ensure('uid-global',email='global@example.com',display_name='Candidate',email_verified=True,provider='google.com')
    assert created is True
    assert account['workspace_status']=='ready'
    assert account['onboarding_status']=='not_started'
    assert account['onboarding_step']=='optional_context'

def test_existing_account_bootstrap_is_idempotent_and_keeps_workspace_ready():
    db=FakeDB(); repo=UserRepository(db)
    repo.ensure('uid-existing',email='candidate@example.com',display_name='Candidate',email_verified=True,provider='google.com')
    second,created=repo.ensure('uid-existing',email='candidate@example.com',display_name='Candidate',email_verified=True,provider='google.com')
    assert created is False
    assert second['workspace_status']=='ready'
    assert db.store['users']['uid-existing']['workspace_status']=='ready'
