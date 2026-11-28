import {
  AuditEvent,
  DispatchOrder,
  InventoryBatch,
  LedgerEntry,
  PartyRecord,
} from '../engine/types';

export type LedgerStatusFilter = 'ALL' | 'PENDING' | 'COMMITTED' | 'REVERSED' | 'REJECTED';

export interface VaultOrderIndex {
  byOrderId: Map<string, DispatchOrder>;
  ordersByPartyId: Map<string, DispatchOrder[]>;
  ordersBySku: Map<string, DispatchOrder[]>;
}

/**
 * Builds cross-reference maps from orders so global vault search
 * seamlessly matches Order IDs, Party Names, and SKU Codes across all 4 tabs.
 */
export function buildVaultOrderIndex(orders: DispatchOrder[]): VaultOrderIndex {
  const byOrderId = new Map<string, DispatchOrder>();
  const ordersByPartyId = new Map<string, DispatchOrder[]>();
  const ordersBySku = new Map<string, DispatchOrder[]>();

  for (const order of orders) {
    byOrderId.set(order.id, order);

    const partyOrders = ordersByPartyId.get(order.partyId) ?? [];
    partyOrders.push(order);
    ordersByPartyId.set(order.partyId, partyOrders);

    for (const item of order.items) {
      const skuOrders = ordersBySku.get(item.sku) ?? [];
      skuOrders.push(order);
      ordersBySku.set(item.sku, skuOrders);
    }
  }

  return { byOrderId, ordersByPartyId, ordersBySku };
}

function orderMatchesQuery(order: DispatchOrder | undefined, q: string): boolean {
  if (!order) return false;
  if (
    order.id.toLowerCase().includes(q) ||
    order.partyId.toLowerCase().includes(q) ||
    order.partyName.toLowerCase().includes(q) ||
    order.sha256.toLowerCase().includes(q)
  ) {
    return true;
  }
  return order.items.some(
    (item) =>
      item.sku.toLowerCase().includes(q) ||
      item.name.toLowerCase().includes(q) ||
      item.batchCode.toLowerCase().includes(q)
  );
}

function ledgerRowMatchesToken(
  row: LedgerEntry,
  token: string,
  index: VaultOrderIndex
): boolean {
  if (
    row.id.toLowerCase().includes(token) ||
    row.orderId.toLowerCase().includes(token) ||
    row.partyId.toLowerCase().includes(token) ||
    row.partyName.toLowerCase().includes(token) ||
    row.entryType.toLowerCase().includes(token) ||
    row.status.toLowerCase().includes(token) ||
    row.note.toLowerCase().includes(token) ||
    row.sha256.toLowerCase().includes(token) ||
    row.timestamp.toLowerCase().includes(token) ||
    (row.debit > 0 && row.debit.toFixed(2).includes(token)) ||
    (row.credit > 0 && row.credit.toFixed(2).includes(token))
  ) {
    return true;
  }

  return orderMatchesQuery(index.byOrderId.get(row.orderId), token);
}

export function filterLedgerEntries(
  ledger: LedgerEntry[],
  statusFilter: LedgerStatusFilter,
  query: string,
  index: VaultOrderIndex
): LedgerEntry[] {
  const tokens = query
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);

  return ledger.filter((row) => {
    const matchesStatus =
      statusFilter === 'ALL' ||
      (statusFilter === 'REVERSED' &&
        (row.status === 'REVERSED' || row.entryType === 'REVERSAL')) ||
      row.status === statusFilter;

    if (!matchesStatus) return false;
    if (tokens.length === 0) return true;

    return tokens.every((token) => ledgerRowMatchesToken(row, token, index));
  });
}

export interface FilteredLedgerTotals {
  count: number;
  totalDebit: number;
  totalCredit: number;
  netExposureDelta: number;
}

export function computeFilteredLedgerTotals(
  rows: LedgerEntry[]
): FilteredLedgerTotals {
  let totalDebit = 0;
  let totalCredit = 0;
  for (const row of rows) {
    totalDebit += row.debit;
    totalCredit += row.credit;
  }
  return {
    count: rows.length,
    totalDebit: Math.round(totalDebit * 100) / 100,
    totalCredit: Math.round(totalCredit * 100) / 100,
    netExposureDelta: Math.round((totalDebit - totalCredit) * 100) / 100,
  };
}

function splitQueryTokens(query: string): string[] {
  return query
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
}

export function filterParties(
  parties: PartyRecord[],
  query: string,
  index: VaultOrderIndex
): PartyRecord[] {
  const tokens = splitQueryTokens(query);
  if (tokens.length === 0) return parties;

  return parties.filter((party) => {
    const relatedOrders = index.ordersByPartyId.get(party.id) ?? [];
    return tokens.every(
      (token) =>
        party.id.toLowerCase().includes(token) ||
        party.name.toLowerCase().includes(token) ||
        party.route.toLowerCase().includes(token) ||
        party.gstin.toLowerCase().includes(token) ||
        relatedOrders.some((o) => orderMatchesQuery(o, token))
    );
  });
}

export function filterInventoryBatches(
  inventory: InventoryBatch[],
  query: string,
  index: VaultOrderIndex
): InventoryBatch[] {
  const tokens = splitQueryTokens(query);
  if (tokens.length === 0) return inventory;

  return inventory.filter((batch) => {
    const relatedOrders = index.ordersBySku.get(batch.sku) ?? [];
    return tokens.every(
      (token) =>
        batch.sku.toLowerCase().includes(token) ||
        batch.name.toLowerCase().includes(token) ||
        batch.batchCode.toLowerCase().includes(token) ||
        batch.hsn.toLowerCase().includes(token) ||
        relatedOrders.some((o) => orderMatchesQuery(o, token))
    );
  });
}

export function filterAuditEvents(
  auditEvents: AuditEvent[],
  statusFilter: LedgerStatusFilter,
  query: string,
  index: VaultOrderIndex
): AuditEvent[] {
  const tokens = splitQueryTokens(query);
  return auditEvents.filter((ev) => {
    const matchesStatus = statusFilter === 'ALL' || ev.status === statusFilter;
    if (!matchesStatus) return false;
    if (tokens.length === 0) return true;

    const linkedOrder = index.byOrderId.get(ev.orderId);
    return tokens.every(
      (token) =>
        ev.id.toLowerCase().includes(token) ||
        ev.orderId.toLowerCase().includes(token) ||
        ev.eventType.toLowerCase().includes(token) ||
        ev.actor.toLowerCase().includes(token) ||
        ev.summary.toLowerCase().includes(token) ||
        ev.hash.toLowerCase().includes(token) ||
        ev.prevHash.toLowerCase().includes(token) ||
        orderMatchesQuery(linkedOrder, token)
    );
  });
}

/**
 * Escapes a single CSV field per RFC-4180 and neutralizes leading formula
 * characters so exported spreadsheets stay safe in Excel / Google Sheets.
 */
export function escapeCsvCell(raw: string | number): string {
  const str = String(raw);
  const safe = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str;
  if (/[",\r\n]/.test(safe)) {
    return `"${safe.replace(/"/g, '""')}"`;
  }
  return safe;
}

export function getSkusForOrder(
  orderId: string,
  index: VaultOrderIndex
): string[] {
  const order = index.byOrderId.get(orderId);
  if (!order) return [];
  return order.items.map((item) => item.sku);
}

/**
 * Serializes filtered double-entry ledger transactions into a UTF-8 BOM CSV
 * string ready for offline ERP/Tally reconciliation.
 */
export function buildLedgerCsv(
  rows: LedgerEntry[],
  index: VaultOrderIndex
): string {
  const headers = [
    'Ledger ID',
    'Timestamp',
    'Order ID',
    'Party ID',
    'Party Name',
    'SKU Codes',
    'Entry Type',
    'Debit (INR)',
    'Credit (INR)',
    'Running Balance (INR)',
    'Status',
    'Reconciliation Note',
    'SHA-256 Proof',
  ];

  const lines = [headers.map(escapeCsvCell).join(',')];

  for (const row of rows) {
    const skus = getSkusForOrder(row.orderId, index).join(' | ');
    const record = [
      row.id,
      row.timestamp,
      row.orderId,
      row.partyId,
      row.partyName,
      skus,
      row.entryType,
      row.debit.toFixed(2),
      row.credit.toFixed(2),
      row.runningBalance.toFixed(2),
      row.status,
      row.note,
      row.sha256,
    ];
    lines.push(record.map(escapeCsvCell).join(','));
  }

  return `\uFEFF${lines.join('\r\n')}\r\n`;
}

export function buildLedgerCsvFilename(
  statusFilter: LedgerStatusFilter,
  query: string,
  date: Date = new Date()
): string {
  const yyyy = date.getFullYear();
  const mm = String(date.getMonth() + 1).padStart(2, '0');
  const dd = String(date.getDate()).padStart(2, '0');
  const filterSlug =
    statusFilter === 'ALL' ? 'all' : statusFilter.toLowerCase();
  const querySlug = query
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 24);
  return querySlug
    ? `vaniops-ledger-${filterSlug}-${querySlug}-${yyyy}-${mm}-${dd}.csv`
    : `vaniops-ledger-${filterSlug}-${yyyy}-${mm}-${dd}.csv`;
}

const VAULT_SEARCH_STORAGE_KEY = 'vaniops.vault.searchQuery.v1';
let inMemoryVaultSearch = '';

export function loadPersistedVaultSearch(): string {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      const stored = window.sessionStorage.getItem(VAULT_SEARCH_STORAGE_KEY);
      if (stored !== null) {
        inMemoryVaultSearch = stored;
        return stored;
      }
    }
  } catch {
    // Fallback to in-memory persistence when storage is unavailable
  }
  return inMemoryVaultSearch;
}

export function savePersistedVaultSearch(query: string): void {
  inMemoryVaultSearch = query;
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      window.sessionStorage.setItem(VAULT_SEARCH_STORAGE_KEY, query);
    }
  } catch {
    // Keep in-memory persistence if sessionStorage is restricted
  }
}
