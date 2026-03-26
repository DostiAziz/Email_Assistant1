# Autonomous Email Assistant

A modular, LangGraph-based email assistant that reads and triages emails, summarises threads, drafts contextual replies, and schedules follow-ups — all backed by dual-layer memory and a Human-in-the-Loop approval gate. Designed as a prototype for a productivity copilot: observable, adaptable, and self-improving.

---

## Deliverables

| Deliverable | Location |
|---|---|
| Source code + setup instructions | This README → [Quick Start](#quick-start) |
| Architecture diagram & execution flow | This README → [Architecture](#architecture) |
| Demo script (CLI end-to-end) | `main.py` |
| Interactive demo (UI) | `streamlit_app.py` |
| Demo walkthrough | `demo_guide.md` |
| Sample logs | `sample_logs.md` |

---

## Architecture

The system follows a **Supervisor-Worker (Orchestrator-Worker)** pattern implemented with **LangGraph**. The Supervisor is the central brain — it inspects shared state after every step and routes to the appropriate worker. Workers are stateless specialists that each do one job and return.

```mermaid
graph TD
    START([START])
    SUP{Supervisor}
    TR[Triage]
    SM[Summarizer]
    DR[Drafter]
    SC[Scheduler]
    RW[Rewrite & Learn]
    HITL{{HITL Gate\ninterrupt_before executor}}
    EX[Executor]
    MEM[(ChromaDB\nLong-term Memory)]
    END([END])

    START --> SUP

    SUP -->|no triage yet| TR
    SUP -->|no summary yet| SM
    SUP -->|needs scheduling| SC
    SUP -->|needs draft| DR
    SUP -->|feedback received| RW
    SUP -->|work ready| HITL
    SUP -->|finished| END

    TR --> SUP
    SM --> SUP
    SC --> SUP
    DR --> SUP
    RW --> SUP

    HITL -->|Approve| EX
    HITL -->|Reject| END
    HITL -->|Revise + Feedback| RW

    EX --> END

    DR -.->|read preferences\ncontact rules\norg knowledge| MEM
    RW -.->|store learned rule| MEM
```

**Why this pattern?**
- Workers never call each other — all coordination is in one place (Supervisor)
- Supervisor uses pure Python rules, not an LLM — routing is deterministic and debuggable
- Adding a new capability means adding one worker node, nothing else changes

---

## Agent Design

### Supervisor (`agents/supervisor.py`)
The orchestrator. Reads the full `AgentState` and applies a priority-ordered rule chain to decide the next step. **No LLM involved** — pure Python logic prevents non-deterministic routing.

```
1. No triage result?         → triage
2. Intent is spam/info?      → FINISH
3. No thread summary?        → summarizer
4. Human feedback present?   → rewrite
5. Needs scheduling?         → scheduler
6. No draft yet?             → drafter
7. All work ready?           → executor  (LangGraph interrupt pauses here)
8. Nothing pending?          → FINISH
```

Safety: A configurable `max_supervisor_loops` counter (default 10) prevents infinite loops.

---

### Triage (`agents/triage.py` + `tools/classifier.py`)
Classifies every incoming email using an LLM with **structured output** — the LLM is forced to return a validated Pydantic schema, not free text:

```python
class ClassificationResponse(BaseModel):
    intent: EmailIntent      # meeting_request | action_required | follow_up | informational | spam
    priority: Priority       # P0 | P1 | P2 | P3
    reasoning: str
    extracted_date: str | None   # YYYY-MM-DD if a meeting is proposed
    extracted_time: str | None   # HH:MM if a meeting is proposed
```

The classifier prompt (`prompts/classifier.yaml`) injects today's date so relative terms like "tomorrow" resolve correctly. If the LLM call fails, the agent falls back to safe defaults (`INFORMATIONAL`, `P2_MEDIUM`).

**Intent routing:**

| Intent | Next step |
|---|---|
| `meeting_request` | scheduler → drafter |
| `action_required` | drafter |
| `follow_up` | drafter |
| `informational` | FINISH |
| `spam` | FINISH |

---

### Summarizer (`agents/summarizer.py`)
Fetches the full email thread and produces a structured `ThreadSummary` — a condensed overview with extracted action items and participant roles. This feeds directly into the Drafter, giving it a clean list of what to respond to instead of raw email text.

---

### Scheduler (`agents/scheduler.py`)
Handles meeting requests. **Zero LLM calls — fully deterministic.** Reads the date and time extracted by Triage, then queries the calendar API directly:

```
Requested time is free?
  → confirmed: book as-is

Requested time is busy?
  → find the first free 30-min slot in the same day
  → status: alternative
```

The result (`schedule_metadata`) is passed to the Drafter, which then composes a reply that either confirms the meeting or politely proposes the alternative.

**Why no LLM?** An earlier version used a ReAct LLM agent for this. The small LLM hallucinated conflicts, confused requested times with alternatives, and was unreliable. The calendar is the only source of truth — direct API calls are correct 100% of the time.

---

### Drafter (`agents/drafter.py`)
Composes the email reply. Pulls context from three sources before calling the LLM:

1. **Long-term memory** — global style preferences, contact-specific learned rules (exact metadata filter), contact biography (exact ID lookup), and org knowledge (semantic search)
2. **State context** — action items from the Summarizer, scheduling details from the Scheduler
3. **User profile** (`user_profile.json`) — name, title, company for the signature

All prompts live in `prompts/drafter.yaml`. No hardcoded strings in Python code.

---

### Rewrite & Learn (`agents/rewrite.py`)
Triggered when the user provides feedback via the UI ("make it shorter", "be more casual"). Does two things atomically:

**1. Learning phase** — LLM extracts a generalised rule and stores it in ChromaDB, keyed to the contact's email address:
```
Feedback: "make it more casual"
→ Stored: "When emailing alice@friend.com: use casual, friendly language"
→ Key: contact_alice@friend.com_tone  (upsert — overwrites if same rule_key)
```

**2. Refinement phase** — Rewrites the draft. The prompt includes all previously stored rules for this contact alongside the new feedback, so prior learning is never lost.

The revised draft goes back through the HITL gate for re-approval.

---

### Executor (`agents/executor.py`)
The only agent that causes real side effects. Runs only after the human approves at the HITL gate. Handles two actions:

- `send_email` → calls `mail.send_email()` with the approved draft
- `create_event` → calls `calendar.create_reminder()` with the schedule request

After execution, clears `pending_action` and routes to `END`. Nothing is ever sent or created without passing through this gate.

---

## Shared State

All agents communicate through a single `AgentState` TypedDict — no message passing between agents:

```python
class AgentState(TypedDict):
    messages: list[BaseMessage]      # full conversation trace (append-only)
    current_email: EmailMessage
    triage_result: TriageResult
    thread_summary: ThreadSummary
    draft_reply: DraftReply
    schedule_request: ScheduleRequest
    schedule_metadata: dict          # scheduling details passed to Drafter
    human_feedback: str | None       # triggers rewrite when set
    pending_action: str | None       # "send_email" | "create_event"
    error: str | None
    iteration_count: int             # supervisor loop safety counter
```

Agents return only the keys they modify. LangGraph merges partial updates automatically.

---

## Memory Strategy

### Short-term — LangGraph MemorySaver
- Stores the full `AgentState` after every node using the email's `thread_id` as the key
- Required for `interrupt_before`: when the graph pauses at the HITL gate, the checkpoint holds all state so `stream(None, config)` can resume exactly where it left off
- Lives in-process (RAM) — resets on restart; swap for `PostgresSaver` in production

### Long-term — ChromaDB (Persistent Vector DB)
A local ChromaDB database in `data/chromadb/` with three categories in one collection:

| Category | What's stored | Retrieval method |
|---|---|---|
| `preferences` | Global tone/style rules + per-contact learned rules | Semantic search (global) / Exact metadata filter by `contact` field (per-contact) |
| `contacts` | Bio, role, relationship per sender | Exact ID lookup: `contacts_{email_address}` |
| `org_knowledge` | Team structure, recurring meetings, project facts | Semantic search by email subject + intent |

**Why exact lookup for contact data instead of semantic search?**
Email addresses (`alice@friend.com`) have no semantic meaning — their vector embeddings are nearly identical. Semantic search would return random contacts. Exact ID or metadata-filtered lookup is correct and instant.

**Self-improvement loop:**
```
User gives feedback "be casual with Alice"
    → Rewrite: extract rule → store in ChromaDB with metadata {contact: "alice@..."}
    → Next email from Alice:
        Drafter: get_contact_rules("alice@...") → exact metadata filter → finds "be casual"
        → Applied automatically in the prompt
```

Rules accumulate permanently. The same `rule_key` for the same contact upserts (overwrites), so rules refine over time rather than duplicate.

---

## Human-in-the-Loop

The HITL gate is implemented using LangGraph's native `interrupt_before=["executor"]` — the graph is **literally frozen** before the Executor node fires. No side-effects can happen until the human acts.

```
Drafter/Scheduler finishes → sets pending_action
    ↓
Supervisor routes to Executor
    ↓
LangGraph interrupt_before=["executor"] fires — graph pauses
MemorySaver checkpoints full state (keyed by thread_id)
    ↓
UI shows: Draft preview | Approve | Reject | Revise & Learn
    ↓
Approve  → stream(None) resumes from interrupt → Executor runs → sends/creates → END
Reject   → update_state(next_agent="FINISH") → stream(None) → END (nothing sent)
Revise   → update_state(human_feedback=..., next_agent="rewrite") → stream(None)
          → Rewrite runs → Supervisor → Executor → interrupt fires again (new draft)
```

No email is sent and no calendar event is created without passing through this gate.

---

## Observability

### LangSmith Tracing
Every LLM call, tool invocation, agent step, token count, and latency is streamed to LangSmith. Enable via `.env`:

```env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your-key-here
LANGSMITH_PROJECT=Email_Assistant
```

### Structured Logs
Every agent logs its routing decision and state summary to the terminal:
```
[Supervisor] Iter 3: -> drafter | Composing draft | from=cto@company.com | Iteration: 3/10
[Drafter] Composed reply for cto@company.com
[Memory] Stored 'contact_alice@friend.com_tone' in preferences
```

### Streamlit Execution Trace
The UI renders each agent step live via `st.status`. A collapsible "Detailed Execution Trace" panel shows the full message history with every agent's reasoning.

See `sample_logs.md` for a complete example trace.

---

## Tooling & Integration

| Component | Current (Prototype) | Swap for Production |
|---|---|---|
| Mail API | `MockMailClient` (in-memory) | Gmail SDK / IMAP client |
| Calendar API | `MockCalendarClient` (in-memory) | Google Calendar / Outlook SDK |
| LLM Backend | Ollama (local) or OpenAI (cloud) | Any LangChain-supported provider |
| Vector Store | ChromaDB (local) | Pinecone / Weaviate / pgvector |
| State Persistence | LangGraph MemorySaver (RAM) | PostgresSaver / RedisSaver |
| Tracing | LangSmith | — |

All tools implement Python Protocols (interfaces). Swapping an implementation requires zero changes to any agent.

---

## Structured I/O

Every piece of data flowing between agents is a validated Pydantic model — no loose dictionaries:

```
EmailMessage → TriageResult → ThreadSummary → DraftReply → ScheduleRequest
```

LLM outputs are constrained via `with_structured_output()`. Malformed responses trigger automatic retries, with a fallback to safe defaults on persistent failure.

---

## Quick Start

### Prerequisites
- Python 3.10+
- For Ollama backend: [Download Ollama](https://ollama.com/) and pull a model:
  ```bash
  ollama pull llama3.2:3b
  ```
- For OpenAI backend: set `OPENAI_API_KEY` in `.env`

### Installation

```bash
git clone <repo-url>
cd EmailAss
pip install -r requirements.txt
```

### Configuration

Create a `.env` file:

```env
# LLM — switch provider/model here, no code changes needed
LLM_PROVIDER=ollama          # or: openai
LLM_MODEL=llama3.2:3b        # or: gpt-4o, gpt-4o-mini

# ChromaDB (long-term memory)
CHROMADB_PERSIST_DIR=data/chromadb

# LangSmith tracing (optional)
LANGSMITH_TRACING=false
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_API_KEY=your-key-here
LANGSMITH_PROJECT=Email_Assistant
```

### Run

**Interactive UI (recommended):**
```bash
streamlit run streamlit_app.py
```

**CLI demo (end-to-end pipeline, auto-approves):**
```bash
python main.py
python main.py --verbose    # with debug logging
```

---

## Project Structure

```
EmailAss/
├── agents/
│   ├── supervisor.py     # Orchestrator — routing brain
│   ├── triage.py         # Intent + priority classification
│   ├── summarizer.py     # Thread summarization
│   ├── drafter.py        # Reply composition
│   ├── scheduler.py      # Calendar availability + booking
│   ├── rewrite.py        # Feedback-driven rewrite + learning
│   └── executor.py       # Approved action execution
├── tools/
│   ├── classifier.py     # LLM-based email classifier
│   ├── mail.py           # Mail API adapter (mock)
│   └── calendar.py       # Calendar API adapter (mock)
├── memory/
│   └── long_term.py      # ChromaDB wrapper + singleton
├── prompts/
│   ├── classifier.yaml
│   ├── drafter.yaml
│   └── rewrite.yaml
├── schemas/
│   ├── models.py         # Pydantic domain models
│   └── state.py          # AgentState TypedDict
├── graph.py              # LangGraph graph assembly
├── config.py             # Centralised settings (env-driven)
├── streamlit_app.py      # Interactive dashboard
├── main.py               # CLI runner / demo script
├── user_profile.json     # Name, title, company for signatures
├── demo_guide.md         # Step-by-step demo walkthrough
└── sample_logs.md        # Example execution trace
```
