"""Metered unit-economics and latency telemetry tracker for VaniOps (VAANIOPS-PS02)."""

import sqlite3
import uuid
from contextlib import nullcontext
from datetime import UTC, datetime

from pydantic import Field

from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import DomainModel, DomainValidationError, EntityNotFoundError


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


class UsageMetricSnapshot(DomainModel):
    """Immutable projection of one metered session_usage_metrics row."""

    metric_id: str
    session_id: str
    workflow_id: str | None = None
    audio_in_tokens: int = Field(ge=0)
    audio_out_tokens: int = Field(ge=0)
    text_tokens: int = Field(ge=0)
    ttfa_ms: float = Field(ge=0.0)
    tool_latency_ms: float = Field(ge=0.0)
    estimated_cost_usd: float = Field(ge=0.0)
    estimated_cost_inr: float = Field(ge=0.0)
    created_at: str


class TelemetrySummarySnapshot(DomainModel):
    """Aggregated real-time latency and INR unit-economics ROI vs manual baseline."""

    session_id: str | None = None
    workflow_id: str | None = None
    event_count: int = Field(ge=0)
    audio_in_tokens: int = Field(ge=0)
    audio_out_tokens: int = Field(ge=0)
    text_tokens: int = Field(ge=0)
    latest_ttfa_ms: float = Field(ge=0.0)
    avg_ttfa_ms: float = Field(ge=0.0)
    latest_tool_latency_ms: float = Field(ge=0.0)
    avg_tool_latency_ms: float = Field(ge=0.0)
    total_cost_usd: float = Field(ge=0.0)
    total_cost_inr: float = Field(ge=0.0)
    manual_baseline_inr: float = Field(ge=0.0)
    savings_inr: float
    savings_pct: float


class TelemetryTracker:
    """SQLite-backed latency and token-cost tracker using Settings pricing authority."""

    def __init__(self, db: DatabaseManager, settings: Settings | None = None) -> None:
        self._db = db
        self._settings = settings or get_settings()

    def _read_ctx(self, conn: sqlite3.Connection | None):
        if conn is not None:
            return nullcontext(conn)
        return self._db.read_only_connection()

    def record_usage(
        self,
        *,
        session_id: str,
        workflow_id: str | None = None,
        audio_in_tokens: int = 0,
        audio_out_tokens: int = 0,
        text_tokens: int = 0,
        ttfa_ms: float = 0.0,
        tool_latency_ms: float = 0.0,
        reference_now: datetime | None = None,
    ) -> UsageMetricSnapshot:
        """Persist a metered usage event and compute USD/INR cost via Settings."""
        clean_session = session_id.strip()
        if not clean_session:
            raise DomainValidationError("session_id must not be empty.")
        clean_wf = workflow_id.strip() if workflow_id and workflow_id.strip() else None

        if audio_in_tokens < 0 or audio_out_tokens < 0 or text_tokens < 0:
            raise DomainValidationError("Token counts must be >= 0.")
        if ttfa_ms < 0.0 or tool_latency_ms < 0.0:
            raise DomainValidationError("Latency measurements must be >= 0.0 ms.")

        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()

        cost_usd = self._settings.estimate_cost_usd(
            audio_in_tokens=audio_in_tokens,
            audio_out_tokens=audio_out_tokens,
            text_in_tokens=text_tokens,
        )
        cost_inr = self._settings.estimate_cost_inr(
            audio_in_tokens=audio_in_tokens,
            audio_out_tokens=audio_out_tokens,
            text_in_tokens=text_tokens,
        )
        metric_id = f"MET-{uuid.uuid4().hex[:12].upper()}"
        ttfa_rounded = round(float(ttfa_ms), 2)
        tool_rounded = round(float(tool_latency_ms), 2)

        with self._db.write_transaction() as conn:
            if clean_wf is not None:
                wf_row = conn.execute(
                    "SELECT 1 FROM workflows WHERE workflow_id = ?",
                    (clean_wf,),
                ).fetchone()
                if wf_row is None:
                    raise EntityNotFoundError(
                        f"Workflow not found for telemetry metric: '{clean_wf}'.",
                        details={"workflow_id": clean_wf},
                    )

            conn.execute(
                """
                INSERT INTO session_usage_metrics (
                    metric_id, session_id, workflow_id, audio_in_tokens,
                    audio_out_tokens, text_tokens, ttfa_ms, tool_latency_ms,
                    estimated_cost_usd, estimated_cost_inr, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    metric_id,
                    clean_session,
                    clean_wf,
                    audio_in_tokens,
                    audio_out_tokens,
                    text_tokens,
                    ttfa_rounded,
                    tool_rounded,
                    cost_usd,
                    cost_inr,
                    now_iso,
                ),
            )

        return UsageMetricSnapshot(
            metric_id=metric_id,
            session_id=clean_session,
            workflow_id=clean_wf,
            audio_in_tokens=audio_in_tokens,
            audio_out_tokens=audio_out_tokens,
            text_tokens=text_tokens,
            ttfa_ms=ttfa_rounded,
            tool_latency_ms=tool_rounded,
            estimated_cost_usd=cost_usd,
            estimated_cost_inr=cost_inr,
            created_at=now_iso,
        )

    def get_summary(
        self,
        *,
        session_id: str | None = None,
        workflow_id: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> TelemetrySummarySnapshot:
        """Aggregate metered latency, token counts, and INR ROI read-only (I-06)."""
        clean_session = session_id.strip() if session_id and session_id.strip() else None
        clean_wf = workflow_id.strip() if workflow_id and workflow_id.strip() else None

        clauses: list[str] = []
        params: list[object] = []
        if clean_session is not None:
            clauses.append("session_id = ?")
            params.append(clean_session)
        if clean_wf is not None:
            clauses.append("workflow_id = ?")
            params.append(clean_wf)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = (
            "SELECT audio_in_tokens, audio_out_tokens, text_tokens, "
            "ttfa_ms, tool_latency_ms, estimated_cost_usd, estimated_cost_inr "
            f"FROM session_usage_metrics {where_sql} "
            "ORDER BY created_at ASC, rowid ASC"
        )

        with self._read_ctx(conn) as ro_conn:
            rows = ro_conn.execute(query, params).fetchall()

        event_count = len(rows)
        manual_baseline = round(float(self._settings.manual_op_cost_inr), 2)
        if event_count == 0:
            return TelemetrySummarySnapshot(
                session_id=clean_session,
                workflow_id=clean_wf,
                event_count=0,
                audio_in_tokens=0,
                audio_out_tokens=0,
                text_tokens=0,
                latest_ttfa_ms=0.0,
                avg_ttfa_ms=0.0,
                latest_tool_latency_ms=0.0,
                avg_tool_latency_ms=0.0,
                total_cost_usd=0.0,
                total_cost_inr=0.0,
                manual_baseline_inr=manual_baseline,
                savings_inr=manual_baseline,
                savings_pct=100.0,
            )

        audio_in = sum(int(r["audio_in_tokens"]) for r in rows)
        audio_out = sum(int(r["audio_out_tokens"]) for r in rows)
        text_toks = sum(int(r["text_tokens"]) for r in rows)

        ttfa_vals = [float(r["ttfa_ms"]) for r in rows if float(r["ttfa_ms"]) > 0.0]
        tool_vals = [float(r["tool_latency_ms"]) for r in rows if float(r["tool_latency_ms"]) > 0.0]

        latest_ttfa = round(ttfa_vals[-1], 2) if ttfa_vals else 0.0
        avg_ttfa = round(sum(ttfa_vals) / len(ttfa_vals), 2) if ttfa_vals else 0.0
        latest_tool = round(tool_vals[-1], 2) if tool_vals else 0.0
        avg_tool = round(sum(tool_vals) / len(tool_vals), 2) if tool_vals else 0.0

        total_usd = round(sum(float(r["estimated_cost_usd"]) for r in rows), 6)
        total_inr = round(sum(float(r["estimated_cost_inr"]) for r in rows), 4)
        savings_inr = round(manual_baseline - total_inr, 4)
        savings_pct = (
            round((savings_inr / manual_baseline) * 100.0, 2) if manual_baseline > 0.0 else 0.0
        )

        return TelemetrySummarySnapshot(
            session_id=clean_session,
            workflow_id=clean_wf,
            event_count=event_count,
            audio_in_tokens=audio_in,
            audio_out_tokens=audio_out,
            text_tokens=text_toks,
            latest_ttfa_ms=latest_ttfa,
            avg_ttfa_ms=avg_ttfa,
            latest_tool_latency_ms=latest_tool,
            avg_tool_latency_ms=avg_tool,
            total_cost_usd=total_usd,
            total_cost_inr=total_inr,
            manual_baseline_inr=manual_baseline,
            savings_inr=savings_inr,
            savings_pct=savings_pct,
        )
