"""Dedicated prompts package (no inline prompts inside provider classes)."""
from backend.prompts.extraction import (
    EXTRACTION_SYSTEM_PROMPT,
    INTAKE_SYSTEM_PROMPT,
    LAB_OCR_SYSTEM_PROMPT,
    PATIENT_QA_SYSTEM_PROMPT,
    PLAN_SYSTEM_PROMPT,
    REPAIR_SYSTEM_PROMPT,
    TRIAGE_SYSTEM_PROMPT,
    build_extraction_user_message,
    build_patient_qa_user_message,
    build_repair_user_message,
    format_transcript,
    wrap_untrusted_transcript,
)

__all__ = [
    "EXTRACTION_SYSTEM_PROMPT",
    "INTAKE_SYSTEM_PROMPT",
    "LAB_OCR_SYSTEM_PROMPT",
    "PATIENT_QA_SYSTEM_PROMPT",
    "PLAN_SYSTEM_PROMPT",
    "REPAIR_SYSTEM_PROMPT",
    "TRIAGE_SYSTEM_PROMPT",
    "build_extraction_user_message",
    "build_patient_qa_user_message",
    "build_repair_user_message",
    "format_transcript",
    "wrap_untrusted_transcript",
]
