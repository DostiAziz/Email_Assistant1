"""
Domain models for the email assistant.

These Pydantic models define the structured I/O contract between agents and tools.
Every piece of data flowing through the system is schema-validated — no loose dicts.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


# ── Enums ──────────────────────────────────────────────────────────────────────


class EmailIntent(str, Enum):
    """What the sender wants from the recipient."""

    ACTION_REQUIRED = "action_required"
    MEETING_REQUEST = "meeting_request"
    INFORMATIONAL = "informational"
    FOLLOW_UP = "follow_up"
    SPAM = "spam"


class Priority(str, Enum):
    """Urgency level assigned by the triage agent."""

    P0_CRITICAL = "P0"
    P1_HIGH = "P1"
    P2_MEDIUM = "P2"
    P3_LOW = "P3"


# ── Email ──────────────────────────────────────────────────────────────────────


class EmailMessage(BaseModel):
    """A single email message."""

    id: str
    thread_id: str
    sender: str
    recipients: list[str] = Field(default_factory=list)
    subject: str
    body: str
    timestamp: datetime = Field(default_factory=datetime.now)
    labels: list[str] = Field(default_factory=list)
    is_read: bool = False


class EmailThread(BaseModel):
    """A conversation thread containing one or more messages."""

    thread_id: str
    subject: str
    messages: list[EmailMessage] = Field(default_factory=list)
    participants: list[str] = Field(default_factory=list)


# ── Agent Outputs ──────────────────────────────────────────────────────────────


class TriageResult(BaseModel):
    """Output of the triage agent — classification + routing decision."""

    email_id: str
    intent: EmailIntent
    priority: Priority
    suggested_labels: list[str] = Field(default_factory=list)
    route_to: str = Field(
        description="Triage suggestion for next agent — supervisor may override based on full state"
    )
    reasoning: str = Field(description="Brief explanation of the triage decision")
    extracted_date: str | None = Field(default=None, description="ISO date string if found (e.g. '2026-03-27')")
    extracted_time: str | None = Field(default=None, description="Time string if found (e.g. '10:00' or '16:00')")


class ThreadSummary(BaseModel):
    """Output of the summarizer agent — condensed thread overview."""

    thread_id: str
    summary: str
    key_decisions: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)
    participants_summary: dict[str, str] = Field(
        default_factory=dict,
        description="Map of participant -> their role/stance in the thread",
    )


class DraftReply(BaseModel):
    """Output of the drafter agent — a proposed email response."""

    thread_id: str
    to: list[str]
    subject: str
    body: str
    tone: str = "professional"
    reasoning: str = Field(description="Why this reply was composed this way")


class ScheduleRequest(BaseModel):
    """Output of the scheduler agent — a follow-up or reminder to create."""

    thread_id: str
    title: str
    description: str
    due_date: datetime
    reminder_type: Literal["follow_up", "deadline", "check_in"] = "follow_up"


