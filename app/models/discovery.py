
"""Discovery-related API request models."""

from pydantic import BaseModel, Field, HttpUrl


class CompanyWatchPayload(BaseModel):
    name: str = Field(min_length=1, max_length=240)
    career_url: HttpUrl
    enabled: bool = True


class EmployerDiscoveryPayload(BaseModel):
    name: str = Field(min_length=2, max_length=240)
    careers_url: HttpUrl
    website: HttpUrl | None = None


class CompanySiteScanPayload(BaseModel):
    name: str = Field(min_length=2, max_length=240)
    website: HttpUrl
