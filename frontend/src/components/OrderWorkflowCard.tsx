import {
  BrainCircuit,
  CheckCircle2,
  GitCompareArrows,
  RotateCcw,
  Sparkles,
  Truck,
} from 'lucide-react';
import {
  BackendRecoveryPlan,
  DispatchOrder,
  WorkflowState,
} from '../engine/types';
import { formatINR, formatINRCompact, shortHash } from '../utils/formatters';
import { triggerHaptic } from '../utils/haptics';

interface OrderWorkflowCardProps {
  order: DispatchOrder;
  busyAction: boolean;
  dagError: string | null;
  onClearDagError: () => void;
  onApplyRecoveryPlan: (orderId: string, plan: BackendRecoveryPlan) => Promise<void>;
  onCommitOrder: (order: DispatchOrder) => Promise<string | undefined>;
  onReverseOrder: (order: DispatchOrder) => Promise<string | undefined>;
  onResolvePartyTie: (order: DispatchOrder, partyId: string) => Promise<void>;
}

function getStatePillStyle(state: WorkflowState): string {
  switch (state) {
    case 'AWAITING_HITL_APPROVAL':
      return 'bg-amber-50 border-amber-200 text-[#B45309]';
    case 'DISAMBIGUATION_REQUIRED':
      return 'bg-orange-50 border-orange-200 text-[#C2410C]';
    case 'AWAITING_VOICE_CONFIRM':
      return 'bg-sky-50 border-sky-200 text-[#0369A1]';
    case 'COMMITTED':
      return 'bg-emerald-50 border-emerald-200 text-[#047857]';
    case 'REVERSED':
    case 'REJECTED':
    case 'EXPIRED':
      return 'bg-rose-50 border-rose-200 text-[#DC2626]';
    default:
      return 'bg-slate-100 border-slate-200 text-slate-600';
  }
}

export function OrderWorkflowCard({
  order,
  busyAction,
  dagError,
  onClearDagError,
  onApplyRecoveryPlan,
  onCommitOrder,
  onReverseOrder,
  onResolvePartyTie,
}: OrderWorkflowCardProps) {
  const showCreditMeter =
    order.items.length > 0 && (order.creditHeadroomAtCheck > 0 || order.breachAmount > 0);
  const creditRatio =
    order.creditHeadroomAtCheck > 0
      ? Math.min(100, Math.round((order.creditPortion / order.creditHeadroomAtCheck) * 100))
      : order.breachAmount > 0
        ? 100
        : 0;

  return (
    <section
      aria-label="Workflow Draft and GST Invoice"
      data-testid="order-workflow-card"
      className="bg-white border border-slate-200 rounded-2xl shadow-xs p-4 flex flex-col justify-between gap-3.5"
    >
      <div className="space-y-3">
        {/* Card Header */}
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-[14px] font-bold text-[#0F172A] tracking-tight">
                Workflow {order.id} · Draft &amp; GST Invoice
              </h3>
              <span
                className={`px-2 py-0.5 rounded-full border font-mono-tabular text-[10px] font-bold whitespace-nowrap ${getStatePillStyle(
                  order.state
                )}`}
              >
                {order.state}
              </span>
            </div>
            <div className="text-[11px] text-slate-500 font-mono-tabular mt-0.5">
              Source: {order.sourceChannel} · Updated {order.updatedAt}
            </div>
          </div>

          <div
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-50 border border-slate-200 font-mono-tabular text-[10.5px] font-semibold text-slate-600 whitespace-nowrap"
            title={`Full SHA-256: ${order.sha256}`}
          >
            <span className="text-[#2563EB]">v{order.version}</span>
            <span className="text-slate-300">|</span>
            <span>SHA256: {shortHash(order.sha256)}</span>
          </div>
        </div>

        {/* Party & Route Strip */}
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-slate-50/90 border border-slate-200/90">
          <div className="flex flex-wrap items-center gap-2 text-xs min-w-0">
            <span className="font-bold text-[#0F172A] text-[13px] truncate">
              {order.partyName}
            </span>
            <span className="text-slate-300" aria-hidden="true">·</span>
            <span className="inline-flex items-center gap-1 text-slate-600 font-medium whitespace-nowrap">
              <Truck className="w-3.5 h-3.5 text-[#0891B2]" />
              {order.route}
            </span>
            <span className="text-slate-300" aria-hidden="true">·</span>
            <span
              className={`inline-flex items-center gap-1 font-semibold whitespace-nowrap ${
                order.memoryHit ? 'text-[#059669]' : 'text-slate-500'
              }`}
            >
              <BrainCircuit className="w-3.5 h-3.5" />
              {order.memoryHit ? 'Memory Hit' : 'Cold Party'}
            </span>
          </div>
          <div className="flex items-center gap-1.5 font-mono-tabular text-[10.5px]">
            <span className="px-2 py-0.5 rounded-md bg-white border border-slate-200 font-semibold text-slate-700">
              {order.paymentMode}
            </span>
            <span className="text-slate-500">{order.partyId}</span>
          </div>
        </div>

        {/* Phonetic Disambiguation Chips */}
        {order.state === 'DISAMBIGUATION_REQUIRED' &&
          order.disambiguationCandidates &&
          order.disambiguationCandidates.length > 0 && (
            <div className="p-3 rounded-xl bg-amber-50/90 border border-amber-200 space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-bold text-[#B45309]">
                <GitCompareArrows className="w-3.5 h-3.5 shrink-0" />
                <span>Phonetic Tie Detected — Select Matching Party</span>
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
                    <div className="text-[10.5px] text-slate-500 font-mono-tabular mt-0.5 truncate">
                      {cand.route} · Headroom {formatINRCompact(cand.availableHeadroom)}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}

        {/* GST Line Items Table */}
        <div className="border border-slate-200 rounded-xl overflow-x-auto smooth-scroll-region">
          <table className="w-full min-w-[430px] text-left border-collapse">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                <th className="py-2 px-3">SKU &amp; Batch</th>
                <th className="py-2 px-2 text-right">Qty</th>
                <th className="py-2 px-2 text-right">Taxable</th>
                <th className="py-2 px-2 text-right">GST</th>
                <th className="py-2 px-3 text-right">Line Total</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {order.items.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-5 text-center text-xs text-slate-500">
                    Waiting for party resolution or line items.
                  </td>
                </tr>
              ) : (
                order.items.map((item) => (
                  <tr key={item.sku} className="hover:bg-slate-50/60">
                    <td className="py-2 px-3">
                      <div className="font-semibold text-[#0F172A]">{item.name}</div>
                      <div className="font-mono-tabular text-[10.5px] text-slate-500">
                        {item.sku} · Batch {item.batchCode} ({item.totalPacks.toLocaleString('en-IN')} units)
                      </div>
                    </td>
                    <td className="py-2 px-2 text-right font-mono-tabular text-slate-700 whitespace-nowrap">
                      {item.units} {item.unitLabel}
                    </td>
                    <td className="py-2 px-2 text-right font-mono-tabular text-slate-700 whitespace-nowrap">
                      {formatINRCompact(item.taxableAmount)}
                    </td>
                    <td className="py-2 px-2 text-right font-mono-tabular text-slate-500 whitespace-nowrap">
                      {item.gstRate > 0
                        ? `${(item.gstRate * 100).toFixed(0)}% (${formatINRCompact(item.gstAmount)})`
                        : '0%'}
                    </td>
                    <td className="py-2 px-3 text-right font-mono-tabular font-semibold text-[#0F172A] whitespace-nowrap">
                      {formatINR(item.lineTotal)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
            <tfoot>
              <tr className="bg-slate-50 border-t border-slate-200">
                <td colSpan={3} className="py-2 px-3 text-xs text-slate-600 font-medium">
                  <span>Grand Payable (incl. GST)</span>
                  {order.upiPortion > 0 && (
                    <span className="ml-2 text-[#2563EB] font-mono-tabular text-[11px] font-semibold">
                      ({formatINRCompact(order.creditPortion)} Cr + {formatINRCompact(order.upiPortion)} UPI)
                    </span>
                  )}
                </td>
                <td
                  colSpan={2}
                  className="py-2 px-3 text-right font-mono-tabular text-[13.5px] font-bold text-[#0F172A] whitespace-nowrap"
                >
                  {formatINR(order.grandTotal)}
                </td>
              </tr>
            </tfoot>
          </table>
        </div>

        {/* Credit Headroom vs Order Meter */}
        {showCreditMeter && (
          <div className="p-3 rounded-xl bg-slate-50/90 border border-slate-200/90 space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono-tabular">
              <span className="text-slate-600">
                Headroom:{' '}
                <strong className="text-[#0F172A]">
                  {formatINRCompact(order.creditHeadroomAtCheck)}
                </strong>
              </span>
              {order.breachAmount > 0 ? (
                <span className="font-bold text-[#DC2626]">
                  Breach +{formatINRCompact(order.breachAmount)} ({order.breachCode})
                </span>
              ) : (
                <span className="font-semibold text-[#059669]">
                  Credit Used: {formatINRCompact(order.creditPortion)} (Within Limit)
                </span>
              )}
            </div>
            <div className="h-2 rounded-full bg-slate-200/80 overflow-hidden">
              <div
                style={{ width: `${creditRatio}%` }}
                className={`h-full rounded-full transition-all duration-300 ${
                  order.breachAmount > 0 ? 'bg-[#DC2626]' : 'bg-[#059669]'
                }`}
              />
            </div>
          </div>
        )}

        {/* Agent 1 Deterministic Recovery Plans */}
        {order.backendRecoveryPlans.length > 0 && (
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-[#0F172A]">
              <Sparkles className="w-3.5 h-3.5 text-[#2563EB]" />
              <span>Agent 1 Recovery Plans ({order.backendRecoveryPlans.length})</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {order.backendRecoveryPlans.map((plan) => {
                const disabled =
                  busyAction ||
                  (order.state !== 'AWAITING_HITL_APPROVAL' &&
                    order.state !== 'AWAITING_VOICE_CONFIRM');
                return (
                  <button
                    key={plan.planCode}
                    type="button"
                    disabled={disabled}
                    onClick={() => {
                      triggerHaptic('tap');
                      onClearDagError();
                      void onApplyRecoveryPlan(order.id, plan);
                    }}
                    className="min-h-[44px] p-2.5 rounded-xl border text-left transition-all cursor-pointer touch-manipulation disabled:opacity-50 disabled:cursor-not-allowed bg-white border-slate-200 hover:border-[#2563EB] hover:bg-blue-50/40"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-[#0F172A] leading-snug">
                        {plan.title}
                      </span>
                      <span className="font-mono-tabular text-[9.5px] font-semibold text-[#2563EB] bg-blue-50 px-1.5 py-0.5 rounded shrink-0">
                        {plan.resolutionType}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-500 mt-1 leading-snug">
                      {plan.description}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>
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
            <span className="font-bold">Reversal Audit Note:</span> {order.reversalReason}
          </div>
        )}
      </div>

      {/* Primary Execution Actions */}
      <div className="pt-3 border-t border-slate-200 flex flex-col sm:flex-row sm:items-center gap-2">
        <button
          type="button"
          onClick={() => void onCommitOrder(order)}
          disabled={busyAction || order.state !== 'AWAITING_VOICE_CONFIRM'}
          className="flex-1 min-h-[42px] px-4 py-2 rounded-xl bg-[#2563EB] hover:bg-blue-700 disabled:bg-slate-200 disabled:text-slate-500 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap cursor-pointer touch-manipulation disabled:cursor-not-allowed"
        >
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>Confirm Read-Back &amp; Commit</span>
        </button>

        <button
          type="button"
          onClick={() => void onReverseOrder(order)}
          disabled={busyAction || order.state !== 'COMMITTED'}
          className="w-full sm:w-auto min-h-[42px] px-3.5 py-2 rounded-xl bg-white hover:bg-rose-50 border border-rose-300 text-[#DC2626] disabled:border-slate-200 disabled:text-slate-400 disabled:hover:bg-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap cursor-pointer touch-manipulation disabled:cursor-not-allowed"
        >
          <RotateCcw className="w-4 h-4 shrink-0" />
          <span>Voice Undo (Reverse)</span>
        </button>
      </div>
    </section>
  );
}
