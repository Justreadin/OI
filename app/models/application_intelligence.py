"""Validated request models for Application Intelligence and Studio."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import BaseModel, Field, HttpUrl, ConfigDict

WorkItemKind = Literal[
    "opportunity_inspection", "application_form_inspection",
    "screening_question", "correspondence", "application_preparation",
    "email_draft", "manual_application", "cover_letter_draft"
]

class WorkItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: WorkItemKind
    title: str = Field(min_length=1, max_length=240)
    source_url: str | None = Field(default=None, max_length=2048)
    input_text: str = Field(default="", max_length=30000)
    context: dict[str, Any] = Field(default_factory=dict)
    opportunity_id: str | None = Field(default=None, max_length=160)

class WorkItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=240)
    input_text: str | None = Field(default=None, max_length=30000)
    context: dict[str, Any] | None = None
    status: Literal["open","in_progress","completed","blocked","archived"] | None = None

class WorkItemAssociation(BaseModel):
    application_id: str = Field(min_length=1, max_length=160)

class DestinationCandidate(BaseModel):
    url: str | None = Field(default=None, max_length=2048)
    recipient_email: str | None = Field(default=None, max_length=320)
    kind: Literal["direct_email","employer_portal","ats_portal","external_platform","unknown"] = "unknown"
    source: str = Field(default="candidate_supplied", max_length=120)
    evidence: str = Field(default="", max_length=3000)
    is_selected: bool = False
    is_alternative: bool = False
    is_required: bool = False

class ApplicationPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opportunity: dict[str, Any] = Field(default_factory=dict)
    instructions: str = Field(default="", max_length=20000)
    destinations: list[DestinationCandidate] = Field(default_factory=list)
    selected_destination_url: str | None = Field(default=None, max_length=2048)
    form_inspected: bool = False
    screening_questions_discovered: bool = False
    candidate_context: dict[str, Any] = Field(default_factory=dict)

class ApplicationMaterialSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material_type: Literal["cv","cover_letter","portfolio","certificate","transcript","writing_sample","other"]
    asset_id: str = Field(min_length=1, max_length=200)
    version_id: str = Field(min_length=1, max_length=200)
    file_reference: str = Field(default="", max_length=2048)
    label: str = Field(default="", max_length=240)

class ScreeningQuestionCreate(BaseModel):
    question: str = Field(min_length=5, max_length=10000)
    word_limit: int | None = Field(default=None, ge=1, le=5000)
    format_requirement: str = Field(default="", max_length=500)
    candidate_context: str = Field(default="", max_length=12000)
    evidence: list[dict[str, Any]] = Field(default_factory=list, max_length=50)

class ScreeningAnswerUpdate(BaseModel):
    answer: str = Field(min_length=1, max_length=12000)
    candidate_reviewed: bool = False

class ExecutionPreference(BaseModel):
    preference: Literal["manual","ai_assisted","hybrid","delegated"]
    notes: str = Field(default="", max_length=2000)

class ManualProgress(BaseModel):
    requirement_id: str = Field(min_length=1, max_length=160)
    status: Literal["not_started","in_progress","completed","needs_candidate_input","needs_review","failed","blocked","not_applicable"]
    note: str = Field(default="", max_length=2000)

class SubmissionAuthorisationCreate(BaseModel):
    revision_id: str = Field(min_length=1, max_length=160)
    destination: str = Field(min_length=8, max_length=2048)
    method: Literal["email","browser","ats","external_platform"]
    scope: list[Literal["prepare","fill_selected_fields","upload_selected_documents","send_email","submit_application"]] = Field(min_length=1)
    expires_in_minutes: int = Field(default=30, ge=1, le=1440)
    confirmation: str = Field(min_length=1, max_length=80)

class SubmissionAttemptCreate(BaseModel):
    authorisation_id: str = Field(min_length=1, max_length=160)
    idempotency_key: str = Field(min_length=16, max_length=180)
    result: Literal["accepted","failed","outcome_unknown","requires_candidate_action"]
    external_reference: str = Field(default="", max_length=1000)
    evidence: dict[str, Any] = Field(default_factory=dict)
    note: str = Field(default="", max_length=3000)


class CoverLetterDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_context: str = Field(default="", max_length=12000)
    selected_cv_asset_id: str | None = Field(default=None, max_length=200)
    selected_cv_version_id: str | None = Field(default=None, max_length=200)
    tone: Literal["professional", "confident", "warm", "concise"] = "professional"
    instructions: str = Field(default="", max_length=4000)

class CoverLetterEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=100, max_length=15000)
    candidate_reviewed: bool = False
