"""
LangGraph wiring — assembles the full agent graph.

This is the central module that connects the supervisor, worker agents,
conditional edges, and human-in-the-loop interrupts into a single
compiled LangGraph application.

Architecture:
    START -> supervisor -> [conditional edge] -> worker -> supervisor -> ... -> END

The supervisor re-evaluates after every worker returns. Conditional edges
read state['next_agent'] to dispatch to the right worker. The graph loops
until the supervisor emits 'FINISH'.
"""

from __future__ import annotations

import logging

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from agents.drafter import drafter_agent
from agents.scheduler import scheduler_agent
from agents.summarizer import summarizer_agent
from agents.supervisor import supervisor_agent
from agents.triage import triage_agent
from agents.rewrite import rewrite_agent
from agents.executor import executor_agent
from schemas.state import AgentState

logger = logging.getLogger(__name__)


def _route_from_supervisor(state: AgentState) -> str:
    """
    Conditional edge function: reads the supervisor's routing decision.

    This is called after the supervisor node runs. It returns the name of
    the next node to execute, or END if the supervisor said 'FINISH'.
    """
    next_agent = state.get("next_agent", "FINISH")

    if next_agent == "FINISH":
        return END

    # Validate the routing decision
    valid_agents = {"triage", "summarizer", "drafter", "scheduler", "rewrite", "executor"}
    if next_agent not in valid_agents:
        logger.warning(f"Unknown agent '{next_agent}' — defaulting to FINISH")
        return END

    return next_agent


def build_graph(with_checkpointer: bool = True) -> StateGraph:
    """
    Build and compile the full agent graph.

    Args:
        with_checkpointer: If True, attaches a MemorySaver checkpointer
            for state persistence (required for HITL interrupts).

    Returns:
        Compiled LangGraph application ready to invoke.

    Graph structure:
        ┌─────────────┐
        │   START      │
        └──────┬───────┘
               ▼
        ┌─────────────┐     ┌──────────┐
        │  supervisor  │────▶│  triage  │──┐
        │  (router)    │     └──────────┘  │
        │              │     ┌──────────┐  │
        │              │────▶│summarizer│──┤
        │              │     └──────────┘  │
        │              │     ┌──────────┐  │
        │              │────▶│ drafter  │──┤  (all loop back)
        │              │     └──────────┘  │
        │              │     ┌──────────┐  │
        │              │────▶│scheduler │──┘
        │              │     └──────────┘
        │              │────▶ END (FINISH)
        └─────────────┘
    """
    graph = StateGraph(AgentState)

    # ── Register nodes ─────────────────────────────────────────────────────
    graph.add_node("supervisor", supervisor_agent)
    graph.add_node("triage", triage_agent)
    graph.add_node("summarizer", summarizer_agent)
    graph.add_node("drafter", drafter_agent)
    graph.add_node("scheduler", scheduler_agent)
    graph.add_node("rewrite", rewrite_agent)
    graph.add_node("executor", executor_agent)

    # ── Entry point ────────────────────────────────────────────────────────
    graph.set_entry_point("supervisor")

    # ── Conditional edges from supervisor ──────────────────────────────────
    # After the supervisor runs, dispatch to the worker it chose (or END)
    graph.add_conditional_edges(
        "supervisor",
        _route_from_supervisor,
        {
            "triage": "triage",
            "summarizer": "summarizer",
            "drafter": "drafter",
            "scheduler": "scheduler",
            "rewrite": "rewrite",
            "executor": "executor",
            END: END,
        },
    )

    # ── Worker -> Supervisor loop ──────────────────────────────────────────
    # Every worker feeds back to the supervisor for re-evaluation
    for agent_name in ("triage", "summarizer", "drafter", "scheduler", "rewrite"):
        graph.add_edge(agent_name, "supervisor")

    # ── Executor is Terminal ──────────────────────────────────────────────
    # After the executor runs, we go straight to END
    graph.add_edge("executor", END)

    # ── Compile ────────────────────────────────────────────────────────────
    compile_kwargs = {}
    if with_checkpointer:
        from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

        # Suppress unregistered type warnings from msgpack
        allowed = (
            ("schemas.models", "EmailMessage"),
            ("schemas.models", "EmailIntent"),
            ("schemas.models", "Priority"),
            ("schemas.models", "TriageResult"),
            ("schemas.models", "ThreadSummary"),
            ("schemas.models", "DraftReply"),
            ("schemas.models", "ScheduleRequest"),
        )
        serializer = JsonPlusSerializer(allowed_msgpack_modules=allowed)
        compile_kwargs["checkpointer"] = MemorySaver(serde=serializer)
        # Pause the graph before executor so the human can approve/reject/revise
        # before any side-effects (send email, create calendar event) occur.
        compile_kwargs["interrupt_before"] = ["executor"]

    app = graph.compile(**compile_kwargs)

    logger.info("[Graph] Compiled successfully with %d nodes", len(graph.nodes))
    return app
