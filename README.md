# Comprehensive AI Study Assistant (Streamlit + n8n)

A Streamlit web app that acts as a multi-mode **AI Study Assistant** and delegates responses to an **n8n webhook**. It supports:
- General chat
- Exam prep / quiz generation
- Code debugging help
- Study planning
- Optional PDF upload to provide document context (sent only once per chat to reduce token usage)

---

## Vision

Build a single, simple interface for learners to:
- Chat about any topic and get quick explanations
- Generate quiz questions for active recall
- Debug code with structured guidance
- Create a realistic study plan and revision schedule
- Ground answers in an uploaded PDF (notes, syllabus, book chapter, etc.)

The app is intentionally lightweight: it focuses on UI + session management and leaves “AI orchestration” (models, tools, memory, retrieval, safety) to **n8n**.

---

## Primary Use Cases

- **Students**: upload lecture PDFs and ask questions; generate MCQs for practice.
- **Exam prep**: quickly create 3 MCQs from your current topic or from a document.
- **Developers**: paste errors/logs and ask for debugging steps.
- **Self-learners**: request a study schedule and track progress across chats.

---

## Features (What users need)

### Modes
Select a mode in the sidebar:
- **General Chat**: open-ended assistant behavior.
- **Exam Prep / Quiz**: instructs the backend to generate **exactly 3 MCQs** (A–D) and mark the correct answer.
- **Code Debugger**: “senior developer” style debugging and minimal-fix recommendations.
- **Study Planner**: asks for constraints (exam date, time/day, topics) and produces a schedule.

### PDF Upload (optional)
- Upload a **PDF** in the sidebar.
- Text is extracted via `PyPDF2`.
- The extracted text is stored in `st.session_state.doc_context`.
- To save costs, the PDF text is sent to n8n **only once per conversation** (the first request after upload).

### Chat History
- Create multiple chats, switch between them, delete them, download the transcript.

### Diagnostics
Sidebar Diagnostics shows:
- Conversation/session ID
- Whether PDF context exists and whether it has already been sent
- The last request payload (excluding the full PDF text)
- Last request error (if any)

---

## Technical Stack

- **Frontend/UI**: Streamlit (`app.py`)
- **HTTP client**: `requests` (calls n8n webhook)
- **PDF extraction**: `PyPDF2`
- **Orchestration/AI workflow**: n8n (webhook endpoint)
- **Deployment target**: Streamlit Community Cloud (recommended) or any server with Python

Files:
- App entry: `app.py`
- Dependencies: `requirements.txt`
- Python runtime (Cloud): `runtime.txt`
- Secrets example: `.streamlit/secrets.toml.example`

---

## Models Used

This repository **does not hardcode** a model.

The model(s) are selected and configured **inside your n8n workflow** (for example, an OpenAI Chat Model node or another provider’s LLM node).

Recommended README practice:
- Document the model name(s) in your n8n workflow notes (and mirror them here once finalized), e.g.:
  - Provider: OpenAI / Anthropic / local model / etc.
  - Model: `<fill in from your n8n config>`
  - Temperature / max tokens: `<fill in>`

---

## n8n Workflow (Expected)

### Webhook
The app calls an n8n webhook URL:
- Default: `DEFAULT_N8N_WEBHOOK` in `app.py`
- Recommended: set `N8N_WEBHOOK` as a secret (see below)

### Payload contract (what Streamlit sends)
Every chat message sends JSON similar to:
```json
{
  "chatInput": "user message",
  "conversationId": "uuid",
  "sessionId": "uuid",
  "session_id": "uuid",
  "mode": "Exam Prep / Quiz",
  "studyMode": "Exam Prep / Quiz",
  "subject": "Exam Prep / Quiz",
  "instructions": "mode-specific instruction string",
  "docContextIncluded": true,
  "docName": "file.pdf",
  "docContext": "extracted pdf text (only once per conversation)",
  "doc_context": "same as docContext (compatibility)",
  "examPrep": { "numQuestions": 3, "format": "mcq" }
}
```

Notes:
- `sessionId` is included because many n8n templates require it.
- `docContext` / `doc_context` is included only once per conversation to reduce token usage.

### Expected response format (streaming)
The Streamlit app supports **JSON Lines** streaming. It works best if n8n returns lines like:
```json
{"type":"item","content":"Hello"}
{"type":"item","content":" world"}
```
If a line is not valid JSON, it’s treated as plain text and appended.

### Minimal suggested n8n flow (high-level)
1. **Webhook** (receives payload)
2. **(Optional) Set/Normalize** fields (ensure `sessionId`, `mode`, `instructions`, `docContext`)
3. **LLM / AI Agent** node (uses `instructions` + `chatInput` + optional `docContext`)
4. **Respond to Webhook** using streaming JSON lines with `content`

If your workflow currently says “No session ID found”, ensure it reads `sessionId` from the body or query params.

---

## Configuration (Secrets)

### Local development
Create `.streamlit/secrets.toml` (do **not** commit it):
```toml
N8N_WEBHOOK = "https://your-n8n-domain/webhook/.../chat"
```

You can copy:
- `.streamlit/secrets.toml.example`

### Streamlit Community Cloud
In the Streamlit app settings → **Secrets**, add:
```toml
N8N_WEBHOOK = "https://your-n8n-domain/webhook/.../chat"
```

---

## Run Locally

Windows PowerShell from the project folder:
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run .\app.py
```

Open:
- `http://localhost:8501` (Streamlit will print the actual port)

---

## Deploy to Streamlit Community Cloud (GitHub)

1. Push this repo to GitHub (public or private).
2. Go to Streamlit Community Cloud → **New app**.
3. Choose your repo, branch, and set **Main file path** to `app.py`.
4. Add the `N8N_WEBHOOK` secret.
5. Deploy.

This repo includes `runtime.txt` to pin a compatible Python version for Streamlit Cloud.

---

## Troubleshooting

### “ModuleNotFoundError: No module named 'PyPDF2'”
You’re running with a Python interpreter that doesn’t have dependencies installed.
Run with the project venv:
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run .\app.py
```

### Chatbot not responding / “No session ID found”
Your n8n workflow likely expects `sessionId`. The app sends `sessionId`, `session_id`, and `conversationId`.
Update the workflow to read one of these fields.

### PDF context not affecting answers
PDF text is sent only once per conversation.
If you want to resend it:
- Click **Clear PDF context**, re-upload, then send your next message.

---

## Security Notes

- Treat `N8N_WEBHOOK` like a secret if it can be abused.
- Prefer storing secrets in Streamlit secrets (local file ignored by git + Cloud secrets UI).
- If deploying publicly, consider adding authentication in front of n8n or using signed tokens.

---

## Roadmap (optional ideas)

- Add citations/quotes for PDF answers (with page numbers)
- Add message-level “Regenerate” and “Copy” actions
- Add persistent storage (database) instead of in-memory session state
- Add per-mode prompt templates and rubric-based grading for quiz answers

