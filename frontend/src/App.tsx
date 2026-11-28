import { useCallback, useEffect, useMemo, useState } from 'react';
import { BookOpenCheck, Bot, Layers, MessageSquareText } from 'lucide-react';
import {
  ApiRequestError,
  applyWorkflowResolution,
  commitWorkflow,
  decideHitlApproval,
  decideReorderPo,
  dispatchCommsAudit,
  EMPTY_PLACEHOLDER_ORDER,
  fetchBootstrapState,
  reopenExpiredHitl,
  reverseWorkflow,
  sendCopilotChat,
  submitParchiImage,
  submitTextIntent,
  triggerDemoPreset,
} from './api/vaniopsApi';
import { AgentOpsView } from './components/AgentOpsView';
import { ArchitectureGuideView } from './components/ArchitectureGuideView';
import {
  ChatDispatchWorkspace,
  WorkspaceChatMessage,
} from './components/ChatDispatchWorkspace';
import { ErpLedgerVaultView } from './components/ErpLedgerVaultView';
import { JuryQrModal } from './components/JuryQrModal';
import { OnboardingGuideModal } from './components/OnboardingGuideModal';
import { Sidebar } from './components/Sidebar';
import { UnitEconomicsBar } from './components/UnitEconomicsBar';
import {
  ActiveView,
  BackendRecoveryPlan,
  CommsChannel,
  DemoPresetId,
  DispatchOrder,
  LanguageCode,
  SnrProfile,
  VaniOpsState,
} from './engine/types';
import { triggerHaptic } from './utils/haptics';

function createInitialShellState(): VaniOpsState {
  return {
    activeView: 'dispatch',
    authMode: 'OFFLINE_DETERMINISTIC',
    language: 'HINGLISH',
    snrProfile: 'CLEAN',
    sampleRate: '16kHz',
    micActive: false,
    sessionId: 'VANI-WAL-SESSION',
    activePreset: null,
    activeOrderId: '',
    orders: [],
    ledger: [],
    parties: [],
    inventory: [],
    auditEvents: [],
    vendorPOs: [],
    partyMemories: [],
    commsChannel: 'WHATSAPP',
    telemetry: {
      ttfaMs: 0,
      toolLatencyMs: 0,
      costInr: 0,
      manualBaselineInr: 22.0,
      savingsPct: 0,
      eventCount: 0,
      walActive: false,
      liveModel: 'gemini-2.5-flash-native-audio-latest',
    },
  };
}

function nowTimeLabel(): string {
  return new Date().toLocaleTimeString('en-IN', { hour12: false, timeZone: 'Asia/Kolkata' }) + ' IST';
}

function pickBestInitialOrderId(orders: DispatchOrder[]): string {
  const actionableWithItems = orders.find(
    (o) =>
      o.items.length > 0 &&
      (o.state === 'AWAITING_HITL_APPROVAL' || o.state === 'AWAITING_VOICE_CONFIRM')
  );
  if (actionableWithItems) return actionableWithItems.id;
  const anyWithItems = orders.find((o) => o.items.length > 0);
  if (anyWithItems) return anyWithItems.id;
  return orders[0]?.id ?? '';
}

export default function App() {
  const [state, setState] = useState<VaniOpsState>(() => createInitialShellState());
  const [supervisorToken, setSupervisorToken] = useState('');
  const [guideOpen, setGuideOpen] = useState(false);
  const [juryQrOpen, setJuryQrOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [isNewDispatch, setIsNewDispatch] = useState(false);
  const [desktopSidebarCollapsed, setDesktopSidebarCollapsed] = useState<boolean>(() => {
    try {
      return window.sessionStorage.getItem('vaniops_desktop_sidebar_collapsed') === '1';
    } catch {
      return false;
    }
  });
  const [isResyncing, setIsResyncing] = useState(false);
  const [chatMessages, setChatMessages] = useState<WorkspaceChatMessage[]>([]);
  const [chatError, setChatError] = useState<string | null>(null);
  const [isAskingCopilot, setIsAskingCopilot] = useState(false);
  const [statusBanner, setStatusBanner] = useState<{
    tone: 'emerald' | 'amber' | 'rose' | 'cyan';
    text: string;
  } | null>(null);

  const syncFromBackend = useCallback(async (preferredOrderId?: string) => {
    const boot = await fetchBootstrapState();
    if (preferredOrderId) {
      setIsNewDispatch(false);
    }
    setState((prev) => {
      const nextActiveId =
        preferredOrderId && boot.orders.some((o) => o.id === preferredOrderId)
          ? preferredOrderId
          : prev.activeOrderId && boot.orders.some((o) => o.id === prev.activeOrderId)
            ? prev.activeOrderId
            : pickBestInitialOrderId(boot.orders);
      return {
        ...prev,
        authMode: boot.authMode,
        orders: boot.orders,
        ledger: boot.ledger,
        parties: boot.parties,
        inventory: boot.inventory,
        auditEvents: boot.auditEvents,
        vendorPOs: boot.vendorPOs,
        partyMemories: boot.partyMemories,
        telemetry: boot.telemetry,
        activeOrderId: nextActiveId,
      };
    });
  }, []);

  useEffect(() => {
    void syncFromBackend().catch((err) => {
      setStatusBanner({
        tone: 'rose',
        text: `Backend unreachable: ${err instanceof Error ? err.message : 'Start FastAPI on port 8000'}`,
      });
    });
  }, [syncFromBackend]);

  const handleToggleDesktopSidebar = () => {
    setDesktopSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        window.sessionStorage.setItem('vaniops_desktop_sidebar_collapsed', next ? '1' : '0');
      } catch {
        // Ignore storage restrictions
      }
      return next;
    });
  };

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'b') {
        const target = e.target as HTMLElement | null;
        if (
          target &&
          (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)
        ) {
          return;
        }
        e.preventDefault();
        handleToggleDesktopSidebar();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  // Client countdown mirrors server expires_at every 1s
  useEffect(() => {
    const timer = window.setInterval(() => {
      setState((prev) => {
        const hasTicking = prev.orders.some(
          (o) => o.state === 'AWAITING_HITL_APPROVAL' && !o.hitlExpired && o.hitlTtlSeconds > 0
        );
        if (!hasTicking) return prev;
        return {
          ...prev,
          orders: prev.orders.map((o) => {
            if (o.state !== 'AWAITING_HITL_APPROVAL' || o.hitlExpired) return o;
            const nextSecs = Math.max(0, o.hitlTtlSeconds - 1);
            return { ...o, hitlTtlSeconds: nextSecs, hitlExpired: nextSecs === 0 };
          }),
        };
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, []);

  const activeOrder = useMemo(() => {
    return (
      state.orders.find((o) => o.id === state.activeOrderId) ??
      state.orders[0] ??
      EMPTY_PLACEHOLDER_ORDER
    );
  }, [state.orders, state.activeOrderId]);

  const counts = useMemo(() => {
    let pending = 0;
    let committed = 0;
    let reversed = 0;
    for (const o of state.orders) {
      if (o.state === 'COMMITTED') committed++;
      else if (o.state === 'REVERSED' || o.state === 'REJECTED' || o.state === 'EXPIRED') reversed++;
      else pending++;
    }
    return { pending, committed, reversed };
  }, [state.orders]);

  const handleSelectView = (view: ActiveView) => {
    setState((prev) => ({ ...prev, activeView: view }));
  };

  const handleSelectOrder = (orderId: string) => {
    setIsNewDispatch(false);
    setState((prev) => ({ ...prev, activeView: 'dispatch', activeOrderId: orderId }));
  };

  const handleStartNewDispatch = () => {
    setIsNewDispatch(true);
    setStatusBanner(null);
    setChatError(null);
    setState((prev) => ({ ...prev, activeView: 'dispatch', activePreset: null }));
    window.setTimeout(() => {
      document.getElementById('multimodal-composer-input')?.focus();
    }, 40);
  };

  const handleTriggerPreset = async (preset: DemoPresetId) => {
    try {
      setIsNewDispatch(false);
      setState((prev) => ({ ...prev, activePreset: preset, activeView: 'dispatch' }));
      const res = await triggerDemoPreset(preset);
      await syncFromBackend(res.workflowId);
      setStatusBanner({
        tone: preset === 'HERO_CREDIT_BREACH' ? 'amber' : preset === 'SHARMA_SHARDA_TIE' ? 'cyan' : 'rose',
        text: `Executed ${preset} in SQLite WAL -> ${res.workflowId}.`,
      });
      triggerHaptic('success');
    } catch (err) {
      setStatusBanner({
        tone: 'rose',
        text: err instanceof Error ? err.message : 'Failed to run preset',
      });
      triggerHaptic('error');
    }
  };

  const handleSubmitIntent = async (text: string) => {
    try {
      if (/^\s*(undo|reverse|cancel|ruko)\b/i.test(text) && activeOrder.state === 'COMMITTED') {
        await reverseWorkflow(activeOrder.id, activeOrder.sessionId, text);
        await syncFromBackend(activeOrder.id);
        setStatusBanner({
          tone: 'rose',
          text: `Voice Undo executed on ${activeOrder.id}: REVERSAL posted to SQLite ledger.`,
        });
        return;
      }
      const created = await submitTextIntent(text, state.sessionId);
      await syncFromBackend(created.workflow_id);
      setStatusBanner({
        tone: 'cyan',
        text: `Parsed text intent -> ${created.workflow_id} persisted & validated in SQLite WAL.`,
      });
    } catch (err) {
      if (err instanceof ApiRequestError && err.code === 'TEXT_INTENT_UNPARSEABLE') {
        await handleAskCopilot(text);
        return;
      }
      setStatusBanner({
        tone: 'rose',
        text: err instanceof Error ? err.message : 'Failed to parse intent',
      });
      triggerHaptic('error');
    }
  };

  const handleSubmitParchi = async (imageBase64: string, mimeType: string, filename: string) => {
    try {
      const created = await submitParchiImage(imageBase64, mimeType, state.sessionId);
      await syncFromBackend(created.workflow_id);
      setStatusBanner({
        tone: 'emerald',
        text: `Snap-Parchi OCR (${filename}) -> ${created.workflow_id} created.`,
      });
    } catch (err) {
      setStatusBanner({
        tone: 'amber',
        text: `Snap-Parchi (${filename}): ${err instanceof Error ? err.message : 'Vision OCR unavailable'}`,
      });
      triggerHaptic('warning');
    }
  };

  const handleAskCopilot = async (text: string) => {
    const clean = text.trim();
    if (!clean || isAskingCopilot) return;
    setChatError(null);
    setChatMessages((prev) => [
      ...prev,
      {
        id: `user-${Date.now()}`,
        role: 'user',
        source: 'chat',
        text: clean,
        timestamp: nowTimeLabel(),
      },
    ]);
    setIsAskingCopilot(true);
    try {
      const res = await sendCopilotChat(
        clean,
        state.sessionId,
        activeOrder.id !== 'WF-STANDBY' ? activeOrder.id : undefined,
        state.language
      );
      if (res.workflow_id) {
        await syncFromBackend(res.workflow_id);
      }
      setChatMessages((prev) => [
        ...prev,
        {
          id: `model-${Date.now()}`,
          role: 'model',
          source: 'chat',
          text: res.reply,
          timestamp: nowTimeLabel(),
          model: res.model,
        },
      ]);
      triggerHaptic('success');
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Failed to reach FastAPI /api/chat');
      triggerHaptic('error');
    } finally {
      setIsAskingCopilot(false);
    }
  };

  const handleVoiceTranscript = useCallback((speaker: 'user' | 'model', text: string) => {
    const clean = text.trim();
    if (!clean) return;
    setChatMessages((prev) => [
      ...prev,
      {
        id: `voice-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        role: speaker,
        source: 'voice',
        text: clean,
        timestamp: nowTimeLabel(),
      },
    ]);
  }, []);

  const handleApplyRecoveryPlan = async (orderId: string, plan: BackendRecoveryPlan) => {
    try {
      const target = state.orders.find((o) => o.id === orderId);
      await applyWorkflowResolution(orderId, {
        sessionId: target?.sessionId || state.sessionId,
        resolutionType: plan.resolutionType,
        adjustedItems: plan.adjustedItems,
        splitCreditInr: plan.splitCreditInr,
        splitUpiInr: plan.splitUpiInr,
      });
      await syncFromBackend(orderId);
      setStatusBanner({
        tone: 'emerald',
        text: `Applied ${plan.title} (${plan.resolutionType}) to ${orderId}. Ready for Read-Back Commit.`,
      });
      triggerHaptic('success');
    } catch (err) {
      setStatusBanner({
        tone: 'rose',
        text: err instanceof Error ? err.message : 'Recovery plan failed',
      });
      triggerHaptic('error');
    }
  };

  const handleApproveHitl = async (
    order: DispatchOrder,
    token: string
  ): Promise<string | undefined> => {
    if (!order.activeHitlId) return 'No active HITL approval ID found on this workflow.';
    try {
      await decideHitlApproval(
        order.activeHitlId,
        {
          approved: true,
          expectedPayloadHash: order.sha256,
          expectedStateVersion: order.version,
          decisionNote: 'Approved from VaniOps AI Workspace',
        },
        token
      );
      await syncFromBackend(order.id);
      setStatusBanner({
        tone: 'emerald',
        text: `Supervisor override APPROVED for ${order.id}. Click "Confirm Read-Back & Commit".`,
      });
      return undefined;
    } catch (err) {
      return err instanceof Error ? err.message : 'Supervisor approval failed';
    }
  };

  const handleRejectHitl = async (
    order: DispatchOrder,
    token: string
  ): Promise<string | undefined> => {
    if (!order.activeHitlId) return 'No active HITL approval ID found on this workflow.';
    try {
      await decideHitlApproval(
        order.activeHitlId,
        {
          approved: false,
          expectedPayloadHash: order.sha256,
          expectedStateVersion: order.version,
          decisionNote: 'Rejected from VaniOps AI Workspace',
        },
        token
      );
      await syncFromBackend(order.id);
      setStatusBanner({
        tone: 'rose',
        text: `Supervisor REJECTED ${order.id}.`,
      });
      return undefined;
    } catch (err) {
      return err instanceof Error ? err.message : 'Supervisor rejection failed';
    }
  };

  const handleResetHitlTtl = async (orderId: string) => {
    try {
      const reopened = await reopenExpiredHitl(orderId);
      await syncFromBackend(reopened.workflow_id);
      setStatusBanner({
        tone: 'amber',
        text: `Re-opened fresh 120s HITL window -> ${reopened.workflow_id}.`,
      });
    } catch (err) {
      setStatusBanner({
        tone: 'rose',
        text: err instanceof Error ? err.message : 'Unable to reopen HITL TTL',
      });
    }
  };

  const handleCommitOrder = async (order: DispatchOrder): Promise<string | undefined> => {
    try {
      const res = await commitWorkflow(order.id, order.sessionId, order.sha256);
      await syncFromBackend(order.id);
      setStatusBanner({
        tone: 'emerald',
        text: `${order.id} COMMITTED (${res.ledger_tx_id} · ${res.ticket_no}). Stock, Ledger & Agent 5 Memory updated.`,
      });
      return undefined;
    } catch (err) {
      return err instanceof Error ? err.message : 'Commit failed';
    }
  };

  const handleReverseOrder = async (order: DispatchOrder): Promise<string | undefined> => {
    try {
      const res = await reverseWorkflow(
        order.id,
        order.sessionId,
        'Voice Undo executed from VaniOps AI Workspace'
      );
      await syncFromBackend(order.id);
      setStatusBanner({
        tone: 'rose',
        text: `Voice Undo complete (${res.reversal_tx_id}): Stock & Credit restored, pending POs voided.`,
      });
      return undefined;
    } catch (err) {
      return err instanceof Error ? err.message : 'Reversal failed';
    }
  };

  const handleResolvePartyTie = async (order: DispatchOrder, partyId: string) => {
    try {
      await applyWorkflowResolution(order.id, {
        sessionId: order.sessionId,
        resolutionType: 'DISAMBIGUATE',
        partyId,
      });
      await syncFromBackend(order.id);
      setStatusBanner({
        tone: 'emerald',
        text: `Resolved party tie for ${order.id} -> ${partyId}.`,
      });
    } catch (err) {
      setStatusBanner({
        tone: 'rose',
        text: err instanceof Error ? err.message : 'Failed to disambiguate party',
      });
    }
  };

  const handleResyncQueue = async () => {
    if (isResyncing) return;
    setIsResyncing(true);
    try {
      await syncFromBackend();
      triggerHaptic('success');
      setStatusBanner({
        tone: 'emerald',
        text: 'Re-synced live SQLite WAL state from FastAPI.',
      });
    } catch (err) {
      setStatusBanner({
        tone: 'rose',
        text: err instanceof Error ? err.message : 'Resync failed',
      });
    } finally {
      setIsResyncing(false);
    }
  };

  const handleApproveVendorPO = async (
    poId: string,
    token: string
  ): Promise<string | undefined> => {
    try {
      await decideReorderPo(poId, true, token, 'Released via Agent Ops');
      await syncFromBackend();
      setStatusBanner({ tone: 'emerald', text: `Released Vendor PO ${poId} (APPROVED).` });
      triggerHaptic('success');
      return undefined;
    } catch (err) {
      triggerHaptic('error');
      return err instanceof Error ? err.message : 'Failed to release PO';
    }
  };

  const handleVoidVendorPO = async (
    poId: string,
    token: string
  ): Promise<string | undefined> => {
    try {
      await decideReorderPo(poId, false, token, 'Voided via Agent Ops');
      await syncFromBackend();
      setStatusBanner({ tone: 'rose', text: `Voided Vendor PO ${poId} (REJECTED).` });
      triggerHaptic('warning');
      return undefined;
    } catch (err) {
      triggerHaptic('error');
      return err instanceof Error ? err.message : 'Failed to void PO';
    }
  };

  const handleSendCommsTest = async (workflowId: string): Promise<string | undefined> => {
    try {
      await dispatchCommsAudit(workflowId, state.language, state.commsChannel);
      await syncFromBackend(workflowId);
      setStatusBanner({
        tone: 'cyan',
        text: `Logged COMMS_DISPATCHED (${state.commsChannel} / ${state.language}) for ${workflowId} to SQLite audit_events.`,
      });
      triggerHaptic('success');
      return undefined;
    } catch (err) {
      triggerHaptic('error');
      return err instanceof Error ? err.message : 'Failed to log comms dispatch';
    }
  };

  return (
    <div className="h-[100dvh] max-h-[100dvh] overflow-hidden flex flex-col bg-[#F8FAFC] text-[#0F172A]">
      <UnitEconomicsBar
        authMode={state.authMode}
        telemetry={state.telemetry}
        onOpenMobileNav={() => setMobileNavOpen(true)}
        onOpenGuide={() => setGuideOpen(true)}
        onOpenJuryQr={() => setJuryQrOpen(true)}
      />

      <nav
        aria-label="Mobile command views"
        data-testid="mobile-view-switcher"
        className="lg:hidden relative z-20 h-11 bg-white border-b border-slate-200 px-2 sm:px-4 flex items-center gap-1.5 shrink-0"
      >
        {(
          [
            { id: 'dispatch', shortLabel: 'AI Chat', label: 'AI Dispatch Chat', icon: MessageSquareText },
            { id: 'ledger', shortLabel: 'Vault', label: 'ERP Ledger Vault', icon: BookOpenCheck },
            { id: 'agent-ops', shortLabel: 'Ops', label: 'Agent Ops', icon: Bot },
            { id: 'architecture', shortLabel: 'Arch', label: 'Architecture & Guide', icon: Layers },
          ] as const
        ).map((tab) => {
          const Icon = tab.icon;
          const active = state.activeView === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => {
                triggerHaptic('tap');
                handleSelectView(tab.id);
              }}
              aria-current={active ? 'page' : undefined}
              className={`flex-1 min-w-0 h-8 px-1.5 sm:px-2.5 rounded-lg text-[11px] sm:text-xs font-semibold inline-flex items-center justify-center gap-1 sm:gap-1.5 transition-colors cursor-pointer touch-manipulation ${
                active
                  ? 'bg-blue-50 text-[#2563EB] border border-blue-200 shadow-2xs'
                  : 'text-slate-600 hover:bg-slate-50 hover:text-[#0F172A] border border-transparent'
              }`}
            >
              <Icon className="w-3.5 h-3.5 shrink-0" />
              <span className="sm:hidden truncate">{tab.shortLabel}</span>
              <span className="hidden sm:inline truncate">{tab.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="flex flex-1 min-h-0 h-full overflow-hidden">
        <Sidebar
          activeView={state.activeView}
          onSelectView={handleSelectView}
          orders={state.orders}
          activeOrderId={state.activeOrderId}
          isNewDispatch={isNewDispatch}
          isResyncing={isResyncing}
          onSelectOrder={handleSelectOrder}
          onStartNewDispatch={handleStartNewDispatch}
          onResyncQueue={() => void handleResyncQueue()}
          language={state.language}
          onSelectLanguage={(language: LanguageCode) => setState((prev) => ({ ...prev, language }))}
          snrProfile={state.snrProfile}
          onSelectSnr={(snrProfile: SnrProfile) => setState((prev) => ({ ...prev, snrProfile }))}
          activePreset={state.activePreset}
          onTriggerPreset={(p) => void handleTriggerPreset(p)}
          pendingCount={counts.pending}
          committedCount={counts.committed}
          reversedCount={counts.reversed}
          mobileOpen={mobileNavOpen}
          onCloseMobile={() => setMobileNavOpen(false)}
          desktopCollapsed={desktopSidebarCollapsed}
          onToggleDesktopCollapsed={handleToggleDesktopSidebar}
        />

        <main
          data-testid="main-scroll-container"
          className={
            state.activeView === 'dispatch'
              ? 'flex-1 min-w-0 h-full overflow-hidden flex flex-col'
              : 'flex-1 min-w-0 h-full overflow-y-auto overflow-x-hidden overscroll-y-contain touch-pan-y smooth-scroll-region p-4 lg:p-5 pb-12'
          }
        >
          {state.activeView === 'dispatch' && (
            <ChatDispatchWorkspace
              state={state}
              order={activeOrder}
              isNewDispatch={isNewDispatch}
              language={state.language}
              snrProfile={state.snrProfile}
              supervisorToken={supervisorToken}
              chatMessages={chatMessages}
              chatError={chatError}
              isAskingCopilot={isAskingCopilot}
              statusBanner={statusBanner}
              onDismissBanner={() => setStatusBanner(null)}
              onClearChat={() => {
                setChatMessages([]);
                setChatError(null);
              }}
              onSupervisorTokenChange={setSupervisorToken}
              onTriggerPreset={handleTriggerPreset}
              onSubmitIntent={handleSubmitIntent}
              onSubmitParchi={handleSubmitParchi}
              onAskCopilot={handleAskCopilot}
              onVoiceTranscript={handleVoiceTranscript}
              onSyncBackend={() => syncFromBackend()}
              onApplyRecoveryPlan={handleApplyRecoveryPlan}
              onApproveHitl={handleApproveHitl}
              onRejectHitl={handleRejectHitl}
              onResetHitlTtl={handleResetHitlTtl}
              onCommitOrder={handleCommitOrder}
              onReverseOrder={handleReverseOrder}
              onResolvePartyTie={handleResolvePartyTie}
            />
          )}

          {state.activeView === 'ledger' && (
            <ErpLedgerVaultView
              orders={state.orders}
              ledger={state.ledger}
              parties={state.parties}
              inventory={state.inventory}
              auditEvents={state.auditEvents}
            />
          )}

          {state.activeView === 'agent-ops' && (
            <AgentOpsView
              activeOrder={activeOrder}
              orders={state.orders}
              auditEvents={state.auditEvents}
              vendorPOs={state.vendorPOs}
              partyMemories={state.partyMemories}
              commsChannel={state.commsChannel}
              language={state.language}
              supervisorToken={supervisorToken}
              onSupervisorTokenChange={setSupervisorToken}
              onSelectActiveOrder={(orderId) =>
                setState((prev) => ({ ...prev, activeOrderId: orderId }))
              }
              onSelectCommsChannel={(commsChannel: CommsChannel) =>
                setState((prev) => ({ ...prev, commsChannel }))
              }
              onSelectLanguage={(language: LanguageCode) =>
                setState((prev) => ({ ...prev, language }))
              }
              onApproveVendorPO={handleApproveVendorPO}
              onVoidVendorPO={handleVoidVendorPO}
              onSendCommsTest={handleSendCommsTest}
            />
          )}

          {state.activeView === 'architecture' && (
            <ArchitectureGuideView
              authMode={state.authMode}
              telemetry={state.telemetry}
              onTriggerPreset={handleTriggerPreset}
              onNavigateView={handleSelectView}
              onOpenJuryQr={() => setJuryQrOpen(true)}
            />
          )}
        </main>
      </div>

      <OnboardingGuideModal
        open={guideOpen}
        onClose={() => setGuideOpen(false)}
        onOpenArchitecture={() => handleSelectView('architecture')}
      />
      <JuryQrModal open={juryQrOpen} onClose={() => setJuryQrOpen(false)} />
    </div>
  );
}
