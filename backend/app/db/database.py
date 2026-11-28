"""Canonical SQLite WAL persistence layer for VaniOps (VAANIOPS-PS02)."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import get_settings

EXPECTED_TABLES: tuple[str, ...] = (
    "parties",
    "inventory_skus",
    "workflows",
    "workflow_items",
    "hitl_approvals",
    "risk_briefs",
    "double_entry_ledger",
    "dispatch_tickets",
    "reorder_purchase_orders",
    "party_operational_memory",
    "audit_events",
    "session_usage_metrics",
)

EXPECTED_TRIGGERS: tuple[str, ...] = (
    "trg_ledger_no_update",
    "trg_ledger_no_delete",
    "trg_audit_no_update",
    "trg_audit_no_delete",
)

_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS parties (
        party_id TEXT PRIMARY KEY,
        canonical_name TEXT NOT NULL,
        aliases_json TEXT NOT NULL DEFAULT '[]',
        phone TEXT NOT NULL,
        gstin TEXT NOT NULL,
        credit_limit_inr REAL NOT NULL CHECK (credit_limit_inr >= 0),
        current_balance_inr REAL NOT NULL DEFAULT 0.0 CHECK (current_balance_inr >= 0),
        tier TEXT NOT NULL DEFAULT 'STANDARD'
            CHECK (tier IN ('STANDARD', 'GOLD', 'PRIORITY')),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS inventory_skus (
        sku_id TEXT PRIMARY KEY,
        canonical_name TEXT NOT NULL,
        aliases_json TEXT NOT NULL DEFAULT '[]',
        base_unit TEXT NOT NULL CHECK (base_unit IN ('PACK', 'CASE', 'SACK', 'KG')),
        pack_to_base_qty INTEGER NOT NULL DEFAULT 1 CHECK (pack_to_base_qty > 0),
        case_to_base_qty INTEGER NOT NULL DEFAULT 1 CHECK (case_to_base_qty > 0),
        unit_price_inr REAL NOT NULL CHECK (unit_price_inr >= 0),
        gst_rate_pct REAL NOT NULL DEFAULT 0.0
            CHECK (gst_rate_pct >= 0 AND gst_rate_pct <= 28),
        stock_base_qty INTEGER NOT NULL CHECK (stock_base_qty >= 0),
        reserved_base_qty INTEGER NOT NULL DEFAULT 0 CHECK (reserved_base_qty >= 0),
        reorder_threshold_qty INTEGER NOT NULL DEFAULT 0 CHECK (reorder_threshold_qty >= 0),
        preferred_vendor_name TEXT NOT NULL,
        batch_code TEXT NOT NULL,
        batch_expiry_date TEXT NOT NULL,
        alternate_sku_id TEXT REFERENCES inventory_skus(sku_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS workflows (
        workflow_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        actor_id TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN (
            'DRAFT',
            'VALIDATING',
            'DISAMBIGUATION_REQUIRED',
            'AWAITING_HITL_APPROVAL',
            'AWAITING_VOICE_CONFIRM',
            'COMMITTED',
            'REVERSED',
            'REJECTED',
            'EXPIRED'
        )),
        state_version INTEGER NOT NULL DEFAULT 1 CHECK (state_version >= 1),
        party_id TEXT REFERENCES parties(party_id),
        payment_mode TEXT NOT NULL DEFAULT 'CREDIT'
            CHECK (payment_mode IN ('CREDIT', 'UPI', 'CASH', 'SPLIT')),
        split_credit_inr REAL NOT NULL DEFAULT 0.0 CHECK (split_credit_inr >= 0),
        split_upi_inr REAL NOT NULL DEFAULT 0.0 CHECK (split_upi_inr >= 0),
        van_id TEXT,
        source_modality TEXT NOT NULL DEFAULT 'voice'
            CHECK (source_modality IN ('voice', 'vision_parchi', 'api')),
        payload_canonical_json TEXT NOT NULL,
        payload_hash TEXT NOT NULL,
        policy_status TEXT NOT NULL DEFAULT 'UNVALIDATED'
            CHECK (policy_status IN ('UNVALIDATED', 'CLEAR', 'EXCEPTION', 'AMBIGUOUS')),
        total_inr REAL NOT NULL DEFAULT 0.0 CHECK (total_inr >= 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS workflow_items (
        item_id TEXT PRIMARY KEY,
        workflow_id TEXT NOT NULL REFERENCES workflows(workflow_id) ON DELETE CASCADE,
        sku_id TEXT NOT NULL REFERENCES inventory_skus(sku_id),
        spoken_unit TEXT NOT NULL,
        normalized_unit TEXT NOT NULL CHECK (normalized_unit IN ('PACK', 'CASE', 'SACK', 'KG')),
        qty INTEGER NOT NULL CHECK (qty > 0),
        base_qty INTEGER NOT NULL CHECK (base_qty > 0),
        line_total_inr REAL NOT NULL CHECK (line_total_inr >= 0),
        match_confidence REAL NOT NULL
            CHECK (match_confidence >= 0.0 AND match_confidence <= 1.0)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS hitl_approvals (
        approval_id TEXT PRIMARY KEY,
        workflow_id TEXT NOT NULL REFERENCES workflows(workflow_id),
        state_version INTEGER NOT NULL CHECK (state_version >= 1),
        payload_hash TEXT NOT NULL,
        reason_code TEXT NOT NULL,
        breach_amount_inr REAL NOT NULL DEFAULT 0.0 CHECK (breach_amount_inr >= 0),
        status TEXT NOT NULL CHECK (status IN (
            'PENDING',
            'APPROVED',
            'REJECTED',
            'EXPIRED',
            'SUPERSEDED'
        )),
        supervisor_id TEXT,
        decision_note TEXT,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        decided_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS risk_briefs (
        brief_id TEXT PRIMARY KEY,
        workflow_id TEXT NOT NULL REFERENCES workflows(workflow_id),
        state_version INTEGER NOT NULL CHECK (state_version >= 1),
        volume_spike_ratio REAL NOT NULL DEFAULT 1.0 CHECK (volume_spike_ratio >= 0),
        overdue_days_max INTEGER NOT NULL DEFAULT 0 CHECK (overdue_days_max >= 0),
        fefo_alert INTEGER NOT NULL DEFAULT 0 CHECK (fefo_alert IN (0, 1)),
        severity TEXT NOT NULL CHECK (severity IN ('LOW', 'ELEVATED', 'HIGH')),
        summary_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS double_entry_ledger (
        tx_id TEXT PRIMARY KEY,
        workflow_id TEXT REFERENCES workflows(workflow_id),
        party_id TEXT NOT NULL REFERENCES parties(party_id),
        entry_type TEXT NOT NULL CHECK (entry_type IN ('DEBIT_DISPATCH', 'REVERSAL', 'PAYMENT')),
        amount_inr REAL NOT NULL CHECK (amount_inr > 0),
        gst_inr REAL NOT NULL DEFAULT 0.0 CHECK (gst_inr >= 0),
        reverses_tx_id TEXT REFERENCES double_entry_ledger(tx_id),
        settles_tx_id TEXT REFERENCES double_entry_ledger(tx_id),
        due_date TEXT,
        idempotency_key TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL,
        CHECK (entry_type != 'REVERSAL' OR reverses_tx_id IS NOT NULL)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS dispatch_tickets (
        ticket_no TEXT PRIMARY KEY,
        workflow_id TEXT NOT NULL UNIQUE REFERENCES workflows(workflow_id),
        van_id TEXT,
        status TEXT NOT NULL CHECK (status IN ('QUEUED', 'CANCELLED', 'DISPATCHED')),
        receipt_hi TEXT NOT NULL DEFAULT '',
        receipt_en TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reorder_purchase_orders (
        po_id TEXT PRIMARY KEY,
        trigger_workflow_id TEXT NOT NULL REFERENCES workflows(workflow_id),
        sku_id TEXT NOT NULL REFERENCES inventory_skus(sku_id),
        vendor_name TEXT NOT NULL,
        suggested_qty INTEGER NOT NULL CHECK (suggested_qty > 0),
        estimated_cost_inr REAL NOT NULL CHECK (estimated_cost_inr >= 0),
        status TEXT NOT NULL CHECK (status IN (
            'AWAITING_HITL_APPROVAL',
            'APPROVED',
            'VOIDED_BY_REVERSAL',
            'REJECTED'
        )),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS party_operational_memory (
        memory_id TEXT PRIMARY KEY,
        party_id TEXT NOT NULL UNIQUE REFERENCES parties(party_id),
        preferred_van_id TEXT,
        default_payment_mode TEXT
            CHECK (default_payment_mode IN ('CREDIT', 'UPI', 'CASH', 'SPLIT')),
        receipt_language TEXT NOT NULL DEFAULT 'hinglish'
            CHECK (receipt_language IN ('hi', 'hinglish', 'en')),
        top_skus_json TEXT NOT NULL DEFAULT '[]',
        source_tx_count INTEGER NOT NULL DEFAULT 1 CHECK (source_tx_count >= 1),
        last_promoted_tx_id TEXT NOT NULL REFERENCES double_entry_ledger(tx_id),
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_events (
        event_id TEXT PRIMARY KEY,
        actor_id TEXT NOT NULL,
        session_id TEXT NOT NULL,
        workflow_id TEXT REFERENCES workflows(workflow_id),
        state_version INTEGER,
        action_id TEXT NOT NULL,
        tool_name TEXT NOT NULL,
        payload_hash TEXT,
        approval_id TEXT,
        ledger_tx_id TEXT,
        outcome TEXT NOT NULL,
        latency_ms REAL NOT NULL DEFAULT 0.0 CHECK (latency_ms >= 0),
        detail_json TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS session_usage_metrics (
        metric_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        workflow_id TEXT REFERENCES workflows(workflow_id),
        audio_in_tokens INTEGER NOT NULL DEFAULT 0 CHECK (audio_in_tokens >= 0),
        audio_out_tokens INTEGER NOT NULL DEFAULT 0 CHECK (audio_out_tokens >= 0),
        text_tokens INTEGER NOT NULL DEFAULT 0 CHECK (text_tokens >= 0),
        ttfa_ms REAL NOT NULL DEFAULT 0.0 CHECK (ttfa_ms >= 0),
        tool_latency_ms REAL NOT NULL DEFAULT 0.0 CHECK (tool_latency_ms >= 0),
        estimated_cost_usd REAL NOT NULL DEFAULT 0.0 CHECK (estimated_cost_usd >= 0),
        estimated_cost_inr REAL NOT NULL DEFAULT 0.0 CHECK (estimated_cost_inr >= 0),
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_workflows_session_state ON workflows(session_id, state)",
    "CREATE INDEX IF NOT EXISTS idx_workflows_party_created ON workflows(party_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_workflow_items_workflow ON workflow_items(workflow_id)",
    (
        "CREATE INDEX IF NOT EXISTS idx_hitl_approvals_workflow_status "
        "ON hitl_approvals(workflow_id, status)"
    ),
    (
        "CREATE INDEX IF NOT EXISTS idx_risk_briefs_workflow_version "
        "ON risk_briefs(workflow_id, state_version)"
    ),
    (
        "CREATE INDEX IF NOT EXISTS idx_ledger_party_created "
        "ON double_entry_ledger(party_id, created_at)"
    ),
    (
        "CREATE INDEX IF NOT EXISTS idx_reorder_po_trigger_workflow "
        "ON reorder_purchase_orders(trigger_workflow_id, status)"
    ),
    "CREATE INDEX IF NOT EXISTS idx_audit_events_workflow ON audit_events(workflow_id, created_at)",
    (
        "CREATE INDEX IF NOT EXISTS idx_usage_metrics_session "
        "ON session_usage_metrics(session_id, created_at)"
    ),
    (
        "CREATE TRIGGER IF NOT EXISTS trg_ledger_no_update "
        "BEFORE UPDATE ON double_entry_ledger "
        "BEGIN "
        "SELECT RAISE(ABORT, "
        "'double_entry_ledger is strictly append-only; insert a REVERSAL or PAYMENT entry'); "
        "END"
    ),
    (
        "CREATE TRIGGER IF NOT EXISTS trg_ledger_no_delete "
        "BEFORE DELETE ON double_entry_ledger "
        "BEGIN "
        "SELECT RAISE(ABORT, "
        "'double_entry_ledger is strictly append-only; deletes are forbidden'); "
        "END"
    ),
    (
        "CREATE TRIGGER IF NOT EXISTS trg_audit_no_update "
        "BEFORE UPDATE ON audit_events "
        "BEGIN "
        "SELECT RAISE(ABORT, 'audit_events is strictly append-only; updates are forbidden'); "
        "END"
    ),
    (
        "CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete "
        "BEFORE DELETE ON audit_events "
        "BEGIN "
        "SELECT RAISE(ABORT, 'audit_events is strictly append-only; deletes are forbidden'); "
        "END"
    ),
)


def utc_now_iso() -> str:
    """Return current timezone-aware UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


class DatabaseManager:
    """Single-authority SQLite WAL persistence manager with physical read-only isolation."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None:
            resolved = get_settings().resolved_db_path
        else:
            resolved = Path(db_path).resolve()
        self._db_path = resolved

    @property
    def db_path(self) -> Path:
        """Return resolved filesystem path of the SQLite database."""
        return self._db_path

    def initialize_schema(self) -> None:
        """Enable WAL mode and idempotently create all tables, indexes, and triggers."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        wal_conn = sqlite3.connect(self._db_path, isolation_level=None)
        try:
            wal_conn.execute("PRAGMA busy_timeout = 5000")
            wal_conn.execute("PRAGMA journal_mode = WAL")
        finally:
            wal_conn.close()

        with self.write_transaction() as conn:
            for statement in _SCHEMA_STATEMENTS:
                conn.execute(statement)

    @contextmanager
    def write_transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection inside an explicit BEGIN IMMEDIATE write transaction."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._db_path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            if conn.in_transaction:
                conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @contextmanager
    def read_connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a standard snapshot read connection with foreign keys enabled."""
        if not self._db_path.exists():
            raise FileNotFoundError(
                f"Cannot open read connection; database file missing: {self._db_path}"
            )
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 5000")
            yield conn
        finally:
            conn.close()

    @contextmanager
    def read_only_connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a physically read-only URI connection (I-06 isolation for RiskSentinel)."""
        if not self._db_path.exists():
            raise FileNotFoundError(
                f"Cannot open read-only connection; database file missing: {self._db_path}"
            )
        uri = f"{self._db_path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA query_only = ON")
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 5000")
            yield conn
        finally:
            conn.close()

    def health_check(self) -> dict[str, Any]:
        """Verify WAL mode, foreign keys, expected tables, and append-only triggers."""
        with self.read_only_connection() as conn:
            journal_row = conn.execute("PRAGMA journal_mode").fetchone()
            fk_row = conn.execute("PRAGMA foreign_keys").fetchone()
            journal_mode = str(journal_row[0]).lower() if journal_row else ""
            foreign_keys = bool(fk_row[0]) if fk_row else False

            table_rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
            trigger_rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger'"
            ).fetchall()

        existing_tables = {row["name"] for row in table_rows}
        existing_triggers = {row["name"] for row in trigger_rows}
        missing_tables = [t for t in EXPECTED_TABLES if t not in existing_tables]
        missing_triggers = [t for t in EXPECTED_TRIGGERS if t not in existing_triggers]

        ok = (
            journal_mode == "wal"
            and foreign_keys
            and not missing_tables
            and not missing_triggers
        )
        return {
            "ok": ok,
            "db_path": str(self._db_path),
            "journal_mode": journal_mode,
            "foreign_keys": foreign_keys,
            "missing_tables": missing_tables,
            "missing_triggers": missing_triggers,
        }


def get_db_manager(db_path: Path | str | None = None) -> DatabaseManager:
    """Return a DatabaseManager bound to the specified or configured SQLite path."""
    return DatabaseManager(db_path=db_path)
