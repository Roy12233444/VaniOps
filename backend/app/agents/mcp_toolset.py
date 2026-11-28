"""Phase 3 — File 1: Non-Blocking ADK / MCP ERP Toolset for VaniOps (PS02)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.agents.memory_promoter import MemoryPromoter
from app.agents.replenishment_agent import ReplenishmentAgent
from app.agents.telemetry import TelemetryTracker
from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import (
    ApplyResolutionCommand,
    CommitOrderCommand,
    CommunicationChannel,
    PackagingUnit,
    PaymentMode,
    ReceiptLanguage,
    ResolutionItemAdjustment,
    ResolutionType,
    ReverseOrderCommand,
    SourceModality,
    SpokenItemInput,
    UpsertDraftCommand,
    VaniOpsDomainError,
)
from app.domain.workflow_service import WorkflowService

TOOL_NAMES: tuple[str, ...] = (
    "upsert_dispatch_draft",
    "validate_dispatch_workflow",
    "apply_workflow_resolution",
    "get_workflow_status",
    "commit_dispatch_order",
    "reverse_dispatch_order",
    "get_party_memory",
    "generate_dispatch_summary",
)


def _ok_envelope(
    tool_name: str,
    latency_ms: float,
    data: dict[str, Any],
) -> dict[str, Any]:
    return {
        "ok": True,
        "tool": tool_name,
        "scheduling": "NON_BLOCKING",
        "latency_ms": latency_ms,
        "data": data,
    }


def _error_envelope(
    tool_name: str,
    latency_ms: float,
    *,
    code: str,
    http_status: int,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "ok": False,
        "tool": tool_name,
        "scheduling": "NON_BLOCKING",
        "latency_ms": latency_ms,
        "error": {
            "code": code,
            "http_status": http_status,
            "message": message,
            "details": details or {},
        },
    }


class VaniOpsMcpToolset:
    """Exposes 8 deterministic ERP operations as NON_BLOCKING async voice tools (I-06/F-08)."""

    def __init__(
        self,
        db: DatabaseManager,
        settings: Settings | None = None,
        *,
        workflow_service: WorkflowService | None = None,
        memory_promoter: MemoryPromoter | None = None,
        replenishment_agent: ReplenishmentAgent | None = None,
        telemetry: TelemetryTracker | None = None,
    ) -> None:
        self._db = db
        self._settings = settings or get_settings()
        self._workflow = workflow_service or WorkflowService(db, self._settings)
        self._memory = memory_promoter or MemoryPromoter(db, self._settings)
        self._replenishment = replenishment_agent or ReplenishmentAgent(db, self._settings)
        self._telemetry = telemetry or TelemetryTracker(db, self._settings)

    def _safe_record_telemetry(
        self,
        *,
        session_id: str,
        workflow_id: str | None,
        text_tokens: int,
        latency_ms: float,
    ) -> None:
        try:
            self._telemetry.record_usage(
                session_id=session_id or "VOICE-SESSION",
                workflow_id=workflow_id,
                text_tokens=max(1, text_tokens),
                tool_latency_ms=latency_ms,
            )
        except Exception:
            # Never mask deterministic tool results if telemetry fails.
            return

    async def _execute_tool(
        self,
        tool_name: str,
        *,
        session_id: str,
        workflow_id: str | None,
        text_tokens: int,
        fn: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            payload = await asyncio.to_thread(fn)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            resolved_wf = str(payload["workflow_id"]) if "workflow_id" in payload else workflow_id
            await asyncio.to_thread(
                self._safe_record_telemetry,
                session_id=session_id,
                workflow_id=resolved_wf,
                text_tokens=text_tokens,
                latency_ms=latency_ms,
            )
            return _ok_envelope(tool_name, latency_ms, payload)
        except VaniOpsDomainError as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            await asyncio.to_thread(
                self._safe_record_telemetry,
                session_id=session_id,
                workflow_id=workflow_id,
                text_tokens=text_tokens,
                latency_ms=latency_ms,
            )
            return _error_envelope(
                tool_name,
                latency_ms,
                code=exc.error_code,
                http_status=exc.http_status,
                message=str(exc),
                details=exc.details,
            )
        except (ValueError, KeyError, TypeError) as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            await asyncio.to_thread(
                self._safe_record_telemetry,
                session_id=session_id,
                workflow_id=workflow_id,
                text_tokens=text_tokens,
                latency_ms=latency_ms,
            )
            return _error_envelope(
                tool_name,
                latency_ms,
                code="INVALID_TOOL_ARGUMENTS",
                http_status=422,
                message=str(exc),
            )

    async def upsert_dispatch_draft(
        self,
        session_id: str,
        party_query: str,
        items: list[dict[str, Any]],
        actor_id: str = "voice-agent",
        workflow_id: str | None = None,
        payment_mode: str = "CREDIT",
        split_credit_inr: float = 0.0,
        split_upi_inr: float = 0.0,
        van_id: str | None = None,
        source_modality: str = "voice",
    ) -> dict[str, Any]:
        """Create or update a dispatch draft with Hinglish phonetic & unit resolution."""

        def _run() -> dict[str, Any]:
            if not isinstance(items, list) or not items:
                raise ValueError("items must be a non-empty list of line item objects.")
            spoken_items = tuple(
                SpokenItemInput(
                    sku_query=str(item["sku_query"]),
                    qty=int(item["qty"]),
                    unit_spoken=(
                        str(item["unit_spoken"])
                        if item.get("unit_spoken") is not None
                        else None
                    ),
                )
                for item in items
            )
            cmd = UpsertDraftCommand(
                session_id=session_id,
                actor_id=actor_id,
                workflow_id=workflow_id,
                party_query=party_query,
                items=spoken_items,
                payment_mode=PaymentMode(payment_mode.strip().upper()),
                split_credit_inr=float(split_credit_inr),
                split_upi_inr=float(split_upi_inr),
                van_id=van_id,
                source_modality=SourceModality(source_modality.strip().lower()),
            )
            return self._workflow.upsert_dispatch_draft(cmd).model_dump(mode="json")

        return await self._execute_tool(
            "upsert_dispatch_draft",
            session_id=session_id,
            workflow_id=workflow_id,
            text_tokens=max(10, len(party_query) // 4 + len(items) * 6),
            fn=_run,
        )

    async def validate_dispatch_workflow(
        self,
        workflow_id: str,
        session_id: str = "VOICE-SESSION",
        actor_id: str = "voice-agent",
    ) -> dict[str, Any]:
        """Run 4-gate policy engine plus Agent 1 RecoverySolver and Agent 2 RiskSentinel."""

        def _run() -> dict[str, Any]:
            return self._workflow.validate_dispatch_workflow(
                workflow_id,
                actor_id=actor_id,
            ).model_dump(mode="json")

        return await self._execute_tool(
            "validate_dispatch_workflow",
            session_id=session_id,
            workflow_id=workflow_id,
            text_tokens=16,
            fn=_run,
        )

    async def apply_workflow_resolution(
        self,
        workflow_id: str,
        session_id: str,
        resolution_type: str,
        actor_id: str = "voice-agent",
        party_id: str | None = None,
        adjusted_items: list[dict[str, Any]] | None = None,
        split_credit_inr: float = 0.0,
        split_upi_inr: float = 0.0,
    ) -> dict[str, Any]:
        """Apply a deterministic recovery plan (SPLIT/CAP/SWAP/CASH) or party disambiguation."""

        def _run() -> dict[str, Any]:
            parsed_adjustments = tuple(
                ResolutionItemAdjustment(
                    sku_id=str(adj["sku_id"]),
                    qty=int(adj["qty"]),
                    normalized_unit=PackagingUnit(str(adj["normalized_unit"]).strip().upper()),
                )
                for adj in (adjusted_items or [])
            )
            cmd = ApplyResolutionCommand(
                workflow_id=workflow_id,
                session_id=session_id,
                actor_id=actor_id,
                resolution_type=ResolutionType(resolution_type.strip().upper()),
                party_id=party_id,
                adjusted_items=parsed_adjustments,
                split_credit_inr=float(split_credit_inr),
                split_upi_inr=float(split_upi_inr),
            )
            return self._workflow.apply_workflow_resolution(cmd).model_dump(mode="json")

        return await self._execute_tool(
            "apply_workflow_resolution",
            session_id=session_id,
            workflow_id=workflow_id,
            text_tokens=18,
            fn=_run,
        )

    async def get_workflow_status(
        self,
        workflow_id: str,
        session_id: str = "VOICE-SESSION",
    ) -> dict[str, Any]:
        """Read current workflow state, payload_hash, and HITL status via ?mode=ro."""

        def _run() -> dict[str, Any]:
            with self._db.read_only_connection() as conn:
                return self._workflow.get_workflow_snapshot(
                    workflow_id,
                    conn=conn,
                ).model_dump(mode="json")

        return await self._execute_tool(
            "get_workflow_status",
            session_id=session_id,
            workflow_id=workflow_id,
            text_tokens=8,
            fn=_run,
        )

    async def commit_dispatch_order(
        self,
        workflow_id: str,
        session_id: str,
        expected_payload_hash: str,
        user_confirmed_readback: bool,
        actor_id: str = "voice-agent",
    ) -> dict[str, Any]:
        """Commit a validated dispatch order after explicit buyer/operator spoken read-back."""

        def _run() -> dict[str, Any]:
            if not isinstance(user_confirmed_readback, bool):
                raise ValueError("user_confirmed_readback must be a boolean.")
            cmd = CommitOrderCommand(
                workflow_id=workflow_id,
                session_id=session_id,
                actor_id=actor_id,
                expected_payload_hash=expected_payload_hash,
                user_confirmed_readback=user_confirmed_readback,
            )
            return self._workflow.commit_dispatch_order(cmd).model_dump(mode="json")

        return await self._execute_tool(
            "commit_dispatch_order",
            session_id=session_id,
            workflow_id=workflow_id,
            text_tokens=20,
            fn=_run,
        )

    async def reverse_dispatch_order(
        self,
        session_id: str,
        reason: str,
        workflow_id: str | None = None,
        actor_id: str = "voice-agent",
    ) -> dict[str, Any]:
        """Execute append-only Voice Undo compensating ledger reversal and stock restore."""

        def _run() -> dict[str, Any]:
            cmd = ReverseOrderCommand(
                session_id=session_id,
                actor_id=actor_id,
                workflow_id=workflow_id,
                reason=reason,
            )
            return self._workflow.reverse_dispatch_order(cmd).model_dump(mode="json")

        return await self._execute_tool(
            "reverse_dispatch_order",
            session_id=session_id,
            workflow_id=workflow_id,
            text_tokens=16,
            fn=_run,
        )

    async def get_party_memory(
        self,
        party_id: str,
        session_id: str = "VOICE-SESSION",
    ) -> dict[str, Any]:
        """Retrieve commit-only buyer operational memory (van, payment, language, top SKUs)."""

        def _run() -> dict[str, Any]:
            with self._db.read_only_connection() as conn:
                return self._memory.get_party_memory(
                    party_id=party_id,
                    conn=conn,
                ).model_dump(mode="json")

        return await self._execute_tool(
            "get_party_memory",
            session_id=session_id,
            workflow_id=None,
            text_tokens=10,
            fn=_run,
        )

    async def generate_dispatch_summary(
        self,
        workflow_id: str,
        language: str = "hinglish",
        channel: str = "whatsapp",
        session_id: str = "VOICE-SESSION",
    ) -> dict[str, Any]:
        """Render localized WhatsApp, SMS, or Shift Digest summary for a committed order."""

        def _run() -> dict[str, Any]:
            lang_enum = ReceiptLanguage(language.strip().lower())
            chan_enum = CommunicationChannel(channel.strip().lower())
            with self._db.read_only_connection() as conn:
                return self._replenishment.generate_summary(
                    workflow_id=workflow_id,
                    language=lang_enum,
                    channel=chan_enum,
                    conn=conn,
                ).model_dump(mode="json")

        return await self._execute_tool(
            "generate_dispatch_summary",
            session_id=session_id,
            workflow_id=workflow_id,
            text_tokens=14,
            fn=_run,
        )

    def get_tool_callables(self) -> list[Callable[..., Awaitable[dict[str, Any]]]]:
        """Return all 8 bound NON_BLOCKING async tool methods in canonical order."""
        return [
            self.upsert_dispatch_draft,
            self.validate_dispatch_workflow,
            self.apply_workflow_resolution,
            self.get_workflow_status,
            self.commit_dispatch_order,
            self.reverse_dispatch_order,
            self.get_party_memory,
            self.generate_dispatch_summary,
        ]

    def build_adk_tools(self) -> list[Any]:
        """Bind all 8 async non-blocking ERP tools as Google ADK FunctionTools."""
        try:
            from google.adk.tools import FunctionTool
        except ImportError as exc:
            raise RuntimeError(
                "google-adk is required for build_adk_tools(); "
                "install with 'uv sync --extra voice'."
            ) from exc

        return [FunctionTool(fn) for fn in self.get_tool_callables()]


def build_vaniops_tools(
    db: DatabaseManager,
    settings: Settings | None = None,
) -> list[Any]:
    """Convenience factory returning ADK-wrapped NON_BLOCKING tools for VaniOps."""
    return VaniOpsMcpToolset(db, settings).build_adk_tools()
