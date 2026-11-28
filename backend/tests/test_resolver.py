"""Adversarial unit tests for CatalogResolver and Indian packaging unit normalization."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.db.database import DatabaseManager
from app.db.seed import seed_database
from app.domain.models import (
    DomainValidationError,
    EntityNotFoundError,
    PackagingUnit,
    SpokenItemInput,
)
from app.domain.resolver import CatalogResolver, normalize_packaging_unit

FIXED_NOW = datetime(2026, 11, 25, 11, 40, tzinfo=UTC)


def _seeded_resolver(tmp_path: Path) -> CatalogResolver:
    db = DatabaseManager(db_path=tmp_path / "resolver.db")
    seed_database(db, reference_now=FIXED_NOW)
    return CatalogResolver(db)


@pytest.mark.parametrize(
    ("raw_unit", "expected"),
    [
        ("peti", PackagingUnit.CASE),
        ("Cases", PackagingUnit.CASE),
        ("dabba", PackagingUnit.PACK),
        ("pack", PackagingUnit.PACK),
        ("bora", PackagingUnit.SACK),
        ("katta", PackagingUnit.SACK),
        ("kilo", PackagingUnit.KG),
        ("kg", PackagingUnit.KG),
    ],
)
def test_normalize_packaging_unit_indian_synonyms(
    raw_unit: str,
    expected: PackagingUnit,
) -> None:
    assert normalize_packaging_unit(raw_unit) == expected


def test_normalize_packaging_unit_rejects_unknown_unit() -> None:
    with pytest.raises(DomainValidationError) as exc_info:
        normalize_packaging_unit("drum")
    assert exc_info.value.http_status == 422


def test_hinglish_phonetic_resolution_and_gst_totals(tmp_path: Path) -> None:
    resolver = _seeded_resolver(tmp_path)
    result = resolver.resolve_draft(
        party_query="Sharma store",
        items=(
            SpokenItemInput(sku_query="tata namak", qty=10, unit_spoken="peti"),
            SpokenItemInput(sku_query="parle ji", qty=15, unit_spoken="dabba"),
            SpokenItemInput(sku_query="gehun atta", qty=5, unit_spoken="bora"),
        ),
    )
    assert result.has_ambiguities is False
    assert result.party is not None
    assert result.party.party_id == "PARTY-SHARMA-01"

    by_sku = {item.sku_id: item for item in result.items}
    assert by_sku["SKU-TS-1KG"].base_qty == 250
    assert by_sku["SKU-TS-1KG"].line_total_inr == 6250.0
    assert by_sku["SKU-PG-FAM"].line_subtotal_inr == 3000.0
    assert by_sku["SKU-PG-FAM"].line_gst_inr == 540.0
    assert by_sku["SKU-PG-FAM"].line_total_inr == 3540.0
    assert by_sku["SKU-AA-10KG"].line_subtotal_inr == 2300.0
    assert by_sku["SKU-AA-10KG"].line_gst_inr == 115.0
    assert by_sku["SKU-AA-10KG"].line_total_inr == 2415.0
    assert result.total_inr == 12205.0


def test_duplicate_spoken_lines_coalesce_deterministically(tmp_path: Path) -> None:
    resolver = _seeded_resolver(tmp_path)
    result = resolver.resolve_draft(
        party_query="Patel mart",
        items=(
            SpokenItemInput(sku_query="tata salt", qty=10, unit_spoken="peti"),
            SpokenItemInput(sku_query="tata namak", qty=5, unit_spoken="case"),
        ),
    )
    assert result.has_ambiguities is False
    assert len(result.items) == 1
    assert result.items[0].sku_id == "SKU-TS-1KG"
    assert result.items[0].qty == 15
    assert result.items[0].base_qty == 375
    assert result.items[0].line_total_inr == 9375.0


def test_tie_margin_and_low_confidence_trigger_ambiguity(tmp_path: Path) -> None:
    resolver = _seeded_resolver(tmp_path)
    tie_res = resolver.resolve_draft(
        party_query="shar",
        items=(SpokenItemInput(sku_query="tata salt", qty=1, unit_spoken="peti"),),
    )
    assert tie_res.has_ambiguities is True
    assert tie_res.party is None
    assert tie_res.ambiguities[0].field == "party"

    low_res = resolver.resolve_draft(
        party_query="Sharma store",
        items=(SpokenItemInput(sku_query="xyz unknown item", qty=1, unit_spoken="peti"),),
    )
    assert low_res.has_ambiguities is True
    assert low_res.ambiguities[0].field == "sku"
    assert low_res.ambiguities[0].reason == "LOW_CONFIDENCE"


def test_incompatible_unit_and_missing_ids_fail_closed(tmp_path: Path) -> None:
    resolver = _seeded_resolver(tmp_path)
    with pytest.raises(DomainValidationError) as unit_exc:
        resolver.build_item_from_sku_id("SKU-TS-1KG", 2, PackagingUnit.SACK)
    assert unit_exc.value.http_status == 422

    with pytest.raises(EntityNotFoundError) as party_exc:
        resolver.resolve_party_by_id("PARTY-NOPE")
    assert party_exc.value.http_status == 404

    with pytest.raises(EntityNotFoundError) as sku_exc:
        resolver.build_item_from_sku_id("SKU-NOPE", 1, PackagingUnit.PACK)
    assert sku_exc.value.http_status == 404
