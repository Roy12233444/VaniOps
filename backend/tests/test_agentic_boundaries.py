"""Adversarial boundary tests: physical read-only isolation (I-06) & commit-only memory."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.agents.memory_promoter import MemoryPromoter
from app.agents.recovery_solver import RecoverySolver
from app.agents.replenishment_agent import ReplenishmentAgent
from app.agents.risk_sentinel import RiskSentinel
from app.db.database import DatabaseManager
from app.db.seed import seed_database
from app.domain.models import (
    CommunicationChannel,
    DomainValidationError,
    InvalidStateTransitionError,
    PackagingUnit,
    PaymentMode,
    ReceiptLanguage,
    ReorderPoStatus,
    SpokenItemInput,
)
from app.domain.policy import PolicyEngine
from app.domain.resolver import CatalogResolver

FIXED_NOW = datetime(2026, 11, 25, 11, 40, tzinfo=UTC)


def _setup_db(tmp_path: Path) -> DatabaseManager:
    db = DatabaseManager(db_path=tmp_path / "boundaries.db")
    seed_database(db, reference_now=FIXED_NOW)
    return db


def test_read_only_connection_physically_blocks_writes(tmp_path: Path) -> None:
    db = _setup_db(tmp_path)
    with db.read_only_connection() as ro:
        with pytest.raises(sqlite3.OperationalError):
            ro.execute(
                "UPDATE parties SET current_balance_inr = 0.0 WHERE party_id = 'PARTY-SHARMA-01'"
            )


def test_read_only_agents_leave_zero_persistent_side_effects(tmp_path: Path) -> None:
    db = _setup_db(tmp_path)
    resolver = CatalogResolver(db)
    policy = PolicyEngine(db)
    recovery = RecoverySolver(db, policy_engine=policy, resolver=resolver)
    risk = RiskSentinel(db)
    replenishment = ReplenishmentAgent(db)

    draft = resolver.resolve_draft(
        "Sharma store",
        (
            SpokenItemInput(sku_query="tata salt 1kg", qty=50, unit_spoken="peti"),
            SpokenItemInput(sku_query="parle g", qty=15, unit_spoken="dabba"),
        ),
    )
    assert draft.party is not None
    summary = policy.evaluate(
        party_id=draft.party.party_id,
        items=draft.items,
        payment_mode=PaymentMode.CREDIT,
        reference_now=FIXED_NOW,
    )
    enriched = recovery.enrich_policy_summary(
        party_id=draft.party.party_id,
        items=draft.items,
        policy_summary=summary,
        reference_now=FIXED_NOW,
    )
    assert len(enriched.recovery_plans) == 3

    brief = risk.analyze(
        workflow_id="WF-RO-TEST",
        state_version=1,
        party_id=draft.party.party_id,
        items=draft.items,
        reference_now=FIXED_NOW,
    )
    assert brief.volume_spike_ratio >= 4.0

    with db.write_transaction() as conn:
        conn.execute("UPDATE inventory_skus SET stock_base_qty = 375 WHERE sku_id = 'SKU-TS-1KG'")

    pos = replenishment.plan_reorder_pos(
        trigger_workflow_id="WF-RO-TEST",
        sku_ids=("SKU-TS-1KG", "SKU-PG-FAM"),
        reference_now=FIXED_NOW,
    )
    assert len(pos) == 1
    assert pos[0].suggested_qty == 1125
    assert pos[0].estimated_cost_inr == 28125.0
    assert pos[0].status == ReorderPoStatus.AWAITING_HITL_APPROVAL

    with db.read_only_connection() as ro:
        assert int(ro.execute("SELECT COUNT(*) FROM risk_briefs").fetchone()[0]) == 0
        assert int(
            ro.execute("SELECT COUNT(*) FROM reorder_purchase_orders").fetchone()[0]
        ) == 0


def test_replenishment_receipt_state_gate_and_languages(tmp_path: Path) -> None:
    db = _setup_db(tmp_path)
    agent = ReplenishmentAgent(db)

    with db.write_transaction() as conn:
        conn.execute(
            """
            INSERT INTO workflows (
                workflow_id, session_id, actor_id, state, state_version,
                party_id, payment_mode, split_credit_inr, split_upi_inr,
                van_id, source_modality, payload_canonical_json, payload_hash,
                policy_status, total_inr, created_at, updated_at
            ) VALUES (
                'WF-DRAFT-ONLY', 'S-1', 'op', 'DRAFT', 1,
                'PARTY-PATEL-03', 'CASH', 0.0, 0.0,
                NULL, 'voice', '{}', 'h', 'UNVALIDATED', 100.0, ?, ?
            )
            """,
            (FIXED_NOW.isoformat(), FIXED_NOW.isoformat()),
        )

    for chan in (CommunicationChannel.WHATSAPP, CommunicationChannel.SMS):
        with pytest.raises(InvalidStateTransitionError) as exc_info:
            agent.generate_summary(
                workflow_id="WF-DRAFT-ONLY",
                channel=chan,
                reference_now=FIXED_NOW,
            )
        assert exc_info.value.http_status == 409

    for lang in (ReceiptLanguage.HI, ReceiptLanguage.HINGLISH, ReceiptLanguage.EN):
        res = agent.generate_summary(
            workflow_id="WF-HIST-SHARMA-04",
            language=lang,
            channel=CommunicationChannel.WHATSAPP,
            reference_now=FIXED_NOW,
        )
        assert "7,500.00" in res.formatted_message

    item = CatalogResolver(db).build_item_from_sku_id("SKU-TS-1KG", 10, PackagingUnit.CASE)
    hi_txt, en_txt = agent.build_ticket_receipts(
        workflow_id="WF-SPLIT",
        party_name="Sharma General Store",
        ticket_no="TKT-1",
        van_id="Express Van 2",
        payment_mode=PaymentMode.SPLIT,
        total_inr=6250.0,
        items=(item,),
        split_credit_inr=5000.0,
        split_upi_inr=1250.0,
    )
    assert "5,000.00" in hi_txt and "1,250.00" in en_txt


def test_memory_promoter_blocks_non_committed_states_and_conn_none(tmp_path: Path) -> None:
    db = _setup_db(tmp_path)
    promoter = MemoryPromoter(db)

    assert promoter.get_party_memory(party_id="PARTY-SHARMA-01").source_tx_count == 4
    assert promoter.get_party_memory(party_id="PARTY-PATEL-03").memory_hit is False

    with pytest.raises(DomainValidationError) as conn_exc:
        promoter.promote_from_commit(
            workflow_id="WF-HIST-SHARMA-04",
            ledger_tx_id="TX-HIST-SHARMA-04",
            reference_now=FIXED_NOW,
            conn=None,
        )
    assert conn_exc.value.http_status == 422

    with db.write_transaction() as conn:
        conn.execute(
            """
            INSERT INTO workflows (
                workflow_id, session_id, actor_id, state, state_version,
                party_id, payment_mode, split_credit_inr, split_upi_inr,
                van_id, source_modality, payload_canonical_json, payload_hash,
                policy_status, total_inr, created_at, updated_at
            ) VALUES (
                'WF-REVERSED-MEM', 'S-M', 'op', 'REVERSED', 2,
                'PARTY-PATEL-03', 'CASH', 0.0, 0.0,
                NULL, 'voice', '{}', 'h2', 'CLEAR', 100.0, ?, ?
            )
            """,
            (FIXED_NOW.isoformat(), FIXED_NOW.isoformat()),
        )
        with pytest.raises(InvalidStateTransitionError) as rev_exc:
            promoter.promote_from_commit(
                workflow_id="WF-REVERSED-MEM",
                ledger_tx_id="TX-HIST-SHARMA-04",
                reference_now=FIXED_NOW,
                conn=conn,
            )
        assert rev_exc.value.http_status == 409
