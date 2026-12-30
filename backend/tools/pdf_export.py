"""Modern Indian OPD & Agentic Clinical Prescription A4 PDF generator.

Uses PyMuPDF (`pymupdf`) `insert_htmlbox` to compile a clean, NMC-compliant,
generic-first A4 vector PDF. Never imports backend.harness.*.
"""
from __future__ import annotations

import html
from datetime import datetime, timezone
from typing import Any, Dict, List

import pymupdf  # type: ignore


def _esc(val: Any) -> str:
    return html.escape(str(val or "").strip())


def build_prescription_pdf(
    draft: Dict[str, Any],
    settings: Dict[str, Any] | None = None,
    *,
    session_id: str = "",
    patient_id: str = "",
) -> bytes:
    """Render an approved EncounterDraft into a modern A4 clinical Rx PDF."""
    cfg = settings or {}
    p_info = draft.get("patient_info") or {}
    vitals = draft.get("vitals") or {}
    pid = patient_id or str(draft.get("patient_id") or "PAT-DEMO-001")
    sid = session_id or str(draft.get("session_id") or "ses_opd")
    today = datetime.now(timezone.utc).strftime("%d %b %Y")

    doc_name = _esc(cfg.get("doctor_name") or "Dr. Rajesh Sharma")
    quals = _esc(cfg.get("qualifications") or "MBBS, MD (General Medicine)")
    reg_no = _esc(cfg.get("reg_no") or "MCI-24680")
    clinic = _esc(cfg.get("clinic") or "City OPD Clinic, Mumbai")

    bp_val = (
        f"{vitals['bp_systolic']}/{vitals['bp_diastolic']} mmHg"
        if vitals.get("bp_systolic") and vitals.get("bp_diastolic")
        else (_esc(vitals.get("bp")) or "—")
    )
    pulse_val = f"{_esc(vitals.get('pulse'))} bpm" if vitals.get("pulse") else "—"
    temp_val = _esc(vitals.get("temp")) or "—"
    spo2_val = f"{_esc(vitals.get('spo2'))}%" if vitals.get("spo2") else "—"

    allergies = draft.get("allergies") or []
    allergy_text = (
        ", ".join(
            f"{_esc(a.get('substance'))}{' (none reported)' if a.get('negated') else ''}"
            for a in allergies
            if isinstance(a, dict)
        )
        or "None reported"
    )
    complaints = (
        ", ".join(
            f"{_esc(c.get('symptom'))} ({_esc(c.get('duration'))})" if c.get("duration") else _esc(c.get("symptom"))
            for c in (draft.get("chief_complaints") or [])
            if isinstance(c, dict)
        )
        or "—"
    )
    dx = ", ".join(_esc(d) for d in (draft.get("provisional_diagnosis") or [])) or "—"

    rx_rows: List[str] = []
    for idx, item in enumerate(draft.get("rx_items") or [], start=1):
        generic = _esc(item.get("generic_name") or "UNVERIFIED GENERIC")
        brand = _esc(item.get("drug_name") or "")
        rx_rows.append(
            f"""
            <tr>
              <td>{idx}</td>
              <td><strong>{generic}</strong><br/><span class="brand">{brand}</span></td>
              <td>{_esc(item.get('strength') or '—')}</td>
              <td>{_esc(item.get('frequency') or '—')}</td>
              <td>{_esc(item.get('timing') or '—')}</td>
              <td>{_esc(item.get('duration') or '—')}</td>
              <td>{_esc(item.get('notes') or '—')}</td>
              <td><strong>{_esc(item.get('total_quantity') or '—')}</strong></td>
            </tr>
            """
        )
    if not rx_rows:
        rx_rows.append('<tr><td colspan="8" class="muted">No medications prescribed in this consult.</td></tr>')

    advice_html = "; ".join(_esc(a) for a in (draft.get("advice") or [])) or "—"
    follow_up_html = _esc(draft.get("follow_up") or "—")
    red_flags = draft.get("red_flags") or []
    red_flags_html = (
        f'<div class="redflags"><strong>Red Flags (Urgent Revisit):</strong> {"; ".join(_esc(r) for r in red_flags)}</div>'
        if red_flags
        else ""
    )

    body_html = f"""
    <style>
      body {{ font-family: Helvetica, Arial, sans-serif; color: #0f172a; font-size: 10pt; line-height: 1.4; }}
      .header {{ border-bottom: 2px solid #0f766e; padding-bottom: 8px; margin-bottom: 10px; }}
      .doc-name {{ font-size: 15pt; font-weight: bold; color: #0f766e; margin: 0; }}
      .doc-meta {{ font-size: 8.5pt; color: #475569; margin-top: 2px; }}
      .strip {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 7px 10px; margin-bottom: 8px; font-size: 9pt; }}
      .allergy {{ background: #fef3c7; border-left: 4px solid #d97706; padding: 6px 10px; margin-bottom: 8px; font-size: 9pt; font-weight: bold; }}
      .clinical {{ margin-bottom: 10px; font-size: 9pt; }}
      .rx-title {{ font-size: 12pt; font-weight: bold; color: #0f766e; margin: 8px 0 4px; }}
      table {{ width: 100%; border-collapse: collapse; font-size: 8.5pt; margin-bottom: 10px; }}
      th {{ background: #f0fdfa; color: #115e59; border-bottom: 1.5px solid #0f766e; padding: 5px 4px; text-align: left; }}
      td {{ border-bottom: 1px solid #e2e8f0; padding: 5px 4px; vertical-align: top; }}
      .brand {{ color: #475569; font-size: 8pt; }}
      .redflags {{ background: #fef2f2; border-left: 3px solid #dc2626; padding: 5px 8px; margin-top: 6px; font-size: 8.5pt; color: #991b1b; }}
      .footer {{ margin-top: 18px; border-top: 1px solid #cbd5e1; padding-top: 8px; font-size: 8pt; color: #64748b; }}
      .sig {{ text-align: right; font-size: 9pt; color: #0f172a; margin-top: 14px; font-weight: bold; }}
    </style>
    <div class="header">
      <div class="doc-name">{doc_name}</div>
      <div class="doc-meta">{quals} &nbsp;|&nbsp; Reg. No: {reg_no} &nbsp;|&nbsp; {clinic}</div>
      <div class="doc-meta">Date: {today} &nbsp;|&nbsp; Visit ID: {_esc(sid)} &nbsp;|&nbsp; Patient ID: {_esc(pid)}</div>
    </div>
    <div class="strip">
      <strong>Patient:</strong> {_esc(p_info.get('name') or pid)} &nbsp;&nbsp;
      <strong>Age/Sex:</strong> {_esc(p_info.get('age') or '—')} / {_esc(p_info.get('sex') or '—')} &nbsp;&nbsp;
      <strong>Weight:</strong> {_esc(p_info.get('weight_kg') or '—')} kg<br/>
      <strong>Vitals:</strong> BP {bp_val} &nbsp;|&nbsp; Pulse {pulse_val} &nbsp;|&nbsp; Temp {temp_val} &nbsp;|&nbsp; SpO2 {spo2_val}
    </div>
    <div class="allergy">Allergies: {allergy_text}</div>
    <div class="clinical">
      <div><strong>Chief Complaints:</strong> {complaints}</div>
      <div><strong>Provisional Diagnosis:</strong> {dx}</div>
    </div>
    <div class="rx-title">&#8478; Prescription (Generic-First · Rule 65)</div>
    <table>
      <thead>
        <tr>
          <th>#</th><th>Generic Salt &amp; Brand</th><th>Strength</th><th>Freq</th>
          <th>Timing</th><th>Duration</th><th>Notes / Instructions</th><th>Total Qty</th>
        </tr>
      </thead>
      <tbody>{"".join(rx_rows)}</tbody>
    </table>
    <div class="clinical">
      <div><strong>Advice:</strong> {advice_html}</div>
      <div><strong>Follow-up:</strong> {follow_up_html}</div>
      {red_flags_html}
    </div>
    <div class="sig">Signed Off Electronically: {doc_name} ({reg_no})</div>
    <div class="footer">
      Doctor Scribe · Grounded Clinical Note · Verified by {doc_name} on {today} (Session {_esc(sid)})
    </div>
    """

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_htmlbox(pymupdf.Rect(34, 30, 561, 812), body_html)
    return doc.tobytes()
