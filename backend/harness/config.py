"""Centralized, typed HarnessSettings (never exposes raw secrets in public dicts)."""
from __future__ import annotations

import os
from typing import Any, Dict

from pydantic import BaseModel, Field


class HarnessSettings(BaseModel):
    """Typed operational, governance, and observability configuration for Doctor Scribe."""

    max_wall_time_sec: float = Field(default=25.0, ge=1.0)
    max_retries_per_provider: int = Field(default=1, ge=0, le=2)
    max_cost_inr: float = Field(default=5.0, ge=0.0)
    patient_qa_max_model_calls: int = Field(default=4, ge=1, le=10)
    default_rate_limit_rpm: int = Field(default=2, ge=1)
    api_key_required: bool = False
    langfuse_enabled: bool = False
    enable_openfda_enrichment: bool = False
    enable_abdm_enrichment: bool = False
    enable_ayush_checks: bool = False
    # Follow-Up Enhancements (patient-facing features, off by default)
    enable_patient_portal: bool = False
    enable_patient_chat: bool = False

    @classmethod
    def from_env(cls) -> "HarnessSettings":
        return cls(
            max_wall_time_sec=float(os.getenv("SCRAM_MAX_WALL_TIME_SEC", "25.0")),
            default_rate_limit_rpm=int(os.getenv("DOCTOR_SCRIBE_RPM", "2")),
            api_key_required=bool((os.getenv("DOCTOR_SCRIBE_API_KEY") or "").strip()),
            langfuse_enabled=bool(
                (os.getenv("LANGFUSE_PUBLIC_KEY") or "").strip()
                and (os.getenv("LANGFUSE_SECRET_KEY") or "").strip()
            ),
            enable_openfda_enrichment=os.getenv("ENABLE_OPENFDA_ENRICHMENT", "").strip().lower() in {"1", "true", "yes"},
            enable_abdm_enrichment=os.getenv("ENABLE_ABDM_ENRICHMENT", "").strip().lower() in {"1", "true", "yes"},
            enable_ayush_checks=os.getenv("ENABLE_AYUSH_CHECKS", "").strip().lower() in {"1", "true", "yes"},
            enable_patient_portal=os.getenv("ENABLE_PATIENT_PORTAL", "").strip().lower() in {"1", "true", "yes"},
            enable_patient_chat=os.getenv("ENABLE_PATIENT_CHAT", "").strip().lower() in {"1", "true", "yes"},
        )

    def to_public_dict(self) -> Dict[str, Any]:
        """Safe diagnostic snapshot (never includes API keys or credentials)."""
        return self.model_dump()
