"""
CLI runner — processes emails through the full agent pipeline.

Demonstrates the complete flow: fetch unread emails, run each through the
supervisor graph, pause for human approval on outgoing actions, and display
structured results.

Usage:
    python main.py              # process all unread emails
    python main.py --verbose    # with debug logging
"""

from __future__ import annotations

import argparse
import logging

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage

load_dotenv()

from graph import build_graph
from schemas.state import AgentState
from tools.mail import MockMailClient

# ── Logging Setup ──────────────────────────────────────────────────────────────


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    # Quiet down noisy libraries
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("chromadb").setLevel(logging.WARNING)


# ── Display Helpers ────────────────────────────────────────────────────────────


def print_separator(char: str = "─", width: int = 60) -> None:
    print(char * width)


def print_email_header(email) -> None:
    print_separator()
    print(f"  From:    {email.sender}")
    print(f"  Subject: {email.subject}")
    print(f"  Time:    {email.timestamp.strftime('%Y-%m-%d %H:%M')}")
    print_separator()


def print_results(state: dict) -> None:
    """Display the final state after processing an email."""
    print("\nProcessing Results:")

    if triage := state.get("triage_result"):
        print(f"  ├─ Intent:   {triage.intent.value}")
        print(f"  ├─ Priority: {triage.priority.value}")
        print(f"  ├─ Labels:   {', '.join(triage.suggested_labels)}")

    if summary := state.get("thread_summary"):
        print(f"  ├─ Summary:  {summary.summary[:80]}...")
        if summary.action_items:
            print(f"  ├─ Actions:  {len(summary.action_items)} item(s)")
            for item in summary.action_items:
                print(f"  │    - {item[:60]}")

    if draft := state.get("draft_reply"):
        print(f"  ├─ Draft to: {', '.join(draft.to)}")
        print(f"  ├─ Subject:  {draft.subject}")
        print(f"  ├─ Body preview:")
        for line in draft.body.split("\n")[:5]:
            print(f"  │    {line}")

    if schedule := state.get("schedule_request"):
        print(f"  ├─ Reminder: {schedule.title}")
        print(f"  └─ Due:      {schedule.due_date.strftime('%Y-%m-%d')}")

    if error := state.get("error"):
        print(f"  └─  Error: {error}")

    iterations = state.get("iteration_count", 0)
    print(f"\n  Supervisor iterations: {iterations}")


def simulate_human_approval(state: dict) -> bool:
    """
    Simulate human-in-the-loop approval.

    In production, this would be a UI prompt, Slack message, or API callback.
    For the CLI demo, we auto-approve with a visual indicator.
    """
    pending = state.get("pending_action")
    if not pending:
        return True

    print(f"\n🔔 Approval required: {pending}")

    if draft := state.get("draft_reply"):
        print(f"   Draft reply to {', '.join(draft.to)}:")
        print(f"   Subject: {draft.subject}")
        print(f"   ---")
        for line in draft.body.split("\n"):
            print(f"   {line}")
        print(f"   ---")

    if schedule := state.get("schedule_request"):
        print(f"   Reminder: {schedule.title}")
        print(f"   Due: {schedule.due_date.strftime('%Y-%m-%d %H:%M')}")

    # Auto-approve for demo (replace with input() for interactive mode)
    print("   uto-approved (demo mode)")
    return True


# ── Main Processing Loop ──────────────────────────────────────────────────────


def process_email(app, email) -> dict:
    """
    Run a single email through the full agent pipeline.

    Args:
        app: Compiled LangGraph application.
        email: EmailMessage to process.

    Returns:
        Final agent state after processing.
    """
    initial_state: AgentState = {
        "messages": [
            HumanMessage(content=f"Process this email: {email.subject}")
        ],
        "current_email": email,
        "triage_result": None,
        "thread_summary": None,
        "draft_reply": None,
        "schedule_request": None,
        "schedule_metadata": None,
        "next_agent": "",
        "human_feedback": None,
        "pending_action": None,
        "error": None,
        "iteration_count": 0,
    }

    config = {"configurable": {"thread_id": email.thread_id}}
    accumulated_state = dict(initial_state)

    def _stream(inputs) -> None:
        for step in app.stream(inputs, config=config):
            for node_name, state_update in step.items():
                # LangGraph emits {"__interrupt__": (...)} when pausing at
                # interrupt_before=["executor"] — skip it, it's not a state dict.
                if not isinstance(state_update, dict):
                    continue
                logging.getLogger(__name__).debug(f"Step: {node_name}")
                for key, value in state_update.items():
                    if value is not None:
                        accumulated_state[key] = value

    # Phase 1: run until the approval interrupt (or FINISH for spam/info)
    _stream(initial_state)

    # Phase 2: if graph paused before executor, handle approval then resume
    graph_state = app.get_state(config)
    if graph_state.next == ("executor",):
        approved = simulate_human_approval(accumulated_state)
        if not approved:
            accumulated_state["error"] = "Human rejected the action."
            return accumulated_state
        # Resume from the interrupt — executor will run now
        _stream(None)

    return accumulated_state


def main() -> None:
    parser = argparse.ArgumentParser(description="Intelligent Email Assistant")
    parser.add_argument("--verbose", "-v", action="store_true", help="Debug logging")
    args = parser.parse_args()

    setup_logging(verbose=args.verbose)

    print("\n Intelligent Email Assistant")
    print("=" * 60)

    # Build the graph
    print("Building agent graph...")
    app = build_graph(with_checkpointer=True)
    print("Graph compiled\n")

    # Fetch unread emails
    mail = MockMailClient()
    unread = mail.fetch_unread()
    print(f"📬 Found {len(unread)} unread email(s)\n")

    if not unread:
        print("No unread emails to process.")
        return

    # Process each email
    for i, email in enumerate(unread, 1):
        print(f"\n{'='*60}")
        print(f"  Processing email {i}/{len(unread)}")
        print_email_header(email)

        final_state = process_email(app, email)
        print_results(final_state)

        print()

    print("=" * 60)
    print("All emails processed.")


if __name__ == "__main__":
    main()
