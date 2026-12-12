
"""Candidate profile request models."""

from pydantic import BaseModel, Field


class ProfileCreate(BaseModel):
    record_type: str
    title: str = Field(min_length=1, max_length=300)
    record_key: str | None = None
    content: dict = Field(default_factory=dict)


class ProfileDraft(BaseModel):
    content: dict
    title: str | None = Field(default=None, max_length=300)
    expected_draft_version_id: str = Field(
        min_length=1,
        max_length=180,
    )


class PublishRequest(BaseModel):
    change_note: str = Field(default="", max_length=1000)
    expected_draft_version_id: str = Field(
        min_length=1,
        max_length=180,
    )
