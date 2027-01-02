"""Non-blocking post-approval orchestrator & local SQLite patient/settings store.

Runs AFTER doctor sign-off so Print/WhatsApp export is never delayed.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_DB_PATH = Path(__file__).resolve().parent / "doctor_scribe.sqlite"


def _connect(db_path: Path = _DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS approved_visits (
            session_id TEXT PRIMARY KEY,
            doctor_id TEXT NOT NULL,
            patient_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            draft_json TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS doctor_settings (
            doctor_id TEXT PRIMARY KEY,
            settings_json TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS edit_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            category TEXT NOT NULL,
            detail TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS session_logs (
            session_id TEXT PRIMARY KEY,
            doctor_id TEXT NOT NULL,
            patient_id TEXT NOT NULL,
            status TEXT NOT NULL,
            provider TEXT,
            error TEXT,
            draft_json TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS eval_jobs (
            job_id TEXT PRIMARY KEY,
            doctor_id TEXT NOT NULL,
            day TEXT,
            include_judges INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL,
            total_sessions INTEGER NOT NULL DEFAULT 0,
            processed_sessions INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            created_at TEXT NOT NULL,
            finished_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS eval_reports (
            session_id TEXT PRIMARY KEY,
            doctor_id TEXT NOT NULL,
            patient_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            passed INTEGER NOT NULL,
            metrics_json TEXT NOT NULL,
            judges_run INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS patient_qa_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doctor_id TEXT NOT NULL,
            patient_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            blocks_json TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    # Safe migration for existing local SQLite DBs created before draft_json existed.
    cols = {r[1] for r in conn.execute("PRAGMA table_info(session_logs)").fetchall()}
    if "draft_json" not in cols:
        conn.execute("ALTER TABLE session_logs ADD COLUMN draft_json TEXT")
    conn.commit()
    return conn


def classify_edits(raw_draft: Dict[str, Any], approved_draft: Dict[str, Any]) -> List[Dict[str, str]]:
    """Deterministic field diff classifying doctor edits for the feedback loop."""
    events: List[Dict[str, str]] = []
    raw_rx = raw_draft.get("rx_items") or []
    app_rx = approved_draft.get("rx_items") or []

    for idx, app_item in enumerate(app_rx):
        if idx >= len(raw_rx):
            events.append({"category": "factual_error", "detail": f"Added missing drug: {app_item.get('drug_name')}"})
            continue
        raw_item = raw_rx[idx]
        if (raw_item.get("drug_name") or "").strip().lower() != (app_item.get("drug_name") or "").strip().lower():
            events.append(
                {
                    "category": "spelling_brand",
                    "detail": f"'{raw_item.get('drug_name')}' -> '{app_item.get('drug_name')}'",
                }
            )
        if raw_item.get("frequency") != app_item.get("frequency") or raw_item.get("timing") != app_item.get("timing"):
            events.append(
                {
                    "category": "preference_style",
                    "detail": (
                        f"{app_item.get('drug_name')}: "
                        f"{raw_item.get('frequency')}/{raw_item.get('timing')} -> "
                        f"{app_item.get('frequency')}/{app_item.get('timing')}"
                    ),
                }
            )
        if raw_item.get("strength") != app_item.get("strength"):
            events.append(
                {
                    "category": "factual_error",
                    "detail": f"{app_item.get('drug_name')} strength: {raw_item.get('strength')} -> {app_item.get('strength')}",
                }
            )
    return events


def post_approve_orchestrator(
    *,
    session_id: str,
    doctor_id: str,
    patient_id: str,
    raw_draft: Dict[str, Any],
    approved_draft: Dict[str, Any],
    db_path: Path = _DB_PATH,
) -> Dict[str, Any]:
    """Persist approved visit & edit feedback (never stores raw audio)."""
    if not approved_draft.get("doctor_approved", False):
        return {"saved": False, "reason": "doctor_approved must be True"}

    now = datetime.now(timezone.utc).isoformat()
    safe_copy = {k: v for k, v in approved_draft.items() if k not in {"raw_audio", "audio_bytes"}}
    edits = classify_edits(raw_draft, safe_copy)

    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO approved_visits (session_id, doctor_id, patient_id, created_at, draft_json) VALUES (?, ?, ?, ?, ?)",
            (session_id, doctor_id, patient_id, now, json.dumps(safe_copy)),
        )
        for ev in edits:
            conn.execute(
                "INSERT INTO edit_feedback (doctor_id, session_id, category, detail, created_at) VALUES (?, ?, ?, ?, ?)",
                (doctor_id, session_id, ev["category"], ev["detail"], now),
            )
        conn.commit()
    finally:
        conn.close()

    return {"saved": True, "edits_logged": len(edits)}


def list_patients(doctor_id: str, db_path: Path = _DB_PATH) -> List[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT patient_id, COUNT(*) AS visit_count, MAX(created_at) AS last_visit
            FROM approved_visits
            WHERE doctor_id = ?
            GROUP BY patient_id
            ORDER BY last_visit DESC
            """,
            (doctor_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_patient_visits(doctor_id: str, patient_id: str, db_path: Path = _DB_PATH) -> List[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT session_id, created_at, draft_json
            FROM approved_visits
            WHERE doctor_id = ? AND patient_id = ?
            ORDER BY created_at DESC
            """,
            (doctor_id, patient_id),
        ).fetchall()
        return [
            {"session_id": r["session_id"], "created_at": r["created_at"], "draft": json.loads(r["draft_json"])}
            for r in rows
        ]
    finally:
        conn.close()


DEFAULT_DOCTOR_SETTINGS: Dict[str, Any] = {
    "doctor_name": "Dr. Rajesh Sharma",
    "qualifications": "MBBS, MD (General Medicine)",
    "reg_no": "MCI-24680",
    "clinic": "City OPD Clinic, Mumbai",
    "freq_format": "1-0-1",
    "wa_lang": "en",
    "rate_limit_rpm": 2,
    "use_memory_context": True,
    "specialty": "general_practice",
    "consult_template": "general_opd",
    "clinic_formulary": "",
    # Follow-Up Enhancements (per-doctor patient portal defaults)
    "enable_patient_chat": False,
    "portal_link_days": 30,
}


def get_doctor_settings(doctor_id: str, db_path: Path = _DB_PATH) -> Dict[str, Any]:
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT settings_json FROM doctor_settings WHERE doctor_id = ?", (doctor_id,)).fetchone()
        if not row:
            return dict(DEFAULT_DOCTOR_SETTINGS)
        return {**DEFAULT_DOCTOR_SETTINGS, **json.loads(row["settings_json"])}
    finally:
        conn.close()


def save_doctor_settings(doctor_id: str, settings: Dict[str, Any], db_path: Path = _DB_PATH) -> Dict[str, Any]:
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO doctor_settings (doctor_id, settings_json) VALUES (?, ?)",
            (doctor_id, json.dumps(settings)),
        )
        conn.commit()
        return settings
    finally:
        conn.close()


def list_doctor_memory(doctor_id: str, db_path: Path = _DB_PATH) -> List[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, session_id, category, detail, created_at
            FROM edit_feedback
            WHERE doctor_id = ?
            ORDER BY id DESC
            LIMIT 100
            """,
            (doctor_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def delete_doctor_memory(doctor_id: str, memory_id: int, db_path: Path = _DB_PATH) -> bool:
    conn = _connect(db_path)
    try:
        cur = conn.execute("DELETE FROM edit_feedback WHERE doctor_id = ? AND id = ?", (doctor_id, memory_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def get_doctor_keyterms(doctor_id: str, db_path: Path = _DB_PATH) -> List[str]:
    """Return custom clinic formulary brands configured by the doctor for STT keyterms."""
    settings = get_doctor_settings(doctor_id, db_path=db_path)
    raw = str(settings.get("clinic_formulary") or "")
    return [t.strip() for t in raw.replace("\n", ",").split(",") if t.strip()]


def format_doctor_preferences(doctor_id: str, db_path: Path = _DB_PATH, *, limit: int = 15) -> Optional[str]:
    """Build compact per-doctor preferences & learned edit memory for LLM extraction."""
    settings = get_doctor_settings(doctor_id, db_path=db_path)
    lines: List[str] = []
    freq_format = str(settings.get("freq_format") or "").strip()
    if freq_format:
        lines.append(f"Preferred dosing format: {freq_format}")
    tpl = str(settings.get("consult_template") or "general_opd").strip()
    if tpl and tpl != "general_opd":
        lines.append(f"Consultation template: {tpl}")
    formulary = get_doctor_keyterms(doctor_id, db_path=db_path)
    if formulary:
        lines.append(f"Clinic formulary / common brands: {', '.join(formulary[:25])}")
    if settings.get("use_memory_context", True):
        memory = list_doctor_memory(doctor_id, db_path=db_path)[:limit]
        if memory:
            lines.append("Learned corrections & preferences from past sign-offs:")
            for item in memory:
                lines.append(f"- [{item.get('category', 'note')}] {item.get('detail', '')}")
    return "\n".join(lines) if lines else None


def log_session_event(
    *,
    session_id: str,
    doctor_id: str,
    patient_id: str,
    status: str,
    provider: Optional[str] = None,
    error: Optional[str] = None,
    draft: Optional[Dict[str, Any]] = None,
    db_path: Path = _DB_PATH,
) -> None:
    """Record every session outcome (draft / approved / failed / abandoned)."""
    now = datetime.now(timezone.utc).isoformat()
    safe_draft = (
        json.dumps({k: v for k, v in draft.items() if k not in {"raw_audio", "audio_bytes"}})
        if draft
        else None
    )
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO session_logs (session_id, doctor_id, patient_id, status, provider, error, draft_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, doctor_id, patient_id, status, provider, error, safe_draft, now),
        )
        conn.commit()
    finally:
        conn.close()


def list_session_logs(doctor_id: str, day: Optional[str] = None, db_path: Path = _DB_PATH) -> List[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        if day:
            rows = conn.execute(
                "SELECT * FROM session_logs WHERE doctor_id = ? AND created_at LIKE ? ORDER BY created_at DESC LIMIT 200",
                (doctor_id, f"{day}%"),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM session_logs WHERE doctor_id = ? ORDER BY created_at DESC LIMIT 200",
                (doctor_id,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_session_detail(session_id: str, db_path: Path = _DB_PATH) -> Optional[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        log_row = conn.execute("SELECT * FROM session_logs WHERE session_id = ?", (session_id,)).fetchone()
        visit_row = conn.execute("SELECT * FROM approved_visits WHERE session_id = ?", (session_id,)).fetchone()
        if not log_row and not visit_row:
            return None
        draft = None
        if visit_row:
            draft = json.loads(visit_row["draft_json"])
        elif log_row and log_row["draft_json"]:
            draft = json.loads(log_row["draft_json"])
        log_dict = dict(log_row) if log_row else None
        if log_dict:
            log_dict.pop("draft_json", None)
        return {"log": log_dict, "draft": draft}
    finally:
        conn.close()


def create_eval_job(
    *,
    job_id: str,
    doctor_id: str,
    day: Optional[str] = None,
    include_judges: bool = True,
    db_path: Path = _DB_PATH,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO eval_jobs (job_id, doctor_id, day, include_judges, status, total_sessions, processed_sessions, created_at)
            VALUES (?, ?, ?, ?, 'queued', 0, 0, ?)
            """,
            (job_id, doctor_id, day, 1 if include_judges else 0, now),
        )
        conn.commit()
    finally:
        conn.close()
    return {"job_id": job_id, "doctor_id": doctor_id, "day": day, "include_judges": include_judges, "status": "queued"}


def update_eval_job(
    job_id: str,
    *,
    status: Optional[str] = None,
    total_sessions: Optional[int] = None,
    processed_sessions: Optional[int] = None,
    error: Optional[str] = None,
    finished: bool = False,
    db_path: Path = _DB_PATH,
) -> None:
    now = datetime.now(timezone.utc).isoformat() if finished else None
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT * FROM eval_jobs WHERE job_id = ?", (job_id,)).fetchone()
        if not row:
            return
        conn.execute(
            """
            UPDATE eval_jobs
            SET status = ?, total_sessions = ?, processed_sessions = ?, error = ?, finished_at = COALESCE(?, finished_at)
            WHERE job_id = ?
            """,
            (
                status if status is not None else row["status"],
                total_sessions if total_sessions is not None else row["total_sessions"],
                processed_sessions if processed_sessions is not None else row["processed_sessions"],
                error if error is not None else row["error"],
                now,
                job_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_eval_job(job_id: str, db_path: Path = _DB_PATH) -> Optional[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT * FROM eval_jobs WHERE job_id = ?", (job_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["include_judges"] = bool(d.get("include_judges"))
        return d
    finally:
        conn.close()


def get_latest_eval_job(doctor_id: str, db_path: Path = _DB_PATH) -> Optional[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM eval_jobs WHERE doctor_id = ? ORDER BY created_at DESC LIMIT 1",
            (doctor_id,),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["include_judges"] = bool(d.get("include_judges"))
        return d
    finally:
        conn.close()


def save_eval_report(
    *,
    session_id: str,
    doctor_id: str,
    patient_id: str,
    created_at: str,
    passed: bool,
    metrics: Dict[str, Any],
    judges_run: bool,
    db_path: Path = _DB_PATH,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO eval_reports (session_id, doctor_id, patient_id, created_at, passed, metrics_json, judges_run, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, doctor_id, patient_id, created_at, 1 if passed else 0, json.dumps(metrics), 1 if judges_run else 0, now),
        )
        conn.commit()
    finally:
        conn.close()


def list_eval_reports(doctor_id: str, db_path: Path = _DB_PATH) -> Dict[str, Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM eval_reports WHERE doctor_id = ?",
            (doctor_id,),
        ).fetchall()
        out: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            out[r["session_id"]] = {
                "passed": bool(r["passed"]),
                "metrics": json.loads(r["metrics_json"]),
                "judges_run": bool(r["judges_run"]),
                "updated_at": r["updated_at"],
            }
        return out
    finally:
        conn.close()


def append_patient_qa_message(
    *,
    doctor_id: str,
    patient_id: str,
    role: str,
    content: str,
    blocks: Optional[List[Dict[str, Any]]] = None,
    db_path: Path = _DB_PATH,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO patient_qa_history (doctor_id, patient_id, role, content, blocks_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (doctor_id, patient_id, role, content, json.dumps(blocks) if blocks else None, now),
        )
        conn.commit()
    finally:
        conn.close()


def list_patient_qa_messages(
    doctor_id: str,
    patient_id: str,
    *,
    limit: int = 30,
    db_path: Path = _DB_PATH,
) -> List[Dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, role, content, blocks_json, created_at
            FROM patient_qa_history
            WHERE doctor_id = ? AND patient_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (doctor_id, patient_id, limit),
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in reversed(rows):
            out.append(
                {
                    "id": r["id"],
                    "role": r["role"],
                    "text": r["content"],
                    "blocks": json.loads(r["blocks_json"]) if r["blocks_json"] else None,
                    "created_at": r["created_at"],
                }
            )
        return out
    finally:
        conn.close()


def clear_patient_qa_messages(doctor_id: str, patient_id: str, db_path: Path = _DB_PATH) -> int:
    conn = _connect(db_path)
    try:
        cur = conn.execute(
            "DELETE FROM patient_qa_history WHERE doctor_id = ? AND patient_id = ?",
            (doctor_id, patient_id),
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()
