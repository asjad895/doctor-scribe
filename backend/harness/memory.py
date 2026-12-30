"""Reusable harness MemoryStore & HITL-safe consult context loader.

Implements `backend.harness.contracts.MemoryStore` and enforces `PolicyEngine`
before any cross-session memory read/write (doctor preferences + approved patient
records only — never raw audio or unapproved drafts).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.background import (
    _DB_PATH,
    append_patient_qa_message,
    clear_patient_qa_messages,
    delete_doctor_memory,
    format_doctor_preferences,
    get_doctor_settings,
    get_patient_visits,
    list_doctor_memory,
    list_patient_qa_messages,
    save_doctor_settings,
)
from backend.harness.governance.policy import PolicyEngine


@dataclass(frozen=True)
class ConsultMemoryContext:
    """Bounded, read-only memory snapshot passed into extraction & validation."""

    enabled: bool = True
    doctor_preferences: Optional[str] = None
    patient_history: Optional[str] = None
    prior_allergies: List[str] = field(default_factory=list)
    prior_visit_count: int = 0
    last_visit_date: Optional[str] = None

    def to_ui_summary(self) -> Optional[Dict[str, Any]]:
        if not self.enabled or self.prior_visit_count <= 0:
            return None
        return {
            "visit_count": self.prior_visit_count,
            "last_visit_date": self.last_visit_date,
            "known_allergies": list(self.prior_allergies),
        }


class SQLiteClinicalMemoryStore:
    """SQLite-backed MemoryStore (swappable for PostgresStore/Redis in Phase 2)."""

    def __init__(
        self,
        *,
        db_path: Path = _DB_PATH,
        policy: Optional[PolicyEngine] = None,
    ) -> None:
        self._db_path = db_path
        self._policy = policy or PolicyEngine()

    async def get(self, namespace: str, key: str) -> Optional[Dict[str, Any]]:
        if namespace == "doctor_settings":
            return get_doctor_settings(key, db_path=self._db_path)
        if namespace == "doctor_memory":
            return {"items": list_doctor_memory(key, db_path=self._db_path)}
        if namespace == "patient_visits":
            doctor_id, _, patient_id = key.partition(":")
            if not doctor_id or not patient_id:
                return None
            return {"visits": get_patient_visits(doctor_id, patient_id, db_path=self._db_path)}
        if namespace == "patient_qa":
            doctor_id, _, patient_id = key.partition(":")
            if not doctor_id or not patient_id:
                return None
            return {"messages": list_patient_qa_messages(doctor_id, patient_id, db_path=self._db_path)}
        return None

    async def put(self, namespace: str, key: str, value: Dict[str, Any]) -> None:
        allowed, reason = self._policy.check_memory_write(namespace, value)
        if not allowed:
            raise PermissionError(reason)
        if namespace == "doctor_settings":
            save_doctor_settings(key, value, db_path=self._db_path)
        elif namespace == "patient_qa":
            doctor_id, _, patient_id = key.partition(":")
            if doctor_id and patient_id:
                append_patient_qa_message(
                    doctor_id=doctor_id,
                    patient_id=patient_id,
                    role=str(value.get("role") or "assistant"),
                    content=str(value.get("content") or ""),
                    blocks=value.get("blocks"),
                    db_path=self._db_path,
                )

    async def delete(self, namespace: str, key: str) -> None:
        if namespace == "doctor_memory":
            doctor_id, _, mem_id = key.partition(":")
            if doctor_id and mem_id.isdigit():
                delete_doctor_memory(doctor_id, int(mem_id), db_path=self._db_path)
        elif namespace == "patient_qa":
            doctor_id, _, patient_id = key.partition(":")
            if doctor_id and patient_id:
                clear_patient_qa_messages(doctor_id, patient_id, db_path=self._db_path)

    def load_consult_context(
        self,
        doctor_id: str,
        patient_id: str,
        *,
        max_visits: int = 3,
        max_edits: int = 8,
    ) -> ConsultMemoryContext:
        """Load bounded doctor preferences + approved patient history for a new consult."""
        settings = get_doctor_settings(doctor_id, db_path=self._db_path)
        if not settings.get("use_memory_context", True):
            return ConsultMemoryContext(enabled=False)

        doctor_prefs = format_doctor_preferences(doctor_id, db_path=self._db_path, limit=max_edits)

        if not patient_id or patient_id.strip().upper().startswith("UNKNOWN"):
            return ConsultMemoryContext(enabled=True, doctor_preferences=doctor_prefs)

        visits = get_patient_visits(doctor_id, patient_id, db_path=self._db_path)[:max_visits]
        if not visits:
            return ConsultMemoryContext(enabled=True, doctor_preferences=doctor_prefs)

        known_allergies: List[str] = []
        seen_allergies: set[str] = set()
        history_lines: List[str] = []

        for visit in visits:
            draft = visit.get("draft") or {}
            if not draft.get("doctor_approved", False):
                continue
            date_str = str(visit.get("created_at") or "")[:10]
            for allergy in draft.get("allergies") or []:
                if not isinstance(allergy, dict) or allergy.get("negated", False):
                    continue
                sub = str(allergy.get("substance") or "").strip()
                if sub and sub.lower() not in seen_allergies:
                    seen_allergies.add(sub.lower())
                    known_allergies.append(sub)
            dx = ", ".join(draft.get("provisional_diagnosis") or []) or "—"
            rx = ", ".join(
                str(r.get("drug_name") or "").strip()
                for r in (draft.get("rx_items") or [])
                if str(r.get("drug_name") or "").strip()
            ) or "None"
            history_lines.append(f"- {date_str} | Dx: {dx} | Prior Rx (historical only): {rx}")

        if known_allergies:
            history_lines.insert(0, f"Confirmed active allergies on record: {', '.join(known_allergies)}")

        return ConsultMemoryContext(
            enabled=True,
            doctor_preferences=doctor_prefs,
            patient_history="\n".join(history_lines) if history_lines else None,
            prior_allergies=known_allergies,
            prior_visit_count=len(visits),
            last_visit_date=str(visits[0].get("created_at") or "")[:10] if visits else None,
        )
