from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient
from app.database import Base, get_db
from app.main import app
from app.models import Job, Application, EmailSendRecord, ProfileRecord, ProfileVersion, OpportunityVerification, EvidenceMapping, AssessmentDimension


def route_client():
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session=sessionmaker(bind=engine,autoflush=False)
    def override_get_db():
        db=Session()
        try: yield db
        finally: db.close()
    app.dependency_overrides[get_db]=override_get_db
    return TestClient(app),engine,Session


def close_client(client,engine):
    client.close(); app.dependency_overrides.clear(); engine.dispose()


def test_profile_record_create_draft_publish_and_history_routes():
    client,engine,Session=route_client()
    try:
        created=client.post("/api/profile-records",json={"record_type":"experience","record_key":"route-payla","title":"Payla","content":{"organisation":"Payla","position":"Founder"}})
        assert created.status_code==200
        record_id=created.json()["id"]
        saved=client.post(f"/api/profile-records/{record_id}/draft",json={"title":"Payla Signature","content":{"organisation":"Payla Signature","position":"Founder"}})
        assert saved.status_code==200 and saved.json()["status"]=="draft"
        published=client.post(f"/api/profile-records/{record_id}/publish",json={"change_note":"Clarified organisation name"})
        assert published.status_code==200 and published.json()["version"]=="1.0"
        history=client.get(f"/api/profile-records/{record_id}/history")
        assert history.status_code==200
        assert history.json()[0]["status"]=="published"
        assert history.json()[0]["diff"]
    finally: close_client(client,engine)


def test_opportunity_verification_route_records_status_history():
    client,engine,Session=route_client()
    try:
        db=Session(); job=Job(source="Route",company="Acme",title="Analyst",location="Remote",url="https://example.org/analyst");db.add(job);db.commit();jid=job.id;db.close()
        response=client.post(f"/opportunity/{jid}/verification",data={"status":"verified","source":"https://acme.example/careers/analyst","notes":"Employer listing checked"},follow_redirects=False)
        assert response.status_code==303
        db=Session(); job=db.get(Job,jid)
        assert job.verification_status=="verified"
        assert db.query(OpportunityVerification).filter_by(opportunity_id=jid,status="verified").count()==1
        db.close()
    finally: close_client(client,engine)


def test_live_remap_route_returns_mapping_without_application_snapshot_mutation():
    client,engine,Session=route_client()
    try:
        db=Session(); job=Job(source="Route",company="Acme",title="Demand Gen Manager",location="Remote",url="https://example.org/demand",description="Experience with enterprise demand generation and campaign management is required.")
        db.add(job);db.commit();jid=job.id
        app_record=Application(job_id=jid,cv_text="CV",cover_letter="Letter",profile_snapshot_hash="sha256:fixed",evidence_mapping_snapshot_json='[{"frozen":true}]')
        db.add(app_record);db.commit();aid=app_record.id;db.close()
        response=client.post(f"/api/opportunities/{jid}/remap")
        assert response.status_code==200
        assert response.json()["mapping_count"]>=1
        assert "Existing application snapshots were not modified" in response.json()["note"]
        db=Session(); saved=db.get(Application,aid)
        assert saved.evidence_mapping_snapshot_json=='[{"frozen":true}]'
        assert db.query(AssessmentDimension).filter_by(opportunity_id=jid).count()==1
        db.close()
    finally: close_client(client,engine)


def test_application_audit_route_includes_integrity_fingerprint():
    client,engine,Session=route_client()
    try:
        db=Session(); job=Job(source="Route",company="Acme",title="Analyst",location="Remote",url="https://example.org/analyst",description="Experience with financial analysis is required.")
        db.add(job);db.commit();a=Application(job_id=job.id,cv_text="CV",cover_letter="Letter");db.add(a);db.commit();aid=a.id;db.close()
        response=client.get(f"/application/{aid}/audit")
        assert response.status_code==200
        assert response.json()["integrity_snapshot"]["hash"].startswith("sha256:")
    finally: close_client(client,engine)


def test_send_email_route_refuses_duplicate_sent_application():
    client,engine,Session=route_client()
    try:
        db=Session(); job=Job(source="Route",company="Acme",title="Analyst",location="Remote",url="https://example.org/analyst")
        db.add(job);db.commit();a=Application(job_id=job.id,status="approved",cv_text="CV",cover_letter="Letter");db.add(a);db.commit()
        db.add(EmailSendRecord(application_id=a.id,recipient="hr@example.org",subject="Application",status="sent",gmail_message_id="gmail-123"));db.commit();aid=a.id;db.close()
        response=client.post(f"/application/{aid}/send-email",data={"recipient":"hr@example.org","subject":"Application","body":"Hello","authorization":"I APPROVE THIS EMAIL TO BE SENT"})
        assert response.status_code==409
        assert "Duplicate" in response.text or "send attempt already exists" in response.text
    finally: close_client(client,engine)


def test_evidence_library_lists_only_published_items_and_links_them_to_records():
    client,engine,Session=route_client()
    try:
        created=client.post("/api/profile-records",json={"record_type":"evidence","record_key":"route-proof","title":"Portfolio proof","content":{"title":"Portfolio proof","url":"https://portfolio.example/proof","provenance":"Candidate-provided portfolio URL"}})
        assert created.status_code==200
        evidence_id=created.json()["id"]
        assert all(x["key"]!="route-proof" for x in client.get('/api/evidence-items').json())
        published=client.post(f"/api/profile-records/{evidence_id}/publish",json={"change_note":"Published evidence"})
        assert published.status_code==200
        assert any(x["key"]=="route-proof" for x in client.get('/api/evidence-items').json())
        experience=client.post("/api/profile-records",json={"record_type":"experience","record_key":"route-role","title":"Role","content":{"organisation":"Example","position":"PM","evidence_ids":["route-proof"]}})
        role_id=experience.json()["id"]
        client.post(f"/api/profile-records/{role_id}/publish",json={"change_note":"Linked evidence"})
        db=Session(); evidence=db.query(__import__('app.models',fromlist=['EvidenceItem']).EvidenceItem).filter_by(evidence_key="route-proof").first()
        assert role_id in __import__('json').loads(evidence.linked_record_ids)
        db.close()
    finally: close_client(client,engine)
