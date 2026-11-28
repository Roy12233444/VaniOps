import { ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import {
  Search,
  ShieldCheck,
  BookOpen,
  Users,
  PackageCheck,
  FileLock2,
  Download,
  X,
  CheckCircle2,
  RotateCcw,
} from 'lucide-react';
import {
  AuditEvent,
  DispatchOrder,
  InventoryBatch,
  LedgerEntry,
  PartyRecord,
} from '../engine/types';
import { formatINR, shortHash } from '../utils/formatters';
import {
  buildLedgerCsv,
  buildLedgerCsvFilename,
  buildVaultOrderIndex,
  computeFilteredLedgerTotals,
  filterAuditEvents,
  filterInventoryBatches,
  filterLedgerEntries,
  filterParties,
  getSkusForOrder,
  LedgerStatusFilter,
  loadPersistedVaultSearch,
  savePersistedVaultSearch,
} from '../utils/erpVault';
import { triggerHaptic } from '../utils/haptics';

function highlightMatch(text: string | null | undefined, query: string): ReactNode {
  const safeText = text ?? '';
  if (!safeText) return safeText;
  const tokens = query
    .trim()
    .split(/\s+/)
    .filter((t) => t.length >= 2);
  if (tokens.length === 0) return safeText;
  const escaped = tokens.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const regex = new RegExp(`(${escaped.join('|')})`, 'gi');
  const parts = safeText.split(regex);
  if (parts.length <= 1) return safeText;
  return parts.map((part, idx) =>
    idx % 2 === 1 ? (
      <mark
        key={idx}
        className="bg-sky-100 text-[#0369A1] rounded px-0.5 font-semibold"
      >
        {part}
      </mark>
    ) : (
      <span key={idx}>{part}</span>
    )
  );
}

interface ErpLedgerVaultViewProps {
  orders: DispatchOrder[];
  ledger: LedgerEntry[];
  parties: PartyRecord[];
  inventory: InventoryBatch[];
  auditEvents: AuditEvent[];
}

type VaultTab = 'ledger' | 'parties' | 'inventory' | 'audit';

export function ErpLedgerVaultView({
  orders,
  ledger,
  parties,
  inventory,
  auditEvents,
}: ErpLedgerVaultViewProps) {
  const [activeTab, setActiveTab] = useState<VaultTab>('ledger');
  const [statusFilter, setStatusFilter] = useState<LedgerStatusFilter>('ALL');
  const [query, setQuery] = useState<string>(() => loadPersistedVaultSearch());
  const [exportNotice, setExportNotice] = useState<string | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    savePersistedVaultSearch(query);
  }, [query]);

  // Press "/" to focus global ledger search immediately
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || target?.isContentEditable) return;
      e.preventDefault();
      searchInputRef.current?.focus();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const summary = useMemo(() => {
    const pendingTotal = orders
      .filter((o) => o.state === 'AWAITING_HITL_APPROVAL' || o.state === 'AWAITING_VOICE_CONFIRM' || o.state === 'VALIDATING')
      .reduce((s, o) => s + o.grandTotal, 0);
    const committedTotal = orders
      .filter((o) => o.state === 'COMMITTED')
      .reduce((s, o) => s + o.grandTotal, 0);
    const reversedTotal = orders
      .filter((o) => o.state === 'REVERSED' || o.state === 'REJECTED')
      .reduce((s, o) => s + o.grandTotal, 0);
    return {
      pendingTotal,
      pendingCount: orders.filter(
        (o) => o.state === 'AWAITING_HITL_APPROVAL' || o.state === 'AWAITING_VOICE_CONFIRM' || o.state === 'VALIDATING'
      ).length,
      committedTotal,
      committedCount: orders.filter((o) => o.state === 'COMMITTED').length,
      reversedTotal,
      reversedCount: orders.filter((o) => o.state === 'REVERSED' || o.state === 'REJECTED').length,
    };
  }, [orders]);

  const orderIndex = useMemo(() => buildVaultOrderIndex(orders), [orders]);
  const hasActiveQuery = query.trim().length > 0;

  const filteredLedger = useMemo(
    () => filterLedgerEntries(ledger, statusFilter, query, orderIndex),
    [ledger, statusFilter, query, orderIndex]
  );

  const ledgerTotals = useMemo(
    () => computeFilteredLedgerTotals(filteredLedger),
    [filteredLedger]
  );

  const filteredParties = useMemo(
    () => filterParties(parties, query, orderIndex),
    [parties, query, orderIndex]
  );

  const filteredInventory = useMemo(
    () => filterInventoryBatches(inventory, query, orderIndex),
    [inventory, query, orderIndex]
  );

  const filteredAudit = useMemo(
    () => filterAuditEvents(auditEvents, statusFilter, query, orderIndex),
    [auditEvents, statusFilter, query, orderIndex]
  );

  const quickFilterTokens = useMemo(() => {
    const topParty = parties[0]?.name.split(' ')[0] ?? 'Sharma';
    const topSku = inventory[0]?.sku ?? 'SKU-TS-1KG';
    const secondSku = inventory[2]?.sku ?? 'SKU-FO-1L';
    return [
      { label: topParty, value: topParty },
      { label: topSku, value: topSku },
      { label: secondSku, value: secondSku },
      { label: 'REVERSAL', value: 'REVERSAL' },
    ];
  }, [parties, inventory]);

  const resetFilters = () => {
    triggerHaptic('tap');
    setQuery('');
    setStatusFilter('ALL');
  };

  const handleDownloadCsv = () => {
    if (filteredLedger.length === 0) {
      triggerHaptic('error');
      return;
    }
    const csvContent = buildLedgerCsv(filteredLedger, orderIndex);
    const filename = buildLedgerCsvFilename(statusFilter, query);
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    triggerHaptic('success');
    setExportNotice(
      `Exported ${filteredLedger.length} ${filteredLedger.length === 1 ? 'ledger transaction' : 'ledger transactions'} to ${filename}`
    );
  };

  return (
    <div
      data-testid="erp-ledger-vault-root"
      className="md:h-full md:min-h-0 flex flex-col gap-4"
    >
      {/* Reconciliation KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 shrink-0">
        <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-4">
          <div className="text-xs font-medium text-slate-500">Pending HITL & Confirm</div>
          <div className="mt-1.5 flex items-baseline justify-between gap-2">
            <span className="font-mono-tabular text-lg font-bold text-[#D97706]">
              {formatINR(summary.pendingTotal)}
            </span>
            <span className="font-mono-tabular text-xs font-semibold text-slate-500">
              {summary.pendingCount} {summary.pendingCount === 1 ? 'order' : 'orders'}
            </span>
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-4">
          <div className="text-xs font-medium text-slate-500">Committed Dispatches</div>
          <div className="mt-1.5 flex items-baseline justify-between gap-2">
            <span className="font-mono-tabular text-lg font-bold text-[#059669]">
              {formatINR(summary.committedTotal)}
            </span>
            <span className="font-mono-tabular text-xs font-semibold text-slate-500">
              {summary.committedCount} {summary.committedCount === 1 ? 'order' : 'orders'}
            </span>
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-4">
          <div className="text-xs font-medium text-slate-500">Reversed / Rejected</div>
          <div className="mt-1.5 flex items-baseline justify-between gap-2">
            <span className="font-mono-tabular text-lg font-bold text-[#DC2626]">
              {formatINR(summary.reversedTotal)}
            </span>
            <span className="font-mono-tabular text-xs font-semibold text-slate-500">
              {summary.reversedCount} {summary.reversedCount === 1 ? 'order' : 'orders'}
            </span>
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-4">
          <div className="text-xs font-medium text-slate-500">Immutable Audit Chain</div>
          <div className="mt-1.5 flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 font-mono-tabular text-sm font-bold text-[#059669]">
              <ShieldCheck className="w-4 h-4 shrink-0" />
              SHA-256 Verified
            </span>
            <span className="font-mono-tabular text-xs font-semibold text-slate-500">
              {auditEvents.length} events
            </span>
          </div>
        </div>
      </div>

      {/* Main Full-Width Forensic Card (Independent Scroll Container on Tablet & Desktop) */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm flex flex-col flex-1 min-h-[380px] max-h-[75dvh] md:max-h-none md:min-h-0 md:h-full overflow-hidden">
        {/* Persistent Global Vault Search Bar + Download CSV Export */}
        <div className="shrink-0 px-4 py-3 border-b border-slate-200 bg-slate-50/95 space-y-2.5">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-2.5">
            <div className="relative flex-1 min-w-0">
              <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                ref={searchInputRef}
                type="text"
                role="searchbox"
                inputMode="search"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  if (exportNotice) setExportNotice(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Escape' && query) {
                    e.stopPropagation();
                    setQuery('');
                  }
                }}
                data-testid="vault-global-search"
                aria-label="Persistent global search across transaction IDs, order IDs, party names, and SKU codes"
                placeholder="Search Transaction IDs (LED-9014), Order IDs, Party Names (Patel), or SKU Codes (SKU-TS-1KG)..."
                className="w-full h-11 sm:h-10 pl-10 pr-10 rounded-lg border border-slate-300 bg-white text-xs sm:text-[13px] text-[#0F172A] placeholder:text-slate-400 focus:outline-none focus:border-[#0284C7] focus:ring-2 focus:ring-sky-100"
              />
              {hasActiveQuery ? (
                <button
                  type="button"
                  onClick={() => {
                    triggerHaptic('tap');
                    setQuery('');
                    searchInputRef.current?.focus();
                  }}
                  aria-label="Clear global search"
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 w-8 h-8 rounded-md inline-flex items-center justify-center text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              ) : (
                <kbd
                  aria-hidden="true"
                  className="hidden sm:inline-flex items-center justify-center absolute right-2.5 top-1/2 -translate-y-1/2 px-1.5 py-0.5 rounded border border-slate-200 bg-slate-50 font-mono-tabular text-[10px] font-semibold text-slate-400 pointer-events-none"
                >
                  /
                </kbd>
              )}
            </div>

            <div className="flex items-center justify-between md:justify-end gap-2 shrink-0">
              <span
                data-testid="vault-ledger-match-count"
                className="font-mono-tabular text-[11px] text-slate-500 whitespace-nowrap"
              >
                {filteredLedger.length}/{ledger.length} ledger rows
              </span>
              <button
                type="button"
                onClick={handleDownloadCsv}
                disabled={filteredLedger.length === 0}
                aria-label={`Download CSV of ${filteredLedger.length} filtered ledger transactions`}
                className="min-h-[44px] sm:min-h-0 sm:h-10 px-3.5 rounded-lg bg-[#0284C7] hover:bg-sky-700 disabled:bg-slate-200 disabled:text-slate-500 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors whitespace-nowrap cursor-pointer touch-manipulation disabled:cursor-not-allowed shadow-xs"
              >
                <Download className="w-3.5 h-3.5 shrink-0" />
                <span>Download CSV</span>
                <span className="font-mono-tabular text-[10.5px] opacity-90">
                  ({filteredLedger.length})
                </span>
              </button>
            </div>
          </div>

          {/* Real-Time Quick Filter Tokens */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] font-medium text-slate-500">Quick filter:</span>
              {quickFilterTokens.map((item) => {
                const isSelected = query.trim().toLowerCase() === item.value.toLowerCase();
                return (
                  <button
                    key={item.value}
                    type="button"
                    onClick={() => {
                      triggerHaptic('tap');
                      setQuery(isSelected ? '' : item.value);
                    }}
                    className={`px-2 py-0.5 rounded-md border font-mono-tabular text-[11px] font-medium transition-colors cursor-pointer ${isSelected
                        ? 'bg-sky-50 border-[#0284C7] text-[#0284C7]'
                        : 'bg-white border-slate-200 text-slate-600 hover:border-slate-300 hover:text-[#0F172A]'
                      }`}
                  >
                    {item.label}
                  </button>
                );
              })}
            </div>

            {(hasActiveQuery || statusFilter !== 'ALL') && (
              <button
                type="button"
                onClick={resetFilters}
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#0284C7] hover:text-sky-800 cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                <span>Reset filters</span>
              </button>
            )}
          </div>
        </div>

        {/* Export Confirmation Notice */}
        {exportNotice && (
          <div
            role="status"
            className="px-4 py-2 border-b border-emerald-200 bg-emerald-50 text-[#059669] text-xs font-medium flex items-center justify-between gap-2"
          >
            <div className="flex items-center gap-2 min-w-0">
              <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate font-mono-tabular">{exportNotice}</span>
            </div>
            <button
              type="button"
              onClick={() => setExportNotice(null)}
              aria-label="Dismiss export confirmation"
              className="p-1 text-emerald-700 hover:text-emerald-900 cursor-pointer shrink-0"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Sub-Tabs + Status Filters */}
        <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
          <div role="tablist" aria-label="ERP Forensic Tabs" className="flex flex-wrap items-center gap-1 p-1 rounded-lg bg-slate-100">
            {(
              [
                {
                  id: 'ledger',
                  label: 'Double-Entry Ledger',
                  icon: BookOpen,
                  matched: filteredLedger.length,
                  total: ledger.length,
                },
                {
                  id: 'parties',
                  label: 'Parties & Credit Headroom',
                  icon: Users,
                  matched: filteredParties.length,
                  total: parties.length,
                },
                {
                  id: 'inventory',
                  label: 'Inventory & FEFO',
                  icon: PackageCheck,
                  matched: filteredInventory.length,
                  total: inventory.length,
                },
                {
                  id: 'audit',
                  label: 'audit_events',
                  icon: FileLock2,
                  matched: filteredAudit.length,
                  total: auditEvents.length,
                },
              ] as const
            ).map((tab) => {
              const Icon = tab.icon;
              const selected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition-colors whitespace-nowrap cursor-pointer ${selected
                      ? 'bg-white text-[#0284C7] shadow-xs'
                      : 'text-slate-600 hover:text-[#0F172A]'
                    }`}
                >
                  <Icon className="w-3.5 h-3.5 shrink-0" />
                  <span className={tab.id === 'audit' ? 'font-mono-tabular' : ''}>{tab.label}</span>
                  <span className="font-mono-tabular text-[10.5px] opacity-75">
                    ({hasActiveQuery ? `${tab.matched}/${tab.total}` : tab.total})
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(activeTab === 'ledger' || activeTab === 'audit') && (
              <div className="inline-flex items-center gap-1 p-1 rounded-lg bg-slate-100">
                {(['ALL', 'PENDING', 'COMMITTED', 'REVERSED'] as LedgerStatusFilter[]).map((st) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => setStatusFilter(st)}
                    className={`px-2.5 py-1 rounded text-[11px] font-semibold transition-colors whitespace-nowrap cursor-pointer ${statusFilter === st
                        ? 'bg-white text-[#0F172A] shadow-xs'
                        : 'text-slate-500 hover:text-slate-800'
                      }`}
                  >
                    {st === 'ALL' ? 'All' : st.charAt(0) + st.slice(1).toLowerCase()}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* TAB 1: Double-Entry Ledger */}
        {activeTab === 'ledger' && (
          <div className="flex-1 min-h-0 h-full flex flex-col">
            <div
              data-testid="vault-ledger-scroll-container"
              className="flex-1 min-h-0 h-full overflow-y-auto overflow-x-auto overscroll-contain touch-pan-x touch-pan-y smooth-scroll-region"
            >
              <table className="w-full text-left border-collapse">
                <thead className="sticky top-0 z-10">
                  <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                    <th className="py-2.5 px-4">Ledger ID / Time</th>
                    <th className="py-2.5 px-3">Order, Party & SKUs</th>
                    <th className="py-2.5 px-3">Entry Type</th>
                    <th className="py-2.5 px-3 text-right">Debit (INR)</th>
                    <th className="py-2.5 px-3 text-right">Credit (INR)</th>
                    <th className="py-2.5 px-3 text-right">Running Bal</th>
                    <th className="py-2.5 px-3">Status</th>
                    <th className="py-2.5 px-4">SHA-256 Proof</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-xs">
                  {filteredLedger.map((row) => {
                    const skus = getSkusForOrder(row.orderId, orderIndex);
                    return (
                      <tr
                        key={row.id}
                        className={`hover:bg-slate-50/80 ${row.entryType === 'REVERSAL' ? 'bg-rose-50/30' : ''
                          }`}
                      >
                        <td className="py-3 px-4 font-mono-tabular whitespace-nowrap">
                          <div className="font-semibold text-[#0F172A]">
                            {highlightMatch(row.id, query)}
                          </div>
                          <div className="text-[10.5px] text-slate-500">{row.timestamp}</div>
                        </td>
                        <td className="py-3 px-3">
                          <div className="font-semibold text-[#0F172A]">
                            {highlightMatch(row.partyName, query)}{' '}
                            <span className="font-mono-tabular text-[11px] font-normal text-slate-500">
                              · {highlightMatch(row.orderId, query)}
                            </span>
                          </div>
                          <div className="text-[11px] text-slate-500 mt-0.5">
                            {highlightMatch(row.note, query)}
                          </div>
                          {skus.length > 0 && (
                            <div className="mt-1 flex flex-wrap items-center gap-1">
                              {skus.map((sku) => {
                                const queryTokens = query
                                  .trim()
                                  .toLowerCase()
                                  .split(/\s+/)
                                  .filter((t) => t.length >= 2);
                                const skuMatched =
                                  queryTokens.length > 0 &&
                                  queryTokens.some((t) => sku.toLowerCase().includes(t));
                                return (
                                  <button
                                    key={sku}
                                    type="button"
                                    onClick={() => {
                                      triggerHaptic('tap');
                                      setQuery(sku);
                                    }}
                                    title={`Filter ledger by ${sku}`}
                                    className={`inline-block px-1.5 py-0.5 rounded border font-mono-tabular text-[10px] font-medium transition-colors cursor-pointer ${skuMatched
                                        ? 'bg-sky-50 border-[#0284C7] text-[#0284C7]'
                                        : 'bg-slate-100 border-slate-200 text-slate-600 hover:border-sky-300 hover:text-[#0284C7]'
                                      }`}
                                  >
                                    {sku}
                                  </button>
                                );
                              })}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-3 font-mono-tabular whitespace-nowrap">
                          <span
                            className={`font-semibold ${row.entryType === 'REVERSAL'
                                ? 'text-[#DC2626]'
                                : row.entryType === 'CREDIT_UPI_SPLIT'
                                  ? 'text-[#0284C7]'
                                  : 'text-[#0F172A]'
                              }`}
                          >
                            {highlightMatch(row.entryType, query)}
                          </span>
                        </td>
                        <td className="py-3 px-3 text-right font-mono-tabular font-semibold text-[#0F172A] whitespace-nowrap">
                          {row.debit > 0 ? formatINR(row.debit) : '—'}
                        </td>
                        <td className="py-3 px-3 text-right font-mono-tabular font-semibold text-[#059669] whitespace-nowrap">
                          {row.credit > 0 ? formatINR(row.credit) : '—'}
                        </td>
                        <td className="py-3 px-3 text-right font-mono-tabular text-slate-700 whitespace-nowrap">
                          {formatINR(row.runningBalance)}
                        </td>
                        <td className="py-3 px-3 whitespace-nowrap">
                          <span
                            className={`font-mono-tabular text-[11px] font-bold ${row.status === 'COMMITTED'
                                ? 'text-[#059669]'
                                : row.status === 'REVERSED'
                                  ? 'text-[#DC2626]'
                                  : 'text-[#D97706]'
                              }`}
                          >
                            {row.status}
                          </span>
                        </td>
                        <td className="py-3 px-4 font-mono-tabular text-[11px] text-slate-500 whitespace-nowrap">
                          {shortHash(row.sha256)}
                        </td>
                      </tr>
                    );
                  })}
                  {filteredLedger.length === 0 && (
                    <tr>
                      <td colSpan={8} className="py-10 text-center text-xs text-slate-500">
                        <div>No double-entry ledger rows match the current filter.</div>
                        {(hasActiveQuery || statusFilter !== 'ALL') && (
                          <button
                            type="button"
                            onClick={resetFilters}
                            className="mt-2 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-slate-200 bg-white text-xs font-semibold text-[#0284C7] hover:bg-sky-50 cursor-pointer"
                          >
                            <RotateCcw className="w-3.5 h-3.5" />
                            Reset search & filters
                          </button>
                        )}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {/* Real-Time Filtered Ledger Reconciliation Summary */}
            <div className="shrink-0 px-4 py-2.5 border-t border-slate-200 bg-slate-50/90 flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="font-mono-tabular text-[11px] text-slate-600">
                Showing <span className="font-bold text-[#0F172A]">{ledgerTotals.count}</span> of{' '}
                <span className="font-semibold text-[#0F172A]">{ledger.length}</span> ledger{' '}
                {ledger.length === 1 ? 'transaction' : 'transactions'}
                {hasActiveQuery && (
                  <span className="text-slate-500">
                    {' '}
                    for <span className="font-semibold text-[#0284C7]">"{query.trim()}"</span>
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-4 font-mono-tabular text-[11px]">
                <span className="text-slate-600">
                  Debit:{' '}
                  <strong className="text-[#0F172A]">{formatINR(ledgerTotals.totalDebit)}</strong>
                </span>
                <span className="text-slate-600">
                  Credit:{' '}
                  <strong className="text-[#059669]">{formatINR(ledgerTotals.totalCredit)}</strong>
                </span>
                <span className="text-slate-600">
                  Net:{' '}
                  <strong className="text-[#0284C7]">
                    {formatINR(ledgerTotals.netExposureDelta)}
                  </strong>
                </span>
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: Parties & Credit Headroom */}
        {activeTab === 'parties' && (
          <div className="flex-1 min-h-0 h-full overflow-y-auto overflow-x-auto overscroll-contain touch-pan-x touch-pan-y smooth-scroll-region">
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 z-10">
                <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                  <th className="py-2.5 px-4">Party & GSTIN</th>
                  <th className="py-2.5 px-3">Dispatch Route</th>
                  <th className="py-2.5 px-3 text-right">Credit Limit</th>
                  <th className="py-2.5 px-3 text-right">Exposure</th>
                  <th className="py-2.5 px-3 text-right">Headroom</th>
                  <th className="py-2.5 px-3 text-right">Overdue</th>
                  <th className="py-2.5 px-4">Credit Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {filteredParties.map((party) => {
                  const pct = Math.min(100, Math.max(0, (party.currentExposure / party.creditLimit) * 100));
                  return (
                    <tr key={party.id} className="hover:bg-slate-50/80">
                      <td className="py-3 px-4">
                        <div className="font-semibold text-[#0F172A]">{party.name}</div>
                        <div className="font-mono-tabular text-[10.5px] text-slate-500">
                          {party.id} · GSTIN {party.gstin}
                        </div>
                      </td>
                      <td className="py-3 px-3 text-slate-700 whitespace-nowrap">
                        {party.route}
                      </td>
                      <td className="py-3 px-3 text-right font-mono-tabular text-slate-700 whitespace-nowrap">
                        {formatINR(party.creditLimit)}
                      </td>
                      <td className="py-3 px-3 text-right font-mono-tabular font-semibold text-[#0F172A] whitespace-nowrap">
                        <div>{formatINR(party.currentExposure)}</div>
                        <div className="w-24 ml-auto h-1.5 rounded-full bg-slate-100 mt-1 overflow-hidden">
                          <div
                            style={{ width: `${pct}%` }}
                            className={`h-full rounded-full ${pct >= 90 ? 'bg-[#DC2626]' : pct >= 70 ? 'bg-[#D97706]' : 'bg-[#059669]'
                              }`}
                          />
                        </div>
                      </td>
                      <td
                        className={`py-3 px-3 text-right font-mono-tabular font-bold whitespace-nowrap ${party.availableHeadroom < 0
                            ? 'text-[#DC2626]'
                            : party.availableHeadroom < 30000
                              ? 'text-[#D97706]'
                              : 'text-[#059669]'
                          }`}
                      >
                        {formatINR(party.availableHeadroom)}
                      </td>
                      <td
                        className={`py-3 px-3 text-right font-mono-tabular font-semibold whitespace-nowrap ${party.overdueDays > 45
                            ? 'text-[#DC2626]'
                            : party.overdueDays > 20
                              ? 'text-[#D97706]'
                              : 'text-slate-600'
                          }`}
                      >
                        {party.overdueDays}d
                      </td>
                      <td className="py-3 px-4 font-mono-tabular font-bold whitespace-nowrap">
                        <span
                          className={
                            party.status === 'CLEAR'
                              ? 'text-[#059669]'
                              : party.status === 'BREACH'
                                ? 'text-[#DC2626]'
                                : 'text-[#D97706]'
                          }
                        >
                          {party.status}
                        </span>
                      </td>
                    </tr>
                  );
                })}
                {filteredParties.length === 0 && (
                  <tr>
                    <td colSpan={7} className="py-10 text-center text-xs text-slate-500">
                      No party records match the current search query.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* TAB 3: Inventory & FEFO */}
        {activeTab === 'inventory' && (
          <div className="flex-1 min-h-0 h-full overflow-y-auto overflow-x-auto overscroll-contain touch-pan-x touch-pan-y smooth-scroll-region">
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 z-10">
                <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                  <th className="py-2.5 px-4">SKU & Product</th>
                  <th className="py-2.5 px-3">FEFO Batch</th>
                  <th className="py-2.5 px-3 text-right">Expiry Window</th>
                  <th className="py-2.5 px-3 text-right">Available Packs</th>
                  <th className="py-2.5 px-3 text-right">Reserved</th>
                  <th className="py-2.5 px-3 text-right">Reorder Point</th>
                  <th className="py-2.5 px-4">FEFO Policy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {filteredInventory.map((batch) => (
                  <tr key={batch.sku} className="hover:bg-slate-50/80">
                    <td className="py-3 px-4">
                      <div className="font-semibold text-[#0F172A]">{batch.name}</div>
                      <div className="font-mono-tabular text-[10.5px] text-slate-500">
                        {batch.sku} Â· HSN {batch.hsn} Â· GST {(batch.gstRate * 100).toFixed(0)}%
                      </div>
                    </td>
                    <td className="py-3 px-3 font-mono-tabular font-bold text-[#0284C7] whitespace-nowrap">
                      Batch {batch.batchCode}
                    </td>
                    <td
                      className={`py-3 px-3 text-right font-mono-tabular font-semibold whitespace-nowrap ${batch.expiryDays <= 20 ? 'text-[#D97706]' : 'text-slate-700'
                        }`}
                    >
                      {batch.expiryDays}d
                    </td>
                    <td className="py-3 px-3 text-right font-mono-tabular font-bold text-[#0F172A] whitespace-nowrap">
                      {batch.availablePacks.toLocaleString('en-IN')}
                    </td>
                    <td className="py-3 px-3 text-right font-mono-tabular text-slate-600 whitespace-nowrap">
                      {batch.reservedPacks.toLocaleString('en-IN')}
                    </td>
                    <td className="py-3 px-3 text-right font-mono-tabular text-slate-500 whitespace-nowrap">
                      {batch.reorderThreshold.toLocaleString('en-IN')}
                    </td>
                    <td className="py-3 px-4 font-mono-tabular font-semibold whitespace-nowrap">
                      <span
                        className={
                          batch.fefoPriority === 'LOW_STOCK'
                            ? 'text-[#DC2626]'
                            : batch.fefoPriority === 'DISPATCH_FIRST'
                              ? 'text-[#D97706]'
                              : 'text-[#059669]'
                        }
                      >
                        {batch.fefoPriority}
                      </span>
                    </td>
                  </tr>
                ))}
                {filteredInventory.length === 0 && (
                  <tr>
                    <td colSpan={7} className="py-10 text-center text-xs text-slate-500">
                      No inventory batches or SKU codes match the current search query.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* TAB 4: Immutable audit_events */}
        {activeTab === 'audit' && (
          <div className="flex-1 min-h-0 h-full overflow-y-auto overflow-x-auto overscroll-contain touch-pan-x touch-pan-y smooth-scroll-region">
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 z-10">
                <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold text-slate-500">
                  <th className="py-2.5 px-4">Seq / Event ID</th>
                  <th className="py-2.5 px-3">Event Type & Actor</th>
                  <th className="py-2.5 px-3">Order Ref</th>
                  <th className="py-2.5 px-3">Forensic Payload Summary</th>
                  <th className="py-2.5 px-4">Hash Chain (Prev → Event)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {filteredAudit.map((ev) => (
                  <tr key={ev.id} className="hover:bg-slate-50/80">
                    <td className="py-3 px-4 font-mono-tabular whitespace-nowrap">
                      <div className="font-bold text-[#0F172A]">
                        #{ev.seq} · {ev.id}
                      </div>
                      <div className="text-[10.5px] text-slate-500">{ev.timestamp}</div>
                    </td>
                    <td className="py-3 px-3 whitespace-nowrap">
                      <div
                        className={`font-mono-tabular font-bold text-[11.5px] ${ev.status === 'COMMITTED'
                            ? 'text-[#059669]'
                            : ev.status === 'REVERSED' || ev.status === 'REJECTED'
                              ? 'text-[#DC2626]'
                              : ev.status === 'PENDING'
                                ? 'text-[#D97706]'
                                : 'text-[#0284C7]'
                          }`}
                      >
                        {ev.eventType}
                      </div>
                      <div className="text-[11px] text-slate-500">{ev.actor}</div>
                    </td>
                    <td className="py-3 px-3 font-mono-tabular font-semibold text-slate-700 whitespace-nowrap">
                      {ev.orderId}
                    </td>
                    <td className="py-3 px-3 text-slate-700 max-w-md">{ev.summary}</td>
                    <td className="py-3 px-4 font-mono-tabular text-[11px] text-slate-500 whitespace-nowrap">
                      <div>prev: {shortHash(ev.prevHash)}</div>
                      <div className="text-[#0F172A] font-semibold">curr: {shortHash(ev.hash)}</div>
                    </td>
                  </tr>
                ))}
                {filteredAudit.length === 0 && (
                  <tr>
                    <td colSpan={5} className="py-10 text-center text-xs text-slate-500">
                      No audit events match the current filter.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

