from datetime import datetime, timedelta, timezone
import hashlib
import pytest
from fastapi import HTTPException

from app.firebase_runtime import Principal
from app.shared_api import apply_from_opportunity_share
from app.v16_app import app
from tests.test_firestore_shared import DB
from app.firestore_shared import SharedOpportunityStore


def test_public_share_page_and_apply_continuation_routes_are_registered():
    paths = {getattr(route, 'path', None): route for route in app.routes}
    assert '/s/{token}' in paths
    assert '/apply/continue' in paths
    assert paths['/s/{token}'].include_in_schema is False
    assert paths['/apply/continue'].include_in_schema is False


def test_shared_opportunity_page_exposes_apply_and_share_not_external_apply_route():
    from pathlib import Path
    source = Path('app/v16_app.py').read_text()
    assert 'APPLY WITH VARDINAL' in source
    assert 'id="share-opportunity"' in source
    assert 'href="/apply/continue#{token}"' in source
    assert 'name="referrer" content="no-referrer"' in source
    # The source URL is deliberately not rendered as an external application CTA.
    assert "source_html=''  # Shared-page conversion stays inside Vardinal" in source


def test_application_continuation_keeps_share_token_in_session_not_auth_query():
    from pathlib import Path
    source = Path('app/v16_app.py').read_text()
    assert "localStorage.setItem('vardinal_pending_share_'+state,token)" in source
    assert "encodeURIComponent('/apply/continue?state='+state)" in source
    assert "localStorage.removeItem('vardinal_pending_share_'+state)" in source
    assert "'/api/v16/discovery/share/'+encodeURIComponent(token)+'/apply'" in source


def test_email_verification_preserves_pending_application_continuation():
    from pathlib import Path
    source = Path('app/templates/auth.html').read_text()
    assert 'verificationReturnUrl()' in source
    assert "params.get('continueUrl')" in source
    assert "'&next='+encodeURIComponent(safe)" in source


def test_share_application_is_idempotent_and_records_private_attribution():
    db = DB()
    SharedOpportunityStore(db).upsert_opportunity(
        canonical_key='opp-share-1',
        payload={'title':'Product Analyst','company':'Example Labs','description':'Build products','url':'https://example.org/jobs/1','active':True},
        source={'source':'official','url':'https://example.org/jobs/1'},
    )
    token='A'*43
    digest=hashlib.sha256(token.encode()).hexdigest()
    db.collection('opportunity_share_links').document(digest).create({
        'opportunity_id':'opp-share-1','owner_uid':'sharer-uid',
        'created_at':datetime.now(timezone.utc),
        'expires_at':datetime.now(timezone.utc)+timedelta(days=30),
        'revoked_at':None,'access_count':0,
    })
    candidate=Principal(uid='candidate-uid',email='candidate@example.org',email_verified=True,provider='password',claims={})
    first=apply_from_opportunity_share(token,user=candidate,db=db)
    second=apply_from_opportunity_share(token,user=candidate,db=db)
    assert first['created'] is True
    assert second['resumed'] is True
    assert first['application_id']==second['application_id']
    app_doc=db.collection('users').document('candidate-uid').collection('applications').document(first['application_id']).get()
    assert app_doc.exists
    assert app_doc.to_dict()['owner_uid']=='candidate-uid'
    versions=db.collection('users').document('candidate-uid').collection('applications').document(first['application_id']).collection('versions').stream()
    version=next(iter(versions)).to_dict()
    origin=version['payload']['content']['application_origin']
    assert origin['channel']=='vardinal_share'
    assert origin['share_id']==digest
    assert 'sharer-uid' not in str(version)


def test_revoked_and_expired_share_links_cannot_start_applications():
    db=DB()
    SharedOpportunityStore(db).upsert_opportunity(canonical_key='opp-share-2',payload={'title':'Analyst','company':'Example','active':True},source={'source':'official','url':'https://example.org/job'})
    user=Principal(uid='candidate-uid',email='candidate@example.org',email_verified=True,provider='password',claims={})
    for token,expires,revoked in [
        ('B'*43,datetime.now(timezone.utc)+timedelta(days=1),datetime.now(timezone.utc)),
        ('C'*43,datetime.now(timezone.utc)-timedelta(days=1),None),
    ]:
        digest=hashlib.sha256(token.encode()).hexdigest()
        db.collection('opportunity_share_links').document(digest).create({'opportunity_id':'opp-share-2','expires_at':expires,'revoked_at':revoked})
        with pytest.raises(HTTPException) as error:
            apply_from_opportunity_share(token,user=user,db=db)
        assert error.value.status_code==410


def test_public_page_renders_only_the_two_primary_actions_and_safe_metadata():
    from app.v16_app import public_opportunity_share
    db=DB()
    SharedOpportunityStore(db).upsert_opportunity(
        canonical_key='opp-render',
        payload={'title':'Research Associate','company':'Northstar','location':'Remote','description':'Research role','work_mode':'remote','opportunity_type':'full_time','active':True},
        source={'source':'official','url':'https://example.org/job'},
    )
    token='D'*43; digest=hashlib.sha256(token.encode()).hexdigest()
    db.collection('opportunity_share_links').document(digest).create({'opportunity_id':'opp-render','expires_at':datetime.now(timezone.utc)+timedelta(days=5),'revoked_at':None,'access_count':0})
    response=public_opportunity_share(token,request=None,db=db)
    assert response.status_code==200
    assert 'APPLY WITH VARDINAL' in response.body.decode()
    assert 'SHARE' in response.body.decode()
    assert 'View original listing' not in response.body.decode()
    assert response.headers['cache-control']=='no-store'
    assert response.headers['referrer-policy']=='no-referrer'
