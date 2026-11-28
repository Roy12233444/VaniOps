"""Agent 2: Read-only async background risk and anomaly sentinel (I-06 enforced)."""

import sqlite3
import uuid
from collections.abc import Sequence
from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta

from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import (
    DomainValidationError,
    EntityNotFoundError,
    ResolvedLineItem,
    RiskBriefSnapshot,
    RiskSeverity,
)

_SPIKE_LOOKBACK_DAYS = 35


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


class RiskSentinel:
    """Strictly read-only anomaly & risk analyzer for Supervisor HITL enrichment (I-06)."""

    def __init__(self, db: DatabaseManager, settings: Settings | None = None) -> None:
        self._db = db
        self._settings = settings or get_settings()

    def _conn_ctx(self, conn: sqlite3.Connection | None):
        if conn is not None:
            return nullcontext(conn)
        return self._db.read_only_connection()

    def _verify_entities(
        self,
        conn: sqlite3.Connection,
        *,
        party_id: str,
        sku_ids: Sequence[str],
    ) -> dict[str, sqlite3.Row]:
        party_row = conn.execute(
            "SELECT party_id FROM parties WHERE party_id = ?",
            (party_id,),
        ).fetchone()
        if party_row is None:
            raise EntityNotFoundError(
                f"Party not found during risk analysis: '{party_id}'.",
                details={"party_id": party_id},
            )

        placeholders = ",".join("?" for _ in sku_ids)
        sku_rows = conn.execute(
            f"SELECT sku_id, canonical_name, batch_code, batch_expiry_date "
            f"FROM inventory_skus WHERE sku_id IN ({placeholders})",
            list(sku_ids),
        ).fetchall()
        sku_map = {str(r["sku_id"]): r for r in sku_rows}
        missing = [sid for sid in sku_ids if sid not in sku_map]
        if missing:
            raise EntityNotFoundError(
                f"SKU not found during risk analysis: '{missing[0]}'.",
                details={"missing_sku_ids": missing},
            )
        return sku_map

    def _compute_volume_spike(
        self,
        conn: sqlite3.Connection,
        *,
        party_id: str,
        workflow_id: str,
        requested_by_sku: dict[str, int],
        sku_map: dict[str, sqlite3.Row],
        now: datetime,
    ) -> tuple[float, str | None]:
        cutoff_dt = now - timedelta(days=_SPIKE_LOOKBACK_DAYS)
        max_ratio = 1.0
        top_sku_name: str | None = None
        found_history = False

        for sku_id, req_base in requested_by_sku.items():
            rows = conn.execute(
                "SELECT w.workflow_id, w.created_at, wi.base_qty "
                "FROM workflows w "
                "JOIN workflow_items wi ON wi.workflow_id = w.workflow_id "
                "WHERE w.party_id = ? AND w.state = 'COMMITTED' "
                "AND wi.sku_id = ? AND w.workflow_id != ?",
                (party_id, sku_id, workflow_id),
            ).fetchall()

            wf_totals: dict[str, int] = {}
            for row in rows:
                created_dt = datetime.fromisoformat(str(row["created_at"])).astimezone(UTC)
                if created_dt >= cutoff_dt:
                    wf_id = str(row["workflow_id"])
                    wf_totals[wf_id] = wf_totals.get(wf_id, 0) + int(row["base_qty"])

            if not wf_totals:
                continue

            avg_hist = sum(wf_totals.values()) / len(wf_totals)
            if avg_hist <= 0:
                continue

            ratio = round(req_base / avg_hist, 2)
            if not found_history or ratio > max_ratio:
                found_history = True
                max_ratio = ratio
                top_sku_name = str(sku_map[sku_id]["canonical_name"])

        return (max_ratio if found_history else 1.0), top_sku_name

    def _compute_overdue_aging(
        self,
        conn: sqlite3.Connection,
        *,
        party_id: str,
        now_date: date,
    ) -> tuple[int, int]:
        rows = conn.execute(
            "SELECT d.due_date "
            "FROM double_entry_ledger d "
            "WHERE d.party_id = ? "
            "AND d.entry_type = 'DEBIT_DISPATCH' "
            "AND d.due_date IS NOT NULL "
            "AND NOT EXISTS ("
            "    SELECT 1 FROM double_entry_ledger pay "
            "    WHERE pay.entry_type = 'PAYMENT' AND pay.settles_tx_id = d.tx_id"
            ") "
            "AND NOT EXISTS ("
            "    SELECT 1 FROM double_entry_ledger rev "
            "    WHERE rev.entry_type = 'REVERSAL' AND rev.reverses_tx_id = d.tx_id"
            ")",
            (party_id,),
        ).fetchall()

        positive_days: list[int] = []
        for row in rows:
            days_past = (now_date - date.fromisoformat(str(row["due_date"]))).days
            if days_past > 0:
                positive_days.append(days_past)

        overdue_max = max(positive_days, default=0)
        overdue_count = sum(1 for d in positive_days if d >= self._settings.overdue_aging_days)
        return overdue_max, overdue_count

    def _compute_fefo_alerts(
        self,
        sku_map: dict[str, sqlite3.Row],
        *,
        now_date: date,
    ) -> list[tuple[str, str, int]]:
        alerts: list[tuple[str, str, int]] = []
        for sku_id in sorted(sku_map.keys()):
            row = sku_map[sku_id]
            days_left = (date.fromisoformat(str(row["batch_expiry_date"])) - now_date).days
            if days_left <= self._settings.fefo_alert_days:
                alerts.append(
                    (
                        str(row["canonical_name"]),
                        str(row["batch_code"]),
                        days_left,
                    )
                )
        return alerts

    def analyze(
        self,
        *,
        workflow_id: str,
        state_version: int,
        party_id: str,
        items: Sequence[ResolvedLineItem],
        reference_now: datetime | None = None,
        brief_id: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> RiskBriefSnapshot:
        """Analyze 4-week volume spikes, overdue aging, and FEFO alerts read-only."""
        clean_wf = workflow_id.strip()
        clean_party = party_id.strip()
        if not clean_wf:
            raise DomainValidationError("workflow_id must not be empty.")
        if state_version < 1:
            raise DomainValidationError(
                "state_version must be >= 1.",
                details={"state_version": state_version},
            )
        if not clean_party:
            raise DomainValidationError("party_id must not be empty.")
        if not items:
            raise DomainValidationError("Risk analysis requires at least one line item.")

        now = _normalize_utc_now(reference_now)
        now_date = now.date()

        requested_by_sku: dict[str, int] = {}
        for item in items:
            requested_by_sku[item.sku_id] = requested_by_sku.get(item.sku_id, 0) + item.base_qty
        sku_ids = sorted(requested_by_sku.keys())

        with self._conn_ctx(conn) as ro_conn:
            sku_map = self._verify_entities(ro_conn, party_id=clean_party, sku_ids=sku_ids)
            spike_ratio, top_spike_sku = self._compute_volume_spike(
                ro_conn,
                party_id=clean_party,
                workflow_id=clean_wf,
                requested_by_sku=requested_by_sku,
                sku_map=sku_map,
                now=now,
            )
            overdue_max, overdue_count = self._compute_overdue_aging(
                ro_conn,
                party_id=clean_party,
                now_date=now_date,
            )

        fefo_alerts = self._compute_fefo_alerts(sku_map, now_date=now_date)
        fefo_flag = bool(fefo_alerts)
        spike_flag = spike_ratio >= self._settings.volume_spike_ratio
        overdue_flag = overdue_max >= self._settings.overdue_aging_days

        flag_count = int(spike_flag) + int(overdue_flag) + int(fefo_flag)
        if flag_count >= 2:
            severity = RiskSeverity.HIGH
        elif flag_count == 1:
            severity = RiskSeverity.ELEVATED
        else:
            severity = RiskSeverity.LOW

        if flag_count == 0:
            summary_hi = (
                "Koi anomaly nahi mili: order volume normal hai, koi overdue bill nahi, "
                "aur sab batches safe expiry window mein hain."
            )
            summary_en = (
                "No anomalies detected: normal order volume, zero overdue invoices, "
                "and all SKU batches within safe expiry window."
            )
        else:
            hi_parts: list[str] = []
            en_parts: list[str] = []
            if spike_flag:
                sku_label = top_spike_sku or "SKU"
                hi_parts.append(f"{sku_label} order avg se {spike_ratio:.2f}x zyada hai")
                en_parts.append(f"{sku_label} volume spike {spike_ratio:.2f}x vs 4-week baseline")
            if overdue_flag:
                hi_parts.append(
                    f"{overdue_count} bill overdue hain (max {overdue_max} din)"
                )
                en_parts.append(
                    f"{overdue_count} overdue invoice(s) (max {overdue_max}d past due)"
                )
            if fefo_flag:
                sku_name, batch_code, days_left = fefo_alerts[0]
                hi_parts.append(
                    f"{sku_name} Batch {batch_code} {days_left} din mein expire hoga (FEFO)"
                )
                en_parts.append(
                    f"{sku_name} Batch {batch_code} expires in {days_left}d (FEFO priority)"
                )
            summary_hi = "Risk Alert: " + "; ".join(hi_parts) + "."
            summary_en = "Risk Alert: " + "; ".join(en_parts) + "."

        resolved_brief_id = (
            brief_id.strip()
            if brief_id and brief_id.strip()
            else f"RISK-{uuid.uuid4().hex[:12].upper()}"
        )
        return RiskBriefSnapshot(
            brief_id=resolved_brief_id,
            workflow_id=clean_wf,
            state_version=state_version,
            volume_spike_ratio=spike_ratio,
            overdue_days_max=overdue_max,
            fefo_alert=fefo_flag,
            severity=severity,
            summary_hinglish=summary_hi,
            summary_en=summary_en,
            created_at=now.isoformat(),
        )
