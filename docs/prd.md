# SmartDesk AI: Product Requirements (PRD)

**Version:** 1.0
**Owner:** Capstone student
**Status:** Scoped for the capstone submission

---

## 1. Problem

IT and HR teams spend much of their time on repeated questions: password resets, VPN setup, leave rules, reimbursements, onboarding. The answers exist in policy documents and wikis, but finding them takes longer than asking a person. Real issues then wait in the same queue.

## 2. Users

| User | Need |
|---|---|
| **Employee** (primary) | A fast, accurate answer to an IT or HR question, and a ticket when no answer exists. Wants to know what happened to a ticket they raised. |
| **IT / HR team** (secondary) | Receives well-formed tickets with the employee's email, a summary, and a category. Does not have to ask the same questions again. |

Employees are identified by their work email, typed into the chat. There is no login (see Non-goals).

## 3. Goals and success measures

| # | Goal | Measure |
|---|---|---|
| G1 | Answer common IT and HR questions from the knowledge base | At least 80% of the 10 in-scope test questions get a correct, sourced answer |
| G2 | Never invent an answer | 0 invented answers on 10 out-of-scope questions; each one escalates or says it does not know |
| G3 | Create tickets safely | 0 tickets created without an explicit "yes" (tested) |
| G4 | Report ticket status accurately | Correct status for single and multiple tickets; clean message when there are none |
| G5 | Remember the employee within a chat | The email is requested once per chat, then reused |

The percentages above are the targets for this project. Record the real results in the README.

## 4. Scope

### In scope (MVP)

1. **Knowledge-base Q&A.** Answers from 30+ IT and HR entries with source file names.
2. **Escalation.** When the answer is not confident, offer to raise a ticket.
3. **Ticket creation.** Ask for email, draft title, description and category, show a summary, create only after confirmation, and return the ticket number and link.
4. **Ticket status.** Look up tickets by email, show the status and latest support comment, and let the employee choose when there are several.
5. **Conversation handling.** Greetings, thanks, out-of-scope refusals, and multi-turn follow-ups.
6. **Error handling.** Polite messages when the LLM, GitHub, or the knowledge base fails. Secrets are read from environment variables only.
7. **Delivery.** A chat UI, a Docker image, and a README that lets someone run it from scratch.

### Non-goals

- Employee login, SSO, or role-based access. Identity is the email typed in the chat.
- Actions beyond tickets: no password resets, no leave applications, no payroll changes.
- Voice or phone support.
- Editing or closing tickets from the chat.
- Real HR data or real employee records. The knowledge base is fictional.
- Multi-language support.
- Production-grade security (rate limiting, audit logs, admin screens). Limitations are listed in the README.

## 5. User stories

| ID | As an employee, I want to... | So that... | Acceptance criteria |
|---|---|---|---|
| US1 | ask how to reset my password | I get the steps without raising a ticket | Answer cites the password policy file and includes the portal steps |
| US2 | ask about a topic that is not in the knowledge base | I am not given a wrong answer | Agent says it cannot answer and offers a ticket |
| US3 | raise a ticket for a problem | IT or HR can help me | Agent asks for my email, shows a summary, and waits for my "yes" |
| US4 | decline the ticket summary | nothing is created | After "no", no ticket is created and the agent confirms it |
| US5 | ask for the status of my ticket | I know whether someone is working on it | Status, title and link are shown; latest support comment appears when there is one |
| US6 | have several open tickets | I can choose which to view | Agent lists them with numbers and shows the one I pick |
| US7 | ask for status when I have no tickets | I get a clear answer | Agent says no tickets were found for my email |
| US8 | type an invalid email | I am asked again | Agent says the address is invalid and asks again |
| US9 | ask something unrelated (for example, the weather) | the agent stays on topic | Agent politely says it only covers IT and HR |
| US10 | have GitHub or OpenAI unavailable | I get a clear message | No crash; a polite "try again later" message; no ticket is recorded if creation failed |

## 6. Functional requirements

| ID | Requirement | Priority |
|---|---|---|
| FR1 | Index all Markdown files in `kb/` into a vector store, in sections split by heading | Must |
| FR2 | Retrieve the top 4 chunks for a question, with a relevance score | Must |
| FR3 | Escalate when the best score is below `RELEVANCE_THRESHOLD` or the LLM replies `NO_ANSWER` | Must |
| FR4 | Route each message to one of: KB question, create ticket, ticket status, smalltalk, out of scope | Must |
| FR5 | Collect the employee's email before creating or looking up tickets, and validate its format | Must |
| FR6 | Draft a ticket with title, description, category (IT or HR) and priority, using only the employee's facts | Must |
| FR7 | Require an explicit confirmation before creating a ticket | Must |
| FR8 | Store the email to ticket number link locally after each successful creation | Must |
| FR9 | Show ticket status, link and latest support comment | Must |
| FR10 | Let the employee choose among several tickets | Should |
| FR11 | Keep the email and conversation for the current chat | Must |
| FR12 | Retry LLM calls with backoff; show a polite message if they still fail | Should |
| FR13 | Read all secrets from environment variables | Must |
| FR14 | Provide a Docker image that runs the app with the same settings | Should |

## 7. Non-functional requirements

- **Accuracy:** answers come only from retrieved context. Test with out-of-scope questions (G2).
- **Safety:** no ticket is created without confirmation (G3). Secrets never appear in code or in the repo.
- **Reliability:** an external outage produces a polite message, not a crash.
- **Maintainability:** modules have one job each (config, ingest, rag, tickets, store, graph, app). Services are injected so tests run without keys.
- **Performance:** a typical answer should return in a few seconds. This is a target, not a tested requirement.
- **Portability:** runs on a laptop from the README, and in a Docker container on an AWS EC2 instance.

## 8. Technology choices

| Area | Choice | Why |
|---|---|---|
| Orchestration | LangGraph | Built-in `interrupt()` for human confirmation |
| LLM | OpenAI `gpt-4o-mini` | Cheap and reliable structured output |
| Embeddings | OpenAI `text-embedding-3-small` | No local model to host |
| Vector store | ChromaDB (local folder) | No separate server to run |
| Ticketing | GitHub Issues | Free, has a public API, no paid account |
| Email map | SQLite | Simple, survives restarts, enables lookup by email |
| UI | Streamlit | Quick chat UI and a user-facing deployment |
| Hosting | Docker on AWS EC2 | Persistent disk for the index and the ticket map |

## 9. Data

- **Knowledge base:** Markdown files in `kb/it` and `kb/hr`, written for a fictional company (NovaTech Solutions). Current size: 10 files, 41 chunks.
- **Ticket map:** SQLite table `tickets(email, issue_number, title, created_at)`.
- **Tickets:** GitHub Issues in a private repo. Labels `it` or `hr`. The label `in-progress` shows "In Progress".
- **Chat history:** held in memory by the LangGraph checkpointer. It resets when the app restarts.

## 10. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| The LLM invents an answer | High | Grounded prompt, `NO_ANSWER` rule, threshold, out-of-scope tests |
| A ticket is created by mistake | High | `interrupt()` confirmation, tested in code |
| The threshold is wrong | Medium | Tune on 10 in-scope and 10 out-of-scope questions; record results |
| GitHub or OpenAI is down | Medium | Polite messages; no partial records when creation fails |
| Secrets leak to git | High | `.env` in `.gitignore`, `.env.example` only, `git status` check |
| Public URL has no login | Medium | Stated as a limitation; add authentication before real use |
| Costs grow on AWS | Low | Budget alert, spend limit, stop the instance when not in use |

## 11. Open questions

1. Should the threshold be set per category (IT or HR)?
2. Is an anonymous reporting path needed for HR concerns? (Currently not supported.)
3. Should the chat history persist across restarts?

## 12. Milestones

| Milestone | Done when |
|---|---|
| M1: Knowledge base | 30+ entries, both domains, deliberate gaps |
| M2: Q&A | In-scope questions answered with sources; out-of-scope escalate |
| M3: Tickets | Create, confirm, cancel, and map to email |
| M4: Status | Single, multiple and no-ticket cases work |
| M5: Hardening | Tests pass; errors handled; secrets from environment |
| M6: Delivery | Docker runs locally; deployed on AWS; README and annotated screenshots of the three flows complete |
