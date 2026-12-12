
"""Authentication and account-management request models."""
from pydantic import BaseModel, Field


class BootstrapRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=160)


class OnboardingRequest(BaseModel):
    step: str = Field(min_length=1, max_length=60)
    status: str = Field(pattern="^(in_progress|completed)$")


class DeleteAccountRequest(BaseModel):
    confirmation: str = Field(min_length=6, max_length=40)


class RegionPreferencesRequest(BaseModel):
    residence_country: str | None = None
    citizenship_country: str | None = None
    work_authorisation_mode: str | None = None
    authorised_countries: list[str] = Field(default_factory=list, max_length=80)
    preferred_countries: list[str] = Field(default_factory=list, max_length=80)
    relocation_countries: list[str] = Field(default_factory=list, max_length=80)
    relocation_willingness: str | None = None
    sponsorship_required: bool | None = None
    preferred_currency: str | None = None
    timezone: str | None = None
    locale: str | None = None
    language: str | None = None
    date_format: str | None = None
    phone_country_code: str | None = None
    compensation_period: str | None = None
    regional_discovery_enabled: bool | None = None
