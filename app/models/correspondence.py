"""Shared correspondence contracts."""
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
class CorrespondenceCreate(BaseModel):
    model_config=ConfigDict(extra="forbid")
    kind: Literal["application_email","recruiter_reply","follow_up","general_career_email"] = "general_career_email"
    to: str = Field(default="",max_length=320)
    cc: list[str] = Field(default_factory=list,max_length=20)
    subject: str = Field(default="",max_length=300)
    body: str = Field(default="",max_length=30000)
    application_id: str | None = Field(default=None,max_length=160)
    thread_id: str | None = Field(default=None,max_length=300)
    source: Literal["candidate_composed","gmail_import","candidate_supplied"] = "candidate_composed"
class CorrespondenceUpdate(BaseModel):
    subject: str | None = Field(default=None,max_length=300)
    body: str | None = Field(default=None,max_length=30000)
    status: Literal["draft","ready_for_review","sent","received","archived"] | None = None


class CorrespondenceSendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: str = Field(min_length=1, max_length=80)
    idempotency_key: str = Field(min_length=16, max_length=180, pattern=r"^[A-Za-z0-9._:-]+$")
