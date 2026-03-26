"""
Supervisor orchestrator — the routing brain of the system.

This agent doesn't do work itself. It inspects the current state and decides
which worker agent should run next (or whether to finish). Uses structured
output to force a clean routing decision.
"""

from __future__ import annotations

import logging

from config import settings
from schemas.models import EmailIntent
from schemas.state import AgentState

logger = logging.getLogger(__name__)


def build_state_summary(state: AgentState) -> str:
    """Build a concise text summary of the current state for logging."""
    parts = []

    if state.get("current_email"):
        email = state["current_email"]
        parts.append(
            f"Current email: from={email.sender}, subject='{email.subject}'"
        )

    if state.get("triage_result"):
        tr = state["triage_result"]
        parts.append(
            f"Triage: intent={tr.intent.value}, priority={tr.priority.value}, "
            f"route_suggestion='{tr.route_to}'"
        )

    if state.get("thread_summary"):
        parts.append("Thread summary: DONE")

    if state.get("draft_reply"):
        parts.append("Draft reply: DONE")

    if state.get("schedule_request"):
        parts.append("Schedule request: DONE")

    iteration = state.get("iteration_count", 0)
    parts.append(f"Iteration: {iteration}/{settings.max_supervisor_loops}")

    return "\n".join(parts) if parts else "No state yet — start with triage."


def supervisor_agent(state: AgentState) -> dict:
    """
    Decide the next agent to invoke using explicit early returns for safety.
    """
    iteration = state.get("iteration_count", 0) + 1
    
    # 1. Safety: limit loops
    if iteration > settings.max_supervisor_loops:
        logger.warning("Max loops reached")
        return {"next_agent": "FINISH", "iteration_count": iteration}

    triage = state.get("triage_result")
    
    # 2. Always triage first
    if not triage:
        return _route(iteration, state, "triage", "No triage result yet.")

    # 3. Informational/Spam = FINISH
    if triage.intent in (EmailIntent.SPAM, EmailIntent.INFORMATIONAL):
        return _route(iteration, state, "FINISH", f"Email is {triage.intent.value}.")

    # 4. Summarize if needed
    if not state.get("thread_summary"):
        return _route(iteration, state, "summarizer", "Need context.")

    # 5. Handle human feedback — rewrite the draft before re-presenting for approval
    if state.get("human_feedback"):
        return _route(iteration, state, "rewrite", "Human provided feedback.")

    # 6. Scheduling priority (runs before drafting so meeting emails schedule first)
    if _needs_scheduling(state):
        return _route(iteration, state, "scheduler", "Scheduling needed.")

    # 7. Drafting
    if not state.get("draft_reply") and triage.intent in (EmailIntent.ACTION_REQUIRED, EmailIntent.FOLLOW_UP, EmailIntent.MEETING_REQUEST):
        return _route(iteration, state, "drafter", "Composing draft.")

    # 8. All work ready — route to executor.
    # The graph is compiled with interrupt_before=["executor"], so LangGraph
    # will pause here and wait for human approval before executor runs.
    if state.get("pending_action"):
        return _route(iteration, state, "executor", "Work ready, awaiting human approval.")

    # 9. Fallback: FINISH
    return _route(iteration, state, "FINISH", "All work complete.")

def _route(iteration: int, state: AgentState, agent: str, reasoning: str) -> dict:
    """Consolidated routing logic with logging."""
    summary = build_state_summary(state).replace("\n", " | ")
    logger.info(f"[Supervisor] Iter {iteration}: -> {agent} | {reasoning} | State: {summary}")
    return {
        "next_agent": agent,
        "iteration_count": iteration
    }


def _needs_scheduling(state: AgentState) -> bool:
    """Helper to determine if the scheduler agent should run."""
    if state.get("schedule_request"):
        return False

    tr = state.get("triage_result")
    if not tr:
        return False

    # Explicit scheduling intent from classifier
    if tr.intent == EmailIntent.MEETING_REQUEST:
        return True

    # Fallback: classifier extracted a concrete date+time even without meeting_request intent
    if tr.extracted_date and tr.extracted_time:
        return True

    return False
