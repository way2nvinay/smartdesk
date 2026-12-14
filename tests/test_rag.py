from langchain_core.documents import Document

from smartdesk.rag import NO_ANSWER, answer_from_kb


def hit(text, score, source="passwords_and_mfa.md"):
    return (Document(page_content=text, metadata={"source": source}), score)


def fail_if_called(*args, **kwargs):
    raise AssertionError("the LLM should not be called")


def test_low_score_escalates_without_calling_llm():
    result = answer_from_kb(
        "Where do I park?",
        retriever=lambda q: [hit("Passwords...", 0.05)],
        ask=fail_if_called,
    )
    assert result is None


def test_no_hits_escalates():
    assert answer_from_kb("anything", retriever=lambda q: [], ask=fail_if_called) is None


def test_no_answer_marker_escalates():
    result = answer_from_kb(
        "What is the cafeteria menu?",
        retriever=lambda q: [hit("Leave policy...", 0.9, "leave_policy.md")],
        ask=lambda system, question: NO_ANSWER,
    )
    assert result is None


def test_grounded_answer_returns_text_and_sources():
    context_seen = {}

    def ask(system, question):
        context_seen["system"] = system
        return "Use the Self-Service Password Portal."

    result = answer_from_kb(
        "How do I reset my password?",
        retriever=lambda q: [hit("Reset via the portal.", 0.8), hit("MFA...", 0.6)],
        ask=ask,
    )
    assert result == {
        "answer": "Use the Self-Service Password Portal.",
        "sources": ["passwords_and_mfa.md"],
    }
    assert "Reset via the portal." in context_seen["system"]
