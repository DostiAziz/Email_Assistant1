"""
Scheduler agent — checks calendar availability and creates meeting requests.

Directly queries the calendar API for free/busy status. No LLM involved
in scheduling decisions — the calendar is the only source of truth.
"""

from __future__ import annotations

import logging
from datetime import datetime

from langchain_core.messages import AIMessage

from schemas.models import ScheduleRequest
from schemas.state import AgentState
from tools.calendar import calendar_instance

logger = logging.getLogger(__name__)


def scheduler_agent(state: AgentState) -> dict:
    email = state.get("current_email")
    if not email:
        return {"error": "Scheduler invoked but no current_email in state."}

    triage = state.get("triage_result")
    if not triage or not triage.extracted_date or not triage.extracted_time:
        return {"error": "Scheduler requires a date and time extracted by triage."}

    requested_dt = datetime.fromisoformat(f"{triage.extracted_date}T{triage.extracted_time}:00")

    avail = calendar_instance.check_availability(requested_dt, 30, buffer_mins=15)

    if avail["is_free"]:
        due_date = requested_dt
        status = "confirmed"
        internal_note = None
        logger.info(f"[Scheduler] {triage.extracted_time} is free → confirmed")
    else:
        hard_conflicts = [c["title"] for c in avail.get("conflicts", []) if c.get("category") != "soft"]
        internal_note = ", ".join(hard_conflicts) if hard_conflicts else "conflict"
        logger.warning(f"[Scheduler] {triage.extracted_time} is busy ({internal_note}) — finding first free slot")

        day_start = requested_dt.replace(hour=0, minute=0, second=0, microsecond=0)
        alt_slots = calendar_instance.get_available_slots(
            day_start, start_hour=8, end_hour=17, duration_mins=30, buffer_mins=15
        )

        if not alt_slots:
            logger.error("[Scheduler] No alternative slots found")
            return {"error": "No available slots found for the requested day."}

        due_date = alt_slots[0]
        status = "alternative"
        logger.info(f"[Scheduler] Using first available slot: {due_date.strftime('%H:%M')}")

    request = ScheduleRequest(
        thread_id=email.thread_id,
        title=f"Meeting: {email.subject}",
        description=f"Scheduled from email with {email.sender}.",
        due_date=due_date,
        reminder_type="follow_up",
    )

    logger.info(f"[Scheduler] Finalized: {request.due_date} ({status})")

    return {
        "schedule_request": request,
        "pending_action": "create_event",
        "messages": [AIMessage(content=f" {internal_note or 'Meeting scheduled.'}")],
        "schedule_metadata": {
            "status": status,
            "time": request.due_date.strftime("%H:%M"),
            "date": request.due_date.strftime("%Y-%m-%d"),
            "requested_time": triage.extracted_time,
            "internal_note": internal_note,
        },
    }
