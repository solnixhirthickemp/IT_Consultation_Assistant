# IT Consultant AI — Solution Builder

An agentic pipeline that turns a one-paragraph project brief into a full set of IT consultant deliverables: requirements, task breakdown, API contracts, cost estimation, and 8 professional documents — all generated live with a real-time reasoning UI.

**Powered by NVIDIA NIM** (Llama 3.3 70B + Nemotron Super 49B) via OpenAI-compatible API.

---

## Pipeline

```
Client Brief → BA Machine → PM Machine → Estimation Engine → Docs Machine
                  ↕                                              ↓
          Clarification Q&A                              8 Deliverables
```

| Stage | What it does |
|-------|-------------|
| **BA Machine** | Classifies brief, asks clarification questions, generates structured requirements, runs quality critic |
| **PM Machine** | Creates dev tasks, sprint plan, API contract, database schema, runs quality critic |
| **Estimation Engine** | Rules-based effort/cost estimation with risk buffers and critical path |
| **Docs Machine** | Generates 8 documents: Executive Summary, SOW, Architecture, Estimation Table, Risk Register, Tech Recommendation, API Reference, README |

---

## Quick Start

### 1. Clone

```bash
git clone https://github.com/solnixhirthickemp/IT_Consultation_Assistant.git
cd IT_Consultation_Assistant
```

### 2. Get NVIDIA API Key (Free)

1. Go to [build.nvidia.com](https://build.nvidia.com)
2. Sign in / create free account
3. Click any model → "Get API Key"
4. Copy your `nvapi-...` key

### 3. Set up environment

```bash
# Create .env from template
cp .env.example .env

# Paste your NVIDIA API key into .env
# Edit the line: NVIDIA_API_KEY=nvapi-YOUR_KEY_HERE
```

### 4. Install dependencies

```bash
# Using pip (Python 3.12+)
pip install -e .

# Or install directly
pip install -r requirements.txt
```

> **Note:** If you don't have `requirements.txt`, use `pip install -e .` — it reads from `pyproject.toml`.

### 5. Run the server

```bash
python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8003 --reload
```

### 6. Open the UI

Go to **http://localhost:8003** in your browser.

1. Type a project brief (e.g. *"We need a supplier portal for a manufacturing company. Suppliers upload invoices, admins approve or reject with comments. Email notifications on status change. 500 suppliers."*)
2. Click **Run Analysis**
3. Answer clarification questions when prompted
4. Watch the pipeline execute in real-time with SSE streaming
5. Download generated documents when complete

---

## Tech Stack

- **Backend:** FastAPI + SSE (Server-Sent Events)
- **LLM:** NVIDIA NIM (Llama 3.3 70B for speed, Nemotron Super 49B for reasoning)
- **State:** File-based persistence (no database required)
- **Frontend:** Vanilla HTML/CSS/JS — single page, no build step
- **Orchestration:** Checkpoint-based pipeline with resume support

## Project Structure

```
src/
├── api/main.py            # FastAPI app, SSE pipeline orchestration
├── ui/index.html           # Single-page UI with real-time log
├── nodes/
│   ├── ba_machine.py       # Business Analyst agent
│   ├── pm_machine.py       # Project Manager agent
│   ├── estimation.py       # Rules-based estimation engine
│   └── docs_machine.py     # Document generation agent
├── agents/                 # LLM prompt templates (markdown)
├── config/
│   ├── settings.py         # Environment config
│   ├── models.py           # NIM model registry
│   └── manifest.py         # Pipeline constants
├── state/
│   ├── schema.py           # Pydantic models for all pipeline state
│   └── store.py            # File-based state persistence
├── orchestrator/
│   └── checkpoint.py       # Node checkpoint system
├── validators/             # Contract validators (BA, PM)
├── brain/context.py        # Cross-stage context synthesis
├── nim/client.py           # NVIDIA NIM API client
└── utils/                  # JSON extraction, retry, brain synthesis
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/` | Serve UI |
| `POST` | `/api/pipeline/start` | Start new pipeline |
| `POST` | `/api/pipeline/{id}/answer` | Submit clarification answers |
| `POST` | `/api/pipeline/{id}/retry` | Resume pipeline from checkpoint |
| `GET` | `/api/pipeline/{id}/status` | Get pipeline status |
| `GET` | `/api/pipeline/{id}/stream` | SSE event stream |
| `GET` | `/api/pipeline/{id}/docs` | Get all generated documents |
| `GET` | `/api/pipeline/{id}/docs/{doc}` | Get specific document |

---

## License

MIT
