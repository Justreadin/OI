from datetime import datetime, timezone, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app.database import Base, get_db
from app.main import app
from app.models import (Job, Application, EvidenceItem, ProfileRecord, ProfileVersion,
                        ApplicationOutcome, OutcomeEvidence, Commitment, CompensationObservation,
                        ApplicationCompensationSnapshot, OpportunityDisposition)
from app.coherence import record_outcome, application_analytics, personal_market_intelligence, ensure_sqlite_immutability_triggers


def setup_client():
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    ensure_sqlite_immutability_triggers(engine)
    Session=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)
    def override():
        db=Session()
        try: yield db
        finally: db.close()
    app.dependency_overrides[get_db]=override
    return TestClient(app),engine,Session


def teardown(client,engine):
    client.close(); app.dependency_overrides.clear(); engine.dispose()


def seed_app(Session, status="submitted"):
    db=Session(); job=Job(source="Brave",company="Acme",title="Product Manager",location="Remote",url=f"https://example.org/{status}",
        description="Salary €90,000 - €110,000 annually. Product analytics and management experience required.",track="Product",score=85)
    db.add(job); db.commit(); row=Application(job_id=job.id,status=status,submitted_at=datetime.now(timezone.utc) if status=="submitted" else None,
        track_at_submission="Product",source_at_submission="Brave",cv_variant_key="founder_cv",assessment_snapshot_json='{"evidence_fit":"strong"}')
    db.add(row); db.commit(); ids=(job.id,row.id); db.close(); return ids


def seed_evidence(Session):
    db=Session(); record=ProfileRecord(record_type="evidence",record_key="outcome-proof",title="Interview email"); db.add(record); db.commit()
    version=ProfileVersion(record_id=record.id,version_label="1.0",version_number=1,status="published",snapshot_json='{"title":"Interview email"}')
    db.add(version); db.commit(); evidence=EvidenceItem(evidence_key="outcome-proof",evidence_type="url",title="Interview email",url="https://example.org/proof",current_version_id=version.id)
    db.add(evidence); db.commit(); eid=evidence.id; db.close(); return eid


def test_confirmed_outcome_requires_published_evidence_and_records_two_timestamps():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session); eid=seed_evidence(Session)
        missing=client.post(f"/api/applications/{aid}/outcomes",json={"state":"acknowledged","occurred_at":"2026-11-10T10:00:00Z","confidence":"confirmed"})
        assert missing.status_code==422
        response=client.post(f"/api/applications/{aid}/outcomes",json={"state":"acknowledged","occurred_at":"2026-11-10T10:00:00Z","confidence":"confirmed","evidence_ids":[eid]})
        assert response.status_code==200
        assert response.json()["recorded_at"] and response.json()["occurred_at"].startswith("2026-11-10")
        history=client.get(f"/api/applications/{aid}/outcomes").json()
        assert history[0]["confidence"]=="confirmed" and history[0]["evidence"][0]["id"]==eid
    finally: teardown(client,engine)


def test_outcome_transition_rules_and_terminal_state():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        assert client.post(f"/api/applications/{aid}/outcomes",json={"state":"accepted","occurred_at":"2026-11-10T10:00:00Z","confidence":"reported"}).status_code==422
        assert client.post(f"/api/applications/{aid}/outcomes",json={"state":"acknowledged","occurred_at":"2026-11-10T10:00:00Z","confidence":"reported"}).status_code==200
        assert client.post(f"/api/applications/{aid}/outcomes",json={"state":"interview","occurred_at":"2026-11-11T10:00:00Z","confidence":"reported"}).status_code==200
        assert client.post(f"/api/applications/{aid}/outcomes",json={"state":"rejected","occurred_at":"2026-11-12T10:00:00Z","confidence":"unverified"}).status_code==200
        assert client.post(f"/api/applications/{aid}/outcomes",json={"state":"offer","occurred_at":"2026-11-13T10:00:00Z","confidence":"reported"}).status_code==422
    finally: teardown(client,engine)


def test_outcomes_are_immutable_at_orm_level():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        client.post(f"/api/applications/{aid}/outcomes",json={"state":"acknowledged","occurred_at":"2026-11-10T10:00:00Z","confidence":"reported"})
        db=Session(); event=db.query(ApplicationOutcome).first(); event.notes="rewritten"
        try:
            db.commit(); assert False, "immutable event update should fail"
        except ValueError: db.rollback()
        db.close()
    finally: teardown(client,engine)


def test_outcome_rejected_for_unsubmitted_application():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session,status="draft")
        response=client.post(f"/api/applications/{aid}/outcomes",json={"state":"acknowledged","occurred_at":"2026-11-10T10:00:00Z","confidence":"unverified"})
        assert response.status_code==409
    finally: teardown(client,engine)


def test_analytics_has_explicit_denominator_and_confidence_distribution():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        client.post(f"/api/applications/{aid}/outcomes",json={"state":"interview","occurred_at":"2026-11-10T10:00:00Z","confidence":"reported"})
        data=client.get("/api/career-intelligence").json()["applications"]
        row=next(x for x in data["funnel"] if x["transition"]=="submitted → interview")
        assert row["numerator"]==1 and row["denominator"]==1
        assert row["confidence"]["reported"]==1
        assert aid in row["application_ids"]
    finally: teardown(client,engine)


def test_analytics_does_not_treat_missing_outcome_as_rejection():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        data=client.get("/api/career-intelligence").json()["applications"]
        assert data["current_states"]["submitted"]==1
        assert data["current_states"]["rejected"]==0
        assert data["funnel"][0]["confidence"]["no_outcome"]==1
    finally: teardown(client,engine)


def test_market_intelligence_requires_explicit_skip_and_keeps_currency_separate():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        db=Session(); job=Job(source="Adzuna",company="Other",title="Growth Lead",location="Remote",url="https://example.org/skip",description="Salary €70,000 - €80,000 annually.",track="Growth")
        db.add(job); db.commit(); db.add(OpportunityDisposition(opportunity_id=job.id,state="skipped"));
        db.add(CompensationObservation(opportunity_id=jid,advertised_min=90000,advertised_max=110000,currency="EUR",payment_frequency="annual",source_reference="listing"))
        db.add(CompensationObservation(opportunity_id=job.id,advertised_min=70000,advertised_max=80000,currency="EUR",payment_frequency="annual",source_reference="listing")); db.commit(); db.close()
        data=client.get("/api/career-intelligence").json()["market"]["signals"]
        assert any(x["bucket"]=="applied" and x["currency"]=="EUR" for x in data)
        assert any(x["bucket"]=="skipped" and x["currency"]=="EUR" for x in data)
    finally: teardown(client,engine)


def test_skipped_opportunity_requires_no_application():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        response=client.post(f"/api/opportunities/{jid}/skip",data={})
        assert response.status_code==409
    finally: teardown(client,engine)


def test_completed_commitment_requires_evidence():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        db=Session(); row=Commitment(application_id=aid,opportunity_id=jid,kind="follow_up",origin="explicit",source_reference="candidate",description="Follow up",due_at=datetime.now(timezone.utc),state="pending");db.add(row);db.commit();cid=row.id;db.close()
        response=client.post(f"/api/commitments/{cid}/complete",json={})
        assert response.status_code==422
    finally: teardown(client,engine)


def test_commitment_followup_is_derived_idempotently_after_five_days():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        db=Session(); row=db.get(Application,aid); row.submitted_at=datetime.now(timezone.utc)-timedelta(days=8); db.commit(); db.close()
        first=client.get("/api/commitments").json(); second=client.get("/api/commitments").json()
        followups=[x for x in first if x["kind"]=="follow_up" and x["origin"]=="derived"]
        assert len(followups)==1 and followups[0]["state"]=="overdue"
        assert len(second)==len(first)
    finally: teardown(client,engine)


def test_gmail_legacy_routes_redirect_to_settings():
    client,engine,Session=setup_client()
    try:
        assert client.get("/gmail",follow_redirects=False).headers["location"]=="/settings/integrations"
        assert client.get("/gmail/connect",follow_redirects=False).headers["location"]=="/settings/integrations/gmail/connect"
        assert client.get("/gmail/oauth/callback?code=abc&state=x",follow_redirects=False).headers["location"].startswith("http://testserver/settings/integrations/gmail/oauth/callback?")
    finally: teardown(client,engine)


def test_four_primary_navigation_destinations_render():
    client,engine,Session=setup_client()
    try:
        for path in ("/","/opportunities","/candidate-profile","/settings"):
            response=client.get(path); assert response.status_code==200
            for label in ("BRIEFING","OPPORTUNITIES","PROFILE","SETTINGS"):
                assert label in response.text
    finally: teardown(client,engine)


def test_market_snapshot_is_immutable():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session); db=Session(); snap=ApplicationCompensationSnapshot(application_id=aid,advertised_min=90000,advertised_max=110000,currency="EUR",payment_frequency="annual");db.add(snap);db.commit();snap.advertised_min=100000
        try: db.commit(); assert False
        except ValueError: db.rollback()
        db.close()
    finally: teardown(client,engine)


def test_profile_evolution_records_before_and_after_snapshots():
    client,engine,Session=setup_client()
    try:
        db=Session(); from app.profile import PROFILE
        track=next(iter(PROFILE["tracks"]))
        job=Job(source="Test",company="Acme",title="Analyst",location="Remote",url="https://example.org/evolution",description="Financial analysis and reporting experience required.",track=track,score=99)
        db.add(job); db.commit(); db.close()
        created=client.post("/api/profile-records",json={"record_type":"experience","record_key":"evolution-test","title":"Finance role","content":{"position":"Financial analyst","responsibilities":"Financial analysis and reporting"}})
        assert created.status_code==200
        response=client.post(f"/api/profile-records/{created.json()['id']}/publish",json={"change_note":"Publish evidence"})
        assert response.status_code==200
        assert "opportunities_evaluated" in response.json()
        rows=client.get("/api/profile-evolution/latest").json()
        assert isinstance(rows,list)
    finally: teardown(client,engine)


def test_acceptance_requires_prior_offer_and_then_becomes_terminal():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        for state,day in (("acknowledged",10),("screening",11),("interview",12),("offer",13)):
            response=client.post(f"/api/applications/{aid}/outcomes",json={"state":state,"occurred_at":f"2026-11-{day}T10:00:00Z","confidence":"reported"})
            assert response.status_code==200
        assert client.post(f"/api/applications/{aid}/outcomes",json={"state":"accepted","occurred_at":"2026-11-14T10:00:00Z","confidence":"reported"}).status_code==200
        assert client.post(f"/api/applications/{aid}/outcomes",json={"state":"closed","occurred_at":"2026-11-15T10:00:00Z","confidence":"reported"}).status_code==422
    finally: teardown(client,engine)


def test_interview_market_signal_survives_later_rejection():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        client.post(f"/api/applications/{aid}/outcomes",json={"state":"interview","occurred_at":"2026-11-10T10:00:00Z","confidence":"confirmed","evidence_ids":[seed_evidence(Session)]})
        client.post(f"/api/applications/{aid}/outcomes",json={"state":"rejected","occurred_at":"2026-11-12T10:00:00Z","confidence":"reported"})
        signals=client.get("/api/career-intelligence").json()["market"]["signals"]
        assert any(x["bucket"]=="interviews" and aid in x["application_ids"] for x in signals)
        assert any(x["bucket"]=="rejections" and aid in x["application_ids"] for x in signals)
    finally: teardown(client,engine)


def test_unmarked_unapplied_opportunity_is_not_assumed_skipped():
    client,engine,Session=setup_client()
    try:
        db=Session(); job=Job(source="Test",company="No decision",title="Engineer",location="Remote",url="https://example.org/no-decision",description="Salary €80,000 - €90,000 annually.");db.add(job);db.commit();db.add(CompensationObservation(opportunity_id=job.id,advertised_min=80000,advertised_max=90000,currency="EUR",payment_frequency="annual"));db.commit();db.close()
        signals=client.get("/api/career-intelligence").json()["market"]["signals"]
        assert not any(x["bucket"]=="skipped" for x in signals)
    finally: teardown(client,engine)


def test_opportunity_deadline_creates_pre_application_commitment():
    client,engine,Session=setup_client()
    try:
        db=Session(); job=Job(source="Test",company="Acme",title="Analyst",location="Remote",url="https://example.org/deadline",application_deadline=datetime.now(timezone.utc)+timedelta(days=2));db.add(job);db.commit();jid=job.id;db.close()
        rows=client.get("/api/commitments").json()
        assert any(x["opportunity_id"]==jid and x["kind"]=="application_deadline" for x in rows)
    finally: teardown(client,engine)


def test_commitment_completion_persists_its_own_evidence_reference():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session); eid=seed_evidence(Session)
        created=client.post("/api/commitments",json={"application_id":aid,"kind":"follow_up","due_at":"2026-12-01T10:00:00Z","description":"Follow up with recruiter"})
        cid=created.json()["id"]
        response=client.post(f"/api/commitments/{cid}/complete",json={"evidence_item_id":eid})
        assert response.status_code==200
        db=Session(); row=db.get(Commitment,cid); assert row.state=="done" and row.evidence_item_id==eid; db.close()
    finally: teardown(client,engine)


def test_submission_freezes_advertised_compensation_and_cv_context():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session,status="approved")
        response=client.post(f"/application/{aid}/submitted",data={"confirmation":"I CONFIRM I SUBMITTED THIS APPLICATION"},follow_redirects=False)
        assert response.status_code==303
        db=Session(); row=db.query(ApplicationCompensationSnapshot).filter_by(application_id=aid).first()
        app_row=db.get(Application,aid)
        assert row is not None and row.currency=="EUR" and app_row.track_at_submission=="Product" and app_row.source_at_submission=="Brave"
        db.close()
        assert client.post(f"/application/{aid}/cv-variant",data={"variant":"new-version"},follow_redirects=False).status_code==409
    finally: teardown(client,engine)


def test_opportunities_catalogue_includes_inactive_canonical_records():
    client,engine,Session=setup_client()
    try:
        db=Session(); job=Job(source="Test",company="Closed Co",title="Closed role",location="Remote",url="https://example.org/closed",active=False,verification_status="closed");db.add(job);db.commit();db.close()
        briefing=client.get("/").text; catalogue=client.get("/opportunities?view=all").text
        assert "Closed role" not in briefing
        assert "Closed role" in catalogue
        assert "APPLICATION PIPELINE" not in catalogue and "PORTABLE RECORDS" not in catalogue
    finally: teardown(client,engine)


def test_gmail_integrations_page_has_consistent_service_cards():
    client,engine,Session=setup_client()
    try:
        response=client.get("/settings/integrations")
        assert response.status_code==200
        for name in ("Gmail","OpenAI","Brave Search","Adzuna","Firebase"):
            assert name in response.text
    finally: teardown(client,engine)


def test_profile_evolution_run_summary_is_persisted():
    client,engine,Session=setup_client()
    try:
        from app.profile import PROFILE
        db=Session(); track=next(iter(PROFILE["tracks"]))
        job=Job(source="Test",company="Evolution Co",title="Analyst",location="Remote",url="https://example.org/evolution-run",description="Financial reporting and analysis required.",track=track,score=99)
        db.add(job);db.commit();db.close()
        created=client.post("/api/profile-records",json={"record_type":"experience","record_key":"evolution-run","title":"Analyst","content":{"position":"Analyst","responsibilities":"Financial reporting and analysis"}})
        result=client.post(f"/api/profile-records/{created.json()['id']}/publish",json={"change_note":"publish"})
        assert result.status_code==200 and result.json()["run_id"]
        page=client.get("/candidate-profile")
        assert "opportunities" in page.text.lower() and "improved" in page.text.lower()
    finally: teardown(client,engine)


def test_historical_outcome_can_be_entered_late_without_rewriting_current_state():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        first=client.post(f"/api/applications/{aid}/outcomes",json={"state":"interview","occurred_at":"2026-11-12T10:00:00Z","confidence":"reported"})
        late=client.post(f"/api/applications/{aid}/outcomes",json={"state":"screening","occurred_at":"2026-11-11T10:00:00Z","confidence":"reported"})
        assert first.status_code==200 and late.status_code==200
        db=Session(); row=db.get(Application,aid); assert row.current_outcome_state=="interview"; db.close()
        history=client.get(f"/api/applications/{aid}/outcomes").json()
        assert [x["state"] for x in history]==["interview","screening"]
    finally: teardown(client,engine)


def test_unverified_outcome_cannot_attach_evidence():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session); eid=seed_evidence(Session)
        response=client.post(f"/api/applications/{aid}/outcomes",json={"state":"acknowledged","occurred_at":"2026-11-10T10:00:00Z","confidence":"unverified","evidence_ids":[eid]})
        assert response.status_code==422
    finally: teardown(client,engine)


def test_time_to_outcome_includes_submitted_to_first_recorded_transition():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        client.post(f"/api/applications/{aid}/outcomes",json={"state":"acknowledged","occurred_at":"2026-11-10T10:00:00Z","confidence":"reported"})
        data=client.get("/api/career-intelligence").json()["applications"]["time_to_outcome"]
        assert any(x["transition"]=="submitted → acknowledged" and x["count"]==1 for x in data)
    finally: teardown(client,engine)


def test_profile_evolution_improved_worsened_unchanged_partition_evaluated_set():
    client,engine,Session=setup_client()
    try:
        from app.profile import PROFILE
        db=Session(); track=next(iter(PROFILE["tracks"]))
        db.add(Job(source="Test",company="Partition Co",title="Analyst",location="Remote",url="https://example.org/partition",description="Financial reporting and analysis required.",track=track,score=99));db.commit();db.close()
        created=client.post("/api/profile-records",json={"record_type":"experience","record_key":"partition-test","title":"Analyst","content":{"position":"Analyst","responsibilities":"Financial reporting and analysis"}})
        result=client.post(f"/api/profile-records/{created.json()['id']}/publish",json={"change_note":"publish"}).json()
        assert result["improved"]+result["worsened"]+result["unchanged"]==result["opportunities_evaluated"]
    finally: teardown(client,engine)


def test_analytics_does_not_infer_acknowledgement_from_an_interview_event():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        client.post(f"/api/applications/{aid}/outcomes",json={"state":"interview","occurred_at":"2026-11-10T10:00:00Z","confidence":"reported"})
        funnel=client.get("/api/career-intelligence").json()["applications"]["funnel"]
        ack=next(x for x in funnel if x["transition"]=="submitted → acknowledged")
        interview=next(x for x in funnel if x["transition"]=="submitted → interview")
        assert ack["numerator"]==0 and interview["numerator"]==1
    finally: teardown(client,engine)


def test_gmail_details_are_nested_under_integrations_and_use_new_routes():
    client,engine,Session=setup_client()
    try:
        response=client.get("/settings/integrations/gmail")
        assert response.status_code==200
        assert "/settings/integrations/gmail/connect" in response.text
        assert 'href="/gmail/connect"' not in response.text
        db=Session(); from app.models import GmailConnection; db.add(GmailConnection(email="candidate@example.com",encrypted_token="encrypted")); db.commit(); db.close()
        connected=client.get("/settings/integrations/gmail")
        assert "/settings/integrations/gmail/disconnect" in connected.text
    finally: teardown(client,engine)


def test_all_four_analytics_patterns_are_auditable():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        client.post(f"/api/applications/{aid}/outcomes",json={"state":"interview","occurred_at":"2026-11-10T10:00:00Z","confidence":"reported"})
        data=client.get("/api/career-intelligence").json()["applications"]
        dimensions={x["dimension"] for x in data["patterns"]}
        assert dimensions=={"track","source","evidence_strength","cv_variant"}
        for pattern in data["patterns"]:
            for entry in pattern["entries"]:
                assert entry["total"]>=0 and "application_ids" in entry
                assert set(entry["confidence"])=={"confirmed","reported","unverified","no_outcome"}
    finally: teardown(client,engine)


def test_market_ranges_include_confidence_and_capture_basis():
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        db=Session(); db.add(CompensationObservation(opportunity_id=jid,advertised_min=90000,advertised_max=110000,currency="EUR",payment_frequency="annual",confidence="high",recorded_by="candidate"));db.commit();db.close()
        data=client.get("/api/career-intelligence").json()["market"]
        row=next(x for x in data["signals"] if x["bucket"]=="applied")
        assert row["confidence"]["high"]>=1
        assert "capture_basis" in row and "application_ids" in row and "opportunity_ids" in row
    finally: teardown(client,engine)


def test_sqlite_triggers_block_raw_sql_rewrites_of_outcome_history():
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    client,engine,Session=setup_client()
    try:
        jid,aid=seed_app(Session)
        client.post(f"/api/applications/{aid}/outcomes",json={"state":"acknowledged","occurred_at":"2026-11-10T10:00:00Z","confidence":"reported"})
        db=Session(); event=db.query(ApplicationOutcome).first()
        try:
            db.execute(text("UPDATE application_outcomes SET notes='rewritten' WHERE id=:id"),{"id":event.id})
            db.commit(); assert False, "SQLite immutability trigger should reject UPDATE"
        except IntegrityError: db.rollback()
        try:
            db.execute(text("DELETE FROM application_outcomes WHERE id=:id"),{"id":event.id})
            db.commit(); assert False, "SQLite immutability trigger should reject DELETE"
        except IntegrityError: db.rollback()
        db.close()
    finally: teardown(client,engine)
