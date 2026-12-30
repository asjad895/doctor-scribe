"""Pydantic schemas for structured LLM extraction & API validation.

Each Field includes a concise description so native structured-output providers
understand exact clinical meaning without polluting the static system prompt.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

_NULL_TOKENS = {
    "", "null", "none", "n/a", "str|null", "str | null",
    "name", "age", "sex", "weight_kg", "bp", "pulse", "temp", "spo2",
}


def _clean_opt_str(value: object) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    return None if s.lower() in _NULL_TOKENS else s


class ChiefComplaintSchema(BaseModel):
    symptom: str = Field(description="Reported symptom in plain clinical English or Hinglish.")
    duration: Optional[str] = Field(default=None, description="How long the symptom has lasted, e.g. '2 days', or null.")

    @model_validator(mode="before")
    @classmethod
    def _coerce_str(cls, v: object) -> object:
        return {"symptom": v, "duration": None} if isinstance(v, str) else v


class VitalsSchema(BaseModel):
    bp_systolic: Optional[int] = Field(default=None, description="Systolic blood pressure in mmHg (e.g. 130 from '130/80'), or null.")
    bp_diastolic: Optional[int] = Field(default=None, description="Diastolic blood pressure in mmHg (e.g. 80 from '130/80'), or null.")
    pulse: Optional[int] = Field(default=None, description="Pulse/heart rate in bpm (e.g. 76), or null.")
    temp: Optional[str] = Field(default=None, description="Body temperature like '101 F', or null if not stated.")
    spo2: Optional[int] = Field(default=None, description="Oxygen saturation percentage (e.g. 98), or null.")

    @field_validator("temp", mode="before")
    @classmethod
    def _normalize_nulls(cls, v: object) -> Optional[str]:
        return _clean_opt_str(v)


class AllergySchema(BaseModel):
    substance: str = Field(description="Drug or substance name mentioned regarding allergy.")
    severity: Optional[str] = Field(default=None, description="Reaction or severity if stated (e.g. 'rash'), else null.")
    negated: bool = Field(
        default=False,
        description="True if patient/family denied allergy (e.g. 'koi allergy nahi hai'), false if active allergy.",
    )
    source_quote: str = Field(default="", description="Exact verbatim quote from transcript supporting this allergy entry.")
    needs_verify: bool = Field(default=False, description="True if allergy statement is ambiguous or contradictory.")

    @model_validator(mode="before")
    @classmethod
    def _coerce_str(cls, v: object) -> object:
        return {"substance": v, "needs_verify": True} if isinstance(v, str) else v


class RxItemSchema(BaseModel):
    drug_name: str = Field(description="Prescribed Indian brand or medicine name from a doctor turn.")
    generic_name: Optional[str] = Field(
        default=None,
        description="Leave null when unsure; deterministic drug catalog fills ALL CAPS generic salt.",
    )
    strength: Optional[str] = Field(default=None, description="Dosage strength like '650 mg' or '40/30 mg', or null.")
    frequency: Optional[str] = Field(
        default=None,
        description="One of: '1-0-1', '1-0-0', '0-0-1', 'BD', 'OD', 'TDS', 'SOS', or null.",
    )
    timing: Optional[str] = Field(
        default=None,
        description="Meal timing: 'before_food', 'after_food', 'any', or null.",
    )
    duration: Optional[str] = Field(default=None, description="Duration like '3 days', '5 days', '30 days', or null.")
    total_quantity: Optional[str] = Field(
        default=None,
        description="Total units to dispense; deterministic Rule 65 calculator fills/overrides this.",
    )
    notes: Optional[str] = Field(default=None, description="Special administration instructions, or null.")
    speaker_id: str = Field(default="S0", description="Speaker ID (e.g. 'S0') who prescribed this medicine.")
    needs_verify: bool = Field(
        default=False,
        description="True if dose, duration, speaker, or self-correction is uncertain.",
    )
    verify_reason: Optional[str] = Field(
        default=None,
        description="Plain clinical reason why the doctor should verify this item, or null.",
    )
    source_quote: str = Field(default="", description="Exact verbatim quote from transcript for this prescription.")


class PatientInfoSchema(BaseModel):
    name: Optional[str] = Field(default=None, description="Patient name if spoken in consult, else null.")
    age: Optional[str] = Field(default=None, description="Patient age if spoken (e.g. '42'), else null.")
    sex: Optional[str] = Field(default=None, description="Patient sex ('M'/'F'/other) if stated, else null.")
    weight_kg: Optional[str] = Field(default=None, description="Patient weight in kg if stated, else null.")

    @field_validator("name", "age", "sex", "weight_kg", mode="before")
    @classmethod
    def _normalize_nulls(cls, v: object) -> Optional[str]:
        return _clean_opt_str(v)


class EncounterDraftSchema(BaseModel):
    patient_info: PatientInfoSchema = Field(
        default_factory=PatientInfoSchema,
        description="Patient intake details extracted only if mentioned during the consult.",
    )
    speaker_roles: Dict[str, str] = Field(
        default_factory=dict,
        description="Map each speaker ID (e.g. 'S0', 'S1', 'S2', 'S3') to one exact role: doctor, patient, attendant, nurse, or unknown.",
    )
    chief_complaints: List[ChiefComplaintSchema] = Field(
        default_factory=list,
        description="Presenting symptoms with durations.",
    )
    vitals: VitalsSchema = Field(
        default_factory=VitalsSchema,
        description="Measured vital signs stated in the consult.",
    )
    allergies: List[AllergySchema] = Field(
        default_factory=list,
        description="Drug/substance allergies and explicitly denied allergies.",
    )
    provisional_diagnosis: List[str] = Field(
        default_factory=list,
        description="Provisional diagnoses stated by the doctor.",
    )
    rx_items: List[RxItemSchema] = Field(
        default_factory=list,
        description="Medications prescribed by the doctor only (past drugs from patient/attendant go in history).",
    )
    advice: List[str] = Field(
        default_factory=list,
        description="Diet, rest, lifestyle, or warning advice given by the doctor.",
    )
    follow_up: Optional[str] = Field(default=None, description="Follow-up interval/condition, or null.")
    red_flags: List[str] = Field(default_factory=list, description="Warning signs requiring urgent revisit.")
    missing_basics: List[str] = Field(default_factory=list, description="Standard baseline items omitted (e.g. BP, SpO2).")


class ClinicalIntakeSchema(BaseModel):
    """Domain A: Patient intake, speaker roles, symptoms, vitals, allergies & diagnosis."""

    patient_info: PatientInfoSchema = Field(
        default_factory=PatientInfoSchema,
        description="Patient intake details extracted only if mentioned during the consult.",
    )
    speaker_roles: Dict[str, str] = Field(
        default_factory=dict,
        description="Map each speaker ID (e.g. 'S0', 'S1', 'S2', 'S3') to one exact role: doctor, patient, attendant, nurse, or unknown.",
    )
    chief_complaints: List[ChiefComplaintSchema] = Field(
        default_factory=list,
        description="Presenting symptoms with durations.",
    )
    vitals: VitalsSchema = Field(
        default_factory=VitalsSchema,
        description="Measured vital signs stated in the consult.",
    )
    allergies: List[AllergySchema] = Field(
        default_factory=list,
        description="Drug/substance allergies and explicitly denied allergies.",
    )
    provisional_diagnosis: List[str] = Field(
        default_factory=list,
        description="Provisional diagnoses stated by the doctor.",
    )
    missing_basics: List[str] = Field(
        default_factory=list,
        description="Standard baseline items omitted (e.g. BP, SpO2).",
    )


class ClinicalPlanSchema(BaseModel):
    """Domain B: Doctor-prescribed medications, home-care advice, follow-up & red flags."""

    rx_items: List[RxItemSchema] = Field(
        default_factory=list,
        description="Medications prescribed by the doctor only (past drugs from patient/attendant go in history).",
    )
    advice: List[str] = Field(
        default_factory=list,
        description="Diet, rest, lifestyle, or warning advice given by the doctor.",
    )
    follow_up: Optional[str] = Field(default=None, description="Follow-up interval/condition, or null.")
    red_flags: List[str] = Field(default_factory=list, description="Warning signs requiring urgent revisit.")
