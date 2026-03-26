"""
Prompt loader — reads YAML prompt files and caches them in memory.

Usage:
    from prompts.loader import load_prompt
    p = load_prompt("scheduler")
    text = p["system"].format(now="Thursday 2026-03-26 20:00")
"""

from __future__ import annotations

import yaml
from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent
_cache: dict[str, dict] = {}


def load_prompt(name: str) -> dict:
    """Return the parsed YAML dict for the given prompt file, cached after first load."""
    if name not in _cache:
        path = _PROMPTS_DIR / f"{name}.yaml"
        with open(path) as f:
            _cache[name] = yaml.safe_load(f)
    return _cache[name]
