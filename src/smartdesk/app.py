"""Streamlit chat UI for SmartDesk AI.

Run:  streamlit run src/smartdesk/app.py
"""
import logging
import uuid

import streamlit as st
from langgraph.types import Command

from smartdesk.graph import build_graph

log = logging.getLogger(__name__)

WELCOME = "Hi! Ask me an IT or HR question, or ask about a support ticket you raised."

st.set_page_config(page_title="SmartDesk AI", page_icon="🛠️")
st.title("SmartDesk AI · IT & HR Help Desk")


def new_chat() -> None:
    st.session_state.graph = build_graph()
    st.session_state.thread_id = str(uuid.uuid4())
    st.session_state.messages = [{"role": "assistant", "content": WELCOME}]


if "graph" not in st.session_state:
    new_chat()

config = {"configurable": {"thread_id": st.session_state.thread_id}}


def paused_request():
    """If the agent is waiting for the user (email, confirmation, choice), return what it asked."""
    snap = st.session_state.graph.get_state(config)
    if snap.next and snap.tasks and snap.tasks[0].interrupts:
        return snap.tasks[0].interrupts[0].value
    return None


def current_reply() -> str:
    request = paused_request()
    if request:
        text = request["message"]
        if request.get("summary"):
            text += f"\n\n```\n{request['summary']}\n```"
        return text
    values = st.session_state.graph.get_state(config).values
    return values.get("reply") or "..."


with st.sidebar:
    st.caption("Your chat is kept until you start a new one.")
    if st.button("Start a new chat"):
        new_chat()
        st.rerun()

for message in st.session_state.messages:
    st.chat_message(message["role"]).write(message["content"])

if user_text := st.chat_input("Ask an IT or HR question..."):
    st.session_state.messages.append({"role": "user", "content": user_text})
    try:
        if paused_request() is not None:
            st.session_state.graph.invoke(Command(resume=user_text), config)
        else:
            st.session_state.graph.invoke({"question": user_text}, config)
        reply = current_reply()
    except Exception:
        log.exception("Chat turn failed")
        reply = "Sorry, something went wrong. Please try again."
    st.session_state.messages.append({"role": "assistant", "content": reply})
    st.rerun()
