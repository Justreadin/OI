"""Independent work-item contracts for Vardinal.

A work item can exist independently of an application and may be
associated with an application later.
"""

from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


WorkItemKind = Literal[
    "opportunity_inspection",
    "application_form_inspection",
    "screening_question",
    "correspondence",
    "application_preparation",
]


class WorkItemCreate(BaseModel):
    kind: WorkItemKind

    title: str = Field(default="", max_length=300)

    source_url: HttpUrl | None = None

    input_text: str = Field(default="", max_length=30000)

    context: dict = Field(default_factory=dict)


class WorkItemAssociation(BaseModel):
    application_id: str = Field(min_length=1, max_length=128)