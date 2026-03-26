"""
Executor agent — handles the final execution of approved actions.

This node is the terminal step for actions that have received human approval.
It performs the actual side effects (sending mail, creating events) and then
clears the pending action from the state.
"""

from __future__ import annotations

import logging
from langchain_core.messages import AIMessage

from schemas.state import AgentState
from tools.mail import mail_instance
from tools.calendar import calendar_instance

logger = logging.getLogger(__name__)

# Shared clients for execution
_mail = mail_instance
_calendar = calendar_instance

def executor_agent(state: AgentState) -> dict:
    """
    Execute all approved actions and clear pending state.

    Handles both send_email and create_event in a single run so that meeting
    emails (which produce both a draft reply and a calendar event) are fully
    executed on one approval click.

    Reads: state['pending_action'], state['draft_reply'], state['schedule_request']
    Writes: state['pending_action'], state['messages']
    """
    if not state.get("pending_action"):
        return {"error": "Executor invoked but no pending_action in state."}

    messages = []
    draft = state.get("draft_reply")
    schedule = state.get("schedule_request")

    if draft:
        logger.info(f"[Executor] Executing action: SEND EMAIL to {draft.to}")
        _mail.send_email(to=draft.to, subject=draft.subject, body=draft.body)
        messages.append(
            AIMessage(content=f"**Email Sent Successfully** to {', '.join(draft.to)}.")
        )

    if schedule:
        logger.info(f"[Executor] Executing action: CREATE EVENT: {schedule.title}")
        _calendar.create_reminder(
            title=schedule.title,
            description=schedule.description,
            due_date=schedule.due_date,
        )
        messages.append(
            AIMessage(
                content=f"**Event Created Successfully**: '{schedule.title}' on {schedule.due_date.strftime('%Y-%m-%d')}."
            )
        )

    if not messages:
        logger.warning("[Executor] No draft or schedule found to execute.")
        messages.append(AIMessage(content="Nothing to execute."))

    return {
        "pending_action": None,
        "messages": messages,
        "next_agent": "FINISH",
    }
