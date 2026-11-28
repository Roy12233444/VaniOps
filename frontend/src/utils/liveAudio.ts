import { DispatchOrder, VaniOpsState } from '../engine/types';
import { formatINR } from './formatters';

/**
 * Downsamples a Float32 PCM buffer from `sourceSampleRate` to `targetSampleRate`
 * (e.g., 48kHz browser mic -> 16kHz Gemini Live API input) using box-averaging.
 */
export function downsampleFloat32Buffer(
  buffer: Float32Array,
  sourceSampleRate: number,
  targetSampleRate: number
): Float32Array {
  if (
    targetSampleRate <= 0 ||
    sourceSampleRate <= 0 ||
    sourceSampleRate === targetSampleRate
  ) {
    return buffer;
  }
  const ratio = sourceSampleRate / targetSampleRate;
  const outputLength = Math.max(1, Math.round(buffer.length / ratio));
  const result = new Float32Array(outputLength);

  let offsetResult = 0;
  let offsetBuffer = 0;
  while (offsetResult < result.length) {
    const nextOffsetBuffer = Math.min(
      buffer.length,
      Math.round((offsetResult + 1) * ratio)
    );
    let accum = 0;
    let count = 0;
    for (let i = offsetBuffer; i < nextOffsetBuffer; i++) {
      accum += buffer[i];
      count++;
    }
    result[offsetResult] = count > 0 ? accum / count : 0;
    offsetResult++;
    offsetBuffer = nextOffsetBuffer;
  }
  return result;
}

/**
 * Encodes Float32 audio samples (-1..1) to 16-bit signed little-endian PCM base64.
 */
export function float32ToPcm16Base64(samples: Float32Array): string {
  const byteLength = samples.length * 2;
  const buffer = new ArrayBuffer(byteLength);
  const view = new DataView(buffer);

  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    const int16 = clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
    view.setInt16(i * 2, int16, true);
  }

  const bytes = new Uint8Array(buffer);
  let binary = '';
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const slice = bytes.subarray(i, i + chunkSize);
    binary += String.fromCharCode(...slice);
  }
  return btoa(binary);
}

/**
 * Decodes 16-bit signed little-endian PCM base64 (24kHz Gemini Live API output)
 * into a Float32Array suitable for Web Audio AudioBufferSourceNode playback.
 */
export function pcm16Base64ToFloat32(base64: string): Float32Array {
  const binary = atob(base64);
  const byteLength = binary.length - (binary.length % 2);
  const bytes = new Uint8Array(byteLength);
  for (let i = 0; i < byteLength; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  const view = new DataView(bytes.buffer);
  const sampleCount = byteLength / 2;
  const output = new Float32Array(sampleCount);

  for (let i = 0; i < sampleCount; i++) {
    const int16 = view.getInt16(i * 2, true);
    output[i] = int16 / 0x8000;
  }
  return output;
}

/**
 * Computes a normalized 0..1 audio level (RMS) for live voice visualizer bars.
 */
export function computeAudioRmsLevel(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sumSquares = 0;
  for (let i = 0; i < samples.length; i++) {
    sumSquares += samples[i] * samples[i];
  }
  const rms = Math.sqrt(sumSquares / samples.length);
  return Math.min(1, rms * 3.5);
}

/**
 * Builds a compact, accurate live ERP operational snapshot from VaniOpsState
 * so both the Gemini Chat Copilot and Gemini 3.8 Live Voice assistant answer
 * with live order, credit, FEFO, ledger, and PO data.
 */
export function buildVaniOpsContextSnapshot(
  state: VaniOpsState,
  activeOrder: DispatchOrder
): string {
  const pending = state.orders.filter(
    (o) =>
      o.state === 'AWAITING_HITL_APPROVAL' ||
      o.state === 'AWAITING_VOICE_CONFIRM' ||
      o.state === 'VALIDATING' ||
      o.state === 'DRAFT'
  );
  const committed = state.orders.filter((o) => o.state === 'COMMITTED');
  const reversed = state.orders.filter(
    (o) => o.state === 'REVERSED' || o.state === 'REJECTED'
  );

  const itemsText = activeOrder.items
    .map(
      (i) =>
        `${i.name} (${i.sku}, Batch ${i.batchCode}): ${i.units} ${i.unitLabel} = ${formatINR(i.lineTotal)} (GST ${(i.gstRate * 100).toFixed(0)}%)`
    )
    .join('; ');

  const riskText = activeOrder.riskAlerts
    .map((a) => `${a.label}: ${a.detail}`)
    .join(' | ');

  const inventoryText = state.inventory
    .map(
      (b) =>
        `${b.sku} ${b.name} Batch ${b.batchCode} (${b.availablePacks} avail, ${b.reservedPacks} reserved, expires in ${b.expiryDays}d, ${b.fefoPriority})`
    )
    .join('; ');

  const poText = state.vendorPOs
    .map(
      (po) =>
        `${po.id} ${po.vendorName} ${po.sku} ${po.packs} packs / ${po.cases} cases (${formatINR(po.totalAmount)}) [${po.status}]`
    )
    .join('; ');

  return [
    `Active View: ${state.activeView} | Auth Mode: ${state.authMode} | Language: ${state.language} | SNR: ${state.snrProfile}`,
    `Queue Summary: ${pending.length} Pending, ${committed.length} Committed, ${reversed.length} Reversed/Rejected (Total ${state.orders.length} orders)`,
    `Active Order: ${activeOrder.id} | State: ${activeOrder.state} | Party: ${activeOrder.partyName} (${activeOrder.partyId}) | Route: ${activeOrder.route} | Memory Hit: ${activeOrder.memoryHit}`,
    `Active Order Totals: Grand Total ${formatINR(activeOrder.grandTotal)} | Credit Portion ${formatINR(activeOrder.creditPortion)} | UPI Portion ${formatINR(activeOrder.upiPortion)} | Headroom ${formatINR(activeOrder.creditHeadroomAtCheck)} | Breach ${formatINR(activeOrder.breachAmount)} | HITL TTL ${activeOrder.hitlTtlSeconds}s`,
    `Active Order Items: ${itemsText}`,
    `RiskSentinel Alerts: ${riskText}`,
    `FEFO Inventory: ${inventoryText}`,
    `Agent 3 Vendor POs: ${poText}`,
    `Demo Supervisor Token for HITL override: SUP-4821`,
  ].join('\n');
}

