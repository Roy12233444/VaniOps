"""Adversarial workflow invariant tests: Hero Demo, state graph, idempotency, triggers."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.config import Settings
from app.db.database import DatabaseManager
from app.db.seed import seed_database
from app.domain.models import (
    ALLOWED_STATE_TRANSITIONS,
    ApplyResolutionCommand,
    CommitOrderCommand,
    InvalidStateTransitionError,
    PolicyStatus,
    RecoveryPlanCode,
    ResolutionType,
    ReverseOrderCommand,
    RiskSeverity,
    SpokenItemInput,
    UpsertDraftCommand,
    WorkflowState,
    assert_valid_transition,
)
from app.domain.workflow_service import WorkflowService

FIXED_NOW = datetime(2026, 11, 25, 11, 40, tzinfo=UTC)


def _service(tmp_path: Path) -> tuple[DatabaseManager, WorkflowService]:
    db_path = tmp_path / "invariants.db"
    db = DatabaseManager(db_path=db_path)
    seed_database(db, reference_now=FIXED_NOW)
    settings = Settings(db_path=str(db_path), supervisor_token="SUP-TEST-TOKEN")
    return db, WorkflowService(db, settings)


def test_authoritative_state_graph_blocks_illegal_jumps() -> None:
    with pytest.raises(InvalidStateTransitionError) as exc_info:
        assert_valid_transition(WorkflowState.AWAITING_HITL_APPROVAL, WorkflowState.COMMITTED)
    assert exc_info.value.http_status == 409

    for terminal in (WorkflowState.REVERSED, WorkflowState.REJECTED, WorkflowState.EXPIRED):
        assert ALLOWED_STATE_TRANSITIONS[terminal] == frozenset()


def test_hero_demo_split_commit_idempotency_and_voice_undo(tmp_path: Path) -> None:
    db, svc = _service(tmp_path)

    draft = svc.upsert_dispatch_draft(
        UpsertDraftCommand(
            session_id="SESS-HERO",
            actor_id="voice-op",
            party_query="Sharma store",
            items=(
                SpokenItemInput(sku_query="tata salt 1kg", qty=50, unit_spoken="peti"),
                SpokenItemInput(sku_query="parle g", qty=15, unit_spoken="dabba"),
            ),
        ),
        reference_now=FIXED_NOW,
    )
    assert draft.memory_hit is True
    assert draft.van_id == "Express Van 2"
    assert draft.total_inr == 34790.0

    validated = svc.validate_dispatch_workflow(draft.workflow_id, reference_now=FIXED_NOW)
    assert validated.state == WorkflowState.AWAITING_HITL_APPROVAL
    assert validated.policy_status == PolicyStatus.EXCEPTION
    assert validated.active_hitl is not None
    assert validated.active_hitl.breach_amount_inr == 6800.0
    assert validated.latest_risk_brief is not None
    assert validated.latest_risk_brief.severity == RiskSeverity.HIGH
    assert [p.plan_code for p in validated.recovery_plans] == [
        RecoveryPlanCode.PLAN_A_SPLIT_PAYMENT,
        RecoveryPlanCode.PLAN_B_CAP_TO_CREDIT,
        RecoveryPlanCode.PLAN_D_HITL_OVERRIDE,
    ]

    resolved = svc.apply_workflow_resolution(
        ApplyResolutionCommand(
            workflow_id=draft.workflow_id,
            session_id="SESS-HERO",
            actor_id="voice-op",
            resolution_type=ResolutionType.SPLIT_PAYMENT,
            split_credit_inr=27990.0,
            split_upi_inr=6800.0,
        ),
        reference_now=FIXED_NOW,
    )
    assert resolved.state_version == 2
    assert resolved.state == WorkflowState.AWAITING_VOICE_CONFIRM

    commit_cmd = CommitOrderCommand(
        workflow_id=draft.workflow_id,
        session_id="SESS-HERO",
        actor_id="voice-op",
        expected_payload_hash=resolved.payload_hash,
        user_confirmed_readback=True,
    )
    committed = svc.commit_dispatch_order(commit_cmd, reference_now=FIXED_NOW)
    assert committed.state == WorkflowState.COMMITTED
    assert len(committed.triggered_po_ids) == 1

    # Idempotent replay (I-12)
    replayed = svc.commit_dispatch_order(commit_cmd, reference_now=FIXED_NOW)
    assert replayed == committed

    with db.read_only_connection() as ro:
        assert int(
            ro.execute(
                "SELECT stock_base_qty FROM inventory_skus WHERE sku_id = 'SKU-TS-1KG'"
            ).fetchone()[0]
        ) == 375
        assert float(
            ro.execute(
                "SELECT current_balance_inr FROM parties WHERE party_id = 'PARTY-SHARMA-01'"
            ).fetchone()[0]
        ) == 50000.0
        assert int(
            ro.execute(
                "SELECT source_tx_count FROM party_operational_memory "
                "WHERE party_id = 'PARTY-SHARMA-01'"
            ).fetchone()[0]
        ) == 5
        assert int(
            ro.execute(
                "SELECT COUNT(*) FROM double_entry_ledger WHERE workflow_id = ?",
                (draft.workflow_id,),
            ).fetchone()[0]
        ) == 1

    # Voice Undo (append-only compensating reversal)
    reversed_res = svc.reverse_dispatch_order(
        ReverseOrderCommand(
            session_id="SESS-HERO",
            actor_id="voice-op",
            reason="Wrong van",
        ),
        reference_now=FIXED_NOW,
    )
    assert reversed_res.state == WorkflowState.REVERSED
    assert reversed_res.voided_po_ids == committed.triggered_po_ids

    with db.read_only_connection() as ro:
        assert int(
            ro.execute(
                "SELECT stock_base_qty FROM inventory_skus WHERE sku_id = 'SKU-TS-1KG'"
            ).fetchone()[0]
        ) == 1625
        assert float(
            ro.execute(
                "SELECT current_balance_inr FROM parties WHERE party_id = 'PARTY-SHARMA-01'"
            ).fetchone()[0]
        ) == 22010.0
        assert str(
            ro.execute(
                "SELECT status FROM dispatch_tickets WHERE workflow_id = ?",
                (draft.workflow_id,),
            ).fetchone()[0]
        ) == "CANCELLED"
        assert str(
            ro.execute(
                "SELECT status FROM reorder_purchase_orders WHERE po_id = ?",
                (committed.triggered_po_ids[0],),
            ).fetchone()[0]
        ) == "VOIDED_BY_REVERSAL"


def test_append_only_triggers_block_ledger_and_audit_mutations(tmp_path: Path) -> None:
    db, svc = _service(tmp_path)
    draft = svc.upsert_dispatch_draft(
        UpsertDraftCommand(
            session_id="SESS-TRIG",
            actor_id="voice-op",
            party_query="Patel mart",
            items=(SpokenItemInput(sku_query="tata salt 1kg", qty=2, unit_spoken="peti"),),
        ),
        reference_now=FIXED_NOW,
    )
    assert draft.workflow_id

    with db.write_transaction() as conn:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("UPDATE double_entry_ledger SET amount_inr = 1.0")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("DELETE FROM double_entry_ledger")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("UPDATE audit_events SET outcome = 'TAMPERED'")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            conn.execute("DELETE FROM audit_events")
