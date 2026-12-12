import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))

from app.services.application.intelligence import build_application_plan, classify_process, resolve_destinations
from app.services.briefing.briefing import build_briefing
from app.models.application_intelligence import WorkItemCreate, SubmissionAuthorisationCreate
from pydantic import ValidationError
from datetime import datetime, timezone, timedelta

def test_direct_email_classification_requires_evidence():
    result=classify_process({"title":"Analyst","description":"Send your CV to talent@example.org"},"",[])
    assert result["method"]=="direct_email"
    assert result["confidence"]=="strongly_inferred"
    assert result["recipient_candidates"]==["talent@example.org"]

def test_ats_destination_is_detected():
    plan=build_application_plan({"title":"Engineer","employer":"Acme"},"",[
        {"url":"https://boards.greenhouse.io/acme/jobs/123","kind":"unknown","source":"listing"}
    ])
    assert plan["process_classification"]["method"]=="ats_portal"
    assert plan["destination_resolution"]["state"]=="resolved"
    assert plan["destination_resolution"]["selected"]["ats"]=="greenhouse"
    assert "application_form" in [x["key"] for x in plan["workspaces"] if x["relevant"]]

def test_ambiguous_destinations_are_not_silently_selected():
    result=resolve_destinations([
        {"url":"https://jobs.example.org/a","kind":"employer_portal"},
        {"url":"https://jobs.example.org/b","kind":"employer_portal"},
    ])
    assert result["state"]=="ambiguous"
    assert result["selected"] is None

def test_direct_email_plan_does_not_activate_form():
    plan=build_application_plan(
        {"title":"Researcher","employer":"Acme"},
        "Send your CV and cover letter to careers@acme.org",
        [{"url":"https://acme.org/careers","kind":"direct_email","source":"employer_instruction","evidence":"careers@acme.org"}],
    )
    active={x["key"] for x in plan["workspaces"] if x["relevant"]}
    assert "correspondence" in active
    assert "application_form" not in active
    assert "application_materials" in active

def test_unknown_process_does_not_invent_requirements():
    plan=build_application_plan({"title":"Role","employer":"Acme"},"",[])
    assert plan["process_classification"]["method"]=="unknown"
    assert plan["process_classification"]["confidence"]=="unknown"
    assert plan["destination_resolution"]["state"]=="unresolved"
    assert plan["recommended_next_actions"][0]["key"]=="confirm_destination"

def test_plan_keeps_screening_unknown_until_discovered():
    plan=build_application_plan({"title":"Role"},"Apply online",[
        {"url":"https://jobs.ashbyhq.com/acme/123","kind":"ats_portal"}
    ])
    assert "screening_questions" not in [x["key"] for x in plan["requirements"]]
    plan2=build_application_plan({"title":"Role"},"Apply online",[
        {"url":"https://jobs.ashbyhq.com/acme/123","kind":"ats_portal"}
    ],form_inspected=True,screening_questions_discovered=True)
    assert "screening_questions" in [x["key"] for x in plan2["requirements"]]

def test_work_item_rejects_unrecognised_fields():
    try:
        WorkItemCreate(kind="screening_question",title="Question",untrusted=True)
        assert False
    except ValidationError:
        assert True

def test_authorisation_scope_is_explicit_and_bounded():
    payload=SubmissionAuthorisationCreate(
        revision_id="rev-1",destination="https://jobs.example.org/apply",
        method="browser",scope=["fill_selected_fields"],expires_in_minutes=20,
        confirmation="AUTHORISE VARDINAL TO SUBMIT THIS APPLICATION")
    assert "submit_application" not in payload.scope

class FakeRepo:
    def list(self,domain,limit):
        return {
            "applications":[{"id":"a1","title":"Engineer","employer":"Acme","status":"preparing","approval_status":"invalidated","updated_at":datetime.now(timezone.utc)}],
            "commitments":[{"id":"c1","title":"Follow up","due_at":(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),"status":"open"}],
            "saved_opportunities":[],
            "outcomes":[],
        }.get(domain,[])
    def versions(self,domain,key,limit):
        return [{"payload":{"application_plan":{"destination_resolution":{"state":"ambiguous"}}}}]

def test_briefing_aggregates_actions_and_commitments():
    result=build_briefing(FakeRepo(),now=datetime.now(timezone.utc),horizon_days=30)
    assert result["summary"]["active_applications"]==1
    keys={x["key"] for x in result["recommended_actions"]}
    assert "reapprove_application" in keys
    assert "resolve_destination" in keys
    assert any(x["type"]=="commitment" for x in result["upcoming_deadlines"])


def test_direct_email_destination_without_web_url_is_resolvable():
    plan=build_application_plan(
        {"title":"Analyst","employer":"Acme"},
        "Send your CV and cover letter to careers@acme.org",
        [{"kind":"direct_email","recipient_email":"careers@acme.org","source":"employer_instruction","evidence":"Listing says send application by email"}],
    )
    assert plan["destination_resolution"]["state"]=="resolved"
    assert plan["destination_resolution"]["selected"]["recipient_email"]=="careers@acme.org"
    assert plan["process_classification"]["method"]=="direct_email"
    requirements={x["key"]:x["classification"] for x in plan["requirements"]}
    assert requirements["cv"]=="employer_required"
    assert requirements["cover_letter"]=="employer_required"

def test_untrusted_http_destination_is_not_selected():
    result=resolve_destinations([{"url":"http://example.org/apply","kind":"employer_portal"}])
    assert result["state"]=="unresolved"
    assert result["selected"] is None


def test_email_and_portal_required_routes_are_not_misclassified_as_ambiguous():
    plan=build_application_plan(
        {"title":"Analyst","employer":"Acme"},
        "Submit through the portal and send your portfolio by email.",
        [
            {"url":"https://jobs.example.org/apply","kind":"employer_portal","is_required":True,"source":"employer_instruction"},
            {"kind":"direct_email","recipient_email":"careers@acme.org","is_required":True,"source":"employer_instruction"},
        ],
    )
    assert plan["destination_resolution"]["state"]=="resolved"
    assert plan["process_classification"]["method"]=="email_and_portal"
    assert plan["process_classification"]["confidence"]=="confirmed"


def test_studio_configuration_adapts_to_direct_email_and_keeps_all_workspaces_accessible():
    plan = build_application_plan(
        {"title": "Research Analyst", "employer": "Acme"},
        "Send your CV and cover letter to careers@acme.org",
        [{"kind": "direct_email", "recipient_email": "careers@acme.org", "source": "employer_instruction"}],
    )
    config = plan["studio_configuration"]
    assert config["mode"] == "job_adaptive"
    assert config["recommended_entry_workspace"] == "application_materials"
    assert config["ordered_workspaces"].index("correspondence") < config["ordered_workspaces"].index("review_approval")
    assert len(config["ordered_workspaces"]) == 7
    assert all(row["accessible"] for row in plan["workspaces"])
    assert "application_form" not in config["active_workspaces"]


def test_studio_configuration_adapts_to_ats_and_screening_discovery():
    plan = build_application_plan(
        {"title": "Software Engineer", "employer": "Acme"}, "Apply online",
        [{"url": "https://jobs.ashbyhq.com/acme/123", "kind": "ats_portal"}],
        form_inspected=True, screening_questions_discovered=True,
    )
    config = plan["studio_configuration"]
    assert config["process_type"] == "ats_portal"
    assert config["recommended_entry_workspace"] == "screening_questions"
    assert {"application_form", "screening_questions"}.issubset(config["active_workspaces"])
    assert config["ordered_workspaces"].index("application_form") < config["ordered_workspaces"].index("review_approval")


def test_unknown_material_mentions_do_not_become_active_employer_requirements():
    plan = build_application_plan({"title": "Role"}, "The role mentions a CV.", [])
    cv = next(x for x in plan["requirements"] if x["key"] == "cv")
    assert cv["classification"] == "unknown"
    assert "application_materials" not in plan["studio_configuration"]["active_workspaces"]

from app.services.application.intelligence import build_professional_record_context, rank_candidate_cv_variants

def test_professional_record_context_uses_only_published_candidate_records_and_selected_cv_text():
    records = [
        {"id":"experience-1","record_type":"experience","title":"Work experience",
         "current_version":{"version_id":"v1","state":"published","content":{"role":"Analyst","actions":["Built research models"]}}},
        {"id":"empty-draft","record_type":"achievement","title":"Unpublished",
         "current_version":{"version_id":"draft1","state":"draft","content":{"claim":"Not published"}}},
    ]
    result = build_professional_record_context(records, "Candidate-uploaded CV excerpt")
    assert result["sources"] == [{"record_id":"experience-1","version_id":"v1","record_type":"experience","title":"Work experience"}]
    assert any("Built research models" in fact for fact in result["facts"])
    assert any("Candidate-uploaded CV excerpt" in fact for fact in result["facts"])
    assert not any("Unpublished" in fact or "Not published" in fact for fact in result["facts"])

def test_cv_variant_recommendations_never_modify_or_generate_cv():
    rows = rank_candidate_cv_variants([
        {"asset_id":"a1","category":"cv","status":"active","title":"Product CV","cv_track":"Product","cv_variant_label":"Product Manager","current_version_id":"v1"},
        {"asset_id":"a2","category":"cv","status":"archived","title":"Old CV","cv_track":"Product"},
        {"asset_id":"a3","category":"cover_letter","status":"active","title":"Letter"},
    ], {"title":"Product Manager","track":"Product"})
    assert len(rows) == 1
    assert rows[0]["asset_id"] == "a1"
    assert rows[0]["selection_required"] is True

def test_new_screening_evidence_reconfigures_studio_and_appends_revision():
    from app.services.application.intelligence import reconfigure_application_from_evidence
    class Repo:
        def __init__(self):
            self.body = {"title":"Engineer","employer":"Acme","opportunity":{"title":"Engineer","employer":"Acme"},
                         "application_intelligence_input":{"instructions":"Apply online","destinations":[{"url":"https://jobs.ashbyhq.com/acme/1","kind":"ats_portal"}]},
                         "application_plan":build_application_plan({"title":"Engineer"},"Apply online",[{"url":"https://jobs.ashbyhq.com/acme/1","kind":"ats_portal"}])}
            self.appended = None
        def get(self, domain, key): return {"id":key} if domain=="applications" else None
        def versions(self, domain, key, limit): return [{"version_id":"r1","payload":self.body}]
        def list(self, domain, limit): return [{"kind":"screening_question","application_id":"app1"}] if domain=="work_items" else []
        def append_application_revision_atomic(self, key, body, expected):
            assert expected=="r1"
            self.appended=body
            return {"version_id":"r2"}
    repo=Repo()
    result=reconfigure_application_from_evidence(repo,"app1")
    assert result["changed"] is True
    assert result["revision_id"]=="r2"
    assert "screening_questions" in result["plan"]["studio_configuration"]["active_workspaces"]
    assert result["approval_invalidated"] is True
