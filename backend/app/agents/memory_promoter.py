"""Agent 5: Commit-only operational memory lookup and promotion gate (I-03/I-04/I-06)."""

import json
import sqlite3
import uuid
from collections.abc import Sequence
from contextlib import nullcontext
from datetime import UTC, datetime

from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import (
    DomainValidationError,
    EntityNotFoundError,
    InvalidStateTransitionError,
    LedgerEntryType,
    PartyMemorySnapshot,
    PaymentMode,
    ReceiptLanguage,
    WorkflowState,
)

_MAX_TOP_SKUS = 5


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


def _parse_top_skus(raw_json: str | None) -> tuple[str, ...]:
    """Parse JSON-encoded SKU list into a deduplicated tuple of non-empty SKU IDs."""
    if not raw_json:
        return ()
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError:
        return ()
    if not isinstance(parsed, list):
        return ()
    seen: list[str] = []
    for item in parsed:
        if isinstance(item, str):
            clean = item.strip()
            if clean and clean not in seen:
                seen.append(clean)
    return tuple(seen)


def _merge_top_skus(
    new_skus: Sequence[str],
    existing_skus: Sequence[str],
) -> tuple[str, ...]:
    """Merge newly committed SKUs ahead of existing ones, capped at _MAX_TOP_SKUS."""
    merged: list[str] = []
    for sku in (*new_skus, *existing_skus):
        clean = sku.strip()
        if clean and clean not in merged:
            merged.append(clean)
        if len(merged) >= _MAX_TOP_SKUS:
            break
    return tuple(merged)


def _row_to_snapshot(party_id: str, row: sqlite3.Row) -> PartyMemorySnapshot:
    """Project a party_operational_memory SQLite row to an immutable PartyMemorySnapshot."""
    raw_mode = row["default_payment_mode"]
    payment_mode = PaymentMode(str(raw_mode)) if raw_mode is not None else None
    raw_van = row["preferred_van_id"]
    preferred_van = str(raw_van).strip() if raw_van and str(raw_van).strip() else None
    return PartyMemorySnapshot(
        party_id=party_id,
        memory_hit=True,
        preferred_van_id=preferred_van,
        default_payment_mode=payment_mode,
        receipt_language=ReceiptLanguage(str(row["receipt_language"])),
        top_skus=_parse_top_skus(row["top_skus_json"]),
        source_tx_count=int(row["source_tx_count"]),
        last_promoted_tx_id=str(row["last_promoted_tx_id"]),
    )


class MemoryPromoter:
    """Agent 5: Read-only preference lookup + strictly commit-gated memory promotion."""

    def __init__(self, db: DatabaseManager, settings: Settings | None = None) -> None:
        self._db = db
        self._settings = settings or get_settings()

    def _read_ctx(self, conn: sqlite3.Connection | None):
        if conn is not None:
            return nullcontext(conn)
        return self._db.read_only_connection()

    def get_party_memory(
        self,
        *,
        party_id: str,
        conn: sqlite3.Connection | None = None,
    ) -> PartyMemorySnapshot:
        """Read-only lookup of commit-promoted buyer preferences (I-03/I-06)."""
        clean_party = party_id.strip()
        if not clean_party:
            raise DomainValidationError("party_id must not be empty.")

        with self._read_ctx(conn) as ro_conn:
            party_row = ro_conn.execute(
                "SELECT party_id FROM parties WHERE party_id = ?",
                (clean_party,),
            ).fetchone()
            if party_row is None:
                raise EntityNotFoundError(
                    f"Party not found during memory lookup: '{clean_party}'.",
                    details={"party_id": clean_party},
                )

            mem_row = ro_conn.execute(
                "SELECT party_id, preferred_van_id, default_payment_mode, "
                "receipt_language, top_skus_json, source_tx_count, last_promoted_tx_id "
                "FROM party_operational_memory WHERE party_id = ?",
                (clean_party,),
            ).fetchone()

        if mem_row is None:
            return PartyMemorySnapshot(
                party_id=clean_party,
                memory_hit=False,
                source_tx_count=0,
            )
        return _row_to_snapshot(clean_party, mem_row)

    def promote_from_commit(
        self,
        *,
        workflow_id: str,
        ledger_tx_id: str,
        receipt_language: ReceiptLanguage | None = None,
        reference_now: datetime | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> PartyMemorySnapshot:
        """Promote operational memory exclusively from a COMMITTED DEBIT_DISPATCH (I-03/I-04)."""
        clean_wf = workflow_id.strip()
        clean_tx = ledger_tx_id.strip()
        if not clean_wf:
            raise DomainValidationError("workflow_id must not be empty.")
        if not clean_tx:
            raise DomainValidationError("ledger_tx_id must not be empty.")
        if conn is None:
            raise DomainValidationError(
                "promote_from_commit requires an active commit transaction connection (I-06)."
            )

        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()

        wf_row = conn.execute(
            "SELECT workflow_id, state, party_id, payment_mode, van_id "
            "FROM workflows WHERE workflow_id = ?",
            (clean_wf,),
        ).fetchone()
        if wf_row is None:
            raise EntityNotFoundError(
                f"Workflow not found for memory promotion: '{clean_wf}'.",
                details={"workflow_id": clean_wf},
            )

        wf_state = WorkflowState(str(wf_row["state"]))
        if wf_state != WorkflowState.COMMITTED:
            raise InvalidStateTransitionError(
                f"Cannot promote operational memory from workflow in state '{wf_state.value}'.",
                details={"workflow_id": clean_wf, "current_state": wf_state.value},
            )

        raw_party = wf_row["party_id"]
        if raw_party is None or not str(raw_party).strip():
            raise DomainValidationError(
                "Committed workflow must reference a valid party_id for memory promotion.",
                details={"workflow_id": clean_wf},
            )
        clean_party = str(raw_party).strip()

        tx_row = conn.execute(
            "SELECT tx_id, workflow_id, party_id, entry_type "
            "FROM double_entry_ledger WHERE tx_id = ?",
            (clean_tx,),
        ).fetchone()
        if tx_row is None:
            raise EntityNotFoundError(
                f"Ledger transaction not found for memory promotion: '{clean_tx}'.",
                details={"ledger_tx_id": clean_tx},
            )

        tx_entry_type = str(tx_row["entry_type"])
        tx_wf = str(tx_row["workflow_id"]) if tx_row["workflow_id"] is not None else None
        tx_party = str(tx_row["party_id"])
        if (
            tx_entry_type != LedgerEntryType.DEBIT_DISPATCH.value
            or tx_wf != clean_wf
            or tx_party != clean_party
        ):
            raise InvalidStateTransitionError(
                "Ledger transaction does not match a committed DEBIT_DISPATCH for this workflow.",
                details={
                    "ledger_tx_id": clean_tx,
                    "entry_type": tx_entry_type,
                    "tx_workflow_id": tx_wf,
                    "expected_workflow_id": clean_wf,
                    "tx_party_id": tx_party,
                    "expected_party_id": clean_party,
                },
            )

        existing = conn.execute(
            "SELECT memory_id, party_id, preferred_van_id, default_payment_mode, "
            "receipt_language, top_skus_json, source_tx_count, last_promoted_tx_id "
            "FROM party_operational_memory WHERE party_id = ?",
            (clean_party,),
        ).fetchone()

        if existing is not None and str(existing["last_promoted_tx_id"]) == clean_tx:
            return _row_to_snapshot(clean_party, existing)

        item_rows = conn.execute(
            "SELECT sku_id FROM workflow_items WHERE workflow_id = ? ORDER BY rowid ASC",
            (clean_wf,),
        ).fetchall()
        new_skus = [str(r["sku_id"]) for r in item_rows]
        existing_skus = _parse_top_skus(existing["top_skus_json"]) if existing is not None else ()
        merged_skus = _merge_top_skus(new_skus, existing_skus)

        raw_van = wf_row["van_id"]
        wf_van = str(raw_van).strip() if raw_van and str(raw_van).strip() else None
        existing_van = (
            str(existing["preferred_van_id"]).strip()
            if existing is not None
            and existing["preferred_van_id"] is not None
            and str(existing["preferred_van_id"]).strip()
            else None
        )
        preferred_van = wf_van if wf_van is not None else existing_van

        default_payment_mode = PaymentMode(str(wf_row["payment_mode"]))
        if receipt_language is not None:
            resolved_lang = receipt_language
        elif existing is not None:
            resolved_lang = ReceiptLanguage(str(existing["receipt_language"]))
        else:
            resolved_lang = ReceiptLanguage.HINGLISH

        if existing is None:
            new_count = 1
            memory_id = f"MEM-{uuid.uuid4().hex[:10].upper()}"
            conn.execute(
                """
                INSERT INTO party_operational_memory (
                    memory_id, party_id, preferred_van_id, default_payment_mode,
                    receipt_language, top_skus_json, source_tx_count,
                    last_promoted_tx_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    memory_id,
                    clean_party,
                    preferred_van,
                    default_payment_mode.value,
                    resolved_lang.value,
                    json.dumps(list(merged_skus)),
                    new_count,
                    clean_tx,
                    now_iso,
                ),
            )
        else:
            new_count = int(existing["source_tx_count"]) + 1
            conn.execute(
                """
                UPDATE party_operational_memory
                SET preferred_van_id = ?,
                    default_payment_mode = ?,
                    receipt_language = ?,
                    top_skus_json = ?,
                    source_tx_count = source_tx_count + 1,
                    last_promoted_tx_id = ?,
                    updated_at = ?
                WHERE party_id = ?
                """,
                (
                    preferred_van,
                    default_payment_mode.value,
                    resolved_lang.value,
                    json.dumps(list(merged_skus)),
                    clean_tx,
                    now_iso,
                    clean_party,
                ),
            )

        return PartyMemorySnapshot(
            party_id=clean_party,
            memory_hit=True,
            preferred_van_id=preferred_van,
            default_payment_mode=default_payment_mode,
            receipt_language=resolved_lang,
            top_skus=merged_skus,
            source_tx_count=new_count,
            last_promoted_tx_id=clean_tx,
        )
