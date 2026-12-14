"""The LangGraph agent.

Every employee message starts at `route`, which picks one intent:
  kb_question   -> answer from the knowledge base; if that fails, offer a ticket
  create_ticket -> ask for email -> draft ticket -> ask to confirm -> create
  ticket_status -> ask for email -> list tickets (and let the user pick one)
  smalltalk / out_of_scope -> short canned reply

Human-in-the-loop: interrupt() pauses the graph to ask for the email, to confirm before
a ticket is created, and to pick one of several tickets. Resume with Command(resume=answer).

Services (LLM calls, KB search, GitHub, SQLite) are passed in, so tests can use fakes.
"""
import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Literal, Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
YES_RE = re.compile(r"^\s*(y|yes|yeah|yep|ok|okay|sure|confirm|go ahead|please)\b", re.IGNORECASE)

SERVICE_DOWN = "Sorry, I'm having trouble reaching our systems right now. Please try again in a few minutes."
OFFER_TEXT = (
    "I couldn't find this in our IT and HR guides, so I can't answer it confidently. "
    "Would you like me to raise a ticket for the team?"
)
SMALLTALK = "Hello! I can answer IT and HR questions, or help you raise or check a support ticket."
OUT_OF_SCOPE = "Sorry, I can only help with IT and HR questions and support tickets."
CANCELLED = "No problem, I haven't created a ticket."

ROUTER_PROMPT = """Classify the employee's message into exactly one intent:
- kb_question: a question about IT or HR policies or procedures, OR a report of an IT or HR problem.
  (Problems are answered from the knowledge base first.)
- create_ticket: the employee explicitly asks to raise, log or create a ticket, or agrees to
  raise a ticket after the assistant offered one.
- ticket_status: asks about an existing ticket: its status, updates, or whether anyone looked at it.
- smalltalk: greetings, thanks, goodbyes.
- out_of_scope: anything else, such as weather, jokes, personal advice or other companies."""

DRAFT_PROMPT = """Turn the employee's issue into an IT or HR support ticket.
Use only facts the employee gave; do not invent details.
Title: one short line. Category: "it" for IT issues, "hr" for HR issues."""


class RouteDecision(BaseModel):
    intent: Literal["kb_question", "create_ticket", "ticket_status", "smalltalk", "out_of_scope"]


class TicketDraft(BaseModel):
    title: str = Field(description="One short line, e.g. 'Monitor flickering for two days'")
    description: str = Field(description="Summary of the issue, using only the employee's facts")
    category: Literal["it", "hr"]
    priority: Literal["Low", "Medium", "High", "Critical"] = "Medium"


class State(TypedDict, total=False):
    question: str
    intent: str
    offer_pending: bool        # the assistant just offered to raise a ticket
    issue: str                 # the problem the ticket is about
    email: str                 # captured once per chat, reused for later requests
    email_error: str
    draft: Optional[dict]
    confirmed: bool
    choices: list[int]         # ticket numbers, when the user has several
    choice_lines: list[str]
    reply: str


@dataclass
class Services:
    route: Callable[[str, bool], str]          # (question, offer_pending) -> intent
    kb: Callable[[str], Optional[dict]]        # question -> {'answer', 'sources'} or None
    draft: Callable[[str, str], dict]          # (issue, email) -> ticket fields
    tickets: Any                               # GitHubTickets-like: create(), get()
    store: Any                                 # ticket_store-like: save(), numbers_for()


def format_ticket(t: dict) -> str:
    lines = [f"Ticket #{t['id']}: {t['title']}", f"Status: {t['status']}", f"Link: {t['url']}"]
    if t.get("latest_comment"):
        lines.append(f"Latest update from the support team: {t['latest_comment']}")
    return "\n".join(lines)


def default_services() -> Services:
    """Real services: OpenAI, the Chroma index, GitHub Issues and the SQLite map."""
    from langchain_openai import ChatOpenAI

    from smartdesk import ticket_store
    from smartdesk.config import CHAT_MODEL
    from smartdesk.rag import answer_from_kb
    from smartdesk.tickets import GitHubTickets

    def route(question: str, offer_pending: bool) -> str:
        llm = ChatOpenAI(model=CHAT_MODEL, temperature=0).with_structured_output(RouteDecision)
        hint = (
            "\nThe assistant has just offered to raise a ticket. If the user agrees, choose create_ticket."
            if offer_pending else ""
        )
        return llm.invoke([("system", ROUTER_PROMPT + hint), ("human", question)]).intent

    def draft(issue: str, email: str) -> dict:
        llm = ChatOpenAI(model=CHAT_MODEL, temperature=0).with_structured_output(TicketDraft)
        result = llm.invoke([("system", DRAFT_PROMPT), ("human", issue)])
        return result.model_dump()

    return Services(
        route=route,
        kb=answer_from_kb,
        draft=draft,
        tickets=GitHubTickets(),
        store=ticket_store,
    )


def build_graph(services: Optional[Services] = None, checkpointer=None):
    svc = services or default_services()

    # ---------- routing ----------
    def route_node(state: State):
        return {"intent": svc.route(state["question"], bool(state.get("offer_pending")))}

    def route_next(state: State) -> str:
        return {
            "kb_question": "kb",
            "create_ticket": "start_ticket",
            "ticket_status": "ensure_email",
            "smalltalk": "smalltalk",
            "out_of_scope": "out_of_scope",
        }[state["intent"]]

    # ---------- knowledge base ----------
    def kb_node(state: State):
        try:
            result = svc.kb(state["question"])
        except Exception:
            log.exception("Knowledge base lookup failed")
            return {"reply": SERVICE_DOWN, "offer_pending": False}
        if result:
            sources = ", ".join(result.get("sources", []))
            text = result["answer"] + (f"\n\n_Source: {sources}_" if sources else "")
            return {"reply": text, "offer_pending": False}
        # Escalation: remember the issue so a "yes" next turn can become a ticket.
        return {"reply": OFFER_TEXT, "offer_pending": True, "issue": state["question"]}

    # ---------- ticket creation ----------
    def start_ticket_node(state: State):
        if state.get("offer_pending") and state.get("issue"):
            issue = state["issue"]          # user agreed to the offer: use the earlier problem
        else:
            issue = state["question"]       # user asked for a ticket directly
        return {"issue": issue, "offer_pending": False}

    # ---------- email (shared by ticket creation and status) ----------
    def ensure_email_node(state: State):
        if state.get("email"):
            return {"email_error": ""}
        message = "Could you share your work email address so I can link this to your account?"
        if state.get("email_error"):
            message = f"{state['email_error']} {message}"
        answer = interrupt({"type": "email", "message": message})
        email = str(answer or "").strip().lower()
        if EMAIL_RE.match(email):
            return {"email": email, "email_error": ""}
        return {"email_error": "That doesn't look like a valid email address."}

    def after_email(state: State) -> str:
        if not state.get("email"):
            return "ensure_email"           # ask again
        return "draft" if state.get("intent") == "create_ticket" else "status"

    def draft_node(state: State):
        try:
            ticket = svc.draft(state["issue"], state["email"])
        except Exception:
            log.exception("Ticket drafting failed")
            return {"draft": None, "reply": SERVICE_DOWN}
        return {"draft": ticket}

    def confirm_node(state: State):
        d = state["draft"]
        summary = (
            f"Title: {d['title']}\n"
            f"Description: {d['description']}\n"
            f"Category: {d['category'].upper()}\n"
            f"Priority: {d['priority']}\n"
            f"Email: {state['email']}"
        )
        answer = interrupt({
            "type": "confirm",
            "message": "Here is the ticket I will create. Shall I go ahead? (yes / no)",
            "summary": summary,
        })
        return {"confirmed": bool(YES_RE.match(str(answer or "")))}

    def create_node(state: State):
        d = state["draft"]
        body = f"{d['description']}\n\nPriority: {d['priority']}\nReported by: {state['email']}"
        try:
            ticket = svc.tickets.create(d["title"], body, d["category"])
        except Exception:
            log.exception("Ticket creation failed")
            return {
                "reply": "Sorry, I couldn't reach the ticketing system, so no ticket was created. "
                         "Please try again shortly.",
                "offer_pending": False,
            }
        try:
            svc.store.save(state["email"], ticket["id"], d["title"])
            saved_note = ""
        except Exception:
            log.exception("Ticket %s was created but could not be saved locally", ticket["id"])
            saved_note = ("\n(Note: I couldn't link it to your email for status checks. "
                          "Please keep this ticket number.)")
        return {
            "reply": f"Done! Ticket #{ticket['id']} has been created: {ticket['url']}{saved_note}",
            "offer_pending": False,
        }

    def cancel_node(state: State):
        return {"reply": CANCELLED}

    # ---------- ticket status ----------
    def status_node(state: State):
        numbers = svc.store.numbers_for(state["email"])
        if not numbers:
            return {
                "reply": f"I couldn't find any tickets raised with {state['email']}. "
                         "Would you like to raise one?",
                "choices": [],
                "choice_lines": [],
            }
        try:
            items = [svc.tickets.get(n) for n in numbers]
        except Exception:
            log.exception("Ticket status lookup failed")
            return {"reply": SERVICE_DOWN, "choices": [], "choice_lines": []}
        if len(items) == 1:
            return {"reply": format_ticket(items[0]), "choices": [], "choice_lines": []}
        lines = [f"{i}. #{t['id']} · {t['title']} · {t['status']}" for i, t in enumerate(items, 1)]
        return {"reply": "", "choices": numbers, "choice_lines": lines}

    def after_status(state: State) -> str:
        return "choose" if state.get("choices") else END

    def choose_node(state: State):
        numbers = state["choices"]
        picked = interrupt({
            "type": "choose",
            "message": f"You have {len(numbers)} tickets. Reply with the number of the one you want details for.",
            "summary": "\n".join(state["choice_lines"]),
        })
        text = str(picked or "").strip()
        if not text.isdigit() or not 1 <= int(text) <= len(numbers):
            return {"reply": f"Please reply with a number from 1 to {len(numbers)}.",
                    "choices": [], "choice_lines": []}
        try:
            ticket = svc.tickets.get(numbers[int(text) - 1])
        except Exception:
            log.exception("Ticket details lookup failed")
            return {"reply": SERVICE_DOWN, "choices": [], "choice_lines": []}
        return {"reply": format_ticket(ticket), "choices": [], "choice_lines": []}

    # ---------- wiring ----------
    builder = StateGraph(State)
    builder.add_node("route", route_node)
    builder.add_node("kb", kb_node)
    builder.add_node("smalltalk", lambda s: {"reply": SMALLTALK, "offer_pending": False})
    builder.add_node("out_of_scope", lambda s: {"reply": OUT_OF_SCOPE, "offer_pending": False})
    builder.add_node("start_ticket", start_ticket_node)
    builder.add_node("ensure_email", ensure_email_node)
    builder.add_node("draft", draft_node)
    builder.add_node("confirm", confirm_node)
    builder.add_node("create", create_node)
    builder.add_node("cancel", cancel_node)
    builder.add_node("status", status_node)
    builder.add_node("choose", choose_node)

    builder.add_edge(START, "route")
    builder.add_conditional_edges(
        "route", route_next,
        ["kb", "start_ticket", "ensure_email", "smalltalk", "out_of_scope"],
    )
    builder.add_edge("kb", END)
    builder.add_edge("smalltalk", END)
    builder.add_edge("out_of_scope", END)

    builder.add_edge("start_ticket", "ensure_email")
    builder.add_conditional_edges("ensure_email", after_email, ["ensure_email", "draft", "status"])

    builder.add_conditional_edges(
        "draft", lambda s: "confirm" if s.get("draft") else END, ["confirm", END]
    )
    builder.add_conditional_edges(
        "confirm", lambda s: "create" if s.get("confirmed") else "cancel", ["create", "cancel"]
    )
    builder.add_edge("create", END)
    builder.add_edge("cancel", END)

    builder.add_conditional_edges("status", after_status, ["choose", END])
    builder.add_edge("choose", END)

    return builder.compile(checkpointer=checkpointer or MemorySaver())
