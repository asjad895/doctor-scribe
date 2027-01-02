import React, { useState } from "react";
import { Building2, CheckCircle2, Eye, FileText, KeyRound, Save, Settings, Shield, Trash2 } from "lucide-react";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui/card";
import { Input } from "./ui/input";
import { cn } from "../lib/utils";

const TEMPLATE_SECTION_TOGGLES = [
  ["allergy", "Allergy Banner"],
  ["vitals", "Vitals Strip"],
  ["weight", "Weight (kg) Chip"],
  ["notes", "Per-Medicine Notes"],
  ["advice", "Advice & Follow-up"],
  ["red_flags", "Red Flags"],
];

export default function SettingsStudio({
  settings,
  setSettings,
  savedMsg,
  saveSettings,
  apiKeyInput,
  setApiKeyInput,
  setStoredApiKey,
  setShowTemplateModal,
  memoryItems,
  deleteMemory,
  SPECIALTY_META,
  CONSULT_TEMPLATES,
}) {
  const [settingsSubTab, setSettingsSubTab] = useState("profile");

  const activeTplKey = settings.consult_template || "general_opd";
  const tpl = CONSULT_TEMPLATES[activeTplKey] || CONSULT_TEMPLATES.general_opd;
  const activeSpecKey = settings.specialty || "general_practice";
  const spec = SPECIALTY_META[activeSpecKey] || SPECIALTY_META.general_practice;
  const defaultSections = {
    allergy: true,
    vitals: true,
    weight: activeTplKey === "pediatric" || activeSpecKey === "pediatrics",
    notes: true,
    advice: true,
    red_flags: true,
  };
  const secState = { ...defaultSections, ...(settings.template_sections || {}) };
  const toggleSec = (key) =>
    setSettings({
      ...settings,
      template_sections: { ...secState, [key]: !secState[key] },
    });

  return (
    <div className="flex flex-col gap-4 no-print">
      {/* Top Bar */}
      <Card>
        <CardHeader className="items-center">
          <div>
            <CardTitle className="flex items-center gap-2 text-lg">
              <Settings className="h-5 w-5 text-[var(--primary)]" />
              Clinic &amp; Scribe Settings
            </CardTitle>
            <CardDescription>
              Configure letterhead, specialty safety rules, editable Rx templates, and agent memory.
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            {savedMsg && (
              <Badge variant="success" role="status" aria-live="polite">
                <CheckCircle2 className="h-3 w-3" />
                {savedMsg}
              </Badge>
            )}
            <Button onClick={saveSettings}>
              <Save className="h-4 w-4" />
              Save Settings
            </Button>
          </div>
        </CardHeader>
      </Card>

      {/* Sub-Tabs */}
      <div className="flex gap-1.5 overflow-x-auto pb-1">
        {[
          { id: "profile", label: "Profile & Clinic", icon: Building2 },
          { id: "templates", label: "Specialty & Editable Templates", icon: FileText },
          { id: "memory", label: `Dosing, Formulary & Memory (${memoryItems.length})`, icon: Shield },
        ].map((st) => {
          const Icon = st.icon;
          const active = settingsSubTab === st.id;
          return (
            <Button
              key={st.id}
              variant={active ? "default" : "secondary"}
              size="sm"
              onClick={() => setSettingsSubTab(st.id)}
            >
              <Icon className="h-3.5 w-3.5" />
              {st.label}
            </Button>
          );
        })}
      </div>

      {/* PROFILE & CLINIC */}
      {settingsSubTab === "profile" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Doctor Profile &amp; Clinic Defaults</CardTitle>
                <CardDescription>Printed automatically on A4 prescriptions and PDF exports.</CardDescription>
              </div>
            </CardHeader>
            <CardContent className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                Doctor Name
                <Input
                  autoComplete="off"
                  value={settings.doctor_name}
                  onChange={(e) => setSettings({ ...settings, doctor_name: e.target.value })}
                  placeholder="Dr. Rajesh Sharma"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                Qualifications
                <Input
                  autoComplete="off"
                  value={settings.qualifications}
                  onChange={(e) => setSettings({ ...settings, qualifications: e.target.value })}
                  placeholder="MBBS, MD (Medicine)"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                NMC / State Council Reg No.
                <Input
                  autoComplete="off"
                  spellCheck={false}
                  value={settings.reg_no}
                  onChange={(e) => setSettings({ ...settings, reg_no: e.target.value })}
                  placeholder="MCI-12345"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                Clinic Name &amp; Address
                <Input
                  autoComplete="off"
                  value={settings.clinic}
                  onChange={(e) => setSettings({ ...settings, clinic: e.target.value })}
                  placeholder="City OPD Clinic, Mumbai"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)] sm:col-span-2">
                <span className="inline-flex items-center gap-1.5">
                  <KeyRound className="h-3.5 w-3.5 text-[var(--primary)]" />
                  API Access Key (Optional)
                </span>
                <Input
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  value={apiKeyInput}
                  onChange={(e) => {
                    setApiKeyInput(e.target.value);
                    setStoredApiKey(e.target.value);
                  }}
                  placeholder="Leave blank if DOCTOR_SCRIBE_API_KEY is unset"
                />
              </label>
            </CardContent>
          </Card>

          <Card className="rx-paper-preview">
            <CardHeader>
              <CardTitle>A4 Letterhead Preview</CardTitle>
              <Badge>Print Header</Badge>
            </CardHeader>
            <CardContent>
              <div className="letterhead-box">
                <div className="lh-name">{settings.doctor_name || "Dr. Rajesh Sharma"}</div>
                <div className="lh-meta">
                  {[settings.qualifications, settings.reg_no].filter(Boolean).join(" · ") || "MBBS, MD · MCI-24680"}
                </div>
                <div className="lh-clinic">{settings.clinic || "City OPD Clinic, Mumbai"}</div>
              </div>
              <p className="mt-3 mb-0 text-xs text-[var(--muted)]">
                This header appears automatically at the top of printed A4 prescriptions and downloaded PDFs.
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* SPECIALTY & TEMPLATES */}
      {settingsSubTab === "templates" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Specialty Pack &amp; Editable Template</CardTitle>
                <CardDescription>Toggle which sections appear on drafts and exported A4 PDFs.</CardDescription>
              </div>
              <Button variant="outline" size="sm" onClick={() => setShowTemplateModal(true)}>
                <Eye className="h-3.5 w-3.5" />
                Full Drawer
              </Button>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                  Active Specialty Pack
                  <select
                    value={activeSpecKey}
                    onChange={(e) => setSettings({ ...settings, specialty: e.target.value })}
                  >
                    {Object.entries(SPECIALTY_META).map(([key, meta]) => (
                      <option key={key} value={key}>{meta.label}</option>
                    ))}
                  </select>
                </label>
                <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                  Consultation Template
                  <select
                    value={activeTplKey}
                    onChange={(e) => setSettings({ ...settings, consult_template: e.target.value })}
                  >
                    {Object.entries(CONSULT_TEMPLATES).map(([key, meta]) => (
                      <option key={key} value={key}>{meta.label}</option>
                    ))}
                  </select>
                </label>
              </div>

              <div className="rounded-xl border border-[var(--primary-border)] bg-[var(--primary-soft)] p-3 text-xs text-[var(--text)]">
                <strong className="text-[var(--primary)]">Active Guardrail ({spec.label}):</strong> {spec.rule}
              </div>

              <p className="m-0 text-xs text-[var(--muted)]">{tpl.summary}</p>

              <div>
                <div className="mb-2 text-xs font-bold uppercase tracking-wider text-[var(--muted)]">
                  Visible Template Sections (Synced to PDF Export)
                </div>
                <div className="flex flex-wrap gap-2">
                  {TEMPLATE_SECTION_TOGGLES.map(([key, label]) => {
                    const on = Boolean(secState[key]);
                    return (
                      <button
                        key={key}
                        type="button"
                        onClick={() => toggleSec(key)}
                        className={cn(
                          "rounded-full border px-3 py-1.5 text-xs font-semibold transition-[border-color,background-color,color] cursor-pointer",
                          on
                            ? "border-[var(--primary)] bg-[var(--primary-soft)] text-[var(--primary)]"
                            : "border-[var(--border)] bg-[var(--surface-subtle)] text-[var(--muted)] hover:border-[var(--primary-border)]"
                        )}
                      >
                        {on ? "✓ " : "+ "}
                        {label}
                      </button>
                    );
                  })}
                </div>
                {!secState.allergy && (
                  <p className="mt-2 mb-0 text-[11px] font-medium text-[var(--warning)]">
                    Safety note: active (non-negated) allergies always appear on exported PDFs.
                  </p>
                )}
              </div>

              <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                Default Template Advice / Footer Note
                <Input
                  value={settings.template_footer || ""}
                  onChange={(e) => setSettings({ ...settings, template_footer: e.target.value })}
                  placeholder="e.g. Drink plenty of warm fluids. Review if fever persists > 3 days."
                />
              </label>
            </CardContent>
          </Card>

          <Card className="rx-paper-preview">
            <CardHeader>
              <div>
                <CardTitle>Live A4 Rx Preview</CardTitle>
                <CardDescription>Matches your exported PDF layout &amp; section toggles.</CardDescription>
              </div>
              <Badge variant="success">{tpl.label}</Badge>
            </CardHeader>
            <CardContent className="flex flex-col gap-2.5">
              <div className="letterhead-box" style={{ border: "none", paddingBottom: 4 }}>
                <div className="lh-name">{settings.doctor_name || "Dr. Rajesh Sharma"}</div>
                <div className="lh-meta">
                  {[settings.qualifications, settings.reg_no].filter(Boolean).join(" · ") || "MBBS, MD · MCI-24680"}
                </div>
                <div className="lh-clinic">{settings.clinic || "City OPD Clinic, Mumbai"}</div>
              </div>
              <div className="rx-sheet-meta">
                <span>Date: {new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" })}</span>
                <span>Visit: ses_preview</span>
                <span>ID: PAT-DEMO-001</span>
              </div>

              <div className="patient-strip">
                <div className="info-chip"><span>Patient</span><strong>Aarav</strong></div>
                <div className="info-chip"><span>Age</span><strong>{activeTplKey === "pediatric" ? "6 yr" : "34 yr"}</strong></div>
                {secState.weight && <div className="info-chip"><span>Weight</span><strong className="tabular-nums">20 kg</strong></div>}
              </div>

              {secState.allergy && (
                <div className="allergy-banner">Allergies: Penicillin (none reported)</div>
              )}

              {secState.vitals && (
                <div className="clinical-grid">
                  <div className="vital-tile"><div className="vital-label">BP</div><div className="vital-value tabular-nums">{activeSpecKey === "cardiology" ? "138/86" : "120/80"}</div></div>
                  <div className="vital-tile"><div className="vital-label">Pulse</div><div className="vital-value tabular-nums">78 bpm</div></div>
                  <div className="vital-tile"><div className="vital-label">Temp</div><div className="vital-value tabular-nums">100.4 F</div></div>
                  <div className="vital-tile"><div className="vital-label">SpO2</div><div className="vital-value tabular-nums">98%</div></div>
                </div>
              )}

              <div className="rx-sheet-heading">&#8478; Prescription (Generic-First · Rule 65)</div>
              <table className="rx-table">
                <thead>
                  <tr>
                    <th>Generic Salt / Brand</th>
                    <th>Freq</th>
                    {secState.notes && <th>Notes</th>}
                    <th className="rx-num">Qty</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>
                      <strong className="generic-name" style={{ display: "block" }}>PARACETAMOL</strong>
                      <span className="muted" style={{ fontSize: "0.74rem" }}>{activeTplKey === "pediatric" ? "Crocin 500" : "Dolo 650"}</span>
                    </td>
                    <td className="tabular-nums">{settings.freq_format || "1-0-1"} · 3d</td>
                    {secState.notes && <td className="muted">{activeTplKey === "pediatric" ? "half tab if fever" : "after food"}</td>}
                    <td className="rx-num"><strong>{activeTplKey === "pediatric" ? "3 tabs" : "6 tabs"}</strong></td>
                  </tr>
                </tbody>
              </table>

              {secState.advice ? (
                <div className="meta-row text-xs">
                  <div><strong>Advice:</strong> {settings.template_footer || tpl.sample.advice}</div>
                </div>
              ) : settings.template_footer ? (
                <div className="text-xs text-[var(--muted)]">{settings.template_footer}</div>
              ) : null}

              {secState.red_flags && (
                <div className="red-flags-row text-xs">
                  <strong>Red Flags:</strong> Agar saans tez chale toh turant aana.
                </div>
              )}

              <div className="rx-sheet-sig">
                Signed Off Electronically: {settings.doctor_name || "Dr. Rajesh Sharma"} ({settings.reg_no || "MCI-24680"})
              </div>
              <div className="rx-sheet-footer">
                Doctor Scribe · {spec.label} · {tpl.label} Template
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* DOSING, FORMULARY & MEMORY */}
      {settingsSubTab === "memory" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Dosing, Formulary &amp; Context</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3.5">
              <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                Default Dosing Format
                <select
                  value={settings.freq_format}
                  onChange={(e) => setSettings({ ...settings, freq_format: e.target.value })}
                >
                  <option value="1-0-1">1-0-1 (Numeric)</option>
                  <option value="BD">BD / OD / TDS</option>
                </select>
              </label>
              <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                WhatsApp Language
                <select
                  value={settings.wa_lang}
                  onChange={(e) => setSettings({ ...settings, wa_lang: e.target.value })}
                >
                  <option value="en">English</option>
                  <option value="hinglish">Hinglish</option>
                </select>
              </label>
              <label className="flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                Clinic Formulary / Common Brands
                <Input
                  value={settings.clinic_formulary || ""}
                  onChange={(e) => setSettings({ ...settings, clinic_formulary: e.target.value })}
                  placeholder="e.g. Dolo 650, Pan-D, Crocin 500, Montair LC"
                />
              </label>
              <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-2.5 text-xs font-medium text-[var(--text)]">
                <input
                  type="checkbox"
                  checked={settings.use_memory_context !== false}
                  onChange={(e) => setSettings({ ...settings, use_memory_context: e.target.checked })}
                />
                <span>Use saved doctor preferences &amp; prior patient history during drafting</span>
              </label>
              <div className="mt-1 border-t border-[var(--border)] pt-3">
                <div className="mb-2 text-[11px] font-bold uppercase tracking-wider text-[var(--muted)]">
                  Follow-Up Enhancements (Patient Portal)
                </div>
                <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-2.5 text-xs font-medium text-[var(--text)]">
                  <input
                    type="checkbox"
                    checked={Boolean(settings.enable_patient_chat)}
                    onChange={(e) => setSettings({ ...settings, enable_patient_chat: e.target.checked })}
                  />
                  <span>Enable read-only &ldquo;Ask About My Visit&rdquo; chat on shared patient links</span>
                </label>
                <label className="mt-2.5 flex flex-col gap-1 text-xs font-semibold text-[var(--muted)]">
                  Portal Link Validity (days)
                  <Input
                    type="number"
                    min={1}
                    max={90}
                    value={settings.portal_link_days ?? 30}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        portal_link_days: Math.max(1, Math.min(90, Number(e.target.value) || 30)),
                      })
                    }
                  />
                </label>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle>Saved Agent Memory</CardTitle>
                <CardDescription>Preferences learned from your approved edits.</CardDescription>
              </div>
              <Badge>{memoryItems.length} item(s)</Badge>
            </CardHeader>
            <CardContent className="overflow-x-auto p-0">
              {memoryItems.length === 0 ? (
                <p className="p-5 pt-0 text-xs text-[var(--muted)]">
                  No learned preferences or edit feedback saved yet.
                </p>
              ) : (
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-y border-[var(--border)] bg-[var(--surface-subtle)] text-[0.7rem] font-bold uppercase tracking-wider text-[var(--muted)]">
                      <th className="px-4 py-2">Type</th>
                      <th className="px-3 py-2">Detail</th>
                      <th className="px-3 py-2">Date</th>
                      <th className="w-10 px-3 py-2" aria-label="Delete" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {memoryItems.map((m) => (
                      <tr key={m.id}>
                        <td className="px-4 py-2.5"><Badge>{m.category}</Badge></td>
                        <td className="px-3 py-2.5 text-[var(--text)]">{m.detail}</td>
                        <td className="px-3 py-2.5 font-mono tabular-nums text-[var(--muted)]">
                          {String(m.created_at || "").slice(0, 10)}
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={`Delete memory ${m.id}`}
                            onClick={() => deleteMemory(m.id)}
                          >
                            <Trash2 className="h-3.5 w-3.5 text-[var(--danger)]" />
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
