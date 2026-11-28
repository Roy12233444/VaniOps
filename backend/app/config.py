"""Canonical configuration and pricing authority for VaniOps (VAANIOPS-PS02)."""

import hmac
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Immutable runtime settings enforcing canonical policy bounds and unit-economics rates."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        populate_by_name=True,
    )

    # --- Dual-Mode Gemini / Google ADK Switch ---
    google_genai_use_vertexai: bool = Field(
        default=False,
        validation_alias=AliasChoices("GOOGLE_GENAI_USE_VERTEXAI", "google_genai_use_vertexai"),
    )
    gemini_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "gemini_api_key"),
    )
    google_cloud_project: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GOOGLE_CLOUD_PROJECT", "google_cloud_project"),
    )
    google_cloud_location: str = Field(
        default="asia-south1",
        validation_alias=AliasChoices("GOOGLE_CLOUD_LOCATION", "google_cloud_location"),
    )
    live_model: str = Field(
        default="gemini-2.5-flash-native-audio-latest",
        validation_alias=AliasChoices("VANIOPS_LIVE_MODEL", "live_model"),
    )

    # --- Application & Persistence ---
    app_name: str = Field(
        default="VaniOps",
        validation_alias=AliasChoices("VANIOPS_APP_NAME", "app_name"),
    )
    env: Literal["development", "staging", "production", "test"] = Field(
        default="development",
        validation_alias=AliasChoices("VANIOPS_ENV", "env"),
    )
    db_path: str = Field(
        default="backend/data/vaniops.db",
        validation_alias=AliasChoices("VANIOPS_DB_PATH", "db_path"),
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        validation_alias=AliasChoices("VANIOPS_LOG_LEVEL", "log_level"),
    )
    default_language: Literal["hinglish", "hi", "en"] = Field(
        default="hinglish",
        validation_alias=AliasChoices("VANIOPS_DEFAULT_LANGUAGE", "default_language"),
    )

    # --- Canonical Policy & Invariant Thresholds (I-09, I-10) ---
    hitl_ttl_seconds: int = Field(
        default=120,
        ge=15,
        le=600,
        validation_alias=AliasChoices("VANIOPS_HITL_TTL_SECONDS", "hitl_ttl_seconds"),
    )
    duplicate_window_minutes: int = Field(
        default=120,
        ge=1,
        le=1440,
        validation_alias=AliasChoices(
            "VANIOPS_DUPLICATE_WINDOW_MINUTES",
            "duplicate_window_minutes",
        ),
    )
    entity_confidence_min: float = Field(
        default=0.80,
        ge=0.50,
        le=0.99,
        validation_alias=AliasChoices("VANIOPS_ENTITY_CONFIDENCE_MIN", "entity_confidence_min"),
    )
    ambiguity_margin_min: float = Field(
        default=0.12,
        ge=0.01,
        le=0.50,
        validation_alias=AliasChoices("VANIOPS_AMBIGUITY_MARGIN_MIN", "ambiguity_margin_min"),
    )
    high_value_ceiling_inr: float = Field(
        default=100000.0,
        gt=0.0,
        validation_alias=AliasChoices("VANIOPS_HIGH_VALUE_CEILING_INR", "high_value_ceiling_inr"),
    )
    overdue_aging_days: int = Field(
        default=45,
        ge=1,
        le=365,
        validation_alias=AliasChoices("VANIOPS_OVERDUE_AGING_DAYS", "overdue_aging_days"),
    )
    fefo_alert_days: int = Field(
        default=30,
        ge=1,
        le=365,
        validation_alias=AliasChoices("VANIOPS_FEFO_ALERT_DAYS", "fefo_alert_days"),
    )
    volume_spike_ratio: float = Field(
        default=2.5,
        gt=1.0,
        le=20.0,
        validation_alias=AliasChoices("VANIOPS_VOLUME_SPIKE_RATIO", "volume_spike_ratio"),
    )

    # --- Metered Unit Economics (Vertex AI Live API Rates) ---
    usd_to_inr: float = Field(
        default=85.0,
        gt=0.0,
        validation_alias=AliasChoices("VANIOPS_USD_TO_INR", "usd_to_inr"),
    )
    audio_in_usd_per_1m_tokens: float = Field(
        default=3.00,
        gt=0.0,
        validation_alias=AliasChoices(
            "VANIOPS_AUDIO_IN_USD_PER_1M_TOKENS",
            "audio_in_usd_per_1m_tokens",
        ),
    )
    audio_out_usd_per_1m_tokens: float = Field(
        default=12.00,
        gt=0.0,
        validation_alias=AliasChoices(
            "VANIOPS_AUDIO_OUT_USD_PER_1M_TOKENS",
            "audio_out_usd_per_1m_tokens",
        ),
    )
    text_in_usd_per_1m_tokens: float = Field(
        default=0.75,
        gt=0.0,
        validation_alias=AliasChoices(
            "VANIOPS_TEXT_IN_USD_PER_1M_TOKENS",
            "text_in_usd_per_1m_tokens",
        ),
    )
    manual_op_cost_inr: float = Field(
        default=22.0,
        gt=0.0,
        validation_alias=AliasChoices("VANIOPS_MANUAL_OP_COST_INR", "manual_op_cost_inr"),
    )

    # --- Backend Supervisor HITL Guard (F-08 Prevention) ---
    supervisor_token: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("VANIOPS_SUPERVISOR_TOKEN", "supervisor_token"),
    )

    @property
    def resolved_db_path(self) -> Path:
        """Resolve SQLite path deterministically relative to VaniOps root."""
        candidate = Path(self.db_path)
        if candidate.is_absolute():
            return candidate
        return (PROJECT_ROOT / candidate).resolve()

    @property
    def auth_mode(self) -> Literal["vertex_ai", "ai_studio", "offline_deterministic"]:
        """Identify active Gemini credential mode without failing offline deterministic phases."""
        if self.google_genai_use_vertexai:
            if self.google_cloud_project and self.google_cloud_project.strip():
                return "vertex_ai"
            return "offline_deterministic"
        if self.gemini_api_key and self.gemini_api_key.get_secret_value().strip():
            return "ai_studio"
        return "offline_deterministic"

    def require_live_voice_credentials(self) -> Literal["vertex_ai", "ai_studio"]:
        """Fail closed (F-06 prevention) when starting Gemini Live without credentials."""
        mode = self.auth_mode
        if mode == "offline_deterministic":
            if self.google_genai_use_vertexai:
                raise RuntimeError(
                    "Vertex AI Live mode requires GOOGLE_CLOUD_PROJECT to be configured."
                )
            raise RuntimeError(
                "AI Studio Live mode requires GEMINI_API_KEY "
                "(or set GOOGLE_GENAI_USE_VERTEXAI=TRUE)."
            )
        return mode

    def verify_supervisor_token(self, candidate: str | None) -> bool:
        """Fail-closed constant-time supervisor token verification (F-08 prevention)."""
        if self.supervisor_token is None or not candidate:
            return False
        expected = self.supervisor_token.get_secret_value()
        if not expected.strip() or not candidate.strip():
            return False
        return hmac.compare_digest(expected.encode("utf-8"), candidate.encode("utf-8"))

    def _raw_cost_usd(
        self,
        audio_in_tokens: int,
        audio_out_tokens: int,
        text_in_tokens: int = 0,
    ) -> float:
        """Compute unrounded USD cost from metered Live API token counts."""
        if audio_in_tokens < 0 or audio_out_tokens < 0 or text_in_tokens < 0:
            raise ValueError("Token counts must be non-negative integers.")
        return (
            (audio_in_tokens / 1_000_000.0) * self.audio_in_usd_per_1m_tokens
            + (audio_out_tokens / 1_000_000.0) * self.audio_out_usd_per_1m_tokens
            + (text_in_tokens / 1_000_000.0) * self.text_in_usd_per_1m_tokens
        )

    def estimate_cost_usd(
        self,
        audio_in_tokens: int,
        audio_out_tokens: int,
        text_in_tokens: int = 0,
    ) -> float:
        """Single authoritative USD cost calculation from metered Live API token counts."""
        return round(
            self._raw_cost_usd(
                audio_in_tokens=audio_in_tokens,
                audio_out_tokens=audio_out_tokens,
                text_in_tokens=text_in_tokens,
            ),
            6,
        )

    def estimate_cost_inr(
        self,
        audio_in_tokens: int,
        audio_out_tokens: int,
        text_in_tokens: int = 0,
    ) -> float:
        """Single authoritative INR cost calculation derived from unrounded USD cost."""
        raw_usd = self._raw_cost_usd(
            audio_in_tokens=audio_in_tokens,
            audio_out_tokens=audio_out_tokens,
            text_in_tokens=text_in_tokens,
        )
        return round(raw_usd * self.usd_to_inr, 4)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached canonical Settings instance."""
    return Settings()


def clear_settings_cache() -> None:
    """Clear cached Settings (intended for deterministic test isolation)."""
    get_settings.cache_clear()
