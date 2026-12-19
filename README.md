# Enterprise IT Support Agentic RAG Copilot

An end-to-end **Forward Deployed Engineer (FDE) project** that turns a notebook-style Agentic RAG workflow into a deployable internal product using **LangGraph, FastAPI, Pinecone, Groq, Tavily, SQLite, HTML, CSS, and JavaScript**, enhanced with **Autonomous IT Support Ticket Creation**.

---

## 1. Business Problem

### Customer

**NovaRetail**, a fictional 3,000-employee retail company.

### Problem

The internal IT team maintains many documents: VPN instructions, password rules, MFA policy, software installation rules, laptop troubleshooting guides, and service-desk runbooks.

Employees still create repetitive support tickets because:

- They do not know where the correct document is.
- Traditional keyword search returns too many results.
- A normal chatbot may hallucinate an answer.
- Internal documents can be incomplete or outdated.
- Some questions require current vendor information from the public web.

Additionally, not every IT issue can be resolved through self-service instructions. When troubleshooting steps fail and an employee's problem remains unresolved, the copilot must recognize when human intervention is required and create an IT support ticket.

### Example

An employee asks:

> **"How do I connect to the company VPN from home?"**

The answer exists in the private company KB, so the system should **not search the public internet**.

Another employee asks:

> **"What is the latest Microsoft Teams outage guidance?"**

The internal KB may not contain current outage information. The system should recognize weak private evidence, use an external search, grade that evidence, and answer with an external-source warning.

If an employee follows the provided VPN troubleshooting steps and replies that the issue still persists, the copilot should recognize that self-service troubleshooting did not resolve the problem and autonomously create an IT support ticket for human IT intervention.

### Business Goal

Build a secure IT Support Copilot that:

1. Searches trusted private knowledge first.
2. Checks whether retrieved evidence is good enough.
3. Uses web search only when private knowledge is insufficient.
4. Rewrites weak queries and retries.
5. Generates grounded answers.
6. Shows the decision path for transparency and debugging.
7. Lets authorized staff add new company documents.
8. Identifies unresolved employee issues and autonomously escalates them by creating IT support tickets in SQLite.

---

## 2. Why This Is an FDE Project

A Forward Deployed Engineer does more than create an LLM notebook. The FDE must turn the customer's problem into a usable product.

```text
Customer Problem
      ↓
Discovery & Requirements
      ↓
Solution Architecture
      ↓
Data / Knowledge Integration
      ↓
Agentic RAG Development
      ↓
API Development
      ↓
User Interface
      ↓
Security + Audit + Testing
      ↓
Deployment
      ↓
Observe + Improve
```

This repository demonstrates each layer.

---

## 3. Simple Architecture

```text
                   ┌─────────────────────┐
                   │   Employee / User   │
                   └──────────┬──────────┘
                              │
                              ▼
                   ┌─────────────────────┐
                   │   Existing Web UI   │
                   │ HTML/CSS/JavaScript │
                   │ (Chat + Ticket Card)│
                   └──────────┬──────────┘
                              │
                       POST /api/chat
                       /api/tickets
                              │
                              ▼
                   ┌─────────────────────┐
                   │       FastAPI       │
                   └──────────┬──────────┘
                              │
              ┌───────────────┴────────────────┐
              │                                │
              ▼                                ▼
    ┌─────────────────────┐        ┌──────────────────────┐
    │     LangGraph       │        │  Ticket Management   │
    │ Agentic RAG Control │        │       Service        │
    └──────────┬──────────┘        └──────────┬───────────┘
               │                              │
      ┌────────┼────────┬─────────────┐        │
      │        │        │             │        │
      ▼        ▼        ▼             ▼        │
 ┌─────────┐ ┌────────┐ ┌──────────┐ ┌───────────────┐
 │ Private │ │ Tavily │ │  Groq    │ │ create_ticket │
 │   KB    │ │  Web   │ │   LLM    │ │     Tool      │
 │Pinecone │ │ Search │ │          │ │               │
 └────┬────┘ └───┬────┘ └──────────┘ └───────┬───────┘
      │          │                          │
      └──────────┴──────────────────────────┘
                                             │
                                             ▼
                                  ┌───────────────────────┐
                                  │  Existing SQLite DB   │
                                  │                       │
                                  │  ┌─────────────────┐  │
                                  │  │ Audit Log Table │  │
                                  │  ├─────────────────┤  │
                                  │  │  tickets Table  │  │
                                  │  └─────────────────┘  │
                                  └───────────────────────┘
```

When human IT support is required, the LangGraph agent invokes the `create_ticket` tool. The tool calls the Ticket Management Service, which validates and saves the ticket in a separate `tickets` table inside the existing SQLite database.

The existing audit logging functionality remains separate and unchanged.

---

## 4. Agentic RAG Workflow

This follows the same core implementation pattern as the reference notebook, extended with LLM-driven autonomous ticket creation when troubleshooting fails.

```text
Employee Asks Question / Sends Message
              ↓
       [1] Route Question
              │
       ┌──────┴──────────────┐
       │                    │
    Greeting             IT Support
       │                    │
       ▼                    ▼
 Direct Answer      [2] Retrieve from
                    Private Pinecone KB
                            ↓
                    [3] Grade Private Evidence
                            │
                     ┌──────┴──────┐
                     │             │
                   GOOD           WEAK
                     │             │
                     ▼             ▼
              Generate KB    [4] Tavily Web Search
              Response              ↓
                     │       [5] Grade Web Evidence
                     │             │
                     │       ┌─────┴─────┐
                     │       │           │
                     │     GOOD         WEAK
                     │       │           │
                     │       ▼           ▼
                     │   Generate    [6] Rewrite Query
                     │   Web Answer        ↓
                     │                Retry Private KB
                     │                     ↓
                     │                Max Retry?
                     │                     ↓
                     │              Insufficient Evidence
                     │
                     └─────────┬───────────┘
                               ↓
                   Employee Indicates Issue Status
                               ↓
                    [7] Agent Evaluates Conversation
                               │
                     ┌─────────┴────────────┐
                     │                      │
               Resolved / Normal      Unresolved &
                 Information          Human Support Needed
                     │                      │
                     ▼                      ▼
              Continue Normally     [8] Invoke create_ticket
              (No Ticket)                    Tool
                                              ↓
                                   Extract & Validate Details
                                              ↓
                                   Ticket Management Service
                                              ↓
                                      Save Ticket in SQLite
                                              ↓
                                    Return Actual Ticket ID
                                              ↓
                                    Display Confirmation
                                        in Chatbot
```

### Why Agentic?

Normal RAG does approximately this:

```text
Question → Retrieve → Generate
```

This project makes decisions:

```text
Question
  → Route
  → Retrieve
  → Evaluate evidence
  → Choose KB or Web
  → Rewrite if needed
  → Retry
  → Generate grounded answer
  → Evaluate whether the issue is resolved
  → Decide whether human escalation is required
  → Invoke create_ticket when necessary
```

The system therefore controls **what to do next** based on its current state.

Ticket creation does not happen for every IT question. The LLM evaluates the conversation and decides when the `create_ticket` tool should be invoked.

---

## 5. Main Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Agent workflow | LangGraph | Stateful routing, conditional decisions, and ticket tool invocation |
| LLM | Groq | Routing, grading, rewriting, answer generation, and ticket escalation decisions |
| Embeddings | HuggingFace `all-MiniLM-L6-v2` | Local 384-dimensional embeddings |
| Vector DB | Pinecone | Private enterprise knowledge base |
| External search | Tavily | Fallback when company KB is insufficient |
| API | FastAPI | Backend, REST endpoints, and ticket management APIs |
| Ticket service | Ticket Management Service | Ticket validation, unique ID generation, and SQLite CRUD operations |
| Frontend | HTML/CSS/JavaScript | Employee-facing interface and ticket confirmation display |
| Audit & Persistence | SQLite | Existing audit logging and separate ticket persistence |
| Packaging | Docker | Reproducible deployment |

---

## 6. Project Structure

```text
FDE_Agentic_RAG_IT_Copilot/
│
├── app/
│   ├── api/
│   │   └── routes.py              # Chat, health, ingestion, and ticket APIs
│   │
│   ├── core/
│   │   ├── config.py              # Environment configuration
│   │   └── logging.py             # Logging configuration
│   │
│   ├── rag/
│   │   ├── state.py               # LangGraph state + structured decisions
│   │   ├── vectorstore.py         # Pinecone + embeddings
│   │   └── workflow.py            # Agentic RAG graph + ticket tool integration
│   │
│   ├── services/
│   │   ├── audit.py               # SQLite query audit
│   │   ├── ingestion.py           # PDF/TXT/MD/DOCX loading + chunking
│   │   └── ticket_service.py      # Ticket management service
│   │
│   └── main.py                    # FastAPI application
│
├── data/
│   └── sample_kb/
│       ├── company_it_handbook.md
│       └── service_desk_runbook.md
│
├── static/
│   ├── css/style.css
│   └── js/app.js
│
├── templates/
│   └── index.html
│
├── tests/
│   └── test_ingestion.py
│
├── uploads/
├── .env.example
├── Dockerfile
├── ingest_sample_kb.py
├── requirements.txt
├── run.py
└── README.md
```

*Note: Verify the ticket service filename and all other paths against the actual repository before finalizing this structure.*

---

## 7. Setup

### Step 1 — Create virtual environment

```bash
python -m venv venv
```

Windows:

```bash
venv\Scripts\activate
```

macOS/Linux:

```bash
source venv/bin/activate
```

### Step 2 — Install dependencies

```bash
pip install -r requirements.txt
```

### Step 3 — Configure environment

Create a `.env` file in the project root directory with the following variables:

```env
# LLM API Keys
GROQ_API_KEY=your_groq_api_key_here
OPENAI_API_KEY=your_openai_api_key_here

# External Search
TAVILY_API_KEY=your_tavily_api_key_here

# Vector Database (Pinecone)
PINECONE_API_KEY=your_pinecone_api_key_here
PINECONE_INDEX_NAME=fde-it-support-rag
PINECONE_NAMESPACE=company-it-kb

# LLM Models
GROQ_MODEL=openai/gpt-oss-20b
OPENAI_MODEL=gpt-4o-mini
EMBEDDING_MODEL=text-embedding-3-small

# Security
ADMIN_API_KEY=replace_with_a_random_secret

# Application Settings
APP_ENV=development
```

#### Environment Variable Reference

| Variable | Description | Example | Required |
|---|---|---|---|
| `GROQ_API_KEY` | API key for Groq LLM (routing, grading, generation) | `gsk_...` | Yes |
| `OPENAI_API_KEY` | API key for OpenAI (embeddings and fallback LLM) | `sk-...` | Yes |
| `TAVILY_API_KEY` | API key for Tavily web search | `tvly-...` | Yes |
| `PINECONE_API_KEY` | API key for Pinecone vector database | `pckey-...` | Yes |
| `PINECONE_INDEX_NAME` | Pinecone index name | `fde-it-support-rag` | Optional |
| `PINECONE_NAMESPACE` | Pinecone namespace for document isolation | `company-it-kb` | Optional |
| `GROQ_MODEL` | Groq model identifier | `openai/gpt-oss-20b` | Optional |
| `OPENAI_MODEL` | OpenAI model identifier | `gpt-4o-mini` | Optional |
| `EMBEDDING_MODEL` | Embedding model | `text-embedding-3-small` | Optional |
| `ADMIN_API_KEY` | Required secret for document ingestion and ticket-management endpoints | `generated-random-secret` | Yes |
| `APP_ENV` | Application environment | `development` or `production` | Optional |

**Important Security Notes:**

- Never commit `.env` to version control. Add it to `.gitignore`.
- Set `ADMIN_API_KEY` to a unique, randomly generated secret before using protected endpoints. The application does not provide an insecure default.
- Use environment variables instead of hardcoding secrets.
- Restrict API key access to only the services that need them.

### Protected admin endpoints

The `/api/ingest` endpoint and all `/api/tickets` REST endpoints require the configured key in the `X-Admin-Key` request header. Requests are rejected when the key is missing, incorrect, or not configured. The LangGraph escalation tool calls the ticket service internally, so agent-driven ticket creation does not need to expose the admin REST API key to the chat client.

Generate a key locally and store the output as `ADMIN_API_KEY` in your untracked `.env` file:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Step 4 — Load sample company knowledge

```bash
python ingest_sample_kb.py
```

This demonstrates the RAG ingestion pipeline:

```text
Company Documents
      ↓
Load Documents
      ↓
Chunk Text
      ↓
HuggingFace Embeddings
      ↓
Pinecone Vector Database
```

### Step 5 — Run the application

```bash
python run.py
```

Open:

```text
http://127.0.0.1:8000
```

FastAPI API docs:

```text
http://127.0.0.1:8000/docs
```

---

## 8. Classroom Demo Scenarios

### Demo A — Private KB Success

Ask:

> **How do I connect to the company VPN from home?**

Expected path:

```text
Router → KB
Private KB Retrieval
KB Grade → GOOD
Generate from Private KB
```

Teaching point:

> Trusted internal company knowledge is preferred. No public web call is necessary.

### Demo B — Company Policy Question

Ask:

> **Can IT support ask me to share my MFA code?**

The internal handbook says employees must never share passwords or MFA codes with support personnel.

Expected path:

```text
Router → KB
Private KB Retrieval
KB Grade → GOOD
Private KB Answer
```

Teaching point:

> RAG allows the model to answer using company-specific information it was never trained on.

### Demo C — External / Current Information

Ask:

> **What is the latest Microsoft Teams outage guidance?**

Expected path when internal documents do not answer it:

```text
Router → KB
Private KB Retrieval
KB Grade → WEAK
Tavily Search
Web Grade → GOOD
Web Answer
```

Teaching point:

> Agentic RAG can choose another information source rather than blindly answering from irrelevant vectors.

### Demo D — Query Rewrite

Ask a deliberately vague question such as:

> **My work communication app is acting strange after the new update. What should I do?**

If both KB and first external retrieval are weak, the workflow can rewrite the query and retry.

Teaching point:

> Retrieval failure does not immediately mean failure. An agent can improve the search query and try again while using a retry guard to avoid loops.

### Demo E — Direct Conversation

Ask:

> **Hello!**

Expected path:

```text
Router → DIRECT
Direct Answer
```

Teaching point:

> Not every message should trigger expensive vector search or web search.

### Demo F — Autonomous IT Ticket Creation

**Example Conversation**

Employee:

> My office VPN is not connecting. I restarted my laptop, but it still doesn't work.

Assistant:

Provides VPN troubleshooting instructions retrieved from the private knowledge base.

Employee:

> I followed all the steps, but my VPN is still not connecting.

**Expected Behavior**

1. Agent recognizes that troubleshooting did not resolve the issue.
2. Agent determines that human IT support is required.
3. Agent invokes the `create_ticket` tool.
4. Ticket details are extracted and validated.
5. Ticket is stored in SQLite.
6. A unique ticket ID is generated.
7. Employee receives ticket confirmation.

**Example Ticket**

| Field | Value |
|---|---|
| Ticket ID | IT-1001 |
| Category | Network |
| Priority | High |
| Status | Open |

**Teaching point:**

> The agent can autonomously escalate unresolved IT issues instead of repeatedly providing the same troubleshooting instructions.

Successfully resolved issues and normal informational questions must not generate tickets.

---

## 9. Document Upload Demo

The sidebar contains **Add Company Document**.

Use the `ADMIN_API_KEY` from `.env`.

Upload one of:

- `.pdf`
- `.txt`
- `.md`
- `.docx`

The backend performs:

```text
Upload
   ↓
Validate Type
   ↓
Load Text
   ↓
Recursive Chunking
   ↓
Embeddings
   ↓
Pinecone Indexing
   ↓
Immediately Available for Retrieval
```

This is useful in an FDE demonstration because the customer does not want to edit Python every time a new policy is published.

---

## 10. API Endpoints

### `GET /api/health`

Health check.

### `POST /api/chat`

Request:

```json
{
  "question": "How do I reset my company password?"
}
```

Response contains:

```json
{
  "answer": "...",
  "source_used": "private_kb",
  "trace": [
    "Router → KB",
    "Private KB retrieval → 4 chunks",
    "KB evidence grade → GOOD",
    "Answer generation → PRIVATE KB"
  ],
  "citations": []
}
```

### `POST /api/ingest`

Protected by the `X-Admin-Key` request header.

Uploads a document and adds its chunks to Pinecone.

### Ticket Management Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/tickets` | Create a ticket |
| `GET` | `/api/tickets/{ticket_id}` | Retrieve a ticket by ID |
| `GET` | `/api/tickets` | Retrieve all tickets |

These endpoints use the same Ticket Management Service as the LangGraph `create_ticket` tool.

**Ticket creation request and response formats should match the actual FastAPI request models and service implementation.**

---

## 11. Autonomous IT Support Ticket Creation

### Feature Overview

The Autonomous IT Support Ticket Creation feature enables the copilot to escalate unresolved employee IT problems when self-service troubleshooting is not enough.

Instead of leaving an employee stuck after knowledge-base instructions fail, the LangGraph agent evaluates the conversation, calls the `create_ticket` tool when human IT intervention is needed, persists the ticket in SQLite, and returns the actual ticket confirmation in the chatbot UI.

**Simulation Note:** This is a simulated internal ticket management integration backed by SQLite. Tickets are not delivered to an external third-party IT service desk.

### How Autonomous Ticket Creation Works

1. The employee asks an IT question, and the existing Agentic RAG workflow retrieves troubleshooting steps from Pinecone or Tavily when needed.
2. The employee follows the steps and reports whether the issue is resolved.
3. The LLM evaluates the conversation context and determines whether human IT intervention is required.
4. When escalation is warranted, the agent invokes the `create_ticket` LangGraph tool with structured ticket details.
5. The tool validates the inputs and calls the Python ticket management service directly, without making an unnecessary HTTP request to the application's own FastAPI API.
6. The ticket management service generates a unique ticket ID and inserts a new row into the SQLite `tickets` table.
7. The tool returns the actual database result, and the assistant displays the ticket confirmation and ID to the employee.

### When the Agent Creates Tickets

The agent should invoke `create_ticket` when:

- The employee explicitly states that the problem remains unresolved after attempting troubleshooting steps.
- The issue requires human IT intervention, such as hardware replacement, backend account/network provisioning, or persistent access failure.
- Available troubleshooting instructions cannot resolve the problem.
- The employee explicitly requests escalation to IT support.

If key details are missing before creating a ticket, the agent should ask the employee for clarification rather than inventing facts.

### When the Agent Must Not Create Tickets

The agent must not create tickets for:

- Greetings or casual/general conversations.
- Normal informational or policy questions.
- Issues successfully resolved through the provided troubleshooting steps.
- Every new IT question automatically.

Ticket creation is an LLM-driven escalation decision, not a hardcoded rule for a particular issue.

### Ticket Information and Fields

Each ticket stored in the `tickets` table contains:

| Field | Description |
|---|---|
| `ticket_id` | Unique ticket identifier, such as `IT-1001` |
| `issue` | Short description of the employee's problem |
| `category` | Network, Hardware, Software, Account, or Other |
| `priority` | Low, Medium, or High |
| `description` | Detailed problem description, including troubleshooting steps already attempted |
| `status` | Open, In Progress, or Resolved; defaults to Open |
| `created_at` | Ticket creation timestamp |
| `created_by` | AI Agent |

### Priority Classification

The agent classifies ticket priority based on the impact of the actual issue, not solely the category.

- **High:** Critical access problems, major network issues, or issues preventing important work.
- **Medium:** Problems affecting normal work where a workaround may exist.
- **Low:** Minor issues or non-urgent requests.

### SQLite Ticket Storage

- Uses the existing SQLite database infrastructure without introducing a second database.
- Stores tickets in a dedicated `tickets` table.
- Keeps the existing audit logging table and functionality completely separate and unchanged.
- Uses parameterized SQL queries and proper transaction handling.
- Preserves tickets across application restarts.

### Duplicate-Ticket Prevention

The agent is instructed not to create duplicate tickets repeatedly for the same unresolved issue within the same conversation.

Unique ID generation and database constraints should also prevent ticket ID collisions.

### Ticket Creation Failure Handling

The `create_ticket` tool returns the actual outcome of the SQLite database operation.

If the database write fails:

- The assistant must report the failure honestly.
- The assistant must not invent a ticket ID.
- The assistant must not claim that a ticket was created.
- The chatbot must not display a successful ticket confirmation.

### Example Ticket Confirmation

When a ticket is successfully created, the assistant displays:

> Your issue could not be resolved through the available troubleshooting steps. I've created an IT support ticket for you.

**Ticket ID:** IT-1001

**Category:** Network

**Priority:** High

**Status:** Open

The IT support team can now review your issue.