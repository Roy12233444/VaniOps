"""Phase 2 FastAPI REST & WebSocket transport server for VaniOps (PS02)."""

from __future__ import annotations

import os
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

import uvicorn
from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from app.agents.adk_orchestrator import (
    LiveOrchestratorUnavailableError,
    VaniOpsLiveOrchestrator,
)
from app.agents.memory_promoter import MemoryPromoter
from app.agents.replenishment_agent import ReplenishmentAgent
from app.agents.telemetry import TelemetryTracker
from app.config import PROJECT_ROOT, Settings, get_settings
from app.db.database import DatabaseManager, get_db_manager
from app.db.seed import seed_database
from app.domain.models import (
    ApplyResolutionCommand,
    CommitOrderCommand,
    CommunicationChannel,
    DomainValidationError,
    PackagingUnit,
    PaymentMode,
    ReceiptLanguage,
    ResolutionItemAdjustment,
    ResolutionType,
    ReverseOrderCommand,
    SourceModality,
    SpokenItemInput,
    SupervisorDecisionCommand,
    UpsertDraftCommand,
    VaniOpsDomainError,
    WorkflowSnapshot,
    WorkflowState,
)
from app.domain.workflow_service import WorkflowService

_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

_INTENT_PATTERN = re.compile(
    r"^\s*(?P<party>.+?)\s+(?P<qty>\d+)\s*"
    r"(?P<unit>peti|petis|case|cases|dabba|dabbe|pack|packs|bora|bore|sack|sacks|kg|kilo|kilos)\s+"
    r"(?P<sku>.+?)\s*$",
    re.IGNORECASE,
)

_FILLER_SPLIT_PATTERN = re.compile(
    r"\b(?:ko|ke liye|for|send|bhejo|bhej do|order|dispatch)\b",
    re.I,
)


class SpokenItemPayload(BaseModel):
    """HTTP payload for a single spoken/typed line item."""

    model_config = ConfigDict(extra="forbid")

    sku_query: str = Field(min_length=1)
    qty: int = Field(gt=0)
    unit_spoken: str | None = None


class DraftWorkflowRequest(BaseModel):
    """HTTP request to create or update a dispatch workflow draft."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    actor_id: str = Field(default="dispatcher-1", min_length=1)
    workflow_id: str | None = None
    party_query: str = Field(min_length=1)
    items: list[SpokenItemPayload] = Field(min_length=1)
    payment_mode: PaymentMode = PaymentMode.CREDIT
    split_credit_inr: float = Field(default=0.0, ge=0.0)
    split_upi_inr: float = Field(default=0.0, ge=0.0)
    van_id: str | None = None
    source_modality: SourceModality = SourceModality.VOICE
    auto_validate: bool = True


class ValidateWorkflowRequest(BaseModel):
    """Optional actor metadata for workflow validation."""

    model_config = ConfigDict(extra="forbid")

    actor_id: str = Field(default="system", min_length=1)


class AdjustmentItemPayload(BaseModel):
    """Adjusted SKU line item supplied to deterministic recovery."""

    model_config = ConfigDict(extra="forbid")

    sku_id: str = Field(min_length=1)
    qty: int = Field(gt=0)
    normalized_unit: PackagingUnit


class ResolveWorkflowRequest(BaseModel):
    """HTTP request to apply a deterministic recovery or disambiguation choice."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    actor_id: str = Field(default="dispatcher-1", min_length=1)
    resolution_type: ResolutionType
    party_id: str | None = None
    adjusted_items: list[AdjustmentItemPayload] = Field(default_factory=list)
    split_credit_inr: float = Field(default=0.0, ge=0.0)
    split_upi_inr: float = Field(default=0.0, ge=0.0)


class HitlDecisionRequest(BaseModel):
    """HTTP request for supervisor approval or rejection of a HITL hold."""

    model_config = ConfigDict(extra="forbid")

    supervisor_id: str = Field(default="sup-1", min_length=1)
    approved: bool
    expected_payload_hash: str = Field(min_length=1)
    expected_state_version: int = Field(ge=1)
    decision_note: str | None = None


class CommitWorkflowRequest(BaseModel):
    """HTTP request to commit an approved dispatch order."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    actor_id: str = Field(default="dispatcher-1", min_length=1)
    expected_payload_hash: str = Field(min_length=1)
    user_confirmed_readback: bool


class ReverseWorkflowRequest(BaseModel):
    """HTTP request to execute a compensating double-entry reversal."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    actor_id: str = Field(default="dispatcher-1", min_length=1)
    reason: str = Field(default="Voice undo requested", min_length=1)


class TextIntentRequest(BaseModel):
    """Quick text-intent request from the Bucket 3 UI command bar."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    session_id: str = Field(default="TEXT-INTENT-SESSION", min_length=1)
    actor_id: str = Field(default="dispatcher-1", min_length=1)
    payment_mode: PaymentMode = PaymentMode.CREDIT
    van_id: str | None = None


class ParchiIntentRequest(BaseModel):
    """Base64 image payload for Snap-Parchi OCR dispatch intent."""

    model_config = ConfigDict(extra="forbid")

    image_base64: str = Field(min_length=1)
    mime_type: str = Field(default="image/jpeg", min_length=1)
    session_id: str = Field(default="VISION-SESSION", min_length=1)
    actor_id: str = Field(default="dispatcher-1", min_length=1)


class ChatRequest(BaseModel):
    """Copilot chat payload routed to Gemini Live/GenAI when enabled."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1)
    session_id: str = Field(default="CHAT-SESSION", min_length=1)
    workflow_id: str | None = None
    language: ReceiptLanguage = ReceiptLanguage.HINGLISH
    model: str = Field(default="gemini-2.5-flash", min_length=1)


class PoDecisionRequest(BaseModel):
    """HTTP request to approve (release) or reject (void) a vendor reorder PO."""

    model_config = ConfigDict(extra="forbid")

    supervisor_id: str = Field(default="sup-1", min_length=1)
    approved: bool
    decision_note: str | None = None


class ReopenHitlRequest(BaseModel):
    """Optional actor metadata when reopening an expired HITL window."""

    model_config = ConfigDict(extra="forbid")

    actor_id: str = Field(default="dispatcher-1", min_length=1)


class CommsAuditRequest(BaseModel):
    """HTTP request to generate and audit-log a localized comms dispatch."""

    model_config = ConfigDict(extra="forbid")

    actor_id: str = Field(default="dispatcher-1", min_length=1)
    session_id: str | None = None
    language: ReceiptLanguage = ReceiptLanguage.HINGLISH
    channel: CommunicationChannel = CommunicationChannel.WHATSAPP


def _elapsed_ms(start_perf: float) -> float:
    return round((time.perf_counter() - start_perf) * 1000.0, 2)


def _record_step_telemetry(
    tracker: TelemetryTracker,
    *,
    session_id: str,
    workflow_id: str | None,
    text_tokens: int,
    start_perf: float,
) -> None:
    tracker.record_usage(
        session_id=session_id,
        workflow_id=workflow_id,
        text_tokens=max(1, text_tokens),
        tool_latency_ms=_elapsed_ms(start_perf),
    )


def _parse_text_intent(raw_text: str) -> tuple[str, list[SpokenItemInput], PaymentMode | None]:
    cleaned = raw_text.strip()
    inferred_mode: PaymentMode | None = None
    lowered = cleaned.lower()
    if re.search(r"\bupi\b", lowered):
        inferred_mode = PaymentMode.UPI
        cleaned = re.sub(r"\bupi\b", "", cleaned, flags=re.IGNORECASE).strip()
    elif re.search(r"\bcash\b|\bnagad\b", lowered):
        inferred_mode = PaymentMode.CASH
        cleaned = re.sub(r"\b(?:cash|nagad)\b", "", cleaned, flags=re.IGNORECASE).strip()

    cleaned = _FILLER_SPLIT_PATTERN.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.")

    match = _INTENT_PATTERN.match(cleaned)
    if not match:
        raise DomainValidationError(
            "Could not parse party, quantity, unit, and SKU from text intent. "
            "Example: 'Sharma General Store 20 peti Tata Salt 2kg'.",
            error_code="TEXT_INTENT_UNPARSEABLE",
            http_status=422,
            details={"text": raw_text},
        )

    party_query = match.group("party").strip(" ,.-")
    qty = int(match.group("qty"))
    unit_spoken = match.group("unit").strip().lower()
    sku_query = match.group("sku").strip(" ,.-")
    return (
        party_query,
        [SpokenItemInput(sku_query=sku_query, qty=qty, unit_spoken=unit_spoken)],
        inferred_mode,
    )


def create_app(
    db_path: str | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Create and configure a FastAPI application bound to one SQLite WAL database."""
    cfg = settings or get_settings()
    resolved_path = db_path if db_path is not None else cfg.resolved_db_path
    db: DatabaseManager = get_db_manager(resolved_path)

    workflow_service = WorkflowService(db, settings=cfg)
    replenishment_agent = ReplenishmentAgent(db, settings=cfg)
    memory_promoter = MemoryPromoter(db, settings=cfg)
    telemetry = TelemetryTracker(db, settings=cfg)
    orchestrator = VaniOpsLiveOrchestrator(
        db,
        settings=cfg,
        workflow_service=workflow_service,
        telemetry=telemetry,
    )

    @asynccontextmanager
    async def lifespan(_fastapi_app: FastAPI) -> AsyncIterator[None]:
        db.initialize_schema()
        seed_database(db)
        yield

    fastapi_app = FastAPI(
        title="VaniOps Enterprise Voice-to-ERP API",
        version="0.2.0",
        lifespan=lifespan,
    )

    fastapi_app.state.settings = cfg
    fastapi_app.state.db = db
    fastapi_app.state.workflow_service = workflow_service
    fastapi_app.state.replenishment_agent = replenishment_agent
    fastapi_app.state.memory_promoter = memory_promoter
    fastapi_app.state.telemetry = telemetry
    fastapi_app.state.orchestrator = orchestrator

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=_ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @fastapi_app.exception_handler(VaniOpsDomainError)
    async def domain_error_handler(
        _request: Request,
        exc: VaniOpsDomainError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": {
                    "code": exc.error_code,
                    "message": str(exc),
                    "details": exc.details,
                }
            },
        )

    @fastapi_app.exception_handler(LiveOrchestratorUnavailableError)
    async def live_orchestrator_error_handler(
        _request: Request,
        exc: LiveOrchestratorUnavailableError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": exc.code,
                    "message": str(exc),
                    "details": {},
                }
            },
        )

    @fastapi_app.get("/health")
    def health() -> dict[str, Any]:
        db_health = db.health_check()
        return {
            "status": "ok" if db_health.get("ok") else "degraded",
            "auth_mode": cfg.auth_mode,
            "live_model": cfg.live_model,
            "db": db_health,
        }

    @fastapi_app.get("/api/workflows")
    def list_workflows(
        state: Annotated[WorkflowState | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        with db.read_only_connection() as conn:
            if state is not None:
                rows = conn.execute(
                    """
                    SELECT workflow_id
                    FROM workflows
                    WHERE state = ?
                    ORDER BY updated_at DESC, created_at DESC
                    LIMIT ?
                    """,
                    (state.value, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT workflow_id
                    FROM workflows
                    ORDER BY updated_at DESC, created_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            snapshots: list[dict[str, Any]] = [
                workflow_service.get_workflow_snapshot(
                    str(row["workflow_id"]),
                    conn=conn,
                ).model_dump(mode="json")
                for row in rows
            ]
        return {"workflows": snapshots, "count": len(snapshots)}

    @fastapi_app.post("/api/workflows/draft")
    def upsert_workflow_draft(payload: DraftWorkflowRequest) -> dict[str, Any]:
        t0 = time.perf_counter()
        cmd = UpsertDraftCommand(
            session_id=payload.session_id,
            actor_id=payload.actor_id,
            workflow_id=payload.workflow_id,
            party_query=payload.party_query,
            items=tuple(
                SpokenItemInput(
                    sku_query=item.sku_query,
                    qty=item.qty,
                    unit_spoken=item.unit_spoken,
                )
                for item in payload.items
            ),
            payment_mode=payload.payment_mode,
            split_credit_inr=payload.split_credit_inr,
            split_upi_inr=payload.split_upi_inr,
            van_id=payload.van_id,
            source_modality=payload.source_modality,
        )
        snapshot: WorkflowSnapshot = workflow_service.upsert_dispatch_draft(cmd)
        if payload.auto_validate:
            snapshot = workflow_service.validate_dispatch_workflow(
                snapshot.workflow_id,
                actor_id=payload.actor_id,
            )
        _record_step_telemetry(
            telemetry,
            session_id=payload.session_id,
            workflow_id=snapshot.workflow_id,
            text_tokens=len(payload.party_query) // 4 + len(payload.items) * 6,
            start_perf=t0,
        )
        return snapshot.model_dump(mode="json")

    @fastapi_app.post("/api/workflows/{workflow_id}/validate")
    def validate_workflow(
        workflow_id: str,
        payload: ValidateWorkflowRequest | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        actor_id = payload.actor_id if payload is not None else "system"
        snapshot = workflow_service.validate_dispatch_workflow(
            workflow_id,
            actor_id=actor_id,
        )
        _record_step_telemetry(
            telemetry,
            session_id=snapshot.session_id,
            workflow_id=snapshot.workflow_id,
            text_tokens=12,
            start_perf=t0,
        )
        return snapshot.model_dump(mode="json")

    @fastapi_app.post("/api/workflows/{workflow_id}/resolve")
    def resolve_workflow(
        workflow_id: str,
        payload: ResolveWorkflowRequest,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        cmd = ApplyResolutionCommand(
            workflow_id=workflow_id,
            session_id=payload.session_id,
            actor_id=payload.actor_id,
            resolution_type=payload.resolution_type,
            party_id=payload.party_id,
            adjusted_items=tuple(
                ResolutionItemAdjustment(
                    sku_id=item.sku_id,
                    qty=item.qty,
                    normalized_unit=item.normalized_unit,
                )
                for item in payload.adjusted_items
            ),
            split_credit_inr=payload.split_credit_inr,
            split_upi_inr=payload.split_upi_inr,
        )
        snapshot = workflow_service.apply_workflow_resolution(cmd)
        _record_step_telemetry(
            telemetry,
            session_id=payload.session_id,
            workflow_id=snapshot.workflow_id,
            text_tokens=16,
            start_perf=t0,
        )
        return snapshot.model_dump(mode="json")

    @fastapi_app.post("/api/hitl/{approval_id}/decide")
    def decide_hitl(
        approval_id: str,
        payload: HitlDecisionRequest,
        x_supervisor_token: Annotated[str | None, Header(alias="X-Supervisor-Token")] = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        cmd = SupervisorDecisionCommand(
            approval_id=approval_id,
            supervisor_id=payload.supervisor_id,
            approved=payload.approved,
            expected_payload_hash=payload.expected_payload_hash,
            expected_state_version=payload.expected_state_version,
            decision_note=payload.decision_note,
        )
        decision = workflow_service.decide_hitl_approval(
            cmd,
            supervisor_token=x_supervisor_token,
        )
        _record_step_telemetry(
            telemetry,
            session_id=f"HITL-{approval_id}",
            workflow_id=decision.workflow_id,
            text_tokens=10,
            start_perf=t0,
        )
        return decision.model_dump(mode="json")

    @fastapi_app.post("/api/pos/{po_id}/decide")
    def decide_reorder_po(
        po_id: str,
        payload: PoDecisionRequest,
        x_supervisor_token: Annotated[str | None, Header(alias="X-Supervisor-Token")] = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        result = workflow_service.decide_reorder_po(
            po_id,
            supervisor_id=payload.supervisor_id,
            approved=payload.approved,
            supervisor_token=x_supervisor_token,
            decision_note=payload.decision_note,
        )
        _record_step_telemetry(
            telemetry,
            session_id=f"PO-{po_id}",
            workflow_id=str(result["trigger_workflow_id"]),
            text_tokens=10,
            start_perf=t0,
        )
        return result

    @fastapi_app.post("/api/workflows/{workflow_id}/reopen-hitl")
    def reopen_workflow_hitl(
        workflow_id: str,
        payload: ReopenHitlRequest | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        actor_id = payload.actor_id if payload is not None else "dispatcher-1"
        snapshot = workflow_service.reopen_expired_hitl(
            workflow_id,
            actor_id=actor_id,
        )
        _record_step_telemetry(
            telemetry,
            session_id=snapshot.session_id,
            workflow_id=snapshot.workflow_id,
            text_tokens=12,
            start_perf=t0,
        )
        return snapshot.model_dump(mode="json")

    @fastapi_app.post("/api/workflows/{workflow_id}/commit")
    def commit_workflow(
        workflow_id: str,
        payload: CommitWorkflowRequest,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        cmd = CommitOrderCommand(
            workflow_id=workflow_id,
            session_id=payload.session_id,
            actor_id=payload.actor_id,
            expected_payload_hash=payload.expected_payload_hash,
            user_confirmed_readback=payload.user_confirmed_readback,
        )
        result = workflow_service.commit_dispatch_order(cmd)
        _record_step_telemetry(
            telemetry,
            session_id=payload.session_id,
            workflow_id=workflow_id,
            text_tokens=18,
            start_perf=t0,
        )
        return result.model_dump(mode="json")

    @fastapi_app.post("/api/workflows/{workflow_id}/reverse")
    def reverse_workflow(
        workflow_id: str,
        payload: ReverseWorkflowRequest,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        cmd = ReverseOrderCommand(
            session_id=payload.session_id,
            actor_id=payload.actor_id,
            workflow_id=workflow_id,
            reason=payload.reason,
        )
        result = workflow_service.reverse_dispatch_order(cmd)
        _record_step_telemetry(
            telemetry,
            session_id=payload.session_id,
            workflow_id=workflow_id,
            text_tokens=14,
            start_perf=t0,
        )
        return result.model_dump(mode="json")

    @fastapi_app.get("/api/workflows/{workflow_id}")
    def get_workflow(workflow_id: str) -> dict[str, Any]:
        with db.read_only_connection() as conn:
            snapshot = workflow_service.get_workflow_snapshot(workflow_id, conn=conn)
        return snapshot.model_dump(mode="json")

    @fastapi_app.get("/api/workflows/{workflow_id}/summary")
    def get_workflow_summary(
        workflow_id: str,
        language: Annotated[ReceiptLanguage, Query()] = ReceiptLanguage.HINGLISH,
        channel: Annotated[CommunicationChannel, Query()] = CommunicationChannel.WHATSAPP,
    ) -> dict[str, Any]:
        with db.read_only_connection() as conn:
            summary = replenishment_agent.generate_summary(
                workflow_id=workflow_id,
                language=language,
                channel=channel,
                conn=conn,
            )
        return summary.model_dump(mode="json")

    @fastapi_app.post("/api/workflows/{workflow_id}/comms-audit")
    def dispatch_comms_audit(
        workflow_id: str,
        payload: CommsAuditRequest | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        req = payload or CommsAuditRequest()
        result = workflow_service.record_comms_dispatch_audit(
            workflow_id,
            actor_id=req.actor_id,
            session_id=req.session_id,
            language=req.language,
            channel=req.channel,
        )
        _record_step_telemetry(
            telemetry,
            session_id=req.session_id or f"COMMS-{workflow_id}",
            workflow_id=workflow_id,
            text_tokens=14,
            start_perf=t0,
        )
        return result

    @fastapi_app.get("/api/parties/{party_id}/memory")
    def get_party_memory(party_id: str) -> dict[str, Any]:
        with db.read_only_connection() as conn:
            memory = memory_promoter.get_party_memory(party_id=party_id, conn=conn)
        return memory.model_dump(mode="json")

    @fastapi_app.get("/api/erp/overview")
    def get_erp_overview() -> dict[str, Any]:
        with db.read_only_connection() as conn:
            parties = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT party_id, canonical_name, phone, gstin, credit_limit_inr,
                           current_balance_inr, tier, created_at
                    FROM parties
                    ORDER BY canonical_name ASC
                    """
                ).fetchall()
            ]
            skus = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT sku_id, canonical_name, base_unit, pack_to_base_qty,
                           case_to_base_qty, unit_price_inr, gst_rate_pct,
                           stock_base_qty, reserved_base_qty, reorder_threshold_qty,
                           preferred_vendor_name, batch_code, batch_expiry_date,
                           alternate_sku_id
                    FROM inventory_skus
                    ORDER BY sku_id ASC
                    """
                ).fetchall()
            ]
            ledger = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT tx_id, workflow_id, party_id, entry_type, amount_inr,
                           gst_inr, reverses_tx_id, settles_tx_id, due_date,
                           idempotency_key, created_at
                    FROM double_entry_ledger
                    ORDER BY created_at DESC
                    LIMIT 100
                    """
                ).fetchall()
            ]
            tickets = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT ticket_no, workflow_id, van_id, status,
                           receipt_hi, receipt_en, created_at
                    FROM dispatch_tickets
                    ORDER BY created_at DESC
                    LIMIT 100
                    """
                ).fetchall()
            ]
            purchase_orders = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT po_id, trigger_workflow_id, sku_id, vendor_name,
                           suggested_qty, estimated_cost_inr, status,
                           created_at, updated_at
                    FROM reorder_purchase_orders
                    ORDER BY created_at DESC
                    LIMIT 100
                    """
                ).fetchall()
            ]
            memories = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT memory_id, party_id, preferred_van_id,
                           default_payment_mode, receipt_language, top_skus_json,
                           source_tx_count, last_promoted_tx_id, updated_at
                    FROM party_operational_memory
                    ORDER BY updated_at DESC
                    """
                ).fetchall()
            ]
            audit_events = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT event_id, actor_id, session_id, workflow_id,
                           state_version, action_id, tool_name, payload_hash,
                           approval_id, ledger_tx_id, outcome, latency_ms,
                           detail_json, created_at
                    FROM audit_events
                    ORDER BY created_at DESC
                    LIMIT 100
                    """
                ).fetchall()
            ]
            telemetry_summary = telemetry.get_summary(conn=conn).model_dump(mode="json")

        low_stock_skus = sum(
            1
            for sku in skus
            if (int(sku["stock_base_qty"]) - int(sku["reserved_base_qty"]))
            <= int(sku["reorder_threshold_qty"])
        )
        open_pos = sum(
            1 for po in purchase_orders if po["status"] == "AWAITING_HITL_APPROVAL"
        )

        return {
            "kpis": {
                "total_parties": len(parties),
                "total_skus": len(skus),
                "low_stock_skus": low_stock_skus,
                "open_pos": open_pos,
                "ledger_tx_count": len(ledger),
            },
            "parties": parties,
            "inventory_skus": skus,
            "double_entry_ledger": ledger,
            "dispatch_tickets": tickets,
            "reorder_purchase_orders": purchase_orders,
            "party_operational_memory": memories,
            "audit_events": audit_events,
            "telemetry": telemetry_summary,
        }

    @fastapi_app.get("/api/telemetry/summary")
    def get_telemetry_summary(
        session_id: Annotated[str | None, Query()] = None,
        workflow_id: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        with db.read_only_connection() as conn:
            summary = telemetry.get_summary(
                session_id=session_id,
                workflow_id=workflow_id,
                conn=conn,
            )
        return summary.model_dump(mode="json")

    @fastapi_app.post("/api/demo/preset/{preset_id}")
    def run_demo_preset(preset_id: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        normalized = preset_id.strip().upper()
        session_id = f"DEMO-{normalized}-{int(time.time() * 1000)}"

        if normalized == "HERO_CREDIT_BREACH":
            draft = workflow_service.upsert_dispatch_draft(
                UpsertDraftCommand(
                    session_id=session_id,
                    actor_id="demo-preset",
                    party_query="Sharma General Store",
                    items=(
                        SpokenItemInput(
                            sku_query="Tata Salt 2kg",
                            qty=50,
                            unit_spoken="peti",
                        ),
                    ),
                    payment_mode=PaymentMode.CREDIT,
                    source_modality=SourceModality.VOICE,
                )
            )
            snapshot = workflow_service.validate_dispatch_workflow(
                draft.workflow_id,
                actor_id="demo-preset",
            )
            _record_step_telemetry(
                telemetry,
                session_id=session_id,
                workflow_id=snapshot.workflow_id,
                text_tokens=24,
                start_perf=t0,
            )
            return {
                "preset_id": normalized,
                "workflow": snapshot.model_dump(mode="json"),
            }

        if normalized == "SHARMA_SHARDA_TIE":
            draft = workflow_service.upsert_dispatch_draft(
                UpsertDraftCommand(
                    session_id=session_id,
                    actor_id="demo-preset",
                    party_query="Shar",
                    items=(
                        SpokenItemInput(
                            sku_query="Tata Salt 2kg",
                            qty=10,
                            unit_spoken="peti",
                        ),
                    ),
                    payment_mode=PaymentMode.CREDIT,
                    source_modality=SourceModality.VOICE,
                )
            )
            snapshot = workflow_service.validate_dispatch_workflow(
                draft.workflow_id,
                actor_id="demo-preset",
            )
            _record_step_telemetry(
                telemetry,
                session_id=session_id,
                workflow_id=snapshot.workflow_id,
                text_tokens=20,
                start_perf=t0,
            )
            return {
                "preset_id": normalized,
                "workflow": snapshot.model_dump(mode="json"),
            }

        if normalized == "VOICE_UNDO":
            draft = workflow_service.upsert_dispatch_draft(
                UpsertDraftCommand(
                    session_id=session_id,
                    actor_id="demo-preset",
                    party_query="Patel Supermart",
                    items=(
                        SpokenItemInput(
                            sku_query="Tata Salt 2kg",
                            qty=5,
                            unit_spoken="peti",
                        ),
                    ),
                    payment_mode=PaymentMode.CREDIT,
                    source_modality=SourceModality.VOICE,
                )
            )
            validated = workflow_service.validate_dispatch_workflow(
                draft.workflow_id,
                actor_id="demo-preset",
            )
            commit_result = workflow_service.commit_dispatch_order(
                CommitOrderCommand(
                    workflow_id=validated.workflow_id,
                    session_id=session_id,
                    actor_id="demo-preset",
                    expected_payload_hash=validated.payload_hash,
                    user_confirmed_readback=True,
                )
            )
            reversal_result = workflow_service.reverse_dispatch_order(
                ReverseOrderCommand(
                    session_id=session_id,
                    actor_id="demo-preset",
                    workflow_id=validated.workflow_id,
                    reason="Voice undo demo preset",
                )
            )
            final_snapshot = workflow_service.get_workflow_snapshot(validated.workflow_id)
            _record_step_telemetry(
                telemetry,
                session_id=session_id,
                workflow_id=validated.workflow_id,
                text_tokens=36,
                start_perf=t0,
            )
            return {
                "preset_id": normalized,
                "commit": commit_result.model_dump(mode="json"),
                "reversal": reversal_result.model_dump(mode="json"),
                "workflow": final_snapshot.model_dump(mode="json"),
            }

        raise HTTPException(
            status_code=404,
            detail={
                "code": "UNKNOWN_PRESET",
                "message": f"Unknown demo preset: {preset_id}",
            },
        )

    @fastapi_app.post("/api/intents/text")
    def submit_text_intent(payload: TextIntentRequest) -> dict[str, Any]:
        t0 = time.perf_counter()
        party_query, items, inferred_mode = _parse_text_intent(payload.text)
        draft = workflow_service.upsert_dispatch_draft(
            UpsertDraftCommand(
                session_id=payload.session_id,
                actor_id=payload.actor_id,
                party_query=party_query,
                items=tuple(items),
                payment_mode=inferred_mode or payload.payment_mode,
                van_id=payload.van_id,
                source_modality=SourceModality.API,
            )
        )
        snapshot = workflow_service.validate_dispatch_workflow(
            draft.workflow_id,
            actor_id=payload.actor_id,
        )
        _record_step_telemetry(
            telemetry,
            session_id=payload.session_id,
            workflow_id=snapshot.workflow_id,
            text_tokens=max(1, len(payload.text) // 4),
            start_perf=t0,
        )
        return snapshot.model_dump(mode="json")

    @fastapi_app.post("/api/intents/parchi")
    async def submit_parchi_intent(payload: ParchiIntentRequest) -> dict[str, Any]:
        snapshot = await orchestrator.extract_parchi_order(
            image_base64=payload.image_base64,
            mime_type=payload.mime_type,
            session_id=payload.session_id,
            actor_id=payload.actor_id,
        )
        return snapshot.model_dump(mode="json")

    @fastapi_app.post("/api/chat")
    async def copilot_chat(payload: ChatRequest) -> dict[str, Any]:
        return await orchestrator.chat_with_copilot(
            message=payload.message,
            session_id=payload.session_id,
            workflow_id=payload.workflow_id,
            language=payload.language,
            model=payload.model,
        )

    @fastapi_app.websocket("/ws/voice/{session_id}")
    async def voice_stream_ws(
        websocket: WebSocket,
        session_id: str,
        lang: str = "hinglish",
        voice: str = "Zephyr",
    ) -> None:
        await websocket.accept()
        try:
            await orchestrator.run_live_session(
                websocket,
                session_id=session_id,
                language=lang,
                voice=voice,
            )
        except LiveOrchestratorUnavailableError as exc:
            await websocket.send_json(
                {
                    "type": "error",
                    "code": exc.code,
                    "session_id": session_id,
                    "message": str(exc),
                }
            )
            await websocket.close(code=1008)
        except WebSocketDisconnect:
            return

    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    index_html = frontend_dist / "index.html"
    if frontend_dist.is_dir() and index_html.is_file():
        resolved_dist = frontend_dist.resolve()
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            fastapi_app.mount(
                "/assets",
                StaticFiles(directory=assets_dir),
                name="frontend-assets",
            )
        worklets_dir = frontend_dist / "worklets"
        if worklets_dir.is_dir():
            fastapi_app.mount(
                "/worklets",
                StaticFiles(directory=worklets_dir),
                name="frontend-worklets",
            )

        @fastapi_app.get("/", include_in_schema=False)
        def serve_spa_root() -> FileResponse:
            return FileResponse(index_html)

        @fastapi_app.get("/{spa_path:path}", include_in_schema=False)
        def serve_spa_fallback(spa_path: str) -> FileResponse:
            if spa_path.startswith(("api/", "ws/")) or spa_path in {"api", "ws", "health"}:
                raise HTTPException(
                    status_code=404,
                    detail={"code": "NOT_FOUND", "message": f"Route not found: /{spa_path}"},
                )
            candidate = (frontend_dist / spa_path).resolve()
            if candidate.is_relative_to(resolved_dist) and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(index_html)

    return fastapi_app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port)
