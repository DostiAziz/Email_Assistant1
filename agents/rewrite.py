"""
Rewrite agent — refines drafts based on human feedback and updates long-term memory.

This node is invoked when state['human_feedback'] is present. It:
1. Extracts generalized rules from the feedback.
2. Persists these rules in ChromaDB, keyed by the recipient's email for future recall.
3. Generates a new draft incorporating the feedback, original email, and previous draft.
"""

from __future__ import annotations

import json
import logging
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from config import settings
from memory.long_term import LongTermMemory, get_memory
from prompts.loader import load_prompt
from schemas.models import DraftReply
from schemas.state import AgentState

logger = logging.getLogger(__name__)

_memory = get_memory()
_llm = None
_llm_json = None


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


def _get_json_llm():
    global _llm_json
    if _llm_json is None:
        provider = settings.llm_provider.lower()
        if provider == "openai":
            from langchain_openai import ChatOpenAI
            _llm_json = ChatOpenAI(
                model=settings.llm_model,
                temperature=0,
                model_kwargs={"response_format": {"type": "json_object"}},
            )
        else:
            from langchain_ollama import ChatOllama
            _llm_json = ChatOllama(model=settings.llm_model, temperature=0.0, format="json")
    return _llm_json

def rewrite_agent(state: AgentState) -> dict:
    feedback = state.get("human_feedback")
    current_draft = state.get("draft_reply")
    email = state.get("current_email")
    
    if not feedback or not email:
        return {"error": "Rewrite agent invoked without feedback or email context."}

    logger.info(f"[Rewrite] Refining draft for {email.sender} based on feedback: '{feedback}'")

    _p = load_prompt("rewrite")

    # ── 1. Learning Phase: Extract & Store Rule ────────────────────────────────
    # Fetch prior rules BEFORE storing the new one so the refinement prompt
    # doesn't list the same rule twice (once in prior_rules, once in feedback).
    prior_rules = _memory.get_contact_rules(email.sender)

    llm_json = _get_json_llm()
    learn_sys_msg = SystemMessage(content=_p["learn_system"])
    learn_user_msg = HumanMessage(content=f"Contact: {email.sender}\nFeedback: {feedback}")

    try:
        response = llm_json.invoke([learn_sys_msg, learn_user_msg])
        rule_data = json.loads(response.content)
        r_key = rule_data.get("rule_key", "refinement")
        r_content = rule_data.get("rule_content", feedback)

        # Store as contact-specific preference
        _memory.store(
            category=LongTermMemory.PREFERENCES,
            key=f"contact_{email.sender}_{r_key}",
            content=f"When emailing {email.sender}: {r_content}",
            metadata={"contact": email.sender, "type": "contact_rule"}
        )
        logger.info(f"[Rewrite] Learned contact-specific rule: {r_content}")
    except Exception as e:
        logger.error(f"[Rewrite] Failed to learn from feedback: {e}")

    # ── 2. Refinement Phase: Generate New Draft ────────────────────────────────
    llm = _get_llm()
    prior_rules_str = (
        "\n".join(f"- {r['content']}" for r in prior_rules)
        if prior_rules else "None"
    )

    refine_sys_msg = SystemMessage(
        content=_p["refine_system"].format(sender=email.sender, subject=email.subject)
    )
    refine_user_msg = HumanMessage(
        content=_p["refine_user"].format(
            original_body=email.body,
            current_draft=current_draft.body if current_draft else "None",
            prior_rules=prior_rules_str,
            feedback=feedback,
        )
    )
    
    try:
        res = llm.invoke([refine_sys_msg, refine_user_msg])
        new_body = res.content.strip()
        
        # Create updated draft object
        new_draft = DraftReply(
            thread_id=email.thread_id,
            to=[email.sender],
            subject=current_draft.subject if current_draft else f"Re: {email.subject}",
            body=new_body,
            tone="refined",
            reasoning=f"Refined based on user feedback: {feedback}"
        )
        
        return {
            "draft_reply": new_draft,
            "human_feedback": None,  # Clear feedback after processing
            "messages": [AIMessage(content=f"🔄 Draft refined based on your feedback: '{feedback}'")]
        }
    except Exception as e:
        logger.error(f"[Rewrite] Refinement failed: {e}")
        return {"error": f"Failed to rewrite draft: {str(e)}"}
