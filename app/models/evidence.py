# app/models/evidence.py

from pydantic import BaseModel, Field


class AttachEvidence(BaseModel):
    asset_id: str = Field(min_length=1, max_length=180)
    version_id: str = Field(min_length=1, max_length=180)