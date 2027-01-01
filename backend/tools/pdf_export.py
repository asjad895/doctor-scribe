"""Modern Indian OPD & Agentic Clinical Prescription A4 PDF generator.

Uses PyMuPDF (`pymupdf`) `insert_htmlbox` to compile a clean, NMC-compliant,
generic-first A4 vector PDF synced with doctor `template_sections` and `template_footer`.
Never imports backend.harness.*.
"""
from __future__ import annotations

import html
from datetime import datetime, timezone
from typing import Any, Dict, List

import pymupdf  # type: ignore


def _esc(val: Any) -> str:
    return html.escape(str(val or "").strip())


def _resolve_template_sections(cfg: Dict[str, Any]) -> Dict[str, bool]:
    tpl_key = str(cfg.get("consult_template") or "general_opd").strip().lower()
    spec_key = str(cfg.get("specialty") or "general_practice").strip().lower()
    defaults = {
        "allergy": True,
        "vitals": True,
        "weight": tpl_key == "pediatric" or spec_key == "pediatrics",
        "notes": True,
        "advice": True,
        "red_flags": True,
    }
    overrides = cfg.get("template_sections") or {}
    if isinstance(overrides, dict):
        for k in defaults:
            if k in overrides:
                defaults[k] = bool(overrides[k])
    return defaults


def build_prescription_pdf(
    draft: Dict[str, Any],
    settings: Dict[str, Any] | None = None,
    *,
    session_id: str = "",
    patient_id: str = "",
) -> bytes:
    """Render an approved EncounterDraft into a modern A4 clinical Rx PDF."""
    cfg = settings or {}
    sections = _resolve_template_sections(cfg)
    p_info = draft.get("patient_info") or {}
    vitals = draft.get("vitals") or {}
    pid = patient_id or str(draft.get("patient_id") or "PAT-DEMO-001")
    sid = session_id or str(draft.get("session_id") or "ses_opd")
    today = datetime.now(timezone.utc).strftime("%d %b %Y")

    doc_name = _esc(cfg.get("doctor_name") or "Dr. Rajesh Sharma")
    quals = _esc(cfg.get("qualifications") or "MBBS, MD (General Medicine)")
    reg_no = _esc(cfg.get("reg_no") or "MCI-24680")
    clinic = _esc(cfg.get("clinic") or "City OPD Clinic, Mumbai")
    tpl_label = _esc(str(cfg.get("consult_template") or "general_opd").replace("_", " ").title())
    spec_label = _esc(str(cfg.get("specialty") or "general_practice").replace("_", " ").title())
    tpl_footer = _esc(cfg.get("template_footer") or "")

    bp_val = (
        f"{vitals['bp_systolic']}/{vitals['bp_diastolic']} mmHg"
        if vitals.get("bp_systolic") and vitals.get("bp_diastolic")
        else (_esc(vitals.get("bp")) or "—")
    )
    pulse_val = f"{_esc(vitals.get('pulse'))} bpm" if vitals.get("pulse") else "—"
    temp_val = _esc(vitals.get("temp")) or "—"
    spo2_val = f"{_esc(vitals.get('spo2'))}%" if vitals.get("spo2") else "—"

    allergies = [a for a in (draft.get("allergies") or []) if isinstance(a, dict)]
    has_active_allergy = any(not a.get("negated") for a in allergies)
    allergy_text = (
        ", ".join(
            f"{_esc(a.get('substance'))}{' (none reported)' if a.get('negated') else ' (ACTIVE)'}"
            for a in allergies
        )
        or "None reported"
    )
    # Safety guard: always print active allergies even if doctor toggled the banner off.
    show_allergy = sections["allergy"] or has_active_allergy
    allergy_cls = "allergy allergy-active" if has_active_allergy else "allergy"
    allergy_html = f'<div class="{allergy_cls}">Allergies: {allergy_text}</div>' if show_allergy else ""

    weight_val = p_info.get("weight_kg")
    weight_html = (
        f' &nbsp;&nbsp; <strong>Weight:</strong> {_esc(weight_val) if weight_val else "—"} kg'
        if (sections["weight"] or weight_val)
        else ""
    )
    vitals_html = (
        f'<br/><strong>Vitals:</strong> BP {bp_val} &nbsp;|&nbsp; Pulse {pulse_val} &nbsp;|&nbsp; Temp {temp_val} &nbsp;|&nbsp; SpO2 {spo2_val}'
        if sections["vitals"]
        else ""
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

    show_notes = sections["notes"]
    notes_th = "<th>Notes / Instructions</th>" if show_notes else ""
    col_span = 8 if show_notes else 7

    rx_rows: List[str] = []
    for idx, item in enumerate(draft.get("rx_items") or [], start=1):
        generic = _esc(item.get("generic_name") or "UNVERIFIED GENERIC")
        brand = _esc(item.get("drug_name") or "")
        notes_td = f"<td>{_esc(item.get('notes') or '—')}</td>" if show_notes else ""
        rx_rows.append(
            f"""
            <tr>
              <td>{idx}</td>
              <td><strong>{generic}</strong><br/><span class="brand">{brand}</span></td>
              <td>{_esc(item.get('strength') or '—')}</td>
              <td>{_esc(item.get('frequency') or '—')}</td>
              <td>{_esc(item.get('timing') or '—')}</td>
              <td>{_esc(item.get('duration') or '—')}</td>
              {notes_td}
              <td class="num"><strong>{_esc(item.get('total_quantity') or '—')}</strong></td>
            </tr>
            """
        )
    if not rx_rows:
        rx_rows.append(
            f'<tr><td colspan="{col_span}" class="muted">No medications prescribed in this consult.</td></tr>'
        )

    advice_parts = [_esc(a) for a in (draft.get("advice") or []) if str(a or "").strip()]
    if tpl_footer and tpl_footer not in advice_parts:
        advice_parts.append(tpl_footer)
    advice_html = "; ".join(advice_parts) or "—"
    follow_up_html = _esc(draft.get("follow_up") or "—")

    advice_block_html = (
        f"""
        <div><strong>Advice:</strong> {advice_html}</div>
        <div><strong>Follow-up:</strong> {follow_up_html}</div>
        """
        if sections["advice"]
        else (f'<div class="tpl-footer">{tpl_footer}</div>' if tpl_footer else "")
    )

    red_flags = draft.get("red_flags") or []
    red_flags_html = (
        f'<div class="redflags"><strong>Red Flags (Urgent Revisit):</strong> {"; ".join(_esc(r) for r in red_flags)}</div>'
        if (sections["red_flags"] and red_flags)
        else ""
    )

    body_html = f"""
    <style>
      body {{ font-family: "Nirmala UI", "Noto Sans Devanagari", "Kohinoor Devanagari", Helvetica, Arial, sans-serif; color: #0f172a; font-size: 10pt; line-height: 1.4; }}
      .header {{ border-bottom: 2px solid #0f766e; padding-bottom: 8px; margin-bottom: 10px; }}
      .doc-name {{ font-size: 15pt; font-weight: bold; color: #0f766e; margin: 0; }}
      .doc-meta {{ font-size: 8.5pt; color: #475569; margin-top: 2px; }}
      .strip {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 7px 10px; margin-bottom: 8px; font-size: 9pt; }}
      .allergy {{ background: #fef3c7; border-left: 4px solid #d97706; padding: 6px 10px; margin-bottom: 8px; font-size: 9pt; font-weight: bold; }}
      .allergy-active {{ background: #fee2e2; border-left: 4px solid #dc2626; color: #991b1b; }}
      .clinical {{ margin-bottom: 10px; font-size: 9pt; }}
      .rx-title {{ font-size: 12pt; font-weight: bold; color: #0f766e; margin: 8px 0 4px; }}
      table {{ width: 100%; border-collapse: collapse; font-size: 8.5pt; margin-bottom: 10px; }}
      th {{ background: #f0fdfa; color: #115e59; border-bottom: 1.5px solid #0f766e; padding: 5px 4px; text-align: left; }}
      td {{ border-bottom: 1px solid #e2e8f0; padding: 5px 4px; vertical-align: top; }}
      .brand {{ color: #475569; font-size: 8pt; }}
      .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
      .muted {{ color: #64748b; font-style: italic; }}
      .tpl-footer {{ color: #334155; font-size: 8.5pt; margin-top: 4px; }}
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
      <strong>Age/Sex:</strong> {_esc(p_info.get('age') or '—')} / {_esc(p_info.get('sex') or '—')}{weight_html}{vitals_html}
    </div>
    {allergy_html}
    <div class="clinical">
      <div><strong>Chief Complaints:</strong> {complaints}</div>
      <div><strong>Provisional Diagnosis:</strong> {dx}</div>
    </div>
    <div class="rx-title">&#8478; Prescription (Generic-First · Rule 65)</div>
    <table>
      <thead>
        <tr>
          <th>#</th><th>Generic Salt &amp; Brand</th><th>Strength</th><th>Freq</th>
          <th>Timing</th><th>Duration</th>{notes_th}<th class="num">Total Qty</th>
        </tr>
      </thead>
      <tbody>{"".join(rx_rows)}</tbody>
    </table>
    <div class="clinical">
      {advice_block_html}
      {red_flags_html}
    </div>
    <div class="sig">Signed Off Electronically: {doc_name} ({reg_no})</div>
    <div class="footer">
      Doctor Scribe · Grounded Clinical Note · {spec_label} · {tpl_label} Template · Verified by {doc_name} on {today} (Session {_esc(sid)})
    </div>
    """

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    # scale_low allows long multi-med prescriptions to fit cleanly without silent clipping.
    page.insert_htmlbox(pymupdf.Rect(34, 30, 561, 812), body_html, scale_low=0.6)
    return doc.tobytes()
