# app/models/application.py

from typing import Literal
from pydantic import BaseModel, Field


class ApplicationCreate(BaseModel):
    opportunity_id: str
    title: str = ""
    employer: str = ""
    recipient: str = ""
    content: dict = Field(default_factory=dict)


class ApprovalRequest(BaseModel):
    confirmation: str


class ApplicationOutcomeCreate(BaseModel):
    outcome: str = Field(
        pattern=r"^(awaiting_response|acknowledged|screening|assessment|interview|offer|rejected|withdrawn|closed)$"
    )
    observed_at: str = Field(min_length=10, max_length=64)
    source_type: str = Field(
        default="candidate_reported",
        pattern=r"^(candidate_reported|candidate_supplied_evidence)$",
    )
    evidence_reference: str = Field(default="", max_length=1500)
    notes: str = Field(default="", max_length=3000)


class EmailDraftPayload(BaseModel):
    to: str = Field(
        min_length=3,
        max_length=320,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=30000)

class RevisionPayload(BaseModel):
    content: dict = Field(default_factory=dict)

class StageTransition(BaseModel):
    target_stage: Literal["review", "evidence", "draft", "approval", "ready"]
    acknowledge_warnings: bool = False
    note: str = Field(default="", max_length=2000)


class SubmissionAttempt(BaseModel):
    channel: Literal["email", "browser", "manual"]
    external_reference: str = Field(default="", max_length=1000)
    evidence_note: str = Field(default="", max_length=3000)
    confirmation: str


class SubmissionEvent(BaseModel):
    new_status: Literal[
        "submitted",
        "submission_pending_verification",
        "failed",
        "withdrawn",
    ]
    evidence_reference: str = Field(default="", max_length=1500)
    note: str = Field(default="", max_length=3000)