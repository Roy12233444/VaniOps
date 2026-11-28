<div align="center">

# VaniOps (`VAANIOPS-PS02`) — Voice-First Autonomous Supply Chain & ERP Copilot

### Multimodal Vernacular Voice-to-ERP Execution, Deterministic Policy Guardrails & Crash-Safe SQLite WAL Reconciliation

**Build with Google Gemini Challenge**  
**Track:** Agentic Supply Chain & Operations (`VAANIOPS-PS02`) · **Author:** Sourav Ray ([`@Roy12233444`](https://github.com/Roy12233444))

[![Python](https://img.shields.io/badge/Python-3.12-2563EB?style=for-the-badge)](backend/pyproject.toml)
[![Gemini](https://img.shields.io/badge/Gemini_2.5-Native_Audio_%26_Vision-4F46E5?style=for-the-badge)](backend/app/agents/adk_orchestrator.py)
[![Google ADK](https://img.shields.io/badge/Google_ADK-FunctionTool_Orchestration-059669?style=for-the-badge)](backend/app/agents/mcp_toolset.py)
[![Zero Docker](https://img.shields.io/badge/Render_Ready-Zero_Docker_Unified_SPA-0F172A?style=for-the-badge)](render.yaml)

</div>

---

## Live Architecture & Deliverables

| Layer / Surface | Implementation | Details |
| :--- | :--- | :--- |
| **Unified AI Workspace** | React 19 + TypeScript + Tailwind CSS v4 (`frontend/dist/`) | AI-Chat-First dispatch stream, inline GST/HITL cards, AudioWorklet `16kHz/24kHz` composer, ERP Vault, and Agent Ops |
| **Single-Mutation Control Plane** | FastAPI + SQLite WAL (`backend/app/main.py`) | Serves React SPA, `/assets`, `/worklets`, REST `/api/*`, `/health`, and `WS /ws/voice/{session_id}` from one process |
| **Multimodal AI Orchestrator** | Google ADK + `google-genai` (`gemini-2.5-flash-native-audio-latest` & `gemini-2.5-flash`) | Bidirectional live voice (`StreamingMode.BIDI`), Agent 4 Snap-Parchi OCR Vision, and grounded Copilot Q&A |
| **Zero-Docker Cloud Runtime** | [`requirements.txt`](requirements.txt) · [`Procfile`](Procfile) · [`render.yaml`](render.yaml) | Native Python 3.12 deployment on Render Free Tier with `cron-job.org` keep-alive on `/health` |

---

## 60-Second Judge Live Verification Guide

Open the workspace (`http://127.0.0.1:8000` locally or your Render `*.onrender.com` URL) and test every capability in under a minute:

1. **Verify Live AI & Storage Engines (`Top Bar`):**
   Confirm the emerald **`SQLite WAL Active`** pill, **`Gemini 2.5 Live Audio`** indicator, and metered **`TTFA / Latency / Cost per op`** telemetry.
2. **Test Multilingual Text, Voice & Snap-Parchi (`AI Dispatch Chat`):**
   - Click **Live Voice** in the bottom floating composer to open a full-duplex `16kHz/24kHz` AudioWorklet WebSocket stream (`/ws/voice/{session_id}`) with persona selection (`Zephyr`, `Kore`, `Puck`, `Charon`, `Fenrir`).
   - Click the **Camera** (upload photo) or **Sample Parchi** icon to run **Agent 4 Snap-Parchi Vision OCR** (`POST /api/intents/parchi`).
   - Type any Hinglish order (e.g., `"Patel Supermart ko 3 peti Tata Salt 2kg bhej do"`) or ERP question (`"Sharma General Store ka current credit headroom kitna hai?"`).
3. **Trigger `Hero Credit Breach` (`1-Click Demo Presets`):**
   - Observe the inline **Workflow & GST Invoice Card** alongside **Supervisor HITL & RiskSentinel** (`Volume Spike`, `Overdue Aging`, `FEFO`, `CREDIT_LIMIT_EXCEEDED`).
   - Resolve via **Agent 1 Recovery Plans** (Split Credit+UPI, Cap to Credit, Swap SKU) **or** authorize with `X-Supervisor-Token` + `Approve Override`, then click **`Confirm Read-Back & Commit`**.
4. **Trigger `Sharma vs Sharda Tie`:**
   - Observe the amber **`PARTY_DISAMBIGUATION_REQUIRED`** guard locking downstream policy until you select a matching buyer candidate.
5. **Run `Voice Undo (Reverse)` & Audit Forensics (`ERP Ledger Vault` & `Agent Ops`):**
   - Reverse a committed dispatch with zero row deletions: SQLite appends a compensating `REVERSAL` row, restores credit & FEFO batch stock, and voids pending replenishment POs (`VOIDED_BY_REVERSAL`).
   - Inspect **Agent Ops (POs & Comms)** for **Agent 3 Auto-POs**, **Agent 5 Party Operational Memory**, and the **Multi-Channel WhatsApp / SMS / Owner Digest** phone preview.

---

## System Architecture

```mermaid
flowchart LR
    U["User: Live Voice (16kHz/24kHz) / Hinglish Text / Snap-Parchi Photo"] --> A["MultimodalComposer & FastAPI Transport"]
    A --> B["Google ADK Live Orchestrator (Gemini 2.5 Audio & Vision)"]
    B --> C["8 Non-Blocking MCP FunctionTools (Read/Propose Only)"]
    C --> D["Single Mutation Authority: WorkflowService"]
    D --> E["4-Gate Deterministic Policy Engine + ?mode=ro RiskSentinel"]
    E -->|Disambiguation / Hold| F["Amber Tie Chips or 120s X-Supervisor-Token HITL Gate"]
    E -->|Cleared + Read-Back Commit| G["SQLite WAL Append-Only Ledger, FEFO Stock, Agent 3 POs & Agent 5 Memory"]
```

---

## Non-Negotiable Invariant Matrix (`I-01`–`I-15` & `F-01`–`F-12`)

| Guardrail | Domain | Runtime Guarantee |
| :--- | :--- | :--- |
| **Single Mutation Authority** | Domain & DB | LLMs and ADK tools never generate raw SQL; every state transition executes deterministically inside `WorkflowService`. |
| **No AI Self-Approval (`F-08`)** | HITL Security | `AWAITING_HITL_APPROVAL` requires a human-supplied `X-Supervisor-Token` validated via constant-time HMAC comparison. |
| **Optimistic Concurrency** | Workflow State | Every resolution, HITL decision, commit, and reversal validates `expected_state_version` + SHA-256 `payload_hash` (`120s` TTL). |
| **Append-Only Ledger (`F-11`)** | SQLite Triggers | `trg_ledger_no_update`, `trg_ledger_no_delete`, `trg_audit_no_update`, `trg_audit_no_delete` enforce zero-deletion reversals (`REVERSAL`). |
| **Commit-Only Buyer Memory** | Agent 5 Memory | Operational preferences (`preferred_van_id`, `default_payment_mode`, `top_skus_json`) update solely on `COMMITTED` orders. |

---

## Repository Structure

```text
VaniOps/
├── backend/
│   ├── app/
│   │   ├── agents/                 # adk_orchestrator.py, mcp_toolset.py, memory_promoter.py, replenishment_agent.py, telemetry.py
│   │   ├── db/                     # database.py (SQLite WAL + triggers), seed.py
│   │   ├── domain/                 # models.py, policy_engine.py, resolver.py, risk_sentinel.py, workflow_service.py
│   │   ├── config.py               # Dual-mode Gemini (AI Studio / Vertex AI) & canonical policy settings
│   │   └── main.py                 # FastAPI REST, WS /ws/voice/{session_id}, and unified static SPA host
│   ├── tests/                      # Pytest backend & static SPA regression suite (29 tests)
│   └── pyproject.toml
├── frontend/
│   ├── public/worklets/            # Off-thread 16kHz mic capture & 24kHz ring-buffer AudioWorklet processors
│   ├── src/
│   │   ├── api/vaniopsApi.ts       # Typed REST client bound to FastAPI
│   │   ├── components/             # UnitEconomicsBar, Sidebar, ChatDispatchWorkspace, OrderWorkflowCard, HitlRiskCard, MultimodalComposer, ErpLedgerVaultView, AgentOpsView
│   │   └── App.tsx
│   └── dist/                       # Pre-compiled production SPA assets served directly by FastAPI
├── docs/
│   └── VAANIOPS_KILL_CRITIC_ARCHITECTURE.md
├── .env.example                    # Environment configuration template (secrets excluded via .gitignore)
├── .python-version                 # Python 3.12 runtime pin
├── Procfile                        # Render start command
├── render.yaml                     # Render Free Tier Python Web Service blueprint
├── requirements.txt                # Production Python dependencies
└── README.md
```

---

## REST & WebSocket Control Plane Reference

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/`, `/assets/*`, `/worklets/*` | Serves the compiled React SPA, AudioWorklets (`16kHz`/`24kHz`), and sample assets from one FastAPI origin |
| `GET` | `/health` | DB WAL health check, active `auth_mode`, and configured Gemini model (`0` LLM tokens — safe for keep-alive) |
| `GET` | `/api/erp/overview` | Returns live parties, inventory batches, double-entry ledger, reorder POs, buyer memory, audit events, and telemetry |
| `GET` | `/api/workflows` | Lists active & historical workflows hydrated with items, policy checks, recovery plans, HITL, and RiskSentinel briefs |
| `POST` | `/api/demo/preset/{preset_id}` | Executes deterministic `HERO_CREDIT_BREACH`, `SHARMA_SHARDA_TIE`, or `VOICE_UNDO` scenarios in SQLite WAL |
| `POST` | `/api/intents/text` | Parses vernacular order text into a validated workflow snapshot |
| `POST` | `/api/intents/parchi` | Runs **Agent 4 Gemini 2.5 Vision OCR** on uploaded invoice/parchi images |
| `POST` | `/api/workflows/{id}/resolve` | Applies Party Disambiguation or **Agent 1 Deterministic Recovery Plans** |
| `POST` | `/api/hitl/{approval_id}/decide` | Fail-closed Supervisor HITL override (`X-Supervisor-Token` HMAC gate) |
| `POST` | `/api/workflows/{id}/commit` | Atomic read-back commit: ledger debit, FEFO stock deduction, dispatch ticket, Agent 3 PO, and Agent 5 memory |
| `POST` | `/api/workflows/{id}/reverse` | Voice Undo: appends compensating `REVERSAL` row, restores stock/credit, and voids pending POs |
| `POST` | `/api/chat` | Grounded **Gemini Copilot Chat** backed by live ERP data |
| `WS` | `/ws/voice/{session_id}` | Real-time bidirectional **Gemini 2.5 Native Audio** (`StreamingMode.BIDI`) + MCP tool execution |

---

## Quickstart: Local Single-Server Run & Tests

```powershell
# 1. Create local env file from template and add your Google AI Studio GEMINI_API_KEY
Copy-Item .env.example .env

# 2. Install backend + Gemini voice/vision dependencies
cd backend
uv sync --extra dev --extra voice

# 3. Run full test & lint verification
uv run ruff check .
uv run python -m pytest -v

# 4. Launch the unified app (UI + API + WebSocket on http://127.0.0.1:8000)
cd ..
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

*(Optional UI hot-reload dev workflow: run `npm run dev` inside `frontend/` on port `5173` while FastAPI runs on `8000`.)*

---

## Zero-Docker Cloud Deployment (Render + Keep-Alive)

VaniOps deploys directly on **Render Free Tier (Native Python 3 Web Service)** with **no Docker build required**:

1. Push this repository (`VaniOps/`) to GitHub (`main` branch). `.gitignore` keeps `.env`, SQLite files, `node_modules/`, virtualenvs, and local draft assets out of Git while tracking `frontend/dist/`.
2. On **Render**, create a **New Web Service** connected to your GitHub repo (or use Blueprint via [`render.yaml`](render.yaml)):
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/health`
   - **Environment Variables:** `GEMINI_API_KEY`, `VANIOPS_SUPERVISOR_TOKEN`, `GOOGLE_GENAI_USE_VERTEXAI=FALSE`, `VANIOPS_LIVE_MODEL=gemini-2.5-flash-native-audio-latest`, `VANIOPS_ENV=production`.
3. Add a free **cron-job.org** monitor hitting `https://<your-service>.onrender.com/health` every **5 minutes** to keep the instance warm over HTTPS + `wss://`.
