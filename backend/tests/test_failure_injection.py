"""Adversarial failure-injection tests: auth, TOCTOU, TTL expiry, stock race, UTC."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.agents.memory_promoter import MemoryPromoter
from app.agents.replenishment_agent import ReplenishmentAgent
from app.agents.risk_sentinel import RiskSentinel
from app.config import Settings
from app.db.database import DatabaseManager
from app.db.seed import seed_database
from app.domain.models import (
    ApprovalExpiredError,
    CommitOrderCommand,
    DomainValidationError,
    HitlStatus,
    InvalidStateTransitionError,
    PackagingUnit,
    PaymentMode,
    SpokenItemInput,
    StaleApprovalError,
    SupervisorDecisionCommand,
    UnauthorizedCommitError,
    UpsertDraftCommand,
    WorkflowState,
)
from app.domain.policy import PolicyEngine
from app.domain.resolver import CatalogResolver
from app.domain.workflow_service import WorkflowService

FIXED_NOW = datetime(2026, 11, 25, 11, 40, tzinfo=UTC)


def _service(tmp_path: Path) -> tuple[DatabaseManager, WorkflowService]:
    db_path = tmp_path / "failure_injection.db"
    db = DatabaseManager(db_path=db_path)
    seed_database(db, reference_now=FIXED_NOW)
    settings = Settings(db_path=str(db_path), supervisor_token="SUP-TEST-TOKEN")
    return db, WorkflowService(db, settings)


def test_wrong_supervisor_token_rejected_403(tmp_path: Path) -> None:
    _, svc = _service(tmp_path)
    draft = svc.upsert_dispatch_draft(
        UpsertDraftCommand(
            session_id="S-AUTH",
            actor_id="op",
            party_query="Sharma store",
            items=(SpokenItemInput(sku_query="tata salt 1kg", qty=50, unit_spoken="peti"),),
        ),
        reference_now=FIXED_NOW,
    )
    val = svc.validate_dispatch_workflow(draft.workflow_id, reference_now=FIXED_NOW)
    assert val.active_hitl is not None

    with pytest.raises(UnauthorizedCommitError) as exc_info:
        svc.decide_hitl_approval(
            SupervisorDecisionCommand(
                approval_id=val.active_hitl.approval_id,
                supervisor_id="sup-1",
                approved=True,
                expected_payload_hash=val.payload_hash,
                expected_state_version=1,
            ),
            supervisor_token="WRONG",
            reference_now=FIXED_NOW,
        )
    assert exc_info.value.http_status == 403


def test_barge_in_supersedes_hitl_and_blocks_stale_approval_409(tmp_path: Path) -> None:
    _, svc = _service(tmp_path)
    draft = svc.upsert_dispatch_draft(
        UpsertDraftCommand(
            session_id="S-TOCTOU",
            actor_id="op",
            party_query="Sharma store",
            items=(SpokenItemInput(sku_query="tata salt 1kg", qty=50, unit_spoken="peti"),),
        ),
        reference_now=FIXED_NOW,
    )
    val1 = svc.validate_dispatch_workflow(draft.workflow_id, reference_now=FIXED_NOW)
    assert val1.active_hitl is not None

    # Barge-in edit bumps state_version 1 -> 2 and supersedes old HITL
    svc.upsert_dispatch_draft(
        UpsertDraftCommand(
            session_id="S-TOCTOU",
            actor_id="op",
            workflow_id=draft.workflow_id,
            party_query="Sharma store",
            items=(
                SpokenItemInput(sku_query="tata salt 1kg", qty=50, unit_spoken="peti"),
                SpokenItemInput(sku_query="parle g", qty=1, unit_spoken="dabba"),
            ),
        ),
        reference_now=FIXED_NOW,
    )
    svc.validate_dispatch_workflow(draft.workflow_id, reference_now=FIXED_NOW)

    with pytest.raises(StaleApprovalError) as exc_info:
        svc.decide_hitl_approval(
            SupervisorDecisionCommand(
                approval_id=val1.active_hitl.approval_id,
                supervisor_id="sup-1",
                approved=True,
                expected_payload_hash=val1.payload_hash,
                expected_state_version=1,
            ),
            supervisor_token="SUP-TEST-TOKEN",
            reference_now=FIXED_NOW,
        )
    assert exc_info.value.http_status == 409


def test_hitl_ttl_expiry_raises_410_and_persists_expired(tmp_path: Path) -> None:
    _, svc = _service(tmp_path)
    draft = svc.upsert_dispatch_draft(
        UpsertDraftCommand(
            session_id="S-TTL",
            actor_id="op",
            party_query="Sharma store",
            items=(SpokenItemInput(sku_query="tata salt 1kg", qty=50, unit_spoken="peti"),),
        ),
        reference_now=FIXED_NOW,
    )
    val = svc.validate_dispatch_workflow(draft.workflow_id, reference_now=FIXED_NOW)
    assert val.active_hitl is not None

    with pytest.raises(ApprovalExpiredError) as exc_info:
        svc.decide_hitl_approval(
            SupervisorDecisionCommand(
                approval_id=val.active_hitl.approval_id,
                supervisor_id="sup-1",
                approved=True,
                expected_payload_hash=val.payload_hash,
                expected_state_version=1,
            ),
            supervisor_token="SUP-TEST-TOKEN",
            reference_now=FIXED_NOW + timedelta(seconds=121),
        )
    assert exc_info.value.http_status == 410

    snap = svc.get_workflow_snapshot(draft.workflow_id)
    assert snap.state == WorkflowState.EXPIRED
    assert snap.active_hitl is not None
    assert snap.active_hitl.status == HitlStatus.EXPIRED


def test_commit_without_readback_403_and_live_stock_race_409(tmp_path: Path) -> None:
    db, svc = _service(tmp_path)
    draft = svc.upsert_dispatch_draft(
        UpsertDraftCommand(
            session_id="S-RACE",
            actor_id="op",
            party_query="Patel mart",
            items=(SpokenItemInput(sku_query="tata salt 1kg", qty=10, unit_spoken="peti"),),
        ),
        reference_now=FIXED_NOW,
    )
    val = svc.validate_dispatch_workflow(draft.workflow_id, reference_now=FIXED_NOW)
    assert val.state == WorkflowState.AWAITING_VOICE_CONFIRM

    with pytest.raises(UnauthorizedCommitError) as rb_exc:
        svc.commit_dispatch_order(
            CommitOrderCommand(
                workflow_id=draft.workflow_id,
                session_id="S-RACE",
                actor_id="op",
                expected_payload_hash=val.payload_hash,
                user_confirmed_readback=False,
            ),
            reference_now=FIXED_NOW,
        )
    assert rb_exc.value.http_status == 403

    # Simulate concurrent stock depletion before commit runs
    with db.write_transaction() as conn:
        conn.execute("UPDATE inventory_skus SET stock_base_qty = 10 WHERE sku_id = 'SKU-TS-1KG'")

    with pytest.raises(InvalidStateTransitionError) as stock_exc:
        svc.commit_dispatch_order(
            CommitOrderCommand(
                workflow_id=draft.workflow_id,
                session_id="S-RACE",
                actor_id="op",
                expected_payload_hash=val.payload_hash,
                user_confirmed_readback=True,
            ),
            reference_now=FIXED_NOW,
        )
    assert stock_exc.value.http_status == 409

    with db.read_only_connection() as ro:
        assert int(ro.execute("SELECT COUNT(*) FROM dispatch_tickets").fetchone()[0]) == 0


def test_naive_utc_and_split_math_mismatch_rejected_422(tmp_path: Path) -> None:
    db, svc = _service(tmp_path)
    naive = datetime(2026, 11, 25, 11, 40)
    item = CatalogResolver(db).build_item_from_sku_id("SKU-TS-1KG", 2, PackagingUnit.CASE)

    with pytest.raises(DomainValidationError):
        RiskSentinel(db).analyze(
            workflow_id="WF-1",
            state_version=1,
            party_id="PARTY-PATEL-03",
            items=(item,),
            reference_now=naive,
        )
    with pytest.raises(DomainValidationError):
        ReplenishmentAgent(db).plan_reorder_pos(
            trigger_workflow_id="WF-1",
            sku_ids=("SKU-TS-1KG",),
            reference_now=naive,
        )
    with pytest.raises(DomainValidationError):
        svc.upsert_dispatch_draft(
            UpsertDraftCommand(
                session_id="S-UTC",
                actor_id="op",
                party_query="Patel mart",
                items=(SpokenItemInput(sku_query="tata salt 1kg", qty=2, unit_spoken="peti"),),
            ),
            reference_now=naive,
        )
    with pytest.raises(DomainValidationError):
        MemoryPromoter(db).promote_from_commit(
            workflow_id="WF-1",
            ledger_tx_id="TX-1",
            reference_now=naive,
            conn=None,
        )
    with pytest.raises(DomainValidationError) as split_exc:
        PolicyEngine(db).evaluate(
            party_id="PARTY-PATEL-03",
            items=(item,),
            payment_mode=PaymentMode.SPLIT,
            split_credit_inr=100.0,
            split_upi_inr=100.0,
            reference_now=FIXED_NOW,
        )
    assert split_exc.value.http_status == 422
