"""
Triage agent — classifies incoming emails by intent and priority.

Uses the classifier tool to determine what the email needs, builds suggested
labels, and recommends which agent should handle it next. This is always the
first agent invoked by the supervisor.
"""

from __future__ import annotations

import logging

from langchain_core.messages import AIMessage

from schemas.models import EmailIntent, TriageResult
from schemas.state import AgentState
from tools.classifier import EmailClassifier

logger = logging.getLogger(__name__)

_classifier: EmailClassifier | None = None


def _get_classifier() -> EmailClassifier:
    global _classifier
    if _classifier is None:
        _classifier = EmailClassifier()
    return _classifier


def triage_agent(state: AgentState) -> dict:
    """
    Classify the current email and produce a TriageResult.

    Reads: state['current_email']
    Writes: state['triage_result'], state['messages']

    Returns:
        Partial state update with triage results.
    """
    classifier = _get_classifier()

    email = state.get("current_email")
    if not email:
        logger.warning("[Triage] No current_email in state!")
        return {
            "error": "Triage agent invoked but no current_email in state.",
            "triage_result": None,
        }

    logger.info(f"[Triage] Starting classification for: {email.subject[:50]}...")
    
    # Classify using the tool
    intent, priority, reasoning, ext_date, ext_time = classifier.classify(email)

    # Determine suggested next routing
    route_to = _determine_route(intent)

    # Build suggested labels
    labels = [intent.value, priority.value]
    if intent.value == "spam":
        labels.append("auto-archive")

    result = TriageResult(
        email_id=email.id,
        intent=intent,
        priority=priority,
        suggested_labels=labels,
        route_to=route_to,
        reasoning=reasoning,
        extracted_date=ext_date,
        extracted_time=ext_time,
    )

    logger.info(
        f"[Triage] {email.id}: intent={intent.value}, priority={priority.value}, "
        f"route_to={route_to}, extracted={ext_date} {ext_time}"
    )

    return {
        "triage_result": result,
        "messages": [
            AIMessage(
                content=(
                    f"Triage complete: {email.subject}\n"
                    f"  Intent: {intent.value}\n"
                    f"  Priority: {priority.value}\n"
                    f"  Labels: {', '.join(labels)}\n"
                    f"  Next: {route_to}"
                )
            )
        ],
    }


def _determine_route(intent: EmailIntent) -> str:
    """Map intent to the suggested next agent."""
    routing_map = {
        EmailIntent.MEETING_REQUEST: "scheduler",
        EmailIntent.ACTION_REQUIRED: "drafter",
        EmailIntent.FOLLOW_UP: "drafter",
        EmailIntent.INFORMATIONAL: "FINISH",
        EmailIntent.SPAM: "FINISH",
    }
    return routing_map.get(intent, "FINISH")
