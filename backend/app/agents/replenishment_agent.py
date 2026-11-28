"""Agent 3: Post-commit replenishment planner & localized receipt renderer (I-06/I-07)."""

import math
import sqlite3
import uuid
from collections.abc import Sequence
from contextlib import nullcontext
from datetime import UTC, datetime

from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import (
    CommunicationChannel,
    DispatchSummaryResult,
    DomainValidationError,
    EntityNotFoundError,
    InvalidStateTransitionError,
    PaymentMode,
    ReceiptLanguage,
    ReorderPoSnapshot,
    ReorderPoStatus,
    ResolvedLineItem,
    WorkflowState,
)


def _normalize_utc_now(reference_now: datetime | None) -> datetime:
    """Validate timezone awareness and normalize reference timestamp to UTC."""
    if reference_now is None:
        return datetime.now(UTC)
    if reference_now.tzinfo is None or reference_now.utcoffset() is None:
        raise DomainValidationError(
            "reference_now must be timezone-aware.",
            details={"reference_now": str(reference_now)},
        )
    return reference_now.astimezone(UTC)


def _format_payment_label(
    payment_mode: PaymentMode,
    split_credit_inr: float,
    split_upi_inr: float,
    language: ReceiptLanguage,
) -> str:
    """Render payment mode or split breakdown cleanly in the target language."""
    if payment_mode == PaymentMode.SPLIT:
        credit_str = f"₹{split_credit_inr:,.2f}"
        upi_str = f"₹{split_upi_inr:,.2f}"
        if language == ReceiptLanguage.HI:
            return f"उधार {credit_str} + UPI {upi_str}"
        if language == ReceiptLanguage.HINGLISH:
            return f"Split (Credit {credit_str} + UPI {upi_str})"
        return f"SPLIT (Credit {credit_str} + UPI {upi_str})"

    if language == ReceiptLanguage.HI:
        hi_map = {
            PaymentMode.CREDIT: "उधार (CREDIT)",
            PaymentMode.UPI: "UPI",
            PaymentMode.CASH: "नकद (CASH)",
        }
        return hi_map.get(payment_mode, payment_mode.value)
    return payment_mode.value


class ReplenishmentAgent:
    """Read-only Agent 3 for whole-case PO planning and grounded receipts (I-06/I-07)."""

    def __init__(self, db: DatabaseManager, settings: Settings | None = None) -> None:
        self._db = db
        self._settings = settings or get_settings()

    def _conn_ctx(self, conn: sqlite3.Connection | None):
        if conn is not None:
            return nullcontext(conn)
        return self._db.read_only_connection()

    def plan_reorder_pos(
        self,
        *,
        trigger_workflow_id: str,
        sku_ids: Sequence[str],
        reference_now: datetime | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> tuple[ReorderPoSnapshot, ...]:
        """Compute whole-case draft POs locked in AWAITING_HITL_APPROVAL (I-07)."""
        clean_wf = trigger_workflow_id.strip()
        if not clean_wf:
            raise DomainValidationError("trigger_workflow_id must not be empty.")
        if not sku_ids:
            raise DomainValidationError("sku_ids must not be empty.")

        cleaned_skus: list[str] = []
        for raw_sku in sku_ids:
            stripped = raw_sku.strip()
            if not stripped:
                raise DomainValidationError("sku_ids must not contain empty values.")
            cleaned_skus.append(stripped)

        unique_skus = sorted(set(cleaned_skus))
        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()
        placeholders = ",".join("?" for _ in unique_skus)

        with self._conn_ctx(conn) as ro_conn:
            sku_rows = ro_conn.execute(
                f"SELECT sku_id, canonical_name, case_to_base_qty, unit_price_inr, "
                f"stock_base_qty, reserved_base_qty, reorder_threshold_qty, "
                f"preferred_vendor_name "
                f"FROM inventory_skus WHERE sku_id IN ({placeholders})",
                unique_skus,
            ).fetchall()
            sku_map = {str(r["sku_id"]): r for r in sku_rows}
            missing = [sid for sid in unique_skus if sid not in sku_map]
            if missing:
                raise EntityNotFoundError(
                    f"SKU not found during reorder planning: '{missing[0]}'.",
                    details={"missing_sku_ids": missing},
                )

            open_rows = ro_conn.execute(
                f"SELECT DISTINCT sku_id FROM reorder_purchase_orders "
                f"WHERE status = 'AWAITING_HITL_APPROVAL' AND sku_id IN ({placeholders})",
                unique_skus,
            ).fetchall()
            open_po_skus = {str(r["sku_id"]) for r in open_rows}

        planned: list[ReorderPoSnapshot] = []
        for sid in unique_skus:
            if sid in open_po_skus:
                continue
            row = sku_map[sid]
            avail_base = max(0, int(row["stock_base_qty"]) - int(row["reserved_base_qty"]))
            threshold = int(row["reorder_threshold_qty"])
            if threshold > 0 and avail_base < threshold:
                case_qty = max(1, int(row["case_to_base_qty"]))
                target_base = max(threshold * 3, threshold + case_qty)
                raw_deficit = max(1, target_base - avail_base)
                suggested_qty = math.ceil(raw_deficit / case_qty) * case_qty
                estimated_cost_inr = round(suggested_qty * float(row["unit_price_inr"]), 2)
                planned.append(
                    ReorderPoSnapshot(
                        po_id=f"PO-{uuid.uuid4().hex[:10].upper()}",
                        trigger_workflow_id=clean_wf,
                        sku_id=sid,
                        vendor_name=str(row["preferred_vendor_name"]),
                        suggested_qty=suggested_qty,
                        estimated_cost_inr=estimated_cost_inr,
                        status=ReorderPoStatus.AWAITING_HITL_APPROVAL,
                        created_at=now_iso,
                        updated_at=now_iso,
                    )
                )

        return tuple(planned)

    def build_ticket_receipts(
        self,
        *,
        workflow_id: str,
        party_name: str,
        ticket_no: str,
        van_id: str | None,
        payment_mode: PaymentMode,
        total_inr: float,
        items: Sequence[ResolvedLineItem],
        split_credit_inr: float = 0.0,
        split_upi_inr: float = 0.0,
    ) -> tuple[str, str]:
        """Pure formatter generating grounded Hindi and English dispatch ticket receipts."""
        clean_wf = workflow_id.strip()
        clean_party = party_name.strip()
        clean_ticket = ticket_no.strip()
        if not clean_wf:
            raise DomainValidationError("workflow_id must not be empty.")
        if not clean_party:
            raise DomainValidationError("party_name must not be empty.")
        if not clean_ticket:
            raise DomainValidationError("ticket_no must not be empty.")
        if not items:
            raise DomainValidationError("At least one line item is required for ticket receipts.")
        if total_inr < 0.0 or split_credit_inr < 0.0 or split_upi_inr < 0.0:
            raise DomainValidationError("Monetary totals for receipts must be non-negative.")

        clean_van = van_id.strip() if van_id else ""
        van_en = clean_van if clean_van else "Unassigned"
        van_hi = clean_van if clean_van else "अनअसाइंड"

        pay_hi = _format_payment_label(
            payment_mode, split_credit_inr, split_upi_inr, ReceiptLanguage.HI
        )
        pay_en = _format_payment_label(
            payment_mode, split_credit_inr, split_upi_inr, ReceiptLanguage.EN
        )

        item_lines_hi = [
            f"- {item.canonical_name}: {item.qty} {item.normalized_unit.value} "
            f"(₹{item.line_total_inr:,.2f})"
            for item in items
        ]
        item_lines_en = [
            f"- {item.canonical_name}: {item.qty} {item.normalized_unit.value} "
            f"(₹{item.line_total_inr:,.2f})"
            for item in items
        ]

        receipt_hi = "\n".join(
            [
                f"VaniOps डिस्पैच रसीद | टिकट: {clean_ticket} | ऑर्डर: {clean_wf}",
                f"खरीदार: {clean_party} | वैन: {van_hi}",
                "सामान:",
                *item_lines_hi,
                f"भुगतान: {pay_hi}",
                f"कुल राशि: ₹{total_inr:,.2f}",
            ]
        )
        receipt_en = "\n".join(
            [
                f"VaniOps Dispatch Receipt | Ticket: {clean_ticket} | Order: {clean_wf}",
                f"Buyer: {clean_party} | Van: {van_en}",
                "Items:",
                *item_lines_en,
                f"Payment: {pay_en}",
                f"Grand Total: ₹{total_inr:,.2f}",
            ]
        )
        return receipt_hi, receipt_en

    def generate_summary(
        self,
        *,
        workflow_id: str,
        language: ReceiptLanguage = ReceiptLanguage.HINGLISH,
        channel: CommunicationChannel = CommunicationChannel.WHATSAPP,
        reference_now: datetime | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> DispatchSummaryResult:
        """Render commit-grounded WhatsApp/SMS receipts or owner Shift Digest."""
        clean_wf = workflow_id.strip()
        if not clean_wf:
            raise DomainValidationError("workflow_id must not be empty.")
        now = _normalize_utc_now(reference_now)

        with self._conn_ctx(conn) as ro_conn:
            wf_row = ro_conn.execute(
                "SELECT workflow_id, state, party_id, payment_mode, split_credit_inr, "
                "split_upi_inr, van_id, total_inr "
                "FROM workflows WHERE workflow_id = ?",
                (clean_wf,),
            ).fetchone()
            if wf_row is None:
                raise EntityNotFoundError(
                    f"Workflow not found for summary rendering: '{clean_wf}'.",
                    details={"workflow_id": clean_wf},
                )

            wf_state = WorkflowState(str(wf_row["state"]))
            if channel in (CommunicationChannel.WHATSAPP, CommunicationChannel.SMS):
                if wf_state not in (WorkflowState.COMMITTED, WorkflowState.REVERSED):
                    raise InvalidStateTransitionError(
                        f"Cannot render {channel.value} receipt for workflow in state "
                        f"'{wf_state.value}'.",
                        details={
                            "workflow_id": clean_wf,
                            "current_state": wf_state.value,
                            "channel": channel.value,
                        },
                    )
                message = self._render_customer_message(
                    ro_conn,
                    wf_row=wf_row,
                    wf_state=wf_state,
                    language=language,
                    channel=channel,
                )
            else:
                message = self._render_shift_digest(
                    ro_conn,
                    now=now,
                    language=language,
                )

        return DispatchSummaryResult(
            workflow_id=clean_wf,
            channel=channel,
            language=language,
            formatted_message=message,
        )

    def _render_customer_message(
        self,
        ro_conn: sqlite3.Connection,
        *,
        wf_row: sqlite3.Row,
        wf_state: WorkflowState,
        language: ReceiptLanguage,
        channel: CommunicationChannel,
    ) -> str:
        clean_wf = str(wf_row["workflow_id"])
        party_id = wf_row["party_id"]
        party_name = "Unknown Party"
        if party_id is not None:
            party_row = ro_conn.execute(
                "SELECT canonical_name FROM parties WHERE party_id = ?",
                (str(party_id),),
            ).fetchone()
            if party_row is not None:
                party_name = str(party_row["canonical_name"])

        item_rows = ro_conn.execute(
            "SELECT wi.qty, wi.normalized_unit, wi.line_total_inr, s.canonical_name "
            "FROM workflow_items wi "
            "JOIN inventory_skus s ON s.sku_id = wi.sku_id "
            "WHERE wi.workflow_id = ? "
            "ORDER BY wi.rowid ASC",
            (clean_wf,),
        ).fetchall()

        ticket_row = ro_conn.execute(
            "SELECT ticket_no, van_id FROM dispatch_tickets WHERE workflow_id = ?",
            (clean_wf,),
        ).fetchone()
        ticket_no = str(ticket_row["ticket_no"]) if ticket_row else f"TKT-{clean_wf}"
        raw_van = (
            ticket_row["van_id"]
            if ticket_row and ticket_row["van_id"]
            else wf_row["van_id"]
        )
        van_label = str(raw_van).strip() if raw_van and str(raw_van).strip() else "Unassigned"

        payment_mode = PaymentMode(str(wf_row["payment_mode"]))
        split_credit = float(wf_row["split_credit_inr"])
        split_upi = float(wf_row["split_upi_inr"])
        total_inr = float(wf_row["total_inr"])
        pay_label = _format_payment_label(payment_mode, split_credit, split_upi, language)

        is_reversed = wf_state == WorkflowState.REVERSED
        reversal_prefix = ""
        if is_reversed:
            reversal_prefix = (
                "[रद्द / REVERSED] "
                if language == ReceiptLanguage.HI
                else "[CANCELLED / REVERSED] "
            )

        compact_items = ", ".join(
            f"{int(r['qty'])} {r['normalized_unit']} {r['canonical_name']} "
            f"(₹{float(r['line_total_inr']):,.2f})"
            for r in item_rows
        ) or "No line items"

        if channel == CommunicationChannel.SMS:
            if language == ReceiptLanguage.HI:
                return (
                    f"{reversal_prefix}VaniOps {ticket_no}: {party_name} | "
                    f"{compact_items} | कुल ₹{total_inr:,.2f} ({pay_label}) | वैन: {van_label}"
                )
            if language == ReceiptLanguage.HINGLISH:
                return (
                    f"{reversal_prefix}VaniOps {ticket_no}: {party_name} ka order | "
                    f"{compact_items} | Total ₹{total_inr:,.2f} ({pay_label}) | Van: {van_label}"
                )
            return (
                f"{reversal_prefix}VaniOps {ticket_no}: {party_name} | "
                f"{compact_items} | Total ₹{total_inr:,.2f} ({pay_label}) | Van: {van_label}"
            )

        bullet_lines = [
            f"• {r['canonical_name']}: {int(r['qty'])} {r['normalized_unit']} "
            f"— ₹{float(r['line_total_inr']):,.2f}"
            for r in item_rows
        ] or ["• (none)"]

        if language == ReceiptLanguage.HI:
            header = f"{reversal_prefix}VaniOps डिस्पैच सूचना | टिकट: {ticket_no}"
            return "\n".join(
                [
                    header,
                    f"ग्राहक: {party_name} | ऑर्डर: {clean_wf}",
                    f"वैन: {van_label} | स्थिति: {wf_state.value}",
                    *bullet_lines,
                    f"भुगतान: {pay_label}",
                    f"कुल राशि: ₹{total_inr:,.2f}",
                ]
            )
        if language == ReceiptLanguage.HINGLISH:
            header = f"{reversal_prefix}VaniOps Dispatch Update | Ticket: {ticket_no}"
            return "\n".join(
                [
                    header,
                    f"Party: {party_name} | Order: {clean_wf}",
                    f"Van: {van_label} | Status: {wf_state.value}",
                    *bullet_lines,
                    f"Payment: {pay_label}",
                    f"Grand Total: ₹{total_inr:,.2f}",
                ]
            )
        header = f"{reversal_prefix}VaniOps Dispatch Confirmation | Ticket: {ticket_no}"
        return "\n".join(
            [
                header,
                f"Buyer: {party_name} | Order: {clean_wf}",
                f"Van: {van_label} | Status: {wf_state.value}",
                *bullet_lines,
                f"Payment: {pay_label}",
                f"Grand Total: ₹{total_inr:,.2f}",
            ]
        )

    def _render_shift_digest(
        self,
        ro_conn: sqlite3.Connection,
        *,
        now: datetime,
        language: ReceiptLanguage,
    ) -> str:
        target_date = now.date()
        wf_rows = ro_conn.execute(
            "SELECT state, total_inr, updated_at FROM workflows "
            "WHERE state IN ('COMMITTED', 'REVERSED')"
        ).fetchall()

        committed_count = 0
        committed_total_inr = 0.0
        reversed_count = 0
        for row in wf_rows:
            updated_dt = datetime.fromisoformat(str(row["updated_at"])).astimezone(UTC)
            if updated_dt.date() != target_date:
                continue
            if str(row["state"]) == WorkflowState.COMMITTED.value:
                committed_count += 1
                committed_total_inr += float(row["total_inr"])
            else:
                reversed_count += 1

        po_row = ro_conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(SUM(estimated_cost_inr), 0.0) AS total_cost "
            "FROM reorder_purchase_orders WHERE status = 'AWAITING_HITL_APPROVAL'"
        ).fetchone()
        open_po_count = int(po_row["cnt"]) if po_row else 0
        open_po_cost = float(po_row["total_cost"]) if po_row else 0.0
        date_str = target_date.isoformat()

        sales_str = f"₹{committed_total_inr:,.2f}"
        po_cost_str = f"₹{open_po_cost:,.2f}"

        if language == ReceiptLanguage.HI:
            return "\n".join(
                [
                    f"VaniOps शिफ्ट सारांश ({date_str} UTC)",
                    f"पूर्ण ऑर्डर (COMMITTED): {committed_count} | कुल बिक्री: {sales_str}",
                    f"रद्द ऑर्डर (REVERSED): {reversed_count}",
                    f"लंबित रीऑर्डर PO: {open_po_count} | अनुमानित खर्च: {po_cost_str}",
                ]
            )
        if language == ReceiptLanguage.HINGLISH:
            return "\n".join(
                [
                    f"VaniOps Shift Digest ({date_str} UTC)",
                    f"Committed Orders: {committed_count} | Sales: {sales_str}",
                    f"Reversed Orders: {reversed_count}",
                    f"Pending Reorder POs (HITL): {open_po_count} | Est. Spend: {po_cost_str}",
                ]
            )
        return "\n".join(
            [
                f"VaniOps Owner Shift Digest ({date_str} UTC)",
                f"Committed Dispatches: {committed_count} | Gross Value: {sales_str}",
                f"Reversed Dispatches: {reversed_count}",
                f"Open Reorder POs (HITL): {open_po_count} | Estimated Cost: {po_cost_str}",
            ]
        )
