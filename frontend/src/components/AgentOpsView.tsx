import { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  CheckCheck,
  CheckCircle2,
  Eye,
  EyeOff,
  Lock,
  Send,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { fetchWorkflowSummary } from '../api/vaniopsApi';
import {
  AuditEvent,
  CommsChannel,
  DispatchOrder,
  LanguageCode,
  PartyMemoryProfile,
  VendorPO,
} from '../engine/types';
import { formatINRCompact, shortHash } from '../utils/formatters';
import { triggerHaptic } from '../utils/haptics';

interface AgentOpsViewProps {
  activeOrder: DispatchOrder;
  orders: DispatchOrder[];
  auditEvents: AuditEvent[];
  vendorPOs: VendorPO[];
  partyMemories: PartyMemoryProfile[];
  commsChannel: CommsChannel;
  language: LanguageCode;
  supervisorToken: string;
  onSupervisorTokenChange: (tok: string) => void;
  onSelectActiveOrder: (orderId: string) => void;
  onSelectCommsChannel: (channel: CommsChannel) => void;
  onSelectLanguage: (lang: LanguageCode) => void;
  onApproveVendorPO: (poId: string, token: string) => Promise<string | undefined>;
  onVoidVendorPO: (poId: string, token: string) => Promise<string | undefined>;
  onSendCommsTest: (workflowId: string) => Promise<string | undefined>;
}

const CHANNELS: { id: CommsChannel; label: string }[] = [
  { id: 'WHATSAPP', label: 'WhatsApp' },
  { id: 'SMS', label: 'SMS' },
  { id: 'OWNER_DIGEST', label: 'Owner Digest' },
];

const LANGS: LanguageCode[] = ['HI', 'HINGLISH', 'EN'];

const AVATAR_TONES = [
  'bg-blue-100 text-[#1D4ED8]',
  'bg-emerald-100 text-[#047857]',
  'bg-purple-100 text-[#6D28D9]',
];

function getInitials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return 'VP';
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return `${words[0][0]}${words[1][0]}`.toUpperCase();
}

export function AgentOpsView({
  activeOrder,
  orders,
  auditEvents,
  vendorPOs,
  partyMemories,
  commsChannel,
  language,
  supervisorToken,
  onSupervisorTokenChange,
  onSelectActiveOrder,
  onSelectCommsChannel,
  onSelectLanguage,
  onApproveVendorPO,
  onVoidVendorPO,
  onSendCommsTest,
}: AgentOpsViewProps) {
  const [poError, setPoError] = useState<string | null>(null);
  const [tokenVerified, setTokenVerified] = useState(false);
  const [showToken, setShowToken] = useState(false);
  const [commsMessage, setCommsMessage] = useState<string | null>(null);
  const [commsError, setCommsError] = useState<string | null>(null);
  const [busyPoId, setBusyPoId] = useState<string | null>(null);

  const isCommsEligible =
    activeOrder.id !== 'WF-STANDBY' &&
    (activeOrder.state === 'COMMITTED' || activeOrder.state === 'REVERSED');

  useEffect(() => {
    let cancelled = false;
    if (!isCommsEligible) {
      setCommsMessage(null);
      setCommsError(null);
      return;
    }
    void fetchWorkflowSummary(activeOrder.id, language, commsChannel)
      .then((res) => {
        if (!cancelled) {
          setCommsMessage(res.formatted_message);
          setCommsError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setCommsMessage(null);
          setCommsError(err instanceof Error ? err.message : 'Unable to fetch summary');
        }
      });
    return () => {
      cancelled = true;
    };
  }, [activeOrder.id, activeOrder.state, isCommsEligible, language, commsChannel]);

  const kpis = useMemo(() => {
    const totalPoValue = vendorPOs.reduce((sum, po) => sum + po.totalAmount, 0);
    const pendingPoCount = vendorPOs.filter((po) => po.status === 'AWAITING_HITL_APPROVAL').length;
    const warmMemories = partyMemories.filter((m) => m.memoryHit);
    const avgRecall =
      warmMemories.length > 0
        ? Math.round(
            warmMemories.reduce((sum, m) => sum + m.lastRecallConfidence, 0) / warmMemories.length
          )
        : 0;
    const commsDispatchedCount = auditEvents.filter((ev) =>
      ev.eventType.toUpperCase().includes('COMMS_DISPATCHED')
    ).length;

    return {
      totalPoValue,
      pendingPoCount,
      avgRecall,
      commsDispatchedCount,
    };
  }, [vendorPOs, partyMemories, auditEvents]);

  const sampleEligibleOrders = useMemo(
    () =>
      orders
        .filter((o) => o.state === 'COMMITTED' || o.state === 'REVERSED')
        .slice(0, 3),
    [orders]
  );

  const handleReleasePo = async (poId: string) => {
    setBusyPoId(poId);
    try {
      const err = await onApproveVendorPO(poId, supervisorToken);
      setPoError(err ?? null);
      if (!err) setTokenVerified(true);
    } finally {
      setBusyPoId(null);
    }
  };

  const handleVoidPo = async (poId: string) => {
    setBusyPoId(poId);
    try {
      const err = await onVoidVendorPO(poId, supervisorToken);
      setPoError(err ?? null);
      if (!err) setTokenVerified(true);
    } finally {
      setBusyPoId(null);
    }
  };

  const handleDispatchComms = async () => {
    const err = await onSendCommsTest(activeOrder.id);
    setCommsError(err ?? null);
  };

  return (
    <div data-testid="agent-ops-view" className="space-y-4 max-w-[1440px] mx-auto">
      {/* TOP KPI & INLINE SUPERVISOR TOKEN BAR */}
      <section
        aria-label="Agent Ops Summary Strip"
        className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3.5"
      >
        {/* KPI 1: Agent 3 Auto-POs */}
        <div className="bg-white border border-slate-200 rounded-2xl px-4 py-3.5 shadow-2xs flex flex-col justify-between gap-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-slate-600">Agent 3 Auto-POs</span>
            <div className="flex items-center gap-1" aria-hidden="true">
              <span className="w-2.5 h-2.5 rounded-full bg-[#D97706]" />
              <span className="w-2.5 h-2.5 rounded-full bg-[#059669]" />
            </div>
          </div>
          <div className="font-mono-tabular text-[15px] font-bold text-[#0F172A]">
            {vendorPOs.length} {vendorPOs.length === 1 ? 'Draft' : 'Drafts'} ·{' '}
            {formatINRCompact(kpis.totalPoValue)}
          </div>
        </div>

        {/* KPI 2: Comms Dispatched */}
        <div className="bg-white border border-slate-200 rounded-2xl px-4 py-3.5 shadow-2xs flex flex-col justify-between gap-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-slate-600">Comms Dispatched</span>
            <span
              className={`px-2 py-0.5 rounded-full text-[10.5px] font-semibold border ${
                isCommsEligible
                  ? 'bg-emerald-50 border-emerald-200 text-[#059669]'
                  : 'bg-slate-100 border-slate-200 text-slate-600'
              }`}
            >
              {isCommsEligible
                ? 'Ready'
                : `${kpis.commsDispatchedCount} Logged`}
            </span>
          </div>
          <div className="text-xs font-medium text-slate-500">
            WhatsApp / SMS / Shift Digest
          </div>
        </div>

        {/* KPI 3: Agent 5 Memory Recall */}
        <div className="bg-white border border-slate-200 rounded-2xl px-4 py-3.5 shadow-2xs flex flex-col justify-between gap-1.5">
          <span className="text-xs font-semibold text-slate-600">Agent 5 Memory Recall</span>
          <div className="inline-flex items-center rounded-lg overflow-hidden border border-indigo-200 w-fit">
            <span className="px-2 py-0.5 bg-[#059669] text-white font-mono-tabular text-[11px] font-bold">
              {kpis.avgRecall}%
            </span>
            <span className="px-2.5 py-0.5 bg-indigo-50 text-[#4338CA] text-[11px] font-semibold whitespace-nowrap">
              Commit-Only SQLite Recall
            </span>
          </div>
        </div>

        {/* KPI 4: Inline X-Supervisor-Token Gate */}
        <div className="bg-white border border-slate-200 rounded-2xl px-4 py-3 shadow-2xs flex items-center">
          <div className="w-full flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border border-slate-200 bg-slate-50/70 focus-within:bg-white focus-within:border-[#2563EB] focus-within:ring-2 focus-within:ring-blue-100 transition-all">
            <Lock className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            <input
              type={showToken ? 'text' : 'password'}
              value={supervisorToken}
              onChange={(e) => {
                onSupervisorTokenChange(e.target.value);
                setTokenVerified(false);
                if (poError) setPoError(null);
              }}
              aria-label="Supervisor token for PO release or void"
              placeholder="X-Supervisor-Token"
              autoComplete="off"
              className="flex-1 min-w-0 bg-transparent font-mono-tabular text-xs text-[#0F172A] placeholder:text-slate-400 focus:outline-none"
            />
            <button
              type="button"
              onClick={() => {
                triggerHaptic('tap');
                setShowToken((v) => !v);
              }}
              aria-label={showToken ? 'Hide supervisor token' : 'Show supervisor token'}
              className="text-slate-400 hover:text-slate-700 p-0.5 cursor-pointer shrink-0"
            >
              {showToken ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
            </button>
            {!supervisorToken.trim() && (
              <button
                type="button"
                onClick={() => {
                  triggerHaptic('tap');
                  onSupervisorTokenChange('SUP-DEMO-123');
                  setTokenVerified(false);
                  if (poError) setPoError(null);
                }}
                className="px-2 py-0.5 rounded-md bg-white hover:bg-blue-50 border border-slate-200 hover:border-blue-300 text-[10px] font-bold text-slate-700 hover:text-[#2563EB] whitespace-nowrap cursor-pointer shrink-0 transition-colors"
              >
                Fill PIN
              </button>
            )}
            <span
              className={`px-2 py-0.5 rounded-md text-[10px] font-bold whitespace-nowrap shrink-0 ${
                tokenVerified
                  ? 'bg-emerald-100 text-[#047857]'
                  : supervisorToken.trim().length > 0
                    ? 'bg-sky-100 text-[#0369A1]'
                    : 'bg-slate-200/80 text-slate-600'
              }`}
            >
              {tokenVerified ? 'Verified' : supervisorToken.trim().length > 0 ? 'Ready' : 'HMAC'}
            </span>
          </div>
        </div>
      </section>

      {/* ASYMMETRIC SPLIT WORKSPACE */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* LEFT COLUMN (8 Cols): Agent 3 Auto-Replenishment POs + Agent 5 Party Operational Memory */}
        <div className="xl:col-span-8 space-y-4 min-w-0">
          {/* Card A: Agent 3 Auto-Replenishment POs */}
          <section
            aria-label="Agent 3 Draft Vendor Purchase Orders"
            className="bg-white border border-slate-200 rounded-2xl shadow-2xs p-5 space-y-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <h2 className="text-[15px] font-bold text-[#0F172A] tracking-tight">
                  Agent 3 Auto-Replenishment POs
                </h2>
                <span className="font-mono-tabular text-[11px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-semibold">
                  {vendorPOs.length} {vendorPOs.length === 1 ? 'PO' : 'POs'}
                </span>
              </div>
              {kpis.pendingPoCount > 0 && (
                <span className="text-[11px] font-semibold text-[#B45309] bg-amber-50 border border-amber-200 px-2.5 py-0.5 rounded-full">
                  {kpis.pendingPoCount} awaiting supervisor token
                </span>
              )}
            </div>

            {poError && (
              <div
                role="alert"
                className="px-3.5 py-2.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-[#DC2626] flex items-center gap-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{poError}</span>
              </div>
            )}

            {vendorPOs.length === 0 ? (
              <div className="px-5 py-8 rounded-xl border border-dashed border-slate-200 bg-slate-50/70 text-center text-xs text-slate-500">
                No vendor replenishment POs generated yet. Commit an order that crosses an SKU
                reorder threshold to trigger Agent 3.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                {vendorPOs.map((po) => {
                  const isVoided =
                    po.status === 'VOIDED_BY_REVERSAL' || po.status === 'REJECTED';
                  const isApproved = po.status === 'APPROVED';
                  const isAwaiting = po.status === 'AWAITING_HITL_APPROVAL';
                  const isBusy = busyPoId === po.id;
                  return (
                    <article
                      key={po.id}
                      className={`p-4 rounded-2xl border transition-colors flex flex-col justify-between gap-3 ${
                        isVoided
                          ? 'bg-rose-50/30 border-rose-200/80'
                          : 'bg-slate-50/40 border-slate-200 hover:border-slate-300'
                      }`}
                    >
                      <div className="space-y-2">
                        <div className="flex items-center gap-2 text-xs">
                          <span className="text-slate-500 w-12 shrink-0">Vendor</span>
                          <span className="px-2.5 py-0.5 rounded-full bg-blue-50 border border-blue-100 text-[#1D4ED8] font-semibold truncate">
                            {po.vendorName}
                          </span>
                        </div>

                        <div className="flex items-center gap-2 text-xs">
                          <span className="text-slate-500 w-12 shrink-0">PO ID</span>
                          <span
                            className="font-mono-tabular font-bold text-[#0F172A] truncate"
                            title={`Triggered by ${po.triggeredByOrderId} · SHA256 ${shortHash(po.sha256)}`}
                          >
                            {po.id}
                          </span>
                        </div>

                        <div className="flex items-center gap-2 text-xs">
                          <span className="text-slate-500 w-12 shrink-0">SKU</span>
                          <span className="px-2.5 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-slate-700 font-medium truncate">
                            {po.skuName} · {po.packs.toLocaleString('en-IN')} Units / {po.cases}{' '}
                            Cases
                          </span>
                        </div>

                        <div className="text-[10.5px] font-mono-tabular text-slate-400">
                          Order {po.triggeredByOrderId} · SHA256 {shortHash(po.sha256)}
                        </div>
                      </div>

                      <div className="pt-2 border-t border-slate-200/80 space-y-2.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono-tabular text-xl font-bold text-[#0F172A]">
                            {formatINRCompact(po.totalAmount)}
                          </span>
                          <span
                            className={`px-2.5 py-1 rounded-full border font-mono-tabular text-[10px] font-bold whitespace-nowrap ${
                              isVoided
                                ? 'bg-rose-100/90 border-rose-200 text-[#9F1239]'
                                : isApproved
                                  ? 'bg-emerald-100 border-emerald-200 text-[#065F46]'
                                  : 'bg-amber-100/90 border-amber-200 text-[#92400E]'
                            }`}
                          >
                            {isAwaiting ? 'AWAITING APPROVAL' : po.status}
                          </span>
                        </div>

                        {isAwaiting && (
                          <div className="grid grid-cols-2 gap-2">
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleReleasePo(po.id)}
                              className="h-9 px-3 rounded-xl bg-[#059669] hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
                            >
                              <CheckCircle2 className="w-3.5 h-3.5" />
                              <span>Release PO</span>
                            </button>
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleVoidPo(po.id)}
                              className="h-9 px-3 rounded-xl bg-rose-50 hover:bg-rose-100 border border-rose-200 text-[#BE123C] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
                            >
                              <XCircle className="w-3.5 h-3.5" />
                              <span>Void</span>
                            </button>
                          </div>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          {/* Card B: Agent 5 Party Operational Memory */}
          <section
            aria-label="Agent 5 Party Operational Memory"
            className="bg-white border border-slate-200 rounded-2xl shadow-2xs p-5 space-y-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-[15px] font-bold text-[#0F172A] tracking-tight">
                Agent 5 Party Operational Memory
              </h2>
              <span className="font-mono-tabular text-[11px] font-semibold text-[#059669]">
                Commit-Only SQLite Recall ({partyMemories.length} Parties)
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {partyMemories.map((mem, idx) => {
                const avatarTone = AVATAR_TONES[idx % AVATAR_TONES.length];
                const paymentPill =
                  mem.paymentTerm === 'SPLIT'
                    ? 'bg-emerald-100 text-[#047857]'
                    : mem.paymentTerm === 'UPI_INSTANT'
                      ? 'bg-sky-100 text-[#0369A1]'
                      : 'bg-indigo-100 text-[#4338CA]';
                return (
                  <article
                    key={mem.partyId}
                    className="p-3.5 rounded-2xl border border-slate-200 bg-slate-50/50 space-y-2.5 flex flex-col justify-between"
                  >
                    <div className="space-y-2.5">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div
                          className={`w-9 h-9 rounded-full flex items-center justify-center font-bold text-xs shrink-0 ${avatarTone}`}
                        >
                          {getInitials(mem.partyName)}
                        </div>
                        <div className="min-w-0">
                          <div className="text-[10.5px] text-slate-400 font-medium">
                            Buyer {idx + 1} · {mem.currentTxCount} tx
                          </div>
                          <div className="text-xs font-bold text-[#0F172A] truncate">
                            {mem.partyName}
                          </div>
                        </div>
                      </div>

                      <div className="space-y-1.5 text-[11px]">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-slate-500">Recall</span>
                          <span
                            className={`px-2 py-0.5 rounded-full font-mono-tabular font-semibold ${
                              mem.memoryHit
                                ? 'bg-emerald-100 text-[#047857]'
                                : 'bg-slate-200/70 text-slate-600'
                            }`}
                          >
                            {mem.lastRecallConfidence}% Recall
                          </span>
                        </div>

                        <div className="flex items-center justify-between gap-2">
                          <span className="text-slate-500">Route</span>
                          <span className="px-2 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-slate-700 font-medium truncate">
                            {mem.preferredRoute}
                          </span>
                        </div>

                        <div className="flex items-center justify-between gap-2">
                          <span className="text-slate-500">Payment</span>
                          <span
                            className={`px-2 py-0.5 rounded-full font-mono-tabular font-bold ${paymentPill}`}
                          >
                            {mem.paymentTerm}
                          </span>
                        </div>
                      </div>
                    </div>

                    <div className="pt-2 border-t border-slate-200/70 flex flex-wrap gap-1">
                      {mem.unitMappings.slice(0, 3).map((sku) => (
                        <span
                          key={sku}
                          className="px-2 py-0.5 rounded-full bg-white border border-slate-200 font-mono-tabular text-[10px] font-medium text-slate-600"
                        >
                          {sku}
                        </span>
                      ))}
                    </div>
                  </article>
                );
              })}
            </div>
          </section>
        </div>

        {/* RIGHT COLUMN (4 Cols): Phone-Frame Multi-Channel Comms Preview */}
        <section
          aria-label="Multi-Channel Comms Preview"
          className="xl:col-span-4 bg-white border border-slate-200 rounded-2xl shadow-2xs p-5 flex flex-col justify-between gap-4"
        >
          <div className="space-y-3.5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[15px] font-bold text-[#0F172A] tracking-tight">
                Multi-Channel Comms Preview
              </h2>
              <span className="font-mono-tabular text-[10.5px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-semibold truncate">
                {activeOrder.id}
              </span>
            </div>

            {/* Underline Channel Tabs */}
            <div
              role="tablist"
              aria-label="Communication channel"
              className="grid grid-cols-3 border-b border-slate-200"
            >
              {CHANNELS.map((ch) => {
                const selected = commsChannel === ch.id;
                return (
                  <button
                    key={ch.id}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    onClick={() => onSelectCommsChannel(ch.id)}
                    className={`pb-2 text-xs font-semibold border-b-2 transition-colors cursor-pointer whitespace-nowrap ${
                      selected
                        ? 'border-[#059669] text-[#059669]'
                        : 'border-transparent text-slate-500 hover:text-[#0F172A]'
                    }`}
                  >
                    {ch.label}
                  </button>
                );
              })}
            </div>

            {/* Centered Compact Language Switcher */}
            <div className="flex justify-center">
              <div
                role="group"
                aria-label="Comms preview language"
                className="inline-flex p-1 rounded-xl bg-slate-100 border border-slate-200 gap-1"
              >
                {LANGS.map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    onClick={() => onSelectLanguage(lang)}
                    className={`px-3 py-1 rounded-lg text-[11px] font-semibold transition-colors whitespace-nowrap cursor-pointer ${
                      language === lang
                        ? 'bg-blue-100/90 text-[#1D4ED8] shadow-2xs'
                        : 'text-slate-600 hover:text-[#0F172A]'
                    }`}
                  >
                    {lang}
                  </button>
                ))}
              </div>
            </div>

            {/* Phone Bezel Receipt Frame */}
            <div className="rounded-[26px] border-[5px] border-slate-300/90 bg-[#E6F2EE] p-3.5 min-h-[260px] flex flex-col justify-between shadow-inner">
              <div className="flex items-center justify-between gap-2 pb-2 text-[10px] font-mono-tabular text-slate-500">
                <span>
                  {commsChannel} · {language}
                </span>
                <span
                  className={`font-bold ${
                    activeOrder.state === 'COMMITTED'
                      ? 'text-[#047857]'
                      : activeOrder.state === 'REVERSED'
                        ? 'text-[#DC2626]'
                        : 'text-slate-600'
                  }`}
                >
                  {activeOrder.state}
                </span>
              </div>

              <div className="bg-[#F2FAF6] border border-emerald-200/80 rounded-2xl p-3.5 text-[12px] leading-relaxed text-[#0F172A] shadow-2xs space-y-2">
                {commsMessage ? (
                  <>
                    <div className="flex items-center gap-1.5 font-bold text-[#047857]">
                      <ShieldCheck className="w-4 h-4 shrink-0" />
                      <span>
                        {activeOrder.state === 'REVERSED'
                          ? `Cancelled / Reversed: ${activeOrder.id}`
                          : `Order Confirmed: ${activeOrder.id}`}
                      </span>
                    </div>
                    <div className="whitespace-pre-wrap text-[12px] text-slate-800">
                      {commsMessage}
                    </div>
                    <div className="flex items-center justify-end gap-1 text-[10px] text-slate-400 font-mono-tabular pt-1">
                      <span>{activeOrder.updatedAt}</span>
                      <CheckCheck className="w-3.5 h-3.5 text-[#0284C7]" />
                    </div>
                  </>
                ) : (
                  <div className="space-y-2.5 text-slate-600">
                    <p className="text-xs leading-relaxed">
                      State Gate (<code className="font-mono-tabular font-semibold">F-03</code>):
                      Receipts are only rendered from FastAPI after{' '}
                      <code className="font-mono-tabular font-semibold">COMMITTED</code> or{' '}
                      <code className="font-mono-tabular font-semibold">REVERSED</code>. Active
                      order <code className="font-mono-tabular font-semibold">{activeOrder.id}</code>{' '}
                      is currently <code className="font-mono-tabular font-semibold">{activeOrder.state}</code>.
                    </p>
                    {sampleEligibleOrders.length > 0 && (
                      <div className="pt-1 border-t border-emerald-200/70 space-y-1">
                        <div className="text-[10.5px] font-semibold text-slate-500">
                          Preview a committed/reversed order:
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {sampleEligibleOrders.map((o) => (
                            <button
                              key={o.id}
                              type="button"
                              onClick={() => {
                                triggerHaptic('tap');
                                onSelectActiveOrder(o.id);
                              }}
                              className="px-2 py-1 rounded-lg bg-white border border-emerald-200 hover:border-[#059669] text-[10.5px] font-mono-tabular font-semibold text-[#047857] cursor-pointer"
                            >
                              {o.id} ({o.partyName})
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div className="h-1.5 w-16 rounded-full bg-slate-400/50 mx-auto mt-3" aria-hidden="true" />
            </div>

            {commsError && (
              <div
                role="alert"
                className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-[#DC2626]"
              >
                {commsError}
              </div>
            )}
          </div>

          <div className="space-y-1.5 pt-1">
            <button
              type="button"
              disabled={!isCommsEligible}
              onClick={() => void handleDispatchComms()}
              className="w-full h-10 px-4 rounded-xl bg-[#2563EB] hover:bg-blue-700 disabled:bg-slate-200 disabled:text-slate-500 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap cursor-pointer disabled:cursor-not-allowed shadow-2xs"
            >
              <Send className="w-3.5 h-3.5" />
              <span>Dispatch Preview to Audit Log</span>
            </button>
            <p className="text-center text-[11px] text-slate-500">
              Posts <code className="font-mono-tabular">COMMS_DISPATCHED</code> to SQLite{' '}
              <code className="font-mono-tabular">audit_events</code>
            </p>
          </div>
        </section>
      </div>
    </div>
  );
}
