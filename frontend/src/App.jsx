import React, { Suspense, lazy, useEffect, useRef, useState } from "react";
import { startPcmRecorder } from "./lib/pcmRecorder.js";
import {
  ArrowUp,
  BookOpenText,
  Check,
  Copy,
  History,
  Home,
  MessageSquareText,
  Mic,
  Moon,
  PenLine,
  Plus,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Stethoscope,
  Sun,
  Users,
} from "lucide-react";
import { findMatchedTurnIndex, getHighlightRanges, getTurnTimes, setEvidenceSynonyms } from "./evidenceSearch";
import RichAgentContent from "./RichAgentContent";

const AdminConsole = lazy(() => import("./components/AdminConsole"));
const PatientPortal = lazy(() => import("./components/PatientPortal"));
const PatientsPanel = lazy(() => import("./components/PatientsPanel"));
const SettingsStudio = lazy(() => import("./components/SettingsStudio"));

const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000/api";
const API_KEY_STORAGE = "doctor_scribe_api_key";

function getStoredApiKey() {
  try {
    const saved = localStorage.getItem(API_KEY_STORAGE);
    if (saved && saved.trim()) return saved.trim();
  } catch {
    /* ignore storage errors */
  }
  return (import.meta.env.VITE_DOCTOR_SCRIBE_API_KEY || "").trim();
}

function setStoredApiKey(key) {
  try {
    const trimmed = String(key || "").trim();
    if (trimmed) {
      localStorage.setItem(API_KEY_STORAGE, trimmed);
    } else {
      localStorage.removeItem(API_KEY_STORAGE);
    }
  } catch {
    /* ignore storage errors */
  }
}

async function apiFetch(url, options = {}) {
  const apiKey = getStoredApiKey();
  const headers = new Headers(options.headers || {});
  if (apiKey && !headers.has("x-api-key") && !headers.has("Authorization")) {
    headers.set("x-api-key", apiKey);
  }
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401 && typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("doctor-scribe:auth-required"));
  }
  return res;
}

async function buildWsUrl(path, sessionId) {
  const wsBase = API_BASE.replace(/^http/i, "ws");
  const sep = path.includes("?") ? "&" : "?";
  if (sessionId) {
    try {
      const res = await apiFetch(`${API_BASE}/sep/ws-token`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId }),
      });
      if (res.ok) {
        const data = await res.json();
        if (data?.ws_ticket) {
          return `${wsBase}${path}${sep}ws_ticket=${encodeURIComponent(data.ws_ticket)}`;
        }
      }
    } catch {
      // fall through to API key query fallback for older servers
    }
  }
  const apiKey = getStoredApiKey();
  if (!apiKey) return `${wsBase}${path}`;
  return `${wsBase}${path}${sep}api_key=${encodeURIComponent(apiKey)}`;
}

function buildSoapNote(draft, patientId) {
  if (!draft) return { s: "", o: "", a: "", p: "", text: "" };
  const pInfo = draft.patient_info || {};
  const vit = draft.vitals || {};
  const complaints = (draft.chief_complaints || [])
    .map((c) => `${c.symptom}${c.duration ? ` (${c.duration})` : ""}`)
    .join(", ");
  const allergies = (draft.allergies || [])
    .map((a) => `${a.substance}${a.negated ? " (none reported)" : " (ACTIVE)"}`)
    .join(", ");
  const s = [
    complaints ? `Chief Complaints: ${complaints}.` : "Chief Complaints: Not stated.",
    `Allergies: ${allergies || "None reported"}.`,
  ].join("\n");

  const vitalsParts = [
    vit.bp_systolic || vit.bp_diastolic ? `BP ${vit.bp_systolic || "?"}/${vit.bp_diastolic || "?"} mmHg` : null,
    vit.pulse ? `Pulse ${vit.pulse} bpm` : null,
    vit.temp ? `Temp ${vit.temp}` : null,
    vit.spo2 ? `SpO2 ${vit.spo2}%` : null,
  ].filter(Boolean);
  const oParts = [
    pInfo.age ? `Age: ${pInfo.age}` : null,
    pInfo.sex ? `Sex: ${pInfo.sex}` : null,
    pInfo.weight_kg ? `Weight: ${pInfo.weight_kg} kg` : null,
  ].filter(Boolean);
  const o = [
    oParts.length ? `Demographics: ${oParts.join(" · ")}` : null,
    `Vitals: ${vitalsParts.length ? vitalsParts.join(", ") : "Not recorded"}`,
  ]
    .filter(Boolean)
    .join("\n");

  const dx = (draft.provisional_diagnosis || []).join(", ");
  const missing = (draft.missing_basics || []).join(", ");
  const a = [
    `Provisional Diagnosis: ${dx || "—"}`,
    missing ? `Missing Baseline: ${missing}` : null,
  ]
    .filter(Boolean)
    .join("\n");

  const rxLines = (draft.rx_items || []).map((r) => {
    const generic = r.generic_name ? ` [${r.generic_name}]` : "";
    const details = [r.strength, r.frequency, r.timing, r.duration, r.total_quantity].filter(Boolean).join(" · ");
    return `- ${r.drug_name}${generic}${details ? ` — ${details}` : ""}`;
  });
  const adv = (draft.advice || []).join("; ");
  const rf = (draft.red_flags || []).join("; ");
  const p = [
    rxLines.length ? `Rx:\n${rxLines.join("\n")}` : "Rx: None",
    adv ? `Advice: ${adv}` : null,
    draft.follow_up ? `Follow-up: ${draft.follow_up}` : null,
    rf ? `Red Flags: ${rf}` : null,
  ]
    .filter(Boolean)
    .join("\n");

  const text = `S (Subjective):\n${s}\n\nO (Objective):\n${o}\n\nA (Assessment):\n${a}\n\nP (Plan):\n${p}`;
  return { s, o, a, p, text };
}

const CONSULT_TEMPLATES = {
  general_opd: {
    label: "General OPD Rx",
    summary: "Standard outpatient note with vitals, complaints, Rx table (Rule 65 + ALL CAPS generic), advice, and red flags.",
    sections: ["Allergy Banner", "Patient & Vitals", "Chief Complaints & Dx", "Rx Table + Notes", "Advice & Follow-up"],
    sample: {
      header: "Patient: Rahul Verma · Age 34 · BP 124/80 · Temp 98.6 F",
      dx: "Acute Viral URI",
      rx: "Dolo 650 (PARACETAMOL) · 650 mg · 1-0-1 · after_food · 3 days · Notes: sos fever · Qty: 6 tablets",
      advice: "Warm fluids, rest 2 days",
    },
  },
  pediatric: {
    label: "Pediatric (Weight & Dose Check)",
    summary: "Emphasizes age & weight (kg), flags adult-strength tablets (>=500 mg) in children <12y, and highlights syrup/half-tablet notes.",
    sections: ["Mandatory Weight (kg)", "Pediatric Dose Verify Guard", "Allergy & Temp", "Rx Table + Dose Notes", "Urgent Red Flags"],
    sample: {
      header: "Patient: Aarav · Age 6 yr · Wt 20 kg · Temp 100.4 F",
      dx: "Upper respiratory tract infection",
      rx: "Crocin 500 (PARACETAMOL) · 500 mg · 1-0-1 · 3 days · Notes: half tablet, sirf bukhar hone par · Qty: 3 tablets [VERIFY]",
      advice: "Warm fluids · Red flag: Agar saans tez chale toh turant aana",
    },
  },
  follow_up: {
    label: "Follow-up / Chronic Care",
    summary: "Prioritizes prior visit history, vitals trend (BP/Pulse/SpO2), ongoing medication continuity, and next review date.",
    sections: ["Prior Visit Context", "Vitals Trend", "Ongoing Meds & Changes", "Advice & Follow-up Date"],
    sample: {
      header: "Patient: Meera Devi · Age 58 · BP 138/86 · Pulse 78 bpm",
      dx: "Essential Hypertension (Follow-up)",
      rx: "Telma 40 (TELMISARTAN) · 40 mg · 1-0-0 · before_food · 30 days · Notes: continue daily · Qty: 30 tablets",
      advice: "Low salt diet, home BP log · Follow-up: 1 month",
    },
  },
};

const SPECIALTY_META = {
  general_practice: { label: "General Practice", rule: "Base safety gate (ALL CAPS generic, Rule 65 math, verbatim quote, negation sweep)." },
  pediatrics: { label: "Pediatrics", rule: "Base gate + PediatricSafetyRule (requires weight_kg, flags >=500 mg adult tablets in children <12y)." },
  cardiology: { label: "Cardiology", rule: "Base gate + CardiologySafetyRule (checks BP/Pulse completeness, flags BP >=160/100 in red flags)." },
  obgyn: { label: "OB/GYN", rule: "Base gate + ObgynSafetyRule (flags pregnancy/lactation-sensitive drugs for verification)." },
};

async function fetchWithRetry(url, options = {}, retries = 2) {
  let lastErr = null;
  for (let attempt = 0; attempt <= retries; attempt += 1) {
    try {
      const res = await apiFetch(url, options);
      if (res.status < 500 || attempt === retries) return res;
    } catch (err) {
      lastErr = err;
      if (attempt === retries) throw err;
    }
    await new Promise((r) => setTimeout(r, 600 * (attempt + 1)));
  }
  throw lastErr || new Error("Network error");
}

const EVAL_METRIC_LABELS = {
  unflagged_hallucinations: { label: "Ungrounded Rx Items", format: (v) => String(v ?? 0) },
  allergy_negation_errors: { label: "Allergy Negation Errors", format: (v) => String(v ?? 0) },
  generic_all_caps_rate: { label: "Generic Salt (ALL CAPS)", format: (v) => `${Math.round(Number(v ?? 0) * 100)}%` },
  dispense_qty_rate: { label: "Dispense Qty Calculated", format: (v) => `${Math.round(Number(v ?? 0) * 100)}%` },
  edit_burden: { label: "Doctor Edits", format: (v) => String(v ?? 0) },
  review_time_sec: { label: "Doctor Review Time", format: (v) => `${Number(v ?? 0).toFixed(1)}s` },
  e2e_latency_ms: { label: "Drafting Speed", format: (v) => `${(Number(v ?? 0) / 1000).toFixed(1)}s` },
  fallback_used: { label: "Backup Model Used", format: (v) => (Number(v) ? "Yes" : "No") },
  tool_call_success_rate: { label: "Drug Lookup Reliability", format: (v) => `${Math.round(Number(v ?? 0) * 100)}%` },
  cost_per_visit_inr: { label: "Cost per Visit", format: (v) => `₹${Number(v ?? 0).toFixed(2)}` },
  clinical_ambiguity_score: { label: "AI Judge: Ambiguity Check", format: (v) => `${Math.round(Number(v ?? 0) * 100)}%` },
  omission_check: { label: "AI Judge: Missed Facts", format: (v) => `${v ?? 0} missed` },
};

function inferUnitLabel(drugName, doseHint) {
  const text = `${drugName || ""} ${doseHint || ""}`.toLowerCase();
  if (/(drop|drops|syrup|suspension|solution|elixir|tonic)/.test(text)) return "bottle";
  if (/(cream|ointment|gel|lotion)/.test(text)) return "tube";
  if (/(inhaler|spray|nasal spray)/.test(text)) return "unit";
  if (/(cap|capsule|capsules|rotacap)/.test(text)) return "capsules";
  return "tablets";
}

function calcTotalQty(freq, dur, notes = "", drugName = "") {
  const map = { OD: 1, BD: 2, BID: 2, TDS: 3, TID: 3, QID: 4, HS: 1, STAT: 1, SOS: 1 };
  let perDay = null;
  const f = (freq || "").trim().toUpperCase();
  if (map[f]) perDay = map[f];
  else {
    const m = f.match(/^(\d+(?:\.\d+)?|1\/2)\s*-\s*(\d+(?:\.\d+)?|1\/2)\s*-\s*(\d+(?:\.\d+)?|1\/2)(?:\s*-\s*(\d+(?:\.\d+)?|1\/2))?$/);
    if (m) {
      const parsePart = (p) => (p === "1/2" ? 0.5 : Number(p));
      perDay = parsePart(m[1]) + parsePart(m[2]) + parsePart(m[3]) + (m[4] ? parsePart(m[4]) : 0);
    }
  }
  const dm = (dur || "").match(/(\d+)\s*(day|days|din|d|week|weeks|hafte|hafta|wk|wks|month|months|mahina|mahine|mo)/i);
  if (!perDay || !dm) return "";
  let days = Number(dm[1]);
  const unit = dm[2].toLowerCase();
  if (unit.startsWith("w") || unit.startsWith("h")) days *= 7;
  if (unit.startsWith("mo") || unit.startsWith("ma")) days *= 30;
  const unitLabel = inferUnitLabel(drugName, notes);
  if (unitLabel === "bottle" || unitLabel === "tube" || unitLabel === "unit") {
    return f === "SOS" ? `1 ${unitLabel} (PRN)` : `1 ${unitLabel}`;
  }
  const hint = `${notes || ""}`;
  let mult = 1;
  if (/\b(half|1\/2|0\.5|aadha|aadhi)\b|आधी|आधा/i.test(hint)) mult = 0.5;
  else if (/\b(2\s*(?:tabs?|tablets?|caps?|capsules?|goli)|two\s+(?:tablets?|capsules?)|do\s+goli)\b/i.test(hint)) mult = 2;
  const total = perDay * mult * days;
  const qtyStr = Number.isInteger(total) ? String(total) : total.toFixed(1);
  return f === "SOS" ? `${qtyStr} ${unitLabel} (max/PRN)` : `${qtyStr} ${unitLabel}`;
}

function renderHighlightedText(text, target) {
  const raw = String(text || "");
  const ranges = getHighlightRanges(raw, target);
  if (!ranges.length) return raw;
  const parts = [];
  let cursor = 0;
  ranges.forEach(([start, end], i) => {
    if (start > cursor) parts.push(raw.slice(cursor, start));
    parts.push(
      <mark key={i} className="quote-mark">
        {raw.slice(start, end)}
      </mark>
    );
    cursor = end;
  });
  if (cursor < raw.length) parts.push(raw.slice(cursor));
  return parts;
}

export default function App() {
  const portalMatch =
    typeof window !== "undefined" ? window.location.pathname.match(/^\/p\/([^/]+)/) : null;
  if (portalMatch) {
    return (
      <Suspense fallback={<div className="p-8 text-center text-sm text-[var(--muted)]">Loading visit…</div>}>
        <PatientPortal token={decodeURIComponent(portalMatch[1])} apiBase={API_BASE} />
      </Suspense>
    );
  }

  const [tab, setTab] = useState("home");
  const [patientId, setPatientId] = useState("PAT-DEMO-001");
  const [demos, setDemos] = useState([]);
  const [status, setStatus] = useState("");
  const [sharedPortalUrl, setSharedPortalUrl] = useState("");
  const [composerText, setComposerText] = useState("");
  const [showContextMenu, setShowContextMenu] = useState(false);
  const [showDemoPicker, setShowDemoPicker] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [listening, setListening] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const [seconds, setSeconds] = useState(0);

  const mediaRecorderRef = useRef(null);
  const pcmRecorderRef = useRef(null);
  const liveTurnsRef = useRef([]);
  const liveSidRef = useRef(null);
  const audioChunksRef = useRef([]);
  const wsRef = useRef(null);
  const featuresTrackRef = useRef(null);
  const examplesTrackRef = useRef(null);
  const [streamStats, setStreamStats] = useState({ chunks: 0, bytes: 0 });
  const audioFileInputRef = useRef(null);
  const imageFileInputRef = useRef(null);

  const [sessionId, setSessionId] = useState(null);
  const [rawDraft, setRawDraft] = useState(null);
  const [draft, setDraft] = useState(null);
  const [pendingTranscript, setPendingTranscript] = useState([]);
  const [highlightTarget, setHighlightTarget] = useState(null);
  const turnRefs = useRef({});
  const [fhirJson, setFhirJson] = useState("");
  const [fhirResult, setFhirResult] = useState(null);
  const [labReport, setLabReport] = useState(null);
  const [adminOverview, setAdminOverview] = useState(null);
  const [showTemplateModal, setShowTemplateModal] = useState(false);
  const [showAuthModal, setShowAuthModal] = useState(false);
  const [apiKeyInput, setApiKeyInput] = useState(() => getStoredApiKey());
  const [authError, setAuthError] = useState("");
  const [selectedHarnessItem, setSelectedHarnessItem] = useState(null);
  const [registryLockMsg, setRegistryLockMsg] = useState("");
  const [noteViewMode, setNoteViewMode] = useState("opd");
  const [soapCopied, setSoapCopied] = useState(false);
  const [soapSectionCopied, setSoapSectionCopied] = useState(null);
  const [activeDemoVideo, setActiveDemoVideo] = useState("e2e");

  const [recentSessions, setRecentSessions] = useState([]);
  const [patients, setPatients] = useState([]);
  const [selectedPatient, setSelectedPatient] = useState(null);
  const [visits, setVisits] = useState([]);
  const [askInput, setAskInput] = useState("");
  const [askMessages, setAskMessages] = useState([]);
  const [askLoading, setAskLoading] = useState(false);

  const [settings, setSettings] = useState({
    doctor_name: "",
    qualifications: "",
    reg_no: "",
    clinic: "",
    freq_format: "1-0-1",
    wa_lang: "en",
    use_memory_context: true,
  });
  const [savedMsg, setSavedMsg] = useState("");
  const [evalDay, setEvalDay] = useState("");
  const [evalJob, setEvalJob] = useState(null);
  const [expandedEvalSession, setExpandedEvalSession] = useState(null);
  const [metricRegistry, setMetricRegistry] = useState({});
  const [waCopied, setWaCopied] = useState(false);
  const [evalResults, setEvalResults] = useState([]);
  const [sessionLogs, setSessionLogs] = useState([]);
  const [evalLoading, setEvalLoading] = useState(false);
  const [memoryItems, setMemoryItems] = useState([]);
  const [selectedSessionDetail, setSelectedSessionDetail] = useState(null);
  const [sessionSearch, setSessionSearch] = useState("");
  const [consultMode, setConsultMode] = useState("evidence");
  const [askIntent, setAskIntent] = useState(null);
  const [workspaceAskMessages, setWorkspaceAskMessages] = useState([]);
  const [workspaceAskLoading, setWorkspaceAskLoading] = useState(false);
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem("doctor_scribe_theme") || "light";
    } catch {
      return "light";
    }
  });
  const askScrollRef = useRef(null);
  const composerRef = useRef(null);

  async function refreshRecentSessions() {
    try {
      const res = await apiFetch(`${API_BASE}/admin/evals`);
      const data = await res.json();
      setRecentSessions(data.session_logs || []);
    } catch {
      /* backend offline */
    }
  }

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("doctor_scribe_theme", theme);
    } catch {
      /* ignore storage errors */
    }
  }, [theme]);

  useEffect(() => {
    function onKeyDown(e) {
      if (e.key === "Escape") {
        setShowTemplateModal(false);
        setShowContextMenu(false);
        setShowDemoPicker(false);
        setExpandedEvalSession(null);
        setSelectedHarnessItem(null);
        setHighlightTarget(null);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (askScrollRef.current) {
      askScrollRef.current.scrollTop = askScrollRef.current.scrollHeight;
    }
  }, [askMessages, askLoading]);

  useEffect(() => {
    if (!composerRef.current) return;
    composerRef.current.style.height = "auto";
    composerRef.current.style.height = `${Math.min(composerRef.current.scrollHeight, 140)}px`;
  }, [composerText]);

  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key !== "Escape") return;
      if (expandedEvalSession) setExpandedEvalSession(null);
      if (selectedHarnessItem) setSelectedHarnessItem(null);
      if (showTemplateModal) setShowTemplateModal(false);
      if (mobileSidebarOpen) setMobileSidebarOpen(false);
      if (mobileNavOpen) setMobileNavOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [expandedEvalSession, selectedHarnessItem, showTemplateModal, mobileSidebarOpen, mobileNavOpen]);

  useEffect(() => {
    const onAuthRequired = () => {
      setAuthError("API key required or invalid. Enter DOCTOR_SCRIBE_API_KEY to continue.");
      setShowAuthModal(true);
    };
    window.addEventListener("doctor-scribe:auth-required", onAuthRequired);
    return () => window.removeEventListener("doctor-scribe:auth-required", onAuthRequired);
  }, []);

  function loadInitialData() {
    apiFetch(`${API_BASE}/demos`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((d) => setDemos(d.cases || []))
      .catch(() => setStatus("Backend not reachable yet — start FastAPI on port 8000."));

    apiFetch(`${API_BASE}/settings`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d?.settings && setSettings((s) => ({ ...s, ...d.settings })))
      .catch(() => {});

    apiFetch(`${API_BASE}/capabilities`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d?.evidence_synonyms && setEvidenceSynonyms(d.evidence_synonyms))
      .catch(() => {});

    refreshRecentSessions();
  }

  useEffect(() => {
    loadInitialData();
  }, []);

  useEffect(() => {
    const onBeforeUnload = (e) => {
      if (draft && !draft.doctor_approved) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [draft]);

  useEffect(() => {
    if (!listening) return undefined;
    const id = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [listening]);

  function startNewConsult() {
    if (draft && !draft.doctor_approved) {
      const ok = window.confirm("Current draft is unapproved. Start a new patient consult anyway?");
      if (!ok) return;
    }
    setTab("consult");
    setSessionId(null);
    setRawDraft(null);
    setWorkspaceAskMessages([]);
    setDraft(null);
    setPendingTranscript([]);
    setStatus("");
    setHighlightTarget(null);
    setShowContextMenu(false);
    setShowDemoPicker(false);
  }

  async function openSidebarSession(log) {
    setTab("consult");
    setShowContextMenu(false);
    try {
      const res = await apiFetch(`${API_BASE}/admin/sessions/${encodeURIComponent(log.session_id)}`);
      if (!res.ok) return;
      const data = await res.json();
      if (data.draft) {
        setSessionId(log.session_id);
        setPatientId(log.patient_id || patientId);
        setRawDraft(JSON.parse(JSON.stringify(data.draft)));
        setDraft(data.draft);
        setStatus("");
      } else {
        setDraft(null);
        setStatus(`Session ${log.session_id} (${log.status}): ${log.error || "No draft saved."}`);
      }
    } catch {
      setStatus("Could not load session details.");
    }
  }

  async function uploadLabFile(file) {
    if (!file) return;
    setTab("consult");
    setShowContextMenu(false);
    setIsBusy(true);
    setStatus(`Extracting & normalizing lab report "${file.name}"…`);
    try {
      const form = new FormData();
      form.append("file", file, file.name || "lab_report");
      const res = await apiFetch(`${API_BASE}/labs/extract?patient_id=${encodeURIComponent(patientId || "PAT-DEMO-001")}`, {
        method: "POST",
        body: form,
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setStatus(data.detail || "Could not parse lab report.");
        return;
      }
      setLabReport(data);
      setStatus("");
    } catch {
      setStatus("Lab extraction failed — ensure FastAPI is running on port 8000.");
    } finally {
      setIsBusy(false);
    }
  }

  async function uploadAudioFile(file) {
    if (!file) return;
    setTab("consult");
    setShowContextMenu(false);
    setDraft(null);
    setPendingTranscript([]);
    setIsBusy(true);
    setStatus("Transcribing audio…");
    try {
      const form = new FormData();
      form.append("file", file, file.name || "consult.webm");
      const res = await fetchWithRetry(`${API_BASE}/transcribe`, { method: "POST", body: form });
      const data = await res.json();
      if (!data.ok || !(data.transcript || []).length) {
        const errSummary =
          data.errors && typeof data.errors === "object"
            ? Object.entries(data.errors)
                .map(([k, v]) => `${k}: ${String(v).slice(0, 80)}`)
                .join(" · ")
            : "";
        setStatus(
          errSummary
            ? `Transcription failed (${errSummary}) — try a Demo Case or paste text below.`
            : "Audio unclear or empty transcript — speak clearly, try a Demo Case, or paste text below."
        );
        return;
      }
      await runExtract(data.transcript, patientId, data.session_id);
    } catch {
      setStatus("Transcription request failed — ensure FastAPI is running on port 8000.");
    } finally {
      setIsBusy(false);
    }
  }

  async function tryStartLivePcm(wsSid) {
    try {
      const ws = new WebSocket(await buildWsUrl(`/sep/sessions/${encodeURIComponent(wsSid)}/live`, wsSid));
      ws.binaryType = "arraybuffer";
      let liveProvider = "realtime";
      const ready = await new Promise((resolve) => {
        const timer = setTimeout(() => resolve(false), 3500);
        ws.onmessage = (msgEv) => {
          try {
            const payload = JSON.parse(msgEv.data);
            if (payload.type === "ready") {
              liveProvider = payload.provider || "realtime";
              clearTimeout(timer);
              resolve(true);
            } else if (payload.type === "error") {
              clearTimeout(timer);
              resolve(false);
            }
          } catch {
            // ignore
          }
        };
        ws.onerror = () => { clearTimeout(timer); resolve(false); };
        ws.onclose = () => { clearTimeout(timer); resolve(false); };
      });
      if (!ready || ws.readyState !== WebSocket.OPEN) {
        try { ws.close(); } catch {}
        return false;
      }

      liveTurnsRef.current = [];
      liveSidRef.current = wsSid;
      let chunks = 0;
      let bytes = 0;
      ws.onmessage = (msgEv) => {
        try {
          const payload = JSON.parse(msgEv.data);
          if (payload.type === "partial" && payload.text) {
            setStatus(`Live (${liveProvider}): ${payload.text}`);
          } else if (payload.type === "final" && payload.text) {
            liveTurnsRef.current.push({
              speaker_id: payload.speaker_id || "S0",
              role: null,
              text: payload.text,
            });
            setStatus(`Live (${liveProvider}): ${payload.text}`);
          } else if (payload.type === "error" && payload.detail) {
            setStatus(payload.detail);
          }
        } catch {
          // ignore non-json frames
        }
      };

      const pcmRec = await startPcmRecorder({
        onChunk: (buf) => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(buf);
            chunks += 1;
            bytes += buf.byteLength || 0;
            setStreamStats({ chunks, bytes });
          }
        },
      }).catch((err) => {
        try { ws.close(); } catch {}
        throw err;
      });
      pcmRecorderRef.current = pcmRec;
      wsRef.current = ws;
      setStreamStats({ chunks: 0, bytes: 0 });
      setStatus(`Live streaming connected (${liveProvider}) — speak now…`);
      setSeconds(0);
      setListening(true);
      return true;
    } catch {
      return false;
    }
  }

  async function startListening() {
    setStatus("");
    setShowContextMenu(false);
    const wsSid = sessionId || `ses_${Math.random().toString(16).slice(2, 10)}`;
    if (await tryStartLivePcm(wsSid)) {
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : "audio/webm";
      const recorder = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 24000 });
      audioChunksRef.current = [];
      setStreamStats({ chunks: 0, bytes: 0 });

      let wsSentChunks = 0;
      try {
        const ws = new WebSocket(await buildWsUrl(`/sep/sessions/${encodeURIComponent(wsSid)}/audio`, wsSid));
        ws.onmessage = (msgEv) => {
          try {
            const payload = JSON.parse(msgEv.data);
            if (payload.type === "ack") {
              setStreamStats({ chunks: payload.chunks || 0, bytes: payload.bytes || 0 });
            }
          } catch {
            // ignore non-json frames
          }
        };
        wsRef.current = ws;
      } catch {
        wsRef.current = null;
      }

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          audioChunksRef.current.push(ev.data);
          if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
            wsRef.current.send(ev.data);
            wsSentChunks += 1;
          }
        }
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(audioChunksRef.current, { type: mimeType });
        if (!blob.size) {
          try { wsRef.current?.close(); } catch {}
          setStatus("No audio captured — try a Demo Case or paste text below.");
          return;
        }
        const activeWs = wsRef.current;
        if (activeWs && activeWs.readyState === WebSocket.OPEN && wsSentChunks > 0) {
          setIsBusy(true);
          setStatus("Transcribing streamed audio…");
          const handled = await new Promise((resolve) => {
            const timer = setTimeout(() => resolve(false), 45000);
            activeWs.onmessage = (msgEv) => {
              try {
                const payload = JSON.parse(msgEv.data);
                if (payload.type === "transcript") {
                  clearTimeout(timer);
                  resolve(payload);
                } else if (payload.type === "error") {
                  clearTimeout(timer);
                  resolve(false);
                }
              } catch {
                // ignore
              }
            };
            activeWs.onerror = () => { clearTimeout(timer); resolve(false); };
            activeWs.send(JSON.stringify({ type: "stop", mime_type: mimeType }));
          });
          wsRef.current = null;
          if (handled && handled.ok && (handled.transcript || []).length) {
            setIsBusy(false);
            await runExtract(handled.transcript, patientId, handled.session_id);
            return;
          }
        }
        wsRef.current = null;
        await uploadAudioFile(new File([blob], "consult.webm", { type: mimeType }));
      };
      mediaRecorderRef.current = recorder;
      recorder.start(1000);
      setSeconds(0);
      setListening(true);
    } catch {
      setStatus("Microphone permission denied or unavailable — use + to upload audio or pick a Demo Case.");
    }
  }

  async function stopListening() {
    setListening(false);
    if (pcmRecorderRef.current) {
      const pcmRec = pcmRecorderRef.current;
      const activeWs = wsRef.current;
      const liveSid = liveSidRef.current;
      pcmRecorderRef.current = null;
      wsRef.current = null;
      liveSidRef.current = null;
      await pcmRec.stop();
      if (activeWs && activeWs.readyState === WebSocket.OPEN) {
        try { activeWs.send(JSON.stringify({ type: "stop" })); } catch {}
        await new Promise((resolve) => setTimeout(resolve, 600));
        try { activeWs.close(); } catch {}
      }
      const turns = liveTurnsRef.current;
      liveTurnsRef.current = [];
      if (turns.length > 0) {
        await runExtract(turns, patientId, liveSid);
      } else {
        setStatus("Live stream ended with no speech detected — try again or use a Demo Case.");
      }
      return;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
    }
  }

  async function streamDemoAudio() {
    setShowContextMenu(false);
    setTab("consult");
    setDraft(null);
    setPendingTranscript([]);
    setStatus("Starting real-time SEP WebSocket audio stream…");
    setStreamStats({ chunks: 0, bytes: 0 });
    setSeconds(0);
    setListening(true);
    try {
      const audioRes = await apiFetch(`${API_BASE}/demos/audio`);
      if (!audioRes.ok) throw new Error("Failed to fetch demo WAV");
      const buf = await audioRes.arrayBuffer();
      const bytes = new Uint8Array(buf);
      const wsSid = `ses_${Math.random().toString(16).slice(2, 10)}`;
      const ws = new WebSocket(await buildWsUrl(`/sep/sessions/${encodeURIComponent(wsSid)}/audio`, wsSid));

      const transcriptPayload = await new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error("Stream transcription timeout")), 60000);
        ws.onerror = () => {
          clearTimeout(timer);
          reject(new Error("WebSocket error"));
        };
        ws.onmessage = (ev) => {
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === "ack") {
              setStreamStats({ chunks: msg.chunks || 0, bytes: msg.bytes || 0 });
            } else if (msg.type === "transcript") {
              clearTimeout(timer);
              resolve(msg);
            } else if (msg.type === "error") {
              clearTimeout(timer);
              reject(new Error(msg.detail || "Stream error"));
            }
          } catch {
            // ignore
          }
        };
        ws.onopen = async () => {
          const chunkSize = 65536;
          for (let offset = 0; offset < bytes.length; offset += chunkSize) {
            ws.send(bytes.slice(offset, offset + chunkSize));
            await new Promise((r) => setTimeout(r, 220));
          }
          setListening(false);
          setIsBusy(true);
          setStatus("Transcribing streamed audio via Sarvam Saaras v4…");
          ws.send(JSON.stringify({ type: "stop", mime_type: "audio/wav" }));
        };
      });

      setIsBusy(false);
      if (transcriptPayload?.ok && (transcriptPayload.transcript || []).length) {
        await runExtract(transcriptPayload.transcript, patientId, transcriptPayload.session_id);
      } else {
        setStatus("Streamed audio transcription returned empty.");
      }
    } catch (err) {
      setListening(false);
      setIsBusy(false);
      setStatus(`Stream failed: ${err?.message || "unknown error"}`);
    }
  }

  async function runExtract(transcript, pid = patientId, existingSessionId = null) {
    setTab("consult");
    setShowContextMenu(false);
    setShowDemoPicker(false);
    setDraft(null);
    setPendingTranscript(Array.isArray(transcript) ? transcript : []);
    setIsBusy(true);
    setStatus("Drafting clinical note & checking medicines…");
    try {
      const res = await fetchWithRetry(`${API_BASE}/extract`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: existingSessionId || undefined,
          patient_id: pid || "PAT-DEMO-001",
          transcript,
        }),
      });
      const data = await res.json();
      setSessionId(data.session_id);
      if (!data.ok || !data.draft) {
        setStatus(data.error || "Could not draft prescription — transcript preserved.");
        refreshRecentSessions();
        return;
      }
      setStatus("");
      setPendingTranscript([]);
      setRawDraft(JSON.parse(JSON.stringify(data.draft)));
      setDraft(data.draft);
      refreshRecentSessions();
    } catch {
      setStatus("Backend request failed — ensure FastAPI is running on port 8000.");
    } finally {
      setIsBusy(false);
    }
  }

  async function runWorkspaceAsk(questionText, intentOverride = askIntent) {
    const q = String(questionText || "").trim();
    if (!q || workspaceAskLoading) return;
    const pid = (patientId || "GENERAL").trim() || "GENERAL";
    setWorkspaceAskMessages((prev) => [...prev, { role: "doctor", text: q, intent: intentOverride }]);
    setWorkspaceAskLoading(true);
    try {
      const res = await apiFetch(`${API_BASE}/patients/${encodeURIComponent(pid)}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, intent: intentOverride || null }),
      });
      const data = await res.json();
      setWorkspaceAskMessages((prev) => [
        ...prev,
        {
          role: "agent",
          text: data.answer || data.detail || "Could not answer right now.",
          blocks: data.blocks || null,
        },
      ]);
    } catch {
      setWorkspaceAskMessages((prev) => [
        ...prev,
        { role: "agent", text: "Backend request failed — ensure FastAPI is running on port 8000." },
      ]);
    } finally {
      setWorkspaceAskLoading(false);
    }
  }

  function handleComposerSend() {
    const text = composerText.trim();
    if (!text) return;
    setComposerText("");
    if (consultMode === "evidence") {
      runWorkspaceAsk(text, askIntent);
      return;
    }
    runExtract([{ speaker_id: "S0", role: "doctor", text }], patientId);
  }

  function selectSourceTarget(quote, speakerIdOrOpts = null) {
    const opts =
      typeof speakerIdOrOpts === "string"
        ? { speakerId: speakerIdOrOpts }
        : speakerIdOrOpts || {};
    const turns = draft?.transcript || [];
    const mapped = opts.fieldKey ? draft?.evidence_map?.[opts.fieldKey] : null;
    const q = String(quote || mapped?.matched_text || "").trim();
    if (!q && !mapped) return;

    const prelim = {
      quote: q,
      speakerId: opts.speakerId || mapped?.speaker_id || null,
      preferredRoles: opts.preferredRoles || [],
      turnIndex: mapped?.turn_index,
      startSec: mapped?.start_sec ?? null,
      endSec: mapped?.end_sec ?? null,
    };
    const matchedIdx = findMatchedTurnIndex(turns, prelim, draft?.speaker_roles);
    const times = matchedIdx >= 0 ? getTurnTimes(turns[matchedIdx]) : { startSec: null, endSec: null };
    setHighlightTarget({
      ...prelim,
      turnIndex: matchedIdx >= 0 ? matchedIdx : prelim.turnIndex,
      speakerId: prelim.speakerId || (matchedIdx >= 0 ? turns[matchedIdx].speaker_id : null),
      startSec: times.startSec,
      endSec: times.endSec,
    });
    if (matchedIdx >= 0 && turnRefs.current[matchedIdx]) {
      turnRefs.current[matchedIdx].scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function updateRxField(idx, field, value) {
    setDraft((prev) => {
      const next = JSON.parse(JSON.stringify(prev));
      next.rx_items[idx][field] = value;
      if (field === "frequency" || field === "duration" || field === "notes" || field === "drug_name") {
        next.rx_items[idx].total_quantity = calcTotalQty(
          next.rx_items[idx].frequency,
          next.rx_items[idx].duration,
          next.rx_items[idx].notes,
          next.rx_items[idx].drug_name
        );
      }
      return next;
    });
  }

  function addRxRow() {
    setDraft((prev) => ({
      ...prev,
      rx_items: [
        ...(prev.rx_items || []),
        {
          drug_name: "",
          generic_name: "",
          strength: "",
          frequency: settings.freq_format || "1-0-1",
          timing: "after_food",
          duration: "3 days",
          notes: "",
          total_quantity: "6 tablets",
          needs_verify: false,
        },
      ],
    }));
  }

  function confirmRxRow(idx) {
    setDraft((prev) => {
      const next = JSON.parse(JSON.stringify(prev));
      next.rx_items[idx].needs_verify = false;
      next.rx_items[idx].verify_reason = null;
      return next;
    });
  }

  function removeRxRow(idx) {
    setDraft((prev) => ({
      ...prev,
      rx_items: prev.rx_items.filter((_, i) => i !== idx),
    }));
  }

  async function handleApprove() {
    if (!draft) return;
    const res = await apiFetch(`${API_BASE}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId || "ses_local",
        patient_id: patientId || "PAT-DEMO-001",
        raw_draft: rawDraft || {},
        approved_draft: draft,
      }),
    });
    const data = await res.json();
    if (data.ok) {
      setDraft((prev) => ({ ...prev, doctor_approved: true }));
      refreshRecentSessions();
    }
  }

  async function handleFhirExport() {
    if (!draft) return;
    const res = await apiFetch(`${API_BASE}/export/fhir`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ draft: { ...draft, patient_id: patientId, session_id: sessionId || "" } }),
    });
    if (!res.ok) {
      setStatus("Approve & Sign Off first before sending to EHR.");
      return;
    }
    const data = await res.json();
    setFhirResult(data.ehr_result || null);
    setFhirJson(JSON.stringify(data.bundle || {}, null, 2));
  }

  async function handleDownloadPdf() {
    if (!draft) return;
    const res = await apiFetch(`${API_BASE}/export/pdf`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ draft: { ...draft, patient_id: patientId, session_id: sessionId || "" } }),
    });
    if (!res.ok) {
      setStatus("Approve & Sign Off first before downloading PDF.");
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `rx_${patientId || "patient"}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  async function handleSharePatientLink() {
    if (!draft) return;
    const lang = settings.wa_lang === "en" ? "en" : "hinglish";
    try {
      const res = await apiFetch(`${API_BASE}/patient-portal/links`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          draft: { ...draft, patient_id: patientId, session_id: sessionId || "" },
          lang,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        setStatus(body.detail || "Approve & Sign Off first before sharing a patient link.");
        return;
      }
      const data = await res.json();
      const fullUrl = data.portal_url || `${window.location.origin}${data.portal_path}`;
      setSharedPortalUrl(fullUrl);
      try {
        await navigator.clipboard.writeText(fullUrl);
        setStatus("Link copied!");
      } catch {
        setStatus("Patient link ready:");
      }
    } catch {
      setStatus("Could not create patient portal link — ensure FastAPI is running.");
    }
  }

  async function openPatientsTab() {
    setTab("patients");
    try {
      const res = await apiFetch(`${API_BASE}/patients`);
      const data = await res.json();
      setPatients(data.patients || []);
    } catch {
      setPatients([]);
    }
  }

  async function selectPatient(pid) {
    setSelectedPatient(pid);
    setAskMessages([]);
    const [visitsRes, qaRes] = await Promise.all([
      apiFetch(`${API_BASE}/patients/${encodeURIComponent(pid)}`),
      apiFetch(`${API_BASE}/patients/${encodeURIComponent(pid)}/ask`).catch(() => null),
    ]);
    const data = await visitsRes.json();
    setVisits(data.visits || []);
    if (qaRes && qaRes.ok) {
      const qaData = await qaRes.json();
      setAskMessages(qaData.messages || []);
    }
  }

  async function askPatientHistory(overrideQuestion = null) {
    const q = (typeof overrideQuestion === "string" ? overrideQuestion : askInput).trim();
    if (!selectedPatient || !q || askLoading) return;
    if (typeof overrideQuestion !== "string") setAskInput("");
    setAskMessages((prev) => [...prev, { role: "doctor", text: q }]);
    setAskLoading(true);
    try {
      const res = await apiFetch(`${API_BASE}/patients/${encodeURIComponent(selectedPatient)}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });
      const data = await res.json();
      setAskMessages((prev) => [
        ...prev,
        {
          role: "agent",
          text: data.answer || data.message || "Could not answer right now.",
          blocks: data.blocks || null,
        },
      ]);
    } catch {
      setAskMessages((prev) => [...prev, { role: "agent", text: "Request failed — check backend." }]);
    } finally {
      setAskLoading(false);
    }
  }

  async function clearPatientAsk() {
    if (!selectedPatient || askLoading) return;
    try {
      await apiFetch(`${API_BASE}/patients/${encodeURIComponent(selectedPatient)}/ask`, {
        method: "DELETE",
      });
      setAskMessages([]);
    } catch {
      /* ignore */
    }
  }

  async function loadMemory() {
    try {
      const res = await apiFetch(`${API_BASE}/memory`);
      const data = await res.json();
      setMemoryItems(data.items || []);
    } catch {
      setMemoryItems([]);
    }
  }

  async function deleteMemory(id) {
    await apiFetch(`${API_BASE}/memory/${id}`, { method: "DELETE" });
    loadMemory();
  }

  async function openAdminSession(sid) {
    try {
      const res = await apiFetch(`${API_BASE}/admin/sessions/${encodeURIComponent(sid)}`);
      if (!res.ok) return;
      setSelectedSessionDetail(await res.json());
    } catch {
      setSelectedSessionDetail(null);
    }
  }

  async function runAdminEvals(dayValue = evalDay) {
    setEvalLoading(true);
    try {
      const qs = dayValue ? `?day=${encodeURIComponent(dayValue)}` : "";
      const [res, ovRes] = await Promise.all([
        apiFetch(`${API_BASE}/admin/evals${qs}`),
        apiFetch(`${API_BASE}/admin/overview`),
      ]);
      const data = await res.json();
      if (ovRes.ok) setAdminOverview(await ovRes.json());
      setEvalResults(data.results || []);
      setMetricRegistry(data.metric_registry || {});
      setEvalJob(data.latest_job || null);
      setSessionLogs(data.session_logs || []);
      if (!dayValue) setRecentSessions(data.session_logs || []);
    } catch {
      setEvalResults([]);
      setSessionLogs([]);
    } finally {
      setEvalLoading(false);
    }
  }

  async function triggerFullAsyncEval(dayValue = evalDay) {
    try {
      const res = await apiFetch(`${API_BASE}/admin/evals/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ day: dayValue || null, include_judges: true }),
      });
      const started = await res.json();
      if (!started.job_id) return;
      setEvalJob(started);
      const poll = async () => {
        const jr = await apiFetch(`${API_BASE}/admin/evals/jobs/${encodeURIComponent(started.job_id)}`);
        if (!jr.ok) return;
        const job = await jr.json();
        setEvalJob(job);
        if (job.status === "queued" || job.status === "running") {
          setTimeout(poll, 1200);
        } else {
          runAdminEvals(dayValue);
        }
      };
      setTimeout(poll, 900);
    } catch {
      // Non-blocking: ignore transient poll errors
    }
  }

  async function updateAdminAgent(agentId, patch) {
    setRegistryLockMsg(
      `Read-only lock: runtime edits to '${agentId}' via API are disabled in v1. Update backend/harness/agents/registry.py instead.`
    );
    try {
      const res = await apiFetch(`${API_BASE}/admin/agents/${encodeURIComponent(agentId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      const data = await res.json();
      if (!res.ok) {
        setRegistryLockMsg(data.message || data.detail || "Registry edits are locked in read-only mode.");
        return;
      }
      if (data.ok && data.agent) {
        setAdminOverview((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            agent_registry: (prev.agent_registry || []).map((a) =>
              a.agent_id === agentId ? data.agent : a
            ),
          };
        });
        setSelectedHarnessItem((prev) =>
          prev && prev.type === "agent" && prev.item.agent_id === agentId
            ? { type: "agent", item: data.agent }
            : prev
        );
      }
    } catch {
      /* ignore transient error */
    }
  }

  async function saveSettings() {
    await apiFetch(`${API_BASE}/settings`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ settings }),
    });
    setSavedMsg("Settings saved.");
    setTimeout(() => setSavedMsg(""), 2500);
  }

  const mm = String(Math.floor(seconds / 60)).padStart(2, "0");
  const ss = String(seconds % 60).padStart(2, "0");
  const speakerIds = draft ? new Set((draft.transcript || []).map((t) => t.speaker_id)) : new Set();

  return (
    <div className="app-shell">
      {/* Hidden File Inputs for + Add Context */}
      <input
        ref={audioFileInputRef}
        type="file"
        accept="audio/*,.wav,.webm,.mp3,.m4a,.ogg"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) uploadAudioFile(f);
        }}
      />
      <input
        ref={imageFileInputRef}
        type="file"
        accept="image/*,.pdf,.txt"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) uploadLabFile(f);
        }}
      />

      {/* Product Landing Page (Navbar + Hero + Features + Live Examples + Footer) */}
      {tab === "home" ? (
        <div className="product-page">
          <header className="product-nav">
            <div className="product-nav-inner">
              <a href="#top" className="sidebar-brand product-brand-link" style={{ padding: 0 }}>
                <img src="/images/doctor-scribe-logo.jpg" alt="Doctor Scribe logo" className="brand-logo-img" />
                <span>Doctor Scribe</span>
              </a>
              <nav className="product-nav-links" aria-label="Primary navigation">
                <a href="#demo-video" className="nav-anchor">Demo Video</a>
                <a href="#features" className="nav-anchor">Features</a>
                <a href="#workflow" className="nav-anchor">How It Works</a>
                <a href="#examples" className="nav-anchor">Live Examples</a>
                <button
                  type="button"
                  className="theme-toggle-btn"
                  title="Switch light or dark theme"
                  onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
                >
                  {theme === "dark" ? "☀ Light" : "🌙 Dark"}
                </button>
                <button className="btn btn-ghost btn-sm" onClick={() => { setTab("admin"); runAdminEvals(evalDay); }}>
                  Admin &amp; Evals
                </button>
                <button className="btn btn-primary btn-sm" onClick={() => setTab("consult")}>
                  Open Workspace →
                </button>
                <button
                  type="button"
                  className="mobile-nav-toggle"
                  aria-label="Toggle navigation menu"
                  aria-expanded={mobileNavOpen}
                  onClick={() => setMobileNavOpen((v) => !v)}
                >
                  {mobileNavOpen ? "✕" : "☰"}
                </button>
              </nav>
            </div>
            {mobileNavOpen && (
              <div className="mobile-nav-drawer">
                <a href="#demo-video" onClick={() => setMobileNavOpen(false)}>Demo Video</a>
                <a href="#features" onClick={() => setMobileNavOpen(false)}>Features</a>
                <a href="#workflow" onClick={() => setMobileNavOpen(false)}>How It Works</a>
                <a href="#examples" onClick={() => setMobileNavOpen(false)}>Live Examples</a>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => { setMobileNavOpen(false); setTab("admin"); runAdminEvals(evalDay); }}
                >
                  Admin &amp; Evals
                </button>
              </div>
            )}
          </header>

          <main id="top" className="product-main">
            <section className="hero-banner">
              <div className="hero-banner-left">
                <div className="hero-banner-pill">Namaste, Doctor · Agentic OPD Scribe</div>
                <h1>Doctor Scribe</h1>
                <p className="hero-lead">An Indian OPD scribe for every consultation</p>
                <p className="hero-desc">
                  Listens across 2–4+ speakers in Hinglish, Hindi &amp; English. Hands back verified prescriptions
                  with ALL CAPS generic salts, Rule 65 math, and 1-click sign-off.
                </p>
                <div className="hero-ctas" style={{ justifyContent: "flex-start" }}>
                  <button className="btn hero-btn-white" onClick={() => setTab("consult")}>
                    Start New Consult →
                  </button>
                  <a className="btn hero-btn-outline" href="#examples">
                    Try Live Examples
                  </a>
                </div>
              </div>

              <div className="hero-banner-right">
                <div className="hero-mock-card">
                  <div className="mock-head">
                    <div className="mock-head-left">
                      <span className="mock-mic-badge">🎙</span>
                      <div>
                        <strong>OPD Consultation</strong>
                        <div className="muted" style={{ fontSize: "0.74rem" }}>Listening · Hinglish + Hindi + English</div>
                      </div>
                    </div>
                    <span className="mock-rec-dot" />
                  </div>

                  <div className="mock-wave" aria-hidden="true">
                    {[18, 30, 22, 38, 28, 42, 24, 34, 20, 40, 26, 36, 18, 28, 14, 10, 14, 10, 12, 8].map((h, i) => (
                      <span key={i} className={`wave-bar ${i < 13 ? "active" : ""}`} style={{ height: `${h}px` }} />
                    ))}
                  </div>

                  <div className="mock-section-label">PRESCRIPTION (Rx)</div>
                  <div className="mock-line-row">
                    <span className="mock-sq" />
                    <div className="mock-pill-text">Pan-D · PANTOPRAZOLE 40 MG + DOMPERIDONE 30 MG · 5 tablets</div>
                  </div>
                  <div className="mock-line-row">
                    <span className="mock-sq" />
                    <div className="mock-pill-text">Crocin 500 · PARACETAMOL · 3 tablets (half tab)</div>
                  </div>

                  <div className="mock-section-label" style={{ marginTop: 12 }}>SAFETY GATE</div>
                  <div className="mock-line-row">
                    <span className="mock-check">✓</span>
                    <div className="mock-pill-text">Verbatim quotes, allergy negation &amp; Rule 65 verified</div>
                  </div>
                </div>
              </div>
            </section>

            <div className="trust-strip-card">
              <span>Doctor Sign-Off Required</span>
              <span>Zero Raw Audio Stored</span>
              <span>Generic Salt + openFDA Safety</span>
              <span>ABDM / FHIR R4 Ready</span>
            </div>

            <section className="showcase-band">
              <div className="showcase-pill">One clinical harness</div>
              <h2>From solo GP clinics to multi-specialty OPDs</h2>
              <div className="showcase-grid">
                <div className="showcase-card featured">
                  <svg viewBox="0 0 24 24" className="showcase-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
                    <path d="M3 10.5L12 3l9 7.5V20a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-9.5z" />
                    <path d="M12 10v6M9 13h6" />
                  </svg>
                  <strong>Solo GP Clinics</strong>
                  <span>Fast OPD notes</span>
                </div>
                <div className="showcase-card">
                  <svg viewBox="0 0 24 24" className="showcase-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
                    <circle cx="12" cy="8" r="4" />
                    <path d="M5 20a7 7 0 0 1 14 0" />
                  </svg>
                  <strong>Pediatric OPDs</strong>
                  <span>Weight &amp; half-dose math</span>
                </div>
                <div className="showcase-card">
                  <svg viewBox="0 0 24 24" className="showcase-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
                    <circle cx="9" cy="8" r="3" />
                    <circle cx="16" cy="9" r="2.5" />
                    <path d="M3 19a6 6 0 0 1 12 0M14 19a4.5 4.5 0 0 1 7 0" />
                  </svg>
                  <strong>Family Consults</strong>
                  <span>2–4+ speaker roles</span>
                </div>
                <div className="showcase-card">
                  <svg viewBox="0 0 24 24" className="showcase-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
                    <rect x="4" y="4" width="16" height="16" rx="3" />
                    <path d="M8 12h8M8 16h5M8 8h8" />
                  </svg>
                  <strong>Chronic Care</strong>
                  <span>Longitudinal history</span>
                </div>
                <div className="showcase-card">
                  <svg viewBox="0 0 24 24" className="showcase-icon" fill="none" stroke="currentColor" strokeWidth="1.8">
                    <path d="M4 20h16M6 20V8l6-4 6 4v12" />
                    <path d="M10 12h4M12 10v4" />
                  </svg>
                  <strong>Hospital EMRs</strong>
                  <span>FHIR &amp; ABDM ready</span>
                </div>
              </div>
              <p className="showcase-foot">
                Built for how doctors and patients actually speak across India&apos;s languages and accents
              </p>
            </section>

            <section className="product-section media-showcase-section">
              <div className="media-showcase-grid">
                <article className="media-card">
                  <div className="media-card-frame">
                    <img
                      src="/images/opd-consultation.jpg"
                      alt="Indian OPD doctor consulting a patient with ambient voice capture"
                      loading="lazy"
                    />
                  </div>
                  <div className="media-card-body">
                    <span className="media-tag">Ambient OPD Capture</span>
                    <h3>Listen Naturally, Zero Typing</h3>
                    <p>
                      Speak freely in Hinglish, Hindi, or English with patients and attendants while Doctor Scribe separates speakers and captures vitals, allergies, and prescriptions.
                    </p>
                  </div>
                </article>
                <article className="media-card">
                  <div className="media-card-frame">
                    <img
                      src="/images/safety-fhir-flow.jpg"
                      alt="Safety verification, Rule 65 math, and FHIR R4 export workflow"
                      loading="lazy"
                    />
                  </div>
                  <div className="media-card-body">
                    <span className="media-tag">Doctor-in-the-Loop Guardrails</span>
                    <h3>Verified Drafts Before Every Export</h3>
                    <p>
                      Every prescription passes deterministic negation, Rule 65 dispense math, ICD-10 coding, and source-quote checks—and stays locked until you click Approve &amp; Sign Off.
                    </p>
                  </div>
                </article>
                <article className="media-card">
                  <div className="media-card-frame">
                    <img
                      src="/images/patient-followup.jpg"
                      alt="Indian patient viewing a simplified prescription card and follow-up chat on her phone"
                      loading="lazy"
                    />
                  </div>
                  <div className="media-card-body">
                    <span className="media-tag">Follow-Up Enhancements</span>
                    <h3>Guided Care After the Visit</h3>
                    <p>
                      Share a signed, expiring link with a Grade-6 EN/Hinglish/हिंदी dosing card, urgent red flags, and optional read-only Q&amp;A governed by your clinic settings.
                    </p>
                  </div>
                </article>
              </div>
            </section>

            <section id="demo-video" className="product-section">
              <div className="video-header-row">
                <div>
                  <h2>See Doctor Scribe in Action</h2>
                  <p className="muted">Watch real end-to-end OPD consults from ambient audio to approved A4 Rx, SOAP note, and FHIR export.</p>
                </div>
                <div className="segmented-tabs" role="tablist" aria-label="Demo video mode">
                  <button
                    type="button"
                    className={`seg-btn ${activeDemoVideo === "e2e" ? "active" : ""}`}
                    onClick={() => setActiveDemoVideo("e2e")}
                  >
                    Full Consult Flow
                  </button>
                  <button
                    type="button"
                    className={`seg-btn ${activeDemoVideo === "stream" ? "active" : ""}`}
                    onClick={() => setActiveDemoVideo("stream")}
                  >
                    Live Audio Streaming
                  </button>
                </div>
              </div>
              <div className="video-showcase-card">
                <video
                  key={activeDemoVideo}
                  className="product-video"
                  controls
                  playsInline
                  preload="metadata"
                  src={activeDemoVideo === "stream" ? "/videos/demo_stream_e2e.mp4" : "/videos/demo_e2e.mp4"}
                />
                <div className="video-caption-bar">
                  <span>
                    {activeDemoVideo === "stream"
                      ? "Real-time microphone streaming with live speaker captions, safety audit, and doctor sign-off."
                      : "End-to-end OPD consultation: Hinglish diarization, Rule 65 math, source-quote highlighting, and export."}
                  </span>
                </div>
              </div>
            </section>

            <section id="features" className="product-section">
              <div className="carousel-head">
                <div>
                  <h2>Designed for Real Indian Clinics</h2>
                  <p className="muted">Calm, fast, and deterministic safety checks so you spend less time typing and more time with patients.</p>
                </div>
              </div>
              <div className="bento-grid">
                <article className="bento-card bento-wide bento-white bento-tilt-l">
                  <div className="bento-content">
                    <span className="bento-tag">Audio &amp; Diarization</span>
                    <h3>Mixed-Language Diarization</h3>
                    <p>Handles natural Hinglish, Hindi, and English across 2 to 4+ speakers without translating away clinical nuance.</p>
                    <div className="bento-stat">2–4+ speakers · Hinglish / HI / EN</div>
                  </div>
                  <svg className="bento-icon" viewBox="0 0 48 48" fill="none" aria-hidden="true">
                    <rect x="6" y="18" width="6" height="12" rx="3" stroke="currentColor" strokeWidth="2.5" />
                    <rect x="16" y="10" width="6" height="28" rx="3" fill="#0f766e" stroke="currentColor" strokeWidth="2.5" />
                    <rect x="26" y="15" width="6" height="18" rx="3" stroke="currentColor" strokeWidth="2.5" />
                    <rect x="36" y="20" width="6" height="8" rx="3" fill="#14b8a6" stroke="currentColor" strokeWidth="2.5" />
                  </svg>
                </article>

                <article className="bento-card bento-narrow bento-mint bento-tilt-r">
                  <div className="bento-content">
                    <span className="bento-tag">Safety Gate</span>
                    <h3>Generic Matching &amp; Rule 65</h3>
                    <p>Matches Indian brands to ALL CAPS generic salts and computes exact tablet, syrup, and drop quantities.</p>
                    <div className="bento-stat">ALL CAPS salt · Exact dispense qty</div>
                  </div>
                  <svg className="bento-icon" viewBox="0 0 48 48" fill="none" aria-hidden="true">
                    <rect x="8" y="8" width="32" height="32" rx="8" fill="#ffffff" stroke="currentColor" strokeWidth="2.5" />
                    <path d="M24 16v16M16 24h16" stroke="#0f766e" strokeWidth="4" strokeLinecap="round" />
                  </svg>
                </article>

                <article className="bento-card bento-narrow bento-blush bento-tilt-r">
                  <div className="bento-content">
                    <span className="bento-tag">EHR &amp; Export</span>
                    <h3>Ready-to-Sign A4 PDF &amp; FHIR</h3>
                    <p>Locked until Approve &amp; Sign Off — then print A4 Rx PDF or push ICD-10 &amp; ABDM-coded FHIR R4 bundles.</p>
                    <div className="bento-stat">0 unapproved exports · 403 gated</div>
                  </div>
                  <svg className="bento-icon" viewBox="0 0 48 48" fill="none" aria-hidden="true">
                    <rect x="10" y="6" width="28" height="36" rx="6" fill="#ffffff" stroke="currentColor" strokeWidth="2.5" />
                    <path d="M17 16h14M17 24h14M17 32h9" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" />
                  </svg>
                </article>

                <article className="bento-card bento-wide bento-butter bento-tilt-l">
                  <div className="bento-content">
                    <span className="bento-tag">Clinical Safety</span>
                    <h3>openFDA &amp; 100% Exact Checks</h3>
                    <p>Every quantity, quote check, and drug-salt warning comes straight from deterministic tools — nothing is guessed.</p>
                    <div className="bento-stat">5 deterministic safety rules</div>
                  </div>
                  <svg className="bento-icon" viewBox="0 0 48 48" fill="none" aria-hidden="true">
                    <rect x="6" y="10" width="36" height="28" rx="6" fill="#ffffff" stroke="currentColor" strokeWidth="2.5" />
                    <path d="M13 30l8-9 6 6 9-11" stroke="#be123c" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
                    <circle cx="36" cy="16" r="2.5" fill="#be123c" />
                  </svg>
                </article>

                <article className="bento-card bento-wide bento-sky bento-tilt-l">
                  <div className="bento-content">
                    <span className="bento-tag">Clinical Views</span>
                    <h3>OPD Rx &amp; SOAP Note Views</h3>
                    <p>Switch cleanly between an Indian OPD prescription table and a structured SOAP note with click-to-highlight quotes.</p>
                    <div className="bento-stat">≤ 3 clicks to review &amp; sign</div>
                  </div>
                  <svg className="bento-icon" viewBox="0 0 48 48" fill="none" aria-hidden="true">
                    <rect x="6" y="10" width="16" height="28" rx="4" fill="#ffffff" stroke="currentColor" strokeWidth="2.5" />
                    <rect x="26" y="10" width="16" height="28" rx="4" fill="#e0f2fe" stroke="currentColor" strokeWidth="2.5" />
                  </svg>
                </article>

                <article className="bento-card bento-narrow bento-lavender bento-tilt-r">
                  <div className="bento-content">
                    <span className="bento-tag">Multimodal &amp; Memory</span>
                    <h3>Lab OCR &amp; Patient Q&amp;A</h3>
                    <p>Extract LOINC/UCUM labs and ask multi-step questions grounded strictly in approved visit history.</p>
                    <div className="bento-stat">6 read-only clinical tools</div>
                  </div>
                  <svg className="bento-icon" viewBox="0 0 48 48" fill="none" aria-hidden="true">
                    <circle cx="21" cy="21" r="11" fill="#ffffff" stroke="currentColor" strokeWidth="2.5" />
                    <path d="M29.5 29.5L40 40" stroke="#6d28d9" strokeWidth="3.5" strokeLinecap="round" />
                  </svg>
                </article>
              </div>
            </section>

            <section id="workflow" className="product-section journey-section">
              <div className="journey-head">
                <span className="bento-tag">A Day in a Busy Indian OPD</span>
                <h2>From 3 Minutes of Chaos to a Safe, Signed Prescription</h2>
                <p className="muted">
                  Every clinic faces the same hidden pressure — here is how Doctor Scribe turns real consultation friction into calm, confident care.
                </p>
              </div>
              <div className="journey-track">
                {[
                  {
                    moment: "Everyone speaks at once",
                    pain: "Patient, family, and doctor jump between Hindi, Hinglish, and English in 90 seconds. Typing breaks eye contact and drops nuance.",
                    win: "Just talk naturally. Doctor Scribe captures 2–4+ voices cleanly and remembers who said what, so you stay focused on your patient.",
                  },
                  {
                    moment: "One misread line risks safety",
                    pain: "“Kal raat Dolo 650 diya tha” or “koi allergy nahi hai” can silently turn into a wrong medicine, duplicate salt, or missed allergy.",
                    win: "Every medicine is double-checked for generic salt, exact quantity, allergies, and the exact spoken line before you even review it.",
                  },
                  {
                    moment: "Signing blind isn’t an option",
                    pain: "When 40 patients are waiting outside, doctors can’t trust black-box guesses or waste minutes hunting through messy notes.",
                    win: "Click any field to hear where it came from in the conversation, confirm flagged items in seconds, and print a clean A4 Rx only after you sign.",
                  },
                  {
                    moment: "Clinics need trust that compounds",
                    pain: "Most apps stop once a note is typed — clinic owners have no visibility into safety rates, edit effort, or repeat-visit history.",
                    win: "Every approved visit builds a private longitudinal record and quality scorecard automatically, helping the whole clinic get sharper over time.",
                  },
                ].map((stage, idx) => (
                  <div key={stage.moment} className="journey-row">
                    <div className="journey-card journey-pain">
                      <span className="journey-badge pain">The Problem</span>
                      <h3>{stage.moment}</h3>
                      <p>{stage.pain}</p>
                    </div>
                    <div className="journey-connector" aria-hidden="true">
                      <span className="journey-dot">{idx === 3 ? "✓" : "→"}</span>
                    </div>
                    <div className="journey-card journey-win">
                      <span className="journey-badge win">With Doctor Scribe</span>
                      <p>{stage.win}</p>
                    </div>
                  </div>
                ))}
              </div>
            </section>

            <section id="followup" className="product-section">
              <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-2">
                <div className="flex flex-col gap-4">
                  <div className="showcase-pill self-start">Follow-Up Enhancements · Opt-In</div>
                  <h2 className="m-0">Care doesn&apos;t stop when the visit ends</h2>
                  <p className="muted m-0 text-sm leading-relaxed">
                    Patients forget verbal dosing instructions the moment they leave the OPD. One click after
                    sign-off shares a clear, plain-language visit card — no app download required.
                  </p>
                  <div className="flex flex-col gap-3 pt-1">
                    <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3.5">
                      <div className="text-sm font-bold text-[var(--text)]">1. Simple Grade-6 Summary (EN · Hinglish · हिंदी)</div>
                      <p className="muted mt-1 mb-0 text-xs">
                        Converts 1-0-1 / BD / TDS prescriptions into clear morning, afternoon, and night schedules
                        with before/after food timing and urgent red flags.
                      </p>
                    </div>
                    <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3.5">
                      <div className="text-sm font-bold text-[var(--text)]">2. Signed, Revocable Magic Link</div>
                      <p className="muted mt-1 mb-0 text-xs">
                        HMAC-signed expiring links with instant revocation (jti) and zero raw patient IDs in URLs.
                        Shows only doctor-approved visits and prior history.
                      </p>
                    </div>
                    <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3.5">
                      <div className="text-sm font-bold text-[var(--text)]">3. Guardrailed Patient Q&amp;A (Off by Default)</div>
                      <p className="muted mt-1 mb-0 text-xs">
                        Controlled per clinic in Settings. Runs through our governed harness agent with read-only
                        tools, non-prescribing rules, and automatic emergency escalation.
                      </p>
                    </div>
                  </div>
                </div>

                {/* Mobile Patient Portal Mockup */}
                <div className="mx-auto w-full max-w-[340px] rounded-[28px] border-2 border-[var(--border)] bg-[var(--surface)] p-3 shadow-xl">
                  <div className="mx-auto mb-3 h-1.5 w-16 rounded-full bg-[var(--border)]" aria-hidden="true" />
                  <div className="flex flex-col gap-2.5 rounded-2xl bg-[var(--bg)] p-3">
                    <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-xs font-bold text-[var(--primary)]">Dr. Rajesh Sharma</div>
                          <div className="text-[10px] text-[var(--muted)]">City OPD Clinic · Verified Visit</div>
                        </div>
                        <span className="rounded-full bg-[var(--ok-soft)] px-2 py-0.5 text-[10px] font-semibold text-[var(--ok)]">
                          Approved
                        </span>
                      </div>
                      <div className="mt-2 flex gap-1 text-[10px] font-semibold">
                        <span className="rounded-full bg-[var(--primary)] px-2 py-0.5 text-white">Hinglish</span>
                        <span className="rounded-full border border-[var(--border)] px-2 py-0.5 text-[var(--muted)]">EN</span>
                        <span className="rounded-full border border-[var(--border)] px-2 py-0.5 text-[var(--muted)]">हिंदी</span>
                      </div>
                    </div>

                    <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3">
                      <div className="flex items-center justify-between text-xs font-bold text-[var(--text)]">
                        <span>Metformin 500</span>
                        <span className="rounded-full bg-[var(--surface-subtle)] px-2 py-0.5 text-[10px] font-medium text-[var(--muted)]">30 days</span>
                      </div>
                      <div className="text-[10px] font-semibold uppercase text-[var(--primary)]">METFORMIN</div>
                      <div className="mt-2 flex flex-wrap gap-1.5 text-[10px]">
                        <span className="rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] px-2 py-0.5 font-medium">
                          Subah · Raat
                        </span>
                        <span className="rounded-full border border-[var(--border)] px-2 py-0.5 text-[var(--muted)]">
                          Khaane ke baad
                        </span>
                      </div>
                    </div>

                    <div className="rounded-xl border border-red-200 bg-red-50/80 px-3 py-2 text-[10px] font-medium text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
                      <strong>Turant dikhayein agar:</strong> Chakkar ya saans lene mein takleef ho.
                    </div>

                    <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-2.5 text-[10px]">
                      <div className="ml-auto mb-1.5 w-fit rounded-lg bg-[var(--primary)] px-2.5 py-1 text-white">
                        Metformin kab leni hai?
                      </div>
                      <div className="rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] px-2.5 py-1.5 text-[var(--text)]">
                        Subah aur raat khaane ke baad. Dose badalne se pehle Dr. Sharma se poochein.
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            <section id="examples" className="product-section">
              <div className="carousel-head">
                <div>
                  <h2>Try Real OPD Examples Live</h2>
                  <p className="muted">Pick any clinical scenario below to launch it straight inside the Doctor Scribe workspace.</p>
                </div>
                <div className="actions-inline">
                  <button
                    className="btn btn-ghost btn-sm"
                    aria-label="Scroll examples left"
                    onClick={() => examplesTrackRef.current?.scrollBy({ left: -340, behavior: "smooth" })}
                  >
                    ←
                  </button>
                  <button
                    className="btn btn-ghost btn-sm"
                    aria-label="Scroll examples right"
                    onClick={() => examplesTrackRef.current?.scrollBy({ left: 340, behavior: "smooth" })}
                  >
                    →
                  </button>
                </div>
              </div>
              <div ref={examplesTrackRef} className="slide-track">
                {demos.map((c) => (
                  <div key={c.id} className="feature-card example-card slide-card">
                    <div>
                      <span className="pill">{c.patient_id}</span>
                      <h3 style={{ marginTop: 10 }}>{c.title}</h3>
                      <p className="muted" style={{ marginTop: 6 }}>
                        {c.transcript.slice(0, 2).map((t) => t.text).join(" · ")}
                      </p>
                    </div>
                    <button
                      className="btn btn-primary btn-sm"
                      style={{ marginTop: 12, alignSelf: "flex-start" }}
                      onClick={() => {
                        setPatientId(c.patient_id);
                        runExtract(c.transcript, c.patient_id);
                      }}
                    >
                      Try in Workspace →
                    </button>
                  </div>
                ))}
              </div>
            </section>

            <section className="product-section story-band">
              <div className="showcase-pill">Configurable Clinical Harness</div>
              <h2>Onboard any hospital, doctor, or specialty on one harness</h2>
              <p className="story-lead">
                Indian clinics run on rapid Hinglish, overlapping family voices, regional accents, and patchy Wi-Fi.
                Each doctor or hospital plugs into the same safety-first harness with their own clinic letterhead,
                specialty context, dosing style, and patient records — without changing the core pipeline.
              </p>
              <div className="steps-grid">
                <div className="step-card">
                  <h3>1. Accent-Rich Indian Speech</h3>
                  <p>
                    Handles code-mixed Hindi, Hinglish, and Indian English across 2–4+ speakers at low bandwidth,
                    with automatic multi-provider speech failover.
                  </p>
                </div>
                <div className="step-card">
                  <h3>2. Plug-and-Play Onboarding</h3>
                  <p>
                    Configure per-doctor preferences, specialty rules, clinic letterhead, and hospital EMR/FHIR
                    connectors on top of one reusable harness.
                  </p>
                </div>
                <div className="step-card">
                  <h3>3. Safety Gate &amp; Patient Memory</h3>
                  <p>
                    Verifies Indian brand-to-salt mapping, Rule 65 quantities, negation flips, and prior allergy conflicts
                    before unlocking A4 print or EHR export.
                  </p>
                </div>
              </div>
            </section>

            <section className="product-section">
              <h2>Frequently Asked Questions</h2>
              <p className="muted">Built for clinical trust, privacy, and zero-friction OPD adoption.</p>
              <div className="faq-list">
                <details className="faq-item" open>
                  <summary>Is patient consultation audio stored after the note is drafted?</summary>
                  <p>
                    No. Raw audio is cleared immediately after speech-to-text transcription and is never saved into
                    cross-session doctor or patient memory.
                  </p>
                </details>
                <details className="faq-item">
                  <summary>Which Indian languages and multi-speaker setups are supported?</summary>
                  <p>
                    Doctor Scribe handles natural code-mixed Hinglish, Hindi, and Indian English across 2–4+ speakers
                    (Doctor, Patient, Attendant, Nurse), and only doctor turns can populate prescriptions.
                  </p>
                </details>
                <details className="faq-item">
                  <summary>Can I customize specialty rules and prescription templates?</summary>
                  <p>
                    Yes. Under Settings → Specialty &amp; Editable Templates, you can switch between General Practice,
                    Pediatrics, Cardiology, and OB/GYN safety packs, edit section headings, and manage learned style rules.
                  </p>
                </details>
                <details className="faq-item">
                  <summary>Who approves prescriptions before printing or sharing?</summary>
                  <p>
                    Always the doctor. A4 Print and FHIR EHR export stay locked until you review
                    flagged items and click Approve &amp; Sign Off.
                  </p>
                </details>
                <details className="faq-item">
                  <summary>How does Doctor Scribe connect with hospital EMRs?</summary>
                  <p>
                    Approved visits can be exported as structured FHIR R4 bundles via our MCP EHR connector, alongside
                    local A4 printing and patient history Q&amp;A.
                  </p>
                </details>
              </div>
            </section>
          </main>

          <footer className="product-footer">
            <div className="product-footer-grid">
              <div className="footer-brand-col">
                <div className="sidebar-brand" style={{ padding: 0 }}>
                  <img src="/images/doctor-scribe-logo.jpg" alt="Doctor Scribe logo" className="brand-logo-img" />
                  <span>Doctor Scribe</span>
                </div>
                <p className="muted" style={{ marginTop: 8, maxWidth: 360 }}>
                  Doctor-in-the-loop clinical documentation assistant for Indian clinics. Every prescription and export requires explicit physician sign-off.
                </p>
                <div className="footer-badges">
                  <span className="pill">FHIR R4 &amp; ICD-10</span>
                  <span className="pill">Rule 65 Math</span>
                  <span className="pill pill-ok">Non-SaMD</span>
                </div>
              </div>
              <div className="footer-col">
                <div className="footer-col-title">Product</div>
                <a href="#demo-video">Demo Video</a>
                <a href="#features">Features</a>
                <a href="#workflow">How It Works</a>
                <a href="#examples">Live Examples</a>
              </div>
              <div className="footer-col">
                <div className="footer-col-title">Workspace</div>
                <button type="button" className="footer-link-btn" onClick={() => setTab("consult")}>Open Workspace</button>
                <button type="button" className="footer-link-btn" onClick={openPatientsTab}>Patients &amp; Q&amp;A</button>
                <button type="button" className="footer-link-btn" onClick={() => { setTab("settings"); loadMemory(); }}>Settings Studio</button>
                <button type="button" className="footer-link-btn" onClick={() => { setTab("admin"); runAdminEvals(evalDay); }}>Admin &amp; Evals</button>
              </div>
            </div>
            <div className="product-footer-copy">
              <span>© 2026 Doctor Scribe · Built for Indian General Practice</span>
              <span>Physician review &amp; sign-off required before every export</span>
            </div>
          </footer>
        </div>
      ) : (
      <>
      {/* Mobile Workspace Topbar */}
      <div className="mobile-topbar no-print">
        <div className="mobile-topbar-left">
          <button
            type="button"
            className="mobile-nav-toggle"
            aria-label="Open sidebar menu"
            aria-expanded={mobileSidebarOpen}
            onClick={() => setMobileSidebarOpen((v) => !v)}
          >
            {mobileSidebarOpen ? "✕" : "☰"}
          </button>
          <img src="/images/doctor-scribe-logo.jpg" alt="Doctor Scribe logo" className="brand-logo-img" />
          <strong>Doctor Scribe</strong>
        </div>
        <button className="btn btn-primary btn-sm" onClick={() => { setMobileSidebarOpen(false); startNewConsult(); }}>
          + New
        </button>
      </div>
      {mobileSidebarOpen && (
        <div
          className="sidebar-backdrop no-print"
          aria-hidden="true"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      {/* Left Sidebar */}
      <aside className={`sidebar no-print ${mobileSidebarOpen ? "open" : ""}`}>
        <div className="sidebar-brand">
          <img src="/images/doctor-scribe-logo.jpg" alt="Doctor Scribe logo" className="brand-logo-img" />
          <span>Doctor Scribe</span>
          <button
            type="button"
            className="sidebar-close-btn"
            aria-label="Close sidebar"
            onClick={() => setMobileSidebarOpen(false)}
          >
            ✕
          </button>
        </div>

        <button className="new-session-btn" onClick={() => { setMobileSidebarOpen(false); startNewConsult(); }}>
          <span>+</span> New Consult
        </button>

        <div className="sidebar-label">Recent Sessions</div>
        {recentSessions.length > 3 && (
          <input
            className="sidebar-search"
            value={sessionSearch}
            onChange={(e) => setSessionSearch(e.target.value)}
            placeholder="Filter patient or ID…"
          />
        )}
        <div className="session-list">
          {recentSessions.length === 0 ? (
            <p className="muted" style={{ padding: "0 8px" }}>No sessions yet.</p>
          ) : (
            recentSessions
              .filter((s) => {
                const q = sessionSearch.trim().toLowerCase();
                if (!q) return true;
                return (
                  String(s.patient_id || "").toLowerCase().includes(q) ||
                  String(s.session_id || "").toLowerCase().includes(q) ||
                  String(s.status || "").toLowerCase().includes(q)
                );
              })
              .map((s) => (
              <button
                key={s.session_id}
                className={`session-item ${sessionId === s.session_id && tab === "consult" ? "active" : ""}`}
                onClick={() => { setMobileSidebarOpen(false); openSidebarSession(s); }}
              >
                <div className="session-item-top">
                  <span>{s.patient_id}</span>
                  <span
                    className={`dot-status ${
                      s.status === "approved"
                        ? "dot-approved"
                        : s.status === "failed"
                        ? "dot-failed"
                        : "dot-draft"
                    }`}
                  />
                </div>
                <div className="session-item-sub">
                  {s.session_id} · {s.status} · {String(s.created_at || "").slice(0, 10)}
                </div>
              </button>
            ))
          )}
        </div>

        <div className="sidebar-footer">
          <button
            type="button"
            className="nav-link"
            onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
          >
            {theme === "dark" ? (
              <span className="inline-flex items-center gap-2"><Sun className="h-4 w-4" aria-hidden="true" />Light Mode</span>
            ) : (
              <span className="inline-flex items-center gap-2"><Moon className="h-4 w-4" aria-hidden="true" />Dark Mode</span>
            )}
          </button>
          <button className="nav-link" title="Open the Doctor Scribe overview page" onClick={() => { setMobileSidebarOpen(false); setTab("home"); }}>
            <span className="inline-flex items-center gap-2"><Home className="h-4 w-4" aria-hidden="true" />Product Home</span>
          </button>
          <button className={`nav-link ${tab === "patients" ? "active" : ""}`} title="View approved visit history and ask follow-up questions" onClick={() => { setMobileSidebarOpen(false); openPatientsTab(); }}>
            <span className="inline-flex items-center gap-2"><Users className="h-4 w-4" aria-hidden="true" />Patients</span>
          </button>
          <button
            className={`nav-link ${tab === "settings" ? "active" : ""}`}
            title="Configure clinic letterhead, specialty pack & template"
            onClick={() => {
              setMobileSidebarOpen(false);
              setTab("settings");
              loadMemory();
            }}
          >
            <span className="inline-flex items-center gap-2"><Settings className="h-4 w-4" aria-hidden="true" />Settings</span>
          </button>
          <button
            className={`nav-link ${tab === "admin" ? "active" : ""}`}
            title="Inspect agents, tools, session logs & safety evaluations"
            onClick={() => {
              setMobileSidebarOpen(false);
              setTab("admin");
              runAdminEvals(evalDay);
            }}
          >
            <span className="inline-flex items-center gap-2"><ShieldCheck className="h-4 w-4" aria-hidden="true" />Admin</span>
          </button>
          <div className="doctor-chip">
            {settings.doctor_name || "Dr. Rajesh Sharma"} ·{" "}
            {({
              general_practice: "General Practice",
              pediatrics: "Pediatrics",
              cardiology: "Cardiology",
              obgyn: "OB/GYN",
            }[settings.specialty || "general_practice"] || "General Practice")}
          </div>
        </div>
      </aside>

      {/* Main Workspace */}
      <div className="workspace">
        <div className="workspace-scroll">
          <div className="workspace-inner">
            {tab === "consult" && (
              <>
                {status && !isBusy && (
                  <div className="status-msg no-print" style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                    <span>{status}</span>
                    {sharedPortalUrl && (status === "Link copied!" || status === "Patient link ready:") && (
                      <a
                        href={sharedPortalUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        style={{ color: "var(--primary)", fontWeight: 700, textDecoration: "underline" }}
                      >
                        Open patient view ↗
                      </a>
                    )}
                  </div>
                )}

                {labReport && (
                  <div className="card no-print" style={{ marginBottom: 14 }}>
                    <div className="card-head">
                      <h3>Lab Report (LOINC / UCUM Normalized) — {labReport.filename}</h3>
                      <button className="btn btn-ghost btn-sm" onClick={() => setLabReport(null)}>
                        Dismiss
                      </button>
                    </div>
                    <table className="rx-table">
                      <thead>
                        <tr>
                          <th>Test</th>
                          <th>LOINC</th>
                          <th>Value</th>
                          <th>UCUM Unit</th>
                          <th>Flag</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(labReport.results || []).length === 0 ? (
                          <tr><td colSpan={5} className="muted">No structured readings found.</td></tr>
                        ) : (
                          labReport.results.map((r, idx) => (
                            <tr key={idx}>
                              <td><strong>{r.test_name}</strong></td>
                              <td><code>{r.loinc_code || "—"}</code></td>
                              <td>{String(r.value ?? "—")}</td>
                              <td>{r.unit || "—"}</td>
                              <td>{r.flag || "—"}</td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                )}

                {listening && (
                  <div className="listening-card no-print">
                    <div className="listening-row">
                      <span className="pulse-dot" />
                      <strong>Listening…</strong>
                      <span>{`${mm}:${ss}`}</span>
                      <span className="pill">Multi-speaker capture active</span>
                      <button className="btn btn-danger" onClick={stopListening}>
                        Stop &amp; Draft Rx
                      </button>
                    </div>
                    <p className="live-captions">
                      {streamStats.chunks > 0
                        ? `Streaming audio via SEP WebSocket · ${streamStats.chunks} chunk(s) (${Math.round(streamStats.bytes / 1024)} KB)`
                        : "Speak naturally in English, Hindi, or Hinglish…"}
                    </p>
                  </div>
                )}

                {!draft && !listening && isBusy && (
                  <div className="no-print">
                    {pendingTranscript.length > 0 ? (
                      <div className="split-pane">
                        <aside className="card transcript-pane">
                          <div className="card-head">
                            <h3>Consultation Transcript</h3>
                            <span className="muted">{pendingTranscript.length} turn(s)</span>
                          </div>
                          <div className="transcript-list">
                            {pendingTranscript.map((t, i) => (
                              <div key={i} className="turn">
                                <div className="turn-label">{t.speaker_id || "S0"}</div>
                                <div>{t.text}</div>
                              </div>
                            ))}
                          </div>
                        </aside>
                        <section className="card note-pane processing-card">
                          <div className="processing-row">
                            <span className="spinner-dot" />
                            <div>
                              <strong>{status || "Drafting clinical note…"}</strong>
                              <p className="muted" style={{ marginTop: 4 }}>
                                Extracting intake &amp; prescription in parallel and verifying safety rules.
                              </p>
                            </div>
                          </div>
                          <div className="skeleton-line wide" />
                          <div className="skeleton-line" />
                          <div className="skeleton-line short" />
                        </section>
                      </div>
                    ) : (
                      <div className="card processing-card" style={{ maxWidth: 520, margin: "48px auto" }}>
                        <div className="processing-row">
                          <span className="spinner-dot" />
                          <div>
                            <strong>{status || "Processing consultation…"}</strong>
                            <p className="muted" style={{ marginTop: 4 }}>
                              Transcribing speech and identifying speakers…
                            </p>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {!draft && !listening && !isBusy && pendingTranscript.length === 0 && workspaceAskMessages.length === 0 && !workspaceAskLoading && (
                  <div className="hero-chat-stage no-print">
                    <div className="hero-stage-head">
                      <h2>Ready for {patientId.trim() || "next patient"}</h2>
                      <p className="muted">
                        Record a consultation to draft an Rx, or ask a question about medicines and past visits.
                      </p>
                    </div>

                    <div className="mode-pill-switcher" role="tablist" aria-label="Workspace mode" style={{ marginTop: 0, marginBottom: 18 }}>
                      {[
                        { id: "scribe", label: "Draft Rx", icon: Stethoscope, tip: "Listen across 2–4+ speakers & draft a verified OPD Rx" },
                        { id: "evidence", label: "Ask Question", icon: MessageSquareText, tip: "Ask about drug safety, ICD-10 codes & past visits" },
                        { id: "dictate", label: "Quick Note", icon: PenLine, tip: "Dictate or paste a single-speaker clinical note" },
                      ].map((m) => {
                        const Icon = m.icon;
                        return (
                          <button
                            key={m.id}
                            type="button"
                            role="tab"
                            aria-selected={consultMode === m.id}
                            title={m.tip}
                            className={`mode-pill-btn inline-flex items-center gap-1.5 ${consultMode === m.id ? "active" : ""}`}
                            onClick={() => setConsultMode(m.id)}
                          >
                            <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                            {m.label}
                          </button>
                        );
                      })}
                    </div>

                    <div className="hero-pill-box" style={{ position: "relative" }}>
                      {showContextMenu && (
                        <div className="context-popover" style={{ bottom: "calc(100% + 10px)", left: 0 }}>
                          <div className="popover-title">Add Context</div>
                          <button
                            className="popover-item"
                            onClick={() => {
                              setShowContextMenu(false);
                              audioFileInputRef.current?.click();
                            }}
                          >
                            <span>Audio file</span>
                            <span className="popover-tag">.wav / .webm</span>
                          </button>
                          <button
                            className="popover-item"
                            onClick={() => {
                              setShowContextMenu(false);
                              streamDemoAudio();
                            }}
                          >
                            <span>Stream Demo Audio</span>
                            <span className="popover-tag">Live WS</span>
                          </button>
                          <button
                            className="popover-item"
                            onClick={() => {
                              setShowContextMenu(false);
                              imageFileInputRef.current?.click();
                            }}
                          >
                            <span>Image / Lab report</span>
                            <span className="popover-tag">LOINC OCR</span>
                          </button>
                        </div>
                      )}
                      <img src="/images/doctor-scribe-logo.jpg" alt="" className="hero-pill-logo" />
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm inline-flex items-center justify-center"
                        aria-label="Add audio file, lab report, or stream demo audio"
                        title="Add audio file, lab report, or stream demo audio"
                        onClick={() => setShowContextMenu((v) => !v)}
                        style={{ borderRadius: "999px", padding: "6px" }}
                      >
                        <Plus className="h-4 w-4" aria-hidden="true" />
                      </button>
                      <input
                        className="patient-pill"
                        value={patientId}
                        onChange={(e) => setPatientId(e.target.value)}
                        title="Patient ID"
                        placeholder="Patient ID"
                        style={{ maxWidth: 118, fontSize: "0.78rem" }}
                      />
                      <input
                        className="hero-pill-input"
                        value={composerText}
                        onChange={(e) => setComposerText(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !e.shiftKey) {
                            e.preventDefault();
                            handleComposerSend();
                          }
                        }}
                        placeholder={
                          consultMode === "evidence"
                            ? askIntent === "explain"
                              ? "How would you explain an MRI scan to an anxious patient?"
                              : askIntent === "lookup"
                              ? "Look up Indian drug salt, ICD-10 code, or patient record…"
                              : askIntent === "compare"
                              ? "Compare two drugs or this patient's recent visits…"
                              : askIntent === "treat"
                              ? "Ask for Non-SaMD OPD reference dosing or template…"
                              : "Ask a clinical question, look up a drug, or search patient history…"
                            : consultMode === "dictate"
                            ? "Dictate or paste single-speaker clinical note…"
                            : "Paste consultation transcript or press Mic to listen…"
                        }
                      />
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm inline-flex items-center gap-1.5"
                        title="Start microphone recording"
                        onClick={() => {
                          if (consultMode === "evidence") setConsultMode("scribe");
                          startListening();
                        }}
                      >
                        <Mic className="h-3.5 w-3.5" aria-hidden="true" />
                        Mic
                      </button>
                      <button
                        type="button"
                        className="hero-send-btn inline-flex items-center justify-center"
                        disabled={!composerText.trim()}
                        aria-label="Send message"
                        title="Send"
                        onClick={handleComposerSend}
                      >
                        <ArrowUp className="h-4 w-4" aria-hidden="true" />
                      </button>
                    </div>

                    {consultMode === "evidence" ? (
                      <div className="intent-chip-row">
                        {[
                          { id: "lookup", label: "Check drug safety", icon: ShieldAlert, tip: "Lookup ALL CAPS generic salt, openFDA warnings & interactions", sample: "Check generic salt, interactions, and safety warnings for Pan-D" },
                          { id: "research", label: "Past visits & allergies", icon: History, tip: "Review approved history, vitals & allergies for this patient", sample: "Summarize past approved visits and any drug allergies" },
                          { id: "explain", label: "Explain to patient", icon: BookOpenText, tip: "Draft plain-language advice and red-flag instructions", sample: "Explain viral fever home care and red flags simply for a patient" },
                        ].map((chip) => {
                          const Icon = chip.icon;
                          return (
                            <button
                              key={chip.id}
                              type="button"
                              title={chip.tip}
                              className={`intent-chip intent-chip-soft inline-flex items-center gap-1.5 ${askIntent === chip.id ? "selected" : ""}`}
                              onClick={() => {
                                setAskIntent(chip.id);
                                setComposerText(chip.sample);
                              }}
                            >
                              <Icon className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                              {chip.label}
                            </button>
                          );
                        })}
                      </div>
                    ) : (
                      <p className="hero-mode-hint">
                        {consultMode === "dictate"
                          ? "Dictate or paste a single-speaker clinical note, then press Send."
                          : "Press Mic to listen across 2–4+ speakers, or paste a transcript."}
                      </p>
                    )}

                    <div className="demo-caption">Try a clinical scenario</div>
                    <div className="chip-row" style={{ marginTop: 8 }}>
                      {demos.map((c) => (
                        <button
                          key={c.id}
                          className="demo-chip"
                          onClick={() => {
                            setConsultMode("scribe");
                            setPatientId(c.patient_id);
                            runExtract(c.transcript, c.patient_id);
                          }}
                        >
                          {c.title}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {!draft && !listening && !isBusy && (workspaceAskMessages.length > 0 || workspaceAskLoading) && (
                  <div className="card no-print" style={{ maxWidth: 860, margin: "0 auto" }}>
                    <div className="card-head">
                      <div>
                        <h3>Clinical Evidence &amp; Ask · {patientId || "GENERAL"}</h3>
                        <span className="muted">
                          {askIntent ? `Intent: ${askIntent.toUpperCase()} · ` : ""}
                          Grounded in approved visits, Indian Drug Catalog &amp; ICD-10
                        </span>
                      </div>
                      <div className="actions-inline">
                        <button
                          className="btn btn-ghost btn-sm"
                          onClick={() => setConsultMode("scribe")}
                        >
                          Switch to Scribe
                        </button>
                        <button
                          className="btn btn-ghost btn-sm"
                          onClick={() => setWorkspaceAskMessages([])}
                        >
                          Clear Thread
                        </button>
                      </div>
                    </div>
                    <div className="transcript-list" style={{ maxHeight: 460 }}>
                      {workspaceAskMessages.map((m, i) => (
                        <div key={i} className={`turn ${m.role === "doctor" ? "role-doctor" : "role-patient"}`}>
                          <div className="turn-label">
                            {m.role === "doctor" ? `DOCTOR${m.intent ? ` · ${m.intent.toUpperCase()}` : ""}` : "DOCTOR SCRIBE"}
                          </div>
                          {m.role === "doctor" ? (
                            <div>{m.text}</div>
                          ) : (
                            <RichAgentContent text={m.text} blocks={m.blocks} />
                          )}
                        </div>
                      ))}
                      {workspaceAskLoading && (
                        <div className="turn role-patient">
                          <div className="turn-label">DOCTOR SCRIBE</div>
                          <div className="qa-thinking-row">
                            <span className="spinner-dot" />
                            <span className="muted">Checking clinical tools &amp; records…</span>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {!draft && !listening && !isBusy && pendingTranscript.length > 0 && (
                  <div className="card no-print">
                    <div className="card-head">
                      <h3>Preserved Transcript</h3>
                      <button className="btn btn-primary btn-sm" onClick={() => runExtract(pendingTranscript, patientId)}>
                        Retry Draft
                      </button>
                    </div>
                    <div className="transcript-list">
                      {pendingTranscript.map((t, i) => (
                        <div key={i} className="turn">
                          <div className="turn-label">{t.speaker_id || "S0"}</div>
                          <div>{t.text}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {draft && (
                  <>
                    <div className="session-header-bar no-print">
                      <div className="actions-inline">
                        <button className="btn btn-ghost btn-sm" onClick={startNewConsult}>
                          ← New Patient
                        </button>
                        <strong>{draft.patient_info?.name || patientId}</strong>
                        {!draft.doctor_approved && (
                          <span className="pill pill-warn">Draft — awaiting sign-off</span>
                        )}
                      </div>
                      <div className="actions-inline">
                        <button
                          className="btn btn-ghost btn-sm"
                          onClick={() => setShowTemplateModal(true)}
                          title="Preview active consultation template & specialty rules"
                        >
                          Template: {(CONSULT_TEMPLATES[settings.consult_template || "general_opd"] || CONSULT_TEMPLATES.general_opd).label}
                        </button>
                        <button
                          className="btn btn-ghost btn-sm"
                          disabled={!draft.doctor_approved}
                          onClick={handleDownloadPdf}
                        >
                          Download PDF
                        </button>
                        <button
                          className="btn btn-ghost btn-sm"
                          disabled={!draft.doctor_approved}
                          onClick={() => window.print()}
                        >
                          Print A4 Rx
                        </button>
                        <button
                          className="btn btn-ghost btn-sm"
                          disabled={!draft.doctor_approved}
                          onClick={handleFhirExport}
                        >
                          Send to EHR (FHIR)
                        </button>
                        <button
                          className="btn btn-ghost btn-sm"
                          disabled={!draft.doctor_approved}
                          onClick={handleSharePatientLink}
                          title="Copy WhatsApp-ready Grade-6 summary and signed patient visit link"
                        >
                          Share Link
                        </button>
                        <button
                          className="btn btn-success btn-sm"
                          disabled={Boolean(draft.doctor_approved)}
                          onClick={handleApprove}
                        >
                          {draft.doctor_approved ? "Approved ✓" : "Approve & Sign Off"}
                        </button>
                      </div>
                    </div>

                    <div className="split-pane">
                      <aside className="card transcript-pane no-print">
                        <div className="card-head">
                          <h3>Consultation Transcript</h3>
                          <span className="muted">{speakerIds.size} speaker(s)</span>
                        </div>
                        <div className="transcript-list">
                          {(() => {
                            const turns = draft.transcript || [];
                            const matchedIdx = findMatchedTurnIndex(turns, highlightTarget, draft.speaker_roles);
                            return turns.map((t, i) => {
                              const role = (draft.speaker_roles && draft.speaker_roles[t.speaker_id]) || t.role || "speaker";
                              const { label: timeLabel } = getTurnTimes(t);
                              const hl = matchedIdx === i;
                              return (
                                <div
                                  key={i}
                                  ref={(el) => {
                                    turnRefs.current[i] = el;
                                  }}
                                  className={`turn role-${role} ${hl ? "highlighted" : ""}`}
                                >
                                  <div className="turn-label">
                                    <span>{`${t.speaker_id} · ${role.toUpperCase()}`}</span>
                                    {timeLabel && <span className="turn-time">{timeLabel}</span>}
                                  </div>
                                  <div>{hl ? renderHighlightedText(t.text, highlightTarget) : t.text}</div>
                                </div>
                              );
                            });
                          })()}
                        </div>
                      </aside>

                      <section className="card note-pane">
                        <div className="note-view-bar no-print">
                          <div className="segmented-tabs">
                            <button
                              type="button"
                              className={`seg-btn ${noteViewMode === "opd" ? "active" : ""}`}
                              onClick={() => setNoteViewMode("opd")}
                            >
                              OPD Rx View
                            </button>
                            <button
                              type="button"
                              className={`seg-btn ${noteViewMode === "soap" ? "active" : ""}`}
                              onClick={() => setNoteViewMode("soap")}
                            >
                              SOAP Note
                            </button>
                          </div>
                          {noteViewMode === "soap" && (
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              onClick={() => {
                                const soap = buildSoapNote(draft, patientId);
                                navigator.clipboard.writeText(soap.text);
                                setSoapCopied(true);
                                setTimeout(() => setSoapCopied(false), 2000);
                              }}
                            >
                              {soapCopied ? "Copied SOAP!" : "Copy SOAP"}
                            </button>
                          )}
                        </div>

                        <div className="print-only">
                          <h2>{settings.doctor_name || "Dr. Rajesh Sharma"}</h2>
                          <p>{[settings.qualifications, settings.reg_no, settings.clinic].filter(Boolean).join(" · ")}</p>
                          <p>{`Patient ID: ${patientId} · Date: ${new Date().toISOString().slice(0, 10)}`}</p>
                          <hr />
                        </div>

                        {noteViewMode === "soap" && (() => {
                          const soap = buildSoapNote(draft, patientId);
                          const soapSections = [
                            { key: "s", letter: "S", title: "Subjective", text: soap.s, accent: "soap-s" },
                            { key: "o", letter: "O", title: "Objective", text: soap.o, accent: "soap-o" },
                            { key: "a", letter: "A", title: "Assessment", text: soap.a, accent: "soap-a" },
                            { key: "p", letter: "P", title: "Plan", text: soap.p, accent: "soap-p" },
                          ];
                          const copySection = (sec) => {
                            navigator.clipboard?.writeText(`${sec.letter} (${sec.title}):\n${sec.text}`);
                            setSoapSectionCopied(sec.key);
                            setTimeout(() => setSoapSectionCopied((cur) => (cur === sec.key ? null : cur)), 1400);
                          };
                          return (
                            <div className="soap-grid no-print">
                              {soapSections.map((sec) => {
                                const isCopied = soapSectionCopied === sec.key;
                                return (
                                  <article key={sec.key} className={`soap-card soap-card-rich ${sec.accent}`}>
                                    <div className="soap-card-head">
                                      <span className="soap-badge">{`${sec.letter} · ${sec.title}`}</span>
                                      <button
                                        type="button"
                                        className="soap-copy-btn"
                                        aria-label={`Copy ${sec.title}`}
                                        title={`Copy ${sec.title} section`}
                                        onClick={() => copySection(sec)}
                                      >
                                        {isCopied ? (
                                          <><Check className="h-3.5 w-3.5" aria-hidden="true" />Copied</>
                                        ) : (
                                          <><Copy className="h-3.5 w-3.5" aria-hidden="true" />Copy</>
                                        )}
                                      </button>
                                    </div>
                                    <div className="soap-body">
                                      {sec.text.split("\n").map((line, i) => {
                                        const colonIdx = line.indexOf(":");
                                        if (colonIdx > 0 && colonIdx < 26 && !line.startsWith("- ")) {
                                          return (
                                            <div key={i} className="soap-line">
                                              <strong>{line.slice(0, colonIdx + 1)}</strong>{" "}
                                              <span>{line.slice(colonIdx + 1).trim()}</span>
                                            </div>
                                          );
                                        }
                                        return (
                                          <div key={i} className={line.startsWith("- ") ? "soap-rx-line" : "soap-line"}>
                                            {line.startsWith("- ") ? line.slice(2) : line}
                                          </div>
                                        );
                                      })}
                                    </div>
                                  </article>
                                );
                              })}
                            </div>
                          );
                        })()}

                        {noteViewMode === "opd" && (
                        <>

                        <div className="allergy-banner">
                          Allergies:{" "}
                          {(draft.allergies || []).length === 0
                            ? "None reported"
                            : draft.allergies.map((a, idx) => (
                                <span
                                  key={idx}
                                  className={a.source_quote ? "clickable-source" : ""}
                                  title={a.source_quote ? `Source: "${a.source_quote}"` : undefined}
                                  onClick={() => a.source_quote && selectSourceTarget(a.source_quote)}
                                >
                                  {idx > 0 ? ", " : ""}
                                  {`${a.substance}${a.negated ? " (none reported)" : ""}${a.needs_verify ? " [VERIFY]" : ""}`}
                                </span>
                              ))}
                        </div>

                        {draft.prior_context && draft.prior_context.visit_count > 0 && (
                          <div className="prior-context-banner no-print">
                            <strong>Prior Approved History:</strong> {draft.prior_context.visit_count} visit(s)
                            {draft.prior_context.last_visit_date ? ` (last ${draft.prior_context.last_visit_date})` : ""}
                            {(draft.prior_context.known_allergies || []).length > 0 && (
                              <span> · Known allergy on record: {draft.prior_context.known_allergies.join(", ")}</span>
                            )}
                          </div>
                        )}

                        <div className="patient-strip">
                          <div
                            className={`info-chip ${draft.patient_info?.name ? "clickable-source" : ""}`}
                            onClick={() =>
                              draft.patient_info?.name &&
                              selectSourceTarget(draft.patient_info.name, {
                                fieldKey: "patient_info.name",
                                preferredRoles: ["nurse", "attendant", "patient"],
                              })
                            }
                          >
                            <span>Patient</span>
                            <strong>{draft.patient_info?.name || patientId}</strong>
                          </div>
                          <div
                            className={`info-chip ${draft.patient_info?.age ? "clickable-source" : ""}`}
                            onClick={() =>
                              draft.patient_info?.age &&
                              selectSourceTarget(draft.patient_info.age, {
                                fieldKey: "patient_info.age",
                                preferredRoles: ["nurse", "attendant", "patient"],
                              })
                            }
                          >
                            <span>Age</span>
                            <strong>{draft.patient_info?.age || "—"}</strong>
                          </div>
                          <div
                            className={`info-chip ${draft.patient_info?.sex ? "clickable-source" : ""}`}
                            onClick={() =>
                              draft.patient_info?.sex &&
                              selectSourceTarget(draft.patient_info.sex, {
                                fieldKey: "patient_info.sex",
                                preferredRoles: ["nurse", "attendant", "patient"],
                              })
                            }
                          >
                            <span>Sex</span>
                            <strong>{draft.patient_info?.sex || "—"}</strong>
                          </div>
                          {draft.patient_info?.weight_kg && (
                            <div
                              className="info-chip clickable-source"
                              onClick={() =>
                                selectSourceTarget(draft.patient_info.weight_kg, {
                                  fieldKey: "patient_info.weight_kg",
                                  preferredRoles: ["nurse", "attendant", "patient"],
                                })
                              }
                            >
                              <span>Weight</span>
                              <strong>{draft.patient_info.weight_kg}</strong>
                            </div>
                          )}
                        </div>

                        <div className="clinical-grid">
                          {(() => {
                            const bpVal =
                              draft.vitals?.bp_systolic && draft.vitals?.bp_diastolic
                                ? `${draft.vitals.bp_systolic}/${draft.vitals.bp_diastolic}`
                                : draft.vitals?.bp || null;
                            const tiles = [
                              { key: "vitals.bp", label: "BP", value: bpVal, raw: bpVal },
                              { key: "vitals.pulse", label: "Pulse", value: draft.vitals?.pulse ? `${draft.vitals.pulse} bpm` : null, raw: draft.vitals?.pulse ? String(draft.vitals.pulse) : null },
                              { key: "vitals.temp", label: "Temp", value: draft.vitals?.temp || null, raw: draft.vitals?.temp || null },
                              { key: "vitals.spo2", label: "SpO2", value: draft.vitals?.spo2 ? `${draft.vitals.spo2}%` : null, raw: draft.vitals?.spo2 ? String(draft.vitals.spo2) : null },
                            ];
                            return tiles.map((tile) => (
                              <div
                                key={tile.label}
                                className={`vital-tile ${tile.value ? "clickable-source" : "missing"}`}
                                onClick={() =>
                                  tile.raw &&
                                  selectSourceTarget(tile.raw, {
                                    fieldKey: tile.key,
                                    preferredRoles: ["nurse", "doctor"],
                                  })
                                }
                              >
                                <div className="vital-label">{tile.label}</div>
                                <div className="vital-value">{tile.value || "Missing"}</div>
                              </div>
                            ));
                          })()}
                        </div>

                        <div className="meta-row">
                          <div>
                            <strong>Chief Complaints:</strong>{" "}
                            {(draft.chief_complaints || []).length === 0
                              ? "—"
                              : draft.chief_complaints.map((c, idx) => (
                                  <span
                                    key={idx}
                                    className="clickable-source"
                                    onClick={() => selectSourceTarget(c.symptom)}
                                  >
                                    {idx > 0 ? ", " : ""}
                                    {`${c.symptom}${c.duration ? ` (${c.duration})` : ""}`}
                                  </span>
                                ))}
                          </div>
                          <div>
                            <strong>Provisional Diagnosis:</strong>{" "}
                            {(draft.provisional_diagnosis || []).length === 0
                              ? "—"
                              : draft.provisional_diagnosis.map((dx, idx) => (
                                  <span
                                    key={idx}
                                    className="clickable-source"
                                    onClick={() =>
                                      selectSourceTarget(dx, {
                                        fieldKey: `provisional_diagnosis.${idx}`,
                                        preferredRoles: ["doctor"],
                                      })
                                    }
                                  >
                                    {idx > 0 ? ", " : ""}
                                    {dx}
                                  </span>
                                ))}
                          </div>
                        </div>

                        <div className="card-head">
                          <h3>Prescription (Rx)</h3>
                          <button className="btn btn-ghost btn-sm no-print" onClick={addRxRow}>
                            + Add Medicine
                          </button>
                        </div>
                        <table className="rx-table">
                          <thead>
                            <tr>
                              <th>Medicine / GENERIC</th>
                              <th>Strength</th>
                              <th>Frequency</th>
                              <th>Timing</th>
                              <th>Duration</th>
                              <th>Notes</th>
                              <th>Total Qty</th>
                              <th className="no-print" />
                            </tr>
                          </thead>
                          <tbody>
                            {(draft.rx_items || []).length === 0 ? (
                              <tr>
                                <td colSpan={8} className="muted">
                                  No medications prescribed in this consult.
                                </td>
                              </tr>
                            ) : (
                              draft.rx_items.map((item, idx) => (
                                <tr
                                  key={idx}
                                  className={item.needs_verify ? "verify-row" : ""}
                                  onClick={() => selectSourceTarget(item.source_quote || item.drug_name, item.speaker_id)}
                                >
                                  <td>
                                    <input
                                      value={item.drug_name || ""}
                                      onChange={(e) => updateRxField(idx, "drug_name", e.target.value)}
                                    />
                                    <div className="generic-name">{item.generic_name || <span className="no-print">UNVERIFIED GENERIC</span>}</div>
                                    {item.needs_verify && (
                                      <div className="verify-tag no-print">
                                        <span>VERIFY{item.verify_reason ? `: ${item.verify_reason}` : ""}</span>
                                        <button
                                          type="button"
                                          className="verify-confirm-btn"
                                          onClick={(e) => {
                                            e.stopPropagation();
                                            confirmRxRow(idx);
                                          }}
                                        >
                                          Confirm
                                        </button>
                                      </div>
                                    )}
                                    {item.safety_note && (
                                      <div className="safety-note-tag no-print" role="note">
                                        {item.safety_note}
                                      </div>
                                    )}
                                  </td>
                                  <td>
                                    <input
                                      value={item.strength || ""}
                                      onChange={(e) => updateRxField(idx, "strength", e.target.value)}
                                    />
                                  </td>
                                  <td>
                                    <input
                                      value={item.frequency || ""}
                                      onChange={(e) => updateRxField(idx, "frequency", e.target.value)}
                                    />
                                  </td>
                                  <td>
                                    <input
                                      value={item.timing || ""}
                                      onChange={(e) => updateRxField(idx, "timing", e.target.value)}
                                    />
                                  </td>
                                  <td>
                                    <input
                                      value={item.duration || ""}
                                      onChange={(e) => updateRxField(idx, "duration", e.target.value)}
                                    />
                                  </td>
                                  <td>
                                    <input
                                      placeholder="e.g. after fever only, after food"
                                      value={item.notes || ""}
                                      onChange={(e) => updateRxField(idx, "notes", e.target.value)}
                                    />
                                  </td>
                                  <td>{item.total_quantity || calcTotalQty(item.frequency, item.duration, item.notes, item.drug_name) || "—"}</td>
                                  <td className="no-print">
                                    <button
                                      className="btn btn-ghost btn-sm"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        removeRxRow(idx);
                                      }}
                                    >
                                      ✕
                                    </button>
                                  </td>
                                </tr>
                              ))
                            )}
                          </tbody>
                        </table>

                        <div className="meta-row">
                          <div>
                            <strong>Advice:</strong>{" "}
                            {(draft.advice || []).length === 0
                              ? "—"
                              : draft.advice.map((adv, idx) => (
                                  <span
                                    key={idx}
                                    className="clickable-source"
                                    onClick={() => selectSourceTarget(adv)}
                                  >
                                    {idx > 0 ? "; " : ""}
                                    {adv}
                                  </span>
                                ))}
                          </div>
                          <div>
                            <strong>Follow-up:</strong>{" "}
                            {draft.follow_up ? (
                              <span
                                className="clickable-source"
                                onClick={() =>
                                  selectSourceTarget(draft.follow_up, {
                                    fieldKey: "follow_up",
                                    preferredRoles: ["doctor"],
                                  })
                                }
                              >
                                {draft.follow_up}
                              </span>
                            ) : (
                              "—"
                            )}
                          </div>
                          {(draft.red_flags || []).length > 0 && (
                            <div className="red-flags-row">
                              <strong>Red Flags (Urgent Revisit):</strong>{" "}
                              {draft.red_flags.map((rf, idx) => (
                                <span
                                  key={idx}
                                  className="clickable-source"
                                  onClick={() => selectSourceTarget(rf)}
                                >
                                  {idx > 0 ? "; " : ""}
                                  {rf}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>

                        <div className="print-only sign-block">
                          <p>Doctor Signature: _______________________</p>
                        </div>
                        </>
                        )}
                      </section>
                    </div>

                    {(fhirResult || fhirJson) && (
                      <div className="card no-print">
                        <div className="card-head">
                          <h3>Saved to Demo EHR (FHIR MCP)</h3>
                          {fhirResult && (
                            <span className="pill pill-ok">
                              {fhirResult.bundle_id} · {fhirResult.resource_count} resources
                            </span>
                          )}
                        </div>
                        {fhirResult && (
                          <div className="meta-row" style={{ marginBottom: 8 }}>
                            <div><strong>MCP Tool:</strong> <code>mcp.fhir_ehr.save_bundle</code></div>
                            <div><strong>Saved File:</strong> <code>backend/data/{fhirResult.store_path}</code></div>
                            <div><strong>Total EHR Records:</strong> {fhirResult.total_ehr_records}</div>
                          </div>
                        )}
                        {fhirJson && (
                          <details>
                            <summary className="muted" style={{ cursor: "pointer" }}>View Raw FHIR R4 Bundle JSON</summary>
                            <pre className="wa-pre" style={{ marginTop: 8 }}>{fhirJson}</pre>
                          </details>
                        )}
                      </div>
                    )}
                  </>
                )}
              </>
            )}

            {tab === "patients" && (
              <Suspense fallback={<div className="card"><p className="muted">Loading Patients…</p></div>}>
                <PatientsPanel
                  patients={patients}
                  selectedPatient={selectedPatient}
                  selectPatient={selectPatient}
                  visits={visits}
                  askMessages={askMessages}
                  askLoading={askLoading}
                  askInput={askInput}
                  setAskInput={setAskInput}
                  askPatientHistory={askPatientHistory}
                  clearPatientAsk={clearPatientAsk}
                  onStartConsultForPatient={(pid) => {
                    setPatientId(pid);
                    setDraft(null);
                    setPendingTranscript([]);
                    setSessionId(null);
                    setTab("consult");
                  }}
                  askScrollRef={askScrollRef}
                />
              </Suspense>
            )}

            {tab === "settings" && (
              <Suspense fallback={<div className="card"><p className="muted">Loading Settings…</p></div>}>
                <SettingsStudio
                  settings={settings}
                  setSettings={setSettings}
                  savedMsg={savedMsg}
                  saveSettings={saveSettings}
                  apiKeyInput={apiKeyInput}
                  setApiKeyInput={setApiKeyInput}
                  setStoredApiKey={setStoredApiKey}
                  setShowTemplateModal={setShowTemplateModal}
                  memoryItems={memoryItems}
                  deleteMemory={deleteMemory}
                  SPECIALTY_META={SPECIALTY_META}
                  CONSULT_TEMPLATES={CONSULT_TEMPLATES}
                />
              </Suspense>
            )}

            {tab === "admin" && (
              <Suspense fallback={<div className="card"><p className="muted">Loading Admin Console…</p></div>}>
                <AdminConsole
                  adminOverview={adminOverview}
                  sessionLogs={sessionLogs}
                  evalResults={evalResults}
                  evalDay={evalDay}
                  setEvalDay={setEvalDay}
                  evalJob={evalJob}
                  metricRegistry={metricRegistry}
                  runAdminEvals={runAdminEvals}
                  triggerFullAsyncEval={triggerFullAsyncEval}
                  openAdminSession={openAdminSession}
                  selectedSessionDetail={selectedSessionDetail}
                  setSelectedSessionDetail={setSelectedSessionDetail}
                  updateAdminAgent={updateAdminAgent}
                  registryLockMsg={registryLockMsg}
                  selectedHarnessItem={selectedHarnessItem}
                  setSelectedHarnessItem={setSelectedHarnessItem}
                  expandedEvalSession={expandedEvalSession}
                  setExpandedEvalSession={setExpandedEvalSession}
                />
              </Suspense>
            )}
          </div>
        </div>

        {/* Bottom Docked Composer (Consult tab when active draft is unapproved or listening/Q&A) */}
        {tab === "consult" && !draft?.doctor_approved && (draft || listening || isBusy || pendingTranscript.length > 0 || workspaceAskMessages.length > 0 || workspaceAskLoading) && (
          <div className="composer-dock no-print">
            <div className="composer-box">
              {showContextMenu && (
                <div className="context-popover">
                  <div className="popover-title">Add Context</div>
                  <button
                    className="popover-item"
                    onClick={() => {
                      setShowContextMenu(false);
                      audioFileInputRef.current?.click();
                    }}
                  >
                    <span>Audio file</span>
                    <span className="popover-tag">.wav / .webm</span>
                  </button>
                  <button
                    className="popover-item"
                    onClick={() => {
                      setShowContextMenu(false);
                      streamDemoAudio();
                    }}
                  >
                    <span>Stream Demo Audio</span>
                    <span className="popover-tag">Live WS</span>
                  </button>
                  <button
                    className="popover-item"
                    onClick={() => {
                      setShowContextMenu(false);
                      imageFileInputRef.current?.click();
                    }}
                  >
                    <span>Image / Lab report</span>
                    <span className="popover-tag">LOINC OCR</span>
                  </button>
                  <button className="popover-item" onClick={() => setShowDemoPicker((v) => !v)}>
                    <span>Demo case</span>
                    <span className="popover-tag">{patientId.trim() ? `for ${patientId.trim()}` : demos.length}</span>
                  </button>
                  {showDemoPicker &&
                    demos.map((c) => (
                      <button
                        key={c.id}
                        className="popover-item"
                        style={{ paddingLeft: 20, fontWeight: 500 }}
                        onClick={() => {
                          setShowContextMenu(false);
                          setShowDemoPicker(false);
                          const targetPid = patientId.trim() || c.patient_id;
                          if (!patientId.trim()) setPatientId(targetPid);
                          runExtract(c.transcript, targetPid);
                        }}
                      >
                        <span>{c.title}</span>
                      </button>
                    ))}
                </div>
              )}

              <div className="composer-input-row">
                <textarea
                  ref={composerRef}
                  className="composer-textarea"
                  rows={1}
                  disabled={isBusy}
                  value={composerText}
                  onChange={(e) => setComposerText(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      if (!isBusy) handleComposerSend();
                    }
                  }}
                  placeholder="Paste consultation transcript or press Mic to start listening… (Enter to draft, Shift+Enter for new line)"
                />
              </div>
              <div className="composer-footer">
                <div className="composer-left">
                  <button
                    className="plus-btn"
                    title="Add Context"
                    disabled={isBusy}
                    onClick={() => {
                      setShowContextMenu((v) => !v);
                      setShowDemoPicker(false);
                    }}
                  >
                    +
                  </button>
                  <input
                    className="patient-pill-input"
                    value={patientId}
                    onChange={(e) => setPatientId(e.target.value)}
                    title="Patient ID"
                    placeholder="Patient ID"
                  />
                </div>
                <div className="composer-right">
                  {listening ? (
                    <button className="btn btn-danger btn-sm" onClick={stopListening}>
                      Stop · {mm}:{ss}
                    </button>
                  ) : (
                    <button className="btn btn-ghost btn-sm" disabled={isBusy} onClick={startListening}>
                      Start Mic
                    </button>
                  )}
                  <button
                    className="btn btn-primary btn-sm"
                    disabled={isBusy || !composerText.trim()}
                    onClick={handleComposerSend}
                  >
                    {isBusy ? "Drafting…" : "Draft Rx ↑"}
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
      </>
      )}

      {showTemplateModal && (
        <div className="right-drawer-backdrop no-print" onClick={() => setShowTemplateModal(false)}>
          <aside className="right-drawer" onClick={(e) => e.stopPropagation()}>
            <div className="card-head">
              <div>
                <h3 style={{ margin: 0 }}>Template Preview</h3>
                <span className="muted" style={{ fontSize: "0.78rem" }}>Live Rx layout &amp; specialty guardrails</span>
              </div>
              <button className="btn btn-ghost btn-sm" onClick={() => setShowTemplateModal(false)}>
                ✕
              </button>
            </div>
            {(() => {
              const activeTplKey = settings.consult_template || "general_opd";
              const tpl = CONSULT_TEMPLATES[activeTplKey] || CONSULT_TEMPLATES.general_opd;
              const activeSpecKey = settings.specialty || "general_practice";
              const spec = SPECIALTY_META[activeSpecKey] || SPECIALTY_META.general_practice;
              const secState = {
                allergy: true,
                vitals: true,
                weight: activeTplKey === "pediatric" || activeSpecKey === "pediatrics",
                notes: true,
                advice: true,
                red_flags: true,
                ...(settings.template_sections || {}),
              };
              return (
                <div className="rx-paper-preview" style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 10 }}>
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
                  <div className="actions-inline">
                    <span className="pill">{tpl.label}</span>
                    <span className="pill pill-ok">{spec.label}</span>
                  </div>
                  <div className="spec-rule-banner">
                    <strong>Active Guardrail:</strong> {spec.rule}
                  </div>
                  {secState.allergy && (
                    <div className="allergy-banner">Allergies: Penicillin (none reported)</div>
                  )}
                  <div className="patient-strip">
                    <div className="info-chip"><span>Patient</span><strong>Aarav</strong></div>
                    <div className="info-chip"><span>Age</span><strong>{activeTplKey === "pediatric" ? "6 yr" : "34 yr"}</strong></div>
                    {secState.weight && <div className="info-chip"><span>Weight</span><strong className="tabular-nums">20 kg</strong></div>}
                  </div>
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
                        {secState.notes && <td className="muted">{activeTplKey === "pediatric" ? "half tablet, sirf bukhar hone par" : "after food"}</td>}
                        <td className="rx-num"><strong>{activeTplKey === "pediatric" ? "3 tablets" : "6 tablets"}</strong></td>
                      </tr>
                    </tbody>
                  </table>
                  {secState.advice && (
                    <div className="meta-row">
                      <div><strong>Advice:</strong> {settings.template_footer || tpl.sample.advice}</div>
                    </div>
                  )}
                  {secState.red_flags && (
                    <div className="red-flags-row">
                      <strong>Red Flags:</strong> Agar saans tez chale toh turant aana.
                    </div>
                  )}
                  <div className="rx-sheet-sig">
                    Signed Off Electronically: {settings.doctor_name || "Dr. Rajesh Sharma"} ({settings.reg_no || "MCI-24680"})
                  </div>
                  <div className="rx-sheet-footer">
                    Doctor Scribe · {spec.label} · {tpl.label} Template
                  </div>
                </div>
              );
            })()}
          </aside>
        </div>
      )}

      {showAuthModal && (
        <div
          className="right-drawer-backdrop no-print"
          style={{ justifyContent: "center", alignItems: "center", padding: 16 }}
          onClick={() => setShowAuthModal(false)}
        >
          <div
            className="card"
            style={{ width: "min(440px, 94vw)", margin: "auto", padding: 20 }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="card-head">
              <h3>API Key Required</h3>
              <button className="btn btn-ghost btn-sm" onClick={() => setShowAuthModal(false)}>✕</button>
            </div>
            <p className="muted" style={{ marginTop: 6 }}>
              {authError || "This backend requires DOCTOR_SCRIBE_API_KEY. Enter your key to authenticate requests."}
            </p>
            <form
              style={{ display: "flex", flexDirection: "column", gap: 12, marginTop: 12 }}
              onSubmit={(e) => {
                e.preventDefault();
                setStoredApiKey(apiKeyInput);
                setAuthError("");
                setShowAuthModal(false);
                loadInitialData();
              }}
            >
              <input
                type="password"
                autoFocus
                autoComplete="off"
                spellCheck={false}
                value={apiKeyInput}
                onChange={(e) => setApiKeyInput(e.target.value)}
                placeholder="Enter DOCTOR_SCRIBE_API_KEY"
              />
              <div className="actions-inline" style={{ justifyContent: "flex-end" }}>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => {
                    setApiKeyInput("");
                    setStoredApiKey("");
                    setShowAuthModal(false);
                  }}
                >
                  Clear
                </button>
                <button type="submit" className="btn btn-primary btn-sm">
                  Save &amp; Retry
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
