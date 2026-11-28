import { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import {
  ArrowRight,
  Bot,
  BrainCircuit,
  Camera,
  CheckCircle2,
  Cpu,
  Database,
  FileCheck2,
  GitCompareArrows,
  Lock,
  Mic,
  PackagePlus,
  Play,
  QrCode,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import {
  ActiveView,
  AuthMode,
  DemoPresetId,
  LiveTelemetrySummary,
} from '../engine/types';
import { triggerHaptic } from '../utils/haptics';

interface ArchitectureGuideViewProps {
  authMode: AuthMode;
  telemetry: LiveTelemetrySummary;
  onTriggerPreset: (preset: DemoPresetId) => Promise<void>;
  onNavigateView: (view: ActiveView) => void;
  onOpenJuryQr: () => void;
}

type StageId = 'intake' | 'adk' | 'policy' | 'hitl' | 'wal';
type InvariantCategory = 'ALL' | 'WAL' | 'AI_SAFETY' | 'CONCURRENCY';

const PIPELINE_STAGES: {
  id: StageId;
  step: string;
  title: string;
  subtitle: string;
  endpointOrFile: string;
  summary: string;
  bullets: string[];
}[] = [
  {
    id: 'intake',
    step: '01',
    title: 'Multimodal Intake',
    subtitle: 'Voice · Vision · Text',
    endpointOrFile: 'WS /ws/voice/{session_id} · POST /api/intents/parchi · /api/chat',
    summary:
      'Captures off-thread 16kHz PCM microphone audio via AudioWorklet (plus 24kHz ring-buffer playback), handwritten parchi images via Gemini 2.5 Vision, or natural-language Hinglish/Hindi/English text.',
    bullets: [
      'AudioWorklet runs off the UI thread (public/worklets/mic-processor.js & player-processor.js).',
      'Agent 4 Snap-Parchi Vision extracts buyer, quantities, and Indian packaging hints (peti, dabba, bora, kg).',
      'Copilot Chat supports natural emergency order creation with live tool execution.',
    ],
  },
  {
    id: 'adk',
    step: '02',
    title: 'Google ADK & MCP Tools',
    subtitle: '8 NON_BLOCKING Tools',
    endpointOrFile: 'backend/app/agents/mcp_toolset.py · adk_orchestrator.py',
    summary:
      'Gemini 2.5 Flash & Native Audio invoke 8 typed NON_BLOCKING FunctionTools instead of generating raw SQL. Every mutation is routed strictly through WorkflowService.',
    bullets: [
      'Tools: upsert_dispatch_draft, validate_dispatch_workflow, apply_workflow_resolution, get_workflow_status, commit_dispatch_order, reverse_dispatch_order, get_party_memory, generate_dispatch_summary.',
      'Zero raw SQL generation from LLMs (I-01 Single Mutation Authority).',
      'Fail-closed credential checks return 503 / WS 1008 if live API keys are absent.',
    ],
  },
  {
    id: 'policy',
    step: '03',
    title: '4-Gate Policy Engine',
    subtitle: 'Deterministic Guardrails',
    endpointOrFile: 'backend/app/domain/policy.py · risk_sentinel.py',
    summary:
      'Every draft is evaluated deterministically against SQLite WAL stock, duplicate order windows, credit headroom, high-value ceilings, and read-only RiskSentinel signals.',
    bullets: [
      'Gate 1: Live FEFO Stock Availability (INSUFFICIENT_STOCK).',
      'Gate 2: 120-Minute Duplicate Order Window (DUPLICATE_ORDER_WINDOW).',
      'Gate 3: Party Credit Limit & Headroom (CREDIT_LIMIT_EXCEEDED).',
      'Gate 4: ₹1,00,000 High-Value Ceiling + ?mode=ro RiskSentinel (Volume Spike, Aging >= 45d, FEFO <= 30d).',
    ],
  },
  {
    id: 'hitl',
    step: '04',
    title: 'Disambiguation & HITL',
    subtitle: 'Recovery or HMAC Gate',
    endpointOrFile: 'POST /api/workflows/{id}/resolve · /api/hitl/{id}/decide',
    summary:
      'Ambiguous buyer names lock downstream policy until resolved. Policy breaches offer Agent 1 Recovery Plans (A/B/C) or a human-only 120s TTL X-Supervisor-Token gate.',
    bullets: [
      'No AI Self-Approval (F-08): Voice/Chat agents can never approve HITL overrides or vendor POs.',
      'Constant-time HMAC verification against VANIOPS_SUPERVISOR_TOKEN.',
      'Optimistic concurrency checks state_version + SHA-256 payload_hash on every decision.',
    ],
  },
  {
    id: 'wal',
    step: '05',
    title: 'SQLite WAL Commit & Undo',
    subtitle: 'Append-Only Ledger',
    endpointOrFile: 'POST /api/workflows/{id}/commit · /reverse',
    summary:
      'Read-back confirmation executes atomic double-entry ledger debit, FEFO batch stock deduction, dispatch ticket generation, Agent 3 POs, and Agent 5 memory promotion.',
    bullets: [
      'SQLite triggers (trg_ledger_no_update, trg_ledger_no_delete, trg_audit_no_update, trg_audit_no_delete) enforce zero-deletion immutability.',
      'Voice Undo appends a compensating REVERSAL row, restores stock/credit, and marks pending POs VOIDED_BY_REVERSAL.',
    ],
  },
];

const AGENTS = [
  {
    id: 'Agent 1',
    name: 'Deterministic Recovery Solver',
    file: 'recovery_solver.py',
    boundary: 'Read / Propose Plans A, B, C',
    icon: Sparkles,
    tone: 'text-[#2563EB] bg-blue-50 border-blue-200',
    desc: 'Computes deterministic Split Credit+UPI, Cap-to-Credit, Switch-Cash, or Swap-SKU plans so breaches resolve without supervisor escalation.',
  },
  {
    id: 'Agent 2',
    name: 'RiskSentinel (?mode=ro)',
    file: 'risk_sentinel.py',
    boundary: 'Physically Read-Only SQLite URI',
    icon: ShieldAlert,
    tone: 'text-[#D97706] bg-amber-50 border-amber-200',
    desc: 'Executes strictly on ?mode=ro connections to flag >= 2.5x volume spikes, >= 45d overdue receivables, and <= 30d FEFO batch expiry.',
  },
  {
    id: 'Agent 3',
    name: 'Replenishment & Comms',
    file: 'replenishment_agent.py',
    boundary: 'Threshold POs + F-03 Receipt Gate',
    icon: PackagePlus,
    tone: 'text-[#059669] bg-emerald-50 border-emerald-200',
    desc: 'Drafts vendor reorder POs when stock drops below threshold and formats HI/HINGLISH/EN WhatsApp, SMS, and Shift Digest summaries.',
  },
  {
    id: 'Agent 4',
    name: 'Snap-Parchi Vision OCR',
    file: 'adk_orchestrator.py',
    boundary: 'Gemini 2.5 Flash Structured JSON',
    icon: Camera,
    tone: 'text-[#4F46E5] bg-indigo-50 border-indigo-200',
    desc: 'Extracts buyer name, line items, and vernacular packaging hints (peti, dabba, bora, kg) from handwritten bills into validated drafts.',
  },
  {
    id: 'Agent 5',
    name: 'Party Operational Memory',
    file: 'memory_promoter.py',
    boundary: 'Commit-Only Memory Promotion',
    icon: BrainCircuit,
    tone: 'text-[#0891B2] bg-cyan-50 border-cyan-200',
    desc: 'Promotes preferred van route, payment terms, language, and top SKUs exclusively after COMMITTED orders—never from unverified drafts.',
  },
];

const INVARIANTS: {
  code: string;
  category: Exclude<InvariantCategory, 'ALL'>;
  title: string;
  guarantee: string;
}[] = [
  {
    code: 'I-01 / Authority',
    category: 'WAL',
    title: 'Single Mutation Authority',
    guarantee: 'All workflow, inventory, and ledger writes pass exclusively through WorkflowService inside SQLite WAL.',
  },
  {
    code: 'F-08 / Security',
    category: 'AI_SAFETY',
    title: 'No AI Self-Approval',
    guarantee: 'LLMs and voice tools cannot approve hitl_approvals or reorder_purchase_orders; human X-Supervisor-Token HMAC is mandatory.',
  },
  {
    code: 'F-11 / Ledger',
    category: 'WAL',
    title: 'Append-Only Immutability Triggers',
    guarantee: 'SQLite triggers physically block UPDATE/DELETE on double_entry_ledger and audit_events; Voice Undo writes compensating REVERSAL rows.',
  },
  {
    code: 'I-06 / Concurrency',
    category: 'CONCURRENCY',
    title: 'Optimistic Version & Payload Hash Lock',
    guarantee: 'Resolutions, HITL overrides, and commits verify expected_state_version + SHA-256 payload_hash and reject stale requests with 409.',
  },
  {
    code: 'I-09 / TTL',
    category: 'CONCURRENCY',
    title: '120-Second HITL Window & Re-open Clone',
    guarantee: 'Expired HITL approvals fail closed with 410 Gone and transition to immutable EXPIRED; operators can explicitly clone a fresh 120s window.',
  },
  {
    code: 'F-03 / F-06',
    category: 'AI_SAFETY',
    title: 'Fail-Closed Live Credentials & Receipt Gate',
    guarantee: 'Missing Gemini credentials isolate AI routes (503 / WS 1008) while deterministic ERP continues; receipts render only after COMMITTED/REVERSED.',
  },
];

export function ArchitectureGuideView({
  authMode,
  telemetry,
  onTriggerPreset,
  onNavigateView,
  onOpenJuryQr,
}: ArchitectureGuideViewProps) {
  const [selectedStage, setSelectedStage] = useState<StageId>('intake');
  const [invFilter, setInvFilter] = useState<InvariantCategory>('ALL');
  const [miniQrSvg, setMiniQrSvg] = useState<string>('');

  const liveUrl = 'https://vaniops.onrender.com/';

  useEffect(() => {
    let cancelled = false;
    void QRCode.toString(liveUrl, {
      type: 'svg',
      margin: 1,
      width: 112,
      color: { dark: '#0F172A', light: '#FFFFFF' },
    }).then((svg) => {
      if (!cancelled) setMiniQrSvg(svg);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const activeStage = PIPELINE_STAGES.find((s) => s.id === selectedStage) ?? PIPELINE_STAGES[0];
  const filteredInvariants =
    invFilter === 'ALL' ? INVARIANTS : INVARIANTS.filter((i) => i.category === invFilter);

  const displayCost = telemetry.eventCount > 0 ? telemetry.costInr.toFixed(2) : '0.00';
  const displaySavings = telemetry.eventCount > 0 ? `${telemetry.savingsPct}%` : '97%';

  return (
    <div data-testid="architecture-guide-view" className="space-y-4 max-w-[1440px] mx-auto pb-8">
      {/* SECTION A: Hero Summary + Live Unit Economics + Jury Mobile QR */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
        <section className="xl:col-span-7 bg-white border border-slate-200 rounded-2xl p-5 shadow-2xs flex flex-col justify-between gap-4">
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="px-2.5 py-0.5 rounded-full bg-indigo-50 border border-indigo-200 text-[#4338CA] text-[11px] font-bold">
                VAANIOPS-PS02 Enterprise Architecture
              </span>
              <span className="px-2.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-[#047857] text-[11px] font-semibold">
                {authMode === 'OFFLINE_DETERMINISTIC' ? 'Deterministic Mode' : 'Gemini 2.5 Live Active'}
              </span>
            </div>
            <h1 className="text-lg font-bold text-[#0F172A] tracking-tight">
              Dual-Brain Voice-to-ERP Architecture: Gemini 2.5 Intelligence + Deterministic SQLite WAL
            </h1>
            <p className="text-xs text-slate-600 leading-relaxed">
              VaniOps separates <strong>probabilistic multimodal understanding</strong> (Gemini 2.5 Native Audio
              16kHz/24kHz BIDI, Snap-Parchi Vision OCR, and Hinglish Copilot) from{' '}
              <strong>deterministic ERP mutation authority</strong> (WorkflowService, 4-Gate Policy Engine,
              ?mode=ro RiskSentinel, and append-only double-entry SQLite WAL triggers).
            </p>
          </div>

          {/* Live Unit Economics Bar */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-2 border-t border-slate-100">
            <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200">
              <div className="text-[10.5px] text-slate-500 font-medium">VaniOps Cost</div>
              <div className="font-mono-tabular text-sm font-bold text-[#0F172A] mt-0.5">
                ₹{displayCost}/op
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200">
              <div className="text-[10.5px] text-slate-500 font-medium">Manual Baseline</div>
              <div className="font-mono-tabular text-sm font-bold text-slate-400 line-through mt-0.5">
                ₹{telemetry.manualBaselineInr.toFixed(2)}/op
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-emerald-50/70 border border-emerald-200">
              <div className="text-[10.5px] text-[#047857] font-medium">Cost Reduction</div>
              <div className="font-mono-tabular text-sm font-bold text-[#059669] mt-0.5">
                {displaySavings} saved
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200">
              <div className="text-[10.5px] text-slate-500 font-medium">Latency / WAL</div>
              <div className="font-mono-tabular text-xs font-bold text-[#0F172A] mt-1">
                {telemetry.toolLatencyMs}ms · {telemetry.walActive ? 'WAL OK' : 'OFF'}
              </div>
            </div>
          </div>
        </section>

        {/* Embedded Jury QR Card */}
        <section className="xl:col-span-5 bg-white border border-slate-200 rounded-2xl p-5 shadow-2xs flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="space-y-2.5 flex-1 min-w-0">
            <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-blue-50 border border-blue-200 text-[#1D4ED8] text-[11px] font-bold">
              <QrCode className="w-3.5 h-3.5" />
              <span>Jury Mobile Access</span>
            </div>
            <h2 className="text-[15px] font-bold text-[#0F172A]">
              Scan to Challenge VaniOps on 5G
            </h2>
            <p className="text-xs text-slate-600 leading-relaxed">
              Judges can scan this QR code from any smartphone camera to open{' '}
              <span className="font-mono-tabular font-semibold text-[#0F172A]">vaniops.onrender.com</span>{' '}
              and test Live Voice, Snap-Parchi, and HITL approvals directly.
            </p>
            <button
              type="button"
              onClick={() => {
                triggerHaptic('tap');
                onOpenJuryQr();
              }}
              className="h-9 px-3.5 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
            >
              <QrCode className="w-3.5 h-3.5" />
              <span>Open Fullscreen Jury QR</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => {
              triggerHaptic('tap');
              onOpenJuryQr();
            }}
            title="Click to enlarge Jury QR"
            className="p-2.5 rounded-2xl border border-slate-200 bg-slate-50 hover:border-blue-300 transition-colors cursor-pointer shrink-0"
          >
            <div
              className="bg-white p-1.5 rounded-xl border border-slate-200"
              dangerouslySetInnerHTML={{ __html: miniQrSvg }}
            />
          </button>
        </section>
      </div>

      {/* SECTION B: Interactive 5-Stage End-to-End Request Pipeline */}
      <section className="bg-white border border-slate-200 rounded-2xl p-5 shadow-2xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[15px] font-bold text-[#0F172A]">
              Interactive End-to-End Execution Pipeline
            </h2>
            <p className="text-xs text-slate-500">
              Click any stage below to inspect exact routes, safety boundaries, and SQLite WAL guarantees
            </p>
          </div>
          <span className="font-mono-tabular text-[11px] text-slate-500">
            5 Deterministic Stages
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          {PIPELINE_STAGES.map((stage) => {
            const active = stage.id === selectedStage;
            return (
              <button
                key={stage.id}
                type="button"
                onClick={() => {
                  triggerHaptic('tap');
                  setSelectedStage(stage.id);
                }}
                className={`text-left p-3 rounded-xl border transition-all cursor-pointer ${
                  active
                    ? 'bg-blue-50/80 border-[#2563EB] ring-2 ring-blue-100'
                    : 'bg-slate-50/60 border-slate-200 hover:bg-white hover:border-slate-300'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`font-mono-tabular text-[10.5px] font-bold px-2 py-0.5 rounded-full ${
                      active ? 'bg-[#2563EB] text-white' : 'bg-slate-200/80 text-slate-600'
                    }`}
                  >
                    STAGE {stage.step}
                  </span>
                  <ArrowRight
                    className={`w-3.5 h-3.5 ${active ? 'text-[#2563EB]' : 'text-slate-400'}`}
                  />
                </div>
                <div className="mt-2 text-xs font-bold text-[#0F172A]">{stage.title}</div>
                <div className="text-[11px] text-slate-500 mt-0.5">{stage.subtitle}</div>
              </button>
            );
          })}
        </div>

        {/* Selected Stage Inspector */}
        <div
          data-testid="pipeline-stage-inspector"
          className="p-4 rounded-xl bg-slate-50/90 border border-slate-200 space-y-2.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Cpu className="w-4 h-4 text-[#2563EB]" />
              <h3 className="text-xs font-bold text-[#0F172A]">
                Stage {activeStage.step}: {activeStage.title}
              </h3>
            </div>
            <span className="font-mono-tabular text-[11px] px-2.5 py-0.5 rounded-md bg-white border border-slate-200 text-[#1D4ED8]">
              {activeStage.endpointOrFile}
            </span>
          </div>
          <p className="text-xs text-slate-700 leading-relaxed">{activeStage.summary}</p>
          <ul className="space-y-1">
            {activeStage.bullets.map((b) => (
              <li key={b} className="flex items-start gap-2 text-xs text-slate-600">
                <CheckCircle2 className="w-3.5 h-3.5 text-[#059669] mt-0.5 shrink-0" />
                <span>{b}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* SECTION C: All 5 Specialized VaniOps Agents */}
      <section className="bg-white border border-slate-200 rounded-2xl p-5 shadow-2xs space-y-3.5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-[15px] font-bold text-[#0F172A]">
            The 5 Specialized VaniOps Agents
          </h2>
          <span className="text-xs text-slate-500 font-medium">
            Strict Read/Write Isolation
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-5 gap-3">
          {AGENTS.map((ag) => {
            const Icon = ag.icon;
            return (
              <article
                key={ag.id}
                className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/50 flex flex-col justify-between gap-2.5"
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className={`px-2 py-0.5 rounded-full border text-[10.5px] font-bold ${ag.tone}`}>
                      {ag.id}
                    </span>
                    <Icon className="w-4 h-4 text-slate-500" />
                  </div>
                  <div className="text-xs font-bold text-[#0F172A]">{ag.name}</div>
                  <p className="text-[11.5px] text-slate-600 leading-relaxed">{ag.desc}</p>
                </div>

                <div className="pt-2 border-t border-slate-200/80 space-y-1 font-mono-tabular text-[10px]">
                  <div className="text-[#2563EB] font-semibold truncate">{ag.file}</div>
                  <div className="text-slate-500 truncate">{ag.boundary}</div>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* SECTION D & E: Security Invariants + 60-Second Interactive Judge Test Matrix */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        <section className="xl:col-span-7 bg-white border border-slate-200 rounded-2xl p-5 shadow-2xs space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Lock className="w-4 h-4 text-[#059669]" />
              <h2 className="text-[15px] font-bold text-[#0F172A]">
                Security &amp; Invariant Constitution
              </h2>
            </div>

            <div className="inline-flex p-1 rounded-xl bg-slate-100 border border-slate-200 gap-1">
              {(
                [
                  { id: 'ALL', label: 'All' },
                  { id: 'WAL', label: 'SQLite WAL' },
                  { id: 'AI_SAFETY', label: 'AI Safety' },
                  { id: 'CONCURRENCY', label: 'HITL & Locks' },
                ] as const
              ).map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setInvFilter(f.id)}
                  className={`px-2.5 py-1 rounded-lg text-[10.5px] font-semibold cursor-pointer transition-colors ${
                    invFilter === f.id
                      ? 'bg-white text-[#2563EB] shadow-2xs'
                      : 'text-slate-600 hover:text-[#0F172A]'
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          <div className="divide-y divide-slate-100 border border-slate-200 rounded-xl overflow-hidden">
            {filteredInvariants.map((inv) => (
              <div key={inv.code} className="p-3 bg-white hover:bg-slate-50/70 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-[#0F172A]">{inv.title}</span>
                  <span className="font-mono-tabular text-[10px] font-bold px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 shrink-0">
                    {inv.code}
                  </span>
                </div>
                <p className="text-[11.5px] text-slate-600 leading-relaxed">{inv.guarantee}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="xl:col-span-5 bg-white border border-slate-200 rounded-2xl p-5 shadow-2xs space-y-3.5">
          <div className="flex items-center gap-2">
            <FileCheck2 className="w-4 h-4 text-[#2563EB]" />
            <h2 className="text-[15px] font-bold text-[#0F172A]">
              60-Second Interactive Judge Test Matrix
            </h2>
          </div>

          <div className="space-y-2.5">
            <div className="p-3 rounded-xl border border-slate-200 bg-slate-50/60 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="text-xs font-bold text-[#0F172A] flex items-center gap-1.5">
                  <ShieldAlert className="w-3.5 h-3.5 text-[#D97706]" />
                  <span>1. Credit Breach &amp; HITL Token Gate</span>
                </div>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  Verify Agent 1 Plans, RiskSentinel, and token <code className="font-mono-tabular">SUP-DEMO-123</code>
                </p>
              </div>
              <button
                type="button"
                onClick={() => void onTriggerPreset('HERO_CREDIT_BREACH')}
                className="h-8 px-3 rounded-lg bg-[#2563EB] hover:bg-blue-700 text-white text-[11px] font-semibold inline-flex items-center gap-1 shrink-0 cursor-pointer"
              >
                <Play className="w-3 h-3" />
                <span>Run</span>
              </button>
            </div>

            <div className="p-3 rounded-xl border border-slate-200 bg-slate-50/60 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="text-xs font-bold text-[#0F172A] flex items-center gap-1.5">
                  <GitCompareArrows className="w-3.5 h-3.5 text-orange-600" />
                  <span>2. Phonetic Tie Disambiguation</span>
                </div>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  Locks downstream policy until buyer candidate is chosen
                </p>
              </div>
              <button
                type="button"
                onClick={() => void onTriggerPreset('SHARMA_SHARDA_TIE')}
                className="h-8 px-3 rounded-lg bg-[#2563EB] hover:bg-blue-700 text-white text-[11px] font-semibold inline-flex items-center gap-1 shrink-0 cursor-pointer"
              >
                <Play className="w-3 h-3" />
                <span>Run</span>
              </button>
            </div>

            <div className="p-3 rounded-xl border border-slate-200 bg-slate-50/60 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="text-xs font-bold text-[#0F172A] flex items-center gap-1.5">
                  <RotateCcw className="w-3.5 h-3.5 text-[#DC2626]" />
                  <span>3. Append-Only Voice Undo</span>
                </div>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  Compensating REVERSAL ledger row + stock &amp; PO voiding
                </p>
              </div>
              <button
                type="button"
                onClick={() => void onTriggerPreset('VOICE_UNDO')}
                className="h-8 px-3 rounded-lg bg-[#2563EB] hover:bg-blue-700 text-white text-[11px] font-semibold inline-flex items-center gap-1 shrink-0 cursor-pointer"
              >
                <Play className="w-3 h-3" />
                <span>Run</span>
              </button>
            </div>

            <div className="grid grid-cols-3 gap-2 pt-1">
              <button
                type="button"
                onClick={() => onNavigateView('dispatch')}
                className="h-9 px-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-[11px] font-semibold text-[#0F172A] inline-flex items-center justify-center gap-1 cursor-pointer"
              >
                <Mic className="w-3.5 h-3.5 text-[#2563EB]" />
                <span>Live Voice</span>
              </button>
              <button
                type="button"
                onClick={() => onNavigateView('ledger')}
                className="h-9 px-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-[11px] font-semibold text-[#0F172A] inline-flex items-center justify-center gap-1 cursor-pointer"
              >
                <Database className="w-3.5 h-3.5 text-[#059669]" />
                <span>ERP Vault</span>
              </button>
              <button
                type="button"
                onClick={() => onNavigateView('agent-ops')}
                className="h-9 px-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-[11px] font-semibold text-[#0F172A] inline-flex items-center justify-center gap-1 cursor-pointer"
              >
                <Bot className="w-3.5 h-3.5 text-[#4F46E5]" />
                <span>Agent Ops</span>
              </button>
            </div>
          </div>

          <div className="p-3 rounded-xl bg-emerald-50/70 border border-emerald-200 flex items-start gap-2 text-[11.5px] text-[#047857]">
            <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" />
            <span>
              Zero mock adapters: every demo jump above writes real transactions into{' '}
              <code className="font-mono-tabular font-bold">SQLite WAL</code> and updates telemetry live.
            </span>
          </div>
        </section>
      </div>
    </div>
  );
}
