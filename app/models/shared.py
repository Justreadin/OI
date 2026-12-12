"""Shared request models used across Vardinal domains."""

from pydantic import BaseModel, Field


class RecordPayload(BaseModel):
    data: dict = Field(default_factory=dict)


class UpdatePayload(BaseModel):
    changes: dict = Field(default_factory=dict)