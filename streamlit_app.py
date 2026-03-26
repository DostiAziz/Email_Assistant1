import logging
import streamlit as st
import time
from dotenv import load_dotenv

load_dotenv()
from datetime import datetime
from langchain_core.messages import HumanMessage

from config import settings
from graph import build_graph
from tools.mail import mail_instance
from tools.calendar import calendar_instance
from schemas.state import AgentState

# ── Logging Configuration ──────────────────────────────────────────────────────
logging.basicConfig(level=settings.log_level, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ── Page Configuration ──────────────────────────────────────────────────────────
st.set_page_config(
    page_title="AI Email Assistant",
    page_icon="",
    layout="wide",
)

# ── Premium CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap');
    
    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
    }
    
    .main {
        background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%);
    }
    
    .stCard {
        background: rgba(255, 255, 255, 0.8);
        backdrop-filter: blur(10px);
        border-radius: 12px;
        padding: 20px;
        box-shadow: 0 8px 32px 0 rgba(31, 38, 135, 0.07);
        border: 1px solid rgba(255, 255, 255, 0.18);
        margin-bottom: 20px;
    }
    
    .stEmailItem {
        padding: 10px;
        border-radius: 8px;
        border-left: 4px solid #4A90E2;
        margin-bottom: 10px;
        background: white;
        cursor: pointer;
        transition: transform 0.2s;
    }
    
    .stEmailItem:hover {
        transform: translateX(5px);
        background: #f0f7ff;
    }
    
    .header-style {
        font-size: 2.5rem;
        font-weight: 700;
        color: #1e293b;
        margin-bottom: 0.5rem;
    }
    
    .subheader-style {
        color: #64748b;
        margin-bottom: 2rem;
    }
    
    .tag {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 12px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-right: 5px;
    }
    
    .tag-priority { background: #fee2e2; color: #ef4444; }
    .tag-intent { background: #dcfce7; color: #22c55e; }
</style>
""", unsafe_allow_html=True)

# ── App Header ──────────────────────────────────────────────────────────────────
st.markdown('<div class="header-style">Intelligent Email Assistant</div>', unsafe_allow_html=True)
st.markdown('<div class="subheader-style">Autonomous agent for triage, summarization, and task orchestration.</div>', unsafe_allow_html=True)

# ── Initialization ───────────────────────────────────────────────────────────────
if "mail_client" not in st.session_state:
    st.session_state.mail_client = mail_instance
if "calendar_client" not in st.session_state:
    st.session_state.calendar_client = calendar_instance
if "app_v2" not in st.session_state:
    st.session_state.app = build_graph(with_checkpointer=True)
    st.session_state.app_v2 = True
if "current_email" not in st.session_state:
    st.session_state.current_email = None
if "processing" not in st.session_state:
    st.session_state.processing = False
if "final_state" not in st.session_state:
    st.session_state.final_state = None
if "auto_processing" not in st.session_state:
    st.session_state.auto_processing = set() # Track processed email IDs


def run_pipeline(email):
    """Sync function to run the graph for an email until HITL pause."""
    config = {"configurable": {"thread_id": email.thread_id}}
    initial_state: AgentState = {
        "messages": [HumanMessage(content=f"Process this email: {email.subject}")],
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
    # We use invoke to run until the first interrupt or FINISH
    st.session_state.app.invoke(initial_state, config=config)
    st.session_state.auto_processing.add(email.id)

# ── Sidebar: Email List ─────────────────────────────────────────────────────────
with st.sidebar:
    st.title("📬 Inbox")
    
    if st.button("➕ Simulate Random Email", use_container_width=True):
        new_email = st.session_state.mail_client.simulate_email()
        st.session_state.current_email = new_email
        with st.spinner("Auto-processing..."):
            run_pipeline(new_email)
        st.success(f"New email from {new_email.sender}!")
        time.sleep(1)
        st.rerun()

    st.divider()
    st.subheader("📩Custom Email Trigger")
    with st.expander("Create Custom Email", expanded=False):
        c_subject = st.text_input("Subject", value="Coffee tomorrow?")
        c_body = st.text_area("Body", value="Hi! Can we meet tomorrow at 10 AM to discuss the project?")
        c_sender = st.text_input("Sender", value="partner@client.com")
        if st.button("Send Custom Email", use_container_width=True):
            new_email = st.session_state.mail_client.simulate_custom_email(c_subject, c_body, c_sender)
            st.session_state.current_email = new_email
            st.session_state.processing = True
            st.session_state.final_state = None
            st.rerun()

    st.divider()
    unread = st.session_state.mail_client.fetch_unread()
    
    if not unread:
        st.write("All caught up!")
    
    for email in unread:
        # Get graph state to show labels
        config = {"configurable": {"thread_id": email.thread_id}}
        state_snapshot = st.session_state.app.get_state(config)
        triage = state_snapshot.values.get("triage_result")
        is_processed = email.id in st.session_state.auto_processing or state_snapshot.values.get("next_agent") == "FINISH" or state_snapshot.values.get("pending_action")
        
        with st.container():
            # Styling for the sidebar email item
            label_html = ""
            if triage:
                color = "#ef4444" if "P1" in triage.priority.value else "#eab308" if "P2" in triage.priority.value else "#22c55e"
                label_html = f'<span style="background:{color}22; color:{color}; padding:2px 6px; border-radius:4px; font-size:10px; font-weight:bold; margin-top:4px; display:inline-block;">{triage.intent.value.upper()}</span>'
            
            status_icon = "⏳" if not is_processed else "✅" if not state_snapshot.values.get("pending_action") else "⚠️"
            
            if st.button(f"{status_icon} **{email.sender.split('@')[0]}**\n{email.subject[:25]}...", key=email.id, use_container_width=True):
                st.session_state.current_email = email
                st.session_state.final_state = None
                if not is_processed:
                    st.session_state.processing = True
                else:
                    st.session_state.final_state = state_snapshot.values
                st.rerun()
            st.markdown(label_html, unsafe_allow_html=True)
            st.divider()

# ── Main View ───────────────────────────────────────────────────────────────────
if st.session_state.current_email:
    email = st.session_state.current_email
    
    st.markdown(f"### {email.subject}")
    col1, col2 = st.columns([3, 1])
    with col1:
        st.caption(f"From: {email.sender} | Received: {email.timestamp.strftime('%Y-%m-%d %H:%M')}")
    with col2:
        if st.button("Analyze Email", type="primary", use_container_width=True):
            st.session_state.processing = True
            st.session_state.final_state = None
            
    # Email Body
    st.markdown(f'<div class="stCard">{email.body.replace("\n", "<br>")}</div>', unsafe_allow_html=True)
    
    # Process Execution
    if st.session_state.processing:
        st.divider()
        st.subheader("Agent Orchestration")

        config = {"configurable": {"thread_id": email.thread_id}}
        existing_state = st.session_state.app.get_state(config)
        # True when LangGraph has paused the graph before the executor node
        is_at_interrupt = existing_state.next == ("executor",)
        hitl_action = st.session_state.pop("hitl_action", None)

        # If the graph is already paused at the approval gate and the user
        # hasn't taken an action yet, skip re-streaming — just show the UI.
        if is_at_interrupt and not hitl_action:
            st.session_state.final_state = dict(existing_state.values)
            st.session_state.processing = False
            st.rerun()

        initial_state: AgentState = {
            "messages": [HumanMessage(content=f"Process this email: {email.subject}")],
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

        status_area = st.empty()
        with st.status("Agent thinking...", expanded=True) as status:
            accumulated_state = dict(existing_state.values) if existing_state.values else dict(initial_state)

            if hitl_action == "reject" and is_at_interrupt:
                # Redirect away from executor — graph will end cleanly
                st.session_state.app.update_state(
                    config,
                    {"pending_action": None, "next_agent": "FINISH"},
                    as_node="supervisor",
                )
                inputs = None
                st.caption("Action rejected — ending graph.")

            elif hitl_action and hitl_action.startswith("feedback:") and is_at_interrupt:
                # Steer the graph back to the rewrite node instead of executor
                feedback_text = hitl_action[len("feedback:"):]
                st.session_state.app.update_state(
                    config,
                    {"human_feedback": feedback_text, "next_agent": "rewrite"},
                    as_node="supervisor",
                )
                inputs = None
                st.caption("Feedback received — revising draft...")

            elif existing_state.values:
                # Resume from interrupt (approve) or re-stream a completed graph
                inputs = None
                st.caption("Resuming execution...")

            else:
                # Fresh start
                inputs = initial_state

            for step in st.session_state.app.stream(inputs, config=config):
                for node_name, state_update in step.items():
                    # LangGraph emits {"__interrupt__": (...)} when the graph
                    # pauses at interrupt_before=["executor"]. Skip it.
                    if not isinstance(state_update, dict):
                        continue

                    icon = "🧠" if node_name == "supervisor" else "🤖"
                    st.markdown(f"**{icon} {node_name.title()} Agent**")

                    for key, value in state_update.items():
                        if value is not None:
                            accumulated_state[key] = value

                    if node_name == "supervisor" and (next_agent := state_update.get("next_agent")):
                        st.caption(f"*Decision: Routing to {next_agent}*")

                    if node_name == "triage" and (triage_r := state_update.get("triage_result")):
                        st.caption(f"*Reasoning: {triage_r.reasoning}*")

                    time.sleep(0.8)

            st.session_state.final_state = accumulated_state
            st.session_state.processing = False
            status.update(label="Processing Complete!", state="complete", expanded=False)
            st.rerun()

    # Display Results
    if st.session_state.final_state:
        state = st.session_state.final_state
        # Define these early to avoid NameErrors in columns
        draft = state.get("draft_reply")
        schedule = state.get("schedule_request")
        
        st.divider()
        st.subheader("📊 Analysis Results")
        
        c1, c2, c3 = st.columns(3)
        
        with c1:
            st.markdown("**Triage & Intent**")
            if triage := state.get("triage_result"):
                st.markdown(f'<span class="tag tag-intent">{triage.intent.value}</span>', unsafe_allow_html=True)
                st.markdown(f'<span class="tag tag-priority">{triage.priority.value}</span>', unsafe_allow_html=True)
                st.caption(triage.reasoning)
            else:
                st.info("No triage result.")
                
        with c2:
            st.markdown("**Summary**")
            if summary := state.get("thread_summary"):
                st.write(summary.summary)
                if summary.action_items:
                    st.markdown("*Action Items:*")
                    for item in summary.action_items:
                        st.write(f"{item}")
            else:
                st.info("No summary generated.")
                
        with c3:
            st.markdown("**Pending Actions**")
            # Check if an action was already executed
            # We look for the 'Email Sent' or 'Event Created' terminal messages
            messages = state.get("messages", [])
            last_agent_msg = ""
            for msg in reversed(messages):
                if not isinstance(msg, HumanMessage):
                    last_agent_msg = msg.content
                    break
            
            is_sent = "Email Sent Successfully" in last_agent_msg
            is_scheduled = "Event Created Successfully" in last_agent_msg
            is_finished = is_sent or is_scheduled

            if draft:
                if is_sent:
                    st.success("✅ Email Sent Successfully")
                else:
                    st.success("📝 Draft Reply Ready")
                    
                with st.expander("View Draft"):
                    st.text_area("To", value=", ".join(draft.to), height=30)
                    st.text_area("Subject", value=draft.subject, height=30)
                    st.text_area("Body", value=draft.body, height=150)
            
            if schedule:
                if is_scheduled:
                    st.success("✅ Event Created Successfully")
                else:
                    st.warning("📅 Schedule Requested")
                st.write(f"Title: {schedule.title}")
                st.write(f"Due: {schedule.due_date.strftime('%Y-%m-%d')}")
            
            if not draft and not schedule:
                st.write("No actions required.")
            elif not state.get("pending_action") and not is_finished and (draft or schedule):
                st.warning("⛔ Action rejected — draft and schedule are saved for reference but nothing will be sent or created.")
            
            # ── HITL & Feedback Controls ──────────────────────────────────────────
            if not is_finished:
                if state.get("pending_action"):
                    st.divider()
                    st.info(f"Action required: **{state['pending_action']}**")

                    config = {"configurable": {"thread_id": email.thread_id}}

                    col_a, col_r = st.columns(2)
                    if col_a.button("Approve", type="primary", use_container_width=True):
                        # Resume the graph from the interrupt — executor will run
                        st.session_state.hitl_action = "approve"
                        st.session_state.processing = True
                        st.session_state.final_state = None
                        st.rerun()

                    if col_r.button("❌ Reject", use_container_width=True):
                        st.session_state.hitl_action = "reject"
                        st.session_state.processing = True
                        st.session_state.final_state = None
                        st.rerun()

                    st.divider()
                    st.markdown("**Give feedback to evolve the agent:**")
                    feedback_input = st.text_input("What should the agent change?", placeholder="e.g., Make it shorter, use a friendlier tone")
                    if st.button("Revise & Learn", use_container_width=True):
                        if feedback_input:
                            st.session_state.hitl_action = f"feedback:{feedback_input}"
                            st.session_state.processing = True
                            st.session_state.final_state = None
                            st.rerun()
                        else:
                            st.warning("Please enter feedback before asking for a revision.")
            else:
                st.divider()
                st.info("Task completed. To process again, click the email in sidebar.")

        # System Trace / Full Logs
        st.divider()
        with st.expander("Detailed Execution Trace"):
            for msg in state.get("messages", []):
                role = "👤 USER" if isinstance(msg, HumanMessage) else "🤖 AGENT"
                st.markdown(f"**{role}**")
                st.write(msg.content)
                st.divider()

else:
    st.info("Select an email from the sidebar to start.")
