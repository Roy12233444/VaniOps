import { ChangeEvent, FormEvent, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Camera,
  FileImage,
  Loader2,
  Mic,
  MicOff,
  PhoneOff,
  Send,
  Volume2,
  X,
} from 'lucide-react';
import { DispatchOrder, LanguageCode, SnrProfile, VaniOpsState } from '../engine/types';
import { triggerHaptic } from '../utils/haptics';
import {
  buildVaniOpsContextSnapshot,
  downsampleFloat32Buffer,
  float32ToPcm16Base64,
  pcm16Base64ToFloat32,
} from '../utils/liveAudio';

export type ComposerRouteMode = 'auto' | 'intent' | 'chat';
export type VoicePersona = 'Zephyr' | 'Kore' | 'Puck' | 'Charon' | 'Fenrir';
type LiveConnectionState = 'idle' | 'connecting' | 'live' | 'error';

interface MultimodalComposerProps {
  state: VaniOpsState;
  activeOrder: DispatchOrder;
  language: LanguageCode;
  snrProfile: SnrProfile;
  busyAction: boolean;
  onSubmitIntent: (text: string) => Promise<void>;
  onSubmitParchi: (imageBase64: string, mimeType: string, filename: string) => Promise<void>;
  onAskCopilot: (text: string) => Promise<void>;
  onVoiceTranscript: (speaker: 'user' | 'model', text: string) => void;
  onSyncBackend: () => Promise<void>;
}

const VOICE_PERSONAS: VoicePersona[] = ['Zephyr', 'Kore', 'Puck', 'Charon', 'Fenrir'];

const QUERY_INTENT_PATTERN =
  /^\s*(what|why|how|who|when|which|where|explain|summarize|summary|check|show|list|tell|give|kitna|kitne|kya|kaun|kab|kaise|batao|dikhao|headroom|status|pending|fifo|fefo|po\b|audit|ledger)\b/i;

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = typeof reader.result === 'string' ? reader.result : '';
      const base64 = res.includes(',') ? res.split(',')[1] : res;
      resolve(base64);
    };
    reader.onerror = () => reject(new Error('Failed to read image file'));
    reader.readAsDataURL(blob);
  });
}

export function isQuestionPrompt(text: string): boolean {
  const trimmed = text.trim();
  if (!trimmed) return false;
  if (trimmed.endsWith('?')) return true;
  return QUERY_INTENT_PATTERN.test(trimmed);
}

export function MultimodalComposer({
  state,
  activeOrder,
  language,
  snrProfile,
  busyAction,
  onSubmitIntent,
  onSubmitParchi,
  onAskCopilot,
  onVoiceTranscript,
  onSyncBackend,
}: MultimodalComposerProps) {
  const [inputText, setInputText] = useState('');
  const [routeMode, setRouteMode] = useState<ComposerRouteMode>('auto');
  const [voicePersona, setVoicePersona] = useState<VoicePersona>('Zephyr');
  const [liveStatus, setLiveStatus] = useState<LiveConnectionState>('idle');
  const [liveError, setLiveError] = useState<string | null>(null);
  const [micMuted, setMicMuted] = useState(false);
  const [modelSpeaking, setModelSpeaking] = useState(false);
  const [audioLevel, setAudioLevel] = useState(0);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const inputCtxRef = useRef<AudioContext | null>(null);
  const outputCtxRef = useRef<AudioContext | null>(null);
  const micWorkletRef = useRef<AudioWorkletNode | null>(null);
  const playerWorkletRef = useRef<AudioWorkletNode | null>(null);
  const micMutedRef = useRef<boolean>(false);
  const callbacksRef = useRef({ onVoiceTranscript, onSyncBackend });

  useEffect(() => {
    callbacksRef.current = { onVoiceTranscript, onSyncBackend };
  }, [onVoiceTranscript, onSyncBackend]);

  useEffect(() => {
    micMutedRef.current = micMuted;
  }, [micMuted]);

  const contextSnapshot = useMemo(
    () => buildVaniOpsContextSnapshot(state, activeOrder),
    [state, activeOrder]
  );

  const stopQueuedPlayback = () => {
    playerWorkletRef.current?.port.postMessage({ type: 'CLEAR_AUDIO' });
    setModelSpeaking(false);
  };

  const stopLiveSession = (keepError = false) => {
    if (micWorkletRef.current) {
      micWorkletRef.current.port.onmessage = null;
      try {
        micWorkletRef.current.disconnect();
      } catch {
        // Ignore cleanup errors
      }
      micWorkletRef.current = null;
    }

    if (playerWorkletRef.current) {
      playerWorkletRef.current.port.postMessage({ type: 'CLEAR_AUDIO' });
      playerWorkletRef.current.port.onmessage = null;
      try {
        playerWorkletRef.current.disconnect();
      } catch {
        // Ignore cleanup errors
      }
      playerWorkletRef.current = null;
    }

    if (mediaStreamRef.current) {
      for (const track of mediaStreamRef.current.getTracks()) {
        track.stop();
      }
      mediaStreamRef.current = null;
    }

    if (inputCtxRef.current) {
      void inputCtxRef.current.close().catch(() => {});
      inputCtxRef.current = null;
    }

    if (outputCtxRef.current) {
      void outputCtxRef.current.close().catch(() => {});
      outputCtxRef.current = null;
    }

    if (wsRef.current) {
      try {
        wsRef.current.close();
      } catch {
        // Ignore
      }
      wsRef.current = null;
    }

    setAudioLevel(0);
    setModelSpeaking(false);
    if (!keepError) {
      setLiveStatus('idle');
    }
  };

  useEffect(() => {
    return () => {
      stopLiveSession();
    };
  }, []);

  const schedulePcm24kPlayback = (base64Audio: string) => {
    const player = playerWorkletRef.current;
    if (!player) return;
    const samples = pcm16Base64ToFloat32(base64Audio);
    if (samples.length === 0) return;
    player.port.postMessage({ type: 'PUSH_SAMPLES', samples }, [samples.buffer]);
  };

  const attachAmbientSnrMixer = (ctx: AudioContext, target: AudioNode) => {
    if (snrProfile === 'CLEAN') return;
    const noiseLen = ctx.sampleRate;
    const buf = ctx.createBuffer(1, noiseLen, ctx.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < noiseLen; i++) {
      data[i] = Math.random() * 2 - 1;
    }
    const noiseSrc = ctx.createBufferSource();
    noiseSrc.buffer = buf;
    noiseSrc.loop = true;

    const noiseGain = ctx.createGain();
    noiseGain.gain.value = snrProfile === 'WAREHOUSE_75DB' ? 0.045 : 0.015;
    noiseSrc.connect(noiseGain);
    noiseGain.connect(target);
    noiseSrc.start();
  };

  const startLiveSession = async () => {
    if (liveStatus === 'connecting' || liveStatus === 'live') {
      stopLiveSession();
      return;
    }

    triggerHaptic('tap');
    setLiveError(null);
    setLiveStatus('connecting');

    try {
      let stream: MediaStream | null = null;
      if (navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === 'function') {
        try {
          stream = await navigator.mediaDevices.getUserMedia({
            audio: {
              echoCancellation: true,
              noiseSuppression: true,
              autoGainControl: true,
            },
          });
          mediaStreamRef.current = stream;
        } catch {
          // Non-fatal: WebSocket still surfaces credential or setup status cleanly
        }
      }

      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;

      const outputCtx = new AudioCtx({ sampleRate: 24000 });
      if (outputCtx.state === 'suspended') {
        await outputCtx.resume();
      }
      outputCtxRef.current = outputCtx;

      if (outputCtx.audioWorklet) {
        await outputCtx.audioWorklet.addModule('/worklets/player-processor.js');
        const playerNode = new AudioWorkletNode(outputCtx, 'vaniops-player-processor');
        playerNode.connect(outputCtx.destination);
        playerNode.port.onmessage = (event) => {
          const msg = event.data as { type?: string; speaking?: boolean; rms?: number };
          if (msg?.type === 'PLAYBACK_STATE') {
            setModelSpeaking(Boolean(msg.speaking));
            if (msg.speaking && typeof msg.rms === 'number') {
              setAudioLevel(msg.rms);
            }
          }
        };
        playerWorkletRef.current = playerNode;
      }

      const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const wsUrl = `${wsProtocol}//${window.location.host}/ws/voice/${encodeURIComponent(
        state.sessionId
      )}?lang=${encodeURIComponent(language.toLowerCase())}&voice=${encodeURIComponent(voicePersona)}`;
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = async () => {
        ws.send(
          JSON.stringify({
            type: 'setup',
            language: language.toLowerCase(),
            voice: voicePersona,
            contextSummary: contextSnapshot,
          })
        );

        if (stream && AudioCtx) {
          const inputCtx = new AudioCtx({ sampleRate: 16000 });
          inputCtxRef.current = inputCtx;
          if (inputCtx.audioWorklet) {
            await inputCtx.audioWorklet.addModule('/worklets/mic-processor.js');
            const source = inputCtx.createMediaStreamSource(stream);
            const micNode = new AudioWorkletNode(inputCtx, 'vaniops-mic-processor');
            const silentGain = inputCtx.createGain();
            silentGain.gain.value = 0;

            source.connect(micNode);
            attachAmbientSnrMixer(inputCtx, micNode);
            micNode.connect(silentGain);
            silentGain.connect(inputCtx.destination);

            micNode.port.onmessage = (event) => {
              if (micMutedRef.current) {
                setAudioLevel(0);
                return;
              }
              const socket = wsRef.current;
              if (!socket || socket.readyState !== WebSocket.OPEN) return;
              const data = event.data as { type?: string; samples?: Float32Array; rms?: number };
              if (data?.type !== 'PCM_FLOAT32' || !data.samples) return;
              const pcm16k = downsampleFloat32Buffer(data.samples, inputCtx.sampleRate, 16000);
              setAudioLevel(data.rms ?? 0);
              socket.send(JSON.stringify({ audio: float32ToPcm16Base64(pcm16k) }));
            };
            micWorkletRef.current = micNode;
          }
        }
      };

      ws.onmessage = (event) => {
        let msg: { type?: string; audio?: string; text?: string; message?: string; code?: string };
        try {
          msg = JSON.parse(String(event.data));
        } catch {
          return;
        }
        if (msg.type === 'ready') {
          setLiveStatus('live');
          triggerHaptic('success');
        } else if (msg.type === 'audio' && msg.audio) {
          schedulePcm24kPlayback(msg.audio);
        } else if (msg.type === 'input_transcript' && msg.text) {
          callbacksRef.current.onVoiceTranscript('user', msg.text);
        } else if (msg.type === 'output_transcript' && msg.text) {
          callbacksRef.current.onVoiceTranscript('model', msg.text);
          void callbacksRef.current.onSyncBackend();
        } else if (msg.type === 'interrupted') {
          stopQueuedPlayback();
        } else if (msg.type === 'error') {
          setLiveError(
            `${msg.code ? `[${msg.code}] ` : ''}${msg.message || 'Live voice session closed.'}`
          );
          setLiveStatus('error');
          triggerHaptic('error');
          stopLiveSession(true);
        } else if (msg.type === 'closed') {
          stopLiveSession();
        }
      };

      ws.onerror = () => {
        setLiveError('Unable to reach FastAPI /ws/voice transport.');
        setLiveStatus('error');
        triggerHaptic('error');
        stopLiveSession(true);
      };

      ws.onclose = (ev) => {
        if (wsRef.current === ws) {
          stopLiveSession(ev.code === 1008);
        }
      };
    } catch (err) {
      setLiveError(
        err instanceof Error ? err.message : 'Failed to initialize AudioWorklet Live session.'
      );
      setLiveStatus('error');
      triggerHaptic('error');
      stopLiveSession(true);
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = inputText.trim();
    if (!trimmed || busyAction) return;

    triggerHaptic('tap');

    // If Live Voice WebSocket is open and user is not forcing text-only order intent,
    // allow typing nudges directly into Live Voice OR route normal queries/orders via REST.
    const shouldRouteChat =
      routeMode === 'chat' || (routeMode === 'auto' && isQuestionPrompt(trimmed));

    setInputText('');
    if (shouldRouteChat) {
      await onAskCopilot(trimmed);
    } else {
      await onSubmitIntent(trimmed);
    }
  };

  const handleParchiUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    triggerHaptic('tap');
    try {
      const b64 = await blobToBase64(file);
      await onSubmitParchi(b64, file.type || 'image/jpeg', file.name);
    } finally {
      e.target.value = '';
    }
  };

  const handleSampleParchi = async () => {
    if (busyAction) return;
    triggerHaptic('tap');
    const res = await fetch('/assets/aistudio/image_206f28ef.png');
    const blob = await res.blob();
    const b64 = await blobToBase64(blob);
    await onSubmitParchi(b64, 'image/png', 'parchi_handwritten_van2.png');
  };

  const equalizerHeights = Array.from({ length: 12 }, (_, idx) => {
    const wave = Math.sin((idx + 1) * 0.85) * 0.5 + 0.5;
    const activeGain = liveStatus === 'live' ? Math.max(0.22, audioLevel * 1.35) : 0.12;
    return Math.round(6 + wave * 14 * activeGain);
  });

  return (
    <div
      data-testid="multimodal-composer"
      className="bg-white border border-slate-200 rounded-2xl shadow-lg p-2.5 sm:p-3 space-y-2"
    >
      {/* Live Voice Session Strip (only rendered when connecting, live, or errored) */}
      {(liveStatus !== 'idle' || liveError) && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-slate-50 border border-slate-200 text-xs">
          {liveError ? (
            <div className="flex items-center justify-between gap-2 w-full text-[#DC2626]">
              <div className="flex items-center gap-2 min-w-0">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span className="truncate font-medium">{liveError}</span>
              </div>
              <button
                type="button"
                onClick={() => {
                  setLiveError(null);
                  setLiveStatus('idle');
                }}
                aria-label="Dismiss voice error"
                className="p-1 rounded-md hover:bg-rose-100 text-[#DC2626] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          ) : (
            <>
              <div className="flex items-center gap-2.5 min-w-0">
                <span
                  className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full font-mono-tabular text-[10.5px] font-bold ${
                    liveStatus === 'live'
                      ? modelSpeaking
                        ? 'bg-sky-100 text-[#0369A1]'
                        : 'bg-emerald-100 text-[#047857]'
                      : 'bg-amber-100 text-[#B45309]'
                  }`}
                >
                  <Volume2 className="w-3 h-3" />
                  {liveStatus === 'connecting'
                    ? 'CONNECTING…'
                    : modelSpeaking
                      ? 'SPEAKING · 24kHz'
                      : 'LISTENING · 16kHz'}
                </span>

                <div className="hidden sm:flex items-center gap-0.5 h-5" aria-hidden="true">
                  {equalizerHeights.map((h, i) => (
                    <span
                      key={i}
                      style={{ height: `${h}px` }}
                      className="w-1 rounded-full bg-[#2563EB] transition-[height] duration-75"
                    />
                  ))}
                </div>

                <div className="hidden md:flex items-center gap-1">
                  {VOICE_PERSONAS.map((persona) => (
                    <button
                      key={persona}
                      type="button"
                      disabled={liveStatus === 'live'}
                      onClick={() => setVoicePersona(persona)}
                      className={`px-1.5 py-0.5 rounded text-[10px] font-semibold cursor-pointer disabled:opacity-60 ${
                        voicePersona === persona
                          ? 'bg-[#2563EB] text-white'
                          : 'bg-white border border-slate-200 text-slate-600'
                      }`}
                    >
                      {persona}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  onClick={() => setMicMuted((m) => !m)}
                  className={`h-7 px-2.5 rounded-lg border text-[11px] font-semibold inline-flex items-center gap-1 cursor-pointer ${
                    micMuted
                      ? 'bg-amber-50 border-amber-300 text-[#B45309]'
                      : 'bg-white border-slate-200 text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  {micMuted ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
                  <span>{micMuted ? 'Muted' : 'Mic On'}</span>
                </button>

                <button
                  type="button"
                  onClick={() => stopLiveSession()}
                  className="h-7 px-2.5 rounded-lg bg-[#DC2626] hover:bg-rose-700 text-white text-[11px] font-semibold inline-flex items-center gap-1 cursor-pointer"
                >
                  <PhoneOff className="w-3.5 h-3.5" />
                  <span>End Live</span>
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {/* Subtle Mode Pills + Hints */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-1">
        <div
          role="group"
          aria-label="Composer routing mode"
          className="inline-flex items-center gap-1 p-0.5 rounded-lg bg-slate-100"
        >
          {(
            [
              { id: 'auto', label: 'Smart Auto' },
              { id: 'intent', label: 'Dispatch Order' },
              { id: 'chat', label: 'Ask Copilot' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setRouteMode(tab.id)}
              className={`px-2 py-0.5 rounded-md text-[10.5px] font-semibold transition-colors cursor-pointer ${
                routeMode === tab.id
                  ? 'bg-white text-[#2563EB] shadow-2xs'
                  : 'text-slate-600 hover:text-[#0F172A]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <span className="hidden sm:inline font-mono-tabular text-[10.5px] text-slate-400">
          Voice persona: <strong className="text-slate-600">{voicePersona}</strong> · {language}
        </span>
      </div>

      {/* Main Composer Input Row */}
      <form onSubmit={(e) => void handleSubmit(e)} className="flex items-center gap-1.5 sm:gap-2">
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          onChange={(e) => void handleParchiUpload(e)}
          className="hidden"
          aria-label="Upload Snap-Parchi image"
        />

        <button
          type="button"
          disabled={busyAction}
          onClick={() => fileInputRef.current?.click()}
          title="Snap-Parchi Vision OCR (Upload image)"
          aria-label="Upload Snap-Parchi image"
          className="h-10 w-10 rounded-xl border border-slate-200 bg-slate-50 hover:bg-blue-50 hover:border-blue-300 hover:text-[#2563EB] text-slate-600 inline-flex items-center justify-center shrink-0 transition-colors cursor-pointer disabled:opacity-50"
        >
          <Camera className="w-4 h-4" />
        </button>

        <button
          type="button"
          disabled={busyAction}
          onClick={() => void handleSampleParchi()}
          title="Scan Sample Handwritten Parchi"
          aria-label="Scan Sample Handwritten Parchi"
          className="hidden sm:inline-flex h-10 w-10 rounded-xl border border-slate-200 bg-slate-50 hover:bg-blue-50 hover:border-blue-300 hover:text-[#2563EB] text-slate-600 items-center justify-center shrink-0 transition-colors cursor-pointer disabled:opacity-50"
        >
          <FileImage className="w-4 h-4" />
        </button>

        <input
          id="multimodal-composer-input"
          data-testid="multimodal-composer-input"
          type="text"
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
          placeholder="Speak or type any order, parchi, or ERP question in Hindi, Hinglish, or English..."
          className="flex-1 min-w-0 h-10 px-3 rounded-xl bg-slate-50/70 border border-slate-200 text-[13px] text-[#0F172A] placeholder:text-slate-400 focus:outline-none focus:bg-white focus:border-[#2563EB] focus:ring-2 focus:ring-blue-100 transition-all"
        />

        <button
          type="button"
          onClick={() => void startLiveSession()}
          title={liveStatus === 'live' ? 'Stop Gemini 2.5 Live Audio' : 'Start Gemini 2.5 Live Voice (16kHz/24kHz)'}
          aria-label={liveStatus === 'live' ? 'Stop Live Voice' : 'Start Live Voice Mic'}
          className={`h-10 px-3 rounded-xl font-semibold text-xs inline-flex items-center justify-center gap-1.5 shrink-0 transition-all cursor-pointer ${
            liveStatus === 'live'
              ? 'bg-[#059669] hover:bg-emerald-700 text-white shadow-xs'
              : liveStatus === 'connecting'
                ? 'bg-amber-500 text-white'
                : 'bg-blue-50 hover:bg-blue-100 text-[#2563EB] border border-blue-200'
          }`}
        >
          {liveStatus === 'connecting' ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : (
            <Mic className="w-4 h-4" />
          )}
          <span className="hidden md:inline whitespace-nowrap">
            {liveStatus === 'live' ? 'Live On' : 'Live Voice'}
          </span>
        </button>

        <button
          type="submit"
          disabled={busyAction || !inputText.trim()}
          aria-label="Send message or order"
          className="h-10 w-10 rounded-xl bg-[#2563EB] hover:bg-blue-700 disabled:bg-slate-200 disabled:text-slate-400 text-white inline-flex items-center justify-center shrink-0 transition-colors cursor-pointer disabled:cursor-not-allowed shadow-xs"
        >
          {busyAction ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
        </button>
      </form>
    </div>
  );
}
