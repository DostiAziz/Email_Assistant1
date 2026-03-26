"""
Drafter agent — composes contextual email replies.

Uses the thread summary for context, long-term memory for user preferences
and contact info, and produces a structured DraftReply that goes through
human approval before sending.
"""

from __future__ import annotations

import json
import logging
import os

from langchain_core.messages import AIMessage, SystemMessage, HumanMessage

from config import settings
from memory.long_term import LongTermMemory, get_memory
from prompts.loader import load_prompt
from schemas.models import DraftReply, TriageResult
from schemas.state import AgentState

logger = logging.getLogger(__name__)

_memory = get_memory()
_llm = None
_user_profile: dict | None = None


def _get_llm():
    global _llm
    if _llm is None:
        provider = settings.llm_provider.lower()
        if provider == "openai":
            from langchain_openai import ChatOpenAI
            _llm = ChatOpenAI(model=settings.llm_model, temperature=0.2)
        else:
            from langchain_ollama import ChatOllama
            _llm = ChatOllama(model=settings.llm_model, temperature=0.2)
    return _llm


def _get_user_profile() -> dict | None:
    global _user_profile
    if _user_profile is None and os.path.exists(settings.user_profile_path):
        try:
            with open(settings.user_profile_path) as f:
                _user_profile = json.load(f)
        except Exception as e:
            logger.warning(f"[Drafter] Could not load user profile: {e}")
    return _user_profile


def drafter_agent(state: AgentState) -> dict:
    """
    Compose a reply to the current email.

    Reads: state['current_email'], state['thread_summary'], state['triage_result']
    Writes: state['draft_reply'], state['pending_action'], state['messages']

    Returns:
        Partial state update with the draft and a pending approval action.
    """
    email = state.get("current_email")
    if not email:
        return {"error": "Drafter invoked but no current_email in state."}

    # ── Drafting Phase (Initial Turn) ─────────────────────────────────────────

    summary = state.get("thread_summary")
    triage = state.get("triage_result")

    # Recall relevant context from long-term memory
    # 1. Global style preferences
    global_prefs = _memory.recall(LongTermMemory.PREFERENCES, "tone format length style", n_results=3)

    # 2. Contact-specific rules learned from previous 'rewrite' interactions.
    # Uses exact metadata filter — semantic search on email addresses is unreliable.
    contact_rules = _memory.get_contact_rules(email.sender)

    # 3. Contact bio/info — exact lookup by email (not semantic search)
    contact_info_doc = _memory.get_contact(email.sender)

    # 4. Org knowledge relevant to this email (meetings, team context, etc.)
    org_query = f"{email.subject} {triage.intent.value if triage else ''}"
    org_knowledge = _memory.recall(LongTermMemory.ORG_KNOWLEDGE, org_query, n_results=2)

    # Combine preferences — deduplicate by ID so global + contact queries
    # don't repeat the same entry when the DB is small.
    seen_ids: set[str] = set()
    preferences = []
    for p in global_prefs + contact_rules:
        if p["id"] not in seen_ids:
            seen_ids.add(p["id"])
            preferences.append(p["content"])

    tone_pref = "\n- ".join(preferences) if preferences else "Professional tone."
    if preferences:
        tone_pref = "- " + tone_pref

    contact_ctx = contact_info_doc["content"] if contact_info_doc else ""
    org_ctx = "\n".join(f"- {k['content']}" for k in org_knowledge) if org_knowledge else ""

    # Extract action items to address
    action_items = summary.action_items if summary else []
    sched_meta = state.get("schedule_metadata")

    draft_body = _compose_draft(
        sender=email.sender,
        action_items=action_items,
        tone_pref=tone_pref,
        contact_ctx=contact_ctx,
        org_ctx=org_ctx,
        user_profile=_get_user_profile(),
        triage_context=triage,
        schedule_info=sched_meta,
    )

    # Build reasoning for the draft
    reasoning = f"Drafted based on {len(action_items)} action items."
    if sched_meta:
        reasoning += f" Included {sched_meta.get('status')} schedule: {sched_meta.get('date')} {sched_meta.get('time')}."

    draft = DraftReply(
        thread_id=email.thread_id,
        to=[email.sender],
        subject=f"Re: {email.subject}",
        body=draft_body,
        tone="professional",
        reasoning=reasoning,
    )

    logger.info(f"[Drafter] Composed reply for {email.sender}")
    logger.info(f"  Reasoning: {reasoning}")
    
    # Debug message with full prompt context for the user to see - keeping it in state messages
    debug_msg = AIMessage(
        content=(
            f"**[DEBUG] Drafter Context**\n"
            f"- Action Items: {len(action_items)}\n"
            f"- Schedule Meta: {'Yes' if sched_meta else 'No'}\n"
            f"- Tone: {tone_pref[:50]}...\n"
            f"- Contact ctx: {'Yes' if contact_ctx else 'No'}\n"
            f"- Org knowledge: {len(org_knowledge)} item(s)\n"
        )
    )

    return {
        "draft_reply": draft,
        "pending_action": "send_email",
        "messages": [
            AIMessage(
                content=(
                    f"Draft reply composed:\n"
                    f"  To: {', '.join(draft.to)}\n"
                    f"  Subject: {draft.subject}\n"
                    f"  ---\n{draft.body}\n---\n"
                    f"  [Awaiting human approval]"
                )
            ),
            debug_msg
        ],
    }


def _compose_draft(
    sender: str,
    action_items: list[str],
    tone_pref: str,
    contact_ctx: str,
    org_ctx: str = "",
    user_profile: dict[str, str] | None = None,
    triage_context: TriageResult | None = None,
    schedule_info: dict | None = None,
) -> str:
    """
    Build a draft reply body from context using an LLM.
    """
    llm = _get_llm()
    _p = load_prompt("drafter")

    user_name = user_profile.get("name", "User") if user_profile else "User"
    user_title = user_profile.get("title", "") if user_profile else ""
    user_company = user_profile.get("company", "") if user_profile else ""

    sys_prompt = _p["mission"].format(sender=sender)

    if schedule_info:
        key = "scheduling_confirmed" if schedule_info.get("status") == "confirmed" else "scheduling_alternative"
        sys_prompt += _p[key].format(date=schedule_info.get("date"), time=schedule_info.get("time"))

    if triage_context:
        sys_prompt += _p["triage_context"].format(
            intent=triage_context.intent.value,
            priority=triage_context.priority.value,
            rationale=triage_context.reasoning,
        )

    sys_prompt += _p["recipient_and_prefs"].format(
        sender=sender,
        contact_ctx=contact_ctx or "None",
        tone_pref=tone_pref,
        name=user_name,
        title=user_title,
        company=user_company,
    )
    if org_ctx:
        sys_prompt += _p["org_context"].format(org_ctx=org_ctx)
    sys_prompt += _p["format_rules"]
    
    actions_str = "\n".join(f"- {ai}" for ai in action_items) if action_items else "Acknowledge the email politely."

    sched_str = ""
    if schedule_info:
        if schedule_info.get("status") == "confirmed":
            sched_str = _p["scheduling_action_confirmed"].format(
                date=schedule_info.get("date"),
                time=schedule_info.get("time"),
            )
        else:
            sched_str = _p["scheduling_action_alternative"].format(
                requested_time=schedule_info.get("requested_time") or "the time they requested",
                reason=schedule_info.get("internal_note") or "a conflict",
                date=schedule_info.get("date"),
                time=schedule_info.get("time"),
            )

    signature = f"Thanks,\n {user_name}\n{user_title}" if user_title else f"Thanks, \n{user_name}"

    user_prompt = (
        _p["user_instructions"].format(user_name=user_name, sender=sender, actions=actions_str)
        + sched_str
        + _p["signature"].format(signature=signature)
    )
    
    logger.info("--- DRAFTER LLM PROMPT (SYSTEM) ---\n" + sys_prompt)
    logger.info("--- DRAFTER LLM PROMPT (USER) ---\n" + user_prompt)
    
    response = llm.invoke([
        SystemMessage(content=sys_prompt),
        HumanMessage(content=user_prompt)
    ])
    
    return response.content.strip()
