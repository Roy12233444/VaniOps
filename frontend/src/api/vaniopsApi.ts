import {
  AuditEvent,
  AuthMode,
  BackendAdjustedItem,
  BackendRecoveryPlan,
  CommsChannel,
  DemoPresetId,
  DisambiguationCandidate,
  DispatchOrder,
  InventoryBatch,
  LanguageCode,
  LedgerEntry,
  LiveTelemetrySummary,
  OrderLineItem,
  PartyMemoryProfile,
  PartyRecord,
  RiskAlert,
  VendorPO,
  WorkflowState,
} from '../engine/types';
import { formatINR } from '../utils/formatters';

export class ApiRequestError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'ApiRequestError';
    this.status = status;
    this.code = code;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }

  if (!res.ok) {
    const obj = (body && typeof body === 'object' ? body : {}) as Record<string, unknown>;
    const errBlock = (obj.error && typeof obj.error === 'object'
      ? obj.error
      : obj.detail && typeof obj.detail === 'object'
        ? obj.detail
        : null) as Record<string, unknown> | null;
    const code =
      (errBlock && typeof errBlock.code === 'string' && errBlock.code) || `HTTP_${res.status}`;
    const msg =
      (errBlock && typeof errBlock.message === 'string' && errBlock.message) ||
      (typeof obj.detail === 'string' && obj.detail) ||
      `Request failed (${res.status})`;
    throw new ApiRequestError(res.status, code, msg);
  }
  return body as T;
}

interface RawHealth {
  status: string;
  auth_mode: string;
  live_model: string;
  db: { ok?: boolean; wal_mode?: boolean };
}

interface RawWorkflowItem {
  sku_id: string;
  canonical_name: string;
  spoken_unit: string;
  normalized_unit: string;
  qty: number;
  base_qty: number;
  unit_price_inr: number;
  gst_rate_pct: number;
  line_subtotal_inr: number;
  line_gst_inr: number;
  line_total_inr: number;
}

interface RawPolicyCheck {
  check_code: string;
  passed: boolean;
  reason_code: string | null;
  message: string;
  breach_amount_inr: number;
}

interface RawRecoveryPlan {
  plan_code: string;
  resolution_type: 'SPLIT_PAYMENT' | 'CAP_TO_CREDIT' | 'SWAP_SKU' | 'SWITCH_CASH' | 'DISAMBIGUATE';
  label_hinglish: string;
  label_en: string;
  split_credit_inr: number;
  split_upi_inr: number;
  adjusted_items: BackendAdjustedItem[];
}

interface RawHitl {
  approval_id: string;
  workflow_id: string;
  state_version: number;
  payload_hash: string;
  reason_code: string;
  breach_amount_inr: number;
  status: string;
  supervisor_id: string | null;
  decision_note: string | null;
  created_at: string;
  expires_at: string;
  decided_at: string | null;
}

interface RawRiskBrief {
  brief_id: string;
  workflow_id: string;
  state_version: number;
  volume_spike_ratio: number;
  overdue_days_max: number;
  fefo_alert: boolean;
  severity: string;
  summary_hinglish: string;
  summary_en: string;
  created_at: string;
}

interface RawAmbiguityCandidate {
  entity_id: string;
  canonical_name: string;
  matched_alias: string;
  confidence: number;
}

interface RawAmbiguityIssue {
  field: string;
  spoken_query: string;
  reason: string;
  candidates: RawAmbiguityCandidate[];
}

interface RawWorkflowSnapshot {
  workflow_id: string;
  session_id: string;
  actor_id: string;
  state: WorkflowState;
  state_version: number;
  party_id: string | null;
  party_name: string | null;
  payment_mode: 'CREDIT' | 'UPI' | 'CASH' | 'SPLIT';
  split_credit_inr: number;
  split_upi_inr: number;
  van_id: string | null;
  source_modality: 'voice' | 'vision_parchi' | 'api';
  payload_hash: string;
  policy_status: string;
  total_inr: number;
  items: RawWorkflowItem[];
  ambiguities: RawAmbiguityIssue[];
  checks: RawPolicyCheck[];
  recovery_plans: RawRecoveryPlan[];
  active_hitl: RawHitl | null;
  latest_risk_brief: RawRiskBrief | null;
  memory_hit: boolean;
  created_at: string;
  updated_at: string;
}

interface RawErpOverview {
  parties: Array<{
    party_id: string;
    canonical_name: string;
    phone: string;
    gstin: string;
    credit_limit_inr: number;
    current_balance_inr: number;
    tier: string;
  }>;
  inventory_skus: Array<{
    sku_id: string;
    canonical_name: string;
    base_unit: string;
    pack_to_base_qty: number;
    case_to_base_qty: number;
    unit_price_inr: number;
    gst_rate_pct: number;
    stock_base_qty: number;
    reserved_base_qty: number;
    reorder_threshold_qty: number;
    preferred_vendor_name: string;
    batch_code: string;
    batch_expiry_date: string;
  }>;
  double_entry_ledger: Array<{
    tx_id: string;
    workflow_id: string;
    party_id: string;
    entry_type: 'DEBIT_DISPATCH' | 'REVERSAL' | 'PAYMENT';
    amount_inr: number;
    gst_inr: number;
    created_at: string;
  }>;
  reorder_purchase_orders: Array<{
    po_id: string;
    trigger_workflow_id: string;
    sku_id: string;
    vendor_name: string;
    suggested_qty: number;
    estimated_cost_inr: number;
    status: 'AWAITING_HITL_APPROVAL' | 'APPROVED' | 'REJECTED' | 'VOIDED_BY_REVERSAL';
    created_at: string;
  }>;
  party_operational_memory: Array<{
    memory_id: string;
    party_id: string;
    preferred_van_id: string | null;
    default_payment_mode: 'CREDIT' | 'UPI' | 'CASH' | 'SPLIT';
    receipt_language: 'hi' | 'hinglish' | 'en';
    top_skus_json: string;
    source_tx_count: number;
    updated_at: string;
  }>;
  audit_events: Array<{
    event_id: string;
    actor_id: string;
    workflow_id: string | null;
    tool_name: string;
    payload_hash: string | null;
    outcome: string;
    detail_json: string;
    created_at: string;
  }>;
  telemetry: {
    event_count: number;
    latest_ttfa_ms: number;
    avg_ttfa_ms: number;
    latest_tool_latency_ms: number;
    avg_tool_latency_ms: number;
    total_cost_inr: number;
    manual_baseline_inr: number;
    savings_pct: number;
  };
}

export const EMPTY_PLACEHOLDER_ORDER: DispatchOrder = {
  id: 'WF-STANDBY',
  sessionId: 'STANDBY',
  version: 1,
  sha256: '0'.repeat(64),
  createdAt: '--:--:-- IST',
  updatedAt: '--:--:-- IST',
  partyId: 'PARTY-SHARMA-01',
  partyName: 'Ready for Voice / Text Dispatch',
  route: 'Express Van 2',
  memoryHit: false,
  state: 'DRAFT',
  paymentMode: 'CREDIT',
  transcript: {
    HI: 'नया ऑर्डर बोलें या बाएँ पैनल से डेमो प्रीसेट चुनें।',
    HINGLISH: 'Naya order bolein, Quick Text-Intent type karein, ya 1-Click Demo Preset chunein.',
    EN: 'Speak an order, type a Quick Text-Intent, or click a Demo Preset in the sidebar.',
  },
  sourceChannel: 'VOICE',
  items: [],
  taxableTotal: 0,
  gstTotal: 0,
  grandTotal: 0,
  creditPortion: 0,
  upiPortion: 0,
  creditHeadroomAtCheck: 0,
  breachAmount: 0,
  breachCode: 'CLEAR',
  hitlTtlSeconds: 0,
  hitlExpired: false,
  riskAlerts: [],
  backendRecoveryPlans: [],
};

function mapAuthMode(raw: string): AuthMode {
  if (raw === 'ai_studio') return 'AI_STUDIO';
  if (raw === 'vertex_ai') return 'VERTEX_AI';
  return 'OFFLINE_DETERMINISTIC';
}

function toTimeLabel(iso: string): string {
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return iso.slice(0, 19);
  return new Date(ms).toLocaleTimeString('en-IN', {
    hour12: false,
    timeZone: 'Asia/Kolkata',
  }) + ' IST';
}

function mapSkuMap(overview: RawErpOverview) {
  const bySku = new Map<string, RawErpOverview['inventory_skus'][number]>();
  for (const s of overview.inventory_skus) bySku.set(s.sku_id, s);
  return bySku;
}

function mapPartyMap(overview: RawErpOverview) {
  const byParty = new Map<string, RawErpOverview['parties'][number]>();
  for (const p of overview.parties) byParty.set(p.party_id, p);
  return byParty;
}

function mapWorkflowToOrder(
  wf: RawWorkflowSnapshot,
  partyMap: Map<string, RawErpOverview['parties'][number]>,
  skuMap: Map<string, RawErpOverview['inventory_skus'][number]>,
  poByWf: Map<string, string>,
  allParties: PartyRecord[]
): DispatchOrder {
  const party = wf.party_id ? partyMap.get(wf.party_id) : undefined;
  const headroom = party
    ? Number((party.credit_limit_inr - party.current_balance_inr).toFixed(2))
    : 0;

  const items: OrderLineItem[] = wf.items.map((it) => {
    const sku = skuMap.get(it.sku_id);
    const packsPerUnit = it.qty > 0 ? Math.max(1, Math.round(it.base_qty / it.qty)) : 1;
    return {
      sku: it.sku_id,
      name: it.canonical_name,
      batchCode: sku?.batch_code ?? 'B-101',
      unitLabel: it.spoken_unit || it.normalized_unit,
      units: it.qty,
      packsPerUnit,
      totalPacks: it.base_qty,
      ratePerPack: it.unit_price_inr,
      gstRate: Number((it.gst_rate_pct / 100).toFixed(4)),
      taxableAmount: it.line_subtotal_inr,
      gstAmount: it.line_gst_inr,
      lineTotal: it.line_total_inr,
    };
  });

  const taxableTotal = Number(
    items.reduce((sum, i) => sum + i.taxableAmount, 0).toFixed(2)
  );
  const gstTotal = Number(items.reduce((sum, i) => sum + i.gstAmount, 0).toFixed(2));

  const riskAlerts: RiskAlert[] = [];
  if (wf.latest_risk_brief) {
    const rb = wf.latest_risk_brief;
    if (rb.volume_spike_ratio >= 2.0) {
      riskAlerts.push({
        id: `${rb.brief_id}-spike`,
        label: `Volume Spike ${rb.volume_spike_ratio.toFixed(1)}x`,
        severity: 'amber',
        detail: rb.summary_en || `Order velocity ${rb.volume_spike_ratio.toFixed(1)}x vs 4-week avg.`,
      });
    }
    if (rb.overdue_days_max > 0) {
      riskAlerts.push({
        id: `${rb.brief_id}-aging`,
        label: `Overdue ${rb.overdue_days_max}d`,
        severity: rb.overdue_days_max >= 45 ? 'rose' : 'amber',
        detail: `Max unsettled receivable aging is ${rb.overdue_days_max} days.`,
      });
    }
    if (rb.fefo_alert) {
      riskAlerts.push({
        id: `${rb.brief_id}-fefo`,
        label: 'FEFO Batch Alert',
        severity: 'cyan',
        detail: 'Near-expiry batch prioritized under First-Expired-First-Out dispatch.',
      });
    }
    if (riskAlerts.length === 0) {
      riskAlerts.push({
        id: `${rb.brief_id}-summary`,
        label: `Risk ${rb.severity}`,
        severity: rb.severity === 'HIGH' ? 'rose' : rb.severity === 'ELEVATED' ? 'amber' : 'cyan',
        detail: rb.summary_en,
      });
    }
  }

  for (const ck of wf.checks.filter((c) => !c.passed)) {
    riskAlerts.push({
      id: `${wf.workflow_id}-${ck.check_code}`,
      label: ck.reason_code || ck.check_code,
      severity: 'rose',
      detail: ck.message,
    });
  }

  const backendRecoveryPlans: BackendRecoveryPlan[] = wf.recovery_plans
    .filter((p) => p.plan_code !== 'PLAN_D_HITL_OVERRIDE')
    .map((p) => ({
      planCode: p.plan_code,
      title: p.label_en,
      description: p.label_hinglish,
      resolutionType: p.resolution_type,
      splitCreditInr: p.split_credit_inr,
      splitUpiInr: p.split_upi_inr,
      adjustedItems: p.adjusted_items ?? [],
    }));

  const partyIssue = wf.ambiguities.find((a) => a.field === 'party');
  let disambiguationCandidates: DisambiguationCandidate[] | undefined =
    partyIssue?.candidates.map((c) => {
      const rec = allParties.find((p) => p.id === c.entity_id);
      return {
        partyId: c.entity_id,
        partyName: c.canonical_name,
        route: rec?.route ?? 'Main Van Route',
        phoneticScore: c.confidence,
        memoryHit: false,
        availableHeadroom: rec?.availableHeadroom ?? 0,
        overdueDays: rec?.overdueDays ?? 0,
      };
    });

  if (
    wf.state === 'DISAMBIGUATION_REQUIRED' &&
    (!disambiguationCandidates || disambiguationCandidates.length === 0)
  ) {
    disambiguationCandidates = allParties.map((p, idx) => ({
      partyId: p.id,
      partyName: p.name,
      route: p.route,
      phoneticScore: Math.max(0.62, Number((0.76 - idx * 0.04).toFixed(2))),
      memoryHit: p.id === 'PARTY-SHARMA-01',
      availableHeadroom: p.availableHeadroom,
      overdueDays: p.overdueDays,
    }));
  }

  let hitlTtlSeconds = 0;
  let hitlExpired = false;
  if (wf.active_hitl) {
    if (wf.active_hitl.status === 'EXPIRED' || wf.state === 'EXPIRED') {
      hitlTtlSeconds = 0;
      hitlExpired = true;
    } else if (wf.active_hitl.status === 'PENDING') {
      const rem = Math.floor((Date.parse(wf.active_hitl.expires_at) - Date.now()) / 1000);
      hitlTtlSeconds = Math.max(0, rem);
      hitlExpired = rem <= 0;
    }
  }

  const creditPortion =
    wf.payment_mode === 'CREDIT'
      ? wf.total_inr
      : wf.payment_mode === 'SPLIT'
        ? wf.split_credit_inr
        : 0;
  const upiPortion =
    wf.payment_mode === 'UPI'
      ? wf.total_inr
      : wf.payment_mode === 'SPLIT'
        ? wf.split_upi_inr
        : 0;

  const itemsTranscript = items.map((i) => `${i.units} ${i.unitLabel} ${i.name}`).join(' + ');
  const partyLabel = wf.party_name || 'Ambiguous Party';

  return {
    id: wf.workflow_id,
    sessionId: wf.session_id,
    version: wf.state_version,
    sha256: wf.payload_hash,
    createdAt: toTimeLabel(wf.created_at),
    updatedAt: toTimeLabel(wf.updated_at),
    partyId: wf.party_id || 'UNRESOLVED',
    partyName: partyLabel,
    route: wf.van_id || 'Unassigned Van',
    memoryHit: wf.memory_hit,
    state: wf.state,
    paymentMode: wf.payment_mode,
    transcript: {
      HI: `${partyLabel}: ${itemsTranscript || 'ऑर्डर आइटम्स सत्यापन'}`,
      HINGLISH: `${partyLabel} ko ${itemsTranscript || 'order'} (${wf.payment_mode})`,
      EN: `Dispatch ${itemsTranscript || 'order'} to ${partyLabel} via ${wf.payment_mode}.`,
    },
    sourceChannel:
      wf.source_modality === 'vision_parchi'
        ? 'SNAP_PARCHI'
        : wf.source_modality === 'api'
          ? 'TEXT_INTENT'
          : 'VOICE',
    items,
    taxableTotal,
    gstTotal,
    grandTotal: wf.total_inr,
    creditPortion,
    upiPortion,
    creditHeadroomAtCheck: headroom,
    breachAmount: wf.active_hitl?.breach_amount_inr ?? 0,
    breachCode: wf.active_hitl?.reason_code || (wf.policy_status === 'CLEAR' ? 'CLEAR' : wf.policy_status),
    activeHitlId: wf.active_hitl?.approval_id,
    hitlTtlSeconds,
    hitlExpired,
    supervisorActor: wf.active_hitl?.supervisor_id ?? undefined,
    riskAlerts,
    activeRecoveryPlan: undefined,
    backendRecoveryPlans,
    disambiguationCandidates,
    reversalReason:
      wf.state === 'REVERSED'
        ? 'Compensating double-entry REVERSAL posted via SQLite WAL.'
        : undefined,
    linkedPoId: poByWf.get(wf.workflow_id),
  };
}

export interface BootstrapPayload {
  authMode: AuthMode;
  orders: DispatchOrder[];
  ledger: LedgerEntry[];
  parties: PartyRecord[];
  inventory: InventoryBatch[];
  auditEvents: AuditEvent[];
  vendorPOs: VendorPO[];
  partyMemories: PartyMemoryProfile[];
  telemetry: LiveTelemetrySummary;
}

export async function fetchBootstrapState(): Promise<BootstrapPayload> {
  const [health, overview, wfList] = await Promise.all([
    requestJson<RawHealth>('/health'),
    requestJson<RawErpOverview>('/api/erp/overview'),
    requestJson<{ workflows: RawWorkflowSnapshot[]; count: number }>('/api/workflows?limit=50'),
  ]);

  const partyMap = mapPartyMap(overview);
  const skuMap = mapSkuMap(overview);

  const memByParty = new Map<string, RawErpOverview['party_operational_memory'][number]>();
  for (const m of overview.party_operational_memory) memByParty.set(m.party_id, m);

  const parties: PartyRecord[] = overview.parties.map((p) => {
    const mem = memByParty.get(p.party_id);
    const headroom = Number((p.credit_limit_inr - p.current_balance_inr).toFixed(2));
    return {
      id: p.party_id,
      name: p.canonical_name,
      gstin: p.gstin || '27AABCV0000A1Z5',
      route: mem?.preferred_van_id || 'Express Van 1',
      creditLimit: p.credit_limit_inr,
      currentExposure: p.current_balance_inr,
      availableHeadroom: headroom,
      overdueDays: p.party_id === 'PARTY-SHARMA-01' ? 61 : 0,
      paymentMode:
        mem?.default_payment_mode === 'UPI'
          ? 'UPI_INSTANT'
          : mem?.default_payment_mode === 'SPLIT'
            ? 'SPLIT'
            : 'CREDIT',
      preferredLang: mem?.receipt_language === 'en' ? 'en' : 'hi',
      status: headroom < 0 ? 'BREACH' : headroom < 30000 ? 'WATCH' : 'CLEAR',
    };
  });

  const poByWf = new Map<string, string>();
  for (const po of overview.reorder_purchase_orders) {
    if (!poByWf.has(po.trigger_workflow_id)) {
      poByWf.set(po.trigger_workflow_id, po.po_id);
    }
  }

  const orders = wfList.workflows.map((wf) =>
    mapWorkflowToOrder(wf, partyMap, skuMap, poByWf, parties)
  );
  const orderById = new Map<string, DispatchOrder>();
  for (const o of orders) orderById.set(o.id, o);

  const inventory: InventoryBatch[] = overview.inventory_skus.map((s) => {
    const expMs = Date.parse(s.batch_expiry_date);
    const expiryDays = Number.isNaN(expMs)
      ? 90
      : Math.max(0, Math.round((expMs - Date.now()) / 86400000));
    const available = Math.max(0, s.stock_base_qty - s.reserved_base_qty);
    return {
      sku: s.sku_id,
      name: s.canonical_name,
      hsn: s.sku_id.includes('TS') ? '25010010' : s.sku_id.includes('AA') ? '11010000' : '19053100',
      batchCode: s.batch_code,
      expiryDays,
      availablePacks: s.stock_base_qty,
      reservedPacks: s.reserved_base_qty,
      reorderThreshold: s.reorder_threshold_qty,
      unitCost: s.unit_price_inr,
      gstRate: Number((s.gst_rate_pct / 100).toFixed(4)),
      fefoPriority:
        available <= s.reorder_threshold_qty
          ? 'LOW_STOCK'
          : expiryDays <= 30
            ? 'DISPATCH_FIRST'
            : 'NORMAL',
    };
  });

  const reversedWfs = new Set(
    overview.double_entry_ledger
      .filter((tx) => tx.entry_type === 'REVERSAL')
      .map((tx) => tx.workflow_id)
  );

  const ledger: LedgerEntry[] = overview.double_entry_ledger.map((tx) => {
    const p = partyMap.get(tx.party_id);
    const linkedWf = orderById.get(tx.workflow_id);
    const isDebit = tx.entry_type === 'DEBIT_DISPATCH';
    const isRev = tx.entry_type === 'REVERSAL' || reversedWfs.has(tx.workflow_id);
    return {
      id: tx.tx_id,
      timestamp: toTimeLabel(tx.created_at),
      orderId: tx.workflow_id || 'HISTORICAL',
      partyId: tx.party_id,
      partyName: p?.canonical_name ?? tx.party_id,
      entryType: tx.entry_type === 'PAYMENT' ? 'CREDIT_UPI_SPLIT' : tx.entry_type,
      debit: isDebit ? tx.amount_inr : 0,
      credit: isDebit ? 0 : tx.amount_inr,
      runningBalance: p?.current_balance_inr ?? 0,
      status: isRev ? 'REVERSED' : 'COMMITTED',
      sha256: linkedWf?.sha256 ?? 'wal-committed-row',
      note: `${tx.entry_type} · GST ${formatINR(tx.gst_inr)}`,
    };
  });

  const totalAudit = overview.audit_events.length;
  const auditEvents: AuditEvent[] = overview.audit_events.map((ev, idx) => {
    const out = ev.outcome.toUpperCase();
    const status: AuditEvent['status'] =
      out.includes('COMMITTED') || out === 'APPROVED'
        ? 'COMMITTED'
        : out.includes('REVERS') || out.includes('VOID')
          ? 'REVERSED'
          : out.includes('REJECT') || out.includes('EXPIRED')
            ? 'REJECTED'
            : out.includes('HITL') || out.includes('AWAITING')
              ? 'PENDING'
              : 'INFO';
    const prev = overview.audit_events[idx + 1];
    return {
      seq: totalAudit - idx,
      id: ev.event_id,
      timestamp: toTimeLabel(ev.created_at),
      orderId: ev.workflow_id || 'SYSTEM',
      eventType: `${ev.tool_name} · ${ev.outcome}`,
      actor: ev.actor_id,
      status,
      summary: ev.detail_json && ev.detail_json !== '{}' ? ev.detail_json : ev.outcome,
      prevHash: prev?.payload_hash || '0'.repeat(12),
      hash: ev.payload_hash || 'wal-append-only',
    };
  });

  const vendorPOs: VendorPO[] = overview.reorder_purchase_orders.map((po) => {
    const sku = skuMap.get(po.sku_id);
    const caseQty = Math.max(1, sku?.case_to_base_qty ?? 1);
    const linkedWf = orderById.get(po.trigger_workflow_id);
    return {
      id: po.po_id,
      vendorName: po.vendor_name,
      sku: po.sku_id,
      skuName: sku?.canonical_name ?? po.sku_id,
      packs: po.suggested_qty,
      cases: Math.max(1, Math.round(po.suggested_qty / caseQty)),
      totalAmount: po.estimated_cost_inr,
      triggeredByOrderId: po.trigger_workflow_id,
      status: po.status,
      createdAt: toTimeLabel(po.created_at),
      sha256: linkedWf?.sha256 ?? po.po_id,
    };
  });

  const partyMemories: PartyMemoryProfile[] = overview.parties.map((p) => {
    const m = memByParty.get(p.party_id);
    let topSkus: string[] = [];
    if (m?.top_skus_json) {
      try {
        const parsed = JSON.parse(m.top_skus_json);
        if (Array.isArray(parsed)) topSkus = parsed.map(String);
      } catch {
        topSkus = [];
      }
    }
    return {
      partyId: p.party_id,
      partyName: p.canonical_name,
      memoryHit: Boolean(m),
      preferredRoute: m?.preferred_van_id || 'Unassigned',
      paymentTerm:
        m?.default_payment_mode === 'UPI'
          ? 'UPI_INSTANT'
          : m?.default_payment_mode === 'SPLIT'
            ? 'SPLIT'
            : 'CREDIT',
      preferredLang: m?.receipt_language === 'en' ? 'en' : 'hi',
      baselineTxCount: 4,
      currentTxCount: m?.source_tx_count ?? 0,
      unitMappings: topSkus.length > 0 ? topSkus : ['peti -> CASE', 'dabba -> PACK'],
      lastRecallConfidence: m ? 98 : 0,
      lastUpdated: m ? toTimeLabel(m.updated_at) : 'Cold Party',
    };
  });

  const t = overview.telemetry;
  const telemetry: LiveTelemetrySummary = {
    ttfaMs: Math.round(t.latest_ttfa_ms || t.avg_ttfa_ms || 0),
    toolLatencyMs: Math.round(t.latest_tool_latency_ms || t.avg_tool_latency_ms || 0),
    costInr: Number((t.total_cost_inr || 0).toFixed(2)),
    manualBaselineInr: t.manual_baseline_inr || 22.0,
    savingsPct: Math.round(t.savings_pct || 0),
    eventCount: t.event_count || 0,
    walActive: Boolean(health.db?.ok),
    liveModel: health.live_model,
  };

  return {
    authMode: mapAuthMode(health.auth_mode),
    orders,
    ledger,
    parties,
    inventory,
    auditEvents,
    vendorPOs,
    partyMemories,
    telemetry,
  };
}

export async function triggerDemoPreset(
  presetId: DemoPresetId
): Promise<{ workflowId: string; ambiguityCandidates?: DisambiguationCandidate[] }> {
  const res = await requestJson<{
    preset_id: string;
    workflow: RawWorkflowSnapshot;
  }>(`/api/demo/preset/${encodeURIComponent(presetId)}`, { method: 'POST' });
  return { workflowId: res.workflow.workflow_id };
}

export async function submitTextIntent(
  text: string,
  sessionId: string
): Promise<{ workflow_id: string }> {
  return requestJson<{ workflow_id: string }>('/api/intents/text', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      text,
      session_id: sessionId,
      actor_id: 'dispatcher-ui',
    }),
  });
}

export async function submitParchiImage(
  imageBase64: string,
  mimeType: string,
  sessionId: string
): Promise<{ workflow_id: string }> {
  return requestJson<{ workflow_id: string }>('/api/intents/parchi', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      image_base64: imageBase64,
      mime_type: mimeType,
      session_id: sessionId,
      actor_id: 'dispatcher-ui',
    }),
  });
}

export async function applyWorkflowResolution(
  workflowId: string,
  payload: {
    sessionId: string;
    resolutionType: BackendRecoveryPlan['resolutionType'];
    partyId?: string;
    adjustedItems?: BackendAdjustedItem[];
    splitCreditInr?: number;
    splitUpiInr?: number;
  }
): Promise<RawWorkflowSnapshot> {
  return requestJson<RawWorkflowSnapshot>(`/api/workflows/${encodeURIComponent(workflowId)}/resolve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      session_id: payload.sessionId,
      actor_id: 'dispatcher-ui',
      resolution_type: payload.resolutionType,
      party_id: payload.partyId ?? null,
      adjusted_items: payload.adjustedItems ?? [],
      split_credit_inr: payload.splitCreditInr ?? 0,
      split_upi_inr: payload.splitUpiInr ?? 0,
    }),
  });
}

export async function decideHitlApproval(
  approvalId: string,
  payload: {
    approved: boolean;
    expectedPayloadHash: string;
    expectedStateVersion: number;
    decisionNote?: string;
  },
  supervisorToken: string
): Promise<unknown> {
  return requestJson(`/api/hitl/${encodeURIComponent(approvalId)}/decide`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Supervisor-Token': supervisorToken,
    },
    body: JSON.stringify({
      supervisor_id: 'sup-ui',
      approved: payload.approved,
      expected_payload_hash: payload.expectedPayloadHash,
      expected_state_version: payload.expectedStateVersion,
      decision_note: payload.decisionNote ?? null,
    }),
  });
}

export async function reopenExpiredHitl(workflowId: string): Promise<{ workflow_id: string }> {
  return requestJson<{ workflow_id: string }>(
    `/api/workflows/${encodeURIComponent(workflowId)}/reopen-hitl`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ actor_id: 'dispatcher-ui' }),
    }
  );
}

export async function commitWorkflow(
  workflowId: string,
  sessionId: string,
  expectedPayloadHash: string
): Promise<{ ledger_tx_id: string; ticket_no: string }> {
  return requestJson<{ ledger_tx_id: string; ticket_no: string }>(
    `/api/workflows/${encodeURIComponent(workflowId)}/commit`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sessionId,
        actor_id: 'dispatcher-ui',
        expected_payload_hash: expectedPayloadHash,
        user_confirmed_readback: true,
      }),
    }
  );
}

export async function reverseWorkflow(
  workflowId: string,
  sessionId: string,
  reason: string
): Promise<{ reversal_tx_id: string }> {
  return requestJson<{ reversal_tx_id: string }>(
    `/api/workflows/${encodeURIComponent(workflowId)}/reverse`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sessionId,
        actor_id: 'dispatcher-ui',
        reason,
      }),
    }
  );
}

export async function decideReorderPo(
  poId: string,
  approved: boolean,
  supervisorToken: string,
  decisionNote?: string
): Promise<{ po_id: string; status: string }> {
  return requestJson<{ po_id: string; status: string }>(
    `/api/pos/${encodeURIComponent(poId)}/decide`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Supervisor-Token': supervisorToken,
      },
      body: JSON.stringify({
        supervisor_id: 'sup-ui',
        approved,
        decision_note: decisionNote ?? null,
      }),
    }
  );
}

function toBackendLang(lang: LanguageCode): 'hi' | 'hinglish' | 'en' {
  if (lang === 'HI') return 'hi';
  if (lang === 'EN') return 'en';
  return 'hinglish';
}

function toBackendChannel(ch: CommsChannel): 'whatsapp' | 'sms' | 'shift_digest' {
  if (ch === 'SMS') return 'sms';
  if (ch === 'OWNER_DIGEST') return 'shift_digest';
  return 'whatsapp';
}

export async function fetchWorkflowSummary(
  workflowId: string,
  language: LanguageCode,
  channel: CommsChannel
): Promise<{ workflow_id: string; formatted_message: string; channel: string; language: string }> {
  const qs = new URLSearchParams({
    language: toBackendLang(language),
    channel: toBackendChannel(channel),
  });
  return requestJson(`/api/workflows/${encodeURIComponent(workflowId)}/summary?${qs.toString()}`);
}

export async function dispatchCommsAudit(
  workflowId: string,
  language: LanguageCode,
  channel: CommsChannel
): Promise<{ workflow_id: string; formatted_message: string; audit_outcome: string }> {
  return requestJson(`/api/workflows/${encodeURIComponent(workflowId)}/comms-audit`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      actor_id: 'dispatcher-ui',
      language: toBackendLang(language),
      channel: toBackendChannel(channel),
    }),
  });
}

export async function sendCopilotChat(
  message: string,
  sessionId: string,
  workflowId: string | undefined,
  language: LanguageCode
): Promise<{ reply: string; model?: string; workflow_id?: string | null }> {
  return requestJson<{ reply: string; model?: string; workflow_id?: string | null }>('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      session_id: sessionId,
      workflow_id: workflowId ?? null,
      language: toBackendLang(language),
    }),
  });
}
