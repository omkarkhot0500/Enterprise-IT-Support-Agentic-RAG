Enterprise IT Support Agentic RAG CopilotAn end-to-end Forward Deployed Engineer (FDE) project that turns a notebook-style Agentic RAG workflow into a deployable internal product using LangGraph, FastAPI, Pinecone, Groq, Tavily, SQLite, HTML, CSS, and JavaScript, enhanced with Autonomous IT Support Ticket Creation.1. Business ProblemCustomerNovaRetail, a fictional 3,000-employee retail company.ProblemThe internal IT team maintains many documents: VPN instructions, password rules, MFA policy, software installation rules, laptop troubleshooting guides, and service-desk runbooks.Employees still create repetitive support tickets because:They do not know where the correct document is.Traditional keyword search returns too many results.A normal chatbot may hallucinate an answer.Internal documents can be incomplete or outdated.Some questions require current vendor information from the public web.At the same time, not every IT issue can be solved through self-service instructions alone. When troubleshooting steps fail and an employee's problem remains unresolved, the copilot must do more than answer IT questions—it must recognize when human intervention is required and escalate the issue by creating an IT support ticket.ExampleAn employee asks:“How do I connect to the company VPN from home?”The answer exists in the private company KB, so the system should not search the public internet.Another employee asks:“What is the latest Microsoft Teams outage guidance?”The internal KB may not contain current outage information. The system should recognize weak private evidence, use an external search, grade that evidence, and answer with an external-source warning.If an employee follows the provided VPN troubleshooting steps and replies that the issue still persists, the copilot should recognize that self-service troubleshooting did not resolve the problem and autonomously create an IT support ticket for human IT intervention.Business GoalBuild a secure IT Support Copilot that:Searches trusted private knowledge first.Checks whether retrieved evidence is good enough.Uses web search only when private knowledge is insufficient.Rewrites weak queries and retries.Generates grounded answers.Shows the decision path for transparency and debugging.Lets authorized staff add new company documents.Identifies unresolved employee issues and autonomously escalates them by creating IT support tickets in SQLite for human intervention.2. Why This Is an FDE ProjectA Forward Deployed Engineer does more than create an LLM notebook. The FDE must turn the customer's problem into a usable product.Customer Problem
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
This repository demonstrates each layer.3. Simple Architecture                   ┌─────────────────────┐
                   │   Employee / User   │
                   └──────────┬──────────┘
                              │
                              ▼
                   ┌─────────────────────┐
                   │ HTML/CSS/JavaScript │
                   │      Web UI         │
                   │ (Chat + Ticket Card)│
                   └──────────┬──────────┘
                              │ POST /api/chat
                              │ /api/tickets
                              ▼
                   ┌─────────────────────┐
                   │       FastAPI       │
                   └──────────┬──────────┘
                              │
              ┌───────────────┴───────────────┐
              │                               │
              ▼                               ▼
   ┌─────────────────────┐         ┌──────────────────────┐
   │     LangGraph       │         │  Ticket Management   │
   │ Agentic RAG Control │         │       Service        │
   └──────────┬──────────┘         └──────────┬───────────┘
              │                               │
     ┌────────┼────────┬────────────────┐     │
     │        │        │                │     │
     ▼        │        ▼                ▼     ▼
┌──────────┐  │  ┌───────────┐   ┌─────────────────┐
│Private KB│  │  │Tavily Web │   │ create_ticket   │
│ Pinecone │  │  │  Search   │   │      Tool       │
└────┬─────┘  │  └─────┬─────┘   └────────┬────────┘
     │        │        │                  │
     └────────┼────────┘                  │
              ▼                           │
     ┌────────────────┐                   │
     │ Groq LLM       │                   │
     │ Grounded Answer│                   │
     │ & Tool Routing │                   │
     └────────────────┘                   │
                                          ▼
                              ┌───────────────────────┐
                              │  Existing SQLite DB   │
                              │ ┌───────────────────┐ │
                              │ │ Audit Log Table   │ │
                              │ ├───────────────────┤ │
                              │ │ tickets Table     │ │
                              │ └───────────────────┘ │
                              └───────────────────────┘
When human IT support is required, the LangGraph agent invokes the create_ticket tool, which calls the Ticket Management Service to validate and persist the ticket in a separate tickets table inside the existing SQLite database (keeping existing audit logging separate and unchanged).4. Agentic RAG WorkflowThis follows the same core implementation pattern as the reference notebook, extended with LLM-driven autonomous ticket creation when troubleshooting fails.Employee Asks Question / Sends Message
   ↓
[1] Route Question
   ├── Greeting / simple chat ─────────────→ Direct Answer
   │
   └── IT support question
                ↓
[2] Retrieve from Private Pinecone KB
                ↓
[3] Grade Private Evidence
       ┌────────┴────────┐
       │                 │
     GOOD               WEAK
       │                 │
       ▼                 ▼
Generate Troubleshooting [4] Tavily Web Search
Response from KB              ↓
       │               [5] Grade Web Evidence
       │                 ┌────┴─────┐
       │                 │          │
       │               GOOD        WEAK
       │                 │          │
       │                 ▼          ▼
       │           Generate Web  [6] Rewrite Query
       │             Response         ↓
       │                 │      Retry Private KB
       │                 │            ↓
       │                 │     Max retry reached?
       │                 │            ↓
       │                 │   Insufficient Evidence
       └────────┬────────┴────────────┘
                ↓
   Employee Indicates Issue Status
                ↓
[7] Agent Evaluates Conversation
   ├── Issue resolved / informational ────→ Continue Normally (No Ticket)
   │
   └── Unresolved & human IT support required
                ↓
[8] Invoke create_ticket Tool
                ↓
   Extract & Validate Ticket Details
                ↓
   Save via Ticket Management Service in SQLite
                ↓
   Return Actual Ticket ID & DB Result
                ↓
   Display Ticket Confirmation in Chatbot
Why Agentic?Normal RAG does approximately this:Question → Retrieve → Generate
This project makes decisions:Question
 → Route
 → Retrieve
 → Evaluate evidence
 → Choose KB or Web
 → Rewrite if needed
 → Retry
 → Generate grounded answer
 → Evaluate whether issue is resolved or requires escalation
 → Invoke create_ticket only when human IT intervention is needed
The system therefore controls what to do next based on its current state. Ticket creation does not happen for every IT question—the LLM evaluates the conversation and decides when create_ticket should be invoked.5. Main Technology StackLayerTechnologyPurposeAgent workflowLangGraphStateful routing, conditional decisions, and create_ticket tool invocationLLMGroqRouting, grading, rewriting, answer generation, and ticket-escalation decisionsEmbeddingsHuggingFace all-MiniLM-L6-v2Local 384-dimensional embeddingsVector DBPineconePrivate enterprise knowledge baseExternal searchTavilyFallback when company KB is insufficientAPIFastAPIBackend, chat/ingestion REST endpoints, and ticket management endpoints (/api/tickets)Ticket serviceTicket Management ServiceValidation, unique ticket ID generation, and SQLite ticket CRUD operationsFrontendHTML/CSS/JavaScriptEmployee-facing chatbot interface and ticket confirmation displayAudit & PersistenceSQLiteExisting decision-path audit logging plus separate tickets table persistencePackagingDockerReproducible deployment6. Project StructureFDE_Agentic_RAG_IT_Copilot/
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
│   │   └── workflow.py            # Complete Agentic RAG graph + create_ticket tool
│   │
│   ├── services/
│   │   ├── audit.py               # SQLite query audit (kept separate and unchanged)
│   │   ├── ingestion.py           # PDF/TXT/MD/DOCX loading + chunking
│   │   └── <ticket_service>.py    # Ticket management service (verify exact filename in repo)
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
7. SetupStep 1 — Create virtual environmentpython -m venv venv
Windows:venv\Scripts\activate
macOS/Linux:source venv/bin/activate
Step 2 — Install dependenciespip install -r requirements.txt
Step 3 — Configure environmentCreate a .env file in the project root directory with the following variables:# LLM API Keys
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
ADMIN_API_KEY=change-me-in-production

# Application Settings
APP_ENV=development
Environment Variable ReferenceVariableDescriptionExampleRequiredGROQ_API_KEYAPI key for Groq LLM (routing, grading, generation)gsk_...✅ YesOPENAI_API_KEYAPI key for OpenAI (embeddings and fallback LLM)sk-...✅ YesTAVILY_API_KEYAPI key for Tavily web searchtvly-...✅ YesPINECONE_API_KEYAPI key for Pinecone vector databasepckey-...✅ YesPINECONE_INDEX_NAMEPinecone index namefde-it-support-rag⚠️ Optional (default: fde-it-support-rag)PINECONE_NAMESPACEPinecone namespace for document isolationcompany-it-kb⚠️ Optional (default: company-it-kb)GROQ_MODELGroq model identifieropenai/gpt-oss-20b⚠️ Optional (default: openai/gpt-oss-20b)OPENAI_MODELOpenAI model identifiergpt-4o-mini⚠️ Optional (default: gpt-4o-mini)EMBEDDING_MODELEmbedding model for vectorizationtext-embedding-3-small⚠️ Optional (default: text-embedding-3-small)ADMIN_API_KEYSecret key for admin endpoints (document ingestion)your-secure-key⚠️ Optional (default: change-me)APP_ENVApplication environmentdevelopment or production⚠️ Optional (default: development)⚠️ Important Security Notes:Never commit .env to version control. Add it to .gitignore.Change ADMIN_API_KEY to a secure random value in production.Use environment variables instead of hardcoding secrets.Restrict API key access to only the services that need them.Step 4 — Load sample company knowledgepython ingest_sample_kb.py
This demonstrates the RAG ingestion pipeline:Company Documents
   ↓
Load Documents
   ↓
Chunk Text
   ↓
HuggingFace Embeddings
   ↓
Pinecone Vector Database
Step 5 — Run the applicationpython run.py
Open:http://127.0.0.1:8000
FastAPI API docs:http://127.0.0.1:8000/docs
8. Classroom Demo ScenariosDemo A — Private KB SuccessAsk:How do I connect to the company VPN from home?Expected path:Router → KB
Private KB Retrieval
KB Grade → GOOD
Generate from Private KB
Teaching point:Trusted internal company knowledge is preferred. No public web call is necessary.Demo B — Company Policy QuestionAsk:Can IT support ask me to share my MFA code?The internal handbook says employees must never share passwords or MFA codes with support personnel.Expected path:Router → KB
Private KB Retrieval
KB Grade → GOOD
Private KB Answer
Teaching point:RAG allows the model to answer using company-specific information it was never trained on.Demo C — External / Current InformationAsk:What is the latest Microsoft Teams outage guidance?Expected path when internal documents do not answer it:Router → KB
Private KB Retrieval
KB Grade → WEAK
Tavily Search
Web Grade → GOOD
Web Answer
Teaching point:Agentic RAG can choose another information source rather than blindly answering from irrelevant vectors.Demo D — Query RewriteAsk a deliberately vague question such as:My work communication app is acting strange after the new update. What should I do?If both KB and first external retrieval are weak, the workflow can rewrite the query and retry.Teaching point:Retrieval failure does not immediately mean failure. An agent can improve the search query and try again while using a retry guard to avoid loops.Demo E — Direct ConversationAsk:Hello!Expected path:Router → DIRECT
Direct Answer
Teaching point:Not every message should trigger expensive vector search or web search.Demo F — Autonomous IT Ticket CreationExample ConversationEmployee:"My office VPN is not connecting. I restarted my laptop, but it still doesn't work."Assistant:Provides VPN troubleshooting instructions retrieved from the private knowledge base.Employee:"I followed all the steps, but my VPN is still not connecting."Expected BehaviorAgent recognizes that troubleshooting did not resolve the issue.Agent determines that human IT support is required.Agent invokes the create_ticket tool.Ticket details are extracted and validated.Ticket is stored in SQLite.A unique ticket ID is generated.Employee receives ticket confirmation.Example TicketTicket ID: IT-1001Category: NetworkPriority: HighStatus: OpenNote: Successfully resolved issues (where the employee confirms the troubleshooting steps fixed the problem) and normal informational questions must not generate tickets.9. Document Upload DemoThe sidebar contains Add Company Document.Use the ADMIN_API_KEY from .env.Upload one of:.pdf.txt.md.docxThe backend performs:Upload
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
This is useful in an FDE demonstration because the customer does not want to edit Python every time a new policy is published.10. API EndpointsGET /api/healthHealth check.POST /api/chatRequest:{
  "question": "How do I reset my company password?"
}
Response contains:{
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
POST /api/ingestProtected by the X-Admin-Key request header.Uploads a document and adds its chunks to Pinecone.Ticket Management EndpointsMethodEndpointDescriptionPOST/api/ticketsCreate a ticketGET/api/tickets/{ticket_id}Retrieve a ticket by IDGET/api/ticketsRetrieve all ticketsPOST /api/ticketsCreates a new IT support ticket using the shared ticket management service (the same service invoked by the LangGraph create_ticket tool).Request body fields (verify exact schema in your FastAPI route/model definition):issue: Short description of the employee's problem.category: Network, Hardware, Software, Account, or Other.priority: Low, Medium, or High.description: Detailed problem description, including troubleshooting already attempted.Response returns the persisted ticket record (ticket_id, issue, category, priority, description, status, created_at, created_by).GET /api/tickets/{ticket_id}Retrieves a specific ticket from SQLite by its unique ticket_id (e.g., IT-1001). Returns 404 if the ticket ID does not exist.GET /api/ticketsRetrieves all stored tickets from the SQLite tickets table.11. Autonomous IT Support Ticket CreationFeature OverviewThe Autonomous IT Support Ticket Creation feature enables the copilot to escalate unresolved employee IT problems when self-service troubleshooting is not enough. Instead of leaving an employee stuck after knowledge-base instructions fail, the LangGraph agent evaluates the conversation, calls the create_ticket tool when human IT intervention is needed, persists the ticket in SQLite, and returns the real ticket confirmation in the chatbot UI.Simulation Note: This is a simulated internal ticket management integration backed by SQLite—tickets are not delivered to an external third-party IT service desk.How Autonomous Ticket Creation WorksThe employee asks an IT question, and the existing Agentic RAG workflow retrieves troubleshooting steps from Pinecone (or Tavily if needed).The employee follows the steps and reports whether the issue is resolved.The LLM evaluates the conversation context and determines whether human IT intervention is required.When escalation is warranted, the agent invokes the create_ticket LangGraph tool with structured ticket details.The tool validates the inputs and calls the Python ticket management service directly (without making an internal HTTP call to FastAPI).The ticket management service generates a unique ticket_id and inserts a new row into the SQLite tickets table.The tool returns the actual database result, and the assistant displays the ticket confirmation and ID to the employee.When the Agent Creates TicketsThe agent should invoke create_ticket when:The employee explicitly states that the problem remains unresolved after attempting troubleshooting steps.The issue requires human IT intervention (e.g., hardware replacement, backend account/network provisioning, or persistent access failure).Available troubleshooting instructions cannot resolve the problem.The employee explicitly requests escalation to IT support.If key details are missing before creating a ticket, the agent asks the employee for clarification rather than inventing facts.When the Agent Must Not Create TicketsThe agent must not create tickets for:Greetings or casual/general conversations.Normal informational or policy questions.Issues that were successfully resolved through the provided troubleshooting steps.Every new IT question automatically (ticket creation is an LLM-driven escalation decision, not a hardcoded rule).Ticket Information and FieldsEach ticket stored in the tickets table contains:FieldDescriptionticket_idUnique ticket identifier (e.g., IT-1001)issueShort description of the employee's problemcategoryNetwork, Hardware, Software, Account, or OtherpriorityLow, Medium, or HighdescriptionDetailed problem description, including troubleshooting steps already attemptedstatusOpen, In Progress, or Resolved (defaults to Open)created_atTicket creation timestampcreated_byAI AgentPriority ClassificationThe agent classifies ticket priority based on the impact of the actual issue (not solely the category):High: Critical access problems, major network issues, or issues preventing important work.Medium: Problems affecting normal work where a workaround may exist.Low: Minor issues or non-urgent requests.SQLite Ticket StorageUses the existing SQLite database infrastructure without introducing a second database.Stores tickets in a dedicated tickets table.Keeps the existing audit logging table and app/services/audit.py logic completely separate and unchanged.Uses parameterized SQL queries and proper transaction handling so tickets persist across application restarts.Duplicate-Ticket PreventionThe agent is instructed not to create duplicate tickets repeatedly for the same unresolved issue within the same conversation, and unique ID generation prevents ticket_id collisions in SQLite.Ticket Creation Failure HandlingThe create_ticket tool always returns the actual outcome of the SQLite database operation.If the database write fails, the assistant must report the failure honestly to the employee and never invent a ticket ID or claim that a ticket was created.The chatbot UI only renders a ticket confirmation when ticket creation succeeds.Example Employee ConversationEmployee: "My office VPN is not connecting. I restarted my laptop, but it still doesn't work."Assistant: Provides the company VPN troubleshooting instructions from the private knowledge base.Employee: "I followed those steps, but the VPN is still not connecting."Example Ticket Confirmation"Your issue could not be resolved through the available troubleshooting steps. I've created an IT support ticket for you.Ticket ID: IT-1001Category: NetworkPriority: HighStatus: OpenThe IT support team can now review your issue."