"""End-to-end agent flows with fake services (no OpenAI or GitHub calls)."""
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from smartdesk.graph import CANCELLED, OFFER_TEXT, OUT_OF_SCOPE, SERVICE_DOWN, Services, build_graph
from smartdesk.tickets import TicketAPIError

EMAIL = "jane.doe@novatech.example"


class FakeTickets:
    def __init__(self, fail_create=False):
        self.created = []
        self.items = {}
        self.fail_create = fail_create

    def create(self, title, body, category):
        if self.fail_create:
            raise TicketAPIError("GitHub is down")
        number = 100 + len(self.created)
        self.created.append({"title": title, "body": body, "category": category})
        return {"id": number, "url": f"https://github.test/issues/{number}"}

    def get(self, number):
        return self.items[number]


class FakeStore:
    def __init__(self):
        self.rows = {}

    def save(self, email, number, title):
        self.rows.setdefault(email, []).append(number)

    def numbers_for(self, email):
        return self.rows.get(email, [])


def fake_draft(issue, email):
    return {"title": "Monitor flickering", "description": issue, "category": "it", "priority": "Medium"}


def make_graph(route, kb=lambda q: None, tickets=None, store=None):
    services = Services(
        route=route,
        kb=kb,
        draft=fake_draft,
        tickets=tickets or FakeTickets(),
        store=store or FakeStore(),
    )
    return build_graph(services, checkpointer=MemorySaver())


def cfg(thread):
    return {"configurable": {"thread_id": thread}}


def pending(graph, config):
    snap = graph.get_state(config)
    if snap.next and snap.tasks and snap.tasks[0].interrupts:
        return snap.tasks[0].interrupts[0].value
    return None


def reply(graph, config):
    return graph.get_state(config).values.get("reply")


def offer_then_ticket_route(question, offer_pending):
    return "create_ticket" if offer_pending else "kb_question"


def test_kb_answer_is_returned_without_interrupts():
    graph = make_graph(
        route=lambda q, offer: "kb_question",
        kb=lambda q: {"answer": "Use the Self-Service Password Portal.", "sources": ["passwords_and_mfa.md"]},
    )
    graph.invoke({"question": "How do I reset my password?"}, cfg("kb"))

    assert "Self-Service Password Portal" in reply(graph, cfg("kb"))
    assert pending(graph, cfg("kb")) is None


def test_unanswered_question_offers_a_ticket():
    graph = make_graph(route=lambda q, offer: "kb_question", kb=lambda q: None)
    graph.invoke({"question": "My monitor is flickering"}, cfg("offer"))

    assert reply(graph, cfg("offer")) == OFFER_TEXT


def test_ticket_is_created_only_after_confirmation():
    tickets, store = FakeTickets(), FakeStore()
    graph = make_graph(offer_then_ticket_route, tickets=tickets, store=store)
    c = cfg("flow")

    graph.invoke({"question": "My monitor is flickering"}, c)
    graph.invoke({"question": "yes please"}, c)
    assert pending(graph, c)["type"] == "email"

    graph.invoke(Command(resume=EMAIL), c)
    assert pending(graph, c)["type"] == "confirm"
    assert tickets.created == []  # nothing created before the user confirms

    graph.invoke(Command(resume="yes"), c)
    assert len(tickets.created) == 1
    assert tickets.created[0]["title"] == "Monitor flickering"
    assert store.rows == {EMAIL: [100]}
    assert "Done! Ticket #100" in reply(graph, c)


def test_declining_confirmation_creates_nothing():
    tickets, store = FakeTickets(), FakeStore()
    graph = make_graph(offer_then_ticket_route, tickets=tickets, store=store)
    c = cfg("no")

    graph.invoke({"question": "My monitor is flickering"}, c)
    graph.invoke({"question": "yes"}, c)
    graph.invoke(Command(resume=EMAIL), c)
    graph.invoke(Command(resume="no thanks"), c)

    assert tickets.created == []
    assert store.rows == {}
    assert reply(graph, c) == CANCELLED


def test_invalid_email_is_asked_again():
    graph = make_graph(offer_then_ticket_route)
    c = cfg("email")

    graph.invoke({"question": "My monitor is flickering"}, c)
    graph.invoke({"question": "yes"}, c)
    graph.invoke(Command(resume="not-an-email"), c)

    prompt = pending(graph, c)
    assert prompt["type"] == "email"
    assert "valid email" in prompt["message"]


def test_status_with_no_tickets():
    graph = make_graph(route=lambda q, offer: "ticket_status")
    c = cfg("none")

    graph.invoke({"question": "Any updates on my ticket?"}, c)
    graph.invoke(Command(resume=EMAIL), c)

    assert "couldn't find any tickets" in reply(graph, c)


def test_status_with_one_ticket_shows_details():
    tickets = FakeTickets()
    tickets.items[5] = {"id": 5, "title": "VPN", "status": "In Progress",
                        "url": "https://github.test/issues/5", "latest_comment": "Ordered."}
    store = FakeStore()
    store.rows[EMAIL] = [5]
    graph = make_graph(route=lambda q, offer: "ticket_status", tickets=tickets, store=store)
    c = cfg("one")

    graph.invoke({"question": "Any updates?"}, c)
    graph.invoke(Command(resume=EMAIL), c)

    text = reply(graph, c)
    assert "Ticket #5: VPN" in text
    assert "Status: In Progress" in text


def test_status_with_several_tickets_lets_user_choose():
    tickets = FakeTickets()
    tickets.items[5] = {"id": 5, "title": "VPN", "status": "Open", "url": "u5", "latest_comment": ""}
    tickets.items[6] = {"id": 6, "title": "Laptop", "status": "Closed", "url": "u6", "latest_comment": ""}
    store = FakeStore()
    store.rows[EMAIL] = [5, 6]
    graph = make_graph(route=lambda q, offer: "ticket_status", tickets=tickets, store=store)
    c = cfg("many")

    graph.invoke({"question": "Any updates?"}, c)
    graph.invoke(Command(resume=EMAIL), c)
    assert pending(graph, c)["type"] == "choose"

    graph.invoke(Command(resume="2"), c)
    assert "Ticket #6: Laptop" in reply(graph, c)


def test_out_of_scope_is_politely_refused():
    graph = make_graph(route=lambda q, offer: "out_of_scope")
    graph.invoke({"question": "What's the weather?"}, cfg("oos"))

    assert reply(graph, cfg("oos")) == OUT_OF_SCOPE
    assert pending(graph, cfg("oos")) is None


def test_github_failure_creates_no_local_record():
    tickets, store = FakeTickets(fail_create=True), FakeStore()
    graph = make_graph(offer_then_ticket_route, tickets=tickets, store=store)
    c = cfg("fail")

    graph.invoke({"question": "My monitor is flickering"}, c)
    graph.invoke({"question": "yes"}, c)
    graph.invoke(Command(resume=EMAIL), c)
    graph.invoke(Command(resume="yes"), c)

    assert store.rows == {}
    assert "couldn't reach the ticketing system" in reply(graph, c)


def test_kb_failure_shows_polite_message():
    def broken_kb(question):
        raise RuntimeError("OpenAI is down")

    graph = make_graph(route=lambda q, offer: "kb_question", kb=broken_kb)
    graph.invoke({"question": "How many leave days?"}, cfg("kbfail"))

    assert reply(graph, cfg("kbfail")) == SERVICE_DOWN
