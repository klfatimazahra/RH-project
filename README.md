# Lumen RH

Lumen RH est un assistant conversationnel pour les demandes de ressources humaines.
Il répond aux questions sur la politique RH, consulte les soldes de congés, prépare
des demandes de congé ou de télétravail et refuse les questions hors sujet.

Le projet utilise Python, LangGraph, Pydantic, SQLite et l’API Groq. Il fournit une
interface employé, un espace administrateur et un module d’évaluation des modèles.

## Démarrage rapide — Docker recommandé

Depuis le dossier `Lumen` :

```powershell
Copy-Item .env.example .env
```

Renseignez `GROQ_API_KEY` dans `.env`. Pour activer le lien et la synchronisation
LangSmith, renseignez également `LANGSMITH_API_KEY` et l’URL exacte de votre projet :

```env
LANGSMITH_PROJECT=assistant-rh-sujet9
LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com
LANGSMITH_WORKSPACE_ID=<workspace-id>
LANGSMITH_PROJECT_URL=https://aws.smith.langchain.com/o/<workspace-id>/projects/p/<project-id>
```

Puis lancez :

```powershell
docker compose up --build -d
```

Ouvrez <http://127.0.0.1:8082/>.

Pour suivre les logs ou arrêter le projet :

```powershell
docker compose logs -f portail
docker compose down
```
## login with the default password 
- Pour un Employee : `E01` , `RH_EMPLOYEE`(password)
- Pour un ADMIN : `admin` , `RH_ADMIN`(adminpassword)
## Fonctionnement général

- `data/` contient la politique RH, les soldes, les jours fériés et les cas de test.
- `nodes/`, `graph/` et `tools/` contiennent la logique de l’assistant.
- `server/` fournit le portail web et l’API.
- `static/` contient l’interface utilisateur.
- `evaluation/` contient la calibration, l’évaluation et le stockage des résultats.
- `tests/` contient les tests automatisés.

## LangSmith dans l’espace Admin

La page Admin **Évaluation** contient une carte LangSmith avec le bouton
**Ouvrir LangSmith**. Pour utiliser le lien exact de votre workspace, ajoutez dans
`.env` :

```env
LANGSMITH_PROJECT=assistant-rh-sujet9
LANGSMITH_PROJECT_URL=https://smith.langchain.com/o/<workspace>/projects/p/<project>
```

La carte est visible uniquement par `RH_ADMIN`. Elle permet aussi de synchroniser
les datasets et les résultats déjà enregistrés, sans relancer Groq.

Commandes Docker disponibles :

```powershell
# Statut et URL directe du projet LangSmith
docker compose exec -T portail python -m evaluation.langsmith_sync status

# Synchroniser les datasets locaux
docker compose exec -T portail python -m evaluation.langsmith_sync datasets

# Synchroniser les résultats existants sans nouvel appel Groq
docker compose exec -T portail python -m evaluation.langsmith_sync results

# Tout synchroniser
docker compose exec -T portail python -m evaluation.langsmith_sync all
```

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
│   ├── store.py                 # Atomic latest snapshots + timestamped history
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
