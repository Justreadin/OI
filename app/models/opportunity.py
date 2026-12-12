
"""Opportunity-related API request models."""
# app/models/opportunity.py

from pydantic import BaseModel, Field

class OpportunitySharePayload(BaseModel):
    expires_in_days: int = Field(default=90, ge=1, le=365)

class SaveOpportunity(BaseModel):
    notes: str = ""
    disposition: str = "saved"
    track: str = ""