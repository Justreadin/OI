# app/models/assessment.py

from pydantic import BaseModel, Field


class AssessmentCreate(BaseModel):
    opportunity_id: str
    dimensions: dict = Field(default_factory=dict)
    evidence_refs: list[dict] = Field(default_factory=list)
    rationale: str = ""