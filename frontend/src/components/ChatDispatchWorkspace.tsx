import { useEffect, useRef, useState } from 'react';
import {
  AudioLines,
  Camera,
  GitCompareArrows,
  Loader2,
  MessageSquareText,
  Mic,
  ShieldAlert,
  Sparkles,
  Trash2,
} from 'lucide-react';
import {
  BackendRecoveryPlan,
  DemoPresetId,
  DispatchOrder,
  LanguageCode,
  SnrProfile,
  VaniOpsState,
} from '../engine/types';
import { triggerHaptic } from '../utils/haptics';
import { MultimodalComposer } from './MultimodalComposer';
import { UnifiedOrderBentoCard } from './UnifiedOrderBentoCard';

export interface WorkspaceChatMessage {
  id: string;
  role: 'user' | 'model';
  source: 'chat' | 'voice';
  text: string;
  timestamp: string;
  model?: string;
}

interface ChatDispatchWorkspaceProps {
  state: VaniOpsState;
  order: DispatchOrder;
  isNewDispatch: boolean;
  language: LanguageCode;
  snrProfile: SnrProfile;
  supervisorToken: string;
  chatMessages: WorkspaceChatMessage[];
  chatError: string | null;
  isAskingCopilot: boolean;
  statusBanner: { tone: 'emerald' | 'amber' | 'rose' | 'cyan'; text: string } | null;
  onDismissBanner: () => void;
  onClearChat: () => void;
  onSupervisorTokenChange: (token: string) => void;
  onTriggerPreset: (preset: DemoPresetId) => Promise<void>;
  onSubmitIntent: (text: string) => Promise<void>;
  onSubmitParchi: (imageBase64: string, mimeType: string, filename: string) => Promise<void>;
  onAskCopilot: (text: string) => Promise<void>;
  onVoiceTranscript: (speaker: 'user' | 'model', text: string) => void;
  onSyncBackend: () => Promise<void>;
  onApplyRecoveryPlan: (orderId: string, plan: BackendRecoveryPlan) => Promise<void>;
  onApproveHitl: (order: DispatchOrder, token: string) => Promise<string | undefined>;
  onRejectHitl: (order: DispatchOrder, token: string) => Promise<string | undefined>;
  onResetHitlTtl: (orderId: string) => Promise<void>;
  onCommitOrder: (order: DispatchOrder) => Promise<string | undefined>;
  onReverseOrder: (order: DispatchOrder) => Promise<string | undefined>;
  onResolvePartyTie: (order: DispatchOrder, partyId: string) => Promise<void>;
}

function renderInlineBold(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-[#0F172A]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={idx}
          className="font-mono-tabular text-[11px] px-1 py-0.5 rounded bg-slate-100 text-[#2563EB]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function renderFormattedReply(text: string) {
  const lines = text.split('\n');
  return (
    <div className="space-y-1.5">
      {lines.map((rawLine, idx) => {
        const line = rawLine.trim();
        if (!line) return null;
        if (/^---+$/.test(line)) {
          return <hr key={idx} className="border-slate-200 my-1.5" />;
        }
        const headingMatch = line.match(/^#{1,4}\s+(.*)$/);
        if (headingMatch) {
          return (
            <p key={idx} className="text-[12.5px] font-bold text-[#0F172A] pt-1 tracking-tight">
              {renderInlineBold(headingMatch[1])}
            </p>
          );
        }
        const bulletMatch = line.match(/^[-*•]\s+(.*)$/);
        if (bulletMatch) {
          return (
            <div key={idx} className="flex items-start gap-1.5 pl-1">
              <span className="text-[#2563EB] font-bold mt-0.5 leading-none">•</span>
              <span className="flex-1">{renderInlineBold(bulletMatch[1])}</span>
            </div>
          );
        }
        return <p key={idx}>{renderInlineBold(line)}</p>;
      })}
    </div>
  );
}

export function ChatDispatchWorkspace({
  state,
  order,
  isNewDispatch,
  language,
  snrProfile,
  supervisorToken,
  chatMessages,
  chatError,
  isAskingCopilot,
  statusBanner,
  onDismissBanner,
  onClearChat,
  onSupervisorTokenChange,
  onTriggerPreset,
  onSubmitIntent,
  onSubmitParchi,
  onAskCopilot,
  onVoiceTranscript,
  onSyncBackend,
  onApplyRecoveryPlan,
  onApproveHitl,
  onRejectHitl,
  onResetHitlTtl,
  onCommitOrder,
  onReverseOrder,
  onResolvePartyTie,
}: ChatDispatchWorkspaceProps) {
  const [busyAction, setBusyAction] = useState(false);
  const [hitlError, setHitlError] = useState<string | null>(null);
  const [dagError, setDagError] = useState<string | null>(null);
  const streamEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setHitlError(null);
    setDagError(null);
  }, [order.id]);

  useEffect(() => {
    if (chatMessages.length > 0 || isAskingCopilot) {
      streamEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [chatMessages, isAskingCopilot]);

  const runWrapped = async <T,>(fn: () => Promise<T>): Promise<T> => {
    setBusyAction(true);
    try {
      return await fn();
    } finally {
      setBusyAction(false);
    }
  };

  const handleSubmitIntentWrapped = (text: string) =>
    runWrapped(async () => {
      setHitlError(null);
      setDagError(null);
      await onSubmitIntent(text);
    });

  const handleSubmitParchiWrapped = (imageBase64: string, mimeType: string, filename: string) =>
    runWrapped(async () => {
      setHitlError(null);
      setDagError(null);
      await onSubmitParchi(imageBase64, mimeType, filename);
    });

  const handleApplyPlanWrapped = (orderId: string, plan: BackendRecoveryPlan) =>
    runWrapped(async () => {
      setHitlError(null);
      setDagError(null);
      await onApplyRecoveryPlan(orderId, plan);
    });

  const handleResolveTieWrapped = (targetOrder: DispatchOrder, partyId: string) =>
    runWrapped(async () => {
      setHitlError(null);
      setDagError(null);
      await onResolvePartyTie(targetOrder, partyId);
    });

  const handleCommitWrapped = (targetOrder: DispatchOrder) =>
    runWrapped(async () => {
      const err = await onCommitOrder(targetOrder);
      if (err) {
        triggerHaptic('error');
        setDagError(err);
      } else {
        triggerHaptic('success');
        setDagError(null);
        setHitlError(null);
      }
      return err;
    });

  const handleReverseWrapped = (targetOrder: DispatchOrder) =>
    runWrapped(async () => {
      const err = await onReverseOrder(targetOrder);
      if (err) {
        triggerHaptic('error');
        setDagError(err);
      } else {
        triggerHaptic('warning');
        setDagError(null);
        setHitlError(null);
      }
      return err;
    });

  const handleApproveWrapped = (targetOrder: DispatchOrder, token: string) =>
    runWrapped(async () => {
      const err = await onApproveHitl(targetOrder, token);
      if (err) {
        triggerHaptic('error');
        setHitlError(err);
      } else {
        triggerHaptic('success');
        setHitlError(null);
        setDagError(null);
      }
    });

  const handleRejectWrapped = (targetOrder: DispatchOrder, token: string) =>
    runWrapped(async () => {
      const err = await onRejectHitl(targetOrder, token);
      if (err) {
        triggerHaptic('error');
        setHitlError(err);
      } else {
        triggerHaptic('warning');
        setHitlError(null);
        setDagError(null);
      }
    });

  const handleResetTtlWrapped = (orderId: string) =>
    runWrapped(async () => {
      setHitlError(null);
      await onResetHitlTtl(orderId);
    });

  const showActiveOrderTurn = !isNewDispatch && order.id !== 'WF-STANDBY';
  const bannerToneClass =
    statusBanner?.tone === 'emerald'
      ? 'bg-emerald-50 border-emerald-200 text-[#047857]'
      : statusBanner?.tone === 'amber'
        ? 'bg-amber-50 border-amber-200 text-[#B45309]'
        : statusBanner?.tone === 'rose'
          ? 'bg-rose-50 border-rose-200 text-[#DC2626]'
          : 'bg-sky-50 border-sky-200 text-[#0369A1]';

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-[#F8FAFC] overflow-hidden">
      {/* Scrollable AI Conversation Stream */}
      <div
        data-testid="chat-stream-scroll"
        className="flex-1 min-h-0 overflow-y-auto overscroll-y-contain touch-pan-y smooth-scroll-region px-3 sm:px-6 py-4"
      >
        <div className="max-w-5xl mx-auto w-full space-y-5 pb-2">
          {/* Compact Top Status Banner */}
          {statusBanner && (
            <div
              role="status"
              className={`px-3.5 py-2 rounded-xl border text-xs font-medium flex items-center justify-between gap-3 ${bannerToneClass}`}
            >
              <span>{statusBanner.text}</span>
              <button
                type="button"
                onClick={onDismissBanner}
                className="text-[11px] font-semibold underline opacity-80 hover:opacity-100 cursor-pointer shrink-0"
              >
                Dismiss
              </button>
            </div>
          )}

          {/* New Dispatch Welcome Screen OR Active Order Turn */}
          {!showActiveOrderTurn ? (
            <div className="bg-white border border-slate-200/90 rounded-3xl shadow-xs p-5 sm:p-6 space-y-4">
              <div className="flex items-start gap-3">
                <div className="w-10 h-10 rounded-2xl bg-gradient-to-br from-[#2563EB] to-[#4F46E5] text-white flex items-center justify-center shrink-0 shadow-xs">
                  <Sparkles className="w-5 h-5" />
                </div>
                <div>
                  <h1 className="text-base sm:text-lg font-bold text-[#0F172A] tracking-tight">
                    VaniOps AI Copilot
                  </h1>
                  <p className="text-xs sm:text-[13px] text-slate-600 mt-1 leading-relaxed">
                    Speak an order in Hindi, Hinglish, or English, snap a handwritten parchi photo,
                    or ask any live stock and buyer credit question below.
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() =>
                    void handleSubmitIntentWrapped(
                      'Patel Supermart ko 3 peti Tata Salt 2kg bhej do'
                    )
                  }
                  className="text-left p-3.5 rounded-2xl border border-slate-200 bg-slate-50/70 hover:bg-blue-50/60 hover:border-blue-300 transition-colors cursor-pointer"
                >
                  <div className="flex items-center gap-1.5 text-xs font-bold text-[#0F172A]">
                    <Mic className="w-3.5 h-3.5 text-[#2563EB]" />
                    <span>Try a Simple Order</span>
                  </div>
                  <p className="text-[11.5px] text-slate-600 mt-1">
                    “Patel Supermart ko 3 peti Tata Salt 2kg bhej do”
                  </p>
                </button>

                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() => void onTriggerPreset('HERO_CREDIT_BREACH')}
                  className="text-left p-3.5 rounded-2xl border border-slate-200 bg-slate-50/70 hover:bg-amber-50/70 hover:border-amber-300 transition-colors cursor-pointer"
                >
                  <div className="flex items-center gap-1.5 text-xs font-bold text-[#0F172A]">
                    <ShieldAlert className="w-3.5 h-3.5 text-[#D97706]" />
                    <span>Demo: Credit Limit &amp; Auto-Fix</span>
                  </div>
                  <p className="text-[11.5px] text-slate-600 mt-1">
                    See GST invoice, credit meter, 1-click Auto-Fix &amp; Manager PIN gate
                  </p>
                </button>

                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() => void onTriggerPreset('SHARMA_SHARDA_TIE')}
                  className="text-left p-3.5 rounded-2xl border border-slate-200 bg-slate-50/70 hover:bg-orange-50/70 hover:border-orange-300 transition-colors cursor-pointer"
                >
                  <div className="flex items-center gap-1.5 text-xs font-bold text-[#0F172A]">
                    <GitCompareArrows className="w-3.5 h-3.5 text-orange-600" />
                    <span>Demo: Similar Buyer Names</span>
                  </div>
                  <p className="text-[11.5px] text-slate-600 mt-1">
                    Pick between Sharma &amp; Sharda Stores before running credit checks
                  </p>
                </button>

                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() =>
                    void onAskCopilot('Sharma General Store ka current credit headroom kitna hai?')
                  }
                  className="text-left p-3.5 rounded-2xl border border-slate-200 bg-slate-50/70 hover:bg-indigo-50/60 hover:border-indigo-300 transition-colors cursor-pointer"
                >
                  <div className="flex items-center gap-1.5 text-xs font-bold text-[#0F172A]">
                    <MessageSquareText className="w-3.5 h-3.5 text-[#4F46E5]" />
                    <span>Ask Live Stock or Credit</span>
                  </div>
                  <p className="text-[11.5px] text-slate-600 mt-1">
                    “Sharma General Store ka current credit headroom kitna hai?”
                  </p>
                </button>
              </div>
            </div>
          ) : (
            /* Active Workflow Conversational Turn */
            <div className="space-y-4">
              {/* User Voice / Parchi / Text Bubble (Right Aligned) */}
              <div className="flex flex-col items-end gap-1">
                <div className="max-w-2xl rounded-2xl rounded-tr-sm bg-[#2563EB] text-white px-4 py-2.5 shadow-sm inline-flex items-center gap-2.5">
                  <p className="text-[13.5px] font-medium leading-relaxed">
                    {order.transcript[language]}
                  </p>
                  {order.sourceChannel === 'SNAP_PARCHI' ? (
                    <Camera className="w-4 h-4 text-blue-100 shrink-0" />
                  ) : (
                    <AudioLines className="w-4 h-4 text-blue-100 shrink-0" />
                  )}
                </div>
                <span className="text-[11px] font-medium text-slate-500 px-1">
                  {language === 'HI'
                    ? 'Hindi'
                    : language === 'EN'
                      ? 'English'
                      : 'Hinglish'}{' '}
                  ·{' '}
                  {order.sourceChannel === 'SNAP_PARCHI'
                    ? 'Photo Parchi'
                    : order.sourceChannel === 'VOICE'
                      ? 'Voice'
                      : 'Order'}
                </span>
              </div>

              {/* Unified 2026 Bento AI Artifact Card */}
              <UnifiedOrderBentoCard
                order={order}
                supervisorToken={supervisorToken}
                busyAction={busyAction}
                dagError={dagError}
                hitlError={hitlError}
                onSupervisorTokenChange={onSupervisorTokenChange}
                onClearDagError={() => setDagError(null)}
                onClearHitlError={() => setHitlError(null)}
                onApplyRecoveryPlan={handleApplyPlanWrapped}
                onApproveHitl={handleApproveWrapped}
                onRejectHitl={handleRejectWrapped}
                onResetHitlTtl={handleResetTtlWrapped}
                onCommitOrder={handleCommitWrapped}
                onReverseOrder={handleReverseWrapped}
                onResolvePartyTie={handleResolveTieWrapped}
              />
            </div>
          )}

          {/* Grounded Copilot Q&A & Live Voice Transcript Thread */}
          {(chatMessages.length > 0 || isAskingCopilot || chatError) && (
            <div className="pt-2 border-t border-slate-200/80 space-y-3">
              <div className="flex items-center justify-between px-1">
                <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                  Copilot &amp; Live Voice Conversation
                </span>
                {chatMessages.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      triggerHaptic('tap');
                      onClearChat();
                    }}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 hover:text-[#DC2626] cursor-pointer"
                  >
                    <Trash2 className="w-3 h-3" />
                    <span>Clear thread</span>
                  </button>
                )}
              </div>

              {chatMessages.map((msg) => {
                const isUser = msg.role === 'user';
                return (
                  <div
                    key={msg.id}
                    className={`flex ${isUser ? 'justify-end' : 'items-start gap-2.5'}`}
                  >
                    {!isUser && (
                      <div className="hidden sm:flex w-7 h-7 rounded-lg bg-indigo-50 border border-indigo-200 text-[#4F46E5] items-center justify-center shrink-0 mt-0.5">
                        <Sparkles className="w-3.5 h-3.5" />
                      </div>
                    )}
                    <div
                      className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-[13px] leading-relaxed ${
                        isUser
                          ? 'bg-slate-900 text-white rounded-tr-sm'
                          : 'bg-white border border-slate-200 text-[#0F172A] rounded-tl-sm shadow-2xs'
                      }`}
                    >
                      <div
                        className={`flex items-center justify-between gap-3 text-[10px] font-mono-tabular mb-1 ${
                          isUser ? 'text-slate-300' : 'text-slate-400'
                        }`}
                      >
                        <span>
                          {isUser
                            ? msg.source === 'voice'
                              ? 'You (Voice)'
                              : 'You'
                            : msg.source === 'voice'
                              ? 'Gemini 2.5 Live Audio'
                              : msg.model || 'VaniOps Copilot'}
                        </span>
                        <span>{msg.timestamp}</span>
                      </div>
                      {isUser ? <p>{msg.text}</p> : renderFormattedReply(msg.text)}
                    </div>
                  </div>
                );
              })}

              {isAskingCopilot && (
                <div className="flex items-start gap-2.5">
                  <div className="hidden sm:flex w-7 h-7 rounded-lg bg-indigo-50 border border-indigo-200 text-[#4F46E5] items-center justify-center shrink-0">
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  </div>
                  <div className="px-4 py-2.5 rounded-2xl rounded-tl-sm bg-white border border-slate-200 text-xs text-slate-500">
                    Querying SQLite WAL ledger &amp; Gemini 2.5 Copilot…
                  </div>
                </div>
              )}

              {chatError && (
                <div
                  role="alert"
                  className="px-3.5 py-2.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-[#DC2626] font-medium"
                >
                  {chatError}
                </div>
              )}

              <div ref={streamEndRef} />
            </div>
          )}
        </div>
      </div>

      {/* Sticky Bottom Floating Multimodal Composer (Never Overlaps Stream Above) */}
      <div className="shrink-0 px-3 sm:px-6 pb-3 sm:pb-4 pt-2 bg-gradient-to-t from-[#F8FAFC] via-[#F8FAFC] to-transparent">
        <div className="max-w-5xl mx-auto w-full">
          <MultimodalComposer
            state={state}
            activeOrder={order}
            language={language}
            snrProfile={snrProfile}
            busyAction={busyAction || isAskingCopilot}
            onSubmitIntent={handleSubmitIntentWrapped}
            onSubmitParchi={handleSubmitParchiWrapped}
            onAskCopilot={onAskCopilot}
            onVoiceTranscript={onVoiceTranscript}
            onSyncBackend={onSyncBackend}
          />
        </div>
      </div>
    </div>
  );
}
