from app.firestore_candidate_domains import CandidateDomainStore

class Snap:
    def __init__(self, ref, data=None): self.ref,self.data=ref,data
    @property
    def exists(self): return self.data is not None
    @property
    def id(self): return self.ref.key
    def to_dict(self): return dict(self.data or {})

class Query:
    def __init__(self, docs): self.docs=list(docs); self.n=None
    def order_by(self,*a,**k): return self
    def limit(self,n): self.n=n; return self
    def stream(self): return iter(self.docs[:self.n])

class Ref:
    def __init__(self, db, path, key): self.db,self.path,self.key=db,path,key
    @property
    def id(self): return self.key
    def get(self, **kwargs): return Snap(self,self.db.data.get((self.path,self.key)))
    def create(self,data):
        k=(self.path,self.key)
        if k in self.db.data: raise ValueError('exists')
        self.db.data[k]=dict(data)
    def update(self,data): self.db.data[(self.path,self.key)].update(data)
    def collection(self,name): return Collection(self.db,self.path+'/'+self.key+'/'+name)

class Collection:
    def __init__(self,db,path): self.db,self.path=db,path
    def document(self,key=None):
        import uuid
        return Ref(self.db,self.path,key or uuid.uuid4().hex)
    def order_by(self,*a,**k): return Query([Snap(Ref(self.db,self.path,key),val) for (path,key),val in self.db.data.items() if path==self.path])

class DB:
    def __init__(self): self.data={}
    def collection(self,name): return Collection(self,name)

def test_candidate_records_are_uid_scoped_and_owner_is_immutable():
    db=DB(); a=CandidateDomainStore(db,'uid-a'); b=CandidateDomainStore(db,'uid-b')
    created=a.create('commitments',{'title':'Follow up'})
    assert created['owner_uid']=='uid-a'
    assert b.get('commitments',created['id']) is None
    assert b.list('commitments')==[]
    changed=a.update('commitments',created['id'],{'owner_uid':'uid-b','title':'Updated'})
    assert changed['owner_uid']=='uid-a'
    assert changed['title']=='Updated'

def test_application_revisions_are_append_only_and_invalidate_approval():
    db=DB(); repo=CandidateDomainStore(db,'uid-a')
    app=repo.create_application({'title':'Engineer','opportunity_id':'opp-1','cv_version':'cv-v1'})
    first=app['current_revision_id']
    import pytest
    with pytest.raises(ValueError):
        repo.update('applications',app['id'],{'approval_status':'approved'})
    second=repo.append_application_revision(app['id'],{'title':'Engineer','cv_version':'cv-v2'})
    assert second['version_id']!=first
    assert repo.get('applications',app['id'])['approval_status']=='invalidated'
    versions=repo.versions('applications',app['id'])
    assert len(versions)==2
    assert {v['payload']['cv_version'] for v in versions}=={'cv-v1','cv-v2'}


def test_application_revision_head_and_approval_are_workflow_protected():
    import pytest
    db=DB(); repo=CandidateDomainStore(db,'uid-a')
    app=repo.create_application({'title':'Engineer'})
    for field,value in [('studio_stage','ready'),('current_revision_id','fake'),('approved_revision_hash','fake'),('status','submitted')]:
        with pytest.raises(ValueError): repo.update('applications',app['id'],{field:value})
    rev=repo.versions('applications',app['id'])[0]
    result=repo.transition_application_atomic(app['id'],'evidence','review')
    assert result['stage']=='evidence'
    with pytest.raises(RuntimeError): repo.transition_application_atomic(app['id'],'draft','review')
    repo.transition_application_atomic(app['id'],'draft','evidence',acknowledge_warnings=True)
    repo.transition_application_atomic(app['id'],'approval','draft')
    approved=repo.approve_application_atomic(app['id'],rev['version_id'],rev['payload_sha256'])
    assert approved['approved'] is True
    ready=repo.transition_application_atomic(app['id'],'ready','approval')
    assert ready['stage']=='ready'


def test_application_revision_approval_and_studio_state_are_bound_to_same_revision():
    import pytest
    db=DB(); repo=CandidateDomainStore(db,'uid-a')
    app=repo.create_application({'title':'Analyst'})
    revision=repo.versions('applications',app['id'])[0]
    repo.transition_application_atomic(app['id'],'evidence','review')
    repo.transition_application_atomic(app['id'],'draft','evidence',acknowledge_warnings=True)
    repo.transition_application_atomic(app['id'],'approval','draft')
    approved=repo.approve_application_atomic(app['id'],revision['version_id'],revision['payload_sha256'])
    assert approved['approved']
    # A concurrent edit invalidates approval and changes the head atomically.
    new=repo.append_application_revision(app['id'],{'title':'Analyst','updated':'yes'})
    head=repo.get('applications',app['id'])
    assert head['current_revision_id']==new['version_id']
    assert head['approval_status']=='invalidated'
    assert head['approved_revision_id'] is None
    with pytest.raises(RuntimeError): repo.transition_application_atomic(app['id'],'ready','draft')


def test_stale_application_editor_cannot_overwrite_new_revision():
    import pytest
    db=DB(); repo=CandidateDomainStore(db,'uid-a')
    app=repo.create_application({'title':'Engineer'})
    stale=app['current_revision_id']
    repo.append_application_revision(app['id'],{'title':'Engineer','body':'new'})
    with pytest.raises(RuntimeError,match='changed concurrently'):
        repo.append_application_revision_atomic(app['id'],{'title':'Engineer','body':'stale'},expected_revision_id=stale)

def test_candidate_journey_discovery_to_approved_application_and_outcome_learning():
    """Exercise the candidate-domain invariants across the complete local journey."""
    import pytest
    db=DB(); repo=CandidateDomainStore(db,'candidate-journey')

    # 1-2: a private workspace exists before candidate activity is recorded.
    workspace=db.collection('users').document('candidate-journey')
    workspace.create({'account_status':'ACTIVE','onboarding_status':'in_progress','owner_uid':'candidate-journey'})
    assert workspace.get().exists

    # 3-5: discovery result, candidate save and a durable assessment snapshot.
    opportunity={'opportunity_id':'opp-global-001','title':'Product Analyst','employer':'Example Labs','source_url':'https://careers.example.org/roles/1','freshness':'observed'}
    saved=repo.create('saved_opportunities',opportunity)
    assessment=repo.create('assessments',{'opportunity_id':'opp-global-001','fit_score':82,'eligibility':'verify','rationale':'Role fit is strong; work-authorisation details need confirmation.'})
    snapshot=repo.append_snapshot('assessments',assessment['id'],{'fit_score':82,'eligibility':'verify','evidence':['role description','candidate profile']},'assessment_snapshot')
    assert saved['owner_uid']=='candidate-journey'
    assert snapshot['payload']['eligibility']=='verify'

    # 6-8: application, evidence attachment as an immutable revision, then a further edit.
    application=repo.create_application({'opportunity_id':'opp-global-001','title':'Product Analyst','employer':'Example Labs','content':{'cover_letter':'Initial draft'}})
    original=application['current_revision_id']
    evidence_ref={'asset_id':'asset-cv-001','version_id':'version-1','sha256':'a'*64,'category':'cv'}
    revision=repo.append_application_revision(application['id'],{'cover_letter':'Revised draft','evidence_asset_refs':[evidence_ref]},expected_revision_id=original)
    assert revision['version_id']!=original
    assert revision['payload']['evidence_asset_refs'][0]['version_id']=='version-1'

    # 9: exact revision approval, then a subsequent edit must invalidate it.
    repo.transition_application_atomic(application['id'],'evidence','review')
    repo.transition_application_atomic(application['id'],'draft','evidence')
    repo.transition_application_atomic(application['id'],'approval','draft')
    approved=repo.approve_application_atomic(application['id'],revision['version_id'],revision['payload_sha256'])
    assert approved['approved'] is True
    head=repo.get('applications',application['id'])
    assert head['approved_revision_id']==revision['version_id']
    with pytest.raises(RuntimeError,match='changed concurrently'):
        repo.approve_application_atomic(application['id'],original,'stale-hash')

    # A changed revision after approval cannot be marked ready until re-approved.
    changed=repo.append_application_revision(application['id'],{'cover_letter':'Final corrected draft','evidence_asset_refs':[evidence_ref]},expected_revision_id=revision['version_id'])
    assert repo.get('applications',application['id'])['approval_status']=='invalidated'
    assert repo.get('applications',application['id'])['approved_revision_id'] is None
    with pytest.raises(RuntimeError,match='exact current revision'):
        repo.transition_application_atomic(application['id'],'ready','draft')
    repo.transition_application_atomic(application['id'],'approval','draft')
    repo.approve_application_atomic(application['id'],changed['version_id'],changed['payload_sha256'])
    repo.transition_application_atomic(application['id'],'ready','approval')
    assert repo.get('applications',application['id'])['studio_stage']=='ready'

    # 10: record a submission attempt against the exact approved revision, then append proof events.
    from app.firebase_runtime import Principal
    from app.v16_evolution_api import SubmissionAttempt, SubmissionEvent, create_submission_attempt, append_submission_event, CONFIRMATION
    from app.v16_workflows_api import ApplicationOutcomeCreate, record_application_outcome
    user=Principal(uid='candidate-journey',email='candidate@example.org',email_verified=True,provider='password',claims={})
    attempt=create_submission_attempt(application['id'],SubmissionAttempt(channel='manual',confirmation=CONFIRMATION,evidence_note='Submitted through the employer portal.'),user,db)
    assert attempt['revision_id']==changed['version_id']
    assert attempt['status_provenance']=='candidate_assertion'
    pending=append_submission_event(application['id'],attempt['attempt_id'],SubmissionEvent(new_status='submission_pending_verification',evidence_reference='candidate-note:portal-submit',note='Portal displayed a completion screen.'),user,db)
    assert pending['status']=='submission_pending_verification'
    submitted=append_submission_event(application['id'],attempt['attempt_id'],SubmissionEvent(new_status='submitted',evidence_reference='candidate-note:confirmation-number',note='Candidate recorded the portal reference.'),user,db)
    assert submitted['sequence']==3

    # 11-12: track an outcome; candidate-submitted evidence is never silently promoted to verified.
    outcome=record_application_outcome(application['id'],ApplicationOutcomeCreate(
        outcome='interview',observed_at='2026-11-15T10:00:00Z',source_type='candidate_supplied_evidence',
        evidence_reference='candidate-note:interview-invitation',notes='Interview invitation received.'
    ),user,db)
    assert outcome['application_id']==application['id']
    assert outcome['application_revision_id']==changed['version_id']
    assert outcome['provenance']=='candidate_assertion'
    assert outcome['verification_status']=='unverified'
    assert repo.list('outcomes',100)[0]['outcome']=='interview'


def test_outcome_api_rejects_naive_timestamps_and_other_users_applications():
    import pytest
    from fastapi import HTTPException
    from app.firebase_runtime import Principal
    from app.v16_workflows_api import ApplicationOutcomeCreate, record_application_outcome
    db=DB(); owner=CandidateDomainStore(db,'owner'); other=CandidateDomainStore(db,'other')
    app=owner.create_application({'title':'Research Associate','opportunity_id':'opp-2'})
    user=Principal(uid='other',email='other@example.org',email_verified=True,provider='password',claims={})
    with pytest.raises(HTTPException) as missing:
        record_application_outcome(app['id'],ApplicationOutcomeCreate(outcome='rejected',observed_at='2026-11-15T10:00:00Z'),user,db)
    assert missing.value.status_code==404
    with pytest.raises(HTTPException) as naive:
        record_application_outcome(app['id'],ApplicationOutcomeCreate(outcome='rejected',observed_at='2026-11-15T10:00:00'),Principal(uid='owner',email='owner@example.org',email_verified=True,provider='password',claims={}),db)
    assert naive.value.status_code==422


def test_career_advice_turns_early_outcomes_into_cautious_learning_guidance():
    from app.firebase_runtime import Principal
    from app.v16_evolution_api import career_advice
    db=DB(); repo=CandidateDomainStore(db,'learning-candidate')
    application=repo.create_application({'title':'Product Analyst','opportunity_id':'opp-learning'})
    repo.create('outcomes',{'application_id':application['id'],'outcome':'interview','provenance':'candidate_assertion','verification_status':'unverified'})
    user=Principal(uid='learning-candidate',email='learner@example.org',email_verified=True,provider='password',claims={})
    result=career_advice(user,db)
    recommendation=next(x for x in result['recommendations'] if x['id']=='interpret-early-outcomes-cautiously')
    assert 'too small a sample' in recommendation['reason']
    assert recommendation['evidence_refs'][1]['count']==1
    assert 'cannot establish causation' in recommendation['limitation']
