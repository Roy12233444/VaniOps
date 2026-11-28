# VAANIOPS-PS02 — Kill Critic Audit, Canonical Dual-Speed Agentic Architecture & Build Plan (v2.0)

> **Project Codename:** `VAANIOPS` (`VAANIOPS-PS02` — *Enterprise Voice-to-ERP & Dispatch Automation*)
> **Architecture Edition:** **v2.0 — Dual-Speed Agentic AI** (`Google ADK runner.run_live()` + `StreamingMode.BIDI` + `MCP Toolsets` + `Async Autonomous Agents`)
> **Challenge:** Build with Google Gemini: Voice & Conversational AI Challenge (Google Cloud India × YourStory × Hack2skill)
> **Selected Track:** **PS 02 — Voice-Driven Agentic Workflow Automation** ([idea_2.md](file:///e:/Build_With_Gemini/Idea/idea_2.md))
> **Governing Engineering Standard:** NALA Architecture Enforcement Protocol (`I-01`–`I-15` Invariants, `F-01`–`F-12` Forbidden Patterns, Vertical Slice Doctrine)
> **Updated:** November 23, 2026

---

## 1. Codename & Competition Control Card

| Control Dimension | Specification | Strategic Implication |
| :--- | :--- | :--- |
| **Build Codename** | **`VAANIOPS-PS02`** | Unifies vernacular speech ("Vaani") with enterprise operational control ("Ops") |
| **Core AI Stack** | **Google ADK (`runner.run_live()` + `StreamingMode.BIDI`) + Gemini Live Native Audio + MCP Toolsets** | Canonical Google Cloud enterprise agent stack — not an ad-hoc WebSocket or stitched STT→LLM→TTS wrapper |
| **Target Track** | **PS 02: Voice-Driven Agentic Workflow Automation** | Lower competition density than PS 03/04; every rubric item is visually auditable in <2 min |
| **Team & Eligibility** | Working professionals in India (1–4 members, free entry) | Frame pitch for enterprise B2B engineering & unit-economics rigor |
| **Total Prize Pool** | **₹8,00,000** (Winner ₹3L, 1st Runner-Up ₹2L, 2nd Runner-Up ₹1.25L, 5× Consolation ₹35K) + **\$100 GCP Credits** (shortlisted) | Shortlisted credits arrive late — build locally first, deploy to Cloud Run cleanly in Slice 5 |
| **Critical Deadlines** | **Nov 26, 2026:** Hands-On Tech Session<br>**Dec 3, 2026:** Registration & Idea Submission Close<br>**Dec 6, 2026:** Prototype Development Close<br>**Dec 19, 2026:** Event Conclusion / Results | Only **3 days** separate Idea Close (Dec 3) and Prototype Close (Dec 6). Core working prototype must be built *before* Dec 3 so Idea Submission includes live screenshots and real architecture proof |
| **Judging Weights** | • **Gemini / Enterprise Capability:** 25%<br>• **Product Quality & Execution:** 25%<br>• **Use Case & Business Impact:** 20%<br>• **Innovation & Presentation:** 20%<br>• **User Generated Content (`#BuildwithGemini`):** 10% | **Never** stitch STT → LLM → TTS or sequential LLM chains in the voice path; use **Google ADK Bidi + `NON_BLOCKING` MCP tools + visible latency HUD + LinkedIn build posts (`10%`)** |

### Non-Negotiable PS 02 Demo Checklist ([idea_2.md](file:///e:/Build_With_Gemini/Idea/idea_2.md))
Every item below MUST appear visibly and audibly in the 105-second demo:
1. Native real-time voice-to-voice interaction with **sub-second response latency visible on screen** (`TTFA ms` + `Tool ms`).
2. Natural turn-taking with **at least one live mid-sentence interruption (barge-in) or spoken correction**.
3. **Code-switched / Indian vernacular speech** (e.g., Hinglish) under **realistic background noise**.
4. **Multi-step agentic orchestration** executing **real persistent backend actions** (not passive Q&A).
5. **Exception handling** (ambiguous entity, duplicate order, credit-limit breach) with **autonomous counter-offer options + Human-in-the-Loop (HITL)** approval.
6. **Transaction safety** via spoken read-back confirmation prior to commit + **Undo (compensating reversal)**.
7. **Workflow visibility** showing every agent action, state transition, risk sentinel alert, and HITL gate.
8. **Commercial viability & unit economics** measured live against manual baseline.
9. **Bonus extension:** Localized Hindi/English WhatsApp/SMS dispatch summary + owner shift digest + post-commit autonomous vendor reorder PO.

---

## 2. Kill Critic Adversarial Audit (8 Fatal Flaws & Countermeasures)

This build is audited simultaneously against **(A) Google Cloud SME & YourStory Hackathon Judges** and **(B) Canonical Architecture Invariants (`I-01`–`I-15`, `F-01`–`F-12`)**. Naive hackathon builds fail all 8 attacks below.

### Kill Shot #1: The "Small Kirana Toy" Positioning Trap *(Business Impact — 20%)*
* **The Attack:** Pitching `VaaniOps` as *"a local shopkeeper speaking into a khata app"* causes Google Cloud Enterprise SMEs to dismiss it as a consumer micro-app with negligible enterprise ACV.
* **The Countermeasure:** Position `VAANIOPS-PS02` as **Enterprise B2B Secondary Distribution & Order-to-Cash Voice Automation** targeting India’s regional FMCG, Pharma, and Auto-Parts distributor networks feeding SAP, Tally, and regional ERPs. Keep the intuitive Hinglish warehouse floor demo (*Sharma General Store / Tata Salt / Parle-G / Express Van 2*), backed by double-entry GST ledger semantics, credit policy enforcement, and distributor-scale ROI.

### Kill Shot #2: TOCTOU & Prompt-Only Guardrails (`F-02`, `F-08`, `F-09`, `I-07`, `I-08`)
* **The Attack:**
  1. **Prompt Bypass:** Relying solely on system-prompt instructions (*"do not commit until approved"*) fails under noisy audio or adversarial barge-ins — the model can invoke `commit_dispatch_order` directly (`I-07` breach).
  2. **TOCTOU Race (`F-09`):** A supervisor opens an HITL approval card for `40 dabba` (₹56,800). One second before clicking Approve, the warehouse worker barges in and speaks *"40 nahi, 15 dabba kar do"*. Approval bound only to `workflow_id` authorizes stale parameters!
* **The Countermeasure (Cryptographic Action Binding):**
  * Every workflow draft serializes a canonical JSON representation and computes **`payload_hash = sha256(canonical_payload + ":" + str(state_version))`**.
  * `commit_dispatch_order` executes a **hard backend authorization gate**: it refuses unless `state == AWAITING_VOICE_CONFIRM` AND either `(policy_status == CLEAR)` OR an immutable `hitl_approvals` row exists with `status == 'APPROVED'`, `approved_payload_hash == current_payload_hash`, `expires_at > utcnow()`, and `actor_role == 'SUPERVISOR'`.
  * Any barge-in edit increments `state_version`, invalidates the old `payload_hash`, and causes any stale supervisor click to return **`409 STALE_APPROVAL_REJECTED`**. Surface this explicitly in the UI trace.

### Kill Shot #3: Unbounded Blocking Waits (`I-09`, `F-07`) Freezing the Gemini Live WebSocket
* **The Attack:** Blocking inside a Python tool handler (`await approval_event.wait()`) or storing pending approvals in an in-memory dictionary (`server_state.approvals = {}`) causes WebSocket dead-air timeouts, freezes voice turn-taking (`I-09`), and loses state on Cloud Run container restarts (`F-07`).
* **The Countermeasure (`NON_BLOCKING` Async Lifecycle + Durable TTL):**
  * Declare all Gemini Live / ADK tools with **`behavior: NON_BLOCKING`**.
  * When `validate_dispatch_workflow` detects a credit-limit breach or duplicate order, it **immediately persists** state `AWAITING_HITL_APPROVAL` with an explicit **120-second TTL (`expires_at`)** in SQLite WAL / Cloud SQL and returns `{status: "AWAITING_HITL", approval_id, payload_hash, reason, ttl_seconds: 120}` in `<25ms`.
  * The voice stream remains live via `LiveRequestQueue` so the operator can pick a recovery counter-offer, ask questions, or barge in to reduce quantities.
  * When the supervisor clicks Approve on the authenticated endpoint, the backend validates `payload_hash`, writes `APPROVED → AWAITING_VOICE_CONFIRM`, and injects a server-driven `send_tool_response()` / live event (`scheduling: INTERRUPT` or `WHEN_IDLE`) into the active session so the agent proactively speaks in Hinglish: *"Supervisor ne override approve kar diya hai. Final read-back confirm karoon?"*

### Kill Shot #4: Quadratic Context-Billing Trap & 10-Min/15-Min Session Limits *(Commercial Viability — 20%)*
* **The Attack:** On Vertex AI Gemini Live API, raw audio input costs ~\$3.00/1M tokens (~\$0.005/min) and audio output costs ~\$12.00/1M tokens (~\$0.018/min) — **but stateful WebSocket sessions re-bill cumulative context tokens on every conversational turn (`O(N²)` cost growth)**. Furthermore, single WebSocket connections expire around **10 minutes** (audio-only cap **15 minutes**; context cap **128k tokens**). Claiming "₹1 per order" without bounding context will be dismantled by Google Cloud SMEs.
* **The Countermeasure (Transaction-Scoped Context Compression & Live Metering):**
  * Configure `contextWindowCompression` and `sessionResumption` inside ADK `RunConfig`.
  * Enforce **transaction-scoped context compaction/reset** upon terminal workflow transitions (`COMMITTED`, `REVERSED`, `REJECTED`, `EXPIRED`) so turn costs remain bounded `O(1)` per order.
  * Meter **actual session token counts & audio duration** emitted by the Live API in `session_usage_metrics` and render live INR cost per transaction (`~₹1.10–₹2.20` per 60–90s workflow vs. `~₹22.00` manual entry + 4% rework cost).

### Kill Shot #5: Acoustic Echo Feedback & Noise-Triggered False Barge-In *(Acoustic Resilience)*
* **The Attack:** Playing 24kHz agent audio through speakers while testing noisy microphone input causes acoustic echo feedback — Gemini hears its own output, fires `serverContent.interrupted`, and cuts itself off endlessly. Conversely, loud ambient noise triggers false server-side VAD interruptions.
* **The Countermeasure (Dedicated `AudioWorklet` + Instant Ring-Buffer Flush + Calibrated Noise Injector):**
  * Capture mic input via a custom browser **`AudioWorkletProcessor`** outputting **16kHz, mono, 16-bit little-endian PCM** with `echoCancellation: true`, `noiseSuppression: true`, and `autoGainControl: true`.
  * Play model output (**24kHz, mono, 16-bit little-endian PCM**) via a dedicated playback `AudioWorklet` ring buffer that executes an **instant `0ms` buffer flush** upon receiving `serverContent.interrupted`.
  * Build a **Calibrated Field Noise Simulator** (Warehouse Forklift / Loading Dock / Street Traffic) mixed cleanly into the **post-AEC upstream PCM buffer** at selectable SNR (`Clean`, `+15dB`, `+10dB`) so demo videos prove genuine noise resilience deterministically without speaker-feedback collapse.

### Kill Shot #6: Indian Vernacular Entity & Unit Exact-Match Failure (`idea_2.md` Lines 31 & 35)
* **The Attack:** Hinglish speech yields noisy phonetic variants (*"50 peti Tata namak"*, *"15 dabba Parle Ji"*, *"Sharma store"* when DB holds both *Sharma General Store* and *Sharda Medical Store*). Exact SQL `WHERE name = ?` fails or forces LLM guessing.
* **The Countermeasure (Deterministic Canonical Entity & Unit Resolver):**
  * Pure Python deterministic resolver featuring:
    * **Indian Packaging Unit Normalization:** `peti / carton / cartoon / box → CASE`, `dabba / packet / pack → PACK`, `bora / katta / bag → SACK`, `kg / kilo → KG`.
    * **Phonetic + Fuzzy Alias Scoring (`0.0–1.0`)** against `parties` and `inventory_skus` alias tables.
  * **Confidence Gate:** If top match score `< 0.80` OR margin between top-2 matches `< 0.12` (e.g., noisy *"Shar... Store"*), backend deterministically transitions to `DISAMBIGUATION_REQUIRED` (`EXCEPTION: AMBIGUOUS_ENTITY`), forcing spoken clarification instead of silent wrong-party billing.

### Kill Shot #7: Destructive Undo & Double-Commit on Retry (`I-05`, `I-06`, `I-12`)
* **The Attack:** Implementing `"Last entry undo kar do"` with `DELETE FROM orders` destroys GST audit compliance; retrying `commit_dispatch_order` over an unstable network double-deducts warehouse inventory.
* **The Countermeasure (Idempotent Atomic Commits + Compensating Double-Entry Ledger):**
  * Enforce **`idempotency_key = sha256(workflow_id + ":" + str(state_version))`** via a `UNIQUE` index on `double_entry_ledger` and `dispatch_tickets`. Replayed commits return the original committed record idempotently.
  * **`reverse_dispatch_order` is strictly append-only:** Never deletes rows. Atomically inserts a compensating **`REVERSAL`** ledger entry (`reverses_tx_id = original_tx_id`), increments `inventory_skus.stock_base_qty` back, cancels the dispatch ticket, **voids any post-commit draft reorder PO triggered by that order**, and transitions the workflow to `REVERSED`.

### Kill Shot #8: Sequential Multi-Agent Theater (`F-01`, `F-02`, `I-06`, Latency Suicide)
* **The Attack:** 80% of hackathon teams chain 3–4 sequential LLM agents inside the live voice loop (`Router → Planner → Critic → Executor`). That destroys `TTFA` (`+2,500ms–3,500ms`, failing PS 02's sub-second mandate), lets autonomous sub-agents bypass deterministic authorization (`I-07`), and devolves into fake UI "Agent Thinking" spinners (`F-01`).
* **The Countermeasure (Dual-Speed Agentic Architecture):**
  * **Fast Path (`<450ms`):** Only **one** live conversational agent (`Google ADK runner.run_live()`) runs on the critical audio path, backed by `<25ms` `NON_BLOCKING` deterministic MCP tools.
  * **Async Agentic Path (`0ms` voice blocking):** Multi-agent intelligence (Recovery Solver, Background Risk & Anomaly Sentinel, Post-Commit Replenishment & Comms, Promoted Memory) executes deterministically or asynchronously **off the critical audio path**, communicating solely through persisted DB state + server-injected live events (`WHEN_IDLE` / `INTERRUPT`).

---

## 3. Dual-Speed Agentic AI Architecture (Tier 1 + Tier 2)

To deliver **sub-second conversational flow (`<450ms` TTFA)** AND **deep autonomous enterprise agency** with zero invariant violations:

```text
═══════════════════════════════════════════════════════════════════════════════
FAST PATH (<450ms TTFA — Never Blocked by Sub-Agents or Human Approvals)
═══════════════════════════════════════════════════════════════════════════════
  Operator Voice (16kHz PCM) + Optional Single-Frame Snapshot (image/jpeg)
       │
       ▼  LiveRequestQueue (StreamingMode.BIDI)
  [Google ADK Live Orchestrator] (Agent + RunConfig + contextWindowCompression)
       │  NON_BLOCKING Function Calls (<25ms)
       ▼
  [MCP ERP Toolset Boundary] ──► Canonical WorkflowService (SQLite WAL / Cloud SQL)

═══════════════════════════════════════════════════════════════════════════════
ASYNC AGENTIC PATH (0ms Voice Lag — Event-Driven & Invariant-Bound)
═══════════════════════════════════════════════════════════════════════════════
  ├── [Agent 1] Exception Recovery & Counter-Offer Solver
  │     └── Computes deterministic executable Plans A/B/C/D on policy breach (<20ms)
  ├── [Agent 2] Background Risk & Anomaly Sentinel (STRICTLY READ-ONLY, I-06)
  │     └── Analyzes 4-week volume spikes, >45d overdue aging, FEFO batch expiry
  │         ──► Writes structured AI Risk Brief onto Supervisor HITL Card
  ├── [Agent 3] Post-Commit Supply-Chain Replenishment & Comms Agent
  │     └── Triggered ONLY on COMMITTED (auto-voided on REVERSED):
  │         1) Drafts Vendor Reorder PO (in AWAITING_HITL_APPROVAL — never auto-spends!)
  │         2) Generates Hindi/Hinglish WhatsApp Receipt + Owner EOD Digest
  ├── [Agent 4] On-Demand Multimodal "Snap-to-Draft" Vision Contract (Tier 2)
  │     └── Single image/jpeg parchi/carton frame → same upsert_dispatch_draft gate
  └── [Agent 5] Promoted Operational Memory Engine (Tier 2 — I-03/I-04)
        └── Learns ONLY from COMMITTED ledger rows (preferred van, payment, receipt lang)
```

### Tier 1 — Mandatory Core Agentic Upgrades

#### 1. Google ADK Native Live Orchestrator + MCP Toolsets *(25% Gemini Capability Multiplier)*
* **Implementation (`adk_orchestrator.py`, `mcp_toolset.py`):**
  * Wrap the Gemini Live native audio session inside **Google Agent Development Kit (ADK)**: `Agent`, `RunConfig(streaming_mode=StreamingMode.BIDI, response_modalities=["AUDIO"], context_window_compression=..., session_resumption=...)`, `LiveRequestQueue`, and `runner.run_live()`.
  * Expose the 8 ERP boundary actions as an **MCP Toolset / ADK FunctionTool surface** (`NON_BLOCKING`).
* **Why It Wins:** Google Cloud SMEs immediately recognize **ADK `run_live()` + `LiveRequestQueue` + MCP** as Google’s reference enterprise architecture rather than a brittle raw socket demo.

#### 2. Agent 1 — Autonomous Exception Recovery & Multi-Option Negotiation Solver (`recovery_solver.py`)
* **Trigger:** Automatically invoked when `validate_dispatch_workflow()` hits a **Credit Limit Breach**, **Partial Stockout**, or **Order Ceiling Violation**.
* **Mechanism:** A deterministic constraint solver computes up to **4 policy-valid recovery plans** in `<20ms` alongside exact INR & unit math:
  * **Plan A (`SPLIT_PAYMENT`):** *"₹50,000 credit limit pe aur baaki ₹6,800 UPI/Cash on Delivery pe dispatch kar doon?"*
  * **Plan B (`CAP_TO_CREDIT`):** *"Parle-G 15 se 8 dabba kar doon taaki total ₹49,400 credit limit mein fit ho jaye?"*
  * **Plan C (`SWAP_SKU`):** *"1kg pack stock kam hai — equivalent 2kg pack se remaining quantity poori kar doon?"*
  * **Plan D (`HITL_OVERRIDE`):** *"Ya supervisor ko ₹6,800 credit override approval bhej doon?"*
* **Execution:** Worker simply says *"Plan A kar do"* or *"Supervisor ko bhej do"*. ADK invokes `apply_workflow_resolution()` or triggers the HITL gate cleanly without losing `payload_hash` integrity.

#### 3. Agent 2 — Async Background Risk & Anomaly Sentinel (`risk_sentinel.py`)
* **Trigger:** Spawned asynchronously (`asyncio.create_task`) the instant `upsert_dispatch_draft()` resolves a party and items — **adds `0ms` to voice TTFA**.
* **Analysis Checks (Strictly Read-Only — `I-06` Enforced):**
  1. **Order Volume Spike:** Compares current draft qty against party’s 4-week rolling committed average (e.g., *"Sharma General Store avg = 12 peti/week; today = 50 peti → 4.1× spike"*).
  2. **Overdue Aging Dues:** Scans `double_entry_ledger` for unpaid invoices `> 45 days`.
  3. **FEFO Batch Rotation Alert:** Checks `inventory_skus.batch_expiry_date` to flag near-expiry batches (`< 30 days`) for priority loading.
* **Surface & Guardrail:** Persists a `risk_briefs` record linked to `(workflow_id, state_version)` and pushes it live to the **Supervisor HITL Override Card** (`SEVERITY: LOW | ELEVATED | HIGH`). If `HIGH`, optionally injects a non-interrupting `WHEN_IDLE` advisory into the Live session. **Cannot mutate ledger or block/approve transactions on its own.**

#### 4. Agent 3 — Autonomous Post-Commit Supply-Chain Replenishment & Comms (`replenishment_agent.py`)
* **Trigger:** Fires asynchronously **strictly after `COMMITTED`** (never on `DRAFT` or `AWAITING_HITL_APPROVAL`).
* **Actions:**
  1. **Autonomous Stock Watchdog & Draft PO:** If `inventory_skus.stock_base_qty < reorder_threshold_qty` post-deduction (e.g., Tata Salt drops below 20 cases), autonomously creates a **`reorder_purchase_orders`** record in **`AWAITING_HITL_APPROVAL`** (never auto-issues vendor spend without human approval!).
  2. **Autonomous Comms (PS 02 Bonus):** Calls `generate_dispatch_summary()` to produce a localized Hindi/Hinglish WhatsApp receipt for the buyer + updates the Owner End-of-Day Shift Digest.
* **Reversal Coupling (`I-05`, `I-12`):** If the operator runs `reverse_dispatch_order()` (Voice Undo), the backend **atomically transitions** any `AWAITING_HITL_APPROVAL` reorder PO triggered by that `workflow_id` to **`VOIDED_BY_REVERSAL`** and marks the WhatsApp receipt `CANCELLED`.

---

### Tier 2 — High-Wow Multimodal & Memory Boosters *(Slice 4 Add-Ons)*

#### 5. Agent 4 — On-Demand Multimodal "Snap-to-Draft" Vision Contract
* **Mechanism:** UI provides a **"Snap Slip / Carton"** capture action (upload or webcam frame) that pushes **one `image/jpeg` payload** through `LiveRequestQueue.send_realtime(blob)` alongside spoken Hinglish: *"Ye parchi dekh ke Sharma ji ka order draft bana do."*
* **Invariant & Cost Safeguard:**
  * Uses **single on-demand frames** instead of continuous live video streaming — completely avoiding Gemini Live’s **2-minute continuous audio+video session limit** and preventing video token bloat.
  * Extracted party/SKUs **must** still pass through `upsert_dispatch_draft()` → deterministic entity/unit resolver → policy engine → HITL gate. Vision never writes directly to the ledger.

#### 6. Agent 5 — Promoted Operational Memory Engine (`memory_promoter.py` — `I-03` / `I-04` Compliant)
* **Strict Separation (`Conversation ≠ Memory`):**
  * **Ephemeral Conversation Context:** Reset/compacted after every terminal workflow (`COMMITTED` / `REVERSED` / `REJECTED`) to eliminate quadratic token billing.
  * **Durable Promoted Memory (`party_operational_memory`):** Updated **exclusively from verified `COMMITTED` transactions** (never from `DRAFT`, `REJECTED`, or `REVERSED`). Tracks `preferred_van_id`, `default_payment_mode`, `receipt_language`, and `top_skus_json` linked to `last_promoted_tx_id`.
* **Demo Payoff:** Operator speaks *"Sharma ji ka regular van lagao"* → `lookup_party_memory()` resolves `Express Van 2` + `Hindi WhatsApp` with a visible **`Memory Hit`** badge in the workflow trace.

### Kill Critic Feature Filter Matrix

| Feature | Real Agentic Value | Latency Impact | Invariant Risk | Decision |
| :--- | :---: | :---: | :---: | :--- |
| **Google ADK `runner.run_live()` + MCP Toolsets** | Very High (25% rubric) | `0ms` | None | **ADD (Tier 1 — Slice 1/3)** |
| **Agent 1: Exception Recovery & Counter-Offer Solver** | Extreme | `<20ms` | Safe (policy-validated) | **ADD (Tier 1 — Slice 2/3)** |
| **Agent 2: Async Risk & Anomaly Sentinel (HITL Risk Brief)** | High | `0ms` (async) | Safe (strictly read-only) | **ADD (Tier 1 — Slice 3)** |
| **Agent 3: Post-Commit Auto-Reorder Draft PO + Comms** | High (supply-chain loop) | `0ms` (post-commit) | Safe (PO enters HITL; voided on Undo) | **ADD (Tier 1 — Slice 3)** |
| **Agent 4: On-Demand Single-Frame Vision ("Snap Parchi")** | Very High ("wow" factor) | Low (1 frame) | Safe (uses same draft gate) | **ADD (Tier 2 — Slice 4)** |
| **Agent 5: Promoted Operational Memory (`I-03`/`I-04`)** | Medium–High | `<10ms` (DB read) | Safe (commit-promoted only) | **ADD (Tier 2 — Slice 4)** |
| *Sequential Multi-Agent LLM Chain Inside Voice Turn* | *Low (theater)* | *`+2,500ms` (FATAL)* | *High (`I-07`)* | **KILLED** |

---

## 4. Vertical Stress-Test Matrix

| Vertical Candidate | Hands-Free & Noise Fit | Multi-Step + Exception + HITL Depth | Regulatory / Hallucination Risk | Demo Clarity (<105s) | Kill Critic Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. B2B Distribution & Warehouse ERP (`VAANIOPS-PS02`)** | **10/10** (Loading dock, warehouse aisle, delivery van) | **10/10** (Unit normalization, stock check, duplicate window, credit policy, recovery plans, risk sentinel, crypto HITL, GST ledger, reversal undo, auto-PO) | **Low** (100% deterministic math & policy engine) | **10/10** (Every judge grasps order-to-cash in 5 seconds) | **LOCKED WINNER (#1)** |
| **2. Commercial Insurance FNOL Claims** | **9/10** (Roadside accident / field surveyor) | **9/10** (Policy validation, deductible, duplicate FNOL, threshold HITL, tow dispatch) | Medium (Fraud/IRDAI compliance questions) | **8.5/10** (Undo semantics less intuitive than ledger reversal) | Strong #2 Alternative |
| **3. Field Service / Solar & Telecom Ops** | **9/10** (Site tower / rooftop / plant) | **8/10** (Job log, spare stock, SLA breach HITL, work order close) | Low | **8/10** (Risks overlapping with PS 01 knowledge agent) | #3 Backup |
| **4. Healthcare Clinic / OPD Ops** | **5/10** (Quieter setting; high clinical risk) | **7/10** (Appointment / Rx / billing) | **High** (Medical dosage liability & crowded cliché) | **7/10** | **REJECTED** |

---

## 5. Canonical Architecture & Invariant-Safe Domain Specification

### A. Authoritative Workflow State Machine (`I-05`, `I-06`)
SQLite WAL (`vaaniops.db` locally / Cloud SQL or persistent volume in Cloud Run) is the **Single State Authority (`I-05`)**. UI and WebSocket streams are read-only projections (`I-14`, `I-15`).

```text
                       ┌──────────────────────────┐
                       │          DRAFT           │◄── barge-in edit / Snap-Parchi / Plan A-C
                       └────────────┬─────────────┘    (bumps state_version, recomputes payload_hash,
                                    │                   supersedes any stale HITL approval!)
                                    │ validate_dispatch_workflow()
                                    ▼
                       ┌──────────────────────────┐
                       │        VALIDATING        │ (Deterministic Rules + Recovery Solver + Async Risk Sentinel)
                       └─┬──────────┬───────────┬─┘
                         │          │           │
     Confidence < 0.80   │          │ Policy/   │ All Checks Pass
     or top-2 tie < 0.12 │          │ Credit/   │ (Stock OK, Credit OK,
                         ▼          │ Duplicate │  No Duplicate in 2h)
              ┌──────────────────┐  ▼           ▼
              │ DISAMBIGUATION   │ ┌─────────────────────────┐
              │   _REQUIRED      │ │ AWAITING_HITL_APPROVAL  │ (TTL=120s, bound to payload_hash + Risk Brief)
              └────────┬─────────┘ └────┬───────────────┬────┘
                       │                │ Expired/      │ Supervisor Approves
                       │ User clarifies │ Rejected      │ (hash + version verified!)
                       └──►(DRAFT)      ▼               ▼
                                 ┌────────────┐  ┌─────────────────────────┐
                                 │  REJECTED  │  │  AWAITING_VOICE_CONFIRM │ (Mandatory Spoken Read-Back)
                                 │ / EXPIRED  │  └────────────┬────────────┘
                                 └────────────┘               │ User confirms verbally
                                                              ▼
                                                 ┌─────────────────────────┐
                                                 │        COMMITTED        │ (Idempotent Atomic DB Tx)
                                                 └────┬───────────────┬────┘
                                                      │               │ Async Post-Commit:
                                                      │               ├─► Draft Reorder PO (AWAITING_HITL)
                                                      │               ├─► Hindi WhatsApp Receipt
                                                      │               └─► Promote Operational Memory
                                                      │
                                                      │ reverse_dispatch_order()
                                                      ▼
                                                 ┌─────────────────────────┐
                                                 │        REVERSED         │ (Compensating Ledger Entry
                                                 └─────────────────────────┘  + Stock Restore + Void Draft PO)
```

### B. Invariant & Forbidden-Pattern Compliance Matrix

| Invariant / Pattern | How `VAANIOPS-PS02` Enforces It |
| :--- | :--- |
| **`I-01` & `I-11` Identity & Audit Chain** | Every transition records: `actor_id → session_id → workflow_id → state_version → action_id → payload_hash → approval_id → ledger_tx_id → latency_ms` in `audit_events`. |
| **`I-03` & `I-04` Memory Separation & Promotion** | `Conversation ≠ Memory`. Live audio context resets post-commit; `party_operational_memory` promotes facts **only from `COMMITTED` ledger rows** (never `DRAFT`, `REJECTED`, or `REVERSED`). |
| **`I-05` & `I-06` Single State Authority & Boundary** | Only `WorkflowService` methods inside a single SQLite `BEGIN IMMEDIATE` transaction can mutate `workflows`, `inventory_skus`, `double_entry_ledger`, or `reorder_purchase_orders`. `RiskSentinel` is strictly read-only. |
| **`I-07`, `I-08` & `F-09` Cryptographic HITL Binding** | `hitl_approvals` stores `payload_hash` + `state_version`. Any edit bumps `state_version` and invalidates prior approvals (`409 STALE_APPROVAL_REJECTED`). Post-commit Reorder POs also require `AWAITING_HITL_APPROVAL`. |
| **`I-09` & `F-07` No Unbounded Waits / No Global RAM State** | All ADK/MCP tools use `NON_BLOCKING` execution; HITL state lives in durable DB rows with `expires_at = created_at + 120s`. |
| **`I-10` & `F-08` Mode Is Policy** | Credit limits, duplicate windows, reorder thresholds, and high-value caps come strictly from backend policy rows — never client headers or LLM arguments. |
| **`I-12` Crash Recovery Integrity** | `idempotency_key` `UNIQUE` constraint prevents double commits; expired HITL workflows transition to `EXPIRED` on recovery sweep; `REVERSED` atomically voids triggered draft POs. |
| **`I-14` & `I-15` UI/Transport Are Projections** | WebSocket events broadcast serialized DB snapshots after commit; UI never fabricates ledger, stock, risk, or PO state (`F-01`, `F-03`). |

### C. End-to-End System Topology

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ Split-Screen Judge Command Center (React / Vite / TypeScript)                │
│  [1] Voice Stage: Orb + 16kHz AudioWorklet + SNR Noise Simulator +           │
│      24kHz Ring-Buffer (0ms flush) + Snap-Parchi Single-Frame + LATENCY HUD  │
│  [2] Live Workflow DAG Trace (state_version, payload_hash, Memory Hit badge) │
│  [3] Supervisor HITL Panel (120s TTL + AI Risk Brief + 409 Stale-Hash Guard  │
│      + Auto-Reorder Draft PO Approval Queue)                                 │
│  [4] Live Mutating ERP Ledger / Inventory / Dispatch + WhatsApp + ROI Bar    │
└───────────────────────────────┬──────────────────────────┬───────────────────┘
        Bidirectional Binary WS │ (16kHz/24kHz PCM + JPEG) │ Authenticated REST
                                ▼                          ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ FastAPI Orchestrator & Relay (Google Cloud Run)                              │
│  ├── Google ADK Live Orchestrator (runner.run_live + StreamingMode.BIDI +    │
│  │     LiveRequestQueue + contextWindowCompression + sessionResumption)      │
│  ├── 8-Tool NON_BLOCKING MCP ERP Toolset                                     │
│  ├── Canonical Entity & Indian Packaging Unit Resolver (Python deterministic)│
│  ├── Deterministic Policy Engine + Agent 1 (Exception Recovery Solver)       │
│  ├── Cryptographic HITL Gate (sha256 payload_hash + 120s TTL + Async Resume) │
│  ├── Async Agents: Agent 2 (Risk Sentinel) | Agent 3 (Replenishment & Comms) │
│  │               | Agent 5 (Commit-Promoted Operational Memory)              │
│  └── Transactional ERP DB (SQLite WAL / Cloud SQL: Atomic Commit & Reversal) │
└──────────────────────────────────────────────────────────────────────────────┘
```

### D. Exact 8-Tool Contract Surface (`NON_BLOCKING` ADK / MCP Toolset)

All 8 tools execute deterministically on the backend in `<25ms`. Zero raw database mutation tools are exposed to the model. In addition, the `LiveRequestQueue` accepts **on-demand single `image/jpeg` frames** (Snap-to-Draft) which the ADK agent routes directly into Tool #1 (`upsert_dispatch_draft`).

| # | Tool Name | Input Schema | Behavior & Authorization Precondition | Output Payload |
| :--- | :--- | :--- | :--- | :--- |
| **1** | `upsert_dispatch_draft` | `{session_id, workflow_id?, party_query, items: [{sku_query, qty, unit_spoken}], payment_mode, van_id?, source_modality?: "voice" \| "vision_parchi"}` | Runs Indian unit normalization + fuzzy/phonetic resolver. Creates/updates `DRAFT`, increments `state_version`, recomputes `payload_hash`. Supersedes stale `PENDING` HITL rows. Triggers async **Agent 2 (Risk Sentinel)**. | `{workflow_id, state, state_version, payload_hash, resolved_party, resolved_items[], estimated_total_inr, ambiguities[]}` |
| **2** | `lookup_party_memory` | `{party_query}` | Queries `party_operational_memory` (populated **only** from `COMMITTED` ledger history). Read-only (`I-03`/`I-04`). | `{party_id, memory_hit: bool, preferred_van_id, default_payment_mode, receipt_language, top_skus[], source_tx_count}` |
| **3** | `validate_dispatch_workflow` | `{workflow_id, expected_version}` | Runs 4 deterministic checks: Stock availability, 2h duplicate check, Credit limit policy, Order ceiling. On failure, auto-invokes **Agent 1 (`propose_exception_recovery`)** and transitions to `DISAMBIGUATION_REQUIRED` or `AWAITING_HITL_APPROVAL` (`TTL=120s`). On pass, transitions to `AWAITING_VOICE_CONFIRM`. | `{workflow_id, state, state_version, payload_hash, checks[], exceptions[], recovery_plans[], risk_brief?, hitl_approval_id?, ttl_seconds?}` |
| **4** | `propose_exception_recovery` | `{workflow_id}` | Deterministic constraint solver (**Agent 1**) computing executable Plans A (`SPLIT_PAYMENT`), B (`CAP_TO_CREDIT`), C (`SWAP_SKU`), D (`HITL_OVERRIDE`). | `{workflow_id, breach_type, breach_amount_inr, recovery_plans: [{plan_code, label_hinglish, executable_patch}]}` |
| **5** | `apply_workflow_resolution` | `{workflow_id, resolution_type: "SPLIT_PAYMENT" \| "CAP_TO_CREDIT" \| "SWAP_SKU" \| "SWITCH_CASH" \| "DISAMBIGUATE", party_id?, adjusted_items?, split_upi_inr?}` | Applies chosen Plan A/B/C or disambiguation fix, bumps `state_version`, recomputes `payload_hash`, and re-runs deterministic policy validation. | `{workflow_id, state, state_version, payload_hash, checks[]}` |
| **6** | `commit_dispatch_order` | `{workflow_id, expected_payload_hash, user_confirmed_readback: bool}` | **Hard Gate:** Requires `user_confirmed_readback == true`, `state == AWAITING_VOICE_CONFIRM`, `current_payload_hash == expected_payload_hash`, and valid `APPROVED` HITL row if policy failed. Uses `idempotency_key` for atomic stock deduction + double-entry GST ledger row + dispatch ticket. Triggers async **Agent 3 (Replenishment PO + Comms)** & **Agent 5 (Memory Promotion)**. | `{status: "COMMITTED", workflow_id, ledger_tx_id, ticket_no, idempotency_key, committed_total_inr, triggered_po_id?}` |
| **7** | `reverse_dispatch_order` | `{workflow_id?, reason}` | Reverses specified or most recent `COMMITTED` workflow. Atomically inserts `REVERSAL` ledger row, restores SKU stock, cancels dispatch ticket, **voids any triggered draft Reorder PO (`VOIDED_BY_REVERSAL`)**, transitions state to `REVERSED`. | `{status: "REVERSED", workflow_id, reversal_tx_id, original_tx_id, restored_items[], voided_po_ids[]}` |
| **8** | `generate_dispatch_summary` | `{workflow_id, language: "hi" \| "hinglish" \| "en", channel: "whatsapp" \| "sms" \| "shift_digest"}` | **PS 02 Bonus Extension:** Renders localized dispatch receipt or owner shift digest strictly from committed ledger rows. | `{workflow_id, channel, language, formatted_message}` |

### E. Canonical Relational Schema (SQLite WAL / Cloud SQL Compatible)

* `parties (party_id PK, canonical_name, aliases_json, phone, gstin, credit_limit_inr, current_balance_inr, tier)`
* `inventory_skus (sku_id PK, canonical_name, aliases_json, base_unit, pack_to_base_qty, case_to_base_qty, unit_price_inr, gst_rate_pct, stock_base_qty, reserved_base_qty, reorder_threshold_qty, preferred_vendor_name, batch_code, batch_expiry_date)`
* `workflows (workflow_id PK, session_id, actor_id, state, state_version, party_id FK, payment_mode, split_credit_inr, split_upi_inr, van_id, source_modality, payload_canonical_json, payload_hash, policy_status, total_inr, created_at, updated_at)`
* `workflow_items (item_id PK, workflow_id FK, sku_id FK, spoken_unit, normalized_unit, qty, base_qty, line_total_inr, match_confidence)`
* `hitl_approvals (approval_id PK, workflow_id FK, state_version, payload_hash, reason_code, breach_amount_inr, status, supervisor_id, decision_note, created_at, expires_at, decided_at)`
* `risk_briefs (brief_id PK, workflow_id FK, state_version, volume_spike_ratio, overdue_days_max, fefo_alert, severity CHECK('LOW','ELEVATED','HIGH'), summary_json, created_at)`
* `double_entry_ledger (tx_id PK, workflow_id FK, party_id FK, entry_type CHECK('DEBIT_DISPATCH','REVERSAL'), amount_inr, gst_inr, reverses_tx_id FK, idempotency_key UNIQUE, created_at)`
* `dispatch_tickets (ticket_no PK, workflow_id FK UNIQUE, van_id, status CHECK('QUEUED','CANCELLED','DISPATCHED'), receipt_hi, receipt_en, created_at)`
* `reorder_purchase_orders (po_id PK, trigger_workflow_id FK, sku_id FK, vendor_name, suggested_qty, estimated_cost_inr, status CHECK('AWAITING_HITL_APPROVAL','APPROVED','VOIDED_BY_REVERSAL','REJECTED'), created_at, updated_at)`
* `party_operational_memory (memory_id PK, party_id FK UNIQUE, preferred_van_id, default_payment_mode, receipt_language, top_skus_json, source_tx_count, last_promoted_tx_id FK, updated_at)`
* `audit_events (event_id PK, actor_id, session_id, workflow_id, state_version, action_id, tool_name, payload_hash, approval_id, ledger_tx_id, outcome, latency_ms, detail_json, created_at)`
* `session_usage_metrics (metric_id PK, session_id, workflow_id, audio_in_tokens, audio_out_tokens, text_tokens, ttfa_ms, tool_latency_ms, estimated_cost_usd, estimated_cost_inr, created_at)`

### F. Target Repository Structure

```text
e:\Build_With_Gemini\
├── docs\
│   └── VAANIOPS_KILL_CRITIC_ARCHITECTURE.md
├── Idea\
│   ├── idea_1.md ... idea_4.md
├── backend\
│   ├── app\
│   │   ├── main.py                      # FastAPI entrypoint, ADK Bidi WS relay & REST endpoints
│   │   ├── config.py                    # ADK / Vertex AI / Gemini Live config, policy & pricing rates
│   │   ├── db\
│   │   │   ├── database.py              # SQLite WAL engine, BEGIN IMMEDIATE boundaries, schema init
│   │   │   └── seed.py                  # Indian FMCG distributor seed data (parties, SKUs, overdue history)
│   │   ├── domain\
│   │   │   ├── models.py                # Canonical Pydantic models, state enums, payload_hash helper
│   │   │   ├── resolver.py              # Indian unit normalizer + fuzzy/phonetic entity resolver
│   │   │   ├── policy.py                # Deterministic stock, 2h duplicate, credit limit & ceiling checks
│   │   │   └── workflow_service.py      # Single-authority state transitions, HITL gate, atomic commit & undo
│   │   └── agents\
│   │       ├── adk_orchestrator.py      # Google ADK Agent + RunConfig + LiveRequestQueue + runner.run_live()
│   │       ├── mcp_toolset.py           # 8 NON_BLOCKING MCP/ADK ERP tools (zero raw DB mutations)
│   │       ├── recovery_solver.py       # Agent 1: Deterministic multi-option counter-offer planner
│   │       ├── risk_sentinel.py         # Agent 2: Async read-only anomaly/spike/aging/FEFO brief
│   │       ├── replenishment_agent.py   # Agent 3: Post-commit draft Reorder PO + WhatsApp/EOD comms
│   │       ├── memory_promoter.py       # Agent 5: I-03/I-04 commit-only operational memory engine
│   │       └── telemetry.py             # TTFA, tool latency, token/INR unit economics meter
│   ├── tests\
│   │   ├── test_resolver.py             # Unit normalization & low-confidence ambiguity tests
│   │   ├── test_workflow_invariants.py  # Positive + negative tests (TOCTOU 409, idempotency, TTL, undo)
│   │   ├── test_agentic_boundaries.py   # Risk Sentinel read-only, Memory commit-only, Undo voids PO
│   │   └── test_failure_injection.py    # Crash/retry/stale-hash/expired-approval failure tests
│   ├── Dockerfile
│   └── requirements.txt
└── frontend\
    ├── public\
    │   └── worklets\
    │       ├── mic-processor.js         # 16kHz mono 16-bit LE PCM AudioWorklet + SNR noise mixer
    │       └── player-processor.js      # 24kHz PCM ring buffer with instant 0ms barge-in flush
    └── src\
        ├── components\
        │   ├── VoiceStage.tsx           # Voice orb, Noise Simulator, Snap-Parchi frame upload, Latency HUD
        │   ├── WorkflowDagPanel.tsx     # Live state machine trace, state_version, payload_hash, Memory Hit
        │   ├── HitlOverrideCard.tsx     # Supervisor card (120s TTL + AI Risk Brief + 409 Stale Guard + Draft PO)
        │   ├── ErpLedgerPanel.tsx       # Mutating Inventory, Double-Entry Ledger, Dispatch + WhatsApp Receipt
        │   └── UnitEconomicsBar.tsx     # Live metered Gemini ADK cost (INR) vs Manual Ops baseline
        └── App.tsx
```

---

## 6. The 105-Second Judge-Proof Demo Script

| Time | Live Action & Hinglish Dialogue | Verified PS 02, Agentic AI & Kill Critic Proof |
| :--- | :--- | :--- |
| **0:00–0:10** | **Setup & Acoustic Resilience:** Open Split-Screen Judge Command Center. Switch Field Noise Simulator to **`Loading Dock (+12dB SNR)`** — ambient warehouse noise plays in the upstream PCM mix. | Acoustic & field resilience (`idea_2.md` Line 39) |
| **0:10–0:24** | **Vernacular + Memory Hit + Latency HUD:** Operator speaks Hinglish: *"Bhaiya, Sharma General Store ka regular van lagao aur 50 peti Tata Salt, 40 dabba Parle-G credit pe dispatch kar do."* Latency HUD shows **`TTFA: ~410ms | Tool: 16ms`**. Trace lights up **`Memory Hit (Express Van 2)`** + `DRAFT (v1)`. | Google ADK `run_live()`, Hinglish + Indian units, Promoted Memory (`I-03`/`I-04`), Visible Latency |
| **0:24–0:36** | **Mid-Sentence Barge-In Correction:** While agent starts responding, operator interrupts mid-sentence: *"Ruko ruko! 40 nahi, 15 dabba Parle-G kar do!"* Agent halts 24kHz audio instantly (`0ms` ring flush), bumps `state_version: v1 → v2`, recomputes `payload_hash`, and re-validates. | Mid-sentence interruption + spoken correction + TOCTOU hash update |
| **0:36–0:54** | **Exception Recovery Counter-Offers + Risk Sentinel HITL:** Policy engine catches **₹6,800 Credit Breach**. Agent 1 offers executable options in Hinglish (*"₹50k credit + ₹6,800 UPI split karoon, ya supervisor approval bhejoon?"*). Worker says *"Supervisor ko bhej do"*. **Supervisor HITL Card** appears (`sha256:9f3a...`, `120s TTL`) **enriched with Agent 2’s AI Risk Brief** (`4.1× volume spike + Batch B-104 FEFO alert`). Supervisor clicks **Approve Override**. | Autonomous Counter-Offer Negotiation, Async Risk Sentinel, Cryptographic HITL (`F-09` & `I-09` solved) |
| **0:54–1:12** | **Async Resume + Spoken Read-Back + Atomic Commit + Auto-Reorder PO:** Agent proactively resumes: *"Supervisor ne approve kar diya hai. 50 peti Tata Salt, 15 dabba Parle-G, Express Van 2 — confirm karoon?"* Worker says *"Haan confirm kar do"*. **Inventory drops live, GST Ledger logs `DEBIT_DISPATCH`, Hindi WhatsApp Receipt generates, AND Agent 3 autonomously opens a Draft Vendor Reorder PO (`Tata Salt < 20 peti`) in HITL!** | Transaction safety, Real backend mutation, Supply-Chain Agentic Chaining, Bonus extension |
| **1:12–1:28** | **Voice Undo (Compensating Reversal + PO Voiding):** Worker says *"Ek minute, last entry undo kar do — galat godown select ho gaya."* Agent executes `reverse_dispatch_order`, appends red **`REVERSAL`** ledger entry, restores stock atomically, and **automatically voids the triggered Draft Reorder PO (`VOIDED_BY_REVERSAL`)**. | Undo / Auditability / Coupled Recovery integrity (`I-12`) |
| **1:28–1:45** | **Snap-Parchi Vision Flash + Metered Unit Economics:** *(Quick 5s beat)* Show Snap-Parchi handwritten slip → `DRAFT`, then zoom onto live ROI counter: **`Metered Gemini Live Cost: ₹1.48 vs Manual Ops: ₹22.00 (93.2% savings)`** + Google ADK / Cloud Run overlay. | Multimodal Vision + Commercial viability & ROI at scale |

---

## 7. Work Breakdown — 5 Strict Single-Boundary Vertical Slices (Nov 23 → Dec 6)

No sprawling monoliths. Each slice obeys: *One Contract → One Boundary → Positive Tests → Negative Tests → Failure Injection → Persistence Proof*.

### Slice 1 (Nov 23–25): Google ADK Live Voice Pipe, AudioWorklets & Latency HUD
* **Scope:** Build `adk_orchestrator.py` (`Agent`, `RunConfig`, `LiveRequestQueue`, `runner.run_live()` in `StreamingMode.BIDI`, `contextWindowCompression`, `sessionResumption`), browser `mic-processor.js` (16kHz PCM + SNR noise mixer) & `player-processor.js` (24kHz PCM ring buffer with instant `0ms` flush on `serverContent.interrupted`), and live `TTFA ms` / token telemetry (`telemetry.py`).
* **Verification & Failure Injection:** Verify mid-sentence barge-in halts playback cleanly under `+12dB` noise with zero self-echo loop; verify WebSocket reconnect preserves `sessionResumption` handle.

### Slice 2 (Nov 26–27): Canonical State Machine, Entity Resolver, Recovery Solver & SQLite WAL Ledger *(Sync with Nov 26 Official Tech Session)*
* **Scope:** Seed realistic Indian FMCG distributor data (`seed.py`), build deterministic Indian unit & fuzzy/phonetic entity resolver (`resolver.py`), deterministic policy engine (`policy.py`), **Agent 1 (`recovery_solver.py`)**, and `WorkflowService` (`workflow_service.py`) with `payload_hash`, `idempotency_key`, atomic commit, and compensating reversal.
* **Verification & Failure Injection:** Automated pytest suite covering:
  * Ambiguous noisy query (`"Shar... Store"`) → deterministic `DISAMBIGUATION_REQUIRED`.
  * Credit breach → `recovery_solver.py` produces valid Plans A/B/C/D and `apply_workflow_resolution` clears policy cleanly.
  * Duplicate commit replay with same `idempotency_key` → returns existing commit without double stock deduction.
  * Direct commit attempt while `AWAITING_HITL_APPROVAL` → `403 UNAUTHORIZED_COMMIT` (`I-07` enforced).
  * Reversal undo → verifies `REVERSAL` row appended and `stock_base_qty` restored identically.

### Slice 3 (Nov 28–29): Non-Blocking MCP Toolset, Cryptographic HITL, Risk Sentinel & Auto-Reorder PO
* **Scope:** Wire all 8 `NON_BLOCKING` tools into `mcp_toolset.py`, implement authenticated `/api/approvals/{id}/decide` endpoint with `payload_hash` + `TTL` validation, server-driven `send_tool_response()` voice resumption, **Agent 2 (`risk_sentinel.py`)**, and **Agent 3 (`replenishment_agent.py`)**.
* **Verification & Failure Injection:**
  * **TOCTOU Attack Test:** Open HITL card for `v1`, trigger barge-in edit to `v2`, then click stale `v1` Approve → must return **`409 STALE_APPROVAL_REJECTED`**.
  * **TTL Expiry Test:** Advance clock past `120s` → approval attempt must fail with `410 APPROVAL_EXPIRED` and transition workflow to `EXPIRED`.
  * **Read-Only & Coupling Test:** Verify `risk_sentinel.py` opens DB in read-only mode (`I-06`); verify `reverse_dispatch_order` atomically transitions triggered Draft POs to `VOIDED_BY_REVERSAL`.

### Slice 4 (Nov 30–Dec 2): Split-Screen Judge Command Center, Tier 2 Vision & Memory, Idea Submission
* **Scope:** Build the 4-panel React Judge Command Center (`VoiceStage`, `WorkflowDagPanel`, `HitlOverrideCard`, `ErpLedgerPanel`, `UnitEconomicsBar`), add **Agent 4 (Single-Frame Snap-Parchi upload via `LiveRequestQueue`)** and **Agent 5 (`memory_promoter.py` — commit-only promotion)**, plus localized Hindi/English WhatsApp receipt & Owner EOD digest.
* **Verification & Failure Injection:**
  * Vision draft still enforces credit policy & HITL (cannot bypass `WorkflowService`).
  * `party_operational_memory` ignores `DRAFT`, `REJECTED`, and `REVERSED` transactions (`I-03`/`I-04`).
* **Competition Deliverables (Before Dec 3 Close):**
  1. Submit Hack2skill **Idea Submission** with finalized architecture diagram + **real screenshots of the working UI**.
  2. Publish **LinkedIn Build Post #1** (`#BuildwithGemini`, tagging Google Cloud India, YourStory, Hack2skill).

### Slice 5 (Dec 3–6): Google Cloud Run Deployment, Stress Verification & Final Submission
* **Scope:** Containerize FastAPI + React static bundle (`backend/Dockerfile`), deploy to **Google Cloud Run** (using Vertex AI / Gemini Live API), run end-to-end latency & noise stress checks, record **1:45 crisp demo video** following the Section 6 script.
* **Competition Deliverables (Before Dec 6 Close):**
  1. Publish **LinkedIn Build Post #2** (demo teaser + `#BuildwithGemini` for full 10% UGC rubric credit).
  2. Submit final prototype on Hack2skill (live Cloud Run URL, accessible GitHub repo, 1:45 demo video, final summary).

---

## 8. Pre-Build Lock-In Checklist (Confirm Before Coding Slice 1)

1. **Vertical Lock:** Confirm **`VAANIOPS-PS02` (B2B Distribution & Warehouse Voice ERP)** on **PS 02**.
2. **Demo Language Pair:** Confirm **Hinglish (Hindi + English)** — or specify preferred Indic language pair (e.g., Tanglish, Bengali+English, Marathi+English).
3. **API & Cloud Access:** Confirm whether you currently have a **Gemini API Key (Google AI Studio)** and/or a **Google Cloud Project with Vertex AI enabled** for local Slice 1 testing.
4. **Team Roster:** Solo (`1` member) or team (`2–4` members) for Hack2skill & LinkedIn attribution.
