import { X, Mic, ShieldAlert, Sparkles, CheckCircle2, RotateCcw, ArrowRight } from 'lucide-react';
import { WorkflowState } from '../engine/types';
import { triggerHaptic } from '../utils/haptics';

interface OnboardingGuideModalProps {
  open: boolean;
  onClose: () => void;
  onOpenArchitecture?: () => void;
}

const GUIDE_STEPS = [
  {
    step: '01',
    title: 'Capture Voice / Text / Parchi',
    desc: 'Speak Hinglish ("50 peti Tata Salt 2kg"), use Quick Text-Intent, or upload a Snap-Parchi photo (Gemini 2.5 Vision when live).',
    icon: Mic,
    tone: 'text-[#0284C7] bg-sky-50 border-sky-200',
  },
  {
    step: '02',
    title: '4-Gate Policy & RiskSentinel',
    desc: 'Backend checks Stock, 120m Duplicate Window, Credit Limit, and ₹1L ceiling against SQLite WAL (?mode=ro RiskSentinel spike/overdue/FEFO).',
    icon: ShieldAlert,
    tone: 'text-[#D97706] bg-amber-50 border-amber-200',
  },
  {
    step: '03',
    title: 'Agent 1 Recovery (A/B/C) or HITL',
    desc: 'Clear breaches instantly with Split Credit+UPI (Plan A), Cap to Credit (Plan B), Swap SKU (Plan C), or Supervisor X-Supervisor-Token.',
    icon: Sparkles,
    tone: 'text-[#0891B2] bg-cyan-50 border-cyan-200',
  },
  {
    step: '04',
    title: 'Spoken Read-Back Commit',
    desc: 'Double-entry ledger DEBIT_DISPATCH, live stock deduction, Agent 3 replenishment PO, and Agent 5 Buyer Memory execute atomically.',
    icon: CheckCircle2,
    tone: 'text-[#059669] bg-emerald-50 border-emerald-200',
  },
  {
    step: '05',
    title: 'Voice Undo & Forensic Vault',
    desc: 'Zero deletions: Voice Undo appends a compensating REVERSAL ledger row, restores FEFO stock, and marks pending POs VOIDED_BY_REVERSAL.',
    icon: RotateCcw,
    tone: 'text-[#DC2626] bg-rose-50 border-rose-200',
  },
];

export function OnboardingGuideModal({
  open,
  onClose,
  onOpenArchitecture,
}: OnboardingGuideModalProps) {
  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="How VaniOps Works Guide"
      className="fixed inset-0 z-[70] flex items-center justify-center p-4 bg-slate-900/45 backdrop-blur-xs"
    >
      <div className="w-full max-w-2xl bg-white border border-slate-200 rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[90dvh]">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between gap-3 bg-slate-50/70">
          <div>
            <h2 className="text-base font-bold text-[#0F172A]">
              How VaniOps Works (VAANIOPS-PS02)
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Single Mutation Authority SQLite WAL · Deterministic Invariants I-01 to I-15
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              triggerHaptic('tap');
              onClose();
            }}
            aria-label="Close guide modal"
            className="w-8 h-8 rounded-lg inline-flex items-center justify-center text-slate-500 hover:bg-slate-200/70 hover:text-[#0F172A] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-3">
          {GUIDE_STEPS.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.step}
                className="p-3.5 rounded-xl border border-slate-200 bg-white flex items-start gap-3.5"
              >
                <div
                  className={`w-9 h-9 rounded-lg border flex items-center justify-center shrink-0 ${item.tone}`}
                >
                  <Icon className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono-tabular text-[11px] font-bold text-slate-400">
                      STEP {item.step}
                    </span>
                    <h3 className="text-xs font-bold text-[#0F172A]">{item.title}</h3>
                  </div>
                  <p className="text-xs text-slate-600 mt-1 leading-relaxed">{item.desc}</p>
                </div>
              </div>
            );
          })}
        </div>

        <div className="px-5 py-3 border-t border-slate-200 bg-slate-50 flex flex-wrap items-center justify-between gap-2.5">
          <span className="font-mono-tabular text-[11px] text-slate-500">
            Supervisor Demo Token: Check VANIOPS_SUPERVISOR_TOKEN env (e.g. SUP-DEMO-123)
          </span>
          <div className="flex items-center gap-2">
            {onOpenArchitecture && (
              <button
                type="button"
                onClick={() => {
                  triggerHaptic('tap');
                  onClose();
                  onOpenArchitecture();
                }}
                className="h-9 px-3.5 rounded-lg border border-blue-200 bg-blue-50 hover:bg-blue-100 text-[#1D4ED8] text-xs font-semibold cursor-pointer inline-flex items-center gap-1"
              >
                <span>Full Architecture &amp; Guide</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                triggerHaptic('tap');
                onClose();
              }}
              className="h-9 px-4 rounded-lg bg-[#0284C7] hover:bg-sky-700 text-white text-xs font-semibold cursor-pointer"
            >
              Got It
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

interface NextStepSmartHintProps {
  state: WorkflowState;
  hitlExpired: boolean;
}

export function NextStepSmartHint({ state, hitlExpired }: NextStepSmartHintProps) {
  const hint = (() => {
    switch (state) {
      case 'DISAMBIGUATION_REQUIRED':
        return {
          tone: 'bg-sky-50 border-sky-200 text-[#0369A1]',
          text: 'Next Step: Phonetic tie detected — select the matching party below to unlock validation.',
        };
      case 'AWAITING_HITL_APPROVAL':
        return hitlExpired
          ? {
              tone: 'bg-rose-50 border-rose-200 text-[#DC2626]',
              text: 'Next Step: 120s HITL window expired — click "Re-open 120s TTL" or apply Agent 1 Recovery Plan.',
            }
          : {
              tone: 'bg-amber-50 border-amber-200 text-[#B45309]',
              text: 'Next Step: Apply an Agent 1 Recovery Plan (A/B/C) OR enter X-Supervisor-Token and click Approve Override.',
            };
      case 'EXPIRED':
        return {
          tone: 'bg-rose-50 border-rose-200 text-[#DC2626]',
          text: 'Next Step: Workflow expired (I-06 immutable). Click "Re-open 120s TTL" to clone a fresh approval window.',
        };
      case 'AWAITING_VOICE_CONFIRM':
        return {
          tone: 'bg-emerald-50 border-emerald-200 text-[#047857]',
          text: 'Next Step: Policy gates cleared! Click "Confirm Read-Back & Commit" to post to Double-Entry Ledger.',
        };
      case 'COMMITTED':
        return {
          tone: 'bg-emerald-50 border-emerald-200 text-[#047857]',
          text: 'Committed to SQLite WAL. Inspect ERP Ledger, Agent Ops (Vendor POs/Memory), or test "Voice Undo (Reverse)".',
        };
      case 'REVERSED':
        return {
          tone: 'bg-rose-50 border-rose-200 text-[#DC2626]',
          text: 'Compensating REVERSAL posted (stock & credit restored, POs voided). Trigger another preset or enter a new order.',
        };
      case 'REJECTED':
        return {
          tone: 'bg-rose-50 border-rose-200 text-[#DC2626]',
          text: 'Workflow rejected by supervisor. Load a preset or submit a new Quick Text-Intent order.',
        };
      default:
        return {
          tone: 'bg-slate-50 border-slate-200 text-slate-600',
          text: 'Next Step: Submit a spoken/text dispatch intent or click a 1-Click Demo Preset in the sidebar.',
        };
    }
  })();

  return (
    <div
      data-testid="next-step-smart-hint"
      className={`px-3.5 py-2 rounded-lg border text-xs font-medium flex items-center gap-2 ${hint.tone}`}
    >
      <ArrowRight className="w-3.5 h-3.5 shrink-0" />
      <span>{hint.text}</span>
    </div>
  );
}
