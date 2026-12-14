# SmartDesk AI: Architecture

This document describes how the system is built. The product goals are in [prd.md](prd.md). Every diagram is written in Mermaid. GitHub draws them automatically. To see them in VS Code, install the "Markdown Preview Mermaid Support" extension (by Matt Bierner), then open the preview with Ctrl+Shift+V.

The diagrams follow the three capabilities in the brief: knowledge-base answers (RAG), ticket creation with confirmation, and ticket status.

---

## 1. High-level flowchart

The employee's message goes to one agent, which has three capabilities. A question the knowledge base cannot answer becomes a ticket offer.

```mermaid
flowchart LR
    EMP["Employee"] --> AGENT["SmartDesk AI agent"]
    AGENT --> CAP1["1. Knowledge-base answer - RAG"]
    AGENT --> CAP2["2. Ticket creation - write"]
    AGENT --> CAP3["3. Ticket status - read"]

    CAP1 -->|confident answer| ANS["Answer with source file"]
    CAP1 -->|not confident| CAP2
    CAP2 --> CONF{"Employee confirms?"}
    CONF -->|yes| GH[("GitHub Issues")]
    CONF -->|no| NONE["Nothing created"]
    CAP2 --> MAP[("SQLite: email to ticket map")]
    CAP3 --> MAP
    CAP3 --> GH
    CAP1 --> KB[("Chroma index built from kb/")]
```

---

## 2. Components and data flow

```mermaid
flowchart TB
    subgraph Client
        UI["Streamlit chat UI<br/>src/smartdesk/app.py"]
    end

    subgraph Agent ["LangGraph agent - src/smartdesk/graph.py"]
        ROUTE["route<br/>LLM intent classifier"]
        KBN["kb node"]
        TICK["ticket nodes<br/>start, email, draft, confirm, create, cancel"]
        STAT["status nodes<br/>status, choose"]
        CKPT[("MemorySaver<br/>checkpointer")]
    end

    subgraph Knowledge ["Knowledge base - rag.py and ingest.py"]
        RET["retrieve top 4<br/>with relevance score"]
        LLM1["LLM answer<br/>grounded, NO_ANSWER rule"]
        CHROMA[("ChromaDB<br/>data/chroma")]
        KBFILES[["kb/it and kb/hr<br/>Markdown files"]]
    end

    subgraph External
        OAI[["OpenAI API<br/>chat and embeddings"]]
        GH[["GitHub Issues API<br/>tickets repo"]]
    end

    subgraph Storage
        SQL[("SQLite<br/>data/tickets.sqlite3<br/>email to ticket map")]
    end

    UI -->|messages and resume values| ROUTE
    ROUTE --> KBN
    ROUTE --> TICK
    ROUTE --> STAT
    KBN --> RET --> CHROMA
    RET --> LLM1
    LLM1 --> OAI
    ROUTE --> OAI
    CHROMA --> OAI
    KBFILES -.->|ingest| CHROMA
    TICK --> GH
    TICK --> SQL
    STAT --> SQL
    STAT --> GH
    Agent -.->|state per chat| CKPT
    ROUTE -.->|interrupt prompts shown in the UI| UI
```

| Component | File | Responsibility |
|---|---|---|
| UI | `app.py` | Chat window. Sends messages and shows the agent's question when it is paused. |
| Agent | `graph.py` | Routes intents, runs each flow, and pauses for input with `interrupt()`. |
| RAG | `rag.py` | Retrieves chunks, asks the LLM for a grounded answer, and decides whether to escalate. |
| Index | `ingest.py` | Reads `kb/`, splits Markdown, embeds the chunks, and writes them to Chroma. A rebuild deletes the old entries first. |
| Tickets | `tickets.py` | GitHub Issues client: create an issue, and read an issue with its comments. |
| Email map | `ticket_store.py` | SQLite table that links emails to ticket numbers. |
| Settings | `config.py` | Reads environment variables. |

---

## 3. Required flowchart: agent decision flow

This is the decision logic inside the agent. Every employee message starts at `route`. The two gates are the email check and the confirmation step. A ticket cannot be created without passing the confirmation gate.

```mermaid
flowchart TD
    START(["Employee message"]) --> ROUTE{"route: LLM picks one intent"}

    ROUTE -->|kb_question| RETR["Retrieve top 4 chunks"]
    RETR --> TH{"Best score at or above RELEVANCE_THRESHOLD?"}
    TH -->|no| OFFER["Offer a ticket and remember the issue"]
    TH -->|yes| LLM["LLM answers from the chunks only"]
    LLM --> NA{"Reply is NO_ANSWER?"}
    NA -->|yes| OFFER
    NA -->|no| ANS["Answer with source file names"]

    ROUTE -->|create_ticket| ISSUE["Set the issue text:<br/>earlier problem if an offer is pending,<br/>otherwise this message"]
    ROUTE -->|ticket_status| EMAIL

    ISSUE --> EMAIL{"Email already known in this chat?"}
    EMAIL -->|no| ASK["Pause: ask for work email"]
    ASK --> VALID{"Valid email?"}
    VALID -->|no| ASK
    VALID -->|yes| EMAILOK["Email saved for this chat"]
    EMAIL -->|yes| EMAILOK

    EMAILOK -->|create_ticket| DRAFT["LLM drafts title, description, category, priority"]
    DRAFT --> CONF{"Pause: show summary, 'Shall I go ahead?'"}
    CONF -->|yes| CREATE["POST issue to GitHub<br/>then save email to ticket map"]
    CONF -->|no| CANCEL["Reply: no ticket was created"]

    EMAILOK -->|ticket_status| LOOK["Look up ticket numbers for this email"]
    LOOK -->|none| NONE["Reply: no tickets found"]
    LOOK -->|one| SHOW["Show status, link and latest update"]
    LOOK -->|several| LIST{"Pause: list tickets, ask for a number"}
    LIST --> SHOW2["Show the chosen ticket"]

    ROUTE -->|smalltalk| SMALL["Short greeting"]
    ROUTE -->|out_of_scope| OOS["Polite refusal"]
```

---

## 4. Sequence diagrams for the three required flows

### 4.1 Flow 1: answer from the knowledge base (RAG)

```mermaid
sequenceDiagram
    participant E as Employee
    participant G as Agent
    participant R as Chroma
    participant L as LLM

    E->>G: How do I reset my password?
    G->>L: Classify intent
    L-->>G: kb_question
    G->>R: Similarity search, top 4, cosine
    R-->>G: Chunks with scores
    alt No hits, or best score is below RELEVANCE_THRESHOLD
        G-->>E: Offer a ticket and remember the issue
    else Best score passes the threshold
        G->>L: System prompt, chunks and question
        alt Reply is NO_ANSWER
            L-->>G: NO_ANSWER
            G-->>E: Offer a ticket and remember the issue
        else Grounded answer
            L-->>G: Answer text
            G-->>E: Answer, followed by source file names
        end
    end
```

### 4.2 Flow 2: ticket creation with human confirmation

This follows the offer from Flow 1. The employee says yes, so the earlier problem becomes the ticket.

```mermaid
sequenceDiagram
    participant E as Employee
    participant G as Agent
    participant L as LLM
    participant GH as GitHub Issues
    participant DB as SQLite

    E->>G: My monitor has been flickering for two days
    G-->>E: Offer a ticket
    E->>G: Yes, please
    G->>G: Route to create_ticket, using the earlier issue
    G-->>E: Pause: Could you share your work email?
    E->>G: test@example.com
    G->>G: Validate the email and keep it for this chat
    G->>L: Draft title, description, category and priority
    L-->>G: Ticket draft
    G-->>E: Pause: summary and Shall I go ahead? (yes / no)
    alt Reply is yes
        E->>G: yes
        G->>GH: POST issue to the tickets repo, with the category label
        GH-->>G: Issue number and URL
        G->>DB: Save email, issue number and title
        G-->>E: Done! Ticket created, with link
    else Reply is anything other than yes
        E->>G: no
        G-->>E: No problem, I haven't created a ticket.
    end
```

If GitHub fails, the agent says so and nothing is saved to SQLite. If GitHub succeeds but SQLite fails, the employee is told to keep the ticket number, and the failure is logged.

### 4.3 Flow 3: ticket status

```mermaid
sequenceDiagram
    participant E as Employee
    participant G as Agent
    participant DB as SQLite
    participant GH as GitHub Issues

    E->>G: Any updates on my ticket?
    alt Email is not yet known in this chat
        G-->>E: Pause: what email did you use?
        E->>G: test@example.com
    end
    G->>DB: Look up ticket numbers for this email
    alt No tickets
        G-->>E: I couldn't find any tickets for this email
    else One ticket
        G->>GH: GET issue and its comments
        GH-->>G: Title, labels and latest comment
        G-->>E: Ticket number, title, status, link and latest update
    else Several tickets
        loop Each ticket
            G->>GH: GET issue
            GH-->>G: Title, labels and status
        end
        G-->>E: Pause: numbered list, reply with a number
        E->>G: 2
        G->>GH: GET issue for the chosen number
        GH-->>G: Issue details and latest comment
        G-->>E: Details of the chosen ticket
    end
```

Status values come from the issue's labels: a closed issue shows `Closed`, an issue with the `in-progress` label shows `In Progress`, and any other open issue shows `Open`.

---

## 5. Indexing pipeline (run once, and at container start)

```mermaid
sequenceDiagram
    participant Dev as python -m smartdesk.ingest
    participant FS as kb/ folder
    participant Split as Markdown splitter
    participant OAI as OpenAI embeddings
    participant DB as ChromaDB

    Dev->>FS: Read *.md files (10 files)
    FS->>Split: Split by # and ## headings, keeping the headings
    Split->>Split: Split long sections into 500-character chunks with 50 overlap
    Split->>OAI: Embed each chunk (41 chunks)
    OAI->>DB: Store vectors with source file and category
    Dev->>DB: Delete old entries first, then rebuild
```

---

## 6. Agent graph (LangGraph state machine)

```mermaid
stateDiagram-v2
    [*] --> route
    route --> kb: kb_question
    route --> start_ticket: create_ticket
    route --> ensure_email: ticket_status
    route --> smalltalk: smalltalk
    route --> out_of_scope: out_of_scope

    kb --> [*]
    smalltalk --> [*]
    out_of_scope --> [*]

    start_ticket --> ensure_email
    ensure_email --> ensure_email: email invalid or missing
    ensure_email --> draft: create_ticket
    ensure_email --> status: ticket_status

    draft --> confirm: draft ok
    draft --> [*]: draft failed
    confirm --> create: yes
    confirm --> cancel: anything else
    create --> [*]
    cancel --> [*]

    status --> choose: several tickets
    status --> [*]: none or one
    choose --> [*]
```

**State** (`State` in `graph.py`): `question`, `intent`, `offer_pending`, `issue`, `email`, `email_error`, `draft`, `confirmed`, `choices`, `choice_lines`, `reply`. `offer_pending` and `issue` are how a plain "yes" after an offer becomes a ticket. The state is saved after each step, per chat thread.

---

## 7. Key design decisions

| Decision | Options considered | Choice and reason |
|---|---|---|
| How to stop a ticket being created without consent | Prompt instruction only; code-level gate | **`interrupt()` gate.** The model cannot skip a pause enforced by the graph. |
| Where to escalate | Threshold only; LLM self-check only; both | **Both.** The threshold stops weak retrieval before any LLM call. The `NO_ANSWER` reply catches cases where the chunks look similar but do not answer the question. |
| How to find tickets by employee | Search GitHub by email; store a local map | **Local SQLite map.** GitHub cannot search issues by an email typed in chat. |
| Chunking | Fixed size; by heading; by sentence | **By heading, then by size.** Policy sections stay whole. Headings stay in the text so retrieval matches topics. |
| Vector metric | L2 distance; cosine | **Cosine.** Scores are easy to read and tune. |
| Chat memory | Database checkpointer; in memory | **In memory** for the MVP. The limitation is listed in the README. |
| Service wiring | Import the clients directly; inject them | **Inject.** Tests use fakes, so they need no keys or network. |

---

## 8. Configuration and secrets

| Setting | Source | Used by |
|---|---|---|
| `OPENAI_API_KEY` | environment (`.env` locally, `.env` file on the server) | rag, graph (router and drafter), ingest |
| `GITHUB_TOKEN` | environment | tickets |
| `GITHUB_REPO` | environment | tickets |
| `DATA_DIR`, `KB_DIR` | environment, with defaults | ingest, rag, ticket_store |
| `EMBED_MODEL`, `CHAT_MODEL` | environment, with defaults | ingest, rag, graph |
| `RELEVANCE_THRESHOLD` | environment, default `0.35` | rag |

No secret appears in code or in the repository. `.env` is ignored by git.

---

## 9. Deployment view

```mermaid
flowchart LR
    Laptop["Developer laptop<br/>streamlit run"] -.->|same image| Docker
    subgraph AWS ["AWS - region ap-south-1"]
        subgraph EC2 ["EC2 t3.small - Amazon Linux 2023"]
            Docker["Docker container<br/>smartdesk:latest<br/>port 8501"]
            Vol[("/opt/smartdesk/data<br/>Chroma and SQLite")]
            Env["/opt/smartdesk/.env"]
        end
        EIP["Elastic IP"] --> EC2
        SG["Security group<br/>22 and 8501 from My IP"] --> EC2
    end
    User["Employee browser"] -->|http port 8501| EIP
    Docker --> Vol
    Docker --> Env
    Docker -->|HTTPS| OAI[["OpenAI"]]
    Docker -->|HTTPS| GH[["GitHub"]]
```

- The container runs `python -m smartdesk.ingest`, then Streamlit on port 8501.
- Data lives on the instance disk, so it survives restarts. Stopping the instance keeps it.
- HTTPS and login are not included. See the PRD's non-goals and the README's limitations.

---

## 10. Failure handling

| Failure | What the employee sees | What the system does |
|---|---|---|
| OpenAI error during an answer | "Sorry, I'm having trouble reaching our systems..." | Retried 3 times with backoff, then logged. |
| OpenAI error while routing the message | "Sorry, something went wrong. Please try again." | Caught by the chat handler in `app.py`, logged, and the chat continues. |
| Chroma index empty or missing | Escalation offer for every question | Run `python -m smartdesk.ingest`. |
| GitHub error on create | "couldn't reach the ticketing system, no ticket was created" | Nothing saved; logged. |
| GitHub created the ticket but SQLite save fails | Ticket number shown, with a note to keep it | Logged with the ticket number, for manual recovery. |
| GitHub error on status | "trouble reaching our systems" | Logged. |
| Invalid email | "That doesn't look like a valid email address." | Asked again. |
| Unknown choice number | "Please reply with a number from 1 to N." | Choice cancelled. |
| App crash in a chat turn | "Sorry, something went wrong. Please try again." | Logged; chat continues. |

---

## 11. Testing strategy

| Layer | What is tested | How |
|---|---|---|
| Retrieval and escalation | Low score, no hits, `NO_ANSWER`, grounded answer | `test_rag.py` with fake retriever and LLM |
| GitHub client | Request shape, labels, status mapping, error wrapping | `test_tickets.py` with `httpx.MockTransport` |
| Email map | Save, read back, case-insensitivity, no duplicates | `test_ticket_store.py` with a temporary database |
| Agent flows | KB answer, offer, confirm, cancel, invalid email, status (none, one, many), out of scope, failures | `test_graph_flows.py` with fake services |

Run with `pytest -q`. The suite makes no network calls. Manual checks on the real OpenAI and GitHub APIs are listed in the README.

---

## 12. Known limits and next steps

- No authentication on the UI.
- Chat memory is lost when the app restarts.
- Retrieval uses dense search only. Hybrid search with a reranker is a bonus step.
- No evaluation suite yet (for example, Ragas or DeepEval). This is a bonus step.
- The threshold is a starting value and must be tuned on real questions.
- The diagrams are Mermaid text. They were checked against the code by reading, not by rendering. If one does not display, paste it into mermaid.live to see the error.
