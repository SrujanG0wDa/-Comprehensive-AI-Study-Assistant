import json
import os
import re
import uuid

import requests
import streamlit as st
try:
    from PyPDF2 import PdfReader
except ModuleNotFoundError:  # pragma: no cover
    PdfReader = None


DEFAULT_N8N_WEBHOOK = (
    "https://gost01.app.n8n.cloud/webhook/5e9b5df1-9736-4c6e-9818-507f715cb585/chat"
)

MODES = ["General Chat", "Exam Prep / Quiz", "Code Debugger", "Study Planner"]
MAX_DOC_CHARS_TO_SEND = 40_000


def _get_webhook_url() -> str:
    secrets_value = None
    try:
        secrets_value = st.secrets.get("N8N_WEBHOOK", None)
    except Exception:
        secrets_value = None

    return secrets_value or os.getenv("N8N_WEBHOOK") or DEFAULT_N8N_WEBHOOK


def _new_conversation(title: str = "New conversation") -> dict:
    return {"id": str(uuid.uuid4()), "title": title, "messages": []}


def _ensure_state() -> None:
    if "conversations" not in st.session_state:
        st.session_state.conversations = [_new_conversation()]
    if "active_conversation_id" not in st.session_state:
        st.session_state.active_conversation_id = st.session_state.conversations[0]["id"]
    if "mode" not in st.session_state:
        st.session_state.mode = MODES[0]
    if "doc_context" not in st.session_state:
        st.session_state.doc_context = ""
    if "doc_name" not in st.session_state:
        st.session_state.doc_name = None
    if "doc_sent_for_conversation" not in st.session_state:
        st.session_state.doc_sent_for_conversation = set()
    if "last_request_payload" not in st.session_state:
        st.session_state.last_request_payload = None
    if "last_error" not in st.session_state:
        st.session_state.last_error = None


def _reset_session() -> None:
    st.session_state.conversations = [_new_conversation()]
    st.session_state.active_conversation_id = st.session_state.conversations[0]["id"]
    st.session_state.doc_context = ""
    st.session_state.doc_name = None
    st.session_state.doc_sent_for_conversation = set()


def _get_active_conversation() -> dict:
    active_id = st.session_state.active_conversation_id
    for convo in st.session_state.conversations:
        if convo["id"] == active_id:
            return convo
    st.session_state.active_conversation_id = st.session_state.conversations[0]["id"]
    return st.session_state.conversations[0]


def _set_active(conversation_id: str) -> None:
    st.session_state.active_conversation_id = conversation_id


@st.cache_resource
def _http_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"Accept": "application/json, text/plain, */*"})
    return session


def _append_message(role: str, content: str) -> None:
    convo = _get_active_conversation()
    convo["messages"].append({"role": role, "content": content})

    if role == "user" and convo["title"] == "New conversation":
        convo["title"] = (content.strip().splitlines()[0][:40] or "Untitled").strip()


def _clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_pdf_text(uploaded_pdf) -> str:
    if PdfReader is None:
        raise ModuleNotFoundError(
            "PyPDF2 is not installed. Install dependencies with: "
            r".\.venv\Scripts\python.exe -m pip install -r requirements.txt"
        )
    reader = PdfReader(uploaded_pdf)
    parts: list[str] = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception:
            parts.append("")
    return _clean_text("\n".join(parts))


def _mode_instructions(mode: str) -> str:
    if mode == "Exam Prep / Quiz":
        return (
            "You are an exam prep assistant. Based on the conversation so far, generate exactly 3 "
            "multiple-choice questions. Each question must have 4 options (A-D) and clearly mark "
            "the correct answer. Keep questions grounded in the provided document context (if any)."
        )
    if mode == "Code Debugger":
        return (
            "You are a senior code debugger. Ask clarifying questions when needed, identify likely "
            "root causes, and propose minimal, correct fixes. Prefer actionable steps."
        )
    if mode == "Study Planner":
        return (
            "You are a study planner. Ask for the exam date, available daily time, and topics, then "
            "produce a realistic schedule with milestones and revision strategy."
        )
    return "You are a helpful general AI assistant."


def _doc_context_for_payload(conversation_id: str) -> tuple[str | None, bool]:
    doc_context = (st.session_state.doc_context or "").strip()
    if not doc_context:
        return None, False
    if conversation_id in st.session_state.doc_sent_for_conversation:
        return None, False
    return doc_context, True


def _build_payload(prompt: str) -> tuple[str, dict, dict]:
    convo = _get_active_conversation()
    conversation_id = convo["id"]
    mode = st.session_state.mode

    doc_context, include_doc = _doc_context_for_payload(conversation_id)

    payload = {
        "chatInput": prompt,
        "conversationId": conversation_id,
        "sessionId": conversation_id,
        "session_id": conversation_id,
        "mode": mode,
        "studyMode": mode,
        "subject": mode,
        "instructions": _mode_instructions(mode),
        "docContextIncluded": include_doc,
        "docName": st.session_state.doc_name,
    }

    if mode == "Exam Prep / Quiz":
        payload["examPrep"] = {"numQuestions": 3, "format": "mcq"}

    if include_doc and doc_context:
        clipped = doc_context[:MAX_DOC_CHARS_TO_SEND]
        payload["docContext"] = clipped
        payload["doc_context"] = clipped

    params = {"sessionId": conversation_id}
    return conversation_id, payload, params


def _post_chat(webhook_url: str, prompt: str, timeout_s: int = 60):
    session = _http_session()
    conversation_id, payload, params = _build_payload(prompt)
    st.session_state.last_request_payload = {
        k: v for k, v in payload.items() if k not in {"docContext", "doc_context"}
    }
    st.session_state.last_error = None

    response = session.post(
        webhook_url,
        json=payload,
        params=params,
        timeout=timeout_s,
        stream=True,
    )
    response.raise_for_status()

    if payload.get("docContextIncluded"):
        st.session_state.doc_sent_for_conversation.add(conversation_id)

    assistant_text = ""
    for raw_line in response.iter_lines(decode_unicode=True):
        if not raw_line:
            continue
        line = raw_line.strip()
        if not line:
            continue

        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            assistant_text += line
            yield assistant_text
            continue

        if isinstance(data, dict) and data.get("type") == "item":
            assistant_text += str(data.get("content", ""))
            yield assistant_text
            continue

        if isinstance(data, dict) and "content" in data:
            assistant_text += str(data.get("content", ""))
            yield assistant_text


_ensure_state()

st.set_page_config(page_title="Comprehensive AI Study Assistant", page_icon="🤖", layout="wide")

st.title("🤖 Comprehensive AI Study Assistant")
st.subheader(f"Subject: {st.session_state.mode}")


with st.sidebar:
    st.header("Controls")

    st.session_state.mode = st.selectbox(
        "Mode",
        options=MODES,
        index=MODES.index(st.session_state.mode) if st.session_state.mode in MODES else 0,
    )

    webhook_url = st.text_input("n8n webhook", value=_get_webhook_url(), type="password")

    st.markdown("---")
    st.header("PDF Upload")
    if PdfReader is None:
        st.error(
            "PDF support is unavailable because `PyPDF2` is not installed for the Python "
            "interpreter running this app.\n\n"
            "Run Streamlit using the project venv:\n"
            r"`.\.venv\Scripts\python.exe -m streamlit run .\app.py`"
        )
    uploaded_pdf = st.file_uploader("Upload PDF", type=["pdf"], label_visibility="collapsed")
    if uploaded_pdf:
        try:
            st.session_state.doc_context = _extract_pdf_text(uploaded_pdf)
            st.session_state.doc_name = uploaded_pdf.name
            st.session_state.doc_sent_for_conversation = set()
            st.success(f"Loaded: {uploaded_pdf.name}")
        except Exception as e:
            st.error(f"PDF read failed: {e}")

    if st.session_state.doc_context:
        st.caption(
            f"PDF context loaded ({len(st.session_state.doc_context):,} chars). "
            "Sent only once per chat."
        )
        with st.expander("Preview (first 1,000 chars)"):
            st.text(st.session_state.doc_context[:1000])

        if st.button("Clear PDF context", use_container_width=True):
            st.session_state.doc_context = ""
            st.session_state.doc_name = None
            st.session_state.doc_sent_for_conversation = set()
            st.rerun()

    st.markdown("---")
    if st.button("Reset chat + context", use_container_width=True):
        _reset_session()
        st.rerun()

    st.markdown("---")
    with st.expander("Diagnostics"):
        st.write("Conversation ID:", _get_active_conversation()["id"])
        st.write("Doc loaded:", bool(st.session_state.doc_context))
        if st.session_state.doc_context:
            st.write("Doc chars:", len(st.session_state.doc_context))
            st.write(
                "Doc already sent for this chat:",
                _get_active_conversation()["id"] in st.session_state.doc_sent_for_conversation,
            )
        if st.session_state.last_request_payload:
            st.json(st.session_state.last_request_payload)
        if st.session_state.last_error:
            st.error(st.session_state.last_error)

    st.header("Chat History")

    col_new, col_delete = st.columns(2)
    with col_new:
        if st.button("New chat", use_container_width=True):
            st.session_state.conversations.insert(0, _new_conversation())
            _set_active(st.session_state.conversations[0]["id"])
            st.rerun()
    with col_delete:
        if st.button("Delete chat", use_container_width=True):
            active = _get_active_conversation()
            st.session_state.conversations = [
                c for c in st.session_state.conversations if c["id"] != active["id"]
            ] or [_new_conversation()]
            _set_active(st.session_state.conversations[0]["id"])
            st.rerun()

    active = _get_active_conversation()
    options = {c["title"]: c["id"] for c in st.session_state.conversations}
    selected_title = st.radio(
        "Select chat",
        options=list(options.keys()),
        index=list(options.values()).index(active["id"]),
        label_visibility="collapsed",
    )
    _set_active(options[selected_title])

    st.markdown("---")
    st.write("Messages:", len(_get_active_conversation()["messages"]))

    if _get_active_conversation()["messages"]:
        chat_text = "\n".join(
            f"{m['role']}: {m['content']}" for m in _get_active_conversation()["messages"]
        )
        st.download_button(
            "Download chat",
            chat_text,
            file_name=f"chat_{_get_active_conversation()['id']}.txt",
            use_container_width=True,
        )


for msg in _get_active_conversation()["messages"]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])


prompt = st.chat_input("Type your message...")
if prompt:
    _append_message("user", prompt)
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        placeholder = st.empty()
        placeholder.markdown("Thinking...")

        try:
            bot_reply = ""
            if st.session_state.mode == "Exam Prep / Quiz":
                placeholder.markdown("Creating 3 quiz questions...")
            for partial in _post_chat(webhook_url, prompt):
                bot_reply = partial
                placeholder.markdown(bot_reply)
            placeholder.markdown(bot_reply or "...")
        except requests.HTTPError as e:
            bot_reply = f"HTTP error: {e}"
            st.session_state.last_error = bot_reply
            placeholder.markdown(bot_reply)
        except requests.RequestException as e:
            bot_reply = f"Request error: {e}"
            st.session_state.last_error = bot_reply
            placeholder.markdown(bot_reply)
        except Exception as e:
            bot_reply = f"Error: {e}"
            st.session_state.last_error = bot_reply
            placeholder.markdown(bot_reply)

    _append_message("assistant", bot_reply)
