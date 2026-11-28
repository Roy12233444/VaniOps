"""Agent 1: Deterministic exception recovery and multi-option counter-offer solver."""

import math
import sqlite3
from collections.abc import Sequence
from contextlib import nullcontext
from datetime import datetime

from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import (
    DomainValidationError,
    EntityNotFoundError,
    PackagingUnit,
    PaymentMode,
    PolicyEvaluationSummary,
    PolicyStatus,
    RecoveryPlanCode,
    RecoveryPlanOption,
    ResolutionItemAdjustment,
    ResolutionType,
    ResolvedLineItem,
)
from app.domain.policy import PolicyEngine
from app.domain.resolver import CatalogResolver


def _check_failed(summary: PolicyEvaluationSummary, check_code: str) -> bool:
    return any(c.check_code == check_code and not c.passed for c in summary.checks)


def _check_passed(summary: PolicyEvaluationSummary, check_code: str) -> bool:
    return any(c.check_code == check_code and c.passed for c in summary.checks)


def _compatible_alt_unit(
    preferred: PackagingUnit,
    alt_row: sqlite3.Row,
) -> tuple[PackagingUnit, int]:
    """Select a compatible PackagingUnit and multiplier for an alternate SKU."""
    alt_base = PackagingUnit(str(alt_row["base_unit"]))
    pack_qty = int(alt_row["pack_to_base_qty"])
    case_qty = int(alt_row["case_to_base_qty"])

    if alt_base == PackagingUnit.PACK:
        if preferred == PackagingUnit.CASE:
            return PackagingUnit.CASE, case_qty
        return PackagingUnit.PACK, pack_qty
    if alt_base == PackagingUnit.SACK:
        if preferred == PackagingUnit.CASE and case_qty > 1:
            return PackagingUnit.CASE, case_qty
        return PackagingUnit.SACK, 1
    if alt_base == PackagingUnit.CASE:
        return PackagingUnit.CASE, 1
    if preferred == PackagingUnit.CASE and case_qty > 1:
        return PackagingUnit.CASE, case_qty
    return PackagingUnit.KG, 1


class RecoverySolver:
    """Read-only deterministic constraint solver for executable counter-offers (I-06)."""

    def __init__(
        self,
        db: DatabaseManager,
        *,
        policy_engine: PolicyEngine | None = None,
        resolver: CatalogResolver | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._db = db
        self._settings = settings or get_settings()
        self._policy = policy_engine or PolicyEngine(db, self._settings)
        self._resolver = resolver or CatalogResolver(db, self._settings)

    def _conn_ctx(self, conn: sqlite3.Connection | None):
        if conn is not None:
            return nullcontext(conn)
        return self._db.read_only_connection()

    def _solve_plan_c_stock_swap(
        self,
        conn: sqlite3.Connection,
        *,
        party_id: str,
        items: Sequence[ResolvedLineItem],
        current_workflow_id: str | None,
        reference_now: datetime | None,
    ) -> RecoveryPlanOption | None:
        """Compute alternate-SKU swap or stock-cap patch and self-verify STOCK_AVAILABILITY."""
        sku_rows = conn.execute("SELECT * FROM inventory_skus").fetchall()
        sku_map: dict[str, sqlite3.Row] = {str(r["sku_id"]): r for r in sku_rows}
        remaining_avail: dict[str, int] = {
            sid: max(0, int(r["stock_base_qty"]) - int(r["reserved_base_qty"]))
            for sid, r in sku_map.items()
        }

        raw_adjustments: list[ResolutionItemAdjustment] = []
        swapped_notes: list[str] = []

        for item in items:
            row = sku_map.get(item.sku_id)
            if row is None:
                return None
            multiplier = max(1, item.base_qty // item.qty)
            avail_base = remaining_avail.get(item.sku_id, 0)
            avail_whole_qty = min(item.qty, max(0, avail_base // multiplier))
            used_base = avail_whole_qty * multiplier
            remaining_avail[item.sku_id] = max(0, avail_base - used_base)
            deficit_base = item.base_qty - used_base

            if avail_whole_qty > 0:
                raw_adjustments.append(
                    ResolutionItemAdjustment(
                        sku_id=item.sku_id,
                        qty=avail_whole_qty,
                        normalized_unit=item.normalized_unit,
                    )
                )

            if deficit_base <= 0:
                continue

            alt_id = row["alternate_sku_id"]
            if alt_id and str(alt_id) in sku_map:
                alt_sid = str(alt_id)
                alt_row = sku_map[alt_sid]
                alt_unit, alt_mult = _compatible_alt_unit(item.normalized_unit, alt_row)
                primary_price = float(row["unit_price_inr"])
                alt_price = max(0.01, float(alt_row["unit_price_inr"]))
                equiv_alt_base = max(1, math.ceil(deficit_base * (primary_price / alt_price)))
                alt_qty = max(1, math.ceil(equiv_alt_base / alt_mult))
                needed_alt_base = alt_qty * alt_mult
                if needed_alt_base <= remaining_avail.get(alt_sid, 0):
                    remaining_avail[alt_sid] -= needed_alt_base
                    raw_adjustments.append(
                        ResolutionItemAdjustment(
                            sku_id=alt_sid,
                            qty=alt_qty,
                            normalized_unit=alt_unit,
                        )
                    )
                    swapped_notes.append(
                        f"{avail_whole_qty} {item.normalized_unit.value} {row['canonical_name']} "
                        f"+ {alt_qty} {alt_unit.value} {alt_row['canonical_name']}"
                    )
                    continue

            if avail_whole_qty == 0:
                return None
            swapped_notes.append(
                f"{avail_whole_qty} {item.normalized_unit.value} {row['canonical_name']} (capped)"
            )

        if not raw_adjustments:
            return None

        coalesced: dict[tuple[str, PackagingUnit], int] = {}
        for adj in raw_adjustments:
            key = (adj.sku_id, adj.normalized_unit)
            coalesced[key] = coalesced.get(key, 0) + adj.qty

        final_adjustments = tuple(
            ResolutionItemAdjustment(sku_id=sid, qty=q, normalized_unit=unit)
            for (sid, unit), q in sorted(coalesced.items(), key=lambda kv: (kv[0][0], kv[0][1]))
        )
        candidate_items = [
            self._resolver.build_item_from_sku_id(
                adj.sku_id,
                adj.qty,
                adj.normalized_unit,
                conn=conn,
            )
            for adj in final_adjustments
        ]
        recheck = self._policy.evaluate(
            party_id=party_id,
            items=candidate_items,
            payment_mode=PaymentMode.UPI,
            current_workflow_id=current_workflow_id,
            reference_now=reference_now,
            conn=conn,
        )
        if not _check_passed(recheck, "STOCK_AVAILABILITY"):
            return None

        desc = "; ".join(swapped_notes)
        return RecoveryPlanOption(
            plan_code=RecoveryPlanCode.PLAN_C_SWAP_SKU,
            resolution_type=ResolutionType.SWAP_SKU,
            label_hinglish=f"Plan C: Stock poora karne ke liye {desc} kar dein?",
            label_en=f"Plan C: Adjust/swap stock to {desc}.",
            adjusted_items=final_adjustments,
        )

    def _solve_plan_a_split_payment(
        self,
        conn: sqlite3.Connection,
        *,
        party_id: str,
        items: Sequence[ResolvedLineItem],
        headroom: float,
        total_inr: float,
        current_workflow_id: str | None,
        reference_now: datetime | None,
    ) -> RecoveryPlanOption | None:
        """Compute exact SPLIT_PAYMENT or SWITCH_CASH plan and self-verify CREDIT_LIMIT."""
        if 0.0 < headroom < total_inr:
            split_credit = headroom
            split_upi = round(total_inr - headroom, 2)
            recheck = self._policy.evaluate(
                party_id=party_id,
                items=items,
                payment_mode=PaymentMode.SPLIT,
                split_credit_inr=split_credit,
                split_upi_inr=split_upi,
                current_workflow_id=current_workflow_id,
                reference_now=reference_now,
                conn=conn,
            )
            if not _check_passed(recheck, "CREDIT_LIMIT"):
                return None
            return RecoveryPlanOption(
                plan_code=RecoveryPlanCode.PLAN_A_SPLIT_PAYMENT,
                resolution_type=ResolutionType.SPLIT_PAYMENT,
                label_hinglish=(
                    f"Plan A: ₹{split_credit:,.2f} credit pe aur baaki "
                    f"₹{split_upi:,.2f} UPI/Cash pe split kar dein?"
                ),
                label_en=(
                    f"Plan A: Split payment as ₹{split_credit:,.2f} on credit "
                    f"and ₹{split_upi:,.2f} via UPI/Cash."
                ),
                split_credit_inr=split_credit,
                split_upi_inr=split_upi,
            )

        if headroom == 0.0:
            recheck = self._policy.evaluate(
                party_id=party_id,
                items=items,
                payment_mode=PaymentMode.UPI,
                current_workflow_id=current_workflow_id,
                reference_now=reference_now,
                conn=conn,
            )
            if not _check_passed(recheck, "CREDIT_LIMIT"):
                return None
            return RecoveryPlanOption(
                plan_code=RecoveryPlanCode.PLAN_A_SPLIT_PAYMENT,
                resolution_type=ResolutionType.SWITCH_CASH,
                label_hinglish=(
                    f"Plan A: Credit limit poori bhar chuki hai — poora "
                    f"₹{total_inr:,.2f} UPI/Cash pe dispatch kar dein?"
                ),
                label_en=(
                    f"Plan A: Credit headroom is zero — switch full "
                    f"₹{total_inr:,.2f} order to UPI/Cash."
                ),
                split_credit_inr=0.0,
                split_upi_inr=total_inr,
            )

        return None

    def _solve_plan_b_cap_to_credit(
        self,
        conn: sqlite3.Connection,
        *,
        party_id: str,
        items: Sequence[ResolvedLineItem],
        headroom: float,
        current_workflow_id: str | None,
        reference_now: datetime | None,
    ) -> RecoveryPlanOption | None:
        """Trim whole integer quantities so credit total <= headroom and self-verify."""
        if headroom <= 0.0:
            return None

        working = list(items)
        order_desc = sorted(
            range(len(working)),
            key=lambda idx: (-working[idx].line_total_inr, working[idx].sku_id),
        )
        running_total = round(sum(x.line_total_inr for x in working), 2)

        for idx in order_desc:
            if running_total <= headroom:
                break
            cur = working[idx]
            other_sum = round(running_total - cur.line_total_inr, 2)
            budget = round(headroom - other_sum, 2)
            per_unit = cur.line_total_inr / cur.qty
            target_qty = (
                max(1, min(cur.qty, math.floor(round(budget / per_unit, 6))))
                if budget >= per_unit
                else 1
            )
            rebuilt = self._resolver.build_item_from_sku_id(
                cur.sku_id,
                target_qty,
                cur.normalized_unit,
                spoken_unit=cur.spoken_unit,
                match_confidence=cur.match_confidence,
                conn=conn,
            )
            while target_qty > 1 and round(other_sum + rebuilt.line_total_inr, 2) > headroom:
                target_qty -= 1
                rebuilt = self._resolver.build_item_from_sku_id(
                    cur.sku_id,
                    target_qty,
                    cur.normalized_unit,
                    spoken_unit=cur.spoken_unit,
                    match_confidence=cur.match_confidence,
                    conn=conn,
                )
            working[idx] = rebuilt
            running_total = round(sum(x.line_total_inr for x in working), 2)

        # If all-1s still exceed headroom, drop smallest items until within budget.
        while working and running_total > headroom:
            if len(working) == 1:
                return None
            smallest_idx = min(
                range(len(working)),
                key=lambda i: (working[i].line_total_inr, working[i].sku_id),
            )
            working.pop(smallest_idx)
            running_total = round(sum(x.line_total_inr for x in working), 2)

        if not working:
            return None

        recheck = self._policy.evaluate(
            party_id=party_id,
            items=working,
            payment_mode=PaymentMode.CREDIT,
            current_workflow_id=current_workflow_id,
            reference_now=reference_now,
            conn=conn,
        )
        if not _check_passed(recheck, "CREDIT_LIMIT"):
            return None

        adjustments = tuple(
            ResolutionItemAdjustment(
                sku_id=x.sku_id,
                qty=x.qty,
                normalized_unit=x.normalized_unit,
            )
            for x in sorted(working, key=lambda i: (i.sku_id, i.normalized_unit.value))
        )
        summary_parts = ", ".join(
            f"{x.qty} {x.normalized_unit.value} {x.canonical_name}" for x in working
        )
        return RecoveryPlanOption(
            plan_code=RecoveryPlanCode.PLAN_B_CAP_TO_CREDIT,
            resolution_type=ResolutionType.CAP_TO_CREDIT,
            label_hinglish=(
                f"Plan B: Order ko {summary_parts} (₹{running_total:,.2f}) pe cap kar dein "
                f"taaki credit limit mein fit ho jaye?"
            ),
            label_en=(
                f"Plan B: Cap quantities to {summary_parts} (₹{running_total:,.2f}) "
                f"to stay within credit limit."
            ),
            adjusted_items=adjustments,
        )

    def _build_plan_d_hitl_override(
        self,
        policy_summary: PolicyEvaluationSummary,
    ) -> RecoveryPlanOption:
        """Build Supervisor HITL escalation option (never called on stockouts)."""
        reason = policy_summary.primary_reason_code or "POLICY_EXCEPTION"
        breach = policy_summary.max_breach_amount_inr
        if breach > 0.0:
            msg_hi = (
                f"Plan D: {reason} (₹{breach:,.2f} overrun) ke liye supervisor ko "
                f"HITL override approval bhej dein?"
            )
            msg_en = (
                f"Plan D: Escalate {reason} (₹{breach:,.2f} overrun) for "
                f"Supervisor HITL approval."
            )
        else:
            msg_hi = f"Plan D: {reason} ke liye supervisor ko HITL approval bhej dein?"
            msg_en = f"Plan D: Escalate {reason} for Supervisor HITL approval."
        return RecoveryPlanOption(
            plan_code=RecoveryPlanCode.PLAN_D_HITL_OVERRIDE,
            resolution_type=None,
            label_hinglish=msg_hi,
            label_en=msg_en,
        )

    def propose_plans(
        self,
        *,
        party_id: str,
        items: Sequence[ResolvedLineItem],
        policy_summary: PolicyEvaluationSummary,
        current_workflow_id: str | None = None,
        reference_now: datetime | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> tuple[RecoveryPlanOption, ...]:
        """Compute verified executable counter-offer plans A/B/C/D over read-only DB."""
        clean_party_id = party_id.strip()
        if not clean_party_id:
            raise DomainValidationError("party_id must not be empty.")
        if not items:
            raise DomainValidationError("Recovery planning requires at least one line item.")
        if policy_summary.policy_status == PolicyStatus.CLEAR:
            return ()

        stock_failed = _check_failed(policy_summary, "STOCK_AVAILABILITY")
        credit_failed = _check_failed(policy_summary, "CREDIT_LIMIT")
        total_inr = round(sum(item.line_total_inr for item in items), 2)
        plans: list[RecoveryPlanOption] = []

        with self._conn_ctx(conn) as ro_conn:
            party_row = ro_conn.execute(
                "SELECT credit_limit_inr, current_balance_inr FROM parties WHERE party_id = ?",
                (clean_party_id,),
            ).fetchone()
            if party_row is None:
                raise EntityNotFoundError(
                    f"Party not found during recovery solving: '{clean_party_id}'.",
                    details={"party_id": clean_party_id},
                )
            raw_headroom = (
                float(party_row["credit_limit_inr"])
                - float(party_row["current_balance_inr"])
            )
            headroom = max(0.0, round(raw_headroom, 2))

            if stock_failed:
                plan_c = self._solve_plan_c_stock_swap(
                    ro_conn,
                    party_id=clean_party_id,
                    items=items,
                    current_workflow_id=current_workflow_id,
                    reference_now=reference_now,
                )
                if plan_c is not None:
                    plans.append(plan_c)

            if credit_failed and not stock_failed:
                plan_a = self._solve_plan_a_split_payment(
                    ro_conn,
                    party_id=clean_party_id,
                    items=items,
                    headroom=headroom,
                    total_inr=total_inr,
                    current_workflow_id=current_workflow_id,
                    reference_now=reference_now,
                )
                if plan_a is not None:
                    plans.append(plan_a)

                plan_b = self._solve_plan_b_cap_to_credit(
                    ro_conn,
                    party_id=clean_party_id,
                    items=items,
                    headroom=headroom,
                    current_workflow_id=current_workflow_id,
                    reference_now=reference_now,
                )
                if plan_b is not None:
                    plans.append(plan_b)

        # Physical-law guardrail: human HITL cannot approve non-existent warehouse stock.
        if not stock_failed and policy_summary.requires_hitl:
            plans.append(self._build_plan_d_hitl_override(policy_summary))

        return tuple(plans)

    def enrich_policy_summary(
        self,
        *,
        party_id: str,
        items: Sequence[ResolvedLineItem],
        policy_summary: PolicyEvaluationSummary,
        current_workflow_id: str | None = None,
        reference_now: datetime | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> PolicyEvaluationSummary:
        """Attach verified counter-offer plans onto a PolicyEvaluationSummary."""
        if policy_summary.policy_status == PolicyStatus.CLEAR:
            return policy_summary
        plans = self.propose_plans(
            party_id=party_id,
            items=items,
            policy_summary=policy_summary,
            current_workflow_id=current_workflow_id,
            reference_now=reference_now,
            conn=conn,
        )
        return policy_summary.model_copy(update={"recovery_plans": plans})
