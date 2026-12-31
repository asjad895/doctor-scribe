import React, { useEffect, useRef, useState } from "react";
import { findMatchedTurnIndex, getHighlightRanges, getTurnTimes, setEvidenceSynonyms } from "./evidenceSearch";
import RichAgentContent from "./RichAgentContent";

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

function buildWsUrl(path) {
  const wsBase = API_BASE.replace(/^http/i, "ws");
  const apiKey = getStoredApiKey();
  if (!apiKey) return `${wsBase}${path}`;
  const sep = path.includes("?") ? "&" : "?";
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
  const demoParts = [
    pInfo.name || patientId,
    pInfo.age ? `Age ${pInfo.age}` : null,
    pInfo.sex ? `Sex ${pInfo.sex}` : null,
    pInfo.weight_kg ? `Wt ${pInfo.weight_kg} kg` : null,
  ].filter(Boolean);
  const o = [
    `Patient: ${demoParts.join(" · ")}`,
    `Vitals: ${vitalsParts.length ? vitalsParts.join(", ") : "Not recorded"}`,
  ].join("\n");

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
  const [tab, setTab] = useState("home");
  const [patientId, setPatientId] = useState("PAT-DEMO-001");
  const [demos, setDemos] = useState([]);
  const [status, setStatus] = useState("");
  const [composerText, setComposerText] = useState("");
  const [showContextMenu, setShowContextMenu] = useState(false);
  const [showDemoPicker, setShowDemoPicker] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [listening, setListening] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const [seconds, setSeconds] = useState(0);

  const mediaRecorderRef = useRef(null);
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
  const [settingsSubTab, setSettingsSubTab] = useState("profile");
  const [adminSubTab, setAdminSubTab] = useState("harness");
  const [toolKindFilter, setToolKindFilter] = useState("all");
  const [toolSearch, setToolSearch] = useState("");
  const [selectedHarnessItem, setSelectedHarnessItem] = useState(null);
  const [showRoutingDetails, setShowRoutingDetails] = useState(false);
  const [registryLockMsg, setRegistryLockMsg] = useState("");
  const [noteViewMode, setNoteViewMode] = useState("opd");
  const [soapCopied, setSoapCopied] = useState(false);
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
  const [openMetricInfo, setOpenMetricInfo] = useState(null);
  const [waCopied, setWaCopied] = useState(false);
  const [evalResults, setEvalResults] = useState([]);
  const [sessionLogs, setSessionLogs] = useState([]);
  const [evalLoading, setEvalLoading] = useState(false);
  const [memoryItems, setMemoryItems] = useState([]);
  const [selectedSessionDetail, setSelectedSessionDetail] = useState(null);
  const [sessionSearch, setSessionSearch] = useState("");
  const [adminLogSearch, setAdminLogSearch] = useState("");
  const [adminStatusFilter, setAdminStatusFilter] = useState("all");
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
        setStatus("Audio unclear or transcription failed — try a Demo Case or paste text below.");
        return;
      }
      await runExtract(data.transcript, patientId, data.session_id);
    } catch {
      setStatus("Transcription request failed — ensure FastAPI is running on port 8000.");
    } finally {
      setIsBusy(false);
    }
  }

  async function startListening() {
    setStatus("");
    setShowContextMenu(false);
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

      const wsSid = sessionId || `ses_${Math.random().toString(16).slice(2, 10)}`;
      let wsSentChunks = 0;
      try {
        const ws = new WebSocket(buildWsUrl(`/sep/sessions/${encodeURIComponent(wsSid)}/audio`));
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

  function stopListening() {
    setListening(false);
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
      const ws = new WebSocket(buildWsUrl(`/sep/sessions/${encodeURIComponent(wsSid)}/audio`));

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
              <span>2–4+ Speakers (Doctor, Patient, Attendant, Nurse)</span>
              <span>Indian Medicine Catalog (ALL CAPS Salts)</span>
              <span>Rule 65 Auto-Qty</span>
              <span>Doctor-in-the-Loop Sign-Off</span>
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
                <div className="actions-inline">
                  <button
                    className="btn btn-ghost btn-sm"
                    aria-label="Scroll features left"
                    onClick={() => featuresTrackRef.current?.scrollBy({ left: -340, behavior: "smooth" })}
                  >
                    ←
                  </button>
                  <button
                    className="btn btn-ghost btn-sm"
                    aria-label="Scroll features right"
                    onClick={() => featuresTrackRef.current?.scrollBy({ left: 340, behavior: "smooth" })}
                  >
                    →
                  </button>
                </div>
              </div>
              <div ref={featuresTrackRef} className="slide-track">
                <div className="feature-card slide-card">
                  <span className="pill">Audio &amp; Diarization</span>
                  <h3>Mixed-Language Diarization</h3>
                  <p>Handles natural Hinglish, Hindi, and English across 2 to 4+ speakers without translating away clinical nuance.</p>
                </div>
                <div className="feature-card slide-card">
                  <span className="pill">Clinical Views</span>
                  <h3>OPD Rx &amp; SOAP Note Views</h3>
                  <p>Switch cleanly between an Indian OPD prescription table and a structured SOAP note with one-click copy.</p>
                </div>
                <div className="feature-card slide-card">
                  <span className="pill">Safety Gate</span>
                  <h3>Indian Drug &amp; Rule 65 Math</h3>
                  <p>Matches Indian brand names to ALL CAPS generic salts and auto-calculates tablet, syrup, and drop quantities.</p>
                </div>
                <div className="feature-card slide-card">
                  <span className="pill">Multimodal</span>
                  <h3>Lab Report OCR (LOINC / UCUM)</h3>
                  <p>Upload lab PDFs or images inside any consult to extract structured test values normalized with LOINC and UCUM units.</p>
                </div>
                <div className="feature-card slide-card">
                  <span className="pill">Patient Memory</span>
                  <h3>Multi-Step Patient Q&amp;A</h3>
                  <p>Stores approved visits per patient and lets you ask natural follow-up questions grounded strictly in past records.</p>
                </div>
                <div className="feature-card slide-card">
                  <span className="pill">EHR &amp; Interop</span>
                  <h3>ICD-10 &amp; FHIR R4 Export</h3>
                  <p>Exports remain locked until Approve &amp; Sign Off — then download PDF, print A4 Rx, or push FHIR R4 bundles via MCP.</p>
                </div>
              </div>
            </section>

            <section id="workflow" className="product-section">
              <h2>From Onboarding to Eval &amp; Trace — One Complete Harness</h2>
              <p className="muted">Every step is recoverable, auditable, and built around physician sign-off.</p>
              <div className="showcase-grid" style={{ marginTop: 18 }}>
                <div className="step-card">
                  <span className="step-num">1</span>
                  <h3>Onboard</h3>
                  <p>Set clinic letterhead, specialty context, dosing style, and memory preferences per doctor or hospital.</p>
                </div>
                <div className="step-card">
                  <span className="step-num">2</span>
                  <h3>Capture</h3>
                  <p>Listen across 2–4+ speakers in Hinglish, Hindi, or English, or upload clinic audio in one click.</p>
                </div>
                <div className="step-card">
                  <span className="step-num">3</span>
                  <h3>Safety Gate</h3>
                  <p>Parallel clinical extraction verified deterministically for generic salts, Rule 65 math, and prior allergies.</p>
                </div>
                <div className="step-card">
                  <span className="step-num">4</span>
                  <h3>Sign Off</h3>
                  <p>Jump to exact transcript quotes, confirm flagged items, approve, and print A4 Rx or export to EHR.</p>
                </div>
                <div className="step-card">
                  <span className="step-num">5</span>
                  <h3>Eval &amp; Trace</h3>
                  <p>Inspect full session traces and run non-blocking safety, speed, cost, and AI-judge evaluations.</p>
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
            {theme === "dark" ? "☀ Light Mode" : "🌙 Dark Mode"}
          </button>
          <button className="nav-link" onClick={() => { setMobileSidebarOpen(false); setTab("home"); }}>
            Product Home
          </button>
          <button className={`nav-link ${tab === "patients" ? "active" : ""}`} onClick={() => { setMobileSidebarOpen(false); openPatientsTab(); }}>
            Patients
          </button>
          <button
            className={`nav-link ${tab === "settings" ? "active" : ""}`}
            onClick={() => {
              setMobileSidebarOpen(false);
              setTab("settings");
              loadMemory();
            }}
          >
            Settings
          </button>
          <button
            className={`nav-link ${tab === "admin" ? "active" : ""}`}
            onClick={() => {
              setMobileSidebarOpen(false);
              setTab("admin");
              runAdminEvals(evalDay);
            }}
          >
            Admin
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
                {status && !isBusy && <div className="status-msg no-print">{status}</div>}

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
                        className="btn btn-ghost btn-sm"
                        title="Add audio file, lab report, or stream demo audio"
                        onClick={() => setShowContextMenu((v) => !v)}
                        style={{ borderRadius: "999px", padding: "4px 10px", fontWeight: 700 }}
                      >
                        +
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
                        className="btn btn-ghost btn-sm"
                        title="Start microphone"
                        onClick={() => {
                          if (consultMode === "evidence") setConsultMode("scribe");
                          startListening();
                        }}
                      >
                        Mic
                      </button>
                      <button
                        type="button"
                        className="hero-send-btn"
                        disabled={!composerText.trim()}
                        title="Send"
                        onClick={handleComposerSend}
                      >
                        ↑
                      </button>
                    </div>

                    <div className="intent-chip-row">
                      {[
                        { id: "lookup", label: "Look up" },
                        { id: "research", label: "Research" },
                        { id: "treat", label: "Treat" },
                        { id: "explain", label: "Explain" },
                        { id: "compare", label: "Compare" },
                      ].map((chip) => (
                        <button
                          key={chip.id}
                          type="button"
                          className={`intent-chip ${consultMode === "evidence" && askIntent === chip.id ? "active" : ""}`}
                          onClick={() => {
                            setConsultMode("evidence");
                            setAskIntent((prev) => (prev === chip.id ? null : chip.id));
                          }}
                        >
                          {chip.label}
                        </button>
                      ))}
                    </div>

                    <div className="mode-pill-switcher" role="tablist" aria-label="Workspace mode">
                      {[
                        { id: "evidence", label: "Evidence" },
                        { id: "scribe", label: "Scribe" },
                        { id: "dictate", label: "Dictate" },
                      ].map((m) => (
                        <button
                          key={m.id}
                          type="button"
                          className={`mode-pill-btn ${consultMode === m.id ? "active" : ""}`}
                          onClick={() => setConsultMode(m.id)}
                        >
                          {m.label}
                        </button>
                      ))}
                    </div>

                    <div className="chip-row" style={{ marginTop: 22 }}>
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
                        <span className={`pill ${draft.doctor_approved ? "pill-ok" : "pill-warn"}`}>
                          {draft.doctor_approved ? "Approved & Signed Off" : "Draft — awaiting sign-off"}
                        </span>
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
                          return (
                            <div className="soap-grid no-print">
                              <div className="soap-card">
                                <div className="soap-badge">S · Subjective</div>
                                <pre className="soap-pre">{soap.s}</pre>
                              </div>
                              <div className="soap-card">
                                <div className="soap-badge">O · Objective</div>
                                <pre className="soap-pre">{soap.o}</pre>
                              </div>
                              <div className="soap-card">
                                <div className="soap-badge">A · Assessment</div>
                                <pre className="soap-pre">{soap.a}</pre>
                              </div>
                              <div className="soap-card">
                                <div className="soap-badge">P · Plan</div>
                                <pre className="soap-pre">{soap.p}</pre>
                              </div>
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
              <div className="split-pane no-print">
                <aside className="card">
                  <h3>Patients</h3>
                  <div className="patient-list">
                    {patients.length === 0 ? (
                      <p className="muted">No approved visits saved yet.</p>
                    ) : (
                      patients.map((p) => (
                        <button
                          key={p.patient_id}
                          className={`patient-item ${selectedPatient === p.patient_id ? "active" : ""}`}
                          onClick={() => selectPatient(p.patient_id)}
                        >
                          <strong>{p.patient_id}</strong>
                          <div className="muted">{`${p.visit_count} visit(s) · Last: ${p.last_visit.slice(0, 10)}`}</div>
                        </button>
                      ))
                    )}
                  </div>
                </aside>
                <section className="card">
                  <h3>{selectedPatient ? `Patient: ${selectedPatient}` : "Select a patient to view approved visits"}</h3>
                  {selectedPatient && (
                    <div className="card" style={{ background: "#f8fafc" }}>
                      <div className="card-head">
                        <h3>Ask About This Patient</h3>
                        {askMessages.length > 0 && (
                          <button
                            className="btn btn-ghost btn-sm"
                            disabled={askLoading}
                            onClick={clearPatientAsk}
                          >
                            Clear Chat
                          </button>
                        )}
                      </div>
                      <div ref={askScrollRef} className="transcript-list" style={{ maxHeight: 340 }}>
                        {askMessages.length === 0 && !askLoading ? (
                          <div className="qa-empty-state">
                            <p className="muted">Ask anything grounded in this patient&apos;s approved visit history:</p>
                            <div className="qa-starter-chips">
                              {[
                                "Any drug allergies?",
                                "Summarize last visit & Rx",
                                "Any pending follow-ups or red flags?",
                              ].map((prompt) => (
                                <button
                                  key={prompt}
                                  type="button"
                                  className="demo-chip"
                                  onClick={() => askPatientHistory(prompt)}
                                >
                                  {prompt}
                                </button>
                              ))}
                            </div>
                          </div>
                        ) : (
                          askMessages.map((m, i) => (
                            <div key={i} className={`turn ${m.role === "doctor" ? "role-doctor" : "role-patient"}`}>
                              <div className="turn-label">{m.role === "doctor" ? "DOCTOR" : "ASSISTANT"}</div>
                              {m.role === "doctor" ? (
                                <div>{m.text}</div>
                              ) : (
                                <RichAgentContent text={m.text} blocks={m.blocks} />
                              )}
                            </div>
                          ))
                        )}
                        {askLoading && (
                          <div className="turn role-patient">
                            <div className="turn-label">ASSISTANT</div>
                            <div className="qa-thinking-row">
                              <span className="spinner-dot" />
                              <span className="muted">Reviewing patient visits…</span>
                            </div>
                          </div>
                        )}
                      </div>
                      <div className="actions-inline" style={{ marginTop: 10 }}>
                        <input
                          style={{ flex: 1 }}
                          value={askInput}
                          onChange={(e) => setAskInput(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" && !askLoading) askPatientHistory();
                          }}
                          placeholder="Ask: What happened 1 month ago? Any allergy history?"
                        />
                        <button className="btn btn-primary btn-sm" disabled={askLoading || !askInput.trim()} onClick={() => askPatientHistory()}>
                          {askLoading ? "Thinking..." : "Ask"}
                        </button>
                      </div>
                    </div>
                  )}
                  {visits.map((v) => (
                    <div key={v.session_id} className="card">
                      <div><strong>{v.created_at.slice(0, 10)}</strong></div>
                      <div className="muted">Diagnosis: {(v.draft.provisional_diagnosis || []).join(", ") || "—"}</div>
                      <div>
                        Rx: {(v.draft.rx_items || []).map((r) => `${r.drug_name} (${r.frequency || ""})`).join(", ") || "None"}
                      </div>
                    </div>
                  ))}
                </section>
              </div>
            )}

            {tab === "settings" && (
              <div className="settings-shell no-print">
                <div className="settings-topbar">
                  <div>
                    <h2>Clinic &amp; Scribe Settings</h2>
                    <p className="muted">Configure letterhead, specialty safety rules, editable Rx templates, and agent memory.</p>
                  </div>
                  <div className="actions-inline">
                    {savedMsg && <span className="pill pill-ok">{savedMsg}</span>}
                    <button className="btn btn-primary" onClick={saveSettings}>
                      Save Settings
                    </button>
                  </div>
                </div>

                <div className="settings-subtabs">
                  <button
                    className={`subtab-btn ${settingsSubTab === "profile" ? "active" : ""}`}
                    onClick={() => setSettingsSubTab("profile")}
                  >
                    Profile &amp; Clinic
                  </button>
                  <button
                    className={`subtab-btn ${settingsSubTab === "templates" ? "active" : ""}`}
                    onClick={() => setSettingsSubTab("templates")}
                  >
                    Specialty &amp; Editable Templates
                  </button>
                  <button
                    className={`subtab-btn ${settingsSubTab === "memory" ? "active" : ""}`}
                    onClick={() => setSettingsSubTab("memory")}
                  >
                    Dosing, Formulary &amp; Memory ({memoryItems.length})
                  </button>
                </div>

                {settingsSubTab === "profile" && (
                  <div className="settings-two-col">
                    <div className="card">
                      <h3>Doctor Profile &amp; Clinic Defaults</h3>
                      <div className="form-grid">
                        <label>
                          Doctor Name
                          <input
                            value={settings.doctor_name}
                            onChange={(e) => setSettings({ ...settings, doctor_name: e.target.value })}
                            placeholder="Dr. Rajesh Sharma"
                          />
                        </label>
                        <label>
                          Qualifications
                          <input
                            value={settings.qualifications}
                            onChange={(e) => setSettings({ ...settings, qualifications: e.target.value })}
                            placeholder="MBBS, MD (Medicine)"
                          />
                        </label>
                        <label>
                          NMC / State Council Reg No.
                          <input
                            value={settings.reg_no}
                            onChange={(e) => setSettings({ ...settings, reg_no: e.target.value })}
                            placeholder="MCI-12345"
                          />
                        </label>
                        <label>
                          Clinic Name &amp; Address
                          <input
                            value={settings.clinic}
                            onChange={(e) => setSettings({ ...settings, clinic: e.target.value })}
                            placeholder="City OPD Clinic, Mumbai"
                          />
                        </label>
                        <label>
                          API Access Key (Optional)
                          <input
                            type="password"
                            value={apiKeyInput}
                            onChange={(e) => {
                              setApiKeyInput(e.target.value);
                              setStoredApiKey(e.target.value);
                            }}
                            placeholder="Leave blank if DOCTOR_SCRIBE_API_KEY is unset"
                          />
                        </label>
                      </div>
                    </div>

                    <div className="card rx-paper-preview">
                      <div className="card-head">
                        <h3>A4 Letterhead Preview</h3>
                        <span className="pill">Print Header</span>
                      </div>
                      <div className="letterhead-box">
                        <div className="lh-name">{settings.doctor_name || "Dr. Rajesh Sharma"}</div>
                        <div className="lh-meta">
                          {[settings.qualifications, settings.reg_no].filter(Boolean).join(" · ") || "MBBS, MD · MCI-24680"}
                        </div>
                        <div className="lh-clinic">{settings.clinic || "City OPD Clinic, Mumbai"}</div>
                      </div>
                      <p className="muted" style={{ marginTop: 10 }}>
                        This header appears automatically at the top of printed A4 prescriptions.
                      </p>
                    </div>
                  </div>
                )}

                {settingsSubTab === "templates" && (() => {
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
                  const toggleSec = (k) =>
                    setSettings({
                      ...settings,
                      template_sections: { ...secState, [k]: !secState[k] },
                    });

                  return (
                    <div className="card settings-single-card">
                      <div className="card-head">
                        <div>
                          <h3>Specialty &amp; Editable Templates</h3>
                          <p className="muted" style={{ margin: "2px 0 0", fontSize: "0.83rem" }}>
                            {tpl.summary}
                          </p>
                        </div>
                        <button className="btn btn-ghost btn-sm" onClick={() => setShowTemplateModal(true)}>
                          Preview Template →
                        </button>
                      </div>
                      <div className="form-grid">
                        <label>
                          Clinical Specialty (Safety Pack)
                          <select
                            value={activeSpecKey}
                            onChange={(e) => setSettings({ ...settings, specialty: e.target.value })}
                          >
                            <option value="general_practice">General Practice</option>
                            <option value="pediatrics">Pediatrics (Weight &amp; Dose Rules)</option>
                            <option value="cardiology">Cardiology (BP / Pulse / Red-Flag Rules)</option>
                            <option value="obgyn">OB/GYN (Pregnancy Safety Rules)</option>
                          </select>
                        </label>
                        <label>
                          Consultation Template
                          <select
                            value={activeTplKey}
                            onChange={(e) => setSettings({ ...settings, consult_template: e.target.value })}
                          >
                            <option value="general_opd">General OPD Rx</option>
                            <option value="pediatric">Pediatric (Weight &amp; Dose Check)</option>
                            <option value="follow_up">Follow-up / Chronic Care</option>
                          </select>
                        </label>
                      </div>

                      <div className="spec-rule-banner" style={{ marginTop: 12 }}>
                        <strong>Active Guardrail ({spec.label}):</strong> {spec.rule}
                      </div>

                      <div style={{ marginTop: 14 }}>
                        <div className="field-label">Visible Template Sections (Click to Toggle)</div>
                        <div className="toggle-chip-grid">
                          {[
                            ["allergy", "Allergy Banner"],
                            ["vitals", "Vitals Strip"],
                            ["weight", "Weight (kg) Chip"],
                            ["notes", "Per-Medicine Notes"],
                            ["advice", "Advice & Follow-up"],
                            ["red_flags", "Red Flags"],
                          ].map(([key, label]) => (
                            <button
                              key={key}
                              type="button"
                              className={`toggle-chip ${secState[key] ? "on" : ""}`}
                              onClick={() => toggleSec(key)}
                            >
                              {secState[key] ? "✓ " : "+ "}
                              {label}
                            </button>
                          ))}
                        </div>
                      </div>

                      <label style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 4, fontSize: "0.83rem", fontWeight: 600, color: "var(--muted)" }}>
                        Default Template Advice / Footer Note
                        <input
                          value={settings.template_footer || ""}
                          onChange={(e) => setSettings({ ...settings, template_footer: e.target.value })}
                          placeholder="e.g. Drink plenty of warm fluids. Review if fever persists > 3 days."
                        />
                      </label>
                    </div>
                  );
                })()}

                {settingsSubTab === "memory" && (
                  <div className="settings-two-col">
                    <div className="card">
                      <h3>Dosing, Formulary &amp; Context</h3>
                      <div className="form-grid" style={{ gridTemplateColumns: "1fr" }}>
                        <label>
                          Default Dosing Format
                          <select
                            value={settings.freq_format}
                            onChange={(e) => setSettings({ ...settings, freq_format: e.target.value })}
                          >
                            <option value="1-0-1">1-0-1 (Numeric)</option>
                            <option value="BD">BD / OD / TDS</option>
                          </select>
                        </label>
                        <label>
                          WhatsApp Language
                          <select
                            value={settings.wa_lang}
                            onChange={(e) => setSettings({ ...settings, wa_lang: e.target.value })}
                          >
                            <option value="en">English</option>
                            <option value="hinglish">Hinglish</option>
                          </select>
                        </label>
                        <label>
                          Clinic Formulary / Common Brands
                          <input
                            value={settings.clinic_formulary || ""}
                            onChange={(e) => setSettings({ ...settings, clinic_formulary: e.target.value })}
                            placeholder="e.g. Dolo 650, Pan-D, Crocin 500, Montair LC"
                          />
                        </label>
                        <label className="checkbox-label">
                          <input
                            type="checkbox"
                            checked={settings.use_memory_context !== false}
                            onChange={(e) => setSettings({ ...settings, use_memory_context: e.target.checked })}
                          />
                          <span>Use saved doctor preferences &amp; prior patient history during drafting</span>
                        </label>
                      </div>
                    </div>

                    <div className="card">
                      <h3>Saved Agent Memory (Learned from Your Edits)</h3>
                      {memoryItems.length === 0 ? (
                        <p className="muted">No learned preferences or edit feedback saved yet.</p>
                      ) : (
                        <table className="rx-table">
                          <thead>
                            <tr>
                              <th>Type</th>
                              <th>Detail</th>
                              <th>Date</th>
                              <th />
                            </tr>
                          </thead>
                          <tbody>
                            {memoryItems.map((m) => (
                              <tr key={m.id}>
                                <td><span className="pill">{m.category}</span></td>
                                <td>{m.detail}</td>
                                <td>{String(m.created_at || "").slice(0, 10)}</td>
                                <td>
                                  <button className="btn btn-ghost btn-sm" onClick={() => deleteMemory(m.id)}>
                                    Delete
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                    </div>
                  </div>
                )}

                <div className="settings-bottom-bar">
                  <span className="muted">Changes apply immediately to new OPD drafts after saving.</span>
                  <div className="actions-inline">
                    {savedMsg && <span className="pill pill-ok">{savedMsg}</span>}
                    <button className="btn btn-primary" onClick={saveSettings}>
                      Save Settings
                    </button>
                  </div>
                </div>
              </div>
            )}

            {tab === "admin" && (() => {
              const totalLogs = sessionLogs.length;
              const approvedLogs = sessionLogs.filter((l) => l.status === "approved").length;
              const flaggedLogs = sessionLogs.filter((l) => l.status !== "approved").length;
              const passedEvals = evalResults.filter(
                (r) =>
                  (r.metrics.unflagged_hallucinations?.passed ?? true) &&
                  (r.metrics.allergy_negation_errors?.passed ?? true) &&
                  (r.metrics.generic_all_caps_rate?.passed ?? true) &&
                  (r.metrics.dispense_qty_rate?.passed ?? true)
              ).length;
              const passRate = evalResults.length ? `${Math.round((passedEvals / evalResults.length) * 100)}%` : "—";
              const filteredLogs = sessionLogs.filter((l) => {
                if (adminStatusFilter === "approved" && l.status !== "approved") return false;
                if (adminStatusFilter === "flagged" && l.status === "approved") return false;
                const q = adminLogSearch.trim().toLowerCase();
                if (!q) return true;
                return (
                  String(l.session_id || "").toLowerCase().includes(q) ||
                  String(l.patient_id || "").toLowerCase().includes(q) ||
                  String(l.provider || "").toLowerCase().includes(q) ||
                  String(l.error || "").toLowerCase().includes(q)
                );
              });
              const agentsList = adminOverview?.agent_registry || [];
              const toolsList = adminOverview?.tool_registry || [];
              const filteredTools = toolsList.filter((t) => {
                if (toolKindFilter !== "all" && String(t.source_kind || "native") !== toolKindFilter) return false;
                const q = toolSearch.trim().toLowerCase();
                if (!q) return true;
                return (
                  String(t.name || "").toLowerCase().includes(q) ||
                  String(t.description || "").toLowerCase().includes(q)
                );
              });
              const hitlAgents = agentsList.filter((a) => a.requires_hitl).length;
              const openBreakers = toolsList.filter((t) => t.circuit_breaker_open).length;
              return (
              <>
                <div className="card no-print">
                  <div className="card-head">
                    <div>
                      <h3>Admin Console — Harness, Logs &amp; Evals</h3>
                      <p className="muted" style={{ margin: "4px 0 0" }}>
                        Inspect every registered agent, tool, fallback chain, session audit log, and safety evaluation from one place.
                      </p>
                    </div>
                    <div className="actions-inline">
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => runAdminEvals(evalDay)}
                      >
                        Refresh
                      </button>
                    </div>
                  </div>
                  <div className="admin-guide-grid">
                    {[
                      {
                        id: "harness",
                        step: "1. Harness & Agents",
                        desc: "Review agent identities, tool permissions, fallback chains & circuit breakers. Click any card/row to inspect.",
                      },
                      {
                        id: "logs",
                        step: "2. Session Logs",
                        desc: "Audit every consult (approved, draft, or failed). Click any row to open the full session.",
                      },
                      {
                        id: "evals",
                        step: "3. Safety Evaluations",
                        desc: "Run 10 deterministic + 2 AI Judge metrics asynchronously and inspect per-visit breakdowns.",
                      },
                    ].map((g) => (
                      <button
                        key={g.id}
                        type="button"
                        className={`admin-guide-step ${adminSubTab === g.id ? "active" : ""}`}
                        onClick={() => setAdminSubTab(g.id)}
                      >
                        <strong>{g.step}</strong>
                        <span>{g.desc}</span>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="admin-kpi-grid admin-kpi-5 no-print">
                  <div className="admin-kpi-card">
                    <span className="admin-kpi-label">Total Sessions</span>
                    <strong className="admin-kpi-value">{totalLogs}</strong>
                    <span className="muted">{approvedLogs} approved · {flaggedLogs} draft/failed</span>
                  </div>
                  <div className="admin-kpi-card">
                    <span className="admin-kpi-label">Safety Pass Rate</span>
                    <strong className="admin-kpi-value">{passRate}</strong>
                    <span className="muted">{evalResults.length} evaluated visit(s)</span>
                  </div>
                  <div className="admin-kpi-card">
                    <span className="admin-kpi-label">Registered Agents</span>
                    <strong className="admin-kpi-value">{agentsList.length}</strong>
                    <span className="muted">{hitlAgents} HITL-gated · {agentsList.length - hitlAgents} autonomous</span>
                  </div>
                  <div className="admin-kpi-card">
                    <span className="admin-kpi-label">Tools &amp; MCP</span>
                    <strong className="admin-kpi-value">{toolsList.length}</strong>
                    <span className="muted">{openBreakers} open breaker(s) · {adminOverview?.ehr_records_count ?? 0} EHR</span>
                  </div>
                  <div className="admin-kpi-card">
                    <span className="admin-kpi-label">Rate Limit</span>
                    <strong className="admin-kpi-value">{adminOverview?.rate_limit_rpm ?? 2} rpm</strong>
                    <span className="muted">Per-doctor safety cap</span>
                  </div>
                </div>

                <div className="settings-subtabs no-print">
                  <button
                    type="button"
                    className={`subtab-btn ${adminSubTab === "harness" ? "active" : ""}`}
                    onClick={() => setAdminSubTab("harness")}
                  >
                    Harness, Agents &amp; Tools ({agentsList.length + toolsList.length})
                  </button>
                  <button
                    type="button"
                    className={`subtab-btn ${adminSubTab === "logs" ? "active" : ""}`}
                    onClick={() => setAdminSubTab("logs")}
                  >
                    Session Logs ({totalLogs})
                  </button>
                  <button
                    type="button"
                    className={`subtab-btn ${adminSubTab === "evals" ? "active" : ""}`}
                    onClick={() => setAdminSubTab("evals")}
                  >
                    Safety Evaluations ({evalResults.length})
                  </button>
                </div>

                {adminSubTab === "harness" && adminOverview && (
                  <>
                    <div className="card no-print">
                      <div className="card-head">
                        <div>
                          <h3>Model Routing &amp; Guardrails</h3>
                          <p className="muted" style={{ margin: "4px 0 0" }}>
                            STT: <code>{(adminOverview.stt_chain || [])[0] || "—"}</code>
                            {(adminOverview.stt_chain || []).length > 1 ? ` (+${adminOverview.stt_chain.length - 1} fallbacks)` : ""}
                            {" · "}
                            LLM: <code>{(adminOverview.llm_chain || [])[0] || "—"}</code>
                            {(adminOverview.llm_chain || []).length > 1 ? ` (+${adminOverview.llm_chain.length - 1} fallbacks)` : ""}
                            {" · "}
                            Max {adminOverview.harness_settings?.max_retries_per_provider ?? 1} retry · {adminOverview.harness_settings?.max_wall_time_sec ?? 25}s SLA
                          </p>
                        </div>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => setShowRoutingDetails((v) => !v)}
                        >
                          {showRoutingDetails ? "Hide Details ▲" : "Show Routing Details ▼"}
                        </button>
                      </div>
                      {showRoutingDetails && (
                      <div className="chain-list" style={{ marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
                        <div className="chain-row">
                          <span className="chain-label">STT Chain</span>
                          <div className="chain-pills">
                            {(adminOverview.stt_chain || []).map((name, idx) => (
                              <React.Fragment key={name}>
                                {idx > 0 && <span className="chain-arrow">→</span>}
                                <span className={`pill ${idx === 0 ? "pill-ok" : ""}`}><code>{name}</code></span>
                              </React.Fragment>
                            ))}
                          </div>
                        </div>
                        <div className="chain-row">
                          <span className="chain-label">LLM Chain</span>
                          <div className="chain-pills">
                            {(adminOverview.llm_chain || []).map((name, idx) => (
                              <React.Fragment key={name}>
                                {idx > 0 && <span className="chain-arrow">→</span>}
                                <span className={`pill ${idx === 0 ? "pill-ok" : ""}`}><code>{name}</code></span>
                              </React.Fragment>
                            ))}
                          </div>
                        </div>
                        <div className="chain-row">
                          <span className="chain-label">Repair Chain</span>
                          <div className="chain-pills">
                            {(adminOverview.repair_chain || []).map((name, idx) => (
                              <React.Fragment key={name}>
                                {idx > 0 && <span className="chain-arrow">→</span>}
                                <span className={`pill ${idx === 0 ? "pill-ok" : ""}`}><code>{name}</code></span>
                              </React.Fragment>
                            ))}
                          </div>
                        </div>
                        <div className="chain-row">
                          <span className="chain-label">Triage / Blocked</span>
                          <div className="chain-pills">
                            <span className="pill">Triage: <code>{adminOverview.triage_model || "—"}</code></span>
                            {(adminOverview.blocked_primary_models || []).map((m) => (
                              <span key={m} className="pill pill-warn">Blocked: {m}</span>
                            ))}
                          </div>
                        </div>
                      </div>
                      )}
                    </div>

                    <div className="card no-print">
                      <div className="card-head">
                        <div>
                          <h3>Registered Agent Identities ({agentsList.length})</h3>
                          <p className="muted" style={{ margin: "2px 0 0" }}>
                            Click any agent card to inspect its output schema, allowed tools, budget, and HITL policy.
                          </p>
                        </div>
                        <span className="pill pill-ok">Least-Privilege Active</span>
                      </div>
                      <div className="agent-card-grid">
                        {agentsList.map((a) => (
                          <button
                            key={a.agent_id}
                            type="button"
                            className="agent-card"
                            onClick={() => setSelectedHarnessItem({ type: "agent", item: a })}
                          >
                            <div className="agent-card-top">
                              <div>
                                <code>{a.agent_id}</code>
                                <div className="agent-role">{a.role}</div>
                              </div>
                              <div className="actions-inline">
                                <span className={`pill ${a.enabled !== false ? "pill-ok" : "pill-warn"}`}>
                                  {a.enabled !== false ? "Enabled" : "Disabled"}
                                </span>
                                <span className={`pill ${a.requires_hitl ? "pill-ok" : ""}`}>
                                  {a.requires_hitl ? "HITL" : "Autonomous"}
                                </span>
                                {a.read_only && <span className="pill">Read-Only</span>}
                              </div>
                            </div>
                            <p className="muted" style={{ margin: "6px 0 10px", textAlign: "left" }}>{a.description}</p>
                            <div className="agent-card-meta">
                              <span>Schema: <strong>{a.output_schema}</strong></span>
                              <span>Max calls: <strong>{a.max_model_calls}</strong></span>
                              <span>Tools: <strong>{(a.allowed_tools || []).length}</strong></span>
                            </div>
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="card no-print">
                      <div className="card-head">
                        <div>
                          <h3>Harness Tool &amp; MCP Registry ({filteredTools.length})</h3>
                          <p className="muted" style={{ margin: "2px 0 0" }}>
                            Click any tool row to inspect its full policy, timeout, and circuit breaker state.
                          </p>
                        </div>
                        <div className="actions-inline">
                          <input
                            className="admin-search-input"
                            value={toolSearch}
                            onChange={(e) => setToolSearch(e.target.value)}
                            placeholder="Filter tools or MCP…"
                          />
                          <div className="segmented-tabs">
                            {["all", ...Array.from(new Set(toolsList.map((t) => String(t.source_kind || "native"))))].map((kind) => (
                              <button
                                key={kind}
                                type="button"
                                className={`seg-btn ${toolKindFilter === kind ? "active" : ""}`}
                                onClick={() => setToolKindFilter(kind)}
                              >
                                {kind === "all" ? "All" : kind.toUpperCase()}
                              </button>
                            ))}
                          </div>
                        </div>
                      </div>
                      <table className="rx-table">
                        <thead>
                          <tr>
                            <th>Tool / MCP Name</th>
                            <th>Kind</th>
                            <th>Description</th>
                            <th>Timeout</th>
                            <th>Breaker</th>
                          </tr>
                        </thead>
                        <tbody>
                          {filteredTools.length === 0 ? (
                            <tr>
                              <td colSpan={5} className="muted">No tools match this filter.</td>
                            </tr>
                          ) : (
                            filteredTools.map((t) => (
                              <tr
                                key={t.name}
                                className="clickable-row"
                                onClick={() => setSelectedHarnessItem({ type: "tool", item: t })}
                              >
                                <td><code>{t.name}</code></td>
                                <td>
                                  <span className={`pill ${t.source_kind === "mcp" ? "pill-ok" : ""}`}>
                                    {String(t.source_kind || "native").toUpperCase()}
                                  </span>
                                </td>
                                <td>{t.description}</td>
                                <td>{t.timeout_seconds}s</td>
                                <td>
                                  <span className={`pill ${t.circuit_breaker_open ? "pill-warn" : "pill-ok"}`}>
                                    {t.circuit_breaker_open ? "OPEN" : "CLOSED"}
                                  </span>
                                </td>
                              </tr>
                            ))
                          )}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}

                {adminSubTab === "logs" && (
                <div className="card no-print">
                  <div className="card-head">
                    <h3>All Session Logs (Succeeded, Failed &amp; Unapproved)</h3>
                    <div className="actions-inline">
                      <input
                        className="admin-search-input"
                        value={adminLogSearch}
                        onChange={(e) => setAdminLogSearch(e.target.value)}
                        placeholder="Search session, patient, error…"
                      />
                      <div className="segmented-tabs">
                        {[
                          { id: "all", label: "All" },
                          { id: "approved", label: "Approved" },
                          { id: "flagged", label: "Draft/Failed" },
                        ].map((f) => (
                          <button
                            key={f.id}
                            type="button"
                            className={`seg-btn ${adminStatusFilter === f.id ? "active" : ""}`}
                            onClick={() => setAdminStatusFilter(f.id)}
                          >
                            {f.label}
                          </button>
                        ))}
                      </div>
                      <span className="pill">{filteredLogs.length} event(s)</span>
                    </div>
                  </div>
                  <table className="rx-table">
                    <thead>
                      <tr>
                        <th>Session</th>
                        <th>Patient</th>
                        <th>Status</th>
                        <th>Provider</th>
                        <th>Error / Note</th>
                        <th>Date</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredLogs.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="muted">No matching session events.</td>
                        </tr>
                      ) : (
                        filteredLogs.map((l) => (
                          <tr
                            key={l.session_id}
                            className="clickable-row"
                            onClick={() => openAdminSession(l.session_id)}
                          >
                            <td><strong>{l.session_id}</strong></td>
                            <td>{l.patient_id}</td>
                            <td>
                              <span className={`pill ${l.status === "approved" ? "pill-ok" : "pill-warn"}`}>
                                {l.status.toUpperCase()}
                              </span>
                            </td>
                            <td>{l.provider || "—"}</td>
                            <td>{l.error || "—"}</td>
                            <td>{String(l.created_at || "").slice(0, 10)}</td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
                )}

                {adminSubTab === "evals" && (
                <div className="card no-print">
                  <div className="card-head">
                    <h3>Admin — Session Evaluations (On-Demand / By Day)</h3>
                    <div className="actions-inline">
                      <input
                        type="date"
                        value={evalDay}
                        onChange={(e) => {
                          const v = e.target.value;
                          setEvalDay(v);
                          runAdminEvals(v);
                        }}
                      />
                      <button className="btn btn-primary btn-sm" onClick={() => triggerFullAsyncEval(evalDay)}>
                        {evalJob && (evalJob.status === "queued" || evalJob.status === "running")
                          ? `Running (${evalJob.processed_sessions || 0}/${evalJob.total_sessions || 0})...`
                          : "Run Full Async Eval"}
                      </button>
                      {evalDay && (
                        <button
                          className="btn btn-ghost btn-sm"
                          onClick={() => {
                            setEvalDay("");
                            runAdminEvals("");
                          }}
                        >
                          Clear Day
                        </button>
                      )}
                    </div>
                  </div>
                  <p className="muted">
                    Runs 10 deterministic safety/ops metrics + 2 background AI judges asynchronously (non-blocking; Prefect/DBOS plugs in later).
                    {evalJob && (
                      <span>
                        {" "}· Latest job <strong>{evalJob.job_id}</strong>: <strong>{evalJob.status}</strong>
                        {evalJob.total_sessions > 0 ? ` (${evalJob.processed_sessions}/${evalJob.total_sessions})` : ""}
                      </span>
                    )}
                  </p>
                  <div style={{ overflowX: "auto" }}>
                    <table className="rx-table">
                      <thead>
                        <tr>
                          <th>Session</th>
                          <th>Patient</th>
                          <th>Date</th>
                          <th>Clinical Safety</th>
                          <th>Safety Issues</th>
                          <th>Rx Compliance</th>
                          <th>Speed</th>
                          <th>Edits</th>
                          <th>Cost</th>
                          <th>AI Review</th>
                        </tr>
                      </thead>
                      <tbody>
                        {evalResults.length === 0 ? (
                          <tr>
                            <td colSpan={10} className="muted">No approved sessions found for this filter.</td>
                          </tr>
                        ) : (
                          evalResults.map((r) => {
                            const safetyIssues =
                              Number(r.metrics.unflagged_hallucinations?.value || 0) +
                              Number(r.metrics.allergy_negation_errors?.value || 0);
                            const clinicalPassed =
                              (r.metrics.unflagged_hallucinations?.passed ?? true) &&
                              (r.metrics.allergy_negation_errors?.passed ?? true) &&
                              (r.metrics.generic_all_caps_rate?.passed ?? true) &&
                              (r.metrics.dispense_qty_rate?.passed ?? true) &&
                              (r.metrics.clinical_ambiguity_score?.passed ?? true) &&
                              (r.metrics.omission_check?.passed ?? true);
                            const rxCompliance = Math.round(
                              ((Number(r.metrics.generic_all_caps_rate?.value ?? 1) +
                                Number(r.metrics.dispense_qty_rate?.value ?? 1)) /
                                2) *
                                100
                            );
                            const speedMs = Number(r.metrics.e2e_latency_ms?.value || 0);
                            return (
                              <tr
                                key={r.session_id}
                                className={expandedEvalSession === r.session_id ? "selected-eval-row" : ""}
                                style={{ cursor: "pointer" }}
                                onClick={() =>
                                  setExpandedEvalSession(expandedEvalSession === r.session_id ? null : r.session_id)
                                }
                              >
                                <td><strong>{r.session_id}</strong></td>
                                <td>{r.patient_id}</td>
                                <td>{r.created_at.slice(0, 10)}</td>
                                <td>
                                  <span className={`pill ${clinicalPassed ? "pill-ok" : "pill-warn"}`}>
                                    {clinicalPassed ? "PASS" : "FAIL"}
                                  </span>
                                </td>
                                <td>{safetyIssues === 0 ? "0 issues" : `${safetyIssues} flagged`}</td>
                                <td>{`${rxCompliance}%`}</td>
                                <td>{speedMs > 0 ? `${(speedMs / 1000).toFixed(1)}s` : "—"}</td>
                                <td>{r.metrics.edit_burden?.value ?? 0}</td>
                                <td>{`₹${Number(r.metrics.cost_per_visit_inr?.value || 0).toFixed(2)}`}</td>
                                <td>
                                  {r.judges_run ? (
                                    <span
                                      className={`pill ${
                                        r.metrics.clinical_ambiguity_score?.passed &&
                                        r.metrics.omission_check?.passed
                                          ? "pill-ok"
                                          : "pill-warn"
                                      }`}
                                    >
                                      {r.metrics.omission_check?.value
                                        ? `${r.metrics.omission_check.value} missed`
                                        : "Verified"}
                                    </span>
                                  ) : (
                                    <span className="muted">Pending</span>
                                  )}
                                </td>
                              </tr>
                            );
                          })
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
                )}

                {selectedHarnessItem && (
                  <div
                    className="eval-drawer-backdrop no-print"
                    onClick={() => setSelectedHarnessItem(null)}
                  >
                    <aside className="eval-drawer" onClick={(e) => e.stopPropagation()}>
                      <div className="eval-drawer-head">
                        <div>
                          <span className="pill" style={{ marginBottom: 6 }}>
                            {selectedHarnessItem.type === "agent" ? "Agent Identity Spec" : "Tool / MCP Spec"}
                          </span>
                          <h3>
                            <code>
                              {selectedHarnessItem.type === "agent"
                                ? selectedHarnessItem.item.agent_id
                                : selectedHarnessItem.item.name}
                            </code>
                          </h3>
                          <div className="muted">
                            {selectedHarnessItem.type === "agent"
                              ? `${selectedHarnessItem.item.role} · v${selectedHarnessItem.item.version || "1.0"}`
                              : `${String(selectedHarnessItem.item.source_kind || "native").toUpperCase()} Tool`}
                          </div>
                        </div>
                        <button className="btn btn-ghost btn-sm" onClick={() => setSelectedHarnessItem(null)}>
                          Close ✕
                        </button>
                      </div>

                      <div className="eval-drawer-list">
                        <div className="eval-drawer-item">
                          <strong>Purpose</strong>
                          <p className="muted" style={{ margin: "6px 0 0" }}>
                            {selectedHarnessItem.item.description}
                          </p>
                        </div>

                        {selectedHarnessItem.type === "agent" ? (
                          <>
                            <div className="eval-drawer-item">
                              <div className="eval-drawer-row">
                                <strong>Output Schema</strong>
                                <code>{selectedHarnessItem.item.output_schema}</code>
                              </div>
                            </div>
                            <div className="eval-drawer-item">
                              <div className="eval-drawer-row">
                                <strong>Model Chain</strong>
                                <code>{selectedHarnessItem.item.model_chain}</code>
                              </div>
                            </div>
                            <div className="eval-drawer-item">
                              <div className="eval-drawer-row">
                                <strong>Budget Limits</strong>
                                <span>
                                  {selectedHarnessItem.item.max_model_calls} call(s) · {selectedHarnessItem.item.max_wall_time_sec}s wall
                                </span>
                              </div>
                            </div>
                            <div className="eval-drawer-item">
                              <div className="eval-drawer-row">
                                <strong>Governance</strong>
                                <div className="actions-inline">
                                  <span className={`pill ${selectedHarnessItem.item.requires_hitl ? "pill-ok" : ""}`}>
                                    {selectedHarnessItem.item.requires_hitl ? "HITL Required" : "Autonomous"}
                                  </span>
                                  <span className="pill">
                                    {selectedHarnessItem.item.read_only ? "Read-Only" : "Read-Write"}
                                  </span>
                                </div>
                              </div>
                            </div>
                            <div className="eval-drawer-item">
                              <div className="eval-drawer-row">
                                <strong>Admin Runtime Control</strong>
                                <span className="pill pill-warn">Read-Only Lock (v1)</span>
                              </div>
                              <p className="muted" style={{ margin: "6px 0 8px" }}>
                                Registry mutations via API are blocked in v1. Clicking below will show the lock warning.
                              </p>
                              <div className="eval-drawer-row">
                                <button
                                  type="button"
                                  className="btn btn-sm btn-ghost"
                                  onClick={() =>
                                    updateAdminAgent(selectedHarnessItem.item.agent_id, {
                                      enabled: selectedHarnessItem.item.enabled === false,
                                    })
                                  }
                                >
                                  {selectedHarnessItem.item.enabled !== false ? "Disable Agent (Locked)" : "Enable Agent (Locked)"}
                                </button>
                                <input
                                  type="number"
                                  min={1}
                                  max={10}
                                  style={{ width: 76 }}
                                  value={selectedHarnessItem.item.max_model_calls ?? 1}
                                  onChange={(e) =>
                                    updateAdminAgent(selectedHarnessItem.item.agent_id, {
                                      max_model_calls: Number(e.target.value || 1),
                                    })
                                  }
                                />
                              </div>
                              {registryLockMsg && (
                                <div className="status-msg" style={{ marginTop: 8 }}>
                                  {registryLockMsg}
                                </div>
                              )}
                            </div>
                            <div className="eval-drawer-item">
                              <strong>Allowed Tools ({(selectedHarnessItem.item.allowed_tools || []).length})</strong>
                              {(selectedHarnessItem.item.allowed_tools || []).length === 0 ? (
                                <p className="muted" style={{ margin: "6px 0 0" }}>
                                  None (<code>tools=[]</code> — pure structured extraction/repair).
                                </p>
                              ) : (
                                <div className="chain-pills" style={{ marginTop: 8 }}>
                                  {selectedHarnessItem.item.allowed_tools.map((toolName) => (
                                    <span key={toolName} className="pill pill-ok">
                                      <code>{toolName}</code>
                                    </span>
                                  ))}
                                </div>
                              )}
                            </div>
                          </>
                        ) : (
                          <>
                            <div className="eval-drawer-item">
                              <div className="eval-drawer-row">
                                <strong>Source Kind</strong>
                                <span className={`pill ${selectedHarnessItem.item.source_kind === "mcp" ? "pill-ok" : ""}`}>
                                  {String(selectedHarnessItem.item.source_kind || "native").toUpperCase()}
                                </span>
                              </div>
                            </div>
                            <div className="eval-drawer-item">
                              <div className="eval-drawer-row">
                                <strong>Timeout Budget</strong>
                                <span>{selectedHarnessItem.item.timeout_seconds}s</span>
                              </div>
                            </div>
                            <div className="eval-drawer-item">
                              <div className="eval-drawer-row">
                                <strong>Circuit Breaker</strong>
                                <span className={`pill ${selectedHarnessItem.item.circuit_breaker_open ? "pill-warn" : "pill-ok"}`}>
                                  {selectedHarnessItem.item.circuit_breaker_open ? "OPEN" : "CLOSED"}
                                </span>
                              </div>
                            </div>
                            <div className="eval-drawer-item">
                              <strong>Input Parameter Schema</strong>
                              {(() => {
                                const schema = selectedHarnessItem.item.input_schema || {};
                                const props = schema.properties || {};
                                const required = new Set(schema.required || []);
                                const entries = Object.entries(props);
                                if (entries.length === 0) {
                                  return <p className="muted" style={{ margin: "6px 0 0" }}>No parameters required (empty input).</p>;
                                }
                                return (
                                  <div className="chain-list" style={{ marginTop: 8 }}>
                                    {entries.map(([pName, pMeta]) => (
                                      <div key={pName} style={{ fontSize: "0.82rem" }}>
                                        <div>
                                          <code>{pName}</code>{" "}
                                          <span className="pill">{pMeta.type || "any"}</span>{" "}
                                          {required.has(pName) && <span className="pill pill-warn">required</span>}
                                        </div>
                                        {pMeta.description && (
                                          <div className="muted" style={{ marginTop: 2 }}>{pMeta.description}</div>
                                        )}
                                      </div>
                                    ))}
                                  </div>
                                );
                              })()}
                            </div>
                          </>
                        )}
                      </div>
                    </aside>
                  </div>
                )}

                {expandedEvalSession && (() => {
                  const activeEval = evalResults.find((x) => x.session_id === expandedEvalSession);
                  if (!activeEval) return null;
                  return (
                    <div
                      className="eval-drawer-backdrop no-print"
                      onClick={() => setExpandedEvalSession(null)}
                    >
                    <aside className="eval-drawer" onClick={(e) => e.stopPropagation()}>
                      <div className="eval-drawer-head">
                        <div>
                          <h3>{activeEval.session_id}</h3>
                          <div className="muted">
                            {activeEval.patient_id} · {activeEval.created_at.slice(0, 10)}
                          </div>
                        </div>
                        <button className="btn btn-ghost btn-sm" onClick={() => setExpandedEvalSession(null)}>
                          Close ✕
                        </button>
                      </div>
                      <div className="eval-drawer-list">
                        {Object.entries(activeEval.metrics || {}).map(([mKey, mVal]) => {
                          const reg = metricRegistry[mKey] || {};
                          const fallback = EVAL_METRIC_LABELS[mKey] || { label: mKey, format: (v) => String(v) };
                          const label = reg.label || fallback.label;
                          const meaning = reg.business_meaning || "";
                          const isOpen = openMetricInfo === mKey;
                          return (
                            <div key={mKey} className="eval-drawer-item">
                              <div className="eval-drawer-row">
                                <div className="eval-label-group">
                                  <strong>{label}</strong>
                                  {meaning && (
                                    <button
                                      type="button"
                                      className={`info-chip-btn ${isOpen ? "active" : ""}`}
                                      title={meaning}
                                      onClick={() => setOpenMetricInfo(isOpen ? null : mKey)}
                                    >
                                      !
                                    </button>
                                  )}
                                </div>
                                <span className={`pill ${mVal.passed ? "pill-ok" : "pill-warn"}`}>
                                  {fallback.format(mVal.value)}
                                </span>
                              </div>
                              {isOpen && meaning && <div className="metric-meaning-box">{meaning}</div>}
                              {mVal.detail && mVal.detail !== "not_recorded" && (
                                <p className="muted" style={{ marginTop: 6, marginBottom: 0 }}>{mVal.detail}</p>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </aside>
                    </div>
                  );
                })()}

                {selectedSessionDetail && (
                  <div className="card no-print">
                    <div className="card-head">
                      <h3>Agent Session View — {selectedSessionDetail.session_id}</h3>
                      <button className="btn btn-ghost btn-sm" onClick={() => setSelectedSessionDetail(null)}>
                        Close
                      </button>
                    </div>
                    {selectedSessionDetail.log && (
                      <div className="meta-row">
                        <div>
                          <strong>Status:</strong> {String(selectedSessionDetail.log.status || "").toUpperCase()} |{" "}
                          <strong>Provider:</strong> {selectedSessionDetail.log.provider || "—"} |{" "}
                          <strong>Error:</strong> {selectedSessionDetail.log.error || "None"}
                        </div>
                      </div>
                    )}
                    {selectedSessionDetail.draft ? (
                      <div className="transcript-list">
                        {(selectedSessionDetail.draft.transcript || []).map((t, idx) => (
                          <div key={idx} className={`turn role-${t.role || "speaker"}`}>
                            <div className="turn-label">{`${t.speaker_id} · ${(t.role || "speaker").toUpperCase()}`}</div>
                            <div>{t.text}</div>
                          </div>
                        ))}
                        <div className="turn role-doctor">
                          <div className="turn-label">AGENT OUTPUT · APPROVED Rx</div>
                          <div>
                            {(selectedSessionDetail.draft.rx_items || [])
                              .map((r) => `${r.drug_name} (${r.frequency || ""} ${r.duration || ""})`)
                              .join(", ") || "No medications prescribed"}
                          </div>
                        </div>
                      </div>
                    ) : (
                      <p className="muted">No draft saved for this session (failed).</p>
                    )}
                  </div>
                )}
              </>
              );
            })()}
          </div>
        </div>

        {/* Bottom Docked Composer (Consult tab when active thread/draft/listening) */}
        {tab === "consult" && (draft || listening || isBusy || pendingTranscript.length > 0 || workspaceAskMessages.length > 0 || workspaceAskLoading) && (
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
                  <div className="actions-inline">
                    <span className="pill">{tpl.label}</span>
                    <span className="pill pill-ok">{spec.label}</span>
                  </div>
                  <div className="spec-rule-banner">
                    <strong>Active Guardrail:</strong> {spec.rule}
                  </div>
                  {secState.allergy && (
                    <div className="allergy-banner">Allergies: drug (none reported)</div>
                  )}
                  <div className="patient-strip">
                    <div className="info-chip"><span>Patient</span><strong>Aarav</strong></div>
                    <div className="info-chip"><span>Age</span><strong>{activeTplKey === "pediatric" ? "6 yr" : "34 yr"}</strong></div>
                    {secState.weight && <div className="info-chip"><span>Weight</span><strong>20 kg</strong></div>}
                  </div>
                  {secState.vitals && (
                    <div className="clinical-grid">
                      <div className="vital-tile"><div className="vital-label">BP</div><div className="vital-value">{activeSpecKey === "cardiology" ? "138/86" : "120/80"}</div></div>
                      <div className="vital-tile"><div className="vital-label">Pulse</div><div className="vital-value">78 bpm</div></div>
                      <div className="vital-tile"><div className="vital-label">Temp</div><div className="vital-value">100.4 F</div></div>
                      <div className="vital-tile"><div className="vital-label">SpO2</div><div className="vital-value">98%</div></div>
                    </div>
                  )}
                  <table className="rx-table">
                    <thead>
                      <tr>
                        <th>Medicine / GENERIC</th>
                        <th>Freq</th>
                        {secState.notes && <th>Notes</th>}
                        <th>Qty</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>
                          <strong>{activeTplKey === "pediatric" ? "Crocin 500" : "Dolo 650"}</strong>
                          <div className="generic-name">PARACETAMOL</div>
                        </td>
                        <td>{settings.freq_format || "1-0-1"} · 3d</td>
                        {secState.notes && <td className="muted">{activeTplKey === "pediatric" ? "half tablet, sirf bukhar hone par" : "after food"}</td>}
                        <td>{activeTplKey === "pediatric" ? "3 tablets" : "6 tablets"}</td>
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
