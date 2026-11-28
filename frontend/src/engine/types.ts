export type ActiveView = 'dispatch' | 'ledger' | 'agent-ops' | 'architecture';

export type AuthMode = 'OFFLINE_DETERMINISTIC' | 'AI_STUDIO' | 'VERTEX_AI';

export type LanguageCode = 'HI' | 'HINGLISH' | 'EN';

export type SnrProfile = 'CLEAN' | 'STREET_65DB' | 'WAREHOUSE_75DB';

export type SampleRate = '16kHz' | '24kHz';

export type WorkflowState =
  | 'DRAFT'
  | 'VALIDATING'
  | 'DISAMBIGUATION_REQUIRED'
  | 'AWAITING_HITL_APPROVAL'
  | 'AWAITING_VOICE_CONFIRM'
  | 'COMMITTED'
  | 'REVERSED'
  | 'REJECTED'
  | 'EXPIRED';

export type CommsChannel = 'WHATSAPP' | 'SMS' | 'OWNER_DIGEST';

export type DemoPresetId = 'HERO_CREDIT_BREACH' | 'SHARMA_SHARDA_TIE' | 'VOICE_UNDO';

export type RecoveryPlanId = string;

export interface BackendAdjustedItem {
  sku_id: string;
  qty: number;
  normalized_unit: string;
}

export interface BackendRecoveryPlan {
  planCode: string;
  title: string;
  description: string;
  resolutionType: 'SPLIT_PAYMENT' | 'CAP_TO_CREDIT' | 'SWAP_SKU' | 'SWITCH_CASH' | 'DISAMBIGUATE';
  splitCreditInr: number;
  splitUpiInr: number;
  adjustedItems: BackendAdjustedItem[];
}

export interface OrderLineItem {
  sku: string;
  name: string;
  batchCode: string;
  unitLabel: string;
  units: number;
  packsPerUnit: number;
  totalPacks: number;
  ratePerPack: number;
  gstRate: number;
  taxableAmount: number;
  gstAmount: number;
  lineTotal: number;
}

export interface RiskAlert {
  id: string;
  label: string;
  severity: 'amber' | 'rose' | 'cyan';
  detail: string;
}

export interface DisambiguationCandidate {
  partyId: string;
  partyName: string;
  route: string;
  phoneticScore: number;
  memoryHit: boolean;
  availableHeadroom: number;
  overdueDays: number;
}

export interface DispatchOrder {
  id: string;
  sessionId: string;
  version: number;
  sha256: string;
  createdAt: string;
  updatedAt: string;
  partyId: string;
  partyName: string;
  route: string;
  memoryHit: boolean;
  state: WorkflowState;
  paymentMode: 'CREDIT' | 'UPI' | 'CASH' | 'SPLIT';
  transcript: Record<LanguageCode, string>;
  sourceChannel: 'VOICE' | 'SNAP_PARCHI' | 'TEXT_INTENT';
  parchiFilename?: string;
  items: OrderLineItem[];
  taxableTotal: number;
  gstTotal: number;
  grandTotal: number;
  creditPortion: number;
  upiPortion: number;
  creditHeadroomAtCheck: number;
  breachAmount: number;
  breachCode: string;
  activeHitlId?: string;
  hitlTtlSeconds: number;
  hitlExpired: boolean;
  supervisorActor?: string;
  riskAlerts: RiskAlert[];
  activeRecoveryPlan?: RecoveryPlanId;
  backendRecoveryPlans: BackendRecoveryPlan[];
  disambiguationCandidates?: DisambiguationCandidate[];
  reversalReason?: string;
  linkedPoId?: string;
}

export interface LedgerEntry {
  id: string;
  timestamp: string;
  orderId: string;
  partyId: string;
  partyName: string;
  entryType: 'DEBIT_DISPATCH' | 'CREDIT_UPI_SPLIT' | 'REVERSAL';
  debit: number;
  credit: number;
  runningBalance: number;
  status: 'COMMITTED' | 'REVERSED' | 'PENDING';
  sha256: string;
  note: string;
}

export interface PartyRecord {
  id: string;
  name: string;
  gstin: string;
  route: string;
  creditLimit: number;
  currentExposure: number;
  availableHeadroom: number;
  overdueDays: number;
  paymentMode: 'CREDIT' | 'UPI_INSTANT' | 'SPLIT';
  preferredLang: 'hi' | 'en';
  status: 'BREACH' | 'WATCH' | 'CLEAR';
}

export interface InventoryBatch {
  sku: string;
  name: string;
  hsn: string;
  batchCode: string;
  expiryDays: number;
  availablePacks: number;
  reservedPacks: number;
  reorderThreshold: number;
  unitCost: number;
  gstRate: number;
  fefoPriority: 'DISPATCH_FIRST' | 'NORMAL' | 'LOW_STOCK';
}

export interface AuditEvent {
  seq: number;
  id: string;
  timestamp: string;
  orderId: string;
  eventType: string;
  actor: string;
  status: 'COMMITTED' | 'PENDING' | 'REVERSED' | 'REJECTED' | 'INFO';
  summary: string;
  prevHash: string;
  hash: string;
}

export interface VendorPO {
  id: string;
  vendorName: string;
  sku: string;
  skuName: string;
  packs: number;
  cases: number;
  totalAmount: number;
  triggeredByOrderId: string;
  status: 'AWAITING_HITL_APPROVAL' | 'APPROVED' | 'REJECTED' | 'VOIDED_BY_REVERSAL';
  createdAt: string;
  sha256: string;
}

export interface PartyMemoryProfile {
  partyId: string;
  partyName: string;
  memoryHit: boolean;
  preferredRoute: string;
  paymentTerm: 'CREDIT' | 'UPI_INSTANT' | 'SPLIT';
  preferredLang: 'hi' | 'en';
  baselineTxCount: number;
  currentTxCount: number;
  unitMappings: string[];
  lastRecallConfidence: number;
  lastUpdated: string;
}

export interface LiveTelemetrySummary {
  ttfaMs: number;
  toolLatencyMs: number;
  costInr: number;
  manualBaselineInr: number;
  savingsPct: number;
  eventCount: number;
  walActive: boolean;
  liveModel: string;
}

export interface VaniOpsState {
  activeView: ActiveView;
  authMode: AuthMode;
  language: LanguageCode;
  snrProfile: SnrProfile;
  sampleRate: SampleRate;
  micActive: boolean;
  sessionId: string;
  activePreset: DemoPresetId | null;
  activeOrderId: string;
  orders: DispatchOrder[];
  ledger: LedgerEntry[];
  parties: PartyRecord[];
  inventory: InventoryBatch[];
  auditEvents: AuditEvent[];
  vendorPOs: VendorPO[];
  partyMemories: PartyMemoryProfile[];
  commsChannel: CommsChannel;
  telemetry: LiveTelemetrySummary;
}
