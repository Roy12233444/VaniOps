import { useEffect, useState } from 'react';
import {
  AudioLines,
  BookOpenCheck,
  Bot,
  ChevronDown,
  ChevronRight,
  GitCompareArrows,
  History,
  Layers,
  LayoutGrid,
  Menu,
  MessageSquareText,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  X,
} from 'lucide-react';
import {
  ActiveView,
  DemoPresetId,
  DispatchOrder,
  LanguageCode,
  SnrProfile,
  WorkflowState,
} from '../engine/types';
import { formatINRCompact } from '../utils/formatters';
import { triggerHaptic } from '../utils/haptics';

interface SidebarProps {
  activeView: ActiveView;
  onSelectView: (view: ActiveView) => void;
  orders: DispatchOrder[];
  activeOrderId: string;
  isNewDispatch: boolean;
  isResyncing: boolean;
  onSelectOrder: (orderId: string) => void;
  onStartNewDispatch: () => void;
  onResyncQueue: () => void;
  language: LanguageCode;
  onSelectLanguage: (lang: LanguageCode) => void;
  snrProfile: SnrProfile;
  onSelectSnr: (snr: SnrProfile) => void;
  activePreset: DemoPresetId | null;
  onTriggerPreset: (preset: DemoPresetId) => void;
  pendingCount: number;
  committedCount: number;
  reversedCount: number;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  desktopCollapsed: boolean;
  onToggleDesktopCollapsed: () => void;
}

const VIEW_TABS: {
  id: ActiveView;
  label: string;
  icon: typeof MessageSquareText;
}[] = [
  { id: 'dispatch', label: 'AI Dispatch Chat', icon: MessageSquareText },
  { id: 'ledger', label: 'ERP Ledger Vault', icon: BookOpenCheck },
  { id: 'agent-ops', label: 'Agent Ops (POs & Comms)', icon: Bot },
  { id: 'architecture', label: 'Architecture & Guide', icon: Layers },
];

const LANGUAGES: LanguageCode[] = ['HI', 'HINGLISH', 'EN'];

const SNR_PROFILES: { id: SnrProfile; shortLabel: string; label: string }[] = [
  { id: 'CLEAN', shortLabel: 'Clean', label: 'Studio Clean' },
  { id: 'STREET_65DB', shortLabel: '65dB', label: 'Street 65dB' },
  { id: 'WAREHOUSE_75DB', shortLabel: '75dB', label: 'Warehouse 75dB' },
];

const PRESETS: { id: DemoPresetId; label: string; tone: string; icon: typeof ShieldAlert }[] = [
  {
    id: 'HERO_CREDIT_BREACH',
    label: 'Hero Credit Breach',
    tone: 'text-[#D97706]',
    icon: ShieldAlert,
  },
  {
    id: 'SHARMA_SHARDA_TIE',
    label: 'Sharma vs Sharda Tie',
    tone: 'text-[#2563EB]',
    icon: GitCompareArrows,
  },
  {
    id: 'VOICE_UNDO',
    label: 'Voice Undo',
    tone: 'text-[#DC2626]',
    icon: RotateCcw,
  },
];

function getOrderStateBadge(state: WorkflowState): { label: string; badgeClass: string; dotClass: string } {
  switch (state) {
    case 'AWAITING_HITL_APPROVAL':
      return {
        label: 'Needs Approval',
        badgeClass: 'bg-amber-50 text-[#B45309] border-amber-200',
        dotClass: 'bg-[#D97706]',
      };
    case 'DISAMBIGUATION_REQUIRED':
      return {
        label: 'Tie',
        badgeClass: 'bg-orange-50 text-[#C2410C] border-orange-200',
        dotClass: 'bg-orange-500',
      };
    case 'AWAITING_VOICE_CONFIRM':
      return {
        label: 'Confirm',
        badgeClass: 'bg-sky-50 text-[#0369A1] border-sky-200',
        dotClass: 'bg-[#0284C7]',
      };
    case 'COMMITTED':
      return {
        label: 'Committed',
        badgeClass: 'bg-emerald-50 text-[#047857] border-emerald-200',
        dotClass: 'bg-[#059669]',
      };
    case 'REVERSED':
    case 'REJECTED':
    case 'EXPIRED':
      return {
        label: state === 'REVERSED' ? 'Reversed' : state === 'REJECTED' ? 'Rejected' : 'Expired',
        badgeClass: 'bg-rose-50 text-[#BE123C] border-rose-200',
        dotClass: 'bg-[#DC2626]',
      };
    default:
      return {
        label: 'Draft',
        badgeClass: 'bg-slate-100 text-slate-600 border-slate-200',
        dotClass: 'bg-slate-400',
      };
  }
}

export function Sidebar({
  activeView,
  onSelectView,
  orders,
  activeOrderId,
  isNewDispatch,
  isResyncing,
  onSelectOrder,
  onStartNewDispatch,
  onResyncQueue,
  language,
  onSelectLanguage,
  snrProfile,
  onSelectSnr,
  activePreset,
  onTriggerPreset,
  pendingCount,
  committedCount,
  reversedCount,
  mobileOpen,
  onCloseMobile,
  desktopCollapsed,
  onToggleDesktopCollapsed,
}: SidebarProps) {
  const [queueExpanded, setQueueExpanded] = useState(false);
  const [presetsOpen, setPresetsOpen] = useState(false);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCloseMobile();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileOpen, onCloseMobile]);

  const handleDesktopToggle = () => {
    triggerHaptic('tap');
    onToggleDesktopCollapsed();
  };

  const sidebarInner = (
    <div className="flex flex-col h-full min-h-0 bg-[#F8FAFC] border-r border-slate-200 w-[264px] lg:w-[252px] shrink-0 overflow-hidden">
      {/* Mobile Drawer Header */}
      <div className="lg:hidden flex items-center justify-between px-3.5 py-2.5 border-b border-slate-200 bg-white shrink-0">
        <span className="text-xs font-bold text-[#0F172A]">VaniOps Navigation</span>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close navigation menu"
          className="w-10 h-10 -mr-1.5 inline-flex items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 cursor-pointer touch-manipulation"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Primary New Dispatch CTA + Desktop Collapse */}
      <div className="p-3 pb-2.5 flex items-center gap-2 shrink-0">
        <button
          type="button"
          data-testid="new-dispatch-button"
          onClick={() => {
            triggerHaptic('tap');
            onStartNewDispatch();
            onCloseMobile();
          }}
          className="flex-1 min-w-0 h-10 px-3 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 shadow-xs transition-colors cursor-pointer touch-manipulation"
        >
          <Plus className="w-4 h-4 shrink-0" />
          <span className="truncate">New Dispatch / Voice Order</span>
        </button>

        <button
          type="button"
          data-testid="desktop-sidebar-toggle"
          onClick={handleDesktopToggle}
          aria-expanded={!desktopCollapsed}
          aria-controls="desktop-command-sidebar"
          aria-label="Collapse sidebar"
          title="Collapse sidebar (Ctrl+B)"
          className="hidden lg:inline-flex w-9 h-10 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-[#0F172A] transition-colors shrink-0 cursor-pointer"
        >
          <Menu className="w-4 h-4" />
        </button>
      </div>

      {/* Scrollable Middle Region: View Links + Collapsible Live Queue */}
      <div className="flex-1 min-h-0 flex flex-col px-3 overflow-y-auto overscroll-y-contain smooth-scroll-region">
        <nav aria-label="Workspace Views" className="space-y-1">
          {VIEW_TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeView === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  triggerHaptic('tap');
                  onSelectView(tab.id);
                  onCloseMobile();
                }}
                aria-current={isActive ? 'page' : undefined}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-left text-[12.5px] transition-colors cursor-pointer ${
                  isActive
                    ? 'bg-blue-100/80 text-[#1D4ED8] font-semibold'
                    : 'text-slate-700 hover:bg-slate-200/50 hover:text-[#0F172A] font-medium'
                }`}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 ${
                    isActive ? 'text-[#2563EB]' : 'text-slate-500'
                  }`}
                />
                <span className="truncate">{tab.label}</span>
              </button>
            );
          })}
        </nav>

        {/* Collapsible Live Queue & Recent Section */}
        <div className="mt-2 pt-2 border-t border-slate-200/70">
          <div className="flex items-center gap-1">
            <button
              type="button"
              data-testid="sidebar-queue-toggle"
              aria-expanded={queueExpanded}
              onClick={() => {
                triggerHaptic('tap');
                setQueueExpanded((v) => !v);
              }}
              className="flex-1 min-w-0 flex items-center justify-between gap-2 px-3 py-2 rounded-xl text-left text-[12.5px] font-medium text-slate-700 hover:bg-slate-200/50 hover:text-[#0F172A] transition-colors cursor-pointer"
            >
              <span className="flex items-center gap-2.5 min-w-0">
                <History className="w-4 h-4 text-slate-500 shrink-0" />
                <span className="truncate">Live Queue &amp; Recent</span>
              </span>
              <span className="flex items-center gap-1 shrink-0">
                <span className="font-mono-tabular text-[10px] px-1.5 py-0.5 rounded-full bg-slate-200/80 text-slate-600 font-semibold">
                  {orders.length}
                </span>
                {queueExpanded ? (
                  <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                ) : (
                  <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
                )}
              </span>
            </button>

            <button
              type="button"
              onClick={() => {
                triggerHaptic('tap');
                onResyncQueue();
              }}
              disabled={isResyncing}
              aria-label="Re-sync live SQLite WAL queue"
              title="Re-sync SQLite WAL queue"
              className="w-7 h-7 inline-flex items-center justify-center rounded-lg text-slate-500 hover:bg-white hover:text-[#2563EB] transition-colors cursor-pointer disabled:opacity-50 shrink-0"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isResyncing ? 'animate-spin text-[#2563EB]' : ''}`} />
            </button>
          </div>

          {queueExpanded && (
            <div
              data-testid="sidebar-scroll-container"
              className="mt-1.5 max-h-[260px] overflow-y-auto overscroll-y-contain smooth-scroll-region space-y-1.5 pr-0.5 pb-2"
            >
              {orders.length === 0 ? (
                <div className="px-2.5 py-4 rounded-xl border border-dashed border-slate-200 bg-white/60 text-center text-[11px] text-slate-500">
                  No orders in SQLite WAL yet.
                </div>
              ) : (
                orders.map((order) => {
                  const selected =
                    !isNewDispatch && activeView === 'dispatch' && order.id === activeOrderId;
                  const badge = getOrderStateBadge(order.state);
                  return (
                    <button
                      key={order.id}
                      type="button"
                      onClick={() => {
                        triggerHaptic('tap');
                        onSelectOrder(order.id);
                        onCloseMobile();
                      }}
                      className={`w-full text-left px-2.5 py-2 rounded-xl border transition-all cursor-pointer ${
                        selected
                          ? 'bg-white border-blue-300 ring-2 ring-blue-100 shadow-2xs'
                          : 'bg-white border-slate-200/80 hover:border-slate-300'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="font-mono-tabular text-[10.5px] font-bold text-[#0F172A] truncate">
                          {order.id}
                        </span>
                        <span
                          className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full border text-[9.5px] font-semibold whitespace-nowrap shrink-0 ${badge.badgeClass}`}
                        >
                          <span className={`w-1.5 h-1.5 rounded-full ${badge.dotClass}`} />
                          {badge.label}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center justify-between gap-2 text-[11px]">
                        <span className="font-medium text-slate-700 truncate">{order.partyName}</span>
                        <span className="font-mono-tabular font-semibold text-[#0F172A] shrink-0">
                          {formatINRCompact(order.grandTotal)}
                        </span>
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          )}
        </div>

        {/* Flexible Spacer pushes bottom controls to dock neatly */}
        <div className="flex-1 min-h-3" aria-hidden="true" />
      </div>

      {/* Clean Mockup-Matched Bottom Controls Dock */}
      <div className="px-3 py-3 border-t border-slate-200/80 bg-[#F8FAFC] space-y-2 shrink-0">
        {/* Language Selector Pill Bar */}
        <div
          role="group"
          aria-label="Language selector"
          className="grid grid-cols-3 gap-1 p-1 rounded-xl bg-white border border-slate-200 shadow-2xs"
        >
          {LANGUAGES.map((lang) => (
            <button
              key={lang}
              type="button"
              onClick={() => onSelectLanguage(lang)}
              className={`py-1.5 rounded-lg text-[11px] font-semibold whitespace-nowrap cursor-pointer transition-colors ${
                language === lang
                  ? 'bg-blue-100/85 text-[#1D4ED8]'
                  : 'text-slate-600 hover:text-[#0F172A]'
              }`}
            >
              {lang}
            </button>
          ))}
        </div>

        {/* SNR Noise Selector Pill Bar */}
        <div
          role="group"
          aria-label="SNR Noise Simulator"
          className="flex items-center gap-1 p-1 rounded-xl bg-white border border-slate-200 shadow-2xs"
        >
          <span
            className="w-7 h-7 inline-flex items-center justify-center text-slate-500 shrink-0"
            aria-hidden="true"
            title="Acoustic Noise Profile"
          >
            <AudioLines className="w-3.5 h-3.5" />
          </span>
          {SNR_PROFILES.map((snr) => {
            const selected = snrProfile === snr.id;
            return (
              <button
                key={snr.id}
                type="button"
                title={snr.label}
                onClick={() => onSelectSnr(snr.id)}
                className={`flex-1 py-1.5 px-1.5 rounded-lg text-[11px] font-semibold whitespace-nowrap cursor-pointer transition-colors ${
                  selected
                    ? 'bg-blue-100/85 text-[#1D4ED8]'
                    : 'text-slate-600 hover:text-[#0F172A]'
                }`}
              >
                {snr.shortLabel}
              </button>
            );
          })}
        </div>

        {/* Expandable 1-Click Demo Presets */}
        <div className="rounded-xl bg-white border border-slate-200 shadow-2xs overflow-hidden">
          <button
            type="button"
            data-testid="sidebar-presets-toggle"
            aria-expanded={presetsOpen}
            onClick={() => {
              triggerHaptic('tap');
              setPresetsOpen((v) => !v);
            }}
            className="w-full h-9 px-3 flex items-center justify-between gap-2 text-left text-[12px] font-semibold text-[#0F172A] hover:bg-slate-50 transition-colors cursor-pointer"
          >
            <span className="flex items-center gap-2 min-w-0">
              <LayoutGrid className="w-3.5 h-3.5 text-slate-500 shrink-0" />
              <span className="truncate">1-Click Demo Presets</span>
            </span>
            {presetsOpen ? (
              <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            ) : (
              <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            )}
          </button>

          {presetsOpen && (
            <div className="px-2 pb-2 pt-1 border-t border-slate-100 space-y-1">
              {PRESETS.map((preset) => {
                const Icon = preset.icon;
                const isSelected = activePreset === preset.id;
                return (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => {
                      onTriggerPreset(preset.id);
                      onCloseMobile();
                    }}
                    className={`w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-left text-[11px] font-medium border cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-slate-900 text-white border-slate-900'
                        : 'bg-slate-50/70 text-slate-700 border-slate-200 hover:bg-slate-100'
                    }`}
                  >
                    <Icon
                      className={`w-3.5 h-3.5 shrink-0 ${
                        isSelected ? 'text-sky-300' : preset.tone
                      }`}
                    />
                    <span className="truncate">{preset.label}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Shift Reconciliation Footer Row */}
        <div className="pt-1 flex items-center justify-between gap-2 px-1">
          <span className="flex items-center gap-1.5 text-[11.5px] font-medium text-slate-600 min-w-0">
            <History className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            <span className="truncate">Shift Reconciliation</span>
          </span>
          <div
            className="flex items-center gap-1 font-mono-tabular text-[10.5px] font-bold shrink-0"
            title={`Pending: ${pendingCount} · Committed: ${committedCount} · Reversed: ${reversedCount}`}
          >
            <span className="px-1.5 py-0.5 rounded bg-amber-50 border border-amber-200 text-[#B45309]">
              {pendingCount}
            </span>
            <span className="px-1.5 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-[#047857]">
              {committedCount}
            </span>
            <span className="px-1.5 py-0.5 rounded bg-rose-50 border border-rose-200 text-[#DC2626]">
              {reversedCount}
            </span>
          </div>
        </div>
      </div>
    </div>
  );

  const collapsedDesktopRail = (
    <div className="flex flex-col items-center h-full min-h-0 bg-[#F8FAFC] border-r border-slate-200 w-[56px] shrink-0 overflow-hidden">
      <div className="w-full py-2.5 flex items-center justify-center border-b border-slate-200 shrink-0">
        <button
          type="button"
          data-testid="desktop-sidebar-toggle"
          onClick={handleDesktopToggle}
          aria-expanded={!desktopCollapsed}
          aria-controls="desktop-command-sidebar"
          aria-label="Expand sidebar"
          title="Expand sidebar (Ctrl+B)"
          className="w-9 h-9 inline-flex items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-700 hover:bg-blue-50 hover:border-blue-200 hover:text-[#2563EB] transition-colors cursor-pointer"
        >
          <Menu className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 min-h-0 w-full flex flex-col items-center py-2.5 gap-2 overflow-y-auto">
        <button
          type="button"
          onClick={() => {
            triggerHaptic('tap');
            onStartNewDispatch();
          }}
          aria-label="New Dispatch / Voice Order"
          title="New Dispatch / Voice Order"
          className="w-9 h-9 inline-flex items-center justify-center rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white shadow-xs transition-colors cursor-pointer"
        >
          <Plus className="w-4 h-4" />
        </button>

        <span className="w-6 h-px bg-slate-200 my-0.5 shrink-0" aria-hidden="true" />

        <nav aria-label="Workspace Views" className="flex flex-col items-center gap-1.5">
          {VIEW_TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeView === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  triggerHaptic('tap');
                  onSelectView(tab.id);
                }}
                aria-label={tab.label}
                aria-current={isActive ? 'page' : undefined}
                title={tab.label}
                className={`w-9 h-9 inline-flex items-center justify-center rounded-xl border transition-colors cursor-pointer ${
                  isActive
                    ? 'bg-blue-100/80 text-[#1D4ED8] border-blue-200 shadow-2xs'
                    : 'bg-transparent text-slate-500 border-transparent hover:bg-white hover:text-[#0F172A]'
                }`}
              >
                <Icon className="w-4 h-4" />
              </button>
            );
          })}
        </nav>

        <span className="w-6 h-px bg-slate-200 my-0.5 shrink-0" aria-hidden="true" />

        <button
          type="button"
          onClick={() => {
            triggerHaptic('tap');
            onResyncQueue();
          }}
          disabled={isResyncing}
          aria-label="Re-sync SQLite WAL queue"
          title="Re-sync SQLite WAL queue"
          className="w-9 h-9 rounded-xl inline-flex items-center justify-center border border-slate-200 bg-white text-slate-600 hover:text-[#2563EB] transition-colors cursor-pointer"
        >
          <RefreshCw className={`w-4 h-4 ${isResyncing ? 'animate-spin text-[#2563EB]' : ''}`} />
        </button>
      </div>

      <div
        title={`Shift Reconciliation — Pending: ${pendingCount}, Committed: ${committedCount}, Reversed: ${reversedCount}`}
        className="w-full py-2.5 px-1.5 border-t border-slate-200 bg-white/75 flex flex-col items-center gap-1 font-mono-tabular shrink-0"
      >
        <span className="text-[11px] font-bold text-[#D97706] leading-none">{pendingCount}</span>
        <span className="text-[11px] font-bold text-[#059669] leading-none">{committedCount}</span>
        <span className="text-[11px] font-bold text-[#DC2626] leading-none">{reversedCount}</span>
      </div>
    </div>
  );

  return (
    <>
      <aside
        id="desktop-command-sidebar"
        data-testid="desktop-sidebar"
        data-collapsed={desktopCollapsed ? 'true' : 'false'}
        aria-label="Command sidebar"
        className={`hidden lg:flex h-full shrink-0 min-h-0 overflow-hidden transition-[width] duration-200 ease-out ${
          desktopCollapsed ? 'w-[56px]' : 'w-[252px]'
        }`}
      >
        {desktopCollapsed ? collapsedDesktopRail : sidebarInner}
      </aside>

      {mobileOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Navigation drawer"
          className="fixed inset-0 z-40 lg:hidden flex h-[100dvh] overflow-hidden"
        >
          <div
            className="fixed inset-0 bg-slate-900/35 touch-none"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-50 h-full max-h-[100dvh] flex min-h-0 overflow-hidden">
            {sidebarInner}
          </div>
        </div>
      )}
    </>
  );
}
