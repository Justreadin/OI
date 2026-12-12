import json
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import Job, Application, ProfileRecord, ProfileVersion, EvidenceMapping, EmailSendRecord
from app.integrity import (save_record_draft, publish_record, build_application_snapshot,
    audit_application_snapshot, deduplicate_opportunities, map_requirements, live_mapping_payload,
    opportunity_hash, canonical_json)


def make_db():
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine,sessionmaker(bind=engine,autoflush=False)()


def test_draft_updates_in_place_and_publish_archives_previous_version():
    engine,db=make_db()
    try:
        record=ProfileRecord(record_type="experience",record_key="payla",title="Payla")
        db.add(record);db.commit()
        first=ProfileVersion(record_id=record.id,version_label="1.0",version_number=10,status="published",snapshot_json=canonical_json({"role":"Founder"}),content_hash="old")
        db.add(first);db.commit();record.current_version_id=first.id;db.commit()
        draft1=save_record_draft(db,record,{"role":"Founder","outcome":"Draft A"})
        draft2=save_record_draft(db,record,{"role":"Founder","outcome":"Draft B"})
        assert draft1.id==draft2.id
        assert db.query(ProfileVersion).filter_by(record_id=record.id).count()==2
        from app.integrity import current_profile_map
        pre_publish_map,_=current_profile_map(db)
        assert pre_publish_map[f"experience:{record.record_key}"]==first.id
        assert draft1.id not in pre_publish_map.values()
        published=publish_record(db,record,"Added verified outcome")
        assert published.version_label=="1.1"
        assert published.status=="published"
        assert "outcome" in [x["field"] for x in json.loads(published.diff_json)]
        assert db.get(ProfileVersion,first.id).status=="archived"
        assert record.current_version_id==published.id
    finally: db.close();engine.dispose()


def test_application_snapshot_hash_detects_published_profile_change_and_diff():
    engine,db=make_db()
    try:
        job=Job(source="test",company="Example",title="Product Manager",location="Remote",url="https://example.org/role",description="Experience managing products is required.")
        db.add(job);db.commit()
        record=ProfileRecord(record_type="experience",record_key="payla",title="Payla")
        db.add(record);db.commit()
        v1=ProfileVersion(record_id=record.id,version_label="1.0",version_number=10,status="published",snapshot_json=canonical_json({"role":"Founder"}),content_hash="one")
        db.add(v1);db.commit();record.current_version_id=v1.id;db.commit()
        app=Application(job_id=job.id,cv_text="CV",cover_letter="Letter")
        db.add(app);db.commit()
        build_application_snapshot(db,app,{"opportunity_fit":80},[{"requirement":"Product","assessment":"supported"}])
        saved_hash=app.profile_snapshot_hash
        try:
            build_application_snapshot(db,app,{"opportunity_fit":10},[])
            assert False,"an existing application snapshot must not be overwritten"
        except ValueError as exc:
            assert "immutable" in str(exc)
        draft=save_record_draft(db,record,{"role":"Founder & Product Manager"})
        publish_record(db,record,"Clarified role")
        audit=audit_application_snapshot(db,app,{"opportunity_fit":80},[{"requirement":"Product","assessment":"supported"}])
        assert app.profile_snapshot_hash==saved_hash
        assert audit["profile_changed"] is True
        assert audit["hash_matches"] is False
        assert audit["changed_records"][0]["prepared_version"]=="1.0"
        assert audit["changed_records"][0]["current_version"]=="1.1"
        assert audit["changed_records"][0]["diff"]
    finally: db.close();engine.dispose()


def test_opportunity_dedup_preserves_earliest_and_latest_dates_and_source_references():
    engine,db=make_db()
    try:
        early=datetime(2026,1,1,tzinfo=timezone.utc); late=datetime(2026,2,1,tzinfo=timezone.utc)
        first=Job(source="Source A",company="Acme Ltd",title="Product Manager",location="Remote",url="https://a.example/jobs/1?utm_source=x",description="Product roadmap and stakeholder management.",discovered_at=early,last_seen_at=early,score=40)
        second=Job(source="Source B",company="ACME Ltd",title="Product Manager",location="Remote",url="https://b.example/jobs/2",description="A longer product manager description with roadmap and stakeholder management requirements.",discovered_at=late,last_seen_at=late,score=99)
        db.add_all([first,second]);db.commit()
        result=deduplicate_opportunities(db)
        db.refresh(first);db.refresh(second)
        assert result["canonical"]==1 and result["duplicates_merged"]==1
        assert second.canonical_id==first.id
        assert first.discovered_at.replace(tzinfo=timezone.utc)==early
        assert first.last_seen_at.replace(tzinfo=timezone.utc)==late
        assert first.primary_source=="Source A"
        refs=json.loads(first.source_references_json)
        assert len(refs)==2
        assert first.score != 99
        assert first.canonical_url.startswith("https://a.example")
    finally: db.close();engine.dispose()


def test_evidence_mapping_is_live_and_rerunnable_without_mutating_old_application_snapshot():
    engine,db=make_db()
    try:
        job=Job(source="test",company="Acme",title="Growth Manager",location="Remote",url="https://example.org/growth",description="Experience managing outbound campaigns and demand generation is required.")
        db.add(job);db.commit()
        rec=ProfileRecord(record_type="experience",record_key="aortem",title="Aortem")
        db.add(rec);db.commit()
        v=ProfileVersion(record_id=rec.id,version_label="1.0",version_number=10,status="published",snapshot_json=canonical_json({"role":"Growth & GTM","contribution":"Executed 94 outbound campaigns reaching prospects."}),content_hash="h")
        db.add(v);db.commit();rec.current_version_id=v.id;db.commit()
        live=map_requirements(db,job.id,persist=True)
        assert live
        assert any(x["assessment"] in {"supported","partial","potential_match"} for x in live)
        app=Application(job_id=job.id)
        db.add(app);db.commit()
        mapping=live_mapping_payload(db,job.id)
        build_application_snapshot(db,app,{"opportunity_fit":70},mapping)
        frozen=app.evidence_mapping_snapshot_json
        # New published evidence makes the current mapping stale before remapping.
        draft=save_record_draft(db,rec,{"role":"Growth & GTM","contribution":"Executed 94 outbound campaigns and managed CRM reporting."})
        publish_record(db,rec,"Added CRM evidence")
        stale_live=live_mapping_payload(db,job.id)
        assert stale_live and any(x["mapping_stale"] for x in stale_live)
        map_requirements(db,job.id,persist=True)
        fresh_live=live_mapping_payload(db,job.id)
        assert fresh_live and not any(x["mapping_stale"] for x in fresh_live)
        assert app.evidence_mapping_snapshot_json==frozen
        assert app.profile_snapshot_hash
    finally: db.close();engine.dispose()


def test_duplicate_send_guard_blocks_sent_sending_and_unknown():
    from app.gmail_service import ensure_no_duplicate_send, DuplicateSendError
    engine,db=make_db()
    try:
        job=Job(source="test",company="Acme",title="Analyst",location="Remote",url="https://example.org/a")
        db.add(job);db.commit()
        app=Application(job_id=job.id);db.add(app);db.commit()
        db.add(EmailSendRecord(application_id=app.id,recipient="hr@example.org",subject="Application",status="unknown"));db.commit()
        try:
            ensure_no_duplicate_send(db,app.id)
            assert False,"duplicate send should be blocked"
        except DuplicateSendError as exc:
            assert "unknown" in str(exc)
    finally: db.close();engine.dispose()


def test_transient_google_failures_use_exponential_backoff():
    from unittest.mock import patch
    from app import gmail_service
    class Response:
        def __init__(self,status): self.status_code=status
        def raise_for_status(self):
            if self.status_code>=400: raise RuntimeError(f"HTTP {self.status_code}")
        def json(self): return {"ok":True}
    responses=iter([Response(429),Response(503),Response(200)])
    delays=[]
    with patch.object(gmail_service.httpx,"request",side_effect=lambda *a,**k:next(responses)), patch.object(gmail_service.time,"sleep",side_effect=delays.append):
        result=gmail_service._request_with_backoff("POST","https://example.org",timeout=1)
    assert result.status_code==200
    assert delays==[1,2]


def test_canonical_json_normalises_key_order_and_whitespace():
    assert canonical_json({"b":"  hello   world ","a":1})==canonical_json({"a":1,"b":"hello world"})


def test_application_audit_detects_records_added_after_preparation():
    engine,db=make_db()
    try:
        job=Job(source="test",company="Acme",title="Analyst",location="Remote",url="https://example.org/analyst")
        db.add(job);db.commit()
        app=Application(job_id=job.id);db.add(app);db.commit()
        build_application_snapshot(db,app,{},[])
        record=ProfileRecord(record_type="project",record_key="new-project",title="New Project")
        db.add(record);db.commit()
        v=ProfileVersion(record_id=record.id,version_label="1.0",version_number=10,status="published",snapshot_json=canonical_json({"name":"New Project"}),content_hash="x")
        db.add(v);db.commit();record.current_version_id=v.id;db.commit()
        audit=audit_application_snapshot(db,app,{},[])
        assert audit["profile_changed"]
        assert any(x["record"]=="project:new-project" and x["change"]=="added_after_preparation" for x in audit["changed_records"])
    finally: db.close();engine.dispose()


def test_gap_requirements_are_persisted_in_live_mapping():
    engine,db=make_db()
    try:
        job=Job(source="test",company="Acme",title="Demand Gen Manager",location="Remote",url="https://example.org/demand",description="Seven years of enterprise demand generation experience is required.")
        db.add(job);db.commit()
        rows=map_requirements(db,job.id,persist=True)
        assert rows and rows[0]["assessment"]=="gap"
        live=live_mapping_payload(db,job.id)
        assert live and live[0]["assessment"]=="gap"
    finally: db.close();engine.dispose()


def test_requirement_extraction_keeps_preferred_and_essential_distinct():
    from app.integrity import extract_requirements
    rows=extract_requirements("Required: experience managing product roadmaps and stakeholder groups. Experience with SQL is preferred.")
    assert rows
    assert any(x["category"]=="product" and x["type"]=="essential" for x in rows)
    assert any(x["category"]=="analytics" and x["type"]=="preferred" for x in rows)


def test_stale_status_uses_last_verified_or_first_discovery_not_last_seen():
    from app.integrity import mark_stale_opportunities
    engine,db=make_db()
    try:
        old=datetime.now(timezone.utc)-timedelta(days=20)
        job=Job(source="test",company="Acme",title="Analyst",location="Remote",url="https://example.org/old",discovered_at=old,last_seen_at=datetime.now(timezone.utc),verification_status="new")
        db.add(job);db.commit()
        assert mark_stale_opportunities(db,14)==1
        db.refresh(job)
        assert job.verification_status=="stale"
        assert mark_stale_opportunities(db,14)==0
        from app.models import OpportunityVerification
        assert db.query(OpportunityVerification).filter_by(opportunity_id=job.id,status="stale").count()==1
    finally: db.close();engine.dispose()


def test_google_403_rate_limit_reason_is_retried():
    from unittest.mock import patch
    from app import gmail_service
    class Response:
        def __init__(self,status,body): self.status_code=status; self.body=body
        def json(self): return self.body
        def raise_for_status(self):
            if self.status_code>=400: raise RuntimeError(f"HTTP {self.status_code}")
    responses=iter([Response(403,{"error":{"errors":[{"reason":"rateLimitExceeded"}]}}),Response(200,{"ok":True})])
    delays=[]
    with patch.object(gmail_service.httpx,"request",side_effect=lambda *a,**k:next(responses)), patch.object(gmail_service.time,"sleep",side_effect=delays.append):
        result=gmail_service._request_with_backoff("POST","https://example.org",timeout=1)
    assert result.status_code==200 and delays==[1]


def test_first_publish_of_new_record_starts_at_version_1_0():
    engine,db=make_db()
    try:
        record=ProfileRecord(record_type="project",record_key="new-project",title="New Project")
        db.add(record);db.commit()
        save_record_draft(db,record,{"name":"New Project"})
        published=publish_record(db,record,"Initial publication")
        assert published.version_label=="1.0"
    finally: db.close();engine.dispose()


def test_candidate_generation_reads_published_records_not_draft_working_copy(monkeypatch):
    from app import candidate_profile
    monkeypatch.setattr(candidate_profile,"PATH","/tmp/nonexistent-profile-for-integrity-test.json")
    monkeypatch.setenv("CANDIDATE_PROFILE_PATH","/tmp/nonexistent-profile-for-integrity-test.json")
    monkeypatch.setattr(candidate_profile,"_load_versioned_profile",lambda version_map=None:{
        "identity":{"name":"Published Candidate","headline":"Product Builder"},
        "summary":{"summary":"Published summary","skills":"Python, SQL"},
        "education":None,
        "experience":[{"key":"payla","title":"Payla","content":{"organisation":"Payla","position":"Founder","facts":[{"claim":"Built a payment product.","status":"user_reported"}]},"version_id":11}],
        "achievement":[],"project":[],"evidence":[]})
    profile=candidate_profile.get_candidate_profile()
    assert profile["name"]=="Published Candidate"
    assert profile["candidate_details"]["summary"]=="Published summary"
    assert any(x["id"]=="payla" for x in profile["evidence"])


def test_deduplication_preserves_application_when_alias_is_merged():
    engine,db=make_db()
    try:
        early=datetime(2026,1,1,tzinfo=timezone.utc); late=datetime(2026,1,2,tzinfo=timezone.utc)
        canonical=Job(source="A",company="Acme",title="Product Manager",location="Remote",url="https://a.example/role",discovered_at=early,last_seen_at=early)
        alias=Job(source="B",company="ACME",title="Product Manager",location="Remote",url="https://b.example/role",discovered_at=late,last_seen_at=late)
        db.add_all([canonical,alias]);db.commit()
        application=Application(job_id=alias.id,cv_text="Existing CV",cover_letter="Existing letter")
        db.add(application);db.commit()
        deduplicate_opportunities(db)
        db.refresh(application)
        assert application.job_id==canonical.id
        assert db.query(Application).count()==1
    finally: db.close();engine.dispose()


def test_application_snapshot_can_be_built_from_captured_version_map_after_current_changes():
    engine,db=make_db()
    try:
        job=Job(source="test",company="Acme",title="Product Manager",location="Remote",url="https://example.org/pm")
        db.add(job);db.commit()
        record=ProfileRecord(record_type="experience",record_key="payla",title="Payla")
        db.add(record);db.commit()
        v1=ProfileVersion(record_id=record.id,version_label="1.0",version_number=10,status="published",snapshot_json=canonical_json({"role":"Founder","_record_title":"Payla"}),content_hash="v1")
        db.add(v1);db.commit();record.current_version_id=v1.id;db.commit()
        captured_map,_=__import__('app.integrity',fromlist=['current_profile_map']).current_profile_map(db)
        save_record_draft(db,record,{"role":"Founder & Product Manager"});publish_record(db,record,"New role detail")
        app=Application(job_id=job.id);db.add(app);db.commit()
        payload=build_application_snapshot(db,app,{"opportunity_fit":75},[],profile_version_map=captured_map)
        assert json.loads(app.profile_version_map)["experience:payla"]==v1.id
        assert payload["versions"]["experience:payla"]["content"]["role"]=="Founder"
    finally: db.close();engine.dispose()


def test_unchanged_application_snapshot_hash_matches_live_state():
    engine,db=make_db()
    try:
        job=Job(source="test",company="Acme",title="Analyst",location="Remote",url="https://example.org/analyst")
        db.add(job);db.commit()
        rec=ProfileRecord(record_type="identity",record_key="identity",title="Identity")
        db.add(rec);db.commit()
        v=ProfileVersion(record_id=rec.id,version_label="1.0",version_number=10,status="published",snapshot_json=canonical_json({"name":"Candidate","_record_title":"Identity"}),content_hash="x")
        db.add(v);db.commit();rec.current_version_id=v.id;db.commit()
        app=Application(job_id=job.id);db.add(app);db.commit()
        assessment={"opportunity_fit":70,"evidence_fit":"partial"};mapping=[{"requirement":"SQL","assessment":"supported"}]
        build_application_snapshot(db,app,assessment,mapping)
        audit=audit_application_snapshot(db,app,assessment,mapping)
        assert audit["hash_matches"] is True
        assert audit["profile_changed"] is False
        assert audit["assessment_changed"] is False
        assert audit["evidence_mapping_changed"] is False
    finally: db.close();engine.dispose()


def test_legacy_unversioned_profile_notes_do_not_feed_generation_after_v14_records_exist(tmp_path,monkeypatch):
    from app import candidate_profile
    path=tmp_path/"legacy-profile.json"
    path.write_text(json.dumps({"name":"Old Name","experience_notes":"Unversioned legacy note","project_notes":"Old project notes","achievements":"Old achievement notes"}),encoding="utf-8")
    monkeypatch.setattr(candidate_profile,"PATH",str(path))
    monkeypatch.setenv("CANDIDATE_PROFILE_PATH",str(path))
    monkeypatch.setattr(candidate_profile,"_load_versioned_profile",lambda version_map=None:{
        "identity":{"name":"Published Name"},"summary":{"summary":"Published summary"},
        "education":None,"experience":[{"key":"payla","title":"Payla","content":{"organisation":"Payla","position":"Founder"},"version_id":1}],
        "achievement":[],"project":[],"evidence":[]})
    profile=candidate_profile.get_candidate_profile()
    assert profile["name"]=="Published Name"
    assert profile["candidate_details"]["experience_notes"]==""
    assert profile["candidate_details"]["project_notes"]==""
    assert profile["candidate_details"]["achievements"]==""
