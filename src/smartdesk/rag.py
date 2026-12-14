"""Grounded answers from the knowledge base.

Escalation happens in two places (both are explained in the README):
  1. Retrieval score below RELEVANCE_THRESHOLD, or no hits at all -> return None.
  2. The LLM answers NO_ANSWER because the context does not contain the answer -> return None.
"""
import logging
from typing import Callable, Optional

from langchain_openai import ChatOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from smartdesk.config import CHAT_MODEL, RELEVANCE_THRESHOLD
from smartdesk.ingest import get_store

log = logging.getLogger(__name__)

NO_ANSWER = "NO_ANSWER"

SYSTEM_PROMPT = """You are SmartDesk, the IT and HR help-desk assistant for NovaTech Solutions.
Answer ONLY using the context below. If the context does not contain the answer, reply with exactly: NO_ANSWER
Be polite and concise. Never invent URLs, phone numbers, policy numbers or amounts.

Context:
{context}"""


def retrieve(question: str, k: int = 4):
    """Return a list of (Document, relevance_score), best first."""
    return get_store().similarity_search_with_relevance_scores(question, k=k)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def ask_llm(system: str, question: str) -> str:
    """One LLM call, retried with backoff on transient failures."""
    msg = ChatOpenAI(model=CHAT_MODEL, temperature=0).invoke(
        [("system", system), ("human", question)]
    )
    return str(msg.content).strip()


def answer_from_kb(
    question: str,
    retriever: Callable = retrieve,
    ask: Callable = ask_llm,
) -> Optional[dict]:
    """Return {'answer': str, 'sources': [file names]} or None when the agent should escalate."""
    hits = retriever(question)
    if not hits or hits[0][1] < RELEVANCE_THRESHOLD:
        log.info("Escalating: best score %s", hits[0][1] if hits else None)
        return None

    context = "\n\n---\n\n".join(doc.page_content for doc, _ in hits)
    text = ask(SYSTEM_PROMPT.format(context=context), question)
    if not text or text.startswith(NO_ANSWER):
        return None

    sources = sorted({doc.metadata.get("source", "unknown") for doc, _ in hits})
    return {"answer": text, "sources": sources}
