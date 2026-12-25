"""The data that moves through Deskhand."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Team = Literal["accounts", "network", "devices", "software", "security", "office"]
Priority = Literal["low", "normal", "high", "urgent"]
PRIORITIES: tuple[Priority, ...] = ("low", "normal", "high", "urgent")

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]


class Status(StrEnum):
    NEW = "new"
    DRAFTING = "drafting"
    READY = "ready"
    APPROVED = "approved"
    MANUAL = "manual"
    FAILED = "failed"


class NewRequest(BaseModel):
    sender: Email
    subject: ShortText
    body: LongText


class Draft(BaseModel):
    """What the agent hands to the person who decides."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(description="The problem in one short sentence.")
    team: Team
    priority: Priority
    reply: str = Field(description="The complete reply to the sender, ready to send.")
    sources: list[str] = Field(description="Ids of the articles the reply is based on.")
    duplicate_of: str | None = Field(description="Id of an earlier ticket about the same incident, or null.")
    handover: bool = Field(description="True if a person has to deal with this rather than just approve it.")
    handover_reason: str | None = Field(description="Why a person has to deal with it, or null.")


class Step(BaseModel):
    """One thing the agent did, kept so that a person can follow its work."""

    kind: Literal["tool", "rejected", "rule"]
    title: str
    detail: str


class Run(BaseModel):
    model: str
    steps: list[Step] = []
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0


class Request(NewRequest):
    id: str
    status: Status
    version: int
    created_at: datetime
    draft: Draft | None = None
    run: Run | None = None
    error: str | None = None
    decision: dict[str, Any] | None = None


class Approval(BaseModel):
    """The draft as the person approved it, with their changes."""

    version: int
    team: Team
    priority: Priority
    reply: LongText


class Rejection(BaseModel):
    version: int
    reason: ShortText


class Article(BaseModel):
    id: str
    title: str
    team: str
    text: str
