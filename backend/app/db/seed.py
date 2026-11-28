"""Deterministic, accounting-reconciled database seeder for VaniOps (VAANIOPS-PS02)."""

import hashlib
import json
from datetime import UTC, datetime, timedelta

from app.db.database import DatabaseManager, get_db_manager

_SEEDED_TABLES: tuple[str, ...] = (
    "parties",
    "inventory_skus",
    "workflows",
    "workflow_items",
    "double_entry_ledger",
    "party_operational_memory",
)


def _canonical_workflow_payload(
    party_id: str,
    sku_id: str,
    qty: int,
    unit: str,
    payment_mode: str,
    van_id: str,
) -> tuple[str, str]:
    """Build deterministic sorted-key canonical JSON and SHA-256 payload hash for v1."""
    payload = {
        "items": [{"qty": qty, "sku_id": sku_id, "unit": unit}],
        "party_id": party_id,
        "payment_mode": payment_mode,
        "van_id": van_id,
    }
    canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    payload_hash = hashlib.sha256(f"{canonical_json}:1".encode("utf-8")).hexdigest()
    return canonical_json, payload_hash


def _normalize_utc_now(reference_now: datetime | None) -> datetime:
    """Validate timezone awareness and normalize reference timestamp to UTC."""
    if reference_now is None:
        return datetime.now(UTC)
    if reference_now.tzinfo is None or reference_now.utcoffset() is None:
        raise ValueError("reference_now must be timezone-aware.")
    return reference_now.astimezone(UTC)


def seed_database(
    db: DatabaseManager,
    reference_now: datetime | None = None,
) -> dict[str, int]:
    """Idempotently populate canonical Indian FMCG distribution records in strict FK order."""
    now = _normalize_utc_now(reference_now)
    db.initialize_schema()

    parties_rows = (
        (
            "PARTY-SHARMA-01",
            "Sharma General Store",
            json.dumps(["sharma store", "sharma ji", "sharma general", "sharma kirana"]),
            "+91-9876543210",
            "27AABCS1429B1Z5",
            50000.0,
            22010.0,
            "GOLD",
            (now - timedelta(days=90)).isoformat(),
        ),
        (
            "PARTY-SHARDA-02",
            "Sharda Medical Store",
            json.dumps(["sharda store", "sharda medical", "sharda ji"]),
            "+91-9876543211",
            "27AADCS9981K1Z2",
            75000.0,
            5000.0,
            "STANDARD",
            (now - timedelta(days=60)).isoformat(),
        ),
        (
            "PARTY-PATEL-03",
            "Patel Supermart",
            json.dumps(["patel mart", "patel supermart", "patel ji"]),
            "+91-9876543212",
            "24AAFCP3312M1Z8",
            150000.0,
            10000.0,
            "PRIORITY",
            (now - timedelta(days=60)).isoformat(),
        ),
    )

    # SKU-TS-2KG must precede SKU-TS-1KG because SKU-TS-1KG.alternate_sku_id references it.
    sku_rows = (
        (
            "SKU-TS-2KG",
            "Tata Salt 2kg",
            json.dumps(["tata salt 2kg", "bada namak", "salt 2kg"]),
            "PACK",
            1,
            12,
            48.0,
            0.0,
            960,
            0,
            240,
            "Tata Consumer Products",
            "B-201",
            (now + timedelta(days=180)).date().isoformat(),
            None,
        ),
        (
            "SKU-TS-1KG",
            "Tata Salt 1kg",
            json.dumps(["tata salt", "tata namak", "salt 1kg", "tata salt 1kg"]),
            "PACK",
            1,
            25,
            25.0,
            0.0,
            1625,
            0,
            500,
            "Tata Consumer Products",
            "B-104",
            (now + timedelta(days=18)).date().isoformat(),
            "SKU-TS-2KG",
        ),
        (
            "SKU-PG-FAM",
            "Parle-G Family Pack",
            json.dumps(["parle g", "parle ji", "parle biscuit", "parle-g"]),
            "PACK",
            1,
            24,
            200.0,
            18.0,
            120,
            0,
            30,
            "Parle Products Pvt Ltd",
            "PG-209",
            (now + timedelta(days=140)).date().isoformat(),
            None,
        ),
        (
            "SKU-AA-10KG",
            "Aashirvaad Atta 10kg",
            json.dumps(["atta", "aashirvaad", "aashirvaad atta", "gehun atta"]),
            "SACK",
            1,
            1,
            460.0,
            5.0,
            40,
            0,
            10,
            "ITC Foods Distribution",
            "AA-305",
            (now + timedelta(days=90)).date().isoformat(),
            None,
        ),
    )

    hist_canonical_json, hist_payload_hash = _canonical_workflow_payload(
        party_id="PARTY-SHARMA-01",
        sku_id="SKU-TS-1KG",
        qty=12,
        unit="CASE",
        payment_mode="CREDIT",
        van_id="Express Van 2",
    )

    weekly_schedule: tuple[tuple[int, int], ...] = ((1, 28), (2, 21), (3, 14), (4, 7))
    workflow_rows: list[tuple[object, ...]] = []
    workflow_item_rows: list[tuple[object, ...]] = []
    weekly_ledger_rows: list[tuple[object, ...]] = []

    for idx, days_ago in weekly_schedule:
        order_dt = now - timedelta(days=days_ago)
        wf_id = f"WF-HIST-SHARMA-0{idx}"
        tx_id = f"TX-HIST-SHARMA-0{idx}"
        pay_id = f"TX-PAY-SHARMA-0{idx}"

        workflow_rows.append(
            (
                wf_id,
                f"SESS-HIST-0{idx}",
                "seed-operator",
                "COMMITTED",
                1,
                "PARTY-SHARMA-01",
                "CREDIT",
                0.0,
                0.0,
                "Express Van 2",
                "voice",
                hist_canonical_json,
                hist_payload_hash,
                "CLEAR",
                7500.0,
                order_dt.isoformat(),
                order_dt.isoformat(),
            )
        )
        workflow_item_rows.append(
            (
                f"ITEM-HIST-SHARMA-0{idx}",
                wf_id,
                "SKU-TS-1KG",
                "peti",
                "CASE",
                12,
                300,
                7500.0,
                0.98,
            )
        )
        # Debit row must precede its PAYMENT settlement row (FK settles_tx_id).
        weekly_ledger_rows.append(
            (
                tx_id,
                wf_id,
                "PARTY-SHARMA-01",
                "DEBIT_DISPATCH",
                7500.0,
                0.0,
                None,
                None,
                (order_dt + timedelta(days=15)).date().isoformat(),
                f"SEED-IDEM-SHARMA-0{idx}",
                order_dt.isoformat(),
            )
        )
        weekly_ledger_rows.append(
            (
                pay_id,
                wf_id,
                "PARTY-SHARMA-01",
                "PAYMENT",
                7500.0,
                0.0,
                None,
                tx_id,
                None,
                f"SEED-IDEM-PAY-SHARMA-0{idx}",
                (order_dt + timedelta(days=2)).isoformat(),
            )
        )

    ledger_rows: list[tuple[object, ...]] = [
        (
            "TX-HIST-OVERDUE-01",
            None,
            "PARTY-SHARMA-01",
            "DEBIT_DISPATCH",
            12010.0,
            0.0,
            None,
            None,
            (now - timedelta(days=61)).date().isoformat(),
            "SEED-IDEM-OVERDUE-01",
            (now - timedelta(days=76)).isoformat(),
        ),
        (
            "TX-HIST-OVERDUE-02",
            None,
            "PARTY-SHARMA-01",
            "DEBIT_DISPATCH",
            10000.0,
            0.0,
            None,
            None,
            (now - timedelta(days=52)).date().isoformat(),
            "SEED-IDEM-OVERDUE-02",
            (now - timedelta(days=67)).isoformat(),
        ),
        *weekly_ledger_rows,
        (
            "TX-HIST-SHARDA-01",
            None,
            "PARTY-SHARDA-02",
            "DEBIT_DISPATCH",
            5000.0,
            0.0,
            None,
            None,
            (now + timedelta(days=10)).date().isoformat(),
            "SEED-IDEM-SHARDA-01",
            (now - timedelta(days=5)).isoformat(),
        ),
        (
            "TX-HIST-PATEL-01",
            None,
            "PARTY-PATEL-03",
            "DEBIT_DISPATCH",
            10000.0,
            0.0,
            None,
            None,
            (now + timedelta(days=15)).date().isoformat(),
            "SEED-IDEM-PATEL-01",
            (now - timedelta(days=4)).isoformat(),
        ),
    ]

    memory_row = (
        "MEM-SHARMA-01",
        "PARTY-SHARMA-01",
        "Express Van 2",
        "CREDIT",
        "hi",
        json.dumps(["SKU-TS-1KG", "SKU-PG-FAM"]),
        4,
        "TX-HIST-SHARMA-04",
        (now - timedelta(days=7)).isoformat(),
    )

    with db.write_transaction() as conn:
        conn.executemany(
            """
            INSERT OR IGNORE INTO parties (
                party_id, canonical_name, aliases_json, phone, gstin,
                credit_limit_inr, current_balance_inr, tier, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            parties_rows,
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO inventory_skus (
                sku_id, canonical_name, aliases_json, base_unit,
                pack_to_base_qty, case_to_base_qty, unit_price_inr, gst_rate_pct,
                stock_base_qty, reserved_base_qty, reorder_threshold_qty,
                preferred_vendor_name, batch_code, batch_expiry_date, alternate_sku_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            sku_rows,
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO workflows (
                workflow_id, session_id, actor_id, state, state_version,
                party_id, payment_mode, split_credit_inr, split_upi_inr,
                van_id, source_modality, payload_canonical_json, payload_hash,
                policy_status, total_inr, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            workflow_rows,
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO workflow_items (
                item_id, workflow_id, sku_id, spoken_unit, normalized_unit,
                qty, base_qty, line_total_inr, match_confidence
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            workflow_item_rows,
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO double_entry_ledger (
                tx_id, workflow_id, party_id, entry_type, amount_inr, gst_inr,
                reverses_tx_id, settles_tx_id, due_date, idempotency_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ledger_rows,
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO party_operational_memory (
                memory_id, party_id, preferred_van_id, default_payment_mode,
                receipt_language, top_skus_json, source_tx_count,
                last_promoted_tx_id, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            memory_row,
        )

        counts: dict[str, int] = {}
        for table in _SEEDED_TABLES:
            row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            counts[table] = int(row[0]) if row else 0
        return counts


if __name__ == "__main__":
    db_manager = get_db_manager()
    seeded_counts = seed_database(db_manager)
    health_status = db_manager.health_check()
    print(json.dumps({"counts": seeded_counts, "health": health_status}, indent=2))
