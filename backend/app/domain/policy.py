"""Deterministic 4-rule business policy engine for VaniOps (VAANIOPS-PS02)."""

import sqlite3
from collections.abc import Sequence
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import (
    DomainValidationError,
    EntityNotFoundError,
    PaymentMode,
    PolicyCheckResult,
    PolicyEvaluationSummary,
    PolicyStatus,
    ResolvedLineItem,
)

_REASON_PRIORITY: tuple[str, ...] = (
    "INSUFFICIENT_STOCK",
    "CREDIT_LIMIT_EXCEEDED",
    "DUPLICATE_ORDER_WINDOW",
    "HIGH_VALUE_ORDER_CEILING",
)

_ACTIVE_DUPLICATE_STATES: tuple[str, ...] = (
    "COMMITTED",
    "AWAITING_VOICE_CONFIRM",
    "AWAITING_HITL_APPROVAL",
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


def _validate_split_math(
    *,
    payment_mode: PaymentMode,
    total_inr: float,
    split_credit_inr: float,
    split_upi_inr: float,
) -> None:
    """Fail closed on invalid or mismatched split-payment arithmetic (F-08 prevention)."""
    if payment_mode == PaymentMode.SPLIT:
        if split_credit_inr < 0.0 or split_upi_inr <= 0.0:
            raise DomainValidationError(
                "SPLIT payment requires split_credit_inr >= 0 and split_upi_inr > 0.",
                details={
                    "split_credit_inr": split_credit_inr,
                    "split_upi_inr": split_upi_inr,
                },
            )
        combined = round(split_credit_inr + split_upi_inr, 2)
        if abs(combined - total_inr) > 0.01:
            raise DomainValidationError(
                f"Split payment sum ({combined:.2f}) does not match order total ({total_inr:.2f}).",
                details={
                    "split_credit_inr": split_credit_inr,
                    "split_upi_inr": split_upi_inr,
                    "combined_inr": combined,
                    "total_inr": total_inr,
                },
            )
    elif split_credit_inr != 0.0 or split_upi_inr != 0.0:
        raise DomainValidationError(
            "split_credit_inr and split_upi_inr must be 0 unless payment_mode is SPLIT.",
            details={
                "payment_mode": payment_mode.value,
                "split_credit_inr": split_credit_inr,
                "split_upi_inr": split_upi_inr,
            },
        )


class PolicyEngine:
    """Read-only deterministic business policy evaluator (I-05, I-06, I-10)."""

    def __init__(self, db: DatabaseManager, settings: Settings | None = None) -> None:
        self._db = db
        self._settings = settings or get_settings()

    def _conn_ctx(self, conn: sqlite3.Connection | None):
        if conn is not None:
            return nullcontext(conn)
        return self._db.read_only_connection()

    def _fetch_live_party(self, conn: sqlite3.Connection, party_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT party_id, canonical_name, credit_limit_inr, current_balance_inr "
            "FROM parties WHERE party_id = ?",
            (party_id,),
        ).fetchone()
        if row is None:
            raise EntityNotFoundError(
                f"Party not found during policy evaluation: '{party_id}'.",
                details={"party_id": party_id},
            )
        return row

    def _check_stock(
        self,
        conn: sqlite3.Connection,
        items: Sequence[ResolvedLineItem],
    ) -> PolicyCheckResult:
        requested_by_sku: dict[str, int] = {}
        for item in items:
            requested_by_sku[item.sku_id] = requested_by_sku.get(item.sku_id, 0) + item.base_qty

        sku_ids = sorted(requested_by_sku.keys())
        placeholders = ",".join("?" for _ in sku_ids)
        rows = conn.execute(
            f"SELECT sku_id, canonical_name, stock_base_qty, reserved_base_qty, "
            f"unit_price_inr, gst_rate_pct FROM inventory_skus WHERE sku_id IN ({placeholders})",
            sku_ids,
        ).fetchall()
        sku_map = {str(r["sku_id"]): r for r in rows}

        missing = [sid for sid in sku_ids if sid not in sku_map]
        if missing:
            raise EntityNotFoundError(
                f"SKU not found during policy evaluation: '{missing[0]}'.",
                details={"missing_sku_ids": missing},
            )

        shortages: list[str] = []
        shortfall_inr = 0.0
        for sid in sku_ids:
            row = sku_map[sid]
            req = requested_by_sku[sid]
            avail = int(row["stock_base_qty"]) - int(row["reserved_base_qty"])
            if req > avail:
                deficit = req - max(0, avail)
                unit_price = float(row["unit_price_inr"])
                gst_pct = float(row["gst_rate_pct"])
                shortfall_inr += deficit * unit_price * (1.0 + gst_pct / 100.0)
                shortages.append(f"{row['canonical_name']} (need {req}, avail {max(0, avail)})")

        if shortages:
            return PolicyCheckResult(
                check_code="STOCK_AVAILABILITY",
                passed=False,
                reason_code="INSUFFICIENT_STOCK",
                message="Insufficient stock for: " + "; ".join(shortages) + ".",
                breach_amount_inr=round(shortfall_inr, 2),
            )

        return PolicyCheckResult(
            check_code="STOCK_AVAILABILITY",
            passed=True,
            reason_code=None,
            message="All requested SKU quantities are available in stock.",
            breach_amount_inr=0.0,
        )

    def _check_duplicate_window(
        self,
        conn: sqlite3.Connection,
        *,
        party_id: str,
        items: Sequence[ResolvedLineItem],
        current_workflow_id: str | None,
        now: datetime,
    ) -> PolicyCheckResult:
        cutoff_dt = now - timedelta(minutes=self._settings.duplicate_window_minutes)
        sku_ids = sorted({item.sku_id for item in items})
        sku_ph = ",".join("?" for _ in sku_ids)
        state_ph = ",".join("?" for _ in _ACTIVE_DUPLICATE_STATES)
        params: list[object] = [party_id, *_ACTIVE_DUPLICATE_STATES, *sku_ids]

        rows = conn.execute(
            f"SELECT w.workflow_id, w.state, w.created_at, wi.sku_id "
            f"FROM workflows w "
            f"JOIN workflow_items wi ON wi.workflow_id = w.workflow_id "
            f"WHERE w.party_id = ? AND w.state IN ({state_ph}) AND wi.sku_id IN ({sku_ph}) "
            f"ORDER BY w.created_at DESC",
            params,
        ).fetchall()

        self_wf = current_workflow_id.strip() if current_workflow_id else None
        conflicting_wfs: list[str] = []
        conflicting_skus: list[str] = []
        for row in rows:
            wf_id = str(row["workflow_id"])
            if self_wf and wf_id == self_wf:
                continue
            created_dt = datetime.fromisoformat(str(row["created_at"])).astimezone(UTC)
            if created_dt >= cutoff_dt:
                if wf_id not in conflicting_wfs:
                    conflicting_wfs.append(wf_id)
                sku_id = str(row["sku_id"])
                if sku_id not in conflicting_skus:
                    conflicting_skus.append(sku_id)

        if conflicting_wfs:
            return PolicyCheckResult(
                check_code="DUPLICATE_WINDOW",
                passed=False,
                reason_code="DUPLICATE_ORDER_WINDOW",
                message=(
                    f"Duplicate order detected within {self._settings.duplicate_window_minutes}m "
                    f"window (workflows={', '.join(conflicting_wfs)}; "
                    f"skus={', '.join(conflicting_skus)})."
                ),
                breach_amount_inr=0.0,
            )

        return PolicyCheckResult(
            check_code="DUPLICATE_WINDOW",
            passed=True,
            reason_code=None,
            message=(
                f"No duplicate orders found within {self._settings.duplicate_window_minutes}m "
                f"window."
            ),
            breach_amount_inr=0.0,
        )

    def _check_credit_limit(
        self,
        *,
        party_row: sqlite3.Row,
        payment_mode: PaymentMode,
        total_inr: float,
        split_credit_inr: float,
    ) -> PolicyCheckResult:
        if payment_mode in (PaymentMode.CASH, PaymentMode.UPI):
            credit_exposure = 0.0
        elif payment_mode == PaymentMode.SPLIT:
            credit_exposure = round(float(split_credit_inr), 2)
        else:
            credit_exposure = total_inr

        if credit_exposure == 0.0:
            return PolicyCheckResult(
                check_code="CREDIT_LIMIT",
                passed=True,
                reason_code=None,
                message=f"No credit exposure for {payment_mode.value} settlement.",
                breach_amount_inr=0.0,
            )

        live_balance = float(party_row["current_balance_inr"])
        live_limit = float(party_row["credit_limit_inr"])
        projected = round(live_balance + credit_exposure, 2)
        if projected > live_limit:
            breach = round(projected - live_limit, 2)
            return PolicyCheckResult(
                check_code="CREDIT_LIMIT",
                passed=False,
                reason_code="CREDIT_LIMIT_EXCEEDED",
                message=(
                    f"Credit limit exceeded for {party_row['canonical_name']}: "
                    f"projected ₹{projected:,.2f} vs limit ₹{live_limit:,.2f} "
                    f"(breach ₹{breach:,.2f})."
                ),
                breach_amount_inr=breach,
            )

        return PolicyCheckResult(
            check_code="CREDIT_LIMIT",
            passed=True,
            reason_code=None,
            message=(
                f"Credit check passed (projected ₹{projected:,.2f} <= limit ₹{live_limit:,.2f})."
            ),
            breach_amount_inr=0.0,
        )

    def _check_high_value_ceiling(self, total_inr: float) -> PolicyCheckResult:
        ceiling = self._settings.high_value_ceiling_inr
        if total_inr > ceiling:
            breach = round(total_inr - ceiling, 2)
            return PolicyCheckResult(
                check_code="HIGH_VALUE_CEILING",
                passed=False,
                reason_code="HIGH_VALUE_ORDER_CEILING",
                message=(
                    f"Order total ₹{total_inr:,.2f} exceeds high-value ceiling ₹{ceiling:,.2f} "
                    f"(excess ₹{breach:,.2f})."
                ),
                breach_amount_inr=breach,
            )
        return PolicyCheckResult(
            check_code="HIGH_VALUE_CEILING",
            passed=True,
            reason_code=None,
            message=f"Order total ₹{total_inr:,.2f} is within ceiling ₹{ceiling:,.2f}.",
            breach_amount_inr=0.0,
        )

    def evaluate(
        self,
        *,
        party_id: str,
        items: Sequence[ResolvedLineItem],
        payment_mode: PaymentMode = PaymentMode.CREDIT,
        split_credit_inr: float = 0.0,
        split_upi_inr: float = 0.0,
        current_workflow_id: str | None = None,
        reference_now: datetime | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> PolicyEvaluationSummary:
        """Evaluate all 4 deterministic business rules without short-circuiting."""
        clean_party_id = party_id.strip()
        if not clean_party_id:
            raise DomainValidationError("party_id must not be empty.")
        if not items:
            raise DomainValidationError("Policy evaluation requires at least one line item.")

        now = _normalize_utc_now(reference_now)
        total_inr = round(sum(item.line_total_inr for item in items), 2)
        _validate_split_math(
            payment_mode=payment_mode,
            total_inr=total_inr,
            split_credit_inr=float(split_credit_inr),
            split_upi_inr=float(split_upi_inr),
        )

        with self._conn_ctx(conn) as ro_conn:
            party_row = self._fetch_live_party(ro_conn, clean_party_id)
            stock_check = self._check_stock(ro_conn, items)
            dup_check = self._check_duplicate_window(
                ro_conn,
                party_id=clean_party_id,
                items=items,
                current_workflow_id=current_workflow_id,
                now=now,
            )

        credit_check = self._check_credit_limit(
            party_row=party_row,
            payment_mode=payment_mode,
            total_inr=total_inr,
            split_credit_inr=float(split_credit_inr),
        )
        ceiling_check = self._check_high_value_ceiling(total_inr)
        checks = (stock_check, dup_check, credit_check, ceiling_check)

        failed = [c for c in checks if not c.passed]
        if not failed:
            return PolicyEvaluationSummary(
                policy_status=PolicyStatus.CLEAR,
                requires_hitl=False,
                primary_reason_code=None,
                max_breach_amount_inr=0.0,
                checks=checks,
                recovery_plans=(),
            )

        failed_reasons = {c.reason_code for c in failed if c.reason_code}
        primary_reason = next(
            (code for code in _REASON_PRIORITY if code in failed_reasons),
            failed[0].reason_code,
        )
        max_breach = round(max(c.breach_amount_inr for c in failed), 2)
        return PolicyEvaluationSummary(
            policy_status=PolicyStatus.EXCEPTION,
            requires_hitl=True,
            primary_reason_code=primary_reason,
            max_breach_amount_inr=max_breach,
            checks=checks,
            recovery_plans=(),
        )
