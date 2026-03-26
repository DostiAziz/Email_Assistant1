"""
Mail API adapter — mock implementation for local development.

Swap this for a real Gmail SDK / IMAP client by implementing the same interface.
Agents depend on the interface, not the implementation (dependency inversion).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Protocol

from schemas.models import EmailMessage, EmailThread

logger = logging.getLogger(__name__)


# ── Interface (implement this for real backends) ───────────────────────────────


class MailClient(Protocol):
    """Protocol that any mail backend must satisfy."""

    def fetch_unread(self) -> list[EmailMessage]: ...
    def fetch_thread(self, thread_id: str) -> EmailThread: ...
    def send_email(self, to: list[str], subject: str, body: str) -> bool: ...
    def apply_label(self, email_id: str, label: str) -> bool: ...
    def mark_read(self, email_id: str) -> bool: ...


# ── Mock Implementation ───────────────────────────────────────────────────────


class MockMailClient:
    """
    In-memory mock mail client with sample data.

    Useful for testing the full agent pipeline without needing credentials.
    Replace with GmailClient or IMAPClient for production use.
    """

    def __init__(self) -> None:
        self._emails: dict[str, EmailMessage] = {}
        self._threads: dict[str, EmailThread] = {}
        self._sent: list[dict] = []
        self._seed_sample_data()

    def fetch_unread(self) -> list[EmailMessage]:
        """Return all unread emails."""
        return [e for e in self._emails.values() if not e.is_read]

    def fetch_thread(self, thread_id: str) -> EmailThread:
        """Return the full thread for a given thread ID."""
        if thread_id in self._threads:
            return self._threads[thread_id]
        # Fallback: build thread from individual emails
        msgs = [e for e in self._emails.values() if e.thread_id == thread_id]
        return EmailThread(
            thread_id=thread_id,
            subject=msgs[0].subject if msgs else "Unknown",
            messages=msgs,
            participants=list({e.sender for e in msgs}),
        )

    def send_email(self, to: list[str], subject: str, body: str) -> bool:
        """Send an email (mock: just logs and stores it)."""
        self._sent.append({"to": to, "subject": subject, "body": body})
        logger.info(f"[MockMail] Sent to {to}: {subject}")
        return True

    def apply_label(self, email_id: str, label: str) -> bool:
        """Apply a label to an email."""
        if email_id in self._emails:
            self._emails[email_id].labels.append(label)
            logger.info(f"[MockMail] Label '{label}' applied to {email_id}")
            return True
        return False

    def mark_read(self, email_id: str) -> bool:
        """Mark an email as read."""
        if email_id in self._emails:
            self._emails[email_id].is_read = True
            return True
        return False

    def simulate_email(self) -> EmailMessage:
        """Simulate a new incoming email."""
        import random
        
        senders = [
            "ceo@startup.io", "hr@company.com", "dev-ops@cloud.net", 
            "support@service.com", "friend@gmail.com"
        ]
        subjects = [
            "Urgent: Budget Approval", "Upcoming Team Building", 
            "Server Downtime Alert", "Customer Complaint #1234",
            "Coffee tomorrow?"
        ]
        bodies = [
            "Hi, can you review the budget for next quarter? We need it by EOD.",
            "Hey everyone! We're planning a team outing next Friday. Please vote on the location.",
            "Our main production server is experiencing high latency. Please investigate immediately.",
            "I'm very disappointed with the recent service. I'd like a refund.",
            "Hi! Long time no see. Want to grab coffee tomorrow morning?"
        ]
        
        idx = random.randint(0, len(senders) - 1)
        email_id = f"sim_{len(self._emails) + 1}"
        thread_id = f"thread_{email_id}"
        
        new_email = EmailMessage(
            id=email_id,
            thread_id=thread_id,
            sender=senders[idx],
            recipients=["you@company.com"],
            subject=subjects[idx],
            body=bodies[idx],
            timestamp=datetime.now(),
        )
        
        self._emails[email_id] = new_email
        self._threads[thread_id] = EmailThread(
            thread_id=thread_id,
            subject=new_email.subject,
            messages=[new_email],
            participants=[new_email.sender] + new_email.recipients,
        )
        
        logger.info(f"[MockMail] Simulated new email: {new_email.subject} from {new_email.sender}")
        return new_email

    def simulate_custom_email(self, subject: str, body: str, sender: str = "custom@example.com") -> EmailMessage:
        """Simulate a custom incoming email."""
        email_id = f"custom_{len(self._emails) + 1}"
        thread_id = f"thread_{email_id}"
        
        new_email = EmailMessage(
            id=email_id,
            thread_id=thread_id,
            sender=sender,
            recipients=["you@company.com"],
            subject=subject,
            body=body,
            timestamp=datetime.now(),
        )
        
        self._emails[email_id] = new_email
        self._threads[thread_id] = EmailThread(
            thread_id=thread_id,
            subject=new_email.subject,
            messages=[new_email],
            participants=[new_email.sender] + new_email.recipients,
        )
        
        logger.info(f"[MockMail] Simulated custom email: {subject}")
        return new_email

    def _seed_sample_data(self) -> None:
        """Populate with realistic sample emails for testing."""
        now = datetime.now()

        samples = [
            EmailMessage(
                id="email_001",
                thread_id="thread_001",
                sender="cto@company.com",
                recipients=["you@company.com"],
                subject="Q4 Architecture Review — Action Needed",
                body=(
                    "Hi,\n\nWe need to finalize the microservices migration plan "
                    "before the board meeting next Thursday. Can you prepare a "
                    "one-pager with the cost/benefit analysis and present it at "
                    "Wednesday's standup?\n\nAlso, please loop in the DevOps team "
                    "on the Kubernetes rollout timeline.\n\nThanks,\nCTO"
                ),
                timestamp=now - timedelta(hours=2),
            ),
            EmailMessage(
                id="email_002",
                thread_id="thread_002",
                sender="newsletter@techdigest.io",
                recipients=["you@company.com"],
                subject="This Week in AI: New LLM Benchmarks Released",
                body=(
                    "Top stories this week:\n"
                    "1. GPT-5 rumors intensify\n"
                    "2. Open-source models close the gap\n"
                    "3. EU AI Act enforcement begins\n\n"
                    "Read more at techdigest.io"
                ),
                timestamp=now - timedelta(hours=5),
            ),
            EmailMessage(
                id="email_003",
                thread_id="thread_003",
                sender="pm@company.com",
                recipients=["you@company.com", "designer@company.com"],
                subject="Re: Dashboard redesign — feedback round 2",
                body=(
                    "Thanks for the updated mockups. I have a few concerns:\n\n"
                    "1. The navigation feels cluttered on mobile\n"
                    "2. Can we add a dark mode toggle?\n"
                    "3. The loading states need skeleton screens\n\n"
                    "Let's sync tomorrow to walk through these. What time works?"
                ),
                timestamp=now - timedelta(hours=1),
            ),
        ]

        for email in samples:
            self._emails[email.id] = email
            if email.thread_id not in self._threads:
                self._threads[email.thread_id] = EmailThread(
                    thread_id=email.thread_id,
                    subject=email.subject,
                    messages=[email],
                    participants=[email.sender] + email.recipients,
                )
            else:
                self._threads[email.thread_id].messages.append(email)

# Global instance for shared state across agents
mail_instance = MockMailClient()
