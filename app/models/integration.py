# app/models/integration.py

from pydantic import BaseModel, Field, HttpUrl


class GmailSendRequest(BaseModel):
    application_id: str
    to: str
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=30000)
    idempotency_key: str = Field(min_length=16, max_length=180)
    confirmation: str


class BrowserInspectRequest(BaseModel):
    application_id: str | None = None
    url: HttpUrl


class BrowserFillRequest(BaseModel):
    workflow_id: str
    url: HttpUrl
    fields: list[dict] = Field(default_factory=list)


class BrowserState(BaseModel):
    url: HttpUrl