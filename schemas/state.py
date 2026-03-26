"""
Shared agent state — the single source of truth flowing through the LangGraph.

Every node reads from and writes to this TypedDict. LangGraph merges partial
updates automatically, so agents only return the keys they modify.
"""

from __future__ import annotations

from typing import Annotated

from langchain_core.messages import BaseMessage
from langgraph.graph import add_messages
from typing_extensions import TypedDict

from schemas.models import (
    DraftReply,
    EmailMessage,
    ScheduleRequest,
    ThreadSummary,
    TriageResult,
)


class AgentState(TypedDict):
    """
    The shared state passed through every node in the graph.

    Agents return partial dicts — LangGraph merges them into the full state.
    The `messages` field uses `add_messages` reducer to accumulate conversation history.
    """
    messages: Annotated[list[BaseMessage], add_messages]
    current_email: EmailMessage | None
    triage_result: TriageResult | None
    thread_summary: ThreadSummary | None
    draft_reply: DraftReply | None
    schedule_request: ScheduleRequest | None
    schedule_metadata: dict | None
    next_agent: str
    human_feedback: str | None
    pending_action: str | None  # describes what's waiting for approval
    error: str | None  # populated if any agent encounters an error
    iteration_count: int  # tracks supervisor loops (safety limit)
