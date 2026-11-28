import { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Check, Copy, ExternalLink, QrCode, Smartphone, X } from 'lucide-react';
import { triggerHaptic } from '../utils/haptics';

interface JuryQrModalProps {
  open: boolean;
  onClose: () => void;
}

const PUBLIC_RENDER_URL = 'https://vaniops.onrender.com/';

export function JuryQrModal({ open, onClose }: JuryQrModalProps) {
  const [usePublicUrl, setUsePublicUrl] = useState(true);
  const [svgMarkup, setSvgMarkup] = useState<string>('');
  const [copied, setCopied] = useState(false);

  const currentOrigin =
    typeof window !== 'undefined' ? `${window.location.origin}/` : PUBLIC_RENDER_URL;
  const targetUrl = usePublicUrl ? PUBLIC_RENDER_URL : currentOrigin;

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    void QRCode.toString(targetUrl, {
      type: 'svg',
      margin: 1,
      width: 210,
      color: { dark: '#0F172A', light: '#FFFFFF' },
    }).then((svg) => {
      if (!cancelled) setSvgMarkup(svg);
    });
    return () => {
      cancelled = true;
    };
  }, [open, targetUrl]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const handleCopy = async () => {
    triggerHaptic('tap');
    try {
      await navigator.clipboard.writeText(targetUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard permission errors
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Jury Mobile QR Access"
      data-testid="jury-qr-modal"
      className="fixed inset-0 z-[75] flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-xs"
    >
      <div className="w-full max-w-md bg-white border border-slate-200 rounded-2xl shadow-2xl overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50/80 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-blue-50 border border-blue-200 text-[#2563EB] flex items-center justify-center">
              <QrCode className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-[#0F172A]">Jury Mobile QR Terminal</h2>
              <p className="text-[11px] text-slate-500">
                Scan from any smartphone to test VaniOps live
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              triggerHaptic('tap');
              onClose();
            }}
            aria-label="Close Jury QR modal"
            className="w-8 h-8 rounded-lg inline-flex items-center justify-center text-slate-500 hover:bg-slate-200/70 hover:text-[#0F172A] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-slate-100 border border-slate-200">
            <button
              type="button"
              onClick={() => setUsePublicUrl(true)}
              className={`py-1.5 rounded-lg text-[11px] font-semibold cursor-pointer transition-colors ${
                usePublicUrl
                  ? 'bg-white text-[#2563EB] shadow-2xs'
                  : 'text-slate-600 hover:text-[#0F172A]'
              }`}
            >
              Live Cloud (Render)
            </button>
            <button
              type="button"
              onClick={() => setUsePublicUrl(false)}
              className={`py-1.5 rounded-lg text-[11px] font-semibold cursor-pointer transition-colors ${
                !usePublicUrl
                  ? 'bg-white text-[#2563EB] shadow-2xs'
                  : 'text-slate-600 hover:text-[#0F172A]'
              }`}
            >
              Current Host Origin
            </button>
          </div>

          <div className="flex flex-col items-center justify-center p-4 rounded-2xl border border-slate-200 bg-slate-50/70">
            <div
              className="p-3 bg-white rounded-xl border border-slate-200 shadow-xs"
              dangerouslySetInnerHTML={{ __html: svgMarkup }}
            />
            <div className="mt-3 flex items-center gap-1.5 text-[11.5px] font-mono-tabular font-semibold text-[#0F172A]">
              <Smartphone className="w-3.5 h-3.5 text-[#059669]" />
              <span className="break-all text-center">{targetUrl}</span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void handleCopy()}
              className="flex-1 h-9 px-3 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-[#0F172A] inline-flex items-center justify-center gap-1.5 cursor-pointer"
            >
              {copied ? (
                <>
                  <Check className="w-3.5 h-3.5 text-[#059669]" />
                  <span className="text-[#059669]">Copied URL</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5 text-slate-500" />
                  <span>Copy Jury Link</span>
                </>
              )}
            </button>

            <a
              href={targetUrl}
              target="_blank"
              rel="noreferrer"
              className="h-9 px-3.5 rounded-xl bg-[#2563EB] hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5"
            >
              <span>Open</span>
              <ExternalLink className="w-3.5 h-3.5" />
            </a>
          </div>

          <div className="p-3 rounded-xl bg-blue-50/70 border border-blue-100 text-[11.5px] text-slate-700 space-y-1">
            <div className="font-bold text-[#1D4ED8]">60-Second Mobile Judge Flow</div>
            <p>1. Scan QR → tap <strong>Live Voice</strong> or type an emergency Hinglish order.</p>
            <p>2. Test <strong>Hero Credit Breach</strong> with token <code className="font-mono-tabular font-bold">SUP-DEMO-123</code>.</p>
            <p>3. Inspect <strong>ERP Ledger Vault</strong> &amp; <strong>Agent Ops</strong> on mobile.</p>
          </div>
        </div>
      </div>
    </div>
  );
}
