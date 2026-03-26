"""
Central configuration for the email assistant.

Change LLM provider, model, and feature flags here.
All other modules import from this file — no hardcoded values elsewhere.
"""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    # LLM configuration
    llm_provider: str = os.getenv("LLM_PROVIDER", "ollama")  # "openai" | "ollama" | "anthropic"
    llm_model: str = os.getenv("LLM_MODEL", "llama3.2:3b")
    llm_temperature: float = 0.1

    # Memory
    chroma_collection: str = "email_assistant_memory"
    chroma_persist_dir: str = os.getenv("CHROMADB_PERSIST_DIR", "./.chroma_db")
    short_term_max_messages: int = 20

    # Human-in-the-loop: which actions require approval before execution
    actions_requiring_approval: tuple[str, ...] = (
        "send_email",
        "create_event",
        "apply_label",
    )

    # Agent behavior
    user_profile_path: str = "./user_profile.json"
    max_supervisor_loops: int = 10  # safety limit to prevent infinite loops
    default_follow_up_days: int = 3

    # Logging
    log_level: str = "INFO"
    langsmith_tracing: bool = False  # set True + LANGSMITH_API_KEY for traces


# Singleton — import this everywhere
settings = Settings()
