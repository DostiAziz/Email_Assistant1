"""
Calendar/task API adapter — mock implementation.

Swap for Google Calendar SDK, Outlook, or any task manager by implementing
the same interface. Agents interact with the protocol, not the concrete class.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Protocol
from uuid import uuid4

logger = logging.getLogger(__name__)


# ── Interface ──────────────────────────────────────────────────────────────────


class CalendarClient(Protocol):
    """Protocol for calendar/task backends."""

    def create_event(
        self, title: str, description: str, start: datetime, duration_minutes: int
    ) -> str: ...

    def create_reminder(
        self, title: str, description: str, due_date: datetime
    ) -> str: ...


# ── Mock Implementation ───────────────────────────────────────────────────────


class MockCalendarClient:
    """In-memory mock calendar for testing the scheduler agent."""

    def __init__(self) -> None:
        self._events: list[dict] = []
        self._reminders: list[dict] = []
        self._seed_sample_data()

    def _seed_sample_data(self):
        """Seed the calendar with some hard and soft conflicts."""
        now = datetime.now()
        tomorrow = now + timedelta(days=1)
        
        # Hard conflict: Board Meeting
        self.create_event(
            title="Board Meeting",
            description="Discuss Q4 results",
            start=tomorrow.replace(hour=10, minute=0, second=0, microsecond=0),
            duration_minutes=60,
            category="hard"
        )
        
        # Soft conflict: Gym
        self.create_event(
            title="Gym",
            description="Leg day",
            start=tomorrow.replace(hour=14, minute=0, second=0, microsecond=0),
            duration_minutes=45,
            category="soft"
        )

        # Soft conflict: Tentative Sync
        self.create_event(
            title="Tentative: Strategy Sync",
            description="Optional sync",
            start=tomorrow.replace(hour=16, minute=0, second=0, microsecond=0),
            duration_minutes=30,
            category="soft"
        )

    def create_event(
        self,
        title: str,
        description: str,
        start: datetime,
        duration_minutes: int = 30,
        category: str = "hard"
    ) -> str:
        event_id = f"evt_{uuid4().hex[:8]}"
        event = {
            "id": event_id,
            "title": title,
            "description": description,
            "start": start,  # Store as datetime
            "duration_minutes": duration_minutes,
            "category": category
        }
        self._events.append(event)
        logger.info(f"[MockCalendar] Event created: {title} at {start} ({category})")
        return event_id

    def check_availability(
        self, 
        start: datetime, 
        duration_mins: int = 30, 
        buffer_mins: int = 15
    ) -> dict:
        """
        Check if a slot is free, considering buffers and soft conflicts.
        Returns: {"is_free": bool, "conflicts": list[dict], "is_soft_conflict": bool}
        """
        end = start + timedelta(minutes=duration_mins)
        # Add buffer to the range we check against
        check_start = start - timedelta(minutes=buffer_mins)
        check_end = end + timedelta(minutes=buffer_mins)
        
        # If the start time is in the past, it's not available for booking
        if start < datetime.now():
            return {
                "is_free": False, 
                "conflicts": [{"title": "PAST TIME", "category": "hard"}], 
                "is_soft_conflict": False
            }
        
        conflicts = []
        is_soft_only = True
        
        for event in self._events:
            e_start = event["start"]
            e_end = e_start + timedelta(minutes=event["duration_minutes"])
            
            # Intersection check
            if max(check_start, e_start) < min(check_end, e_end):
                conflicts.append(event)
                if event.get("category") != "soft":
                    is_soft_only = False
        
        if not conflicts:
            return {"is_free": True, "conflicts": [], "is_soft_conflict": False}
        
        return {
            "is_free": is_soft_only, 
            "conflicts": conflicts, 
            "is_soft_conflict": is_soft_only
        }

    def get_available_slots(
        self, 
        date: datetime, 
        start_hour: int = 8, 
        end_hour: int = 17,
        duration_mins: int = 30,
        buffer_mins: int = 15
    ) -> list[datetime]:
        """Find free slots in a day, only in the future."""
        now = datetime.now()
        logger.info(f"[MockCalendar] Finding slots for {date.date()} (Current time: {now})")
        slots = []
        current = date.replace(hour=start_hour, minute=0, second=0, microsecond=0)
        end_day = date.replace(hour=end_hour, minute=0, second=0, microsecond=0)
        
        while current + timedelta(minutes=duration_mins) <= end_day:
            # Only suggest if it's in the future
            if current > now:
                res = self.check_availability(current, duration_mins, buffer_mins)
                if res["is_free"]:
                    slots.append(current)
            current += timedelta(minutes=30)
            
        return slots

    def create_reminder(
        self, title: str, description: str, due_date: datetime
    ) -> str:
        reminder_id = f"rem_{uuid4().hex[:8]}"
        reminder = {
            "id": reminder_id,
            "title": title,
            "description": description,
            "due_date": due_date.isoformat(),
        }
        self._reminders.append(reminder)
        logger.info(f"[MockCalendar] Reminder created: {title} due {due_date}")
        return reminder_id


# Global instance for shared state across agents
calendar_instance = MockCalendarClient()
