"""
Summarizer agent — condenses email threads into structured summaries.

Extracts key decisions, action items, and participant roles from multi-message
threads. The output feeds into the drafter agent for context-aware replies.
"""

from __future__ import annotations

import logging
import re

from langchain_core.messages import AIMessage

from schemas.models import ThreadSummary
from schemas.state import AgentState
from tools.mail import mail_instance

logger = logging.getLogger(__name__)

# Shared mail client — in production, inject via dependency
_mail_client = mail_instance


def summarizer_agent(state: AgentState) -> dict:
    """
    Summarize the current email's thread.

    Reads: state['current_email']
    Writes: state['thread_summary'], state['messages']

    For production, replace the rule-based logic with an LLM call:
        llm.with_structured_output(ThreadSummary).invoke([...])

    Returns:
        Partial state update with the thread summary.
    """
    email = state.get("current_email")
    if not email:
        return {"error": "Summarizer invoked but no current_email in state."}

    # Fetch the full thread
    try:
        thread = _mail_client.fetch_thread(email.thread_id)
    except Exception as e:
        logger.error(f"[Summarizer] Failed to fetch thread {email.thread_id}: {e}")
        return {"error": f"Summarizer could not fetch thread: {e}"}

    participants = list({msg.sender for msg in thread.messages})

    # Full thread text — used for action item extraction across all messages
    all_text = "\n---\n".join(
        f"From: {msg.sender}\n{msg.body}" for msg in thread.messages
    )

    summary_text = (
        f"Thread '{thread.subject}' with {len(thread.messages)} message(s) "
        f"from {', '.join(participants)}. "
        f"Latest message from {email.sender}."
    )

    # Scan the full thread for action items, not just the latest message
    action_items = _extract_action_items(all_text)

    # Label the current email's sender as "sender", everyone else as "recipient"
    participants_summary = {
        p: "sender" if p == email.sender else "recipient"
        for p in participants
    }

    result = ThreadSummary(
        thread_id=thread.thread_id,
        summary=summary_text,
        key_decisions=[],
        action_items=action_items,
        participants_summary=participants_summary,
    )

    logger.info(f"[Summarizer] Thread {thread.thread_id}: summarized {len(thread.messages)} messages")
    if action_items:
        logger.info(f"  Action items found: {len(action_items)}")

    return {
        "thread_summary": result,
        "messages": [
            AIMessage(
                content=(
                    f"Thread summary: {summary_text}\n"
                    f"Action items: {', '.join(action_items) if action_items else 'None'}"
                )
            )
        ],
    }


def _extract_action_items(text: str) -> list[str]:
    """
    Extract action items from email body using simple heuristics.

    Replace with LLM extraction for production quality.
    """
    items = []
    action_verbs = ["prepare", "review", "submit", "send", "schedule", "update", "loop in"]

    for line in text.split("\n"):
        line_lower = line.strip().lower()
        if any(verb in line_lower for verb in action_verbs):
            # Strip leading bullet/number markers: "- ", "1. ", "2) " etc.
            cleaned = re.sub(r"^[\s\-\d\.\)]+", "", line.strip())
            if cleaned:
                items.append(cleaned)

    return items
