
# MeetFlow AI

### Agentic Email Intelligence & Autonomous Meeting Scheduling Platform

MeetFlow AI is a multi-tenant, human-in-the-loop AI assistant that transforms email conversations into actionable meeting workflows.

It reads incoming emails, understands meeting requests, retrieves relevant context using RAG, checks calendar availability, proposes suitable meeting times, negotiates with participants through email, and schedules meetings after explicit user approval.

Instead of relying on a single LLM prompt, MeetFlow AI uses **LangGraph to orchestrate specialized agents and deterministic backend services**.

> **Core principle:** AI handles understanding and reasoning. Deterministic services handle scheduling and external actions. The user retains control over every important action.

---

# 1. What Problem Does MeetFlow AI Solve?

People frequently receive emails involving:

- Interview invitations and scheduling requests.
- Meeting requests from colleagues and managers.
- HR interview coordination with multiple interviewers.
- Rescheduling and cancellation requests.
- Follow-up emails and meeting confirmations.
- Requests that require information from resumes, job descriptions, or company documents.

Handling these emails manually requires switching between email, calendars, documents, and scheduling tools.

MeetFlow AI brings these workflows together.

### Example

A recruiter sends:

**Subject:** Technical Interview Invitation – AI Engineer

**Email:**

> Hello,
>
> We would like to schedule a 45-minute technical interview for the AI Engineer position.
>
> We are available on Monday between 10 AM and 4 PM.
>
> Please let us know your availability.

MeetFlow AI:

1. Reads and classifies the email.
2. Extracts the role, duration, date, and available time window.
3. Retrieves relevant information from the user's resume or knowledge documents.
4. Checks the user's Google Calendar.
5. Identifies available time slots.
6. Generates a contextual email reply.
7. Displays the proposed action for user approval.
8. Sends the approved email.
9. Creates the calendar event.
10. Verifies that the event and email were successfully created.

---

# 2. Technology Stack

| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | Next.js, TypeScript | Dashboard and user interaction |
| Styling | Tailwind CSS | UI and responsive design |
| Backend | Python, FastAPI | APIs and business logic |
| Agent orchestration | LangGraph | Agent execution and workflow state |
| LLM | Groq | Email understanding and language reasoning |
| Validation | Pydantic | Structured data validation |
| Main database | PostgreSQL | Users, organizations, emails and workflows |
| Vector database | Qdrant | Knowledge embeddings and retrieval |
| Job queue | Redis + RQ | Background task processing |
| ORM / persistence | SQLAlchemy | Relational database access |
| Migrations | Alembic | Database schema management |
| Authentication | JWT | User authentication |
| Integrations | Gmail API, Google Calendar API | Email and calendar operations |
| Encryption | Fernet | OAuth token encryption |
| Infrastructure | Docker Compose | Local multi-service environment |

---

# 3. High-Level System Architecture

MeetFlow AI follows a layered architecture.

The frontend communicates with the FastAPI backend. The backend manages authentication, database access, integrations, background jobs, and LangGraph workflows.

LangGraph coordinates the specialized agents while individual services perform their specific responsibilities.

```mermaid
flowchart TB
    U["User"]
    UI["Next.js Frontend"]

    subgraph BACKEND["FastAPI Backend"]
        API["API Routers"]
        AUTH["Authentication & RBAC"]
        SERVICE["Business Services"]
        RUNNER["Workflow Runner"]
        GRAPH["LangGraph Orchestrator"]

        subgraph AGENTS["Specialized Agent Nodes"]
            EI["Email Intelligence"]
            SUP["Supervisor"]
            RAG["RAG Research"]
            SCH["Scheduling Subgraph"]
            NEG["Negotiation"]
            COM["Communication"]
            PREP["Interview Preparation"]
            APPROVAL["Approval"]
            ACTION["Action Execution"]
            VERIFY["Verification"]
        end
    end

    subgraph INFRA["Docker Infrastructure"]
        PG[("PostgreSQL")]
        Q[("Qdrant")]
        R[("Redis")]
        W["RQ Worker"]
    end

    subgraph EXTERNAL["External Providers"]
        GMAIL["Gmail API"]
        CAL["Google Calendar API"]
        GROQ["Groq LLM"]
    end

    U --> UI
    UI --> API
    API --> AUTH
    AUTH --> SERVICE
    SERVICE --> RUNNER
    RUNNER --> GRAPH

    GRAPH --> EI
    EI --> SUP
    SUP --> RAG
    SUP --> COM
    RAG --> SCH
    SCH --> NEG
    NEG --> COM
    COM --> APPROVAL
    APPROVAL --> ACTION
    ACTION --> VERIFY

    EI --> GROQ
    NEG --> GROQ
    COM --> GROQ
    PREP --> GROQ

    SERVICE --> PG
    SERVICE --> Q
    SERVICE --> R
    R --> W
    W --> RUNNER

    SERVICE --> GMAIL
    SERVICE --> CAL
    VERIFY --> PG
```

### Responsibilities of each layer

**Frontend**
- Displays inbox, meetings, approvals, knowledge documents, and workflow history.
- Allows users to inspect agent decisions.
- Provides editable email drafts.
- Collects explicit approval or rejection.

**API layer**
- Exposes REST endpoints.
- Validates incoming requests.
- Enforces authentication and organization-level permissions.
- Starts workflows and returns results.

**Agent orchestration layer**
- Controls the order in which agents execute.
- Maintains shared workflow state.
- Handles conditional routing, retries, interruptions, and resumption.

**Service layer**
- Communicates with Gmail and Google Calendar.
- Performs database operations.
- Handles scheduling calculations and external actions.
- Manages encryption and background tasks.

**Infrastructure layer**
- PostgreSQL stores relational application data.
- Qdrant stores vector representations of knowledge documents.
- Redis manages queued background jobs.
- RQ workers process queued tasks.

---

# 4. Why LangGraph?

A normal LLM call is generally a request-response operation:

```text
User Input
    |
    v
LLM
    |
    v
Response
```

This is insufficient for a meeting automation platform.

MeetFlow AI must perform multiple dependent operations, maintain state, handle failures, wait for human approval, and resume workflows when an external party replies.

For example:

- What if the requested time is unavailable?
- What if the recruiter proposes another time?
- What if the user rejects the generated email?
- What if the application restarts while waiting for approval?
- What if the calendar event is created but email delivery fails?

These are workflow orchestration problems, not simply prompt-engineering problems.

### Why LangGraph fits this application

LangGraph provides:

1. **Stateful execution:** Agents share a common workflow state.
2. **Conditional routing:** Different email types follow different paths.
3. **Subgraphs:** Complex tasks such as scheduling can be grouped.
4. **Human-in-the-loop:** Execution can pause until approval.
5. **Persistence:** Checkpoints allow workflows to resume.
6. **Loops:** Negotiation can continue when a proposed time is rejected.
7. **Error handling:** Failed operations can route to retry or human intervention.

### Traditional LLM chain vs LangGraph

| Capability | Basic LLM Chain | LangGraph |
|---|---|---|
| Single prompt response | Yes | Yes |
| Multiple specialized agents | Limited | Yes |
| Conditional routing | Usually custom | Built-in graph routing |
| Shared workflow state | Custom implementation | StateGraph |
| Human approval interruption | Custom implementation | Interrupt mechanism |
| Workflow resumption | Custom implementation | Checkpoint-based |
| Negotiation loops | Custom implementation | Graph cycles |
| Complex multi-step workflows | Difficult to manage | Designed for this |

**Important:** LangGraph does not replace the backend, database, or business logic. It orchestrates the execution of the application’s agents and services.

---

# 5. LangGraph Agent Architecture

The workflow is built using specialized nodes instead of one large agent.

Each node has a specific responsibility.

```mermaid
flowchart TD
    START([START])

    EI["1. Email Intelligence"]
    SUP["2. Supervisor"]
    RAG["3. RAG Research"]
    SCHED["4. Scheduling Subgraph"]
    NEG["5. Negotiation"]
    COMM["6. Communication"]

    APPROVAL["7. Human Approval"]
    ACTION["8. Action Execution"]
    VERIFY["9. Verification"]
    PREP["10. Interview Preparation"]

    WAIT["Wait for External Reply"]
    END([END])

    START --> EI
    EI --> SUP

    SUP -->|Meeting / Interview| RAG
    SUP -->|Cancellation / Follow-up| COMM
    SUP -->|Not actionable| END

    RAG --> SCHED
    SCHED --> NEG
    NEG --> COMM

    COMM --> APPROVAL

    APPROVAL -->|Rejected| END
    APPROVAL -->|Approved| ACTION

    ACTION --> VERIFY

    VERIFY -->|Conflict| SCHED
    VERIFY -->|Failed / Human Required| END
    VERIFY -->|Meeting proposal sent| WAIT
    VERIFY -->|Interview booked| PREP

    WAIT -->|Reply detected| NEG
    PREP --> END
```

## 5.1 Email Intelligence Agent

**Purpose:** Understand incoming emails and extract structured information.

Input:

- Email subject.
- Email body.
- Sender.
- Thread information.
- Received timestamp.

Processing:

1. Receives email content.
2. Uses Groq for structured extraction when enabled.
3. Validates the response using Pydantic.
4. Falls back to regex and date-parsing rules when appropriate.
5. Identifies the email intent.

Example structured output:

```json
{
  "intent": "interview_request",
  "role": "AI Engineer",
  "duration_minutes": 45,
  "requested_date": "2026-12-21",
  "start_time": "10:00",
  "end_time": "16:00",
  "timezone": "Asia/Kolkata",
  "topics": [
    "Python",
    "FastAPI",
    "Generative AI",
    "RAG"
  ]
}
```

Possible intents include:

- Interview request.
- Meeting request.
- Rescheduling.
- Cancellation.
- Confirmation.
- Follow-up.
- General email.

**LLM usage:** Groq JSON extraction, with deterministic fallback rules.

## 5.2 Supervisor Agent

**Purpose:** Decide which workflow should execute next.

The supervisor uses deterministic routing based on the extracted intent and current state.

Example:

```python
if state["intent"] in ["interview_request", "meeting_request"]:
    return "rag_research"

elif state["intent"] in ["cancellation", "follow_up"]:
    return "communication"

else:
    return END
```

The supervisor does not need an LLM for every decision.

Using deterministic routing makes the workflow easier to test and control.

## 5.3 RAG Research Agent

**Purpose:** Retrieve relevant information from the user's uploaded documents.

Possible knowledge sources:

- Resume.
- Job description.
- Interview preparation documents.
- Company policies.
- Meeting guidelines.
- Organization knowledge documents.

### RAG architecture

```mermaid
flowchart TD
    DOC["Uploaded PDF / Document"]
    EXTRACT["Document Text Extraction"]
    CHUNK["Text Chunking"]
    EMBED["Embedding Generation"]
    STORE[("Qdrant Vector Database")]

    QUERY["Workflow Query"]
    QEMBED["Query Embedding"]
    SEARCH["Similarity Search"]
    FILTER["Organization & Visibility Filter"]
    CONTEXT["Relevant Context"]
    NEXT["Agent Workflow"]

    DOC --> EXTRACT
    EXTRACT --> CHUNK
    CHUNK --> EMBED
    EMBED --> STORE

    QUERY --> QEMBED
    QEMBED --> SEARCH
    STORE --> SEARCH
    SEARCH --> FILTER
    FILTER --> CONTEXT
    CONTEXT --> NEXT
```

### How retrieval works

1. User uploads a document.
2. Backend extracts its text.
3. Text is divided into smaller chunks.
4. An embedding is generated for each chunk.
5. Chunks and metadata are stored in Qdrant.
6. During a workflow, a query is generated.
7. Qdrant retrieves relevant chunks.
8. Results are filtered according to organization and visibility permissions.
9. Relevant excerpts are added to the workflow context.

Example:

A recruiter requests an AI Engineer interview.

MeetFlow AI retrieves relevant resume information about Python, FastAPI, RAG, and GenAI to help prepare interview context.

**Embedding note:** The default `hash` backend is an offline lexical hash representation, not a semantic language-model embedding. `fastembed` is available as an optional semantic embedding backend but has not yet been verified in the deployment environment.

## 5.4 Scheduling Subgraph

**Purpose:** Find available meeting slots using deterministic scheduling logic.

Scheduling is deliberately not delegated to an LLM.

Why?

An LLM can suggest a time, but it should not be trusted to calculate calendar conflicts or guarantee that a slot is available.

The scheduling subgraph performs:

1. Availability collection.
2. Busy interval merging.
3. Working-hours filtering.
4. Duration validation.
5. Conflict detection.
6. Free-slot generation.
7. Slot selection.

```mermaid
flowchart TD
    INPUT["Requested Date, Duration & Time Window"]
    AVAIL["Gather Calendar Availability"]
    BUSY["Collect Busy Intervals"]
    MERGE["Merge Overlapping Busy Intervals"]
    WORK["Apply Working Hours"]
    FREE["Calculate Free Intervals"]
    CHECK["Validate Duration & Constraints"]
    RESULT["Return Available Slots"]

    INPUT --> AVAIL
    AVAIL --> BUSY
    BUSY --> MERGE
    MERGE --> WORK
    WORK --> FREE
    FREE --> CHECK
    CHECK --> RESULT
```

Example:

Requested window: 10 AM–4 PM.

Existing busy intervals:

- 11 AM–12 PM.
- 2 PM–3 PM.

Potential available intervals:

- 10 AM–11 AM.
- 12 PM–2 PM.
- 3 PM–4 PM.

For a 45-minute meeting, the scheduling service can identify suitable slots within these intervals.

The final slot must be checked again immediately before booking because calendar availability can change.

## 5.5 Negotiation Agent

**Purpose:** Handle counter-proposals and responses from the other party.

Example:

```text
Recruiter:
Can we schedule the interview at 11 AM?

MeetFlow:
11 AM conflicts with an existing calendar event.
Would 12:30 PM work instead?

Recruiter:
12:30 PM works for me.

MeetFlow:
The proposed time is ready for confirmation.
```

The negotiation node:

- Interprets incoming replies.
- Detects acceptance or rejection.
- Extracts alternative dates and times.
- Routes counter-proposals back to scheduling.
- Limits negotiation rounds to prevent endless loops.

Groq or deterministic rules may be used for reply interpretation.

## 5.6 Communication Agent

**Purpose:** Generate context-aware email drafts.

It can generate:

- Initial meeting proposals.
- Interview scheduling replies.
- Alternative time proposals.
- Confirmation messages.
- Cancellation messages.
- Follow-up messages.

Templates provide a controlled structure. Groq may polish the language while preserving the actual scheduling information.

**Important:** The communication agent prepares a draft. It does not independently send emails.

## 5.7 Human Approval Node

**Purpose:** Ensure that important external actions are authorized by the user.

Before sending an email or creating or deleting a calendar event, the workflow pauses.

```mermaid
flowchart TD
    DRAFT["Generated Email / Calendar Action"]
    PAUSE["Workflow Paused"]
    UI["Approval Center"]
    DECISION{"User Decision"}

    REJECT["Reject Action"]
    EDIT["Edit Draft"]
    APPROVE["Approve Action"]
    EXEC["Execute Approved Action"]

    DRAFT --> PAUSE
    PAUSE --> UI
    UI --> DECISION

    DECISION -->|Reject| REJECT
    DECISION -->|Edit| EDIT
    EDIT --> UI
    DECISION -->|Approve| APPROVE
    APPROVE --> EXEC
```

The user can:

- Review the generated email.
- Edit the email content.
- Approve the action.
- Reject the action.

Rejected workflows execute no approved external action.

Duplicate approvals are prevented using approval and action state checks.

## 5.8 Action Agent

**Purpose:** Execute approved operations.

Possible operations:

- Send an email through Gmail.
- Create a Google Calendar event.
- Delete an event when explicitly approved.

Important implementation mechanisms:

- Idempotency keys.
- Action logs.
- Pre-booking conflict re-check.
- Retry handling.
- External provider error handling.

Idempotency helps prevent the same approved operation from being executed twice.

## 5.9 Verification Agent

**Purpose:** Confirm that an external operation actually succeeded.

After execution:

1. Re-read the created calendar event.
2. Verify the sent email where supported.
3. Check whether a conflict occurred.
4. Update the workflow status.
5. Route failures to an appropriate recovery path.

The workflow should not mark a meeting as successfully booked merely because an API request was attempted.

## 5.10 Interview Preparation Agent

**Purpose:** Prepare contextual interview information after a successful interview booking.

It can use:

- Resume excerpts.
- Job description.
- Retrieved knowledge.
- Extracted interview topics.

It produces relevant preparation context and skill-overlap information.

---

# 6. Shared LangGraph Workflow State

Agents do not operate as unrelated functions. They exchange information through a shared workflow state.

A simplified conceptual representation:

```python
from typing import TypedDict, Any

class MeetFlowState(TypedDict, total=False):

    # Identity
    org_id: str
    user_id: str
    workflow_id: str

    # Email information
    email_id: str
    thread_id: str
    sender: str
    subject: str
    email_body: str

    # Understanding
    intent: str
    extracted_data: dict

    # RAG context
    retrieved_context: list

    # Scheduling
    requested_duration: int
    availability: list
    candidate_slots: list
    selected_slot: dict

    # Negotiation
    negotiation_round: int
    counter_proposal: dict

    # Communication
    email_draft: str

    # Approval
    approval_status: str

    # Actions
    action_results: list
    verification_status: str

    # Workflow management
    status: str
    errors: list
```

This is an explanatory schema, not a claim that the actual project uses these exact field names.

### How state moves

```text
Email Intelligence
       |
       v
Extracted Email Information
       |
       v
Supervisor
       |
       v
RAG Context
       |
       v
Scheduling Results
       |
       v
Negotiation Result
       |
       v
Email Draft
       |
       v
Approval Status
       |
       v
Action Result
       |
       v
Verification Result
```

Each node reads the information it needs and returns updates to the shared state.

---

# 7. Workflow Persistence and Resumption

A meeting workflow may not finish in a single execution.

For example, the application may wait several hours for user approval or for the recruiter to respond.

LangGraph checkpoints help preserve workflow state.

### Example lifecycle

```mermaid
sequenceDiagram
    participant U as User
    participant API as FastAPI
    participant LG as LangGraph
    participant DB as PostgreSQL Checkpointer
    participant UI as Frontend

    U->>API: Process email
    API->>LG: Start workflow
    LG->>DB: Save checkpoint
    LG->>LG: Analyze and schedule
    LG->>DB: Save workflow state
    LG-->>UI: Approval required
    U->>UI: Review and approve
    UI->>API: Submit approval
    API->>LG: Resume workflow
    LG->>DB: Load checkpoint
    LG->>LG: Execute approved action
    LG->>DB: Save final state
    LG-->>UI: Workflow completed
```

A persistent checkpointer can allow a workflow to resume after an application restart, provided that the checkpoint storage and workflow configuration are correctly deployed.

In Docker, the intended checkpointer is PostgreSQL. The local non-Docker setup uses SQLite.

**Deployment verification is still required** for the PostgreSQL checkpointer and Redis/RQ execution path.

---

# 8. Backend Architecture

The FastAPI backend is responsible for exposing application APIs and coordinating the underlying services.

```mermaid
flowchart TD
    CLIENT["Next.js Client"]

    subgraph API["FastAPI API Layer"]
        AUTH["Auth Router"]
        INBOX["Inbox Router"]
        WORKFLOW["Workflow Router"]
        APPROVAL["Approval Router"]
        MEETINGS["Meetings Router"]
        KNOWLEDGE["Knowledge Router"]
        SETTINGS["Settings Router"]
    end

    subgraph BUSINESS["Business & Service Layer"]
        AUTH_SERVICE["Authentication Service"]
        EMAIL_SERVICE["Email Provider Service"]
        CAL_SERVICE["Calendar Service"]
        RAG_SERVICE["RAG Service"]
        SLOT_SERVICE["Scheduling Service"]
        WORKFLOW_SERVICE["Workflow Runner"]
        TOKEN_SERVICE["Token Encryption Service"]
    end

    subgraph DATA["Persistence Layer"]
        ORM["SQLAlchemy"]
        PG[("PostgreSQL")]
        Q[("Qdrant")]
        REDIS[("Redis")]
    end

    subgraph AGENT["Agent Layer"]
        GRAPH["LangGraph"]
        NODES["Agent Nodes"]
    end

    subgraph PROVIDERS["External Providers"]
        GOOGLE["Google APIs"]
        GROQ["Groq API"]
    end

    CLIENT --> API
    AUTH --> AUTH_SERVICE
    INBOX --> EMAIL_SERVICE
    WORKFLOW --> WORKFLOW_SERVICE
    APPROVAL --> WORKFLOW_SERVICE
    MEETINGS --> CAL_SERVICE
    KNOWLEDGE --> RAG_SERVICE
    SETTINGS --> TOKEN_SERVICE

    WORKFLOW_SERVICE --> GRAPH
    GRAPH --> NODES
    NODES --> SLOT_SERVICE
    NODES --> RAG_SERVICE
    NODES --> GROQ

    EMAIL_SERVICE --> GOOGLE
    CAL_SERVICE --> GOOGLE

    BUSINESS --> ORM
    ORM --> PG
    RAG_SERVICE --> Q
    WORKFLOW_SERVICE --> REDIS
```

### Backend responsibilities

| Component | Responsibility |
|---|---|
| Routers | HTTP endpoints and request handling |
| Authentication | JWT validation and role checks |
| Services | Business operations and integrations |
| Agent nodes | Individual LangGraph tasks |
| Graph | Workflow orchestration |
| Runner | Starts, resumes and manages workflows |
| ORM | Database interaction |
| Migrations | Schema evolution |
| Providers | Gmail and Calendar API integration |
| RAG module | Document processing and retrieval |
| Scheduling module | Conflict-free slot calculation |

### Suggested source layout

```text
backend/
│
├── app/
│   ├── main.py
│   │
│   ├── agents/
│   │   ├── graph.py
│   │   ├── nodes.py
│   │   ├── runner.py
│   │   └── state.py
│   │
│   ├── routers/
│   │   ├── auth.py
│   │   ├── inbox.py
│   │   ├── workflows.py
│   │   ├── approvals.py
│   │   ├── meetings.py
│   │   ├── knowledge.py
│   │   └── settings.py
│   │
│   ├── services/
│   │   ├── email_service.py
│   │   ├── calendar_service.py
│   │   ├── scheduling_service.py
│   │   ├── encryption_service.py
│   │   └── workflow_service.py
│   │
│   ├── database/
│   ├── models/
│   ├── schemas/
│   ├── integrations/
│   ├── rag.py
│   ├── providers.py
│   ├── slots.py
│   └── config.py
│
├── migrations/
├── tests/
├── requirements.txt
└── Dockerfile
```

Refer to the actual repository for the definitive module names and paths.

---

# 9. Database Architecture

MeetFlow AI uses different storage systems because each has a different responsibility.

```mermaid
flowchart TB
    APP["FastAPI Application"]

    APP --> PG[("PostgreSQL")]
    APP --> Q[("Qdrant")]
    APP --> R[("Redis")]

    PG --> USERS["Users & Organizations"]
    PG --> EMAILS["Emails & Threads"]
    PG --> WF["Workflow State & Checkpoints"]
    PG --> APPROVALS["Approvals & Action Logs"]
    PG --> TOKENS["Encrypted OAuth Tokens"]

    Q --> DOCS["Document Chunks"]
    Q --> VECTORS["Vector Representations"]
    Q --> META["Organization & Visibility Metadata"]

    R --> JOBS["Background Job Queue"]
    R --> STATUS["Job Processing State"]
```

## PostgreSQL

PostgreSQL is the primary relational database.

It is intended to store:

- User accounts.
- Organizations.
- Memberships and roles.
- Emails and thread metadata.
- Workflow records.
- Approval records.
- Meeting information.
- Encrypted Google OAuth tokens.
- Action logs.
- LangGraph checkpoints.

## Qdrant

Qdrant is the vector database for retrieval.

It stores:

- Document chunks.
- Embeddings.
- Document metadata.
- Organization identifiers.
- Visibility information.

It allows the RAG service to retrieve relevant knowledge while applying tenant and visibility filters.

## Redis

Redis is used as the background job queue infrastructure.

RQ workers consume queued jobs and process them outside the main request lifecycle.

Examples of potential background tasks:

- Inbox synchronization.
- Workflow processing.
- Document ingestion.
- Other long-running operations.

Redis is not the primary permanent database for user information.

---

# 10. Docker Architecture

Docker Compose provides a local environment containing all required application services.

```mermaid
flowchart TB
    USER["Developer / Browser"]

    subgraph COMPOSE["Docker Compose Environment"]
        FRONT["Frontend Container<br/>Next.js :3000"]
        BACK["Backend Container<br/>FastAPI :8000"]
        WORKER["Worker Container<br/>RQ Worker"]

        POSTGRES[("PostgreSQL :5432")]
        REDIS[("Redis :6379")]
        QDRANT[("Qdrant :6333")]
    end

    USER --> FRONT
    FRONT --> BACK

    BACK --> POSTGRES
    BACK --> REDIS
    BACK --> QDRANT

    REDIS --> WORKER
    WORKER --> BACK
    WORKER --> POSTGRES
    WORKER --> QDRANT
```

### Container responsibilities

| Container | Responsibility |
|---|---|
| frontend | Serves the Next.js interface |
| backend | Runs FastAPI and application APIs |
| worker | Processes RQ background jobs |
| postgres | Stores relational data and intended workflow checkpoints |
| redis | Manages the job queue |
| qdrant | Stores document vectors and metadata |

### Docker networking

Inside Docker Compose, services communicate using their service names.

For example:

```env
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@postgres:5432/meetflow

REDIS_URL=redis://redis:6379/0

QDRANT_URL=http://qdrant:6333
```

The host machine can access exposed services using localhost, while containers use internal service names.

### Persistent storage

Docker containers are replaceable. Important data should live in persistent volumes.

Expected persistence configuration:

```yaml
services:
  postgres:
    volumes:
      - postgres_data:/var/lib/postgresql/data

  qdrant:
    volumes:
      - qdrant_data:/qdrant/storage

volumes:
  postgres_data:
  qdrant_data:
```

This is an illustrative configuration. Confirm the actual `docker-compose.yml` before assuming these volumes exist.

Redis persistence depends on its configured volume and persistence policy.

> Do not use `docker compose down -v` unless you intentionally want to delete the associated volumes and their stored data.

---

# 11. Complete User Flow

This section explains what a user experiences from registration to meeting completion.

```mermaid
flowchart TD
    START([Open MeetFlow AI])

    REGISTER["Register / Login"]
    ORG["Create or Join Organization"]
    SETTINGS["Configure Account & Integrations"]
    CONNECT["Connect Google Account"]
    INBOX["Open Inbox"]
    SYNC["Sync Inbox"]
    SELECT["Select Email"]
    PROCESS["Run Agent"]
    ANALYZE["Understand Email"]
    RAG["Retrieve Knowledge"]
    SCHEDULE["Check Calendar Availability"]
    NEGOTIATE["Generate Scheduling Proposal"]
    APPROVAL["Review in Approval Center"]

    DECISION{"User Approval?"}
    REJECT["Reject / Stop"]
    EDIT["Edit Draft"]
    EXECUTE["Send Email / Create Event"]
    VERIFY["Verify External Action"]
    SUCCESS["View Meeting & Workflow History"]

    START --> REGISTER
    REGISTER --> ORG
    ORG --> SETTINGS
    SETTINGS --> CONNECT
    CONNECT --> INBOX
    INBOX --> SYNC
    SYNC --> SELECT
    SELECT --> PROCESS
    PROCESS --> ANALYZE
    ANALYZE --> RAG
    RAG --> SCHEDULE
    SCHEDULE --> NEGOTIATE
    NEGOTIATE --> APPROVAL
    APPROVAL --> DECISION

    DECISION -->|Reject| REJECT
    DECISION -->|Edit| EDIT
    EDIT --> APPROVAL
    DECISION -->|Approve| EXECUTE
    EXECUTE --> VERIFY
    VERIFY --> SUCCESS
```

### Detailed user journey

**Step 1 — Registration**

The user creates an account and organization.

**Step 2 — Google connection**

The user connects Gmail and Google Calendar using OAuth.

**Step 3 — Inbox synchronization**

MeetFlow retrieves permitted email information and stores the relevant data.

**Step 4 — Email processing**

The user chooses an email and starts the agent workflow.

**Step 5 — AI understanding**

The Email Intelligence node identifies the intent and extracts meeting information.

**Step 6 — Knowledge retrieval**

The RAG node retrieves relevant documents and context.

**Step 7 — Availability calculation**

The scheduling service checks calendar availability and calculates suitable time slots.

**Step 8 — Negotiation**

The system prepares a proposal or interprets a counter-proposal.

**Step 9 — Approval**

The user reviews the proposed email and calendar operation.

**Step 10 — Execution**

After approval, the action service communicates with the external providers.

**Step 11 — Verification**

The application checks the result and updates workflow history.

**Step 12 — Dashboard**

The user can inspect upcoming meetings, completed workflows, and action history.

---

# 12. Multi-Tenant Architecture & Security

MeetFlow AI is designed for multiple organizations to use the same application without accessing one another's private information.

### Tenant isolation

```mermaid
flowchart TB
    APP["MeetFlow AI"]

    APP --> ORG1["Organization A"]
    APP --> ORG2["Organization B"]

    ORG1 --> UA["User A"]
    ORG1 --> HA["HR / Admin A"]

    ORG2 --> UB["User B"]
    ORG2 --> HB["HR / Admin B"]

    UA --> DA["Organization A Data"]
    HA --> DA

    UB --> DB["Organization B Data"]
    HB --> DB
```

Every relevant database record is associated with an `org_id`.

Queries must enforce organization-level filtering.

### Document visibility

| Visibility | Access |
|---|---|
| private | Document owner |
| hr | HR and administrators |
| org | Members of the organization |

Qdrant retrieval applies organization and visibility filters.

### Security mechanisms

- JWT-based authentication.
- Role-based authorization.
- Organization-level data isolation.
- Fernet-encrypted OAuth tokens.
- Human approval before external actions.
- Action idempotency.
- Validation of incoming requests.
- Protected API routes.

### Important security considerations

Before public production deployment:

- Use a strong, unique JWT secret.
- Set a valid Fernet encryption key.
- Never commit `.env` files or credentials.
- Restrict CORS to trusted frontend origins.
- Configure secure cookie/token handling where applicable.
- Add API rate limiting.
- Review OAuth scopes and Google verification requirements.
- Use HTTPS.
- Review logging to avoid exposing email content or credentials.

---

# 13. Installation and Local Development

## Prerequisites

Install:

- Docker Desktop.
- Git.
- A modern browser.
- Google Cloud account if testing real Gmail and Calendar integration.
- Groq API key if using real LLM responses.

## Clone the repository

```bash
git clone <YOUR_REPOSITORY_URL>
cd meetflow
```

## Configure environment variables

Create the root `.env` file using the provided example:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Configure the required values in `.env`.

Typical configuration:

```env
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@postgres:5432/meetflow

REDIS_URL=redis://redis:6379/0

QDRANT_URL=http://qdrant:6333

MOCK_MODE=false
INLINE_JOBS=false

JWT_SECRET=replace_with_a_strong_random_secret

ENCRYPTION_KEY=your_valid_fernet_key

GROQ_API_KEY=your_groq_api_key

GOOGLE_CLIENT_ID=your_google_client_id
GOOGLE_CLIENT_SECRET=your_google_client_secret

GOOGLE_REDIRECT_URI=http://localhost:8000/api/integrations/google/callback

FRONTEND_URL=http://localhost:3000
```

Use the actual variable names and required values defined in `.env.example` and the Docker Compose configuration.

Do not commit this file.

## Start the complete application

```bash
docker compose up --build -d
```

## Check running containers

```bash
docker compose ps
```

## View backend logs

```bash
docker compose logs -f backend
```

## View worker logs

```bash
docker compose logs -f worker
```

## Check PostgreSQL

```bash
docker compose exec postgres pg_isready
```

## Check Redis

```bash
docker compose exec redis redis-cli ping
```

Expected response:

```text
PONG
```

## Access the application

| Component | URL |
|---|---|
| Frontend | http://localhost:3000 |
| FastAPI documentation | http://localhost:8000/docs |
| Qdrant dashboard/API | http://localhost:6333 |

The Qdrant endpoint may return an API response rather than a graphical dashboard.

---

# 14. Google OAuth Integration

To use real Gmail and Calendar operations:

1. Open Google Cloud Console.
2. Create or select a project.
3. Enable Gmail API.
4. Enable Google Calendar API.
5. Create an OAuth Client ID.
6. Select Web Application.
7. Configure the authorized redirect URI.

```text
http://localhost:8000/api/integrations/google/callback
```

Required scopes:

```text
gmail.readonly
gmail.send
calendar.events
calendar.freebusy
openid
email
```

Then:

1. Add the OAuth credentials to the environment.
2. Start MeetFlow AI.
3. Open Settings.
4. Select Connect Google.
5. Complete the Google consent process.

OAuth tokens are intended to be encrypted before database storage.

### OAuth development limitations

When the OAuth application is in Testing mode, only configured test users can connect.

Google OAuth testing and production verification requirements depend on the scopes and application configuration. Some refresh tokens issued in testing mode may expire after seven days.

A publicly accessible application using sensitive Gmail permissions may require Google's verification process.

---

# 15. Demo Mode

MeetFlow AI supports a demo mode.

```env
MOCK_MODE=true
```

In demo mode, users without a connected Google account can use a DB-backed mock mailbox and calendar.

Demo records are labelled:

```text
[DEMO]
```

This allows users to understand the application without connecting real accounts.

For real provider operations:

```env
MOCK_MODE=false
```

Ensure Google OAuth is configured before using real integrations.

---

# 16. Testing

The project includes 11 development tests.

The reported development test coverage includes:

| Area | Tested behavior |
|---|---|
| Scheduling | Slot calculation and conflicts |
| Authentication | Authentication and role checks |
| RAG | Document permission checks |
| Tenant isolation | Organization-level access restrictions |
| Approval | Approval gating |
| Workflows | End-to-end workflow behavior |
| Negotiation | Counter-proposal handling |
| Resumption | Wait and resume behavior |
| Cancellation | Cancellation workflows |
| HR scheduling | Multi-interviewer scheduling |

Run tests from the backend directory:

```bash
cd backend
pytest -q
```

Build the frontend:

```bash
cd frontend
npm install
npm run build
```

### Verification status

The following were reported as verified in development:

- 11 backend tests passing.
- Alembic migration.
- Live server smoke test.
- Frontend production build and type checking.

The following still require verification in an actual Docker environment:

- Full Docker Compose startup.
- PostgreSQL-backed LangGraph checkpointer.
- Redis/RQ background worker execution.
- Real Gmail API calls.
- Real Google Calendar operations.
- Google OAuth end-to-end flow in Docker.
- Real Groq responses.
- FastEmbed semantic embedding configuration.

Passing application tests does not automatically prove that all external integrations and Docker services are operational.

---

# 17. Deployment Architecture

For public deployment, the local Docker architecture needs production infrastructure.

A possible architecture:

```mermaid
flowchart TB
    USER["Users"]
    FRONT["Vercel<br/>Next.js Frontend"]

    subgraph HOST["Hosted Backend Infrastructure"]
        API["FastAPI Backend"]
        WORKER["RQ Worker"]
        REDIS[("Managed Redis")]
        PG[("Managed PostgreSQL")]
    end

    Q[("Qdrant Cloud")]

    GOOGLE["Google Gmail & Calendar APIs"]
    GROQ["Groq API"]

    USER --> FRONT
    FRONT --> API

    API --> PG
    API --> Q
    API --> REDIS

    REDIS --> WORKER
    WORKER --> PG
    WORKER --> Q

    API --> GOOGLE
    API --> GROQ
    WORKER --> GOOGLE
    WORKER --> GROQ
```

Possible hosting choices:

| Component | Possible Hosting |
|---|---|
| Next.js | Vercel |
| FastAPI | Railway or another container host |
| RQ Worker | Separate worker service |
| PostgreSQL | Managed PostgreSQL |
| Redis | Managed Redis |
| Qdrant | Qdrant Cloud |

Before going live, configure:

- Production environment variables.
- Persistent database storage.
- Database backups.
- Production OAuth redirect URI.
- HTTPS and CORS.
- Worker health checks.
- Logging and monitoring.
- Secure secrets management.

---

# 18. Known Limitations & Future Improvements

| Area | Current limitation |
|---|---|
| Embeddings | Default hash embeddings are lexical, not semantic |
| Microsoft Graph | Planned, not implemented |
| Auto-approval | Configurable trusted-workflow rules not built |
| External calendars | External attendees' calendars are not directly accessible |
| Observability | Application logs and workflow event logs; no tracing stack |
| API protection | Rate limiting not implemented |
| Deployment | Full Docker and production infrastructure require verification |

### Future roadmap

- Semantic retrieval using FastEmbed.
- Microsoft Outlook and Microsoft Graph integration.
- More advanced multi-party scheduling.
- Better negotiation and email-thread understanding.
- API rate limiting and stronger abuse protection.
- Distributed tracing and workflow monitoring.
- Production deployment and integration testing.
- More advanced HR interview coordination.
- Improved scheduling preferences and recurring meetings.

---

# 19. Project Structure

```text
meetflow/
│
├── backend/
│   ├── app/
│   │   ├── agents/
│   │   ├── routers/
│   │   ├── services/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── integrations/
│   │   ├── database/
│   │   ├── main.py
│   │   ├── graph.py
│   │   ├── nodes.py
│   │   ├── runner.py
│   │   ├── rag.py
│   │   ├── providers.py
│   │   └── slots.py
│   │
│   ├── migrations/
│   ├── tests/
│   ├── requirements.txt
│   └── Dockerfile
│
├── frontend/
│   ├── app/
│   │   ├── dashboard/
│   │   ├── inbox/
│   │   ├── scheduler/
│   │   ├── meetings/
│   │   ├── hr/
│   │   ├── knowledge/
│   │   ├── history/
│   │   ├── approvals/
│   │   ├── settings/
│   │   └── workflows/
│   │
│   └── package.json
│
├── docker-compose.yml
├── .env.example
└── README.md
```

---

# 20. Key Engineering Concepts Demonstrated

MeetFlow AI brings together several backend and AI engineering concepts:

- Agentic workflow orchestration with LangGraph.
- Multi-agent architecture with specialized responsibilities.
- Stateful execution and workflow checkpoints.
- Human-in-the-loop approval.
- Retrieval-Augmented Generation (RAG).
- Vector search and metadata filtering.
- Deterministic scheduling algorithms.
- REST API development using FastAPI.
- OAuth 2.0 integrations.
- Secure token storage.
- PostgreSQL relational persistence.
- Redis-based background processing.
- Idempotent external actions.
- Multi-tenant data isolation.
- Docker-based service orchestration.
- Workflow verification and error handling.

---

# 21. Final Summary

MeetFlow AI is not just an email chatbot or a calendar interface.

It is a stateful agentic workflow application that connects email understanding, document retrieval, deterministic scheduling, negotiation, human approval, and external API execution.

Its architecture separates responsibilities:

- **LangGraph** orchestrates agents and workflow state.
- **Groq** supports language understanding and generation.
- **Qdrant** supports knowledge retrieval.
- **PostgreSQL** stores application data and is intended to persist workflow checkpoints.
- **Redis + RQ** provide background job infrastructure.
- **FastAPI** exposes the backend and coordinates services.
- **Next.js** provides the user interface.
- **Google APIs** connect the application to real email and calendar services.

The most important design decision is that AI does not independently execute sensitive external actions. The workflow pauses for human approval, and deterministic backend logic handles scheduling and execution.

**MeetFlow AI — From email conversations to approved, verified meeting workflows.**
