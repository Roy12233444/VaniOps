"""Phase 3 — File 2: Gemini 2.5 Live (StreamingMode.BIDI), Chat & Agent 4 Vision."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from app.agents.mcp_toolset import VaniOpsMcpToolset
from app.agents.telemetry import TelemetryTracker
from app.config import Settings, get_settings
from app.db.database import DatabaseManager
from app.domain.models import (
    DomainValidationError,
    PaymentMode,
    ReceiptLanguage,
    SourceModality,
    SpokenItemInput,
    UpsertDraftCommand,
    WorkflowSnapshot,
)
from app.domain.workflow_service import WorkflowService

_PARCHI_EXTRACTION_PROMPT = (
    "You are VaniOps Agent 4 (Snap-Parchi Vision OCR) for an Indian FMCG distributor. "
    "Extract the buyer/party name and every line item from this handwritten parchi/bill image. "
    "Preserve spoken packaging hints (peti, case, dabba, pack, bora, katta, kg, kilo). "
    "Output strict JSON matching the schema with zero invented items."
)

_LIVE_DISPATCH_INSTRUCTIONS = (
    "You are VaniOps, a calm, ultra-crisp Indian B2B distributor voice dispatcher (PS02). "
    "Respond concisely in the operator's chosen language ({language}). "
    "Always call tools in NON_BLOCKING mode for ERP facts: "
    "use upsert_dispatch_draft + validate_dispatch_workflow for new orders, "
    "apply_workflow_resolution for split payment/cap/swap/disambiguation, "
    "and reverse_dispatch_order for Voice Undo. "
    "CRITICAL INVARIANTS: (1) Never approve supervisor HITL overrides or vendor POs over voice. "
    "(2) Before calling commit_dispatch_order, ALWAYS read back the buyer name, items, "
    "total INR, and payment mode aloud and wait for explicit confirmation."
)


class LiveOrchestratorUnavailableError(RuntimeError):
    """Raised when live Gemini/ADK credentials or packages are unavailable (F-03/F-06)."""

    def __init__(self, message: str, *, code: str = "LIVE_CREDENTIALS_MISSING") -> None:
        super().__init__(message)
        self.code = code


class ExtractedParchiItem(BaseModel):
    """Single item extracted by Agent 4 Gemini Vision from a handwritten parchi."""

    model_config = ConfigDict(extra="ignore")

    sku_query: str
    qty: int
    unit_spoken: str = "peti"

    @field_validator("sku_query", "unit_spoken")
    @classmethod
    def _non_empty_text(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("Extracted parchi text fields must not be empty.")
        return clean

    @field_validator("qty")
    @classmethod
    def _positive_qty(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Extracted parchi item qty must be > 0.")
        return value


class ExtractedParchiOrder(BaseModel):
    """Structured Agent 4 Vision output mapped straight into WorkflowService."""

    model_config = ConfigDict(extra="ignore")

    party_query: str
    items: list[ExtractedParchiItem]
    payment_mode: PaymentMode = PaymentMode.CREDIT
    notes: str | None = None

    @field_validator("party_query")
    @classmethod
    def _non_empty_party(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("Extracted party_query must not be empty.")
        return clean

    @field_validator("items")
    @classmethod
    def _non_empty_items(cls, value: list[ExtractedParchiItem]) -> list[ExtractedParchiItem]:
        if not value:
            raise ValueError("Extracted parchi must contain at least one item.")
        return value


class VaniOpsLiveOrchestrator:
    """Sole Gemini AI gateway bridging ADK BIDI Voice, Copilot Chat & Agent 4 Vision."""

    def __init__(
        self,
        db: DatabaseManager,
        settings: Settings | None = None,
        *,
        workflow_service: WorkflowService | None = None,
        toolset: VaniOpsMcpToolset | None = None,
        telemetry: TelemetryTracker | None = None,
    ) -> None:
        self._db = db
        self._settings = settings or get_settings()
        self._telemetry = telemetry or TelemetryTracker(db, self._settings)
        self._workflow = workflow_service or WorkflowService(db, self._settings)
        self._toolset = toolset or VaniOpsMcpToolset(
            db,
            self._settings,
            workflow_service=self._workflow,
            telemetry=self._telemetry,
        )

    def ensure_live_ready(self) -> None:
        """Fail closed unless Vertex AI or AI Studio credentials are active (F-03/F-06)."""
        if self._settings.auth_mode == "offline_deterministic":
            raise LiveOrchestratorUnavailableError(
                "Live Gemini capabilities are disabled in offline_deterministic mode; "
                "configure GEMINI_API_KEY or Vertex AI credentials.",
                code="LIVE_CREDENTIALS_MISSING",
            )
        try:
            self._settings.require_live_voice_credentials()
        except (ValueError, RuntimeError) as exc:
            raise LiveOrchestratorUnavailableError(
                str(exc),
                code="LIVE_CREDENTIALS_MISSING",
            ) from exc

        # Export settings credentials to os.environ so google-adk's GoogleLlm picks them up.
        if self._settings.google_genai_use_vertexai:
            os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
            if self._settings.google_cloud_project:
                os.environ["GOOGLE_CLOUD_PROJECT"] = self._settings.google_cloud_project
            if self._settings.google_cloud_location:
                os.environ["GOOGLE_CLOUD_LOCATION"] = self._settings.google_cloud_location
        elif self._settings.gemini_api_key is not None:
            os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "FALSE"
            os.environ["GEMINI_API_KEY"] = self._settings.gemini_api_key.get_secret_value()

    def _build_genai_client(self) -> Any:
        self.ensure_live_ready()
        try:
            from google import genai
        except ImportError as exc:
            raise LiveOrchestratorUnavailableError(
                "google-genai is required for live Gemini API calls; "
                "install with 'uv sync --extra voice'.",
                code="LIVE_ORCHESTRATOR_UNAVAILABLE",
            ) from exc

        if self._settings.google_genai_use_vertexai:
            return genai.Client(
                vertexai=True,
                project=self._settings.google_cloud_project,
                location=self._settings.google_cloud_location,
            )

        api_key = (
            self._settings.gemini_api_key.get_secret_value()
            if self._settings.gemini_api_key is not None
            else ""
        )
        return genai.Client(api_key=api_key)

    def _safe_record_telemetry(
        self,
        *,
        session_id: str,
        workflow_id: str | None = None,
        audio_in_tokens: int = 0,
        audio_out_tokens: int = 0,
        text_tokens: int = 0,
        ttfa_ms: float = 0.0,
        tool_latency_ms: float = 0.0,
    ) -> None:
        try:
            self._telemetry.record_usage(
                session_id=session_id,
                workflow_id=workflow_id,
                audio_in_tokens=max(0, audio_in_tokens),
                audio_out_tokens=max(0, audio_out_tokens),
                text_tokens=max(0, text_tokens),
                ttfa_ms=max(0.0, round(ttfa_ms, 2)),
                tool_latency_ms=max(0.0, round(tool_latency_ms, 2)),
            )
        except Exception:
            return

    def build_erp_context_snapshot(self, *, workflow_id: str | None = None) -> str:
        """Build a concise ?mode=ro SQLite WAL operational snapshot for Copilot grounding."""
        lines: list[str] = []
        with self._db.read_only_connection() as conn:
            if workflow_id:
                try:
                    snap = self._workflow.get_workflow_snapshot(workflow_id, conn=conn)
                    lines.append(
                        f"Active Workflow {snap.workflow_id}: state={snap.state.value} "
                        f"v{snap.state_version}, party={snap.party_name or 'UNRESOLVED'} "
                        f"({snap.party_id or 'N/A'}), mode={snap.payment_mode.value}, "
                        f"total=INR {snap.total_inr:.2f}, policy={snap.policy_status.value}"
                    )
                    if snap.active_hitl:
                        lines.append(
                            f"Active HITL: {snap.active_hitl.approval_id} "
                            f"status={snap.active_hitl.status.value} "
                            f"reason={snap.active_hitl.reason_code} "
                            f"breach=INR {snap.active_hitl.breach_amount_inr:.2f}"
                        )
                    if snap.latest_risk_brief:
                        lines.append(
                            f"RiskSentinel ({snap.latest_risk_brief.severity.value}): "
                            f"{snap.latest_risk_brief.summary_en}"
                        )
                    for plan in snap.recovery_plans:
                        lines.append(
                            f"Recovery Plan {plan.plan_code} ({plan.resolution_type.value}): "
                            f"{plan.label_en}"
                        )
                except Exception:
                    lines.append(f"Active Workflow {workflow_id}: not found.")

            parties = conn.execute(
                """
                SELECT party_id, canonical_name, credit_limit_inr, current_balance_inr
                FROM parties
                ORDER BY canonical_name ASC
                """
            ).fetchall()
            lines.append(
                "Parties: "
                + "; ".join(
                    f"{r['canonical_name']} ({r['party_id']}): "
                    f"limit INR {float(r['credit_limit_inr']):.0f}, "
                    f"balance INR {float(r['current_balance_inr']):.0f}, "
                    f"headroom INR "
                    f"{float(r['credit_limit_inr']) - float(r['current_balance_inr']):.0f}"
                    for r in parties
                )
            )

            skus = conn.execute(
                """
                SELECT sku_id, canonical_name, stock_base_qty, reserved_base_qty,
                       reorder_threshold_qty, batch_code, batch_expiry_date
                FROM inventory_skus
                ORDER BY sku_id ASC
                """
            ).fetchall()
            lines.append(
                "Inventory & FEFO: "
                + "; ".join(
                    f"{r['canonical_name']} ({r['sku_id']}): "
                    f"avail {int(r['stock_base_qty']) - int(r['reserved_base_qty'])}/"
                    f"thr {int(r['reorder_threshold_qty'])}, "
                    f"batch {r['batch_code']} exp {r['batch_expiry_date']}"
                    for r in skus
                )
            )

            open_pos = conn.execute(
                """
                SELECT po_id, sku_id, vendor_name, suggested_qty, estimated_cost_inr, status
                FROM reorder_purchase_orders
                ORDER BY created_at DESC
                LIMIT 10
                """
            ).fetchall()
            if open_pos:
                lines.append(
                    "Vendor POs: "
                    + "; ".join(
                        f"{r['po_id']} ({r['sku_id']} x{int(r['suggested_qty'])}, "
                        f"INR {float(r['estimated_cost_inr']):.0f}, {r['status']})"
                        for r in open_pos
                    )
                )

        return "\n".join(lines)

    async def extract_parchi_order(
        self,
        *,
        image_base64: str,
        mime_type: str = "image/jpeg",
        session_id: str = "VISION-SESSION",
        actor_id: str = "dispatcher-ui",
    ) -> WorkflowSnapshot:
        """Agent 4 Single-Frame Snap-Parchi Vision -> WorkflowService draft & validation."""
        client = self._build_genai_client()
        t0 = time.perf_counter()

        try:
            raw_bytes = base64.b64decode(image_base64, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise DomainValidationError(
                "Invalid base64 image payload supplied for Snap-Parchi OCR.",
                error_code="INVALID_PARCHI_IMAGE",
                http_status=422,
            ) from exc
        if not raw_bytes:
            raise DomainValidationError(
                "Empty Snap-Parchi image payload.",
                error_code="INVALID_PARCHI_IMAGE",
                http_status=422,
            )

        from google.genai import types

        def _invoke_vision() -> tuple[ExtractedParchiOrder, int]:
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    types.Part.from_bytes(data=raw_bytes, mime_type=mime_type),
                    _PARCHI_EXTRACTION_PROMPT,
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ExtractedParchiOrder,
                    temperature=0.1,
                ),
            )
            parsed = getattr(response, "parsed", None)
            if isinstance(parsed, ExtractedParchiOrder):
                order_obj = parsed
            else:
                order_obj = ExtractedParchiOrder.model_validate_json(response.text)
            usage = getattr(response, "usage_metadata", None)
            total_tokens = int(getattr(usage, "total_token_count", 0) or 350)
            return order_obj, total_tokens

        extracted, tokens_used = await asyncio.to_thread(_invoke_vision)

        def _persist_extracted() -> WorkflowSnapshot:
            cmd = UpsertDraftCommand(
                session_id=session_id,
                actor_id=actor_id,
                party_query=extracted.party_query,
                items=tuple(
                    SpokenItemInput(
                        sku_query=item.sku_query,
                        qty=item.qty,
                        unit_spoken=item.unit_spoken,
                    )
                    for item in extracted.items
                ),
                payment_mode=extracted.payment_mode,
                source_modality=SourceModality.VISION_PARCHI,
            )
            draft = self._workflow.upsert_dispatch_draft(cmd)
            return self._workflow.validate_dispatch_workflow(draft.workflow_id, actor_id=actor_id)

        snapshot = await asyncio.to_thread(_persist_extracted)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        await asyncio.to_thread(
            self._safe_record_telemetry,
            session_id=session_id,
            workflow_id=snapshot.workflow_id,
            text_tokens=tokens_used,
            tool_latency_ms=elapsed_ms,
        )
        return snapshot

    async def chat_with_copilot(
        self,
        *,
        message: str,
        session_id: str = "CHAT-SESSION",
        workflow_id: str | None = None,
        language: ReceiptLanguage = ReceiptLanguage.HINGLISH,
        model: str = "gemini-2.5-flash",
    ) -> dict[str, Any]:
        """Answer copilot queries using Gemini grounded strictly on live ?mode=ro SQLite state."""
        client = self._build_genai_client()
        t0 = time.perf_counter()
        snapshot_text = await asyncio.to_thread(
            self.build_erp_context_snapshot,
            workflow_id=workflow_id,
        )
        from google.genai import types

        system_prompt = (
            "You are VaniOps Copilot for an Indian B2B FMCG distributor (VAANIOPS-PS02). "
            f"Respond clearly and professionally in {language.value}. Ground every figure, "
            "credit headroom, SKU batch, workflow ID, and PO status strictly in the live "
            "SQLite WAL snapshot below or tool outputs. "
            "When a user wants to place an order, handle an emergency dispatch, or create a "
            "workflow, call `create_and_validate_workflow` immediately with their party_query "
            "and items_json, then report the created workflow_id, state, grand total INR, "
            "policy checks, and exact next step. "
            "You can also call `get_workflow_details`, `apply_workflow_recovery`, and "
            "`reverse_committed_workflow`. "
            "CRITICAL INVARIANT (F-08): Never approve supervisor HITL overrides or vendor POs; "
            "if state is AWAITING_HITL_APPROVAL, tell the user to enter X-Supervisor-Token "
            "or pick an Agent 1 recovery plan.\n\n"
            f"LIVE ERP SNAPSHOT:\n{snapshot_text}"
        )

        active_wf_id: dict[str, str | None] = {"value": workflow_id}

        def create_and_validate_workflow(
            party_query: str,
            items_json: str,
            payment_mode: str = "CREDIT",
        ) -> dict[str, Any]:
            """Create and validate a new ERP dispatch workflow in SQLite WAL.

            Args:
                party_query: Buyer/shop name (e.g. 'Patel Supermart', 'Sharma General Store').
                items_json: JSON array of items, each with sku_query, qty (int), unit_spoken
                    (e.g. '[{"sku_query": "Tata Salt 2kg", "qty": 5, "unit_spoken": "peti"}]').
                payment_mode: CREDIT, UPI, CASH, or SPLIT.
            """
            try:
                raw_items = json.loads(items_json)
                if not isinstance(raw_items, list) or not raw_items:
                    return {"ok": False, "error": "items_json must be a non-empty JSON array."}
                parsed_items = tuple(
                    SpokenItemInput(
                        sku_query=str(it["sku_query"]),
                        qty=int(it["qty"]),
                        unit_spoken=str(it.get("unit_spoken") or "peti"),
                    )
                    for it in raw_items
                )
                mode = PaymentMode(payment_mode.strip().upper())
                draft = self._workflow.upsert_dispatch_draft(
                    UpsertDraftCommand(
                        session_id=session_id,
                        actor_id="copilot-chat",
                        party_query=party_query,
                        items=parsed_items,
                        payment_mode=mode,
                        source_modality=SourceModality.API,
                    )
                )
                snap = self._workflow.validate_dispatch_workflow(
                    draft.workflow_id,
                    actor_id="copilot-chat",
                )
                active_wf_id["value"] = snap.workflow_id
                return {"ok": True, "workflow": snap.model_dump(mode="json")}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        def get_workflow_details(target_workflow_id: str) -> dict[str, Any]:
            """Fetch the full live SQLite WAL snapshot for a workflow ID."""
            try:
                snap = self._workflow.get_workflow_snapshot(target_workflow_id)
                active_wf_id["value"] = snap.workflow_id
                return {"ok": True, "workflow": snap.model_dump(mode="json")}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        def apply_workflow_recovery(
            target_workflow_id: str,
            resolution_type: str,
            party_id: str = "",
            split_credit_inr: float = 0.0,
            split_upi_inr: float = 0.0,
        ) -> dict[str, Any]:
            """Apply disambiguation or Agent 1 recovery (SPLIT_PAYMENT, CAP_TO_CREDIT, CASH)."""
            from app.domain.models import ApplyResolutionCommand, ResolutionType

            try:
                snap = self._workflow.apply_resolution(
                    ApplyResolutionCommand(
                        session_id=session_id,
                        actor_id="copilot-chat",
                        workflow_id=target_workflow_id,
                        resolution_type=ResolutionType(resolution_type.strip().upper()),
                        party_id=party_id.strip() or None,
                        split_credit_inr=split_credit_inr,
                        split_upi_inr=split_upi_inr,
                    )
                )
                active_wf_id["value"] = snap.workflow_id
                return {"ok": True, "workflow": snap.model_dump(mode="json")}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        def reverse_committed_workflow(
            target_workflow_id: str,
            reason: str = "Emergency Chat Undo",
        ) -> dict[str, Any]:
            """Reverse a COMMITTED workflow via compensating REVERSAL double-entry ledger."""
            from app.domain.models import ReverseOrderCommand

            try:
                res = self._workflow.reverse_dispatch_order(
                    ReverseOrderCommand(
                        session_id=session_id,
                        actor_id="copilot-chat",
                        workflow_id=target_workflow_id,
                        reason=reason,
                    )
                )
                active_wf_id["value"] = target_workflow_id
                return {"ok": True, "reversal": res.model_dump(mode="json")}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        def _invoke_chat() -> tuple[str, int]:
            response = client.models.generate_content(
                model=model,
                contents=message,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    tools=[
                        create_and_validate_workflow,
                        get_workflow_details,
                        apply_workflow_recovery,
                        reverse_committed_workflow,
                    ],
                    temperature=0.2,
                ),
            )
            reply = (getattr(response, "text", None) or "").strip()
            usage = getattr(response, "usage_metadata", None)
            total_tokens = int(
                getattr(usage, "total_token_count", 0)
                or max(32, (len(system_prompt) + len(message) + len(reply)) // 4)
            )
            return reply, total_tokens

        reply_text, total_tokens = await asyncio.to_thread(_invoke_chat)
        resolved_wf_id = active_wf_id["value"]
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        await asyncio.to_thread(
            self._safe_record_telemetry,
            session_id=session_id,
            workflow_id=resolved_wf_id,
            text_tokens=total_tokens,
            tool_latency_ms=elapsed_ms,
        )
        return {
            "reply": reply_text,
            "model": model,
            "session_id": session_id,
            "workflow_id": resolved_wf_id,
        }

    async def run_live_session(
        self,
        websocket: Any,
        *,
        session_id: str,
        language: str = "hinglish",
        voice: str = "Zephyr",
    ) -> None:
        """Run duplex Gemini 2.5 Live voice over WebSocket using ADK StreamingMode.BIDI."""
        self.ensure_live_ready()

        try:
            from google.adk.agents import Agent, LiveRequestQueue
            from google.adk.agents.run_config import RunConfig, StreamingMode
            from google.adk.runners import Runner
            from google.adk.sessions import InMemorySessionService
            from google.genai import types
        except ImportError as exc:
            raise LiveOrchestratorUnavailableError(
                "google-adk and google-genai are required for Live Voice; "
                "install with 'uv sync --extra voice'.",
                code="LIVE_ORCHESTRATOR_UNAVAILABLE",
            ) from exc

        adk_tools = self._toolset.build_adk_tools()
        agent = Agent(
            name="vaniops_live_dispatcher",
            model=self._settings.live_model,
            instruction=_LIVE_DISPATCH_INSTRUCTIONS.format(language=language),
            tools=adk_tools,
        )
        session_service = InMemorySessionService()
        adk_session = await session_service.create_session(
            app_name=self._settings.app_name,
            user_id="dispatcher-ui",
            session_id=session_id,
        )
        runner = Runner(
            agent=agent,
            app_name=self._settings.app_name,
            session_service=session_service,
        )
        run_config = RunConfig(
            streaming_mode=StreamingMode.BIDI,
            response_modalities=["AUDIO"],
        )
        live_request_queue = LiveRequestQueue()
        session_start = time.perf_counter()
        first_audio_sent = False
        audio_in_tokens = 0
        audio_out_tokens = 0

        await websocket.send_json(
            {
                "type": "ready",
                "session_id": session_id,
                "model": self._settings.live_model,
                "voice": voice,
            }
        )

        async def _upstream_ws_to_queue() -> None:
            nonlocal audio_in_tokens
            while True:
                raw_msg = await websocket.receive_text()
                try:
                    frame = json.loads(raw_msg)
                except ValueError:
                    continue
                if not isinstance(frame, dict):
                    continue
                audio_b64 = frame.get("audio")
                if isinstance(audio_b64, str) and audio_b64:
                    pcm_bytes = base64.b64decode(audio_b64)
                    audio_in_tokens += max(1, len(pcm_bytes) // 1024)
                    live_request_queue.send_realtime(
                        types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
                    )
                    continue
                nudge_text = frame.get("text")
                if isinstance(nudge_text, str) and nudge_text.strip():
                    live_request_queue.send_content(
                        types.Content(
                            role="user",
                            parts=[types.Part.from_text(text=nudge_text.strip())],
                        )
                    )

        async def _downstream_adk_to_ws() -> None:
            nonlocal first_audio_sent, audio_out_tokens
            async for event in runner.run_live(
                session=adk_session,
                live_request_queue=live_request_queue,
                run_config=run_config,
            ):
                if getattr(event, "interrupted", False):
                    await websocket.send_json({"type": "interrupted"})

                in_tr = getattr(event, "input_transcription", None)
                if in_tr and getattr(in_tr, "text", None):
                    await websocket.send_json({"type": "input_transcript", "text": in_tr.text})

                out_tr = getattr(event, "output_transcription", None)
                if out_tr and getattr(out_tr, "text", None):
                    await websocket.send_json({"type": "output_transcript", "text": out_tr.text})

                content = getattr(event, "content", None)
                parts = getattr(content, "parts", None) or []
                for part in parts:
                    inline = getattr(part, "inline_data", None)
                    raw_audio = getattr(inline, "data", None) if inline is not None else None
                    if isinstance(raw_audio, (bytes, bytearray)) and raw_audio:
                        if not first_audio_sent:
                            first_audio_sent = True
                            ttfa = round((time.perf_counter() - session_start) * 1000.0, 2)
                            await asyncio.to_thread(
                                self._safe_record_telemetry,
                                session_id=session_id,
                                ttfa_ms=ttfa,
                            )
                        audio_out_tokens += max(1, len(raw_audio) // 1024)
                        await websocket.send_json(
                            {
                                "type": "audio",
                                "audio": base64.b64encode(raw_audio).decode("ascii"),
                            }
                        )

        try:
            results = await asyncio.gather(
                _upstream_ws_to_queue(),
                _downstream_adk_to_ws(),
                return_exceptions=True,
            )
            for res in results:
                if isinstance(res, Exception) and res.__class__.__name__ != "WebSocketDisconnect":
                    try:
                        await websocket.send_json(
                            {
                                "type": "error",
                                "code": "LIVE_STREAM_ERROR",
                                "message": str(res),
                            }
                        )
                    except Exception:
                        pass
                    break
        finally:
            live_request_queue.close()
            await asyncio.to_thread(
                self._safe_record_telemetry,
                session_id=session_id,
                audio_in_tokens=audio_in_tokens,
                audio_out_tokens=audio_out_tokens,
            )
