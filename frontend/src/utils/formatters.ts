import { SnrProfile } from '../engine/types';

export function formatINR(amount: number): string {
  const isNegative = amount < 0;
  const abs = Math.abs(amount);
  const formatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(abs);
  return `${isNegative ? '-' : ''}₹${formatted}`;
}

export function formatINRCompact(amount: number): string {
  const isNegative = amount < 0;
  const abs = Math.abs(amount);
  const hasDecimals = Math.abs(abs - Math.round(abs)) > 0.005;
  const formatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: hasDecimals ? 2 : 0,
    maximumFractionDigits: hasDecimals ? 2 : 0,
  }).format(abs);
  return `${isNegative ? '-' : ''}₹${formatted}`;
}

export function formatCountdown(seconds: number): string {
  const clamped = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function shortHash(hash: string): string {
  return hash ? hash.slice(0, 12) : '000000000000';
}

export function computePullProgress(
  deltaY: number,
  threshold = 60,
  maxPull = 88
): {
  pullOffset: number;
  progress: number;
  readyToRefresh: boolean;
} {
  if (deltaY <= 0) {
    return { pullOffset: 0, progress: 0, readyToRefresh: false };
  }
  const damped = maxPull * (1 - Math.exp(-deltaY / (threshold * 1.45)));
  const pullOffset = Number(Math.min(maxPull, Math.max(0, damped)).toFixed(1));
  const progress = Math.min(1, Number((pullOffset / threshold).toFixed(3)));
  return {
    pullOffset,
    progress,
    readyToRefresh: pullOffset >= threshold,
  };
}

export function getAcousticMetaForSnr(snr: SnrProfile): {
  vadLabel: string;
  asrConfidence: number;
  noiseDb: number;
} {
  switch (snr) {
    case 'CLEAN':
      return {
        vadLabel: 'Studio SNR 0dB',
        asrConfidence: 99.1,
        noiseDb: 28,
      };
    case 'STREET_65DB':
      return {
        vadLabel: 'RNNoise Active (65dB)',
        asrConfidence: 96.4,
        noiseDb: 65,
      };
    case 'WAREHOUSE_75DB':
      return {
        vadLabel: 'Beamform + RNNoise (75dB)',
        asrConfidence: 93.8,
        noiseDb: 75,
      };
  }
}
