# Demo Guide: Autonomous Email Assistant

Step-by-step walkthrough to demonstrate all system capabilities.

---

## Setup

1. Install dependencies and configure `.env` (see README Quick Start)
2. Start the dashboard:

   ```bash
   streamlit run streamlit_app.py
   ```

3. Open `http://localhost:8501` in your browser

---

## Demo 1: Action-Required Email (Full Pipeline)

**Goal:** Show triage → summarize → draft → HITL approval → send

1. In the sidebar, click **➕ Simulate Random Email** until you get an email from `cto@company.com` ("Q4 Architecture Review")
   - Or use **Create Custom Email** with subject "Q4 Architecture Review" and body asking to prepare a report and loop in the DevOps team

2. Click the email in the sidebar (icon = awaiting approval)

3. Observe the **Analysis Results** panel:
   - **Triage & Intent**: `action_required`, priority `P1`
   - **Summary**: thread overview with extracted action items
   - **Pending Actions**: draft reply ready

4. Click **View Draft** to preview the composed reply

5. Click **✅ Approve** → the email is sent, status changes to ✅

---

## Demo 2: Meeting Request (Scheduler + Drafter)

**Goal:** Show calendar availability check and intelligent scheduling

1. Click **Create Custom Email** in the sidebar:
   - Subject: `Coffee tomorrow?`
   - Body: `Hi! Can we meet tomorrow at 10 AM to discuss the project?`
   - Sender: `partner@client.com`

2. Click **Send Custom Email**, then click the new email

3. Observe:
   - **Triage**: intent = `meeting_request`, extracted_date and extracted_time shown
   - **Scheduler**: checks calendar — 10:00 AM has a Board Meeting conflict
   - **Draft**: proposes an alternative time (e.g. 11:30 AM) politely

4. Click **Approve** → creates calendar event AND sends email reply

---

## Demo 3: Iterative Learning (Self-Improving Agent)

**Goal:** Show how feedback is stored and applied to future emails

1. Send a custom email from `friend@gmail.com`:
   - Subject: `Weekend plans?`
   - Body: `Hey! What are you up to this weekend? Want to hang out?`

2. Review the initial draft (likely formal/professional tone)

3. Enter feedback: `"This is a friend, use a casual and warm tone"`

4. Click **Revise & Learn**:
   - Observe: draft is rewritten with casual tone
   - Background: rule stored in ChromaDB keyed to `friend@gmail.com`

5. Send **another** custom email from the same `friend@gmail.com`

6. Observe: the new initial draft is already casual — no feedback needed this time

---

## Demo 4: Informational / Spam (Auto-finish)

**Goal:** Show the system correctly does nothing for emails that need no reply

1. Click **Simulate Random Email** until you get the newsletter email (`newsletter@techdigest.io`)

2. Click the email — observe:
   - Intent: `informational`
   - No draft, no pending actions
   - Supervisor routes directly to FINISH

---

## Demo 5: CLI End-to-End

**Goal:** Show the full pipeline without the UI

```bash
python main.py
```

Processes all 3 seeded emails automatically. Add `--verbose` for full debug output including LLM prompts and memory reads.

---

## What to Highlight

| Feature | Where to show it |
| --- | --- |
| Orchestrator-worker routing | Streamlit "Agent Orchestration" step list |
| Structured triage output | Analysis Results → Triage & Intent card |
| Calendar-first scheduling | Demo 2 — proposed alternative time |
| LangGraph interrupt HITL gate | Approve / Reject / Revise buttons — graph is literally frozen before Executor |
| Per-contact learning | Demo 3 — second email from same sender |
| Execution trace | "Detailed Execution Trace" expander |
| LangSmith observability | Your LangSmith project dashboard (if enabled) |
