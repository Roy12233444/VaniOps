import { useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock,
  Eye,
  EyeOff,
  GitCompareArrows,
  Package,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import {
  BackendRecoveryPlan,
  DispatchOrder,
  RiskAlert,
  WorkflowState,
} from '../engine/types';
import { formatCountdown, formatINR, formatINRCompact, shortHash } from '../utils/formatters';
import { triggerHaptic } from '../utils/haptics';

interface UnifiedOrderBentoCardProps {
  order: DispatchOrder;
  supervisorToken: string;
  busyAction: boolean;
  dagError: string | null;
  hitlError: string | null;
  onSupervisorTokenChange: (token: string) => void;
  onClearDagError: () => void;
  onClearHitlError: () => void;
  onApplyRecoveryPlan: (orderId: string, plan: BackendRecoveryPlan) => Promise<void>;
  onApproveHitl: (order: DispatchOrder, token: string) => Promise<void>;
  onRejectHitl: (order: DispatchOrder, token: string) => Promise<void>;
  onResetHitlTtl: (orderId: string) => Promise<void>;
  onCommitOrder: (order: DispatchOrder) => Promise<string | undefined>;
  onReverseOrder: (order: DispatchOrder) => Promise<string | undefined>;
  onResolvePartyTie: (order: DispatchOrder, partyId: string) => Promise<void>;
}

interface RiskChip {
  id: string;
  label: string;
  severity: 'amber' | 'rose' | 'cyan';
  detail: string;
}

function getPartyInitials(partyName: string): string {
  const words = partyName
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length === 0) return 'VO';
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return `${words[0][0] ?? ''}${words[1][0] ?? ''}`.toUpperCase();
}

function humanizeRiskLabel(alert: RiskAlert): string {
  const raw = alert.label.trim();
  const upper = raw.toUpperCase();
  if (upper.includes('OVERDUE')) {
    const daysMatch = raw.match(/(\d+)\s*d/i) || alert.detail.match(/(\d+)\s*days?/i);
    return daysMatch ? `${daysMatch[1]}d Overdue` : 'Overdue Balance';
  }
  if (upper.includes('CREDIT') || upper.includes('BREACH') || upper.includes('HEADROOM')) {
    return 'Over Credit Limit';
  }
  if (upper.includes('STOCK') || upper.includes('REORDER') || upper.includes('LOW_INVENTORY')) {
    return 'Low Stock';
  }
  if (upper.includes('DUPLICATE')) {
    return 'Duplicate Order';
  }
  if (upper.includes('EXPIRY') || upper.includes('FEFO')) {
    return 'Near-Expiry Batch';
  }
  return raw;
}

function buildDisplayRiskChips(order: DispatchOrder): RiskChip[] {
  const chips: RiskChip[] = order.riskAlerts.map((alert) => ({
    id: alert.id,
    label: humanizeRiskLabel(alert),
    severity: alert.severity,
    detail: alert.detail,
  }));

  const hasCreditChip = chips.some((c) => c.label.toLowerCase().includes('credit'));
  if (order.breachAmount > 0 && !hasCreditChip) {
    chips.push({
      id: 'credit-limit-breach',
      label: 'Over Credit Limit',
      severity: 'rose',
      detail: `Requested credit exceeds limit by ${formatINRCompact(order.breachAmount)}.`,
    });
  }
  return chips;
}

function getChipToneClass(severity: 'amber' | 'rose' | 'cyan'): string {
  if (severity === 'rose') {
    return 'bg-rose-100/80 border-rose-200 text-[#DC2626]';
  }
  if (severity === 'amber') {
    return 'bg-amber-100/80 border-amber-200 text-[#B45309]';
  }
  return 'bg-sky-100/80 border-sky-200 text-[#0369A1]';
}

function getStateExplanation(order: DispatchOrder): {
  toneClass: string;
  headline: string;
  body: string;
  icon: 'amber' | 'sky' | 'emerald' | 'rose' | 'slate';
} {
  const state: WorkflowState = order.state;
  if (state === 'AWAITING_HITL_APPROVAL') {
    return {
      toneClass: 'bg-amber-50/90 border-amber-200 text-amber-950',
      headline: 'Needs manager approval to proceed',
      body:
        order.breachAmount > 0
          ? `Order is ${formatINRCompact(order.breachAmount)} over the buyer's credit limit. Apply Auto-Fix on the left or enter Manager PIN below.`
          : 'Policy guard paused this order for manager review. Enter Manager PIN to override or reject.',
      icon: 'amber',
    };
  }
  if (state === 'EXPIRED' || order.hitlExpired) {
    return {
      toneClass: 'bg-rose-50 border-rose-200 text-rose-950',
      headline: 'Approval window expired',
      body: 'The 120-second manager timer ran out. Click Re-open 120s above or pick an Auto-Fix option.',
      icon: 'rose',
    };
  }
  if (state === 'DISAMBIGUATION_REQUIRED') {
    return {
      toneClass: 'bg-amber-50/90 border-amber-200 text-amber-950',
      headline: 'Pick the matching store on the left',
      body: 'Similar buyer names matched in voice/text. Choose the exact store to run credit & stock checks.',
      icon: 'amber',
    };
  }
  if (state === 'AWAITING_VOICE_CONFIRM') {
    return {
      toneClass: 'bg-sky-50 border-sky-200 text-sky-950',
      headline: 'All checks passed — ready to confirm',
      body: order.supervisorActor
        ? `Approved by ${order.supervisorActor}. Click Confirm & Send Order to post to the ledger.`
        : 'Credit and FEFO stock checks are clear. Click Confirm & Send Order to finalize.',
      icon: 'sky',
    };
  }
  if (state === 'COMMITTED') {
    return {
      toneClass: 'bg-emerald-50 border-emerald-200 text-emerald-950',
      headline: 'Order confirmed & recorded',
      body: 'Double-entry ledger, FEFO stock deduction, and buyer memory have been updated safely.',
      icon: 'emerald',
    };
  }
  if (state === 'REVERSED') {
    return {
      toneClass: 'bg-rose-50 border-rose-200 text-rose-950',
      headline: 'Order undone cleanly',
      body: 'A compensating reversal entry restored buyer credit headroom and stock batches.',
      icon: 'rose',
    };
  }
  if (state === 'REJECTED') {
    return {
      toneClass: 'bg-rose-50 border-rose-200 text-rose-950',
      headline: 'Manager declined override',
      body: 'This order was blocked by the supervisor. Send an updated order or adjust items below.',
      icon: 'rose',
    };
  }
  return {
    toneClass: 'bg-slate-100 border-slate-200 text-slate-800',
    headline: 'Draft order captured',
    body: 'Preparing deterministic credit and stock verification.',
    icon: 'slate',
  };
}

export function UnifiedOrderBentoCard({
  order,
  supervisorToken,
  busyAction,
  dagError,
  hitlError,
  onSupervisorTokenChange,
  onClearDagError,
  onClearHitlError,
  onApplyRecoveryPlan,
  onApproveHitl,
  onRejectHitl,
  onResetHitlTtl,
  onCommitOrder,
  onReverseOrder,
  onResolvePartyTie,
}: UnifiedOrderBentoCardProps) {
  const [showProDetails, setShowProDetails] = useState(false);
  const [showToken, setShowToken] = useState(false);

  const initials = getPartyInitials(order.partyName);
  const riskChips = buildDisplayRiskChips(order);
  const explanation = getStateExplanation(order);

  const hasLowStock =
    order.breachCode.toUpperCase().includes('STOCK') ||
    riskChips.some((c) => c.label.toLowerCase().includes('stock'));

  const creditRatio =
    order.creditHeadroomAtCheck > 0
      ? Math.min(100, Math.round((order.creditPortion / order.creditHeadroomAtCheck) * 100))
      : order.breachAmount > 0
        ? 100
        : 0;

  const isDisambiguating = order.state === 'DISAMBIGUATION_REQUIRED';
  const isNeedsApproval =
    order.state === 'AWAITING_HITL_APPROVAL' || order.state === 'EXPIRED' || order.hitlExpired;
  const isNegativeTerminal = order.state === 'REJECTED' || order.state === 'REVERSED';
  const isReadyToConfirm = order.state === 'AWAITING_VOICE_CONFIRM';
  const isCommitted = order.state === 'COMMITTED';

  const step2Done = !isDisambiguating;
  const step3Done = isReadyToConfirm || isCommitted;

  const primaryRecoveryPlan = order.backendRecoveryPlans[0] ?? null;
  const secondaryRecoveryPlans = order.backendRecoveryPlans.slice(1);
  const canApplyRecovery =
    order.state === 'AWAITING_HITL_APPROVAL' || order.state === 'AWAITING_VOICE_CONFIRM';

  return (
    <article
      data-testid="unified-order-bento-card"
      aria-label={`Order card for ${order.partyName}`}
      className="bg-white border border-slate-200/90 rounded-3xl shadow-sm p-4 sm:p-5 space-y-4"
    >
      {/* Top 4-Step Segmented Progress Stepper */}
      <div
        data-testid="bento-progress-stepper"
        className="bg-slate-100/90 border border-slate-200/70 rounded-2xl p-1 grid grid-cols-2 sm:grid-cols-4 gap-1 text-xs font-semibold"
      >
        {/* Step 1: Captured */}
        <div className="px-3 py-1.5 rounded-xl bg-white/80 text-slate-700 flex items-center justify-center gap-1.5 shadow-2xs">
          <Check className="w-3.5 h-3.5 text-[#059669] shrink-0" />
          <span>Captured</span>
        </div>

        {/* Step 2: Checked / Pick Buyer */}
        <div
          className={`px-3 py-1.5 rounded-xl flex items-center justify-center gap-1.5 ${
            isDisambiguating
              ? 'bg-amber-100/90 border border-amber-300/80 text-[#B45309] shadow-2xs'
              : step2Done
                ? 'bg-white/80 text-slate-700 shadow-2xs'
                : 'text-slate-400'
          }`}
        >
          {isDisambiguating ? (
            <>
              <span className="w-2 h-2 rounded-full bg-[#D97706] shrink-0" />
              <span>Pick Buyer</span>
            </>
          ) : (
            <>
              <Check className="w-3.5 h-3.5 text-[#059669] shrink-0" />
              <span>Checked</span>
            </>
          )}
        </div>

        {/* Step 3: Needs Approval / Policy Clear / Reversed */}
        <div
          className={`px-3 py-1.5 rounded-xl flex items-center justify-center gap-1.5 ${
            isNeedsApproval
              ? 'bg-amber-100/90 border border-amber-300/80 text-[#B45309] shadow-2xs'
              : isNegativeTerminal
                ? 'bg-rose-100 border border-rose-300 text-[#DC2626] shadow-2xs'
                : step3Done
                  ? 'bg-white/80 text-slate-700 shadow-2xs'
                  : 'text-slate-400'
          }`}
        >
          {isNeedsApproval ? (
            <>
              <span className="w-2 h-2 rounded-full bg-[#D97706] shrink-0" />
              <span>
                {order.hitlExpired || order.state === 'EXPIRED' ? 'Timer Expired' : 'Needs Approval'}
              </span>
            </>
          ) : order.state === 'REJECTED' ? (
            <>
              <XCircle className="w-3.5 h-3.5 shrink-0" />
              <span>Rejected</span>
            </>
          ) : order.state === 'REVERSED' ? (
            <>
              <RotateCcw className="w-3.5 h-3.5 shrink-0" />
              <span>Undone</span>
            </>
          ) : step3Done ? (
            <>
              <Check className="w-3.5 h-3.5 text-[#059669] shrink-0" />
              <span>Policy Clear</span>
            </>
          ) : (
            <span>Needs Approval</span>
          )}
        </div>

        {/* Step 4: Confirm / Confirmed */}
        <div
          className={`px-3 py-1.5 rounded-xl flex items-center justify-center gap-1.5 ${
            isReadyToConfirm
              ? 'bg-blue-100/90 border border-blue-300 text-[#1D4ED8] shadow-2xs'
              : isCommitted
                ? 'bg-emerald-100 border border-emerald-300 text-[#047857] shadow-2xs'
                : 'text-slate-400'
          }`}
        >
          {isReadyToConfirm ? (
            <>
              <span className="w-2 h-2 rounded-full bg-[#2563EB] shrink-0" />
              <span>Ready to Confirm</span>
            </>
          ) : isCommitted ? (
            <>
              <CheckCircle2 className="w-3.5 h-3.5 text-[#059669] shrink-0" />
              <span>Confirmed</span>
            </>
          ) : (
            <span>Confirm</span>
          )}
        </div>
      </div>

      {/* Bento Header: Party Avatar + Name + Timer + Pro Details Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-11 h-11 rounded-2xl bg-indigo-100/80 border border-indigo-200/70 text-[#3730A3] font-bold text-sm flex items-center justify-center shrink-0">
            {initials}
          </div>
          <div className="min-w-0">
            <h3 className="text-[17px] font-bold text-[#0F172A] tracking-tight truncate">
              {order.partyName}
            </h3>
            <div className="flex flex-wrap items-center gap-2 mt-0.5">
              <span className="px-2.5 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-[11px] font-semibold text-slate-700 whitespace-nowrap">
                {order.route}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 text-[11.5px] font-semibold whitespace-nowrap ${
                  order.memoryHit ? 'text-[#059669]' : 'text-slate-500'
                }`}
              >
                <span
                  className={`w-2 h-2 rounded-full ${
                    order.memoryHit ? 'bg-[#059669]' : 'bg-slate-400'
                  }`}
                />
                {order.memoryHit ? 'Repeat Buyer' : 'New Buyer'}
              </span>
              {order.paymentMode !== 'CREDIT' && (
                <span className="px-2 py-0.5 rounded-full bg-blue-50 border border-blue-200 text-[11px] font-semibold text-[#1D4ED8] whitespace-nowrap">
                  {order.paymentMode === 'SPLIT' ? 'Split Credit + UPI' : order.paymentMode}
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          {isNeedsApproval && (
            <div className="flex items-center gap-1.5">
              <div
                data-testid="hitl-countdown"
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border font-mono-tabular text-xs font-bold whitespace-nowrap ${
                  order.hitlExpired || order.state === 'EXPIRED'
                    ? 'bg-rose-50 border-rose-300 text-[#DC2626]'
                    : 'bg-amber-50 border-amber-200 text-[#B45309]'
                }`}
              >
                <Clock className="w-3.5 h-3.5 shrink-0" />
                <span>
                  {order.hitlExpired || order.state === 'EXPIRED'
                    ? 'EXPIRED'
                    : formatCountdown(order.hitlTtlSeconds)}
                </span>
              </div>
              {(order.hitlExpired || order.state === 'EXPIRED') && (
                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() => {
                    triggerHaptic('tap');
                    void onResetHitlTtl(order.id);
                  }}
                  className="px-2.5 py-1.5 rounded-xl bg-amber-100 hover:bg-amber-200 text-[#B45309] text-[11px] font-bold cursor-pointer transition-colors whitespace-nowrap disabled:opacity-50"
                >
                  Re-open 120s
                </button>
              )}
            </div>
          )}

          {/* Pro Details Switch */}
          <div className="inline-flex items-center gap-2">
            <span className="text-xs font-semibold text-slate-600">Pro Details</span>
            <button
              type="button"
              role="switch"
              aria-checked={showProDetails}
              aria-label="Toggle Pro Details"
              data-testid="pro-details-toggle"
              onClick={() => {
                triggerHaptic('tap');
                setShowProDetails((v) => !v);
              }}
              className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors cursor-pointer ${
                showProDetails
                  ? 'bg-[#2563EB] border-[#2563EB]'
                  : 'bg-slate-200 border-slate-300'
              }`}
            >
              <span
                className={`inline-block h-4.5 w-4.5 transform rounded-full bg-white shadow-xs transition-transform ${
                  showProDetails ? 'translate-x-5.5' : 'translate-x-0.5'
                }`}
              />
            </button>
          </div>
        </div>
      </div>

      {/* Collapsible Pro Details Strip (Hidden by default) */}
      {showProDetails && (
        <div
          data-testid="pro-details-drawer"
          className="px-3.5 py-2.5 rounded-2xl bg-slate-900 text-slate-200 font-mono-tabular text-[11px] flex flex-wrap items-center gap-x-3.5 gap-y-1"
        >
          <span>
            Order <strong className="text-white">{order.id}</strong>
          </span>
          <span className="text-slate-500">·</span>
          <span>
            <strong className="text-sky-300">v{order.version}</strong>
          </span>
          <span className="text-slate-500">·</span>
          <span title={order.sha256}>SHA256: {shortHash(order.sha256)}</span>
          <span className="text-slate-500">·</span>
          <span>Party: {order.partyId}</span>
          <span className="text-slate-500">·</span>
          <span>State: {order.state}</span>
          <span className="text-slate-500">·</span>
          <span>Payment: {order.paymentMode}</span>
          <span className="text-slate-500">·</span>
          <span>
            Taxable {formatINRCompact(order.taxableTotal)} + GST {formatINRCompact(order.gstTotal)}
          </span>
        </div>
      )}

      {/* 2-Column Bento Interior */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        {/* LEFT BENTO ZONE: Order & Auto-Fix */}
        <section
          aria-label="Order and Auto-Fix"
          data-testid="order-workflow-card"
          className="lg:col-span-7 min-w-0 bg-slate-50/80 border border-slate-200/80 rounded-2xl p-4 flex flex-col justify-between gap-3.5"
        >
          <div className="space-y-3">
            <h4 className="text-[13px] font-bold text-[#0F172A] tracking-tight">
              Order &amp; Auto-Fix
            </h4>

            {/* Phonetic Buyer Disambiguation Chips */}
            {isDisambiguating &&
              order.disambiguationCandidates &&
              order.disambiguationCandidates.length > 0 && (
                <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 space-y-2">
                  <div className="flex items-center gap-1.5 text-xs font-bold text-[#B45309]">
                    <GitCompareArrows className="w-3.5 h-3.5 shrink-0" />
                    <span>Pick Matching Store</span>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {order.disambiguationCandidates.map((cand) => (
                      <button
                        key={cand.partyId}
                        type="button"
                        disabled={busyAction}
                        onClick={() => {
                          triggerHaptic('success');
                          onClearDagError();
                          void onResolvePartyTie(order, cand.partyId);
                        }}
                        className="min-h-[44px] text-left px-3 py-2 rounded-xl bg-white border border-amber-200 hover:border-[#2563EB] hover:ring-2 hover:ring-blue-100 transition-all cursor-pointer touch-manipulation disabled:opacity-50"
                      >
                        <div className="flex items-center justify-between gap-2 text-xs font-semibold text-[#0F172A]">
                          <span className="truncate">{cand.partyName}</span>
                          <span className="font-mono-tabular text-[10.5px] text-[#2563EB] shrink-0">
                            {(cand.phoneticScore * 100).toFixed(0)}% match
                          </span>
                        </div>
                        <div className="text-[10.5px] text-slate-500 mt-0.5 truncate">
                          {cand.route} · {formatINRCompact(cand.availableHeadroom)} limit left
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              )}

            {/* Modern SKU Pill Rows */}
            <div className="space-y-2">
              {order.items.length === 0 ? (
                <div className="bg-white border border-slate-200/90 rounded-xl px-3.5 py-4 text-center text-xs text-slate-500">
                  Pick the matching store above to load SKU batches and GST invoice totals.
                </div>
              ) : (
                order.items.map((item) => (
                  <div
                    key={item.sku}
                    className="bg-white border border-slate-200/90 rounded-xl px-3.5 py-3 shadow-2xs flex items-center justify-between gap-3"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="w-9 h-9 rounded-lg bg-slate-100 border border-slate-200/80 text-slate-600 flex items-center justify-center shrink-0">
                        <Package className="w-4 h-4" />
                      </div>
                      <div className="min-w-0">
                        <div className="font-bold text-[13.5px] text-[#0F172A] truncate">
                          {item.name}
                        </div>
                        <div className="text-[11.5px] text-slate-500 truncate">
                          {item.units} {item.unitLabel} • Batch {item.batchCode}
                        </div>
                      </div>
                    </div>

                    <div className="text-right shrink-0 whitespace-nowrap">
                      <span className="font-mono-tabular font-bold text-[14px] text-[#0F172A]">
                        {formatINRCompact(item.lineTotal)}
                      </span>{' '}
                      <span className="text-[11px] text-slate-500 font-medium">(GST incl.)</span>
                    </div>
                  </div>
                ))
              )}

              {(order.items.length > 1 || order.upiPortion > 0) && (
                <div className="bg-white/90 border border-slate-200 rounded-xl px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-semibold text-slate-600">
                    Grand Total{' '}
                    {order.upiPortion > 0 && (
                      <span className="text-[#2563EB] font-mono-tabular ml-1">
                        ({formatINRCompact(order.creditPortion)} Cr + {formatINRCompact(order.upiPortion)} UPI)
                      </span>
                    )}
                  </span>
                  <span className="font-mono-tabular font-bold text-[13.5px] text-[#0F172A]">
                    {formatINR(order.grandTotal)}
                  </span>
                </div>
              )}
            </div>

            {/* Visual Credit & Stock Meter */}
            {order.items.length > 0 && (
              <div className="space-y-1.5 pt-0.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-[#0F172A]">
                    Visual Credit &amp; Stock Meter
                  </span>
                  <div className="flex items-center gap-1.5">
                    {hasLowStock && (
                      <span className="px-2 py-0.5 rounded-full bg-amber-100/90 border border-amber-200 text-[#B45309] text-[10.5px] font-bold whitespace-nowrap">
                        Low Stock
                      </span>
                    )}
                    <span
                      className={`px-2 py-0.5 rounded-full border text-[10.5px] font-bold whitespace-nowrap ${
                        order.breachAmount > 0
                          ? 'bg-rose-50 border-rose-200 text-[#DC2626]'
                          : 'bg-emerald-50 border-emerald-200 text-[#047857]'
                      }`}
                    >
                      {order.breachAmount > 0 ? 'Over Limit' : 'Within Limit'}
                    </span>
                  </div>
                </div>

                <div className="h-2.5 rounded-full bg-slate-200/80 overflow-hidden">
                  <div
                    style={{ width: `${Math.max(creditRatio, order.breachAmount > 0 ? 100 : 12)}%` }}
                    className={`h-full rounded-full transition-all duration-300 ${
                      order.breachAmount > 0
                        ? 'bg-gradient-to-r from-[#2563EB] via-[#EC4899] to-[#F59E0B]'
                        : 'bg-gradient-to-r from-[#10B981] to-[#2563EB]'
                    }`}
                  />
                </div>

                <p className="text-[11.5px] font-medium text-slate-600 font-mono-tabular">
                  {order.breachAmount > 0
                    ? `${formatINRCompact(order.creditHeadroomAtCheck)} limit left • Over limit by ${formatINRCompact(order.breachAmount)}`
                    : `${formatINRCompact(order.creditHeadroomAtCheck)} limit available • Using ${formatINRCompact(order.creditPortion)} credit`}
                </p>
              </div>
            )}
          </div>

          {/* Primary Auto-Fix / Commit / Undo Actions */}
          <div className="space-y-2 pt-1">
            {primaryRecoveryPlan && canApplyRecovery && (
              <div className="space-y-2">
                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() => {
                    triggerHaptic('tap');
                    onClearDagError();
                    void onApplyRecoveryPlan(order.id, primaryRecoveryPlan);
                  }}
                  className="w-full min-h-[44px] px-4 py-2.5 rounded-xl bg-gradient-to-r from-[#1D4ED8] via-[#3730A3] to-[#5B21B6] hover:brightness-110 text-white text-xs font-bold shadow-md shadow-indigo-500/20 flex items-center justify-between gap-2 transition-all cursor-pointer touch-manipulation disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <span className="inline-flex items-center gap-2 min-w-0">
                    <Sparkles className="w-4 h-4 shrink-0" />
                    <span className="truncate">Auto-Fix: {primaryRecoveryPlan.title}</span>
                  </span>
                  <span className="shrink-0 font-mono-tabular" aria-hidden="true">
                    &rarr;
                  </span>
                </button>

                {secondaryRecoveryPlans.length > 0 && (
                  <div
                    className={`grid gap-1.5 ${
                      secondaryRecoveryPlans.length > 1
                        ? 'grid-cols-1 sm:grid-cols-2'
                        : 'grid-cols-1'
                    }`}
                  >
                    {secondaryRecoveryPlans.map((plan) => (
                      <button
                        key={plan.planCode}
                        type="button"
                        disabled={busyAction}
                        onClick={() => {
                          triggerHaptic('tap');
                          onClearDagError();
                          void onApplyRecoveryPlan(order.id, plan);
                        }}
                        className="px-3 py-2 rounded-xl bg-white hover:bg-indigo-50/70 border border-indigo-200/80 text-left transition-colors cursor-pointer disabled:opacity-50"
                      >
                        <div className="text-[11.5px] font-bold text-[#1E3A8A] truncate">
                          {plan.title}
                        </div>
                        <div className="text-[10.5px] text-slate-500 truncate mt-0.5">
                          {plan.description}
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {isReadyToConfirm && (
              <button
                type="button"
                data-testid="commit-order-btn"
                disabled={busyAction}
                onClick={() => void onCommitOrder(order)}
                className="w-full min-h-[44px] px-4 py-2.5 rounded-xl bg-gradient-to-r from-[#2563EB] to-[#4F46E5] hover:brightness-110 text-white text-xs font-bold shadow-md shadow-blue-500/20 inline-flex items-center justify-center gap-2 transition-all cursor-pointer touch-manipulation disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>Confirm &amp; Send Order</span>
                <span aria-hidden="true">&rarr;</span>
              </button>
            )}

            {isCommitted && (
              <button
                type="button"
                data-testid="reverse-order-btn"
                disabled={busyAction}
                onClick={() => void onReverseOrder(order)}
                className="w-full min-h-[42px] px-4 py-2 rounded-xl bg-white hover:bg-rose-50 border border-rose-300 text-[#DC2626] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer touch-manipulation disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <RotateCcw className="w-4 h-4 shrink-0" />
                <span>Undo Order (Reverse)</span>
              </button>
            )}

            {dagError && (
              <div
                role="alert"
                className="px-3 py-2 rounded-xl bg-rose-50 border border-rose-200 text-xs text-[#DC2626] font-medium"
              >
                {dagError}
              </div>
            )}

            {order.reversalReason && (
              <div className="px-3 py-2 rounded-xl bg-rose-50 border border-rose-200 text-xs text-[#DC2626]">
                <span className="font-bold">Undo Note:</span> {order.reversalReason}
              </div>
            )}
          </div>
        </section>

        {/* RIGHT BENTO ZONE: Risk Signals & Manager PIN */}
        <section
          aria-label="Risk Signals and Manager PIN"
          data-testid="hitl-risk-card"
          className="lg:col-span-5 min-w-0 bg-slate-50/80 border border-slate-200/80 rounded-2xl p-4 flex flex-col justify-between gap-3.5"
        >
          <div className="space-y-3">
            <h4 className="text-[13px] font-bold text-[#0F172A] tracking-tight">
              Risk Signals &amp; Manager PIN
            </h4>

            {/* Risk Signal Chips */}
            {riskChips.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {riskChips.map((chip) => (
                  <span
                    key={chip.id}
                    title={chip.detail}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-bold whitespace-nowrap ${getChipToneClass(
                      chip.severity
                    )}`}
                  >
                    <AlertTriangle className="w-3 h-3 shrink-0" />
                    {chip.label}
                  </span>
                ))}
              </div>
            )}

            {/* Plain-Language State Summary Banner */}
            <div
              data-testid="hitl-state-banner"
              className={`p-3 rounded-xl border text-xs space-y-1 ${explanation.toneClass}`}
            >
              <div className="flex items-center gap-1.5 font-bold">
                {explanation.icon === 'amber' ? (
                  <ShieldAlert className="w-4 h-4 text-[#D97706] shrink-0" />
                ) : explanation.icon === 'emerald' ? (
                  <CheckCircle2 className="w-4 h-4 text-[#059669] shrink-0" />
                ) : explanation.icon === 'rose' ? (
                  <XCircle className="w-4 h-4 text-[#DC2626] shrink-0" />
                ) : (
                  <ShieldCheck className="w-4 h-4 text-[#0284C7] shrink-0" />
                )}
                <span>{explanation.headline}</span>
              </div>
              <p className="text-[11.5px] leading-relaxed opacity-90">{explanation.body}</p>
            </div>

            {/* Extra Risk Details only when Pro Details is ON */}
            {showProDetails && order.riskAlerts.length > 0 && (
              <div className="rounded-xl border border-slate-200 bg-white divide-y divide-slate-100">
                {order.riskAlerts.map((alert) => (
                  <div
                    key={`${alert.id}-pro`}
                    className="px-3 py-1.5 flex items-start justify-between gap-2 text-[11px]"
                  >
                    <span className="font-mono-tabular font-semibold text-slate-700 shrink-0">
                      {alert.label}
                    </span>
                    <span className="text-slate-500 text-right">{alert.detail}</span>
                  </div>
                ))}
              </div>
            )}

            {/* Manager Approval PIN Input + 1-Click Fill Demo PIN */}
            <div className="space-y-1.5">
              <label
                htmlFor="supervisor-token-input"
                className="block text-xs font-bold text-[#0F172A]"
              >
                Manager Approval PIN
              </label>

              <div className="bg-white border border-slate-200/90 rounded-xl px-2.5 py-1.5 flex items-center gap-1.5 focus-within:border-[#2563EB] focus-within:ring-2 focus-within:ring-blue-100 transition-all">
                <input
                  id="supervisor-token-input"
                  type={showToken ? 'text' : 'password'}
                  value={supervisorToken}
                  onChange={(e) => {
                    onSupervisorTokenChange(e.target.value);
                    if (hitlError) onClearHitlError();
                  }}
                  placeholder="Enter Manager PIN"
                  autoComplete="off"
                  className="flex-1 min-w-0 bg-transparent font-mono-tabular text-xs text-[#0F172A] placeholder:text-slate-400 focus:outline-none"
                />

                <button
                  type="button"
                  onClick={() => {
                    triggerHaptic('tap');
                    setShowToken((v) => !v);
                  }}
                  aria-label={showToken ? 'Mask Manager PIN' : 'Reveal Manager PIN'}
                  className="p-1 rounded-md text-slate-400 hover:text-slate-700 cursor-pointer shrink-0"
                >
                  {showToken ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                </button>

                <button
                  type="button"
                  data-testid="fill-demo-pin-btn"
                  onClick={() => {
                    triggerHaptic('tap');
                    onSupervisorTokenChange('SUP-DEMO-123');
                    if (hitlError) onClearHitlError();
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-blue-50 border border-slate-200 hover:border-blue-300 text-[11px] font-bold text-slate-700 hover:text-[#2563EB] whitespace-nowrap cursor-pointer transition-colors shrink-0"
                >
                  Fill Demo PIN
                </button>
              </div>

              {hitlError && (
                <p role="alert" className="text-[11.5px] text-[#DC2626] font-medium">
                  {hitlError}
                </p>
              )}
            </div>
          </div>

          {/* Approve / Reject Footer */}
          <div className="pt-2 grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => void onApproveHitl(order, supervisorToken)}
              disabled={busyAction || order.state !== 'AWAITING_HITL_APPROVAL'}
              className="min-h-[42px] px-3 py-2 rounded-xl bg-[#059669] hover:bg-emerald-700 disabled:bg-slate-200 disabled:text-slate-400 text-white text-xs font-bold inline-flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap cursor-pointer touch-manipulation disabled:cursor-not-allowed shadow-xs"
            >
              <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
              <span>Approve Override</span>
            </button>

            <button
              type="button"
              onClick={() => void onRejectHitl(order, supervisorToken)}
              disabled={busyAction || order.state !== 'AWAITING_HITL_APPROVAL'}
              className="min-h-[42px] px-3 py-2 rounded-xl bg-white hover:bg-rose-50 border border-slate-200 hover:border-rose-300 text-slate-700 hover:text-[#DC2626] disabled:bg-slate-100 disabled:border-slate-200 disabled:text-slate-400 disabled:hover:bg-slate-100 text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap cursor-pointer touch-manipulation disabled:cursor-not-allowed"
            >
              <XCircle className="w-3.5 h-3.5 shrink-0" />
              <span>Reject</span>
            </button>
          </div>
        </section>
      </div>
    </article>
  );
}
