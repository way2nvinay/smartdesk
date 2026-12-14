# SmartDesk AI: IT & HR Help Desk Agent

SmartDesk AI answers employee IT and HR questions from a knowledge base. When it cannot answer confidently, it offers to raise a support ticket. It creates tickets only after the employee confirms, and it reports the status of tickets the employee has raised.

## Features

| Capability | How it works |
|---|---|
| Knowledge-base answers | Markdown policies are chunked, embedded, and searched in ChromaDB. The LLM answers only from the retrieved context, with sources. |
| Escalation | Low retrieval score, no hits, or an explicit `NO_ANSWER` from the LLM triggers an offer to raise a ticket. |
| Ticket creation | Collects the employee's email, drafts a ticket, shows a summary, and creates it on GitHub Issues only after the employee says yes. |
| Ticket status | Looks up the employee's tickets by email, lists them if there are several, and shows the latest support comment. |
| Memory | The email is captured once per chat and reused. The LangGraph checkpointer keeps the conversation. |

## Architecture

```mermaid
flowchart LR
    U[Employee] --> UI[Streamlit chat UI]
    UI --> G[LangGraph agent]
    G --> R{route: intent}
    R -->|question| KB[RAG: Chroma + OpenAI]
    KB -->|no confident answer| OFFER[Offer ticket]
    R -->|create ticket| EM[Ask email] --> DR[Draft ticket] --> CF{Confirm?}
    CF -->|yes| GH[GitHub Issues API]
    GH --> DB[(SQLite: email to ticket)]
    CF -->|no| X[Nothing created]
    R -->|ticket status| DB
    DB --> GH
```

Human-in-the-loop steps use LangGraph `interrupt()`. The graph pauses for the email, for confirmation, and for choosing among several tickets. A ticket cannot be created without the confirmation step.

## Project layout

```
kb/                     knowledge base (IT and HR Markdown files)
src/smartdesk/
  config.py             settings from environment variables
  ingest.py             builds the Chroma index from kb/
  rag.py                retrieval, grounded answers, escalation signals
  tickets.py            GitHub Issues client (create, get)
  ticket_store.py       SQLite map from email to ticket numbers
  graph.py              LangGraph agent and its nodes
  app.py                Streamlit chat UI
tests/                  pytest suite (no API keys needed)
docs/architecture.md    Mermaid diagram lives here and in README
  prd.md                one-page scope and non-goals
```

## Setup

Requires Python 3.10 or later, an OpenAI API key, and a GitHub token.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1

[ if any error try below command
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
  .venv\Scripts\Activate.ps1
]

pip install -r requirements.txt
pip install -e .
cp .env.example .env               # then fill in the values
python -m smartdesk.ingest         # build the knowledge-base index
streamlit run src/smartdesk/app.py
```

Open http://localhost:8501.

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | yes | Embeddings and the chat model |
| `GITHUB_TOKEN` | yes | Fine-grained token with Issues read and write on the tickets repo |
| `GITHUB_REPO` | yes | Tickets repo, for example `your-username/smartdesk-tickets` |
| `DATA_DIR` | no (default `data`) | Folder for the Chroma index and the SQLite ticket map |
| `KB_DIR` | no (default `kb`) | Folder with knowledge-base files |
| `EMBED_MODEL` | no (default `text-embedding-3-small`) | Embedding model |
| `CHAT_MODEL` | no (default `gpt-4o-mini`) | Chat model for routing, answers, and drafts |
| `RELEVANCE_THRESHOLD` | no (default `0.35`) | Minimum similarity to answer from the KB |

## Knowledge base

The knowledge base has 10 files and 41 chunks, covering IT (VPN, passwords and MFA, software and equipment, email and Wi-Fi, IT onboarding) and HR (leave, WFH and conduct, reimbursements and payroll, benefits and HR onboarding, performance and stock options). The company is fictional (NovaTech Solutions). Deliberate gaps, such as office parking and monitor faults, are left out so escalation can be tested.

**How to populate or update the knowledge base:** add or edit Markdown files in `kb/it/` or `kb/hr/`, then run `python -m smartdesk.ingest`. The rebuild replaces the old entries, so you do not need to delete the index. Restart the app afterwards.

Chunking: each file is split by Markdown heading (`#` and `##`), so each policy section is one chunk. Sections longer than 500 characters are split again with 50 characters of overlap. Headings stay in the text so that retrieval matches the section topic.

## Design decisions

- **Two escalation signals.** A retrieval score below the threshold stops the answer before the LLM is called. The LLM can also reply `NO_ANSWER` when the context does not contain the answer. Both paths offer a ticket.
- **Choosing the threshold.** Follow the threshold steps in [Testing with the real services](#testing-with-the-real-services) and record the scores in the table there.
- **Confirmation in code, not just in the prompt.** `interrupt()` makes the confirmation step part of the graph, so the agent cannot create a ticket without it.
- **Email to ticket map.** GitHub cannot search issues by employee email, so the SQLite table records which tickets belong to which email.
- **Services are injected.** `build_graph()` accepts fake services, so the flows are tested without OpenAI or GitHub.

## Tests

```bash
pytest -q
```

Expected output: `22 passed`. The tests cover retrieval escalation, the GitHub client, the email map, and the full agent flows. They use fake responses only, so they need no keys and make no network calls.

## Testing with the real services

Run these steps in order after the offline tests pass.

1. **Build the index.** Run `python -m smartdesk.ingest`. Expected output: `Indexed 41 chunks`. Re-run it after any change to `kb/`.
2. **Check retrieval.** Ask one question the KB answers and one it does not:
   ```bash
   python -c "from smartdesk.rag import answer_from_kb; print(answer_from_kb('How do I reset my password?'))"
   python -c "from smartdesk.rag import answer_from_kb; print(answer_from_kb('Where do I park my car?'))"
   ```
   The first should print an `answer` and `sources`. The second should print `None`.
3. **Run the app** with `streamlit run src/smartdesk/app.py` and open http://localhost:8501.
4. **Test the three flows:**
   - *Answer:* "How do I reset my password?" returns the portal steps with a source file.
   - *Ticket:* "My monitor has been flickering for two days" offers a ticket. Reply "yes", give a test email, then reply "no" at confirmation. Check that no new issue appears in the GitHub repo.
   - *Ticket, confirmed:* repeat, and reply "yes" at confirmation. Check that the issue appears in the GitHub repo with the `it` label, and that the reply shows its number.
   - *Status:* ask "Any updates on my ticket?" and give the same email. The ticket should appear with its status.
   - *Out of scope:* ask "What's the weather?". The agent should refuse politely.
5. **Check the email link.** Give a different email in a new chat and ask for status. It should say no tickets were found.
6. **Tune the threshold.** The default is `0.35`.
   - Write 10 questions the KB answers and 10 it does not (use the parking and monitor examples, plus 8 others).
   - For each question, print its top score (replace `QUESTION`):
     ```bash
     python -c "from smartdesk.ingest import get_store; [print(round(s,3), d.metadata['source']) for d,s in get_store().similarity_search_with_relevance_scores('QUESTION', k=1)]"
     ```
   - Record the scores below. Pick a value that gives every in-scope question a score above it and every out-of-scope question a score below it. If no value separates them, change the KB or the questions, not the agent.
   - Set the new value in `.env`, then restart the app.

| # | Question | In KB? | Top score |
|---|---|---|---|
| 1 | | | |
| … | | | |

Chosen threshold: `____` (default `0.35`). Reason: `____`.

7. **Record results** in this README: the threshold, the table, and an annotated screenshot for each flow. Save the screenshots in `docs/screenshots/` and link them here. Take them in this order:
   - *RAG answer:* after the password answer appears in full, with the source file name visible.
   - *Ticket creation:* three shots: the ticket offer, the confirmation summary with "Shall I go ahead? (yes / no)", and the "Done! Ticket #…" reply. Add a fourth shot of the new issue in the `smartdesk-tickets` repo.
   - *Ticket status:* the status reply after you give the same email, ideally in a new chat tab.
   Add a one-line caption to each image saying what it proves.
8. **Run with Docker** (optional): see the Docker section above.

## Docker

```bash
docker build -t smartdesk:latest .
docker run --rm -p 8501:8501 --env-file .env -v "$PWD/data:/data" smartdesk:latest
```

The container rebuilds the index at start-up, then serves the UI on port 8501.

## Deployment

See [docs/aws-deployment.md](docs/aws-deployment.md) for a step-by-step AWS EC2 deployment.

## Limitations

- The chat UI has no login. Anyone who can reach the URL can use it, and they can create tickets for any email they type. Add authentication before using it with real staff.
- Chat history is kept in memory, so it resets when the server restarts. Ticket records survive because they are stored in GitHub and in SQLite.
- The status check reads only tickets raised through this agent.
- The LLM and the knowledge base can still be wrong. Answers should be checked against the source policy.
