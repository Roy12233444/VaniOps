"""Deterministic Indian packaging unit and Hinglish fuzzy/phonetic entity resolver."""

import json
import re
import sqlite3
from collections.abc import Sequence
from contextlib import nullcontext
from difflib import SequenceMatcher
from typing import Literal

from pydantic import Field

from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import (
    AmbiguityIssue,
    DomainModel,
    DomainValidationError,
    EntityCandidate,
    EntityNotFoundError,
    PackagingUnit,
    PartyTier,
    ResolvedLineItem,
    ResolvedParty,
    SpokenItemInput,
)

_UNIT_SYNONYMS: dict[str, PackagingUnit] = {
    # CASE
    "peti": PackagingUnit.CASE,
    "petiyan": PackagingUnit.CASE,
    "petis": PackagingUnit.CASE,
    "case": PackagingUnit.CASE,
    "cases": PackagingUnit.CASE,
    "carton": PackagingUnit.CASE,
    "cartons": PackagingUnit.CASE,
    "cartoon": PackagingUnit.CASE,
    "cartoons": PackagingUnit.CASE,
    "box": PackagingUnit.CASE,
    "boxes": PackagingUnit.CASE,
    "crate": PackagingUnit.CASE,
    "crates": PackagingUnit.CASE,
    # PACK
    "dabba": PackagingUnit.PACK,
    "dabbe": PackagingUnit.PACK,
    "daba": PackagingUnit.PACK,
    "pack": PackagingUnit.PACK,
    "packs": PackagingUnit.PACK,
    "packet": PackagingUnit.PACK,
    "packets": PackagingUnit.PACK,
    "pkt": PackagingUnit.PACK,
    "pkts": PackagingUnit.PACK,
    "pouch": PackagingUnit.PACK,
    "pouches": PackagingUnit.PACK,
    "piece": PackagingUnit.PACK,
    "pieces": PackagingUnit.PACK,
    "pcs": PackagingUnit.PACK,
    "unit": PackagingUnit.PACK,
    "units": PackagingUnit.PACK,
    # SACK
    "bora": PackagingUnit.SACK,
    "bore": PackagingUnit.SACK,
    "bori": PackagingUnit.SACK,
    "boriyan": PackagingUnit.SACK,
    "katta": PackagingUnit.SACK,
    "katte": PackagingUnit.SACK,
    "sack": PackagingUnit.SACK,
    "sacks": PackagingUnit.SACK,
    "bag": PackagingUnit.SACK,
    "bags": PackagingUnit.SACK,
    # KG
    "kg": PackagingUnit.KG,
    "kgs": PackagingUnit.KG,
    "kilo": PackagingUnit.KG,
    "kilos": PackagingUnit.KG,
    "kilogram": PackagingUnit.KG,
    "kilograms": PackagingUnit.KG,
}

_PARTY_TRAILING_FILLERS: frozenset[str] = frozenset({"bhaiya", "bhai", "wale", "dukaan", "ji"})

_PHONETIC_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("ph", "f"),
    ("bh", "b"),
    ("dh", "d"),
    ("th", "t"),
    ("kh", "k"),
    ("gh", "g"),
    ("sh", "s"),
    ("ch", "c"),
    ("v", "w"),
    ("z", "j"),
    ("ee", "i"),
    ("oo", "u"),
    ("aa", "a"),
    ("ey", "e"),
)


def normalize_packaging_unit(spoken_unit: str) -> PackagingUnit:
    """Map regional Hinglish/English packaging terms to canonical PackagingUnit or fail closed."""
    cleaned = spoken_unit.strip().lower().rstrip(".")
    unit = _UNIT_SYNONYMS.get(cleaned)
    if unit is None:
        raise DomainValidationError(
            f"Unsupported packaging unit: '{spoken_unit}'.",
            details={
                "spoken_unit": spoken_unit,
                "supported_units": [u.value for u in PackagingUnit],
            },
        )
    return unit


def _normalize_text(text: str) -> str:
    """Fold case, strip punctuation, and collapse whitespace."""
    folded = re.sub(r"[^a-z0-9\s]", " ", text.strip().lower())
    return " ".join(folded.split())


def _strip_party_fillers(norm_text: str) -> str:
    """Strip conversational trailing honorifics/fillers while keeping at least one token."""
    tokens = norm_text.split()
    while len(tokens) > 1 and tokens[-1] in _PARTY_TRAILING_FILLERS:
        tokens.pop()
    return " ".join(tokens)


def _phonetic_key(norm_text: str) -> str:
    """Normalize common Hinglish transliteration variants into a phonetic key."""
    if not norm_text:
        return ""
    out_tokens: list[str] = []
    for raw_tok in norm_text.split():
        tok = "g" if raw_tok == "ji" else raw_tok
        for src, dst in _PHONETIC_REPLACEMENTS:
            tok = tok.replace(src, dst)
        tok = re.sub(r"(.)\1+", r"\1", tok)
        out_tokens.append(tok)
    return " ".join(out_tokens)


def _best_token_match(token: str, pool: list[str]) -> float:
    """Return best single-token similarity (exact, prefix-weighted, or sequence ratio)."""
    if not pool:
        return 0.0
    best = 0.0
    for cand in pool:
        if token == cand:
            return 1.0
        min_len = min(len(token), len(cand))
        if min_len >= 3 and (cand.startswith(token) or token.startswith(cand)):
            score = 0.75 + 0.25 * (min_len / max(len(token), len(cand)))
        else:
            score = SequenceMatcher(None, token, cand).ratio()
        if score > best:
            best = score
    return best


def _token_similarity(q_tokens: list[str], c_tokens: list[str]) -> float:
    """Compute asymmetric bidirectional token coverage similarity."""
    if not q_tokens or not c_tokens:
        return 0.0
    q_cov = sum(_best_token_match(qt, c_tokens) for qt in q_tokens) / len(q_tokens)
    c_cov = sum(_best_token_match(ct, q_tokens) for ct in c_tokens) / len(c_tokens)
    return 0.6 * q_cov + 0.4 * c_cov


def _score_query_against_surface(
    q_norm: str,
    q_phon: str,
    surface_raw: str,
    *,
    q_stripped_norm: str | None = None,
) -> float:
    """Score normalized query against one catalog surface string in [0.0, 1.0]."""
    s_norm = _normalize_text(surface_raw)
    if not s_norm:
        return 0.0
    if q_norm == s_norm:
        return 1.0
    if q_stripped_norm and q_stripped_norm == s_norm:
        return 0.98

    s_phon = _phonetic_key(s_norm)
    if q_phon == s_phon:
        return 0.95
    if q_stripped_norm and _phonetic_key(q_stripped_norm) == s_phon:
        return 0.94

    def _composite(query_n: str, query_p: str) -> float:
        seq_norm = SequenceMatcher(None, query_n, s_norm).ratio()
        tok_sim = _token_similarity(query_n.split(), s_norm.split())
        seq_phon = SequenceMatcher(None, query_p, s_phon).ratio()
        raw = 0.45 * seq_norm + 0.35 * tok_sim + 0.20 * seq_phon
        return min(0.94, round(raw, 4))

    score = _composite(q_norm, q_phon)
    if q_stripped_norm and q_stripped_norm != q_norm:
        score = max(score, _composite(q_stripped_norm, _phonetic_key(q_stripped_norm)))
    return score


def _resolve_unit_multiplier(sku_row: sqlite3.Row, normalized_unit: PackagingUnit) -> int:
    """Validate SKU unit compatibility and return conversion multiplier to base_unit."""
    base_unit = PackagingUnit(str(sku_row["base_unit"]))
    pack_qty = int(sku_row["pack_to_base_qty"])
    case_qty = int(sku_row["case_to_base_qty"])

    if base_unit == PackagingUnit.PACK:
        if normalized_unit == PackagingUnit.PACK:
            return pack_qty
        if normalized_unit == PackagingUnit.CASE:
            return case_qty
    elif base_unit == PackagingUnit.SACK:
        if normalized_unit == PackagingUnit.SACK:
            return 1
        if normalized_unit == PackagingUnit.CASE and case_qty > 1:
            return case_qty
    elif base_unit == PackagingUnit.CASE:
        if normalized_unit == PackagingUnit.CASE:
            return 1
    elif base_unit == PackagingUnit.KG:
        if normalized_unit == PackagingUnit.KG:
            return 1
        if normalized_unit == PackagingUnit.CASE and case_qty > 1:
            return case_qty

    raise DomainValidationError(
        f"Unit '{normalized_unit.value}' is incompatible with SKU "
        f"'{sku_row['canonical_name']}' (base_unit={base_unit.value}).",
        details={
            "sku_id": sku_row["sku_id"],
            "base_unit": base_unit.value,
            "requested_unit": normalized_unit.value,
        },
    )


def _compute_line_item(
    sku_row: sqlite3.Row,
    *,
    qty: int,
    spoken_unit: str,
    normalized_unit: PackagingUnit,
    match_confidence: float,
) -> ResolvedLineItem:
    """Convert qty + unit to base_qty and calculate 2-decimal GST line totals."""
    if qty <= 0:
        raise DomainValidationError(
            "Line item quantity must be > 0.",
            details={"sku_id": sku_row["sku_id"], "qty": qty},
        )
    multiplier = _resolve_unit_multiplier(sku_row, normalized_unit)
    base_qty = qty * multiplier
    unit_price = float(sku_row["unit_price_inr"])
    gst_rate = float(sku_row["gst_rate_pct"])

    subtotal = round(base_qty * unit_price, 2)
    gst_amt = round(subtotal * (gst_rate / 100.0), 2)
    total = round(subtotal + gst_amt, 2)

    return ResolvedLineItem(
        sku_id=str(sku_row["sku_id"]),
        canonical_name=str(sku_row["canonical_name"]),
        spoken_unit=spoken_unit,
        normalized_unit=normalized_unit,
        qty=qty,
        base_qty=base_qty,
        unit_price_inr=unit_price,
        gst_rate_pct=gst_rate,
        line_subtotal_inr=subtotal,
        line_gst_inr=gst_amt,
        line_total_inr=total,
        match_confidence=match_confidence,
    )


def _select_unambiguous_candidate(
    ranked: list[EntityCandidate],
    *,
    field: Literal["party", "sku"],
    raw_query: str,
    settings: Settings,
) -> tuple[EntityCandidate | None, AmbiguityIssue | None]:
    """Apply unique exact-match bypass, confidence threshold, and tie-margin ambiguity gate."""
    if not ranked:
        return None, AmbiguityIssue(
            field=field,
            spoken_query=raw_query,
            reason="LOW_CONFIDENCE",
            candidates=(),
        )

    top = ranked[0]
    if top.confidence == 1.0 and (len(ranked) == 1 or ranked[1].confidence < 1.0):
        return top, None

    if top.confidence < settings.entity_confidence_min:
        return None, AmbiguityIssue(
            field=field,
            spoken_query=raw_query,
            reason="LOW_CONFIDENCE",
            candidates=tuple(ranked[:3]),
        )

    if len(ranked) >= 2:
        margin = round(top.confidence - ranked[1].confidence, 4)
        if margin < settings.ambiguity_margin_min:
            floor = max(0.0, settings.entity_confidence_min - 0.10)
            near = [c for c in ranked[:3] if c.confidence >= floor]
            if len(near) < 2:
                near = ranked[:2]
            return None, AmbiguityIssue(
                field=field,
                spoken_query=raw_query,
                reason="AMBIGUOUS_TIE_MARGIN",
                candidates=tuple(near),
            )

    return top, None


class DraftResolutionResult(DomainModel):
    """Aggregated outcome of resolving a draft's party and all spoken line items."""

    party: ResolvedParty | None = None
    items: tuple[ResolvedLineItem, ...] = ()
    ambiguities: tuple[AmbiguityIssue, ...] = ()
    total_inr: float = Field(default=0.0, ge=0.0)

    @property
    def has_ambiguities(self) -> bool:
        """Return True if any party or SKU requires operator disambiguation."""
        return bool(self.ambiguities)


class CatalogResolver:
    """Read-only Hinglish phonetic/fuzzy entity and packaging unit resolver (I-06)."""

    def __init__(self, db: DatabaseManager, settings: Settings | None = None) -> None:
        self._db = db
        self._settings = settings or get_settings()

    def _conn_ctx(self, conn: sqlite3.Connection | None):
        if conn is not None:
            return nullcontext(conn)
        return self._db.read_only_connection()

    def resolve_party(
        self,
        party_query: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> tuple[ResolvedParty | None, AmbiguityIssue | None]:
        """Resolve a spoken party query against seeded buyer accounts or return AmbiguityIssue."""
        q_norm = _normalize_text(party_query)
        if not q_norm:
            raise DomainValidationError("party_query must not be empty.")
        q_stripped = _strip_party_fillers(q_norm)
        q_phon = _phonetic_key(q_norm)

        with self._conn_ctx(conn) as ro_conn:
            rows = ro_conn.execute("SELECT * FROM parties ORDER BY party_id").fetchall()

        row_map: dict[str, sqlite3.Row] = {}
        candidates: list[EntityCandidate] = []
        for row in rows:
            pid = str(row["party_id"])
            row_map[pid] = row
            aliases = json.loads(str(row["aliases_json"]))
            surfaces = [pid, str(row["canonical_name"]), *[str(a) for a in aliases]]
            best_score = -1.0
            best_surface = str(row["canonical_name"])
            for surf in surfaces:
                score = _score_query_against_surface(
                    q_norm,
                    q_phon,
                    surf,
                    q_stripped_norm=q_stripped,
                )
                if score > best_score:
                    best_score = score
                    best_surface = surf
            candidates.append(
                EntityCandidate(
                    entity_id=pid,
                    canonical_name=str(row["canonical_name"]),
                    matched_alias=best_surface,
                    confidence=best_score,
                )
            )

        ranked = sorted(candidates, key=lambda c: (-c.confidence, c.entity_id))
        winner, issue = _select_unambiguous_candidate(
            ranked,
            field="party",
            raw_query=party_query,
            settings=self._settings,
        )
        if winner is None:
            return None, issue

        win_row = row_map[winner.entity_id]
        return (
            ResolvedParty(
                party_id=str(win_row["party_id"]),
                canonical_name=str(win_row["canonical_name"]),
                credit_limit_inr=float(win_row["credit_limit_inr"]),
                current_balance_inr=float(win_row["current_balance_inr"]),
                tier=PartyTier(str(win_row["tier"])),
                match_confidence=winner.confidence,
            ),
            None,
        )

    def resolve_party_by_id(
        self,
        party_id: str,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> ResolvedParty:
        """Fetch an exact party record by primary key or raise EntityNotFoundError."""
        clean_id = party_id.strip()
        if not clean_id:
            raise DomainValidationError("party_id must not be empty.")
        with self._conn_ctx(conn) as ro_conn:
            row = ro_conn.execute(
                "SELECT * FROM parties WHERE party_id = ?",
                (clean_id,),
            ).fetchone()
        if row is None:
            raise EntityNotFoundError(
                f"Party not found: '{clean_id}'.",
                details={"party_id": clean_id},
            )
        return ResolvedParty(
            party_id=str(row["party_id"]),
            canonical_name=str(row["canonical_name"]),
            credit_limit_inr=float(row["credit_limit_inr"]),
            current_balance_inr=float(row["current_balance_inr"]),
            tier=PartyTier(str(row["tier"])),
            match_confidence=1.0,
        )

    def _resolve_sku_row(
        self,
        sku_query: str,
        *,
        conn: sqlite3.Connection,
    ) -> tuple[sqlite3.Row | None, float, AmbiguityIssue | None]:
        """Resolve a spoken SKU query against inventory_skus rows."""
        q_norm = _normalize_text(sku_query)
        if not q_norm:
            raise DomainValidationError("sku_query must not be empty.")
        q_phon = _phonetic_key(q_norm)

        rows = conn.execute("SELECT * FROM inventory_skus ORDER BY sku_id").fetchall()
        row_map: dict[str, sqlite3.Row] = {}
        candidates: list[EntityCandidate] = []
        for row in rows:
            sid = str(row["sku_id"])
            row_map[sid] = row
            aliases = json.loads(str(row["aliases_json"]))
            surfaces = [sid, str(row["canonical_name"]), *[str(a) for a in aliases]]
            best_score = -1.0
            best_surface = str(row["canonical_name"])
            for surf in surfaces:
                score = _score_query_against_surface(q_norm, q_phon, surf)
                if score > best_score:
                    best_score = score
                    best_surface = surf
            candidates.append(
                EntityCandidate(
                    entity_id=sid,
                    canonical_name=str(row["canonical_name"]),
                    matched_alias=best_surface,
                    confidence=best_score,
                )
            )

        ranked = sorted(candidates, key=lambda c: (-c.confidence, c.entity_id))
        winner, issue = _select_unambiguous_candidate(
            ranked,
            field="sku",
            raw_query=sku_query,
            settings=self._settings,
        )
        if winner is None:
            return None, 0.0, issue
        return row_map[winner.entity_id], winner.confidence, None

    def resolve_item(
        self,
        item: SpokenItemInput,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> tuple[ResolvedLineItem | None, AmbiguityIssue | None]:
        """Resolve one spoken line item (SKU + Indian unit + GST total)."""
        normalized_unit = normalize_packaging_unit(item.unit_spoken)
        with self._conn_ctx(conn) as ro_conn:
            sku_row, confidence, issue = self._resolve_sku_row(item.sku_query, conn=ro_conn)
        if sku_row is None:
            return None, issue
        resolved = _compute_line_item(
            sku_row,
            qty=item.qty,
            spoken_unit=item.unit_spoken,
            normalized_unit=normalized_unit,
            match_confidence=confidence,
        )
        return resolved, None

    def build_item_from_sku_id(
        self,
        sku_id: str,
        qty: int,
        normalized_unit: PackagingUnit,
        *,
        spoken_unit: str | None = None,
        match_confidence: float = 1.0,
        conn: sqlite3.Connection | None = None,
    ) -> ResolvedLineItem:
        """Build a ResolvedLineItem directly from a canonical sku_id and PackagingUnit."""
        clean_id = sku_id.strip()
        if not clean_id:
            raise DomainValidationError("sku_id must not be empty.")
        with self._conn_ctx(conn) as ro_conn:
            row = ro_conn.execute(
                "SELECT * FROM inventory_skus WHERE sku_id = ?",
                (clean_id,),
            ).fetchone()
        if row is None:
            raise EntityNotFoundError(
                f"SKU not found: '{clean_id}'.",
                details={"sku_id": clean_id},
            )
        return _compute_line_item(
            row,
            qty=qty,
            spoken_unit=spoken_unit or normalized_unit.value.lower(),
            normalized_unit=normalized_unit,
            match_confidence=match_confidence,
        )

    def resolve_draft(
        self,
        party_query: str,
        items: Sequence[SpokenItemInput],
    ) -> DraftResolutionResult:
        """Resolve party and items over one read-only DB connection and coalesce duplicates."""
        if not items:
            raise DomainValidationError("Draft must include at least one line item.")

        with self._db.read_only_connection() as ro_conn:
            party, party_issue = self.resolve_party(party_query, conn=ro_conn)
            ambiguities: list[AmbiguityIssue] = []
            if party_issue is not None:
                ambiguities.append(party_issue)

            sku_cache: dict[str, sqlite3.Row] = {
                str(r["sku_id"]): r
                for r in ro_conn.execute("SELECT * FROM inventory_skus").fetchall()
            }

            grouped: dict[tuple[str, PackagingUnit], dict[str, object]] = {}
            for spoken_item in items:
                resolved_item, item_issue = self.resolve_item(spoken_item, conn=ro_conn)
                if item_issue is not None:
                    ambiguities.append(item_issue)
                    continue
                assert resolved_item is not None
                key = (resolved_item.sku_id, resolved_item.normalized_unit)
                if key not in grouped:
                    grouped[key] = {
                        "qty": resolved_item.qty,
                        "spoken_unit": resolved_item.spoken_unit,
                        "confidence": resolved_item.match_confidence,
                    }
                else:
                    entry = grouped[key]
                    entry["qty"] = int(entry["qty"]) + resolved_item.qty
                    entry["confidence"] = min(
                        float(entry["confidence"]),
                        resolved_item.match_confidence,
                    )

        coalesced_items: list[ResolvedLineItem] = []
        for (sku_id, norm_unit), entry in sorted(
            grouped.items(),
            key=lambda kv: (kv[0][0], kv[0][1].value),
        ):
            coalesced_items.append(
                _compute_line_item(
                    sku_cache[sku_id],
                    qty=int(entry["qty"]),
                    spoken_unit=str(entry["spoken_unit"]),
                    normalized_unit=norm_unit,
                    match_confidence=float(entry["confidence"]),
                )
            )

        total_inr = round(sum(line.line_total_inr for line in coalesced_items), 2)
        return DraftResolutionResult(
            party=party,
            items=tuple(coalesced_items),
            ambiguities=tuple(ambiguities),
            total_inr=total_inr,
        )
