import { Menu, ShieldCheck, Cpu, HelpCircle, QrCode, Sparkles } from 'lucide-react';
import { AuthMode, LiveTelemetrySummary } from '../engine/types';
import { triggerHaptic } from '../utils/haptics';

interface UnitEconomicsBarProps {
  authMode: AuthMode;
  telemetry: LiveTelemetrySummary;
  onOpenMobileNav: () => void;
  onOpenGuide: () => void;
  onOpenJuryQr: () => void;
}

const AUTH_MODE_META: Record<AuthMode, { label: string; shortLabel: string }> = {
  OFFLINE_DETERMINISTIC: {
    label: 'Deterministic Engine',
    shortLabel: 'Deterministic',
  },
  AI_STUDIO: {
    label: 'Gemini 2.5 Live Audio',
    shortLabel: 'Gemini 2.5 Live',
  },
  VERTEX_AI: {
    label: 'Gemini 2.5 Live Audio',
    shortLabel: 'Vertex Live',
  },
};

export function UnitEconomicsBar({
  authMode,
  telemetry,
  onOpenMobileNav,
  onOpenGuide,
  onOpenJuryQr,
}: UnitEconomicsBarProps) {
  const authMeta = AUTH_MODE_META[authMode];
  const isLiveGemini = authMode !== 'OFFLINE_DETERMINISTIC';
  const displayCost = telemetry.eventCount > 0 ? telemetry.costInr.toFixed(2) : '0.00';
  const displaySavings = telemetry.eventCount > 0 ? `${telemetry.savingsPct}%` : '—';

  return (
    <>
      <header
        data-testid="unit-economics-bar"
        className="sticky top-0 z-30 h-[52px] bg-white/95 backdrop-blur-xs border-b border-slate-200 px-3 sm:px-4 lg:px-5 flex items-center justify-between gap-2 sm:gap-3 shrink-0"
      >
        <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
          <button
            type="button"
            onClick={() => {
              triggerHaptic('tap');
              onOpenMobileNav();
            }}
            aria-label="Open navigation menu"
            className="lg:hidden inline-flex items-center justify-center w-9 h-9 rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 hover:border-slate-300 transition-colors shrink-0 cursor-pointer touch-manipulation"
          >
            <Menu className="w-4 h-4" />
          </button>

          <div className="flex items-center gap-2 min-w-0 shrink-0">
            <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-[#2563EB] to-[#4F46E5] text-white flex items-center justify-center font-bold text-xs tracking-tight shadow-xs shrink-0">
              VO
            </div>
            <div className="flex items-baseline gap-2 whitespace-nowrap min-w-0">
              <span className="text-[14.5px] font-bold tracking-tight text-[#0F172A]">
                VaniOps AI Workspace
              </span>
              <span
                className="hidden sm:inline font-mono-tabular text-[11px] font-medium text-slate-400"
                title="Production Build Identifier"
              >
                VAANIOPS-PS02
              </span>
            </div>
          </div>

          <span className="hidden md:inline-block h-4 w-px bg-slate-200 shrink-0" aria-hidden="true" />
          <span
            className={`hidden md:inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full border text-[11.5px] font-semibold whitespace-nowrap shrink-0 ${
              telemetry.walActive
                ? 'bg-emerald-50 border-emerald-200 text-[#059669]'
                : 'bg-rose-50 border-rose-200 text-[#DC2626]'
            }`}
            title="Write-Ahead Log active for crash-safe double-entry ERP commits"
          >
            <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
            <span>{telemetry.walActive ? 'SQLite WAL Active' : 'WAL Offline'}</span>
          </span>

          <div
            data-testid="desktop-auth-indicator"
            title={`Backend runtime engine reported by FastAPI /health (${authMode}${telemetry.liveModel ? ` · ${telemetry.liveModel}` : ''})`}
            className={`hidden lg:inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full border text-[11.5px] font-semibold whitespace-nowrap shrink-0 ${
              isLiveGemini
                ? 'bg-indigo-50/80 border-indigo-200 text-[#4338CA]'
                : 'bg-slate-50 border-slate-200 text-slate-700'
            }`}
          >
            {isLiveGemini ? (
              <Sparkles className="w-3.5 h-3.5 text-[#4F46E5] shrink-0" />
            ) : (
              <Cpu className="w-3.5 h-3.5 text-slate-500 shrink-0" />
            )}
            <span>{authMeta.label}</span>
          </div>
        </div>

        <div className="flex items-center gap-2 sm:gap-2.5 shrink-0">
          <div className="hidden xl:flex items-center gap-1.5 text-[11.5px] whitespace-nowrap">
            <span className="inline-flex items-center gap-1 h-7 px-2.5 rounded-full bg-slate-50 border border-slate-200 text-slate-600 font-mono-tabular">
              TTFA <strong className="font-semibold text-[#0F172A]">{telemetry.ttfaMs}ms</strong>
            </span>
            <span className="inline-flex items-center gap-1 h-7 px-2.5 rounded-full bg-slate-50 border border-slate-200 text-slate-600 font-mono-tabular">
              Latency <strong className="font-semibold text-[#0F172A]">{telemetry.toolLatencyMs}ms</strong>
            </span>
          </div>

          <div
            title={`Metered FastAPI telemetry (${telemetry.eventCount} events) vs ₹${telemetry.manualBaselineInr.toFixed(2)} manual baseline`}
            className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full bg-slate-50 border border-slate-200/90 whitespace-nowrap shrink-0 font-mono-tabular text-[11.5px]"
          >
            <span className="font-bold text-[#0F172A]">₹{displayCost}/op</span>
            {telemetry.eventCount > 0 && (
              <>
                <span className="hidden sm:inline h-3 w-px bg-slate-200" aria-hidden="true" />
                <span className="hidden sm:inline font-semibold text-[#059669]">
                  {displaySavings} saved
                </span>
              </>
            )}
          </div>

          <button
            type="button"
            data-testid="open-jury-qr-button"
            onClick={() => {
              triggerHaptic('tap');
              onOpenJuryQr();
            }}
            className="h-8 px-2.5 rounded-lg border border-blue-200 bg-blue-50/70 hover:bg-blue-100/70 text-[#1D4ED8] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer shrink-0 shadow-2xs"
          >
            <QrCode className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Jury QR</span>
          </button>

          <button
            type="button"
            data-testid="open-guide-button"
            onClick={() => {
              triggerHaptic('tap');
              onOpenGuide();
            }}
            className="h-8 px-3 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 hover:border-slate-300 text-[#0F172A] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer shrink-0 shadow-2xs"
          >
            <HelpCircle className="w-3.5 h-3.5 text-[#2563EB]" />
            <span className="hidden sm:inline">How it Works</span>
            <span className="sm:hidden">Guide</span>
          </button>
        </div>
      </header>

      <div
        data-testid="mobile-telemetry-rail"
        className="lg:hidden h-8 bg-slate-50/95 border-b border-slate-200 px-3 sm:px-4 flex items-center justify-between gap-2 text-[11px] shrink-0 overflow-hidden"
      >
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-flex items-center gap-1.5 text-slate-700 min-w-0">
            {isLiveGemini ? (
              <Sparkles className="w-3 h-3 text-[#4F46E5] shrink-0" />
            ) : (
              <Cpu className="w-3 h-3 text-slate-500 shrink-0" />
            )}
            <span className="sm:hidden font-semibold text-[#0F172A] truncate">
              {authMeta.shortLabel}
            </span>
            <span className="hidden sm:inline font-semibold text-[#0F172A] whitespace-nowrap">
              {authMeta.label}
            </span>
          </span>

          <span className="md:hidden h-3 w-px bg-slate-200 shrink-0" aria-hidden="true" />
          <span
            className={`md:hidden inline-flex items-center gap-1 font-semibold whitespace-nowrap shrink-0 ${
              telemetry.walActive ? 'text-[#059669]' : 'text-[#DC2626]'
            }`}
          >
            <ShieldCheck className="w-3 h-3 shrink-0" />
            <span className="sm:hidden">{telemetry.walActive ? 'WAL' : 'OFF'}</span>
            <span className="hidden sm:inline">
              {telemetry.walActive ? 'SQLite WAL Active' : 'WAL Offline'}
            </span>
          </span>
        </div>

        <div className="flex items-center gap-2 font-mono-tabular text-slate-500 whitespace-nowrap shrink-0">
          <span>
            TTFA <strong className="font-semibold text-[#0F172A]">{telemetry.ttfaMs}ms</strong>
          </span>
          <span className="h-3 w-px bg-slate-200" aria-hidden="true" />
          <span>
            <span className="hidden sm:inline">Latency </span>
            <strong className="font-semibold text-[#0F172A]">{telemetry.toolLatencyMs}ms</strong>
          </span>
        </div>
      </div>
    </>
  );
}
