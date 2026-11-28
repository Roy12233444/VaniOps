"""Canonical domain contracts, enums, state machine, and cryptographic helpers for VaniOps."""

import hashlib
import json
from collections.abc import Sequence
from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------------------
# 1. SQLite-Aligned Domain Enums (StrEnum — 1:1 Parity with database.py)
# ---------------------------------------------------------------------------


class WorkflowState(StrEnum):
    """Authoritative lifecycle states for a voice-driven dispatch workflow."""

    DRAFT = "DRAFT"
    VALIDATING = "VALIDATING"
    DISAMBIGUATION_REQUIRED = "DISAMBIGUATION_REQUIRED"
    AWAITING_HITL_APPROVAL = "AWAITING_HITL_APPROVAL"
    AWAITING_VOICE_CONFIRM = "AWAITING_VOICE_CONFIRM"
    COMMITTED = "COMMITTED"
    REVERSED = "REVERSED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class PackagingUnit(StrEnum):
    """Canonical Indian distribution packaging units."""

    PACK = "PACK"
    CASE = "CASE"
    SACK = "SACK"
    KG = "KG"


class PaymentMode(StrEnum):
    """Supported settlement modes for B2B dispatch workflows."""

    CREDIT = "CREDIT"
    UPI = "UPI"
    CASH = "CASH"
    SPLIT = "SPLIT"


class SourceModality(StrEnum):
    """Origin modality of a workflow draft mutation."""

    VOICE = "voice"
    VISION_PARCHI = "vision_parchi"
    API = "api"


class PolicyStatus(StrEnum):
    """Deterministic business policy evaluation status."""

    UNVALIDATED = "UNVALIDATED"
    CLEAR = "CLEAR"
    EXCEPTION = "EXCEPTION"
    AMBIGUOUS = "AMBIGUOUS"


class HitlStatus(StrEnum):
    """Lifecycle states for cryptographically bound supervisor HITL approvals."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    SUPERSEDED = "SUPERSEDED"


class RiskSeverity(StrEnum):
    """Read-only RiskSentinel severity tier."""

    LOW = "LOW"
    ELEVATED = "ELEVATED"
    HIGH = "HIGH"


class LedgerEntryType(StrEnum):
    """Strictly append-only double-entry ledger transaction types."""

    DEBIT_DISPATCH = "DEBIT_DISPATCH"
    REVERSAL = "REVERSAL"
    PAYMENT = "PAYMENT"


class DispatchTicketStatus(StrEnum):
    """Warehouse vehicle dispatch ticket statuses."""

    QUEUED = "QUEUED"
    CANCELLED = "CANCELLED"
    DISPATCHED = "DISPATCHED"


class ReorderPoStatus(StrEnum):
    """Lifecycle states for post-commit auto-generated vendor purchase orders."""

    AWAITING_HITL_APPROVAL = "AWAITING_HITL_APPROVAL"
    APPROVED = "APPROVED"
    VOIDED_BY_REVERSAL = "VOIDED_BY_REVERSAL"
    REJECTED = "REJECTED"


class ReceiptLanguage(StrEnum):
    """Supported localized output languages for customer & shift summaries."""

    HI = "hi"
    HINGLISH = "hinglish"
    EN = "en"


class PartyTier(StrEnum):
    """Distributor buyer account tier."""

    STANDARD = "STANDARD"
    GOLD = "GOLD"
    PRIORITY = "PRIORITY"


class ResolutionType(StrEnum):
    """Operator-selected resolution types for policy exceptions or ambiguities."""

    SPLIT_PAYMENT = "SPLIT_PAYMENT"
    CAP_TO_CREDIT = "CAP_TO_CREDIT"
    SWAP_SKU = "SWAP_SKU"
    SWITCH_CASH = "SWITCH_CASH"
    DISAMBIGUATE = "DISAMBIGUATE"


class RecoveryPlanCode(StrEnum):
    """Structured Agent 1 counter-offer plan identifiers."""

    PLAN_A_SPLIT_PAYMENT = "PLAN_A_SPLIT_PAYMENT"
    PLAN_B_CAP_TO_CREDIT = "PLAN_B_CAP_TO_CREDIT"
    PLAN_C_SWAP_SKU = "PLAN_C_SWAP_SKU"
    PLAN_D_HITL_OVERRIDE = "PLAN_D_HITL_OVERRIDE"


class CommunicationChannel(StrEnum):
    """Target channel for localized post-commit dispatch summaries."""

    WHATSAPP = "whatsapp"
    SMS = "sms"
    SHIFT_DIGEST = "shift_digest"


# ---------------------------------------------------------------------------
# 2. Typed Domain Exception Hierarchy
# ---------------------------------------------------------------------------


class VaniOpsDomainError(Exception):
    """Base error carrying deterministic error_code, HTTP status, and structured details."""

    error_code: str = "VANIOPS_DOMAIN_ERROR"
    http_status: int = 400

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        error_code: str | None = None,
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if error_code is not None:
            self.error_code = error_code
        if http_status is not None:
            self.http_status = http_status
        self.details: dict[str, Any] = dict(details) if details else {}

    def to_dict(self) -> dict[str, Any]:
        """Serialize domain exception into a transport-safe error envelope."""
        return {
            "error_code": self.error_code,
            "http_status": self.http_status,
            "message": self.message,
            "details": self.details,
        }


class InvalidStateTransitionError(VaniOpsDomainError):
    """Raised when an operation violates the authoritative workflow state graph (I-06)."""

    error_code = "INVALID_STATE_TRANSITION"
    http_status = 409


class StaleApprovalError(VaniOpsDomainError):
    """Raised when an HITL approval fails payload_hash or state_version binding (F-09)."""

    error_code = "STALE_APPROVAL_REJECTED"
    http_status = 409


class ApprovalExpiredError(VaniOpsDomainError):
    """Raised when an HITL approval exceeds its bounded TTL (I-09)."""

    error_code = "APPROVAL_EXPIRED"
    http_status = 410


class UnauthorizedCommitError(VaniOpsDomainError):
    """Raised when commit preconditions (read-back, hash, or HITL) are unmet (I-07/I-08)."""

    error_code = "UNAUTHORIZED_COMMIT"
    http_status = 403


class EntityNotFoundError(VaniOpsDomainError):
    """Raised when a referenced workflow, party, SKU, or approval does not exist."""

    error_code = "ENTITY_NOT_FOUND"
    http_status = 404


class DomainValidationError(VaniOpsDomainError):
    """Raised when input arguments or domain invariants fail validation."""

    error_code = "DOMAIN_VALIDATION_ERROR"
    http_status = 422


# ---------------------------------------------------------------------------
# 3. Authoritative Workflow State-Transition Graph (I-06)
# ---------------------------------------------------------------------------

TERMINAL_WORKFLOW_STATES: frozenset[WorkflowState] = frozenset(
    {
        WorkflowState.REVERSED,
        WorkflowState.REJECTED,
        WorkflowState.EXPIRED,
    }
)

ALLOWED_STATE_TRANSITIONS: dict[WorkflowState, frozenset[WorkflowState]] = {
    WorkflowState.DRAFT: frozenset(
        {
            WorkflowState.DRAFT,
            WorkflowState.VALIDATING,
            WorkflowState.REJECTED,
        }
    ),
    WorkflowState.VALIDATING: frozenset(
        {
            WorkflowState.DISAMBIGUATION_REQUIRED,
            WorkflowState.AWAITING_HITL_APPROVAL,
            WorkflowState.AWAITING_VOICE_CONFIRM,
            WorkflowState.REJECTED,
        }
    ),
    WorkflowState.DISAMBIGUATION_REQUIRED: frozenset(
        {
            WorkflowState.DRAFT,
            WorkflowState.VALIDATING,
            WorkflowState.REJECTED,
        }
    ),
    # AWAITING_HITL_APPROVAL cannot jump directly to COMMITTED; spoken read-back is mandatory.
    WorkflowState.AWAITING_HITL_APPROVAL: frozenset(
        {
            WorkflowState.AWAITING_VOICE_CONFIRM,
            WorkflowState.DRAFT,
            WorkflowState.REJECTED,
            WorkflowState.EXPIRED,
        }
    ),
    WorkflowState.AWAITING_VOICE_CONFIRM: frozenset(
        {
            WorkflowState.COMMITTED,
            WorkflowState.DRAFT,
            WorkflowState.REJECTED,
        }
    ),
    WorkflowState.COMMITTED: frozenset({WorkflowState.REVERSED}),
    WorkflowState.REVERSED: frozenset(),
    WorkflowState.REJECTED: frozenset(),
    WorkflowState.EXPIRED: frozenset(),
}


def assert_valid_transition(current: WorkflowState, target: WorkflowState) -> None:
    """Enforce authoritative workflow state-transition rules before any DB mutation (I-06)."""
    allowed = ALLOWED_STATE_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidStateTransitionError(
            f"Illegal workflow transition: {current.value} -> {target.value}",
            details={
                "current_state": current.value,
                "target_state": target.value,
                "allowed_targets": sorted(state.value for state in allowed),
            },
        )


# ---------------------------------------------------------------------------
# 4. Immutable Pydantic v2 Contracts (F-07 Prevention)
# ---------------------------------------------------------------------------


class DomainModel(BaseModel):
    """Frozen, strict-extra base contract preventing unvalidated runtime mutation (F-07)."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        str_strip_whitespace=True,
    )


class SpokenItemInput(DomainModel):
    """Raw line-item intent extracted from voice or single-frame parchi input."""

    sku_query: str = Field(min_length=1)
    qty: int = Field(gt=0)
    unit_spoken: str = Field(min_length=1)


class UpsertDraftCommand(DomainModel):
    """Canonical command to create or mutate a workflow draft (bumping state_version)."""

    session_id: str = Field(min_length=1)
    actor_id: str = Field(min_length=1)
    workflow_id: str | None = None
    party_query: str = Field(min_length=1)
    items: tuple[SpokenItemInput, ...] = Field(min_length=1)
    payment_mode: PaymentMode = PaymentMode.CREDIT
    split_credit_inr: float = Field(default=0.0, ge=0.0)
    split_upi_inr: float = Field(default=0.0, ge=0.0)
    van_id: str | None = None
    source_modality: SourceModality = SourceModality.VOICE


class ResolutionItemAdjustment(DomainModel):
    """Explicit SKU/quantity/unit patch applied during exception recovery or disambiguation."""

    sku_id: str = Field(min_length=1)
    qty: int = Field(gt=0)
    normalized_unit: PackagingUnit


class ApplyResolutionCommand(DomainModel):
    """Command applying an operator-chosen exception recovery plan or disambiguation."""

    workflow_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    actor_id: str = Field(min_length=1)
    resolution_type: ResolutionType
    party_id: str | None = None
    adjusted_items: tuple[ResolutionItemAdjustment, ...] = ()
    split_credit_inr: float = Field(default=0.0, ge=0.0)
    split_upi_inr: float = Field(default=0.0, ge=0.0)

    @model_validator(mode="after")
    def _validate_resolution_requirements(self) -> Self:
        if self.resolution_type == ResolutionType.DISAMBIGUATE:
            if not self.party_id and not self.adjusted_items:
                raise ValueError(
                    "DISAMBIGUATE resolution requires party_id or non-empty adjusted_items."
                )
        if self.resolution_type == ResolutionType.SPLIT_PAYMENT and self.split_upi_inr <= 0.0:
            raise ValueError("SPLIT_PAYMENT resolution requires split_upi_inr > 0.")
        return self


class SupervisorDecisionCommand(DomainModel):
    """Authenticated supervisor HITL decision bound to exact hash and version (I-08/F-09)."""

    approval_id: str = Field(min_length=1)
    supervisor_id: str = Field(min_length=1)
    approved: bool
    expected_payload_hash: str = Field(min_length=64, max_length=64)
    expected_state_version: int = Field(ge=1)
    decision_note: str | None = None


class CommitOrderCommand(DomainModel):
    """Hard-gated command to atomically commit an order after spoken read-back."""

    workflow_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    actor_id: str = Field(min_length=1)
    expected_payload_hash: str = Field(min_length=64, max_length=64)
    user_confirmed_readback: bool


class ReverseOrderCommand(DomainModel):
    """Command to execute an append-only compensating reversal (Voice Undo)."""

    session_id: str = Field(min_length=1)
    actor_id: str = Field(min_length=1)
    workflow_id: str | None = None
    reason: str = Field(min_length=1)


class EntityCandidate(DomainModel):
    """Ranked fuzzy/phonetic candidate returned by the deterministic resolver."""

    entity_id: str
    canonical_name: str
    matched_alias: str
    confidence: float = Field(ge=0.0, le=1.0)


class AmbiguityIssue(DomainModel):
    """Structured low-confidence or tie-margin disambiguation prompt payload."""

    field: Literal["party", "sku"]
    spoken_query: str
    reason: str
    candidates: tuple[EntityCandidate, ...] = ()


class ResolvedParty(DomainModel):
    """Resolved buyer account snapshot used by policy and workflow engines."""

    party_id: str
    canonical_name: str
    credit_limit_inr: float = Field(ge=0.0)
    current_balance_inr: float = Field(ge=0.0)
    tier: PartyTier
    match_confidence: float = Field(ge=0.0, le=1.0)


class ResolvedLineItem(DomainModel):
    """Deterministic line item with normalized packaging unit and GST breakdown."""

    sku_id: str
    canonical_name: str
    spoken_unit: str
    normalized_unit: PackagingUnit
    qty: int = Field(gt=0)
    base_qty: int = Field(gt=0)
    unit_price_inr: float = Field(ge=0.0)
    gst_rate_pct: float = Field(ge=0.0, le=28.0)
    line_subtotal_inr: float = Field(ge=0.0)
    line_gst_inr: float = Field(ge=0.0)
    line_total_inr: float = Field(ge=0.0)
    match_confidence: float = Field(ge=0.0, le=1.0)


class PolicyCheckResult(DomainModel):
    """Outcome of a single deterministic business-policy rule check."""

    check_code: Literal[
        "STOCK_AVAILABILITY",
        "DUPLICATE_WINDOW",
        "CREDIT_LIMIT",
        "HIGH_VALUE_CEILING",
    ]
    passed: bool
    reason_code: str | None = None
    message: str
    breach_amount_inr: float = Field(default=0.0, ge=0.0)


class RecoveryPlanOption(DomainModel):
    """Executable Hinglish/English counter-offer generated by Agent 1 on policy breach."""

    plan_code: RecoveryPlanCode
    resolution_type: ResolutionType | None = None
    label_hinglish: str
    label_en: str
    split_credit_inr: float = Field(default=0.0, ge=0.0)
    split_upi_inr: float = Field(default=0.0, ge=0.0)
    adjusted_items: tuple[ResolutionItemAdjustment, ...] = ()


class PolicyEvaluationSummary(DomainModel):
    """Aggregated deterministic policy evaluation plus recovery options."""

    policy_status: PolicyStatus
    requires_hitl: bool
    primary_reason_code: str | None = None
    max_breach_amount_inr: float = Field(default=0.0, ge=0.0)
    checks: tuple[PolicyCheckResult, ...]
    recovery_plans: tuple[RecoveryPlanOption, ...] = ()


class RiskBriefSnapshot(DomainModel):
    """Read-only anomaly brief attached to HITL cards by Agent 2 (RiskSentinel)."""

    brief_id: str
    workflow_id: str
    state_version: int = Field(ge=1)
    volume_spike_ratio: float = Field(ge=0.0)
    overdue_days_max: int = Field(ge=0)
    fefo_alert: bool
    severity: RiskSeverity
    summary_hinglish: str
    summary_en: str
    created_at: str


class HitlApprovalSnapshot(DomainModel):
    """Projection of a cryptographically bound supervisor approval gate."""

    approval_id: str
    workflow_id: str
    state_version: int = Field(ge=1)
    payload_hash: str
    reason_code: str
    breach_amount_inr: float = Field(ge=0.0)
    status: HitlStatus
    supervisor_id: str | None = None
    decision_note: str | None = None
    created_at: str
    expires_at: str
    decided_at: str | None = None


class WorkflowSnapshot(DomainModel):
    """Complete read-only projection of a dispatch workflow and attached sub-records."""

    workflow_id: str
    session_id: str
    actor_id: str
    state: WorkflowState
    state_version: int = Field(ge=1)
    party_id: str | None = None
    party_name: str | None = None
    payment_mode: PaymentMode
    split_credit_inr: float = Field(ge=0.0)
    split_upi_inr: float = Field(ge=0.0)
    van_id: str | None = None
    source_modality: SourceModality
    payload_canonical_json: str
    payload_hash: str
    policy_status: PolicyStatus
    total_inr: float = Field(ge=0.0)
    items: tuple[ResolvedLineItem, ...] = ()
    ambiguities: tuple[AmbiguityIssue, ...] = ()
    checks: tuple[PolicyCheckResult, ...] = ()
    recovery_plans: tuple[RecoveryPlanOption, ...] = ()
    active_hitl: HitlApprovalSnapshot | None = None
    latest_risk_brief: RiskBriefSnapshot | None = None
    memory_hit: bool = False
    created_at: str
    updated_at: str


class CommitResult(DomainModel):
    """Result returned upon idempotent atomic dispatch commit."""

    workflow_id: str
    state: Literal[WorkflowState.COMMITTED] = WorkflowState.COMMITTED
    state_version: int = Field(ge=1)
    ledger_tx_id: str
    ticket_no: str
    idempotency_key: str
    committed_total_inr: float = Field(ge=0.0)
    triggered_po_ids: tuple[str, ...] = ()


class ReversalResult(DomainModel):
    """Result returned upon append-only compensating reversal (Voice Undo)."""

    workflow_id: str
    state: Literal[WorkflowState.REVERSED] = WorkflowState.REVERSED
    reversal_tx_id: str
    original_tx_id: str
    restored_skus: tuple[str, ...] = ()
    voided_po_ids: tuple[str, ...] = ()


class ReorderPoSnapshot(DomainModel):
    """Projection of an Agent 3 post-commit auto-drafted vendor purchase order."""

    po_id: str
    trigger_workflow_id: str
    sku_id: str
    vendor_name: str
    suggested_qty: int = Field(gt=0)
    estimated_cost_inr: float = Field(ge=0.0)
    status: ReorderPoStatus
    created_at: str
    updated_at: str


class PartyMemorySnapshot(DomainModel):
    """Read projection of commit-promoted operational memory (I-03/I-04)."""

    party_id: str
    memory_hit: bool
    preferred_van_id: str | None = None
    default_payment_mode: PaymentMode | None = None
    receipt_language: ReceiptLanguage = ReceiptLanguage.HINGLISH
    top_skus: tuple[str, ...] = ()
    source_tx_count: int = Field(default=0, ge=0)
    last_promoted_tx_id: str | None = None


class DispatchSummaryResult(DomainModel):
    """Localized dispatch receipt or shift digest rendered from committed ledger state."""

    workflow_id: str
    channel: CommunicationChannel
    language: ReceiptLanguage
    formatted_message: str


# ---------------------------------------------------------------------------
# 5. Deterministic Cryptographic Hashing & Idempotency Helpers (F-09, I-12)
# ---------------------------------------------------------------------------


def canonicalize_and_hash_payload(
    *,
    party_id: str | None,
    items: Sequence[ResolvedLineItem],
    payment_mode: PaymentMode,
    split_credit_inr: float = 0.0,
    split_upi_inr: float = 0.0,
    van_id: str | None = None,
    state_version: int = 1,
) -> tuple[str, str]:
    """Build deterministic compact JSON and SHA-256 payload_hash bound to state_version."""
    if state_version < 1:
        raise DomainValidationError(
            "state_version must be >= 1 for payload hashing.",
            details={"state_version": state_version},
        )

    sorted_items = sorted(
        items,
        key=lambda item: (item.sku_id, item.normalized_unit.value, item.spoken_unit.lower()),
    )
    normalized_items = [
        {
            "base_qty": item.base_qty,
            "line_total_inr": round(float(item.line_total_inr), 2),
            "normalized_unit": item.normalized_unit.value,
            "qty": item.qty,
            "sku_id": item.sku_id,
        }
        for item in sorted_items
    ]
    payload_dict: dict[str, Any] = {
        "items": normalized_items,
        "party_id": party_id,
        "payment_mode": payment_mode.value,
        "split_credit_inr": round(float(split_credit_inr), 2),
        "split_upi_inr": round(float(split_upi_inr), 2),
        "van_id": van_id.strip() if van_id else None,
    }
    canonical_json = json.dumps(
        payload_dict,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    payload_hash = hashlib.sha256(
        f"{canonical_json}:{state_version}".encode("utf-8")
    ).hexdigest()
    return canonical_json, payload_hash


def compute_idempotency_key(workflow_id: str, state_version: int) -> str:
    """Compute deterministic SHA-256 idempotency key for atomic ledger commits (I-12)."""
    clean_wf = workflow_id.strip()
    if not clean_wf:
        raise DomainValidationError(
            "workflow_id must be non-empty for idempotency key derivation."
        )
    if state_version < 1:
        raise DomainValidationError(
            "state_version must be >= 1 for idempotency key derivation.",
            details={"workflow_id": clean_wf, "state_version": state_version},
        )
    return hashlib.sha256(f"{clean_wf}:{state_version}".encode("utf-8")).hexdigest()
