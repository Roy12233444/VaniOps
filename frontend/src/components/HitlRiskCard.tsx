import { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Eye,
  EyeOff,
  GitCompareArrows,
  KeyRound,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { DispatchOrder } from '../engine/types';
import { formatCountdown, formatINR } from '../utils/formatters';
import { triggerHaptic } from '../utils/haptics';

interface HitlRiskCardProps {
  order: DispatchOrder;
  supervisorToken: string;
  busyAction: boolean;
  hitlError: string | null;
  onSupervisorTokenChange: (token: string) => void;
  onClearHitlError: () => void;
  onApproveHitl: (order: DispatchOrder, token: string) => Promise<void>;
  onRejectHitl: (order: DispatchOrder, token: string) => Promise<void>;
  onResetHitlTtl: (orderId: string) => Promise<void>;
}

export function HitlRiskCard({
  order,
  supervisorToken,
  busyAction,
  hitlError,
  onSupervisorTokenChange,
  onClearHitlError,
  onApproveHitl,
  onRejectHitl,
  onResetHitlTtl,
}: HitlRiskCardProps) {
  const [showToken, setShowToken] = useState(false);

  return (
    <section
      aria-label="Supervisor HITL and Agent 2 RiskSentinel"
      data-testid="hitl-risk-card"
      className="bg-white border border-slate-200 rounded-2xl shadow-xs p-4 flex flex-col justify-between gap-3.5"
    >
      <div className="space-y-3.5">
        {/* Card Header */}
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[14px] font-bold text-[#0F172A] tracking-tight">
            Supervisor HITL &amp; RiskSentinel
          </h3>
          <span className="font-mono-tabular text-[10.5px] font-semibold px-2 py-0.5 rounded-md bg-slate-100 text-slate-600">
            Guard v2.4
          </span>
        </div>

        {/* Strictly State-Accurate Status Banner */}
        {order.state === 'AWAITING_HITL_APPROVAL' || order.state === 'EXPIRED' ? (
          <div
            data-testid="hitl-state-banner"
            className="p-3 rounded-xl bg-amber-50 border border-amber-300 space-y-2"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-start gap-2 min-w-0">
                <ShieldAlert className="w-4 h-4 text-[#D97706] mt-0.5 shrink-0" />
                <div className="min-w-0">
                  <div className="font-mono-tabular text-xs font-bold text-[#B45309] truncate">
                    {order.state === 'EXPIRED' ? 'HITL_WINDOW_EXPIRED' : order.breachCode}
                  </div>
                  <div className="font-mono-tabular text-xs font-semibold text-[#0F172A] mt-0.5">
                    Breach: {formatINR(order.breachAmount)}
                  </div>
                </div>
              </div>

              <div
                data-testid="hitl-countdown"
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border font-mono-tabular text-xs font-bold shrink-0 ${
                  order.hitlExpired || order.state === 'EXPIRED'
                    ? 'bg-rose-100 border-rose-300 text-[#DC2626]'
                    : 'bg-white border-amber-300 text-[#B45309]'
                }`}
              >
                <Clock className="w-3.5 h-3.5" />
                <span>
                  {order.hitlExpired || order.state === 'EXPIRED'
                    ? 'EXPIRED'
                    : formatCountdown(order.hitlTtlSeconds)}
                </span>
              </div>
            </div>

            <div className="flex items-center justify-between text-[11px] text-amber-900/80 font-mono-tabular">
              <span>120s TTL Approval Window</span>
              {order.hitlExpired || order.state === 'EXPIRED' ? (
                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() => {
                    triggerHaptic('tap');
                    void onResetHitlTtl(order.id);
                  }}
                  className="underline font-semibold text-[#B45309] hover:text-amber-900 cursor-pointer"
                >
                  Re-open 120s TTL
                </button>
              ) : (
                <span>Headroom: {formatINR(order.creditHeadroomAtCheck)}</span>
              )}
            </div>
          </div>
        ) : order.state === 'DISAMBIGUATION_REQUIRED' ? (
          <div
            data-testid="hitl-state-banner"
            className="p-3 rounded-xl bg-amber-50 border border-amber-200 flex items-start gap-2.5"
          >
            <GitCompareArrows className="w-4 h-4 text-[#D97706] mt-0.5 shrink-0" />
            <div>
              <div className="font-mono-tabular text-xs font-bold text-[#B45309]">
                PARTY_DISAMBIGUATION_REQUIRED
              </div>
              <p className="text-xs text-amber-900/85 mt-0.5 leading-relaxed">
                Waiting on party selection. Pick the matching buyer in the workflow card to run
                credit &amp; FEFO policy gates.
              </p>
            </div>
          </div>
        ) : order.state === 'REVERSED' || order.state === 'REJECTED' ? (
          <div
            data-testid="hitl-state-banner"
            className="p-3 rounded-xl bg-rose-50 border border-rose-200 flex items-start gap-2.5"
          >
            <XCircle className="w-4 h-4 text-[#DC2626] mt-0.5 shrink-0" />
            <div>
              <div className="font-mono-tabular text-xs font-bold text-[#DC2626]">
                {order.state === 'REVERSED' ? 'ORDER_REVERSED_IN_WAL' : 'HITL_OVERRIDE_REJECTED'}
              </div>
              <p className="text-xs text-rose-900/85 mt-0.5 leading-relaxed">
                {order.state === 'REVERSED'
                  ? 'Append-only compensating REVERSAL posted. Credit headroom & FEFO batch restored.'
                  : 'Supervisor declined credit breach override.'}
              </p>
            </div>
          </div>
        ) : order.state === 'AWAITING_VOICE_CONFIRM' ? (
          <div
            data-testid="hitl-state-banner"
            className="p-3 rounded-xl bg-sky-50 border border-sky-200 flex items-start gap-2.5"
          >
            <ShieldCheck className="w-4 h-4 text-[#0284C7] mt-0.5 shrink-0" />
            <div>
              <div className="font-mono-tabular text-xs font-bold text-[#0369A1]">
                CLEAR FOR READ-BACK &amp; COMMIT
              </div>
              <p className="text-xs text-sky-900/80 mt-0.5 leading-relaxed">
                {order.supervisorActor
                  ? `Approved by ${order.supervisorActor}. Ready for SQLite WAL commit.`
                  : 'Deterministic SQLite WAL policy gates verified. Ready to commit.'}
              </p>
            </div>
          </div>
        ) : order.state === 'COMMITTED' ? (
          <div
            data-testid="hitl-state-banner"
            className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start gap-2.5"
          >
            <CheckCircle2 className="w-4 h-4 text-[#059669] mt-0.5 shrink-0" />
            <div>
              <div className="font-mono-tabular text-xs font-bold text-[#047857]">
                COMMITTED &amp; RECONCILED
              </div>
              <p className="text-xs text-emerald-900/80 mt-0.5 leading-relaxed">
                Double-entry ledger, FEFO stock &amp; Agent 5 buyer memory committed in SQLite WAL.
              </p>
            </div>
          </div>
        ) : (
          <div
            data-testid="hitl-state-banner"
            className="p-3 rounded-xl bg-slate-50 border border-slate-200 flex items-start gap-2.5"
          >
            <ShieldCheck className="w-4 h-4 text-slate-500 mt-0.5 shrink-0" />
            <div>
              <div className="font-mono-tabular text-xs font-bold text-slate-700">
                {order.state}
              </div>
              <p className="text-xs text-slate-500 mt-0.5 leading-relaxed">
                Draft workflow initialized in SQLite WAL.
              </p>
            </div>
          </div>
        )}

        {/* Agent 2 RiskSentinel Signals */}
        <div className="space-y-2">
          <div className="text-[11px] font-semibold text-slate-500">
            Agent 2 RiskSentinel Signals
          </div>
          {order.riskAlerts.length === 0 ? (
            <div className="p-2.5 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-500">
              No elevated risk alerts on active workflow.
            </div>
          ) : (
            <div className="space-y-2">
              <div className="flex flex-wrap gap-1.5">
                {order.riskAlerts.map((alert) => {
                  const toneClass =
                    alert.severity === 'rose'
                      ? 'bg-rose-50 border-rose-200 text-[#DC2626]'
                      : alert.severity === 'amber'
                        ? 'bg-amber-50 border-amber-200 text-[#D97706]'
                        : 'bg-cyan-50 border-cyan-200 text-[#0891B2]';
                  return (
                    <span
                      key={alert.id}
                      title={alert.detail}
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border font-mono-tabular text-[10.5px] font-semibold whitespace-nowrap ${toneClass}`}
                    >
                      <AlertTriangle className="w-3 h-3 shrink-0" />
                      {alert.label}
                    </span>
                  );
                })}
              </div>

              <div className="divide-y divide-slate-100 border border-slate-200 rounded-xl bg-slate-50/50">
                {order.riskAlerts.map((alert) => (
                  <div
                    key={`${alert.id}-detail`}
                    className="px-3 py-2 flex items-start justify-between gap-2 text-[11px]"
                  >
                    <span className="font-semibold text-slate-700 whitespace-nowrap">
                      {alert.label}
                    </span>
                    <span className="text-slate-500 text-right">{alert.detail}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Fail-Closed X-Supervisor-Token Gate */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between">
            <label
              htmlFor="supervisor-token-input"
              className="text-xs font-semibold text-[#0F172A] inline-flex items-center gap-1.5"
            >
              <KeyRound className="w-3.5 h-3.5 text-slate-500" />
              <span className="font-mono-tabular">X-Supervisor-Token</span>
            </label>
            <span className="text-[10px] font-mono-tabular text-slate-400">
              Backend HMAC Gate
            </span>
          </div>

          <div className="relative">
            <input
              id="supervisor-token-input"
              type={showToken ? 'text' : 'password'}
              value={supervisorToken}
              onChange={(e) => {
                onSupervisorTokenChange(e.target.value);
                if (hitlError) onClearHitlError();
              }}
              placeholder="Enter X-Supervisor-Token (e.g. SUP-DEMO-123)"
              autoComplete="off"
              className="w-full h-10 pl-3 pr-10 rounded-xl border border-slate-300 bg-white font-mono-tabular text-xs text-[#0F172A] placeholder:text-slate-400 focus:outline-none focus:border-[#2563EB] focus:ring-2 focus:ring-blue-100"
            />
            <button
              type="button"
              onClick={() => {
                triggerHaptic('tap');
                setShowToken((v) => !v);
              }}
              aria-label={showToken ? 'Mask supervisor token' : 'Reveal supervisor token'}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 w-8 h-8 inline-flex items-center justify-center text-slate-400 hover:text-slate-700 cursor-pointer"
            >
              {showToken ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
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
      <div className="pt-3 border-t border-slate-200 grid grid-cols-2 gap-2">
        <button
          type="button"
          onClick={() => void onApproveHitl(order, supervisorToken)}
          disabled={busyAction || order.state !== 'AWAITING_HITL_APPROVAL'}
          className="min-h-[42px] px-3 py-2 rounded-xl bg-[#059669] hover:bg-emerald-700 disabled:bg-slate-200 disabled:text-slate-500 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap cursor-pointer touch-manipulation disabled:cursor-not-allowed"
        >
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>Approve Override</span>
        </button>

        <button
          type="button"
          onClick={() => void onRejectHitl(order, supervisorToken)}
          disabled={busyAction || order.state !== 'AWAITING_HITL_APPROVAL'}
          className="min-h-[42px] px-3 py-2 rounded-xl bg-white hover:bg-rose-50 border border-rose-300 text-[#DC2626] disabled:border-slate-200 disabled:text-slate-400 disabled:hover:bg-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap cursor-pointer touch-manipulation disabled:cursor-not-allowed"
        >
          <XCircle className="w-4 h-4 shrink-0" />
          <span>Reject</span>
        </button>
      </div>
    </section>
  );
}
