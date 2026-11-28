"""Single Mutation Authority (I-06): Atomic workflow lifecycle & ERP state transitions."""

import hmac
import json
import sqlite3
import time
import uuid
from collections.abc import Sequence
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any

from app.agents.memory_promoter import MemoryPromoter
from app.agents.recovery_solver import RecoverySolver
from app.agents.replenishment_agent import ReplenishmentAgent
from app.agents.risk_sentinel import RiskSentinel
from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import (
    AmbiguityIssue,
    ApplyResolutionCommand,
    ApprovalExpiredError,
    CommitOrderCommand,
    CommitResult,
    CommunicationChannel,
    DispatchTicketStatus,
    DomainValidationError,
    EntityNotFoundError,
    HitlApprovalSnapshot,
    HitlStatus,
    InvalidStateTransitionError,
    LedgerEntryType,
    PackagingUnit,
    PaymentMode,
    PolicyCheckResult,
    PolicyStatus,
    ReceiptLanguage,
    RecoveryPlanOption,
    ReorderPoStatus,
    ResolutionType,
    ResolvedLineItem,
    ReversalResult,
    ReverseOrderCommand,
    RiskBriefSnapshot,
    RiskSeverity,
    SourceModality,
    StaleApprovalError,
    SupervisorDecisionCommand,
    UnauthorizedCommitError,
    UpsertDraftCommand,
    WorkflowSnapshot,
    WorkflowState,
    assert_valid_transition,
    canonicalize_and_hash_payload,
    compute_idempotency_key,
)
from app.domain.policy import PolicyEngine
from app.domain.resolver import CatalogResolver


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


def _credit_exposure_inr(
    payment_mode: PaymentMode,
    total_inr: float,
    split_credit_inr: float,
) -> float:
    """Return the portion of an order that increases party credit balance."""
    if payment_mode == PaymentMode.CREDIT:
        return round(total_inr, 2)
    if payment_mode == PaymentMode.SPLIT:
        return round(split_credit_inr, 2)
    return 0.0


class WorkflowService:
    """Single Mutation Authority orchestrating SQLite WAL transactions and all agents (I-06)."""

    def __init__(
        self,
        db: DatabaseManager,
        settings: Settings | None = None,
        *,
        resolver: CatalogResolver | None = None,
        policy: PolicyEngine | None = None,
        recovery: RecoverySolver | None = None,
        risk: RiskSentinel | None = None,
        replenishment: ReplenishmentAgent | None = None,
        memory: MemoryPromoter | None = None,
    ) -> None:
        self._db = db
        self._settings = settings or get_settings()
        self._resolver = resolver or CatalogResolver(db, self._settings)
        self._policy = policy or PolicyEngine(db, self._settings)
        self._recovery = recovery or RecoverySolver(
            db, policy_engine=self._policy, resolver=self._resolver, settings=self._settings
        )
        self._risk = risk or RiskSentinel(db, self._settings)
        self._replenishment = replenishment or ReplenishmentAgent(db, self._settings)
        self._memory = memory or MemoryPromoter(db, self._settings)

    def _read_ctx(self, conn: sqlite3.Connection | None):
        if conn is not None:
            return nullcontext(conn)
        return self._db.read_only_connection()

    def _append_audit_event(
        self,
        conn: sqlite3.Connection,
        *,
        actor_id: str,
        session_id: str,
        workflow_id: str | None,
        state_version: int | None,
        tool_name: str,
        payload_hash: str | None,
        outcome: str,
        latency_ms: float,
        created_at: str,
        approval_id: str | None = None,
        ledger_tx_id: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO audit_events (
                event_id, actor_id, session_id, workflow_id, state_version,
                action_id, tool_name, payload_hash, approval_id, ledger_tx_id,
                outcome, latency_ms, detail_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"AUD-{uuid.uuid4().hex[:12].upper()}",
                actor_id,
                session_id,
                workflow_id,
                state_version,
                f"ACT-{uuid.uuid4().hex[:10].upper()}",
                tool_name,
                payload_hash,
                approval_id,
                ledger_tx_id,
                outcome,
                max(0.0, round(latency_ms, 2)),
                json.dumps(detail or {}, sort_keys=True, ensure_ascii=False),
                created_at,
            ),
        )

    def _load_resolved_items(
        self,
        conn: sqlite3.Connection,
        workflow_id: str,
    ) -> tuple[ResolvedLineItem, ...]:
        rows = conn.execute(
            """
            SELECT wi.sku_id, wi.spoken_unit, wi.normalized_unit, wi.qty, wi.base_qty,
                   wi.line_total_inr, wi.match_confidence,
                   s.canonical_name, s.unit_price_inr, s.gst_rate_pct
            FROM workflow_items wi
            JOIN inventory_skus s ON s.sku_id = wi.sku_id
            WHERE wi.workflow_id = ?
            ORDER BY wi.rowid ASC
            """,
            (workflow_id,),
        ).fetchall()
        items: list[ResolvedLineItem] = []
        for r in rows:
            base_qty = int(r["base_qty"])
            unit_price = float(r["unit_price_inr"])
            gst_pct = float(r["gst_rate_pct"])
            subtotal = round(base_qty * unit_price, 2)
            gst_amt = round(subtotal * (gst_pct / 100.0), 2)
            items.append(
                ResolvedLineItem(
                    sku_id=str(r["sku_id"]),
                    canonical_name=str(r["canonical_name"]),
                    spoken_unit=str(r["spoken_unit"]),
                    normalized_unit=PackagingUnit(str(r["normalized_unit"])),
                    qty=int(r["qty"]),
                    base_qty=base_qty,
                    unit_price_inr=unit_price,
                    gst_rate_pct=gst_pct,
                    line_subtotal_inr=subtotal,
                    line_gst_inr=gst_amt,
                    line_total_inr=float(r["line_total_inr"]),
                    match_confidence=float(r["match_confidence"]),
                )
            )
        return tuple(items)

    def _replace_workflow_items(
        self,
        conn: sqlite3.Connection,
        workflow_id: str,
        items: Sequence[ResolvedLineItem],
    ) -> None:
        conn.execute("DELETE FROM workflow_items WHERE workflow_id = ?", (workflow_id,))
        for item in items:
            conn.execute(
                """
                INSERT INTO workflow_items (
                    item_id, workflow_id, sku_id, spoken_unit, normalized_unit,
                    qty, base_qty, line_total_inr, match_confidence
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"ITEM-{uuid.uuid4().hex[:10].upper()}",
                    workflow_id,
                    item.sku_id,
                    item.spoken_unit,
                    item.normalized_unit.value,
                    item.qty,
                    item.base_qty,
                    item.line_total_inr,
                    item.match_confidence,
                ),
            )

    def _supersede_pending_approvals(
        self,
        conn: sqlite3.Connection,
        workflow_id: str,
        now_iso: str,
    ) -> None:
        conn.execute(
            """
            UPDATE hitl_approvals
            SET status = ?, decided_at = ?
            WHERE workflow_id = ? AND status = ?
            """,
            (
                HitlStatus.SUPERSEDED.value,
                now_iso,
                workflow_id,
                HitlStatus.PENDING.value,
            ),
        )

    def _project_hitl_row(self, row: sqlite3.Row) -> HitlApprovalSnapshot:
        return HitlApprovalSnapshot(
            approval_id=str(row["approval_id"]),
            workflow_id=str(row["workflow_id"]),
            state_version=int(row["state_version"]),
            payload_hash=str(row["payload_hash"]),
            reason_code=str(row["reason_code"]),
            breach_amount_inr=float(row["breach_amount_inr"]),
            status=HitlStatus(str(row["status"])),
            supervisor_id=str(row["supervisor_id"]) if row["supervisor_id"] else None,
            decision_note=str(row["decision_note"]) if row["decision_note"] else None,
            created_at=str(row["created_at"]),
            expires_at=str(row["expires_at"]),
            decided_at=str(row["decided_at"]) if row["decided_at"] else None,
        )

    def get_workflow_snapshot(
        self,
        workflow_id: str,
        *,
        ambiguities: Sequence[AmbiguityIssue] = (),
        checks: Sequence[PolicyCheckResult] | None = None,
        recovery_plans: Sequence[RecoveryPlanOption] | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> WorkflowSnapshot:
        """Build a complete read-only WorkflowSnapshot projection from SQLite."""
        clean_wf = workflow_id.strip()
        if not clean_wf:
            raise DomainValidationError("workflow_id must not be empty.")

        with self._read_ctx(conn) as ro_conn:
            wf_row = ro_conn.execute(
                "SELECT * FROM workflows WHERE workflow_id = ?",
                (clean_wf,),
            ).fetchone()
            if wf_row is None:
                raise EntityNotFoundError(
                    f"Workflow not found: '{clean_wf}'.",
                    details={"workflow_id": clean_wf},
                )

            party_id = str(wf_row["party_id"]) if wf_row["party_id"] is not None else None
            party_name: str | None = None
            memory_hit = False
            if party_id is not None:
                party_row = ro_conn.execute(
                    "SELECT canonical_name FROM parties WHERE party_id = ?",
                    (party_id,),
                ).fetchone()
                if party_row is not None:
                    party_name = str(party_row["canonical_name"])
                mem_row = ro_conn.execute(
                    "SELECT 1 FROM party_operational_memory WHERE party_id = ?",
                    (party_id,),
                ).fetchone()
                memory_hit = mem_row is not None

            items = self._load_resolved_items(ro_conn, clean_wf)
            state_version = int(wf_row["state_version"])

            hitl_row = ro_conn.execute(
                """
                SELECT * FROM hitl_approvals
                WHERE workflow_id = ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT 1
                """,
                (clean_wf,),
            ).fetchone()
            active_hitl = self._project_hitl_row(hitl_row) if hitl_row is not None else None

            brief_row = ro_conn.execute(
                """
                SELECT * FROM risk_briefs
                WHERE workflow_id = ?
                ORDER BY state_version DESC, rowid DESC
                LIMIT 1
                """,
                (clean_wf,),
            ).fetchone()

            latest_risk_brief: RiskBriefSnapshot | None = None
            stored_checks: tuple[PolicyCheckResult, ...] = ()
            stored_plans: tuple[RecoveryPlanOption, ...] = ()
            if brief_row is not None:
                payload = json.loads(str(brief_row["summary_json"]))
                latest_risk_brief = RiskBriefSnapshot(
                    brief_id=str(brief_row["brief_id"]),
                    workflow_id=clean_wf,
                    state_version=int(brief_row["state_version"]),
                    volume_spike_ratio=float(brief_row["volume_spike_ratio"]),
                    overdue_days_max=int(brief_row["overdue_days_max"]),
                    fefo_alert=bool(brief_row["fefo_alert"]),
                    severity=RiskSeverity(str(brief_row["severity"])),
                    summary_hinglish=str(payload.get("summary_hinglish", "")),
                    summary_en=str(payload.get("summary_en", "")),
                    created_at=str(brief_row["created_at"]),
                )
                if int(brief_row["state_version"]) == state_version:
                    stored_checks = tuple(
                        PolicyCheckResult.model_validate(c)
                        for c in payload.get("checks", [])
                    )
                    stored_plans = tuple(
                        RecoveryPlanOption.model_validate(p)
                        for p in payload.get("recovery_plans", [])
                    )

        resolved_checks = tuple(checks) if checks is not None else stored_checks
        resolved_plans = tuple(recovery_plans) if recovery_plans is not None else stored_plans

        return WorkflowSnapshot(
            workflow_id=clean_wf,
            session_id=str(wf_row["session_id"]),
            actor_id=str(wf_row["actor_id"]),
            state=WorkflowState(str(wf_row["state"])),
            state_version=state_version,
            party_id=party_id,
            party_name=party_name,
            payment_mode=PaymentMode(str(wf_row["payment_mode"])),
            split_credit_inr=float(wf_row["split_credit_inr"]),
            split_upi_inr=float(wf_row["split_upi_inr"]),
            van_id=str(wf_row["van_id"]) if wf_row["van_id"] is not None else None,
            source_modality=SourceModality(str(wf_row["source_modality"])),
            payload_canonical_json=str(wf_row["payload_canonical_json"]),
            payload_hash=str(wf_row["payload_hash"]),
            policy_status=PolicyStatus(str(wf_row["policy_status"])),
            total_inr=float(wf_row["total_inr"]),
            items=items,
            ambiguities=tuple(ambiguities),
            checks=resolved_checks,
            recovery_plans=resolved_plans,
            active_hitl=active_hitl,
            latest_risk_brief=latest_risk_brief,
            memory_hit=memory_hit,
            created_at=str(wf_row["created_at"]),
            updated_at=str(wf_row["updated_at"]),
        )

    def upsert_dispatch_draft(
        self,
        cmd: UpsertDraftCommand,
        *,
        reference_now: datetime | None = None,
    ) -> WorkflowSnapshot:
        """Create or edit a dispatch draft, bumping state_version and superseding HITL."""
        t0 = time.perf_counter()
        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()

        resolution = self._resolver.resolve_draft(cmd.party_query, cmd.items)
        party_id = resolution.party.party_id if resolution.party is not None else None

        van_id = cmd.van_id
        if party_id is not None and not van_id:
            mem = self._memory.get_party_memory(party_id=party_id)
            if mem.memory_hit and mem.preferred_van_id:
                van_id = mem.preferred_van_id

        with self._db.write_transaction() as conn:
            if cmd.workflow_id is None:
                workflow_id = f"WF-{uuid.uuid4().hex[:10].upper()}"
                state_version = 1
                canonical_json, payload_hash = canonicalize_and_hash_payload(
                    party_id=party_id,
                    items=resolution.items,
                    payment_mode=cmd.payment_mode,
                    split_credit_inr=cmd.split_credit_inr,
                    split_upi_inr=cmd.split_upi_inr,
                    van_id=van_id,
                    state_version=state_version,
                )
                conn.execute(
                    """
                    INSERT INTO workflows (
                        workflow_id, session_id, actor_id, state, state_version,
                        party_id, payment_mode, split_credit_inr, split_upi_inr,
                        van_id, source_modality, payload_canonical_json, payload_hash,
                        policy_status, total_inr, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        workflow_id,
                        cmd.session_id,
                        cmd.actor_id,
                        WorkflowState.DRAFT.value,
                        state_version,
                        party_id,
                        cmd.payment_mode.value,
                        round(cmd.split_credit_inr, 2),
                        round(cmd.split_upi_inr, 2),
                        van_id,
                        cmd.source_modality.value,
                        canonical_json,
                        payload_hash,
                        PolicyStatus.UNVALIDATED.value,
                        resolution.total_inr,
                        now_iso,
                        now_iso,
                    ),
                )
            else:
                workflow_id = cmd.workflow_id.strip()
                existing = conn.execute(
                    "SELECT state, state_version FROM workflows WHERE workflow_id = ?",
                    (workflow_id,),
                ).fetchone()
                if existing is None:
                    raise EntityNotFoundError(
                        f"Workflow not found for draft update: '{workflow_id}'.",
                        details={"workflow_id": workflow_id},
                    )
                current_state = WorkflowState(str(existing["state"]))
                assert_valid_transition(current_state, WorkflowState.DRAFT)

                state_version = int(existing["state_version"]) + 1
                canonical_json, payload_hash = canonicalize_and_hash_payload(
                    party_id=party_id,
                    items=resolution.items,
                    payment_mode=cmd.payment_mode,
                    split_credit_inr=cmd.split_credit_inr,
                    split_upi_inr=cmd.split_upi_inr,
                    van_id=van_id,
                    state_version=state_version,
                )
                self._supersede_pending_approvals(conn, workflow_id, now_iso)
                conn.execute(
                    """
                    UPDATE workflows
                    SET state = ?, state_version = ?, party_id = ?, payment_mode = ?,
                        split_credit_inr = ?, split_upi_inr = ?, van_id = ?,
                        source_modality = ?, payload_canonical_json = ?, payload_hash = ?,
                        policy_status = ?, total_inr = ?, updated_at = ?
                    WHERE workflow_id = ?
                    """,
                    (
                        WorkflowState.DRAFT.value,
                        state_version,
                        party_id,
                        cmd.payment_mode.value,
                        round(cmd.split_credit_inr, 2),
                        round(cmd.split_upi_inr, 2),
                        van_id,
                        cmd.source_modality.value,
                        canonical_json,
                        payload_hash,
                        PolicyStatus.UNVALIDATED.value,
                        resolution.total_inr,
                        now_iso,
                        workflow_id,
                    ),
                )

            self._replace_workflow_items(conn, workflow_id, resolution.items)
            self._append_audit_event(
                conn,
                actor_id=cmd.actor_id,
                session_id=cmd.session_id,
                workflow_id=workflow_id,
                state_version=state_version,
                tool_name="upsert_dispatch_draft",
                payload_hash=payload_hash,
                outcome="DRAFT_UPSERTED",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                created_at=now_iso,
                detail={"ambiguity_count": len(resolution.ambiguities)},
            )
            return self.get_workflow_snapshot(
                workflow_id,
                ambiguities=resolution.ambiguities,
                conn=conn,
            )

    def validate_dispatch_workflow(
        self,
        workflow_id: str,
        *,
        actor_id: str = "system",
        reference_now: datetime | None = None,
    ) -> WorkflowSnapshot:
        """Run deterministic 4-gate policy + Agent 1 recovery + Agent 2 risk analysis."""
        t0 = time.perf_counter()
        clean_wf = workflow_id.strip()
        if not clean_wf:
            raise DomainValidationError("workflow_id must not be empty.")
        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()

        with self._db.write_transaction() as conn:
            wf_row = conn.execute(
                "SELECT * FROM workflows WHERE workflow_id = ?",
                (clean_wf,),
            ).fetchone()
            if wf_row is None:
                raise EntityNotFoundError(
                    f"Workflow not found for validation: '{clean_wf}'.",
                    details={"workflow_id": clean_wf},
                )

            current_state = WorkflowState(str(wf_row["state"]))
            assert_valid_transition(current_state, WorkflowState.VALIDATING)
            state_version = int(wf_row["state_version"])
            payload_hash = str(wf_row["payload_hash"])
            session_id = str(wf_row["session_id"])

            items = self._load_resolved_items(conn, clean_wf)
            party_id = str(wf_row["party_id"]) if wf_row["party_id"] is not None else None

            if party_id is None or not items:
                assert_valid_transition(
                    WorkflowState.VALIDATING, WorkflowState.DISAMBIGUATION_REQUIRED
                )
                conn.execute(
                    """
                    UPDATE workflows
                    SET state = ?, policy_status = ?, updated_at = ?
                    WHERE workflow_id = ?
                    """,
                    (
                        WorkflowState.DISAMBIGUATION_REQUIRED.value,
                        PolicyStatus.AMBIGUOUS.value,
                        now_iso,
                        clean_wf,
                    ),
                )
                self._append_audit_event(
                    conn,
                    actor_id=actor_id,
                    session_id=session_id,
                    workflow_id=clean_wf,
                    state_version=state_version,
                    tool_name="validate_dispatch_workflow",
                    payload_hash=payload_hash,
                    outcome="DISAMBIGUATION_REQUIRED",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    created_at=now_iso,
                )
                return self.get_workflow_snapshot(clean_wf, conn=conn)

            summary = self._policy.evaluate(
                party_id=party_id,
                items=items,
                payment_mode=PaymentMode(str(wf_row["payment_mode"])),
                split_credit_inr=float(wf_row["split_credit_inr"]),
                split_upi_inr=float(wf_row["split_upi_inr"]),
                current_workflow_id=clean_wf,
                reference_now=now,
                conn=conn,
            )

            if summary.policy_status == PolicyStatus.CLEAR:
                assert_valid_transition(
                    WorkflowState.VALIDATING, WorkflowState.AWAITING_VOICE_CONFIRM
                )
                conn.execute(
                    """
                    UPDATE workflows
                    SET state = ?, policy_status = ?, updated_at = ?
                    WHERE workflow_id = ?
                    """,
                    (
                        WorkflowState.AWAITING_VOICE_CONFIRM.value,
                        PolicyStatus.CLEAR.value,
                        now_iso,
                        clean_wf,
                    ),
                )
                self._append_audit_event(
                    conn,
                    actor_id=actor_id,
                    session_id=session_id,
                    workflow_id=clean_wf,
                    state_version=state_version,
                    tool_name="validate_dispatch_workflow",
                    payload_hash=payload_hash,
                    outcome="POLICY_CLEAR",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    created_at=now_iso,
                )
                return self.get_workflow_snapshot(
                    clean_wf,
                    checks=summary.checks,
                    recovery_plans=(),
                    conn=conn,
                )

            enriched = self._recovery.enrich_policy_summary(
                party_id=party_id,
                items=items,
                policy_summary=summary,
                current_workflow_id=clean_wf,
                reference_now=now,
                conn=conn,
            )
            risk_brief = self._risk.analyze(
                workflow_id=clean_wf,
                state_version=state_version,
                party_id=party_id,
                items=items,
                reference_now=now,
                conn=conn,
            )
            brief_payload = {
                "summary_hinglish": risk_brief.summary_hinglish,
                "summary_en": risk_brief.summary_en,
                "checks": [c.model_dump(mode="json") for c in enriched.checks],
                "recovery_plans": [p.model_dump(mode="json") for p in enriched.recovery_plans],
            }
            conn.execute(
                """
                INSERT INTO risk_briefs (
                    brief_id, workflow_id, state_version, volume_spike_ratio,
                    overdue_days_max, fefo_alert, severity, summary_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    risk_brief.brief_id,
                    clean_wf,
                    state_version,
                    risk_brief.volume_spike_ratio,
                    risk_brief.overdue_days_max,
                    1 if risk_brief.fefo_alert else 0,
                    risk_brief.severity.value,
                    json.dumps(brief_payload, ensure_ascii=False),
                    risk_brief.created_at,
                ),
            )

            approval_id = f"HITL-{uuid.uuid4().hex[:10].upper()}"
            expires_at = (now + timedelta(seconds=self._settings.hitl_ttl_seconds)).isoformat()
            reason_code = enriched.primary_reason_code or "POLICY_EXCEPTION"
            conn.execute(
                """
                INSERT INTO hitl_approvals (
                    approval_id, workflow_id, state_version, payload_hash,
                    reason_code, breach_amount_inr, status, supervisor_id,
                    decision_note, created_at, expires_at, decided_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    approval_id,
                    clean_wf,
                    state_version,
                    payload_hash,
                    reason_code,
                    enriched.max_breach_amount_inr,
                    HitlStatus.PENDING.value,
                    None,
                    None,
                    now_iso,
                    expires_at,
                    None,
                ),
            )

            assert_valid_transition(WorkflowState.VALIDATING, WorkflowState.AWAITING_HITL_APPROVAL)
            conn.execute(
                """
                UPDATE workflows
                SET state = ?, policy_status = ?, updated_at = ?
                WHERE workflow_id = ?
                """,
                (
                    WorkflowState.AWAITING_HITL_APPROVAL.value,
                    PolicyStatus.EXCEPTION.value,
                    now_iso,
                    clean_wf,
                ),
            )
            self._append_audit_event(
                conn,
                actor_id=actor_id,
                session_id=session_id,
                workflow_id=clean_wf,
                state_version=state_version,
                tool_name="validate_dispatch_workflow",
                payload_hash=payload_hash,
                approval_id=approval_id,
                outcome="AWAITING_HITL_APPROVAL",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                created_at=now_iso,
                detail={
                    "reason_code": reason_code,
                    "breach_amount_inr": enriched.max_breach_amount_inr,
                    "risk_severity": risk_brief.severity.value,
                },
            )
            return self.get_workflow_snapshot(
                clean_wf,
                checks=enriched.checks,
                recovery_plans=enriched.recovery_plans,
                conn=conn,
            )

    def apply_workflow_resolution(
        self,
        cmd: ApplyResolutionCommand,
        *,
        reference_now: datetime | None = None,
    ) -> WorkflowSnapshot:
        """Apply operator recovery plan or disambiguation, bump version, and re-validate."""
        t0 = time.perf_counter()
        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()

        with self._db.write_transaction() as conn:
            wf_row = conn.execute(
                "SELECT * FROM workflows WHERE workflow_id = ?",
                (cmd.workflow_id,),
            ).fetchone()
            if wf_row is None:
                raise EntityNotFoundError(
                    f"Workflow not found for resolution: '{cmd.workflow_id}'.",
                    details={"workflow_id": cmd.workflow_id},
                )

            current_state = WorkflowState(str(wf_row["state"]))
            assert_valid_transition(current_state, WorkflowState.DRAFT)

            party_id = str(wf_row["party_id"]) if wf_row["party_id"] is not None else None
            payment_mode = PaymentMode(str(wf_row["payment_mode"]))
            split_credit = float(wf_row["split_credit_inr"])
            split_upi = float(wf_row["split_upi_inr"])
            van_id = str(wf_row["van_id"]) if wf_row["van_id"] is not None else None
            items = self._load_resolved_items(conn, cmd.workflow_id)

            if cmd.resolution_type == ResolutionType.DISAMBIGUATE:
                if cmd.party_id:
                    resolved_party = self._resolver.resolve_party_by_id(cmd.party_id, conn=conn)
                    party_id = resolved_party.party_id
                    if not van_id:
                        mem = self._memory.get_party_memory(party_id=party_id, conn=conn)
                        if mem.memory_hit and mem.preferred_van_id:
                            van_id = mem.preferred_van_id
                if cmd.adjusted_items:
                    items = tuple(
                        self._resolver.build_item_from_sku_id(
                            adj.sku_id, adj.qty, adj.normalized_unit, conn=conn
                        )
                        for adj in cmd.adjusted_items
                    )
            elif cmd.resolution_type == ResolutionType.SPLIT_PAYMENT:
                payment_mode = PaymentMode.SPLIT
                split_credit = round(cmd.split_credit_inr, 2)
                split_upi = round(cmd.split_upi_inr, 2)
            elif cmd.resolution_type == ResolutionType.SWITCH_CASH:
                payment_mode = PaymentMode.CASH
                split_credit = 0.0
                split_upi = 0.0
            elif cmd.resolution_type in (ResolutionType.CAP_TO_CREDIT, ResolutionType.SWAP_SKU):
                if not cmd.adjusted_items:
                    raise DomainValidationError(
                        f"{cmd.resolution_type.value} requires non-empty adjusted_items."
                    )
                items = tuple(
                    self._resolver.build_item_from_sku_id(
                        adj.sku_id, adj.qty, adj.normalized_unit, conn=conn
                    )
                    for adj in cmd.adjusted_items
                )
                if payment_mode == PaymentMode.SPLIT:
                    payment_mode = PaymentMode.CREDIT
                    split_credit = 0.0
                    split_upi = 0.0

            total_inr = round(sum(line.line_total_inr for line in items), 2)
            state_version = int(wf_row["state_version"]) + 1
            canonical_json, payload_hash = canonicalize_and_hash_payload(
                party_id=party_id,
                items=items,
                payment_mode=payment_mode,
                split_credit_inr=split_credit,
                split_upi_inr=split_upi,
                van_id=van_id,
                state_version=state_version,
            )

            self._supersede_pending_approvals(conn, cmd.workflow_id, now_iso)
            conn.execute(
                """
                UPDATE workflows
                SET state = ?, state_version = ?, party_id = ?, payment_mode = ?,
                    split_credit_inr = ?, split_upi_inr = ?, van_id = ?,
                    payload_canonical_json = ?, payload_hash = ?,
                    policy_status = ?, total_inr = ?, updated_at = ?
                WHERE workflow_id = ?
                """,
                (
                    WorkflowState.DRAFT.value,
                    state_version,
                    party_id,
                    payment_mode.value,
                    split_credit,
                    split_upi,
                    van_id,
                    canonical_json,
                    payload_hash,
                    PolicyStatus.UNVALIDATED.value,
                    total_inr,
                    now_iso,
                    cmd.workflow_id,
                ),
            )
            self._replace_workflow_items(conn, cmd.workflow_id, items)
            self._append_audit_event(
                conn,
                actor_id=cmd.actor_id,
                session_id=cmd.session_id,
                workflow_id=cmd.workflow_id,
                state_version=state_version,
                tool_name="apply_workflow_resolution",
                payload_hash=payload_hash,
                outcome=f"RESOLVED_{cmd.resolution_type.value}",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                created_at=now_iso,
            )

        return self.validate_dispatch_workflow(
            cmd.workflow_id,
            actor_id=cmd.actor_id,
            reference_now=now,
        )

    def decide_hitl_approval(
        self,
        cmd: SupervisorDecisionCommand,
        *,
        supervisor_token: str | None,
        reference_now: datetime | None = None,
    ) -> HitlApprovalSnapshot:
        """Verify supervisor auth, cryptographic hash/version binding, and 120s TTL (I-08/I-09)."""
        t0 = time.perf_counter()
        if not self._settings.verify_supervisor_token(supervisor_token):
            raise UnauthorizedCommitError(
                "Invalid or missing supervisor authentication token.",
                details={"approval_id": cmd.approval_id},
            )

        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()
        expired_details: dict[str, Any] | None = None

        with self._db.write_transaction() as conn:
            app_row = conn.execute(
                "SELECT * FROM hitl_approvals WHERE approval_id = ?",
                (cmd.approval_id,),
            ).fetchone()
            if app_row is None:
                raise EntityNotFoundError(
                    f"HITL approval not found: '{cmd.approval_id}'.",
                    details={"approval_id": cmd.approval_id},
                )

            workflow_id = str(app_row["workflow_id"])
            wf_row = conn.execute(
                "SELECT * FROM workflows WHERE workflow_id = ?",
                (workflow_id,),
            ).fetchone()
            if wf_row is None:
                raise EntityNotFoundError(
                    f"Workflow not found for HITL approval: '{workflow_id}'.",
                    details={"workflow_id": workflow_id},
                )

            app_status = HitlStatus(str(app_row["status"]))
            wf_state = WorkflowState(str(wf_row["state"]))
            app_ver = int(app_row["state_version"])
            wf_ver = int(wf_row["state_version"])
            app_hash = str(app_row["payload_hash"])
            wf_hash = str(wf_row["payload_hash"])

            if (
                app_status != HitlStatus.PENDING
                or wf_state != WorkflowState.AWAITING_HITL_APPROVAL
                or cmd.expected_state_version != app_ver
                or cmd.expected_state_version != wf_ver
                or not hmac.compare_digest(cmd.expected_payload_hash, app_hash)
                or not hmac.compare_digest(cmd.expected_payload_hash, wf_hash)
            ):
                raise StaleApprovalError(
                    "HITL approval is stale, superseded, or does not match current payload.",
                    details={
                        "approval_id": cmd.approval_id,
                        "approval_status": app_status.value,
                        "workflow_state": wf_state.value,
                        "expected_state_version": cmd.expected_state_version,
                        "current_state_version": wf_ver,
                    },
                )

            expires_dt = datetime.fromisoformat(str(app_row["expires_at"])).astimezone(UTC)
            if now > expires_dt:
                assert_valid_transition(wf_state, WorkflowState.EXPIRED)
                conn.execute(
                    """
                    UPDATE hitl_approvals
                    SET status = ?, supervisor_id = ?, decision_note = ?, decided_at = ?
                    WHERE approval_id = ?
                    """,
                    (
                        HitlStatus.EXPIRED.value,
                        cmd.supervisor_id,
                        "Expired past bounded HITL TTL",
                        now_iso,
                        cmd.approval_id,
                    ),
                )
                conn.execute(
                    "UPDATE workflows SET state = ?, updated_at = ? WHERE workflow_id = ?",
                    (WorkflowState.EXPIRED.value, now_iso, workflow_id),
                )
                self._append_audit_event(
                    conn,
                    actor_id=cmd.supervisor_id,
                    session_id=str(wf_row["session_id"]),
                    workflow_id=workflow_id,
                    state_version=wf_ver,
                    tool_name="decide_hitl_approval",
                    payload_hash=wf_hash,
                    approval_id=cmd.approval_id,
                    outcome="APPROVAL_EXPIRED",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    created_at=now_iso,
                )
                expired_details = {
                    "approval_id": cmd.approval_id,
                    "workflow_id": workflow_id,
                    "expires_at": str(app_row["expires_at"]),
                }
            else:
                new_hitl_status = HitlStatus.APPROVED if cmd.approved else HitlStatus.REJECTED
                target_wf_state = (
                    WorkflowState.AWAITING_VOICE_CONFIRM
                    if cmd.approved
                    else WorkflowState.REJECTED
                )
                assert_valid_transition(wf_state, target_wf_state)

                conn.execute(
                    """
                    UPDATE hitl_approvals
                    SET status = ?, supervisor_id = ?, decision_note = ?, decided_at = ?
                    WHERE approval_id = ?
                    """,
                    (
                        new_hitl_status.value,
                        cmd.supervisor_id,
                        cmd.decision_note,
                        now_iso,
                        cmd.approval_id,
                    ),
                )
                conn.execute(
                    "UPDATE workflows SET state = ?, updated_at = ? WHERE workflow_id = ?",
                    (target_wf_state.value, now_iso, workflow_id),
                )
                self._append_audit_event(
                    conn,
                    actor_id=cmd.supervisor_id,
                    session_id=str(wf_row["session_id"]),
                    workflow_id=workflow_id,
                    state_version=wf_ver,
                    tool_name="decide_hitl_approval",
                    payload_hash=wf_hash,
                    approval_id=cmd.approval_id,
                    outcome=new_hitl_status.value,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    created_at=now_iso,
                )
                updated_row = conn.execute(
                    "SELECT * FROM hitl_approvals WHERE approval_id = ?",
                    (cmd.approval_id,),
                ).fetchone()
                assert updated_row is not None
                result = self._project_hitl_row(updated_row)

        if expired_details is not None:
            raise ApprovalExpiredError(
                f"HITL approval '{cmd.approval_id}' expired beyond TTL.",
                details=expired_details,
            )
        return result

    def commit_dispatch_order(
        self,
        cmd: CommitOrderCommand,
        *,
        reference_now: datetime | None = None,
    ) -> CommitResult:
        """Atomically commit stock, ledger, ticket, POs, and memory after read-back (I-07/I-12)."""
        t0 = time.perf_counter()
        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()

        with self._db.write_transaction() as conn:
            wf_row = conn.execute(
                "SELECT * FROM workflows WHERE workflow_id = ?",
                (cmd.workflow_id,),
            ).fetchone()
            if wf_row is None:
                raise EntityNotFoundError(
                    f"Workflow not found for commit: '{cmd.workflow_id}'.",
                    details={"workflow_id": cmd.workflow_id},
                )

            wf_state = WorkflowState(str(wf_row["state"]))
            state_version = int(wf_row["state_version"])
            payload_hash = str(wf_row["payload_hash"])
            idem_key = compute_idempotency_key(cmd.workflow_id, state_version)

            if wf_state == WorkflowState.COMMITTED:
                existing_tx = conn.execute(
                    "SELECT tx_id, amount_inr FROM double_entry_ledger WHERE idempotency_key = ?",
                    (idem_key,),
                ).fetchone()
                if existing_tx is not None:
                    ticket_row = conn.execute(
                        "SELECT ticket_no FROM dispatch_tickets WHERE workflow_id = ?",
                        (cmd.workflow_id,),
                    ).fetchone()
                    po_rows = conn.execute(
                        "SELECT po_id FROM reorder_purchase_orders "
                        "WHERE trigger_workflow_id = ? ORDER BY rowid ASC",
                        (cmd.workflow_id,),
                    ).fetchall()
                    return CommitResult(
                        workflow_id=cmd.workflow_id,
                        state=WorkflowState.COMMITTED,
                        state_version=state_version,
                        ledger_tx_id=str(existing_tx["tx_id"]),
                        ticket_no=(
                            str(ticket_row["ticket_no"])
                            if ticket_row is not None
                            else f"TKT-{cmd.workflow_id}"
                        ),
                        idempotency_key=idem_key,
                        committed_total_inr=float(existing_tx["amount_inr"]),
                        triggered_po_ids=tuple(str(r["po_id"]) for r in po_rows),
                    )

            if not cmd.user_confirmed_readback:
                raise UnauthorizedCommitError(
                    "Spoken read-back confirmation is mandatory before commit.",
                    details={"workflow_id": cmd.workflow_id},
                )
            if wf_state != WorkflowState.AWAITING_VOICE_CONFIRM:
                raise UnauthorizedCommitError(
                    f"Workflow must be in AWAITING_VOICE_CONFIRM to commit "
                    f"(current: '{wf_state.value}').",
                    details={"workflow_id": cmd.workflow_id, "current_state": wf_state.value},
                )
            if not hmac.compare_digest(cmd.expected_payload_hash, payload_hash):
                raise UnauthorizedCommitError(
                    "Commit payload_hash mismatch; draft changed after read-back.",
                    details={"workflow_id": cmd.workflow_id, "state_version": state_version},
                )

            approval_id: str | None = None
            if str(wf_row["policy_status"]) == PolicyStatus.EXCEPTION.value:
                app_row = conn.execute(
                    """
                    SELECT approval_id FROM hitl_approvals
                    WHERE workflow_id = ? AND state_version = ?
                      AND payload_hash = ? AND status = ?
                    ORDER BY rowid DESC LIMIT 1
                    """,
                    (
                        cmd.workflow_id,
                        state_version,
                        payload_hash,
                        HitlStatus.APPROVED.value,
                    ),
                ).fetchone()
                if app_row is None:
                    raise UnauthorizedCommitError(
                        "Policy-exception workflow requires a matching APPROVED HITL record.",
                        details={"workflow_id": cmd.workflow_id, "state_version": state_version},
                    )
                approval_id = str(app_row["approval_id"])

            party_id = str(wf_row["party_id"]) if wf_row["party_id"] is not None else ""
            party_row = conn.execute(
                "SELECT canonical_name, current_balance_inr FROM parties WHERE party_id = ?",
                (party_id,),
            ).fetchone()
            if party_row is None:
                raise EntityNotFoundError(
                    f"Party not found during commit: '{party_id}'.",
                    details={"party_id": party_id},
                )

            items = self._load_resolved_items(conn, cmd.workflow_id)
            if not items:
                raise DomainValidationError("Cannot commit workflow with zero line items.")

            for item in items:
                cur = conn.execute(
                    """
                    UPDATE inventory_skus
                    SET stock_base_qty = stock_base_qty - ?
                    WHERE sku_id = ? AND (stock_base_qty - reserved_base_qty) >= ?
                    """,
                    (item.base_qty, item.sku_id, item.base_qty),
                )
                if cur.rowcount != 1:
                    raise InvalidStateTransitionError(
                        f"Insufficient live stock at commit time for SKU '{item.sku_id}'.",
                        details={"sku_id": item.sku_id, "requested_base_qty": item.base_qty},
                    )

            payment_mode = PaymentMode(str(wf_row["payment_mode"]))
            total_inr = round(float(wf_row["total_inr"]), 2)
            split_credit = round(float(wf_row["split_credit_inr"]), 2)
            split_upi = round(float(wf_row["split_upi_inr"]), 2)
            credit_debit = _credit_exposure_inr(payment_mode, total_inr, split_credit)

            if credit_debit > 0.0:
                conn.execute(
                    """
                    UPDATE parties
                    SET current_balance_inr = ROUND(current_balance_inr + ?, 2)
                    WHERE party_id = ?
                    """,
                    (credit_debit, party_id),
                )

            total_gst = round(sum(item.line_gst_inr for item in items), 2)
            tx_id = f"TX-{uuid.uuid4().hex[:10].upper()}"
            due_date = (now + timedelta(days=15)).date().isoformat() if credit_debit > 0.0 else None
            conn.execute(
                """
                INSERT INTO double_entry_ledger (
                    tx_id, workflow_id, party_id, entry_type, amount_inr, gst_inr,
                    reverses_tx_id, settles_tx_id, due_date, idempotency_key, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tx_id,
                    cmd.workflow_id,
                    party_id,
                    LedgerEntryType.DEBIT_DISPATCH.value,
                    total_inr,
                    total_gst,
                    None,
                    None,
                    due_date,
                    idem_key,
                    now_iso,
                ),
            )

            ticket_no = f"TKT-{uuid.uuid4().hex[:8].upper()}"
            van_id = str(wf_row["van_id"]) if wf_row["van_id"] is not None else None
            receipt_hi, receipt_en = self._replenishment.build_ticket_receipts(
                workflow_id=cmd.workflow_id,
                party_name=str(party_row["canonical_name"]),
                ticket_no=ticket_no,
                van_id=van_id,
                payment_mode=payment_mode,
                total_inr=total_inr,
                items=items,
                split_credit_inr=split_credit,
                split_upi_inr=split_upi,
            )
            conn.execute(
                """
                INSERT INTO dispatch_tickets (
                    ticket_no, workflow_id, van_id, status, receipt_hi, receipt_en, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_no,
                    cmd.workflow_id,
                    van_id,
                    DispatchTicketStatus.QUEUED.value,
                    receipt_hi,
                    receipt_en,
                    now_iso,
                ),
            )

            assert_valid_transition(wf_state, WorkflowState.COMMITTED)
            conn.execute(
                "UPDATE workflows SET state = ?, updated_at = ? WHERE workflow_id = ?",
                (WorkflowState.COMMITTED.value, now_iso, cmd.workflow_id),
            )

            planned_pos = self._replenishment.plan_reorder_pos(
                trigger_workflow_id=cmd.workflow_id,
                sku_ids=[item.sku_id for item in items],
                reference_now=now,
                conn=conn,
            )
            triggered_po_ids: list[str] = []
            for po in planned_pos:
                conn.execute(
                    """
                    INSERT INTO reorder_purchase_orders (
                        po_id, trigger_workflow_id, sku_id, vendor_name, suggested_qty,
                        estimated_cost_inr, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        po.po_id,
                        po.trigger_workflow_id,
                        po.sku_id,
                        po.vendor_name,
                        po.suggested_qty,
                        po.estimated_cost_inr,
                        po.status.value,
                        po.created_at,
                        po.updated_at,
                    ),
                )
                triggered_po_ids.append(po.po_id)

            self._memory.promote_from_commit(
                workflow_id=cmd.workflow_id,
                ledger_tx_id=tx_id,
                reference_now=now,
                conn=conn,
            )

            self._append_audit_event(
                conn,
                actor_id=cmd.actor_id,
                session_id=cmd.session_id,
                workflow_id=cmd.workflow_id,
                state_version=state_version,
                tool_name="commit_dispatch_order",
                payload_hash=payload_hash,
                approval_id=approval_id,
                ledger_tx_id=tx_id,
                outcome="COMMITTED",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                created_at=now_iso,
                detail={"ticket_no": ticket_no, "triggered_po_ids": triggered_po_ids},
            )
            return CommitResult(
                workflow_id=cmd.workflow_id,
                state=WorkflowState.COMMITTED,
                state_version=state_version,
                ledger_tx_id=tx_id,
                ticket_no=ticket_no,
                idempotency_key=idem_key,
                committed_total_inr=total_inr,
                triggered_po_ids=tuple(triggered_po_ids),
            )

    def reverse_dispatch_order(
        self,
        cmd: ReverseOrderCommand,
        *,
        reference_now: datetime | None = None,
    ) -> ReversalResult:
        """Execute append-only compensating reversal (Voice Undo) restoring stock & voiding POs."""
        t0 = time.perf_counter()
        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()

        with self._db.write_transaction() as conn:
            if cmd.workflow_id is not None and cmd.workflow_id.strip():
                target_id = cmd.workflow_id.strip()
                wf_row = conn.execute(
                    "SELECT * FROM workflows WHERE workflow_id = ?",
                    (target_id,),
                ).fetchone()
            else:
                wf_row = conn.execute(
                    """
                    SELECT * FROM workflows
                    WHERE session_id = ? AND state = ?
                    ORDER BY updated_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (cmd.session_id, WorkflowState.COMMITTED.value),
                ).fetchone()

            if wf_row is None:
                raise EntityNotFoundError(
                    "No matching committed workflow found for reversal.",
                    details={"session_id": cmd.session_id, "workflow_id": cmd.workflow_id},
                )

            workflow_id = str(wf_row["workflow_id"])
            current_state = WorkflowState(str(wf_row["state"]))
            assert_valid_transition(current_state, WorkflowState.REVERSED)

            orig_tx = conn.execute(
                """
                SELECT tx_id, amount_inr, gst_inr FROM double_entry_ledger
                WHERE workflow_id = ? AND entry_type = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (workflow_id, LedgerEntryType.DEBIT_DISPATCH.value),
            ).fetchone()
            if orig_tx is None:
                raise EntityNotFoundError(
                    f"Original DEBIT_DISPATCH ledger row missing for '{workflow_id}'.",
                    details={"workflow_id": workflow_id},
                )

            orig_tx_id = str(orig_tx["tx_id"])
            party_id = str(wf_row["party_id"])
            items = self._load_resolved_items(conn, workflow_id)

            restored_skus: list[str] = []
            for item in items:
                conn.execute(
                    "UPDATE inventory_skus SET stock_base_qty = stock_base_qty + ? "
                    "WHERE sku_id = ?",
                    (item.base_qty, item.sku_id),
                )
                if item.sku_id not in restored_skus:
                    restored_skus.append(item.sku_id)

            credit_debit = _credit_exposure_inr(
                PaymentMode(str(wf_row["payment_mode"])),
                float(wf_row["total_inr"]),
                float(wf_row["split_credit_inr"]),
            )
            if credit_debit > 0.0:
                conn.execute(
                    """
                    UPDATE parties
                    SET current_balance_inr = MAX(0.0, ROUND(current_balance_inr - ?, 2))
                    WHERE party_id = ?
                    """,
                    (credit_debit, party_id),
                )

            rev_tx_id = f"TX-REV-{uuid.uuid4().hex[:8].upper()}"
            conn.execute(
                """
                INSERT INTO double_entry_ledger (
                    tx_id, workflow_id, party_id, entry_type, amount_inr, gst_inr,
                    reverses_tx_id, settles_tx_id, due_date, idempotency_key, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rev_tx_id,
                    workflow_id,
                    party_id,
                    LedgerEntryType.REVERSAL.value,
                    float(orig_tx["amount_inr"]),
                    float(orig_tx["gst_inr"]),
                    orig_tx_id,
                    None,
                    None,
                    f"REV-{orig_tx_id}",
                    now_iso,
                ),
            )

            conn.execute(
                "UPDATE dispatch_tickets SET status = ? WHERE workflow_id = ?",
                (DispatchTicketStatus.CANCELLED.value, workflow_id),
            )

            po_rows = conn.execute(
                """
                SELECT po_id FROM reorder_purchase_orders
                WHERE trigger_workflow_id = ? AND status = ?
                ORDER BY rowid ASC
                """,
                (workflow_id, ReorderPoStatus.AWAITING_HITL_APPROVAL.value),
            ).fetchall()
            voided_po_ids = tuple(str(r["po_id"]) for r in po_rows)
            if voided_po_ids:
                conn.execute(
                    """
                    UPDATE reorder_purchase_orders
                    SET status = ?, updated_at = ?
                    WHERE trigger_workflow_id = ? AND status = ?
                    """,
                    (
                        ReorderPoStatus.VOIDED_BY_REVERSAL.value,
                        now_iso,
                        workflow_id,
                        ReorderPoStatus.AWAITING_HITL_APPROVAL.value,
                    ),
                )

            conn.execute(
                "UPDATE workflows SET state = ?, updated_at = ? WHERE workflow_id = ?",
                (WorkflowState.REVERSED.value, now_iso, workflow_id),
            )

            self._append_audit_event(
                conn,
                actor_id=cmd.actor_id,
                session_id=cmd.session_id,
                workflow_id=workflow_id,
                state_version=int(wf_row["state_version"]),
                tool_name="reverse_dispatch_order",
                payload_hash=str(wf_row["payload_hash"]),
                ledger_tx_id=rev_tx_id,
                outcome="REVERSED",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                created_at=now_iso,
                detail={
                    "reason": cmd.reason,
                    "original_tx_id": orig_tx_id,
                    "voided_po_ids": list(voided_po_ids),
                },
            )
            return ReversalResult(
                workflow_id=workflow_id,
                state=WorkflowState.REVERSED,
                reversal_tx_id=rev_tx_id,
                original_tx_id=orig_tx_id,
                restored_skus=tuple(restored_skus),
                voided_po_ids=voided_po_ids,
            )

    def decide_reorder_po(
        self,
        po_id: str,
        *,
        supervisor_id: str,
        approved: bool,
        supervisor_token: str | None,
        decision_note: str | None = None,
        reference_now: datetime | None = None,
    ) -> dict[str, Any]:
        """Approve (release) or reject (void) a pending Agent 3 vendor reorder PO (I-07/F-08)."""
        t0 = time.perf_counter()
        clean_po_id = po_id.strip()
        clean_sup = supervisor_id.strip()
        if not clean_po_id or not clean_sup:
            raise DomainValidationError("po_id and supervisor_id must not be empty.")

        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()

        if not self._settings.verify_supervisor_token(supervisor_token):
            raise UnauthorizedCommitError(
                "Invalid or missing supervisor token for PO decision.",
                details={"po_id": clean_po_id},
            )

        with self._db.write_transaction() as conn:
            po_row = conn.execute(
                "SELECT * FROM reorder_purchase_orders WHERE po_id = ?",
                (clean_po_id,),
            ).fetchone()
            if po_row is None:
                raise EntityNotFoundError(
                    f"Reorder PO not found: '{clean_po_id}'.",
                    details={"po_id": clean_po_id},
                )

            current_status = ReorderPoStatus(str(po_row["status"]))
            if current_status != ReorderPoStatus.AWAITING_HITL_APPROVAL:
                raise InvalidStateTransitionError(
                    f"PO '{clean_po_id}' cannot be decided from status '{current_status.value}'.",
                    details={"po_id": clean_po_id, "current_status": current_status.value},
                )

            target_status = (
                ReorderPoStatus.APPROVED if approved else ReorderPoStatus.REJECTED
            )
            conn.execute(
                "UPDATE reorder_purchase_orders SET status = ?, updated_at = ? WHERE po_id = ?",
                (target_status.value, now_iso, clean_po_id),
            )

            trigger_wf_id = str(po_row["trigger_workflow_id"])
            wf_row = conn.execute(
                """
                SELECT session_id, state_version, payload_hash
                FROM workflows
                WHERE workflow_id = ?
                """,
                (trigger_wf_id,),
            ).fetchone()
            session_id = str(wf_row["session_id"]) if wf_row is not None else "PO-DECISION"
            state_version = int(wf_row["state_version"]) if wf_row is not None else None
            payload_hash = str(wf_row["payload_hash"]) if wf_row is not None else None

            self._append_audit_event(
                conn,
                actor_id=clean_sup,
                session_id=session_id,
                workflow_id=trigger_wf_id,
                state_version=state_version,
                tool_name="decide_reorder_po",
                payload_hash=payload_hash,
                outcome=target_status.value,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                created_at=now_iso,
                detail={
                    "po_id": clean_po_id,
                    "sku_id": str(po_row["sku_id"]),
                    "decision_note": decision_note,
                },
            )
            return {
                "po_id": clean_po_id,
                "trigger_workflow_id": trigger_wf_id,
                "sku_id": str(po_row["sku_id"]),
                "vendor_name": str(po_row["vendor_name"]),
                "suggested_qty": int(po_row["suggested_qty"]),
                "estimated_cost_inr": float(po_row["estimated_cost_inr"]),
                "status": target_status.value,
                "supervisor_id": clean_sup,
                "decision_note": decision_note,
                "updated_at": now_iso,
            }

    def _clone_latest_risk_brief(
        self,
        conn: sqlite3.Connection,
        *,
        source_workflow_id: str,
        target_workflow_id: str,
        target_state_version: int,
        created_at: str,
    ) -> None:
        brief_row = conn.execute(
            """
            SELECT volume_spike_ratio, overdue_days_max, fefo_alert, severity, summary_json
            FROM risk_briefs
            WHERE workflow_id = ?
            ORDER BY state_version DESC, rowid DESC
            LIMIT 1
            """,
            (source_workflow_id,),
        ).fetchone()
        if brief_row is None:
            return
        conn.execute(
            """
            INSERT INTO risk_briefs (
                brief_id, workflow_id, state_version, volume_spike_ratio,
                overdue_days_max, fefo_alert, severity, summary_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"RISK-{uuid.uuid4().hex[:10].upper()}",
                target_workflow_id,
                target_state_version,
                float(brief_row["volume_spike_ratio"]),
                int(brief_row["overdue_days_max"]),
                int(brief_row["fefo_alert"]),
                str(brief_row["severity"]),
                str(brief_row["summary_json"]),
                created_at,
            ),
        )

    def reopen_expired_hitl(
        self,
        workflow_id: str,
        *,
        actor_id: str = "dispatcher-1",
        reference_now: datetime | None = None,
    ) -> WorkflowSnapshot:
        """Issue a fresh bounded HITL TTL window without mutating EXPIRED workflows (I-06/I-09)."""
        t0 = time.perf_counter()
        clean_wf = workflow_id.strip()
        clean_actor = actor_id.strip()
        if not clean_wf or not clean_actor:
            raise DomainValidationError("workflow_id and actor_id must not be empty.")

        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()
        expires_at = (now + timedelta(seconds=self._settings.hitl_ttl_seconds)).isoformat()

        with self._db.write_transaction() as conn:
            wf_row = conn.execute(
                "SELECT * FROM workflows WHERE workflow_id = ?",
                (clean_wf,),
            ).fetchone()
            if wf_row is None:
                raise EntityNotFoundError(
                    f"Workflow not found for HITL reopen: '{clean_wf}'.",
                    details={"workflow_id": clean_wf},
                )

            wf_state = WorkflowState(str(wf_row["state"]))
            if wf_state not in {WorkflowState.AWAITING_HITL_APPROVAL, WorkflowState.EXPIRED}:
                raise InvalidStateTransitionError(
                    f"Cannot reopen HITL window from workflow state '{wf_state.value}'.",
                    details={"workflow_id": clean_wf, "state": wf_state.value},
                )

            party_id = str(wf_row["party_id"]) if wf_row["party_id"] is not None else None
            van_id = str(wf_row["van_id"]) if wf_row["van_id"] is not None else None
            payment_mode = PaymentMode(str(wf_row["payment_mode"]))
            split_credit = float(wf_row["split_credit_inr"])
            split_upi = float(wf_row["split_upi_inr"])
            items = self._load_resolved_items(conn, clean_wf)
            new_approval_id = f"HITL-{uuid.uuid4().hex[:10].upper()}"

            if wf_state == WorkflowState.AWAITING_HITL_APPROVAL:
                pending_row = conn.execute(
                    """
                    SELECT * FROM hitl_approvals
                    WHERE workflow_id = ? AND status = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (clean_wf, HitlStatus.PENDING.value),
                ).fetchone()
                if pending_row is None:
                    raise InvalidStateTransitionError(
                        "No pending HITL approval found to reopen.",
                        details={"workflow_id": clean_wf, "state": wf_state.value},
                    )
                pending_exp = datetime.fromisoformat(str(pending_row["expires_at"])).astimezone(UTC)
                if now <= pending_exp:
                    raise InvalidStateTransitionError(
                        "Active HITL approval has not expired yet; cannot reopen.",
                        details={"workflow_id": clean_wf, "state": wf_state.value},
                    )

                conn.execute(
                    """
                    UPDATE hitl_approvals
                    SET status = ?, decision_note = ?, decided_at = ?
                    WHERE workflow_id = ? AND status = ?
                    """,
                    (
                        HitlStatus.EXPIRED.value,
                        "Expired prior to reopen",
                        now_iso,
                        clean_wf,
                        HitlStatus.PENDING.value,
                    ),
                )
                new_version = int(wf_row["state_version"]) + 1
                canonical_json, new_hash = canonicalize_and_hash_payload(
                    party_id=party_id,
                    items=items,
                    payment_mode=payment_mode,
                    split_credit_inr=split_credit,
                    split_upi_inr=split_upi,
                    van_id=van_id,
                    state_version=new_version,
                )
                conn.execute(
                    """
                    UPDATE workflows
                    SET state_version = ?, payload_canonical_json = ?, payload_hash = ?,
                        updated_at = ?
                    WHERE workflow_id = ?
                    """,
                    (new_version, canonical_json, new_hash, now_iso, clean_wf),
                )
                self._clone_latest_risk_brief(
                    conn,
                    source_workflow_id=clean_wf,
                    target_workflow_id=clean_wf,
                    target_state_version=new_version,
                    created_at=now_iso,
                )
                conn.execute(
                    """
                    INSERT INTO hitl_approvals (
                        approval_id, workflow_id, state_version, payload_hash,
                        reason_code, breach_amount_inr, status, supervisor_id,
                        decision_note, created_at, expires_at, decided_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_approval_id,
                        clean_wf,
                        new_version,
                        new_hash,
                        str(pending_row["reason_code"]),
                        float(pending_row["breach_amount_inr"]),
                        HitlStatus.PENDING.value,
                        None,
                        None,
                        now_iso,
                        expires_at,
                        None,
                    ),
                )
                self._append_audit_event(
                    conn,
                    actor_id=clean_actor,
                    session_id=str(wf_row["session_id"]),
                    workflow_id=clean_wf,
                    state_version=new_version,
                    tool_name="reopen_expired_hitl",
                    payload_hash=new_hash,
                    approval_id=new_approval_id,
                    outcome="HITL_REOPENED",
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    created_at=now_iso,
                )
                return self.get_workflow_snapshot(clean_wf, conn=conn)

            # Case B: Workflow is already EXPIRED (terminal under I-06) -> clone cleanly.
            latest_hitl = conn.execute(
                """
                SELECT reason_code, breach_amount_inr
                FROM hitl_approvals
                WHERE workflow_id = ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT 1
                """,
                (clean_wf,),
            ).fetchone()
            reason_code = (
                str(latest_hitl["reason_code"]) if latest_hitl is not None else "POLICY_EXCEPTION"
            )
            breach_amount = (
                float(latest_hitl["breach_amount_inr"]) if latest_hitl is not None else 0.0
            )
            new_wf_id = f"WF-{uuid.uuid4().hex[:10].upper()}"
            canonical_json, new_hash = canonicalize_and_hash_payload(
                party_id=party_id,
                items=items,
                payment_mode=payment_mode,
                split_credit_inr=split_credit,
                split_upi_inr=split_upi,
                van_id=van_id,
                state_version=1,
            )
            conn.execute(
                """
                INSERT INTO workflows (
                    workflow_id, session_id, actor_id, state, state_version,
                    party_id, payment_mode, split_credit_inr, split_upi_inr,
                    van_id, source_modality, payload_canonical_json, payload_hash,
                    policy_status, total_inr, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_wf_id,
                    str(wf_row["session_id"]),
                    clean_actor,
                    WorkflowState.AWAITING_HITL_APPROVAL.value,
                    1,
                    party_id,
                    payment_mode.value,
                    split_credit,
                    split_upi,
                    van_id,
                    str(wf_row["source_modality"]),
                    canonical_json,
                    new_hash,
                    str(wf_row["policy_status"]),
                    float(wf_row["total_inr"]),
                    now_iso,
                    now_iso,
                ),
            )
            self._replace_workflow_items(conn, new_wf_id, items)
            self._clone_latest_risk_brief(
                conn,
                source_workflow_id=clean_wf,
                target_workflow_id=new_wf_id,
                target_state_version=1,
                created_at=now_iso,
            )
            conn.execute(
                """
                INSERT INTO hitl_approvals (
                    approval_id, workflow_id, state_version, payload_hash,
                    reason_code, breach_amount_inr, status, supervisor_id,
                    decision_note, created_at, expires_at, decided_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_approval_id,
                    new_wf_id,
                    1,
                    new_hash,
                    reason_code,
                    breach_amount,
                    HitlStatus.PENDING.value,
                    None,
                    None,
                    now_iso,
                    expires_at,
                    None,
                ),
            )
            self._append_audit_event(
                conn,
                actor_id=clean_actor,
                session_id=str(wf_row["session_id"]),
                workflow_id=new_wf_id,
                state_version=1,
                tool_name="reopen_expired_hitl",
                payload_hash=new_hash,
                approval_id=new_approval_id,
                outcome="HITL_CLONED_FROM_EXPIRED",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                created_at=now_iso,
                detail={"source_workflow_id": clean_wf},
            )
            return self.get_workflow_snapshot(new_wf_id, conn=conn)

    def record_comms_dispatch_audit(
        self,
        workflow_id: str,
        *,
        actor_id: str = "dispatcher-1",
        session_id: str | None = None,
        language: ReceiptLanguage = ReceiptLanguage.HINGLISH,
        channel: CommunicationChannel = CommunicationChannel.WHATSAPP,
        reference_now: datetime | None = None,
    ) -> dict[str, Any]:
        """Generate localized comms preview and append COMMS_DISPATCHED audit event (B3-06)."""
        t0 = time.perf_counter()
        clean_wf = workflow_id.strip()
        clean_actor = actor_id.strip()
        if not clean_wf or not clean_actor:
            raise DomainValidationError("workflow_id and actor_id must not be empty.")

        now = _normalize_utc_now(reference_now)
        now_iso = now.isoformat()

        with self._db.write_transaction() as conn:
            summary = self._replenishment.generate_summary(
                workflow_id=clean_wf,
                language=language,
                channel=channel,
                reference_now=now,
                conn=conn,
            )
            wf_row = conn.execute(
                """
                SELECT session_id, state_version, payload_hash
                FROM workflows
                WHERE workflow_id = ?
                """,
                (clean_wf,),
            ).fetchone()
            eff_session = (
                session_id.strip()
                if session_id and session_id.strip()
                else (str(wf_row["session_id"]) if wf_row is not None else "COMMS-AUDIT")
            )
            state_version = int(wf_row["state_version"]) if wf_row is not None else None
            payload_hash = str(wf_row["payload_hash"]) if wf_row is not None else None

            self._append_audit_event(
                conn,
                actor_id=clean_actor,
                session_id=eff_session,
                workflow_id=clean_wf,
                state_version=state_version,
                tool_name="record_comms_dispatch_audit",
                payload_hash=payload_hash,
                outcome="COMMS_DISPATCHED",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                created_at=now_iso,
                detail={
                    "channel": channel.value,
                    "language": language.value,
                },
            )
            return {
                "workflow_id": summary.workflow_id,
                "channel": summary.channel.value,
                "language": summary.language.value,
                "formatted_message": summary.formatted_message,
                "audit_outcome": "COMMS_DISPATCHED",
                "recorded_at": now_iso,
            }
