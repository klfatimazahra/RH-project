# Lumen RH — Modular HR Assistant (Groq API)

A simple, cross-platform HR assistant built with **LangGraph**, **Pydantic**, **Groq API** (`llama-3.1-8b-instant`), and a SQLite web portal.

---

## 1. Architecture Overview

```text
Lumen/
├── .env.example                 # Template for GROQ_API_KEY, GROQ_MODEL, and portal settings
├── .gitignore                   # Excludes .env, .venv/, __pycache__/, databases, logs, caches
├── requirements.txt             # Python dependencies (pip)
├── Dockerfile                   # Container image running the web portal (Python 3.13)
├── compose.yaml                 # Docker Compose setup exposing http://127.0.0.1:8082
├── config.py                    # Centralized .env loader, pathlib paths, and Groq validation
├── llm/
│   └── llm_provider.py          # Simple GroqClient wrapper + factory with 429 retry logic
├── prompts/
│   └── prompt_templates.py      # Centralized V1 (zero-shot) and V2 (few-shot) prompts
├── tools/
│   ├── tool_registry.py         # Tool factory registering and bundling all HR tools
│   ├── policy_retriever.py      # Loads data/politique.txt and runs BM25 passage retrieval
│   ├── leave_balance.py         # Reads employee balances from data/soldes.csv
│   ├── hr_requests.py           # In-memory confirmation drafts and ticket store (API mode)
│   └── work_calendar.py         # Working days, public holidays, notice and weekly quota rules
├── nodes/
│   ├── node_builder.py          # Node factory wiring LangGraph nodes via dependency injection
│   ├── response_schema.py       # Shared Pydantic response model and standard messages
│   ├── intent_classifier.py     # Classifies route (question/action/hors) and policy section
│   ├── question_responder.py    # Balance shortcut, Groq (RAG / Direct), and rule fallback
│   ├── action_handler.py        # Date validation and draft token creation
│   └── scope_refusal.py         # Polite refusal for out-of-scope queries
├── graph/
│   └── hr_workflow.py           # Compiles the LangGraph StateGraph workflow
├── server/
│   ├── database.py              # SQLite connection, schema init, and demo seed data
│   ├── api_server.py            # Standalone HTTP API (POST /question)
│   └── web_portal.py            # Full web portal (sessions, auth, static UI, API routes)
├── evaluation/
│   ├── eval_cases.py            # Loads data/cas.csv and computes deterministic scores
│   ├── benchmark_runner.py      # Runs direct/RAG benchmarks with Groq
│   ├── answer_judge.py          # Groq LLM-as-a-judge evaluator + factual guardrails
│   ├── results_checker.py       # Integrity checker for comparatif.csv and essai*.json
│   └── langsmith_publisher.py   # Optional LangSmith dataset/experiment publisher
├── data/                        # politique.txt, soldes.csv, jours_feries.csv, cas.csv
├── static/                      # index.html, ui.js, ui.css, admin.js, lina.png
├── tests/                       # unittest suite (workflow, portal, auth, calendar, Groq client)
├── docs/                        # Project HTML guides, Demo-12-etapes.html, PPTX slides
├── mesures/                     # Empty folder reserved for evaluation outputs
└── resultats/                   # Empty folder reserved for archived evaluation outputs
```

---

## 2. Prerequisites

- **Docker Desktop** (recommended), **or** **Python 3.13+** with `pip`
- A **Groq API key** from <https://console.groq.com/keys>

---

## 3. Setup on Windows (PowerShell)

```powershell
cd Lumen
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `Lumen/.env` and paste your `GROQ_API_KEY` (never commit or share `.env`).
If `RH_EMPLOYEE`, `RH_ADMIN`, or `RH_KEY` are left empty, secure random values are generated and printed at startup.

---

## 4. Running the Project

### Option A: Docker Compose (Recommended)
```powershell
docker compose up --build -d
```
Open <http://127.0.0.1:8082/>.

Retrieve auto-generated demo credentials from container logs:
```powershell
docker compose logs --no-color portail | Select-String "Code E01 :" | Select-Object -Last 1
docker compose logs --no-color portail | Select-String "Code RH :" | Select-Object -Last 1
```

Run tests inside Docker:
```powershell
docker compose exec -T portail python -m unittest discover -s tests -v
```

### Option B: Run Locally with Python
```powershell
# Web portal (http://127.0.0.1:8080)
python -m server.web_portal

# Lightweight API only (POST /question with X-API-Key)
python -m server.api_server

# Unit tests
python -m unittest discover -s tests -v
```

### Evaluation Commands (Optional)
```powershell
python -m evaluation.benchmark_runner mesures
python -m evaluation.answer_judge mesures
python -m evaluation.results_checker mesures
python -m evaluation.langsmith_publisher mesures
```

---

## 5. Quick Troubleshooting

| Issue | Fix |
|---|---|
| `Missing GROQ_API_KEY` | Copy `.env.example` to `.env` inside `Lumen/` and paste your real Groq API key. |
| Port `8082` already in use | Stop the conflicting container/process or change `"127.0.0.1:8082:8080"` in `compose.yaml`. |
| `mesures/` or `resultats/` empty in Admin UI | Expected until you run `evaluation.benchmark_runner` and `evaluation.answer_judge`. |
| `401 Unauthorized` on `/question` API | Pass the `Clé API` printed at startup in the `X-API-Key` header. |
