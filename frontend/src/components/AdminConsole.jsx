import React, { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Calculator,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  ClipboardList,
  Cpu,
  Database,
  FlaskConical,
  Globe,
  HeartHandshake,
  HeartPulse,
  History,
  Languages,
  Leaf,
  Link2,
  Lock,
  MessageSquareText,
  Pill,
  Plug,
  Quote,
  RefreshCw,
  Scale,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Wrench,
  X,
} from "lucide-react";

const AGENT_VISUALS = {
  react_intake_agent: { icon: Stethoscope, cls: "bg-teal-500/12 text-teal-600 dark:text-teal-300" },
  react_plan_agent: { icon: ClipboardList, cls: "bg-sky-500/12 text-sky-600 dark:text-sky-300" },
  react_repair_agent: { icon: ShieldAlert, cls: "bg-amber-500/12 text-amber-600 dark:text-amber-300" },
  patient_qa_agent: { icon: MessageSquareText, cls: "bg-indigo-500/12 text-indigo-600 dark:text-indigo-300" },
  eval_judge_agent: { icon: Scale, cls: "bg-violet-500/12 text-violet-600 dark:text-violet-300" },
  patient_portal_chat_agent: { icon: HeartHandshake, cls: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-300" },
};

const MEMORY_SCOPE_META = {
  session_turns: { label: "Session Turns", desc: "Short-term rolling chat window (max 6 turns)." },
  doctor_preferences: { label: "Doctor Prefs", desc: "Letterhead, formulary, dosing & template settings." },
  patient_approved_history: { label: "Approved History", desc: "Longitudinal approved visits & allergies for one patient." },
  approved_visit_only: { label: "Single Visit Only", desc: "Strictly the linked approved prescription (no cross-visit access)." },
};

const TOOL_VISUALS = {
  lookup_indian_drug: { icon: Pill, cls: "bg-teal-500/12 text-teal-600 dark:text-teal-300" },
  calculate_rule65_quantity: { icon: Calculator, cls: "bg-teal-500/12 text-teal-600 dark:text-teal-300" },
  verify_transcript_quote: { icon: Quote, cls: "bg-amber-500/12 text-amber-600 dark:text-amber-300" },
  link_transcript_evidence: { icon: Link2, cls: "bg-sky-500/12 text-sky-600 dark:text-sky-300" },
  search_patient_visits: { icon: History, cls: "bg-indigo-500/12 text-indigo-600 dark:text-indigo-300" },
  get_patient_allergies_and_vitals: { icon: HeartPulse, cls: "bg-rose-500/12 text-rose-600 dark:text-rose-300" },
  lookup_icd10_code: { icon: BookOpen, cls: "bg-sky-500/12 text-sky-600 dark:text-sky-300" },
  normalize_lab_loinc: { icon: FlaskConical, cls: "bg-cyan-500/12 text-cyan-600 dark:text-cyan-300" },
  annotate_medical_slang: { icon: Languages, cls: "bg-violet-500/12 text-violet-600 dark:text-violet-300" },
  check_ayush_interactions: { icon: Leaf, cls: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-300" },
};

const TOOL_KIND_VISUALS = {
  external_api: { icon: Globe, cls: "bg-sky-500/12 text-sky-600 dark:text-sky-300" },
  embedding: { icon: Sparkles, cls: "bg-violet-500/12 text-violet-600 dark:text-violet-300" },
  mcp: { icon: Plug, cls: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-300" },
  native: { icon: Wrench, cls: "bg-teal-500/12 text-teal-600 dark:text-teal-300" },
};
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui/card";
import { Input } from "./ui/input";
import { cn } from "../lib/utils";

const EVAL_METRIC_LABELS = {
  unflagged_hallucinations: { label: "Ungrounded Rx Items", format: (v) => String(v ?? 0) },
  allergy_negation_errors: { label: "Allergy Negation Errors", format: (v) => String(v ?? 0) },
  generic_all_caps_rate: { label: "Generic Salt (ALL CAPS)", format: (v) => `${Math.round(Number(v ?? 0) * 100)}%` },
  dispense_qty_rate: { label: "Dispense Qty Calculated", format: (v) => `${Math.round(Number(v ?? 0) * 100)}%` },
  edit_burden: { label: "Doctor Edits", format: (v) => String(v ?? 0) },
  review_time_sec: { label: "Doctor Review Time", format: (v) => `${Number(v ?? 0).toFixed(1)}s` },
  e2e_latency_ms: { label: "Drafting Speed", format: (v) => `${(Number(v ?? 0) / 1000).toFixed(1)}s` },
  fallback_used: { label: "Backup Model Used", format: (v) => (Number(v ?? 0) ? "Yes" : "No") },
  tool_call_success_rate: { label: "Drug Lookup Reliability", format: (v) => `${Math.round(Number(v ?? 0) * 100)}%` },
  cost_per_visit_inr: { label: "Cost per Visit", format: (v) => `₹${Number(v ?? 0).toFixed(2)}` },
  clinical_ambiguity_score: { label: "AI Judge: Ambiguity Check", format: (v) => `${Math.round(Number(v ?? 0) * 100)}%` },
  omission_check: { label: "AI Judge: Missed Facts", format: (v) => `${v ?? 0} missed` },
};

const KIND_BADGE_MAP = {
  native: { variant: "native", label: "Native" },
  external_api: { variant: "info", label: "External API" },
  embedding: { variant: "violet", label: "Embedding" },
  mcp: { variant: "success", label: "MCP" },
};

function kindMeta(sourceKind) {
  const key = String(sourceKind || "native").toLowerCase();
  return KIND_BADGE_MAP[key] || { variant: "native", label: key.toUpperCase() };
}

export default function AdminConsole({
  adminOverview,
  sessionLogs,
  evalResults,
  evalDay,
  setEvalDay,
  evalJob,
  metricRegistry,
  runAdminEvals,
  triggerFullAsyncEval,
  openAdminSession,
  selectedSessionDetail,
  setSelectedSessionDetail,
  updateAdminAgent,
  registryLockMsg,
  selectedHarnessItem,
  setSelectedHarnessItem,
  expandedEvalSession,
  setExpandedEvalSession,
}) {
  const [adminSubTab, setAdminSubTab] = useState("harness");
  const [toolKindFilter, setToolKindFilter] = useState("all");
  const [toolSearch, setToolSearch] = useState("");
  const [showRoutingDetails, setShowRoutingDetails] = useState(false);
  const [openMetricInfo, setOpenMetricInfo] = useState(null);
  const [adminLogSearch, setAdminLogSearch] = useState("");
  const [adminStatusFilter, setAdminStatusFilter] = useState("all");

  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== "Escape") return;
      if (selectedHarnessItem) setSelectedHarnessItem(null);
      if (expandedEvalSession) setExpandedEvalSession(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectedHarnessItem, expandedEvalSession, setSelectedHarnessItem, setExpandedEvalSession]);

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
  const toolKinds = ["all", ...Array.from(new Set(toolsList.map((t) => String(t.source_kind || "native"))))];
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
    <div className="flex flex-col gap-4 no-print">
      {/* Header & Quick Orientation */}
      <Card>
        <CardHeader>
          <div>
            <CardTitle className="flex items-center gap-2 text-lg">
              <ShieldCheck className="h-5 w-5 text-[var(--primary)]" />
              Admin Console — Harness, Logs &amp; Evals
            </CardTitle>
            <CardDescription>
              Inspect every registered agent, tool, fallback chain, session audit log, and safety evaluation from one place.
            </CardDescription>
          </div>
          <Button variant="outline" size="sm" onClick={() => runAdminEvals(evalDay)}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
            {[
              {
                id: "harness",
                icon: Cpu,
                step: "1. Harness & Agents",
                count: agentsList.length + toolsList.length,
                desc: "Review agent identities, tool permissions, fallback chains & circuit breakers.",
              },
              {
                id: "logs",
                icon: Activity,
                step: "2. Session Logs",
                count: totalLogs,
                desc: "Audit every consult (approved, draft, or failed). Click any row to inspect.",
              },
              {
                id: "evals",
                icon: ShieldCheck,
                step: "3. Safety Evaluations",
                count: evalResults.length,
                desc: "Run 10 deterministic + 2 AI Judge metrics asynchronously per visit.",
              },
            ].map((g) => {
              const Icon = g.icon;
              const active = adminSubTab === g.id;
              return (
                <button
                  key={g.id}
                  type="button"
                  onClick={() => setAdminSubTab(g.id)}
                  className={cn(
                    "flex flex-col gap-1 rounded-xl border p-3.5 text-left transition-[border-color,background-color,box-shadow,transform] cursor-pointer",
                    active
                      ? "border-[var(--primary)] bg-[var(--primary-soft)] shadow-xs"
                      : "border-[var(--border)] bg-[var(--surface-subtle)] hover:border-[var(--primary-border)] hover:-translate-y-0.5"
                  )}
                >
                  <span className="flex w-full items-center justify-between gap-2 text-sm font-bold text-[var(--text)]">
                    <span className="flex items-center gap-1.5">
                      <Icon className={cn("h-4 w-4", active ? "text-[var(--primary)]" : "text-[var(--muted)]")} />
                      {g.step}
                    </span>
                    <Badge variant={active ? "secondary" : "outline"} className="tabular-nums">
                      {g.count}
                    </Badge>
                  </span>
                  <span className="text-xs leading-relaxed text-[var(--muted)]">{g.desc}</span>
                </button>
              );
            })}
          </div>
        </CardContent>
      </Card>

      {/* 5-Card KPI Strip */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {[
          { label: "Total Sessions", value: totalLogs, sub: `${approvedLogs} approved · ${flaggedLogs} draft/failed` },
          { label: "Safety Pass Rate", value: passRate, sub: `${evalResults.length} evaluated visit(s)` },
          { label: "Registered Agents", value: agentsList.length, sub: `${hitlAgents} HITL-gated · ${agentsList.length - hitlAgents} auto` },
          { label: "Tools & MCP", value: toolsList.length, sub: `${openBreakers} open breaker(s) · ${adminOverview?.ehr_records_count ?? 0} EHR` },
          { label: "Rate Limit", value: `${adminOverview?.rate_limit_rpm ?? 2} rpm`, sub: "Per-doctor safety cap" },
        ].map((kpi) => (
          <Card key={kpi.label} className="p-4 transition-shadow hover:shadow-[var(--shadow-md)]">
            <div className="text-[0.7rem] font-bold uppercase tracking-wider text-[var(--muted)]">{kpi.label}</div>
            <div className="mt-1 text-2xl font-bold tabular-nums text-[var(--text)]">{kpi.value}</div>
            <div className="mt-0.5 text-xs text-[var(--muted)]">{kpi.sub}</div>
          </Card>
        ))}
      </div>

      {/* HARNESS TAB */}
      {adminSubTab === "harness" && adminOverview && (
        <>
          <Card>
            <CardHeader className="items-center">
              <div className="min-w-0 flex-1">
                <CardTitle>Model Routing &amp; Guardrails</CardTitle>
                <CardDescription>
                  STT: <code className="text-[var(--text)]">{(adminOverview.stt_chain || [])[0] || "—"}</code>
                  {(adminOverview.stt_chain || []).length > 1 ? ` (+${adminOverview.stt_chain.length - 1} fallbacks)` : ""}
                  {" · "}
                  LLM: <code className="text-[var(--text)]">{(adminOverview.llm_chain || [])[0] || "—"}</code>
                  {(adminOverview.llm_chain || []).length > 1 ? ` (+${adminOverview.llm_chain.length - 1} fallbacks)` : ""}
                  {" · "}
                  Max {adminOverview.harness_settings?.max_retries_per_provider ?? 1} retry · {adminOverview.harness_settings?.max_wall_time_sec ?? 25}s SLA
                </CardDescription>
              </div>
              <Button variant="ghost" size="sm" onClick={() => setShowRoutingDetails((v) => !v)}>
                {showRoutingDetails ? (
                  <>
                    Hide Details <ChevronUp className="h-3.5 w-3.5" />
                  </>
                ) : (
                  <>
                    Show Routing Details <ChevronDown className="h-3.5 w-3.5" />
                  </>
                )}
              </Button>
            </CardHeader>
            {showRoutingDetails && (
              <CardContent className="flex flex-col gap-2.5 border-t border-[var(--border)] pt-3">
                {[
                  { label: "STT Chain", items: adminOverview.stt_chain || [] },
                  { label: "LLM Chain", items: adminOverview.llm_chain || [] },
                  { label: "Repair Chain", items: adminOverview.repair_chain || [] },
                ].map((row) => (
                  <div key={row.label} className="flex flex-wrap items-center gap-2">
                    <span className="min-w-[108px] text-[0.72rem] font-bold uppercase tracking-wider text-[var(--muted)]">
                      {row.label}
                    </span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {row.items.map((name, idx) => (
                        <React.Fragment key={name}>
                          {idx > 0 && <span className="text-xs font-bold text-[var(--muted)]">→</span>}
                          <Badge variant={idx === 0 ? "success" : "default"}>
                            <code>{name}</code>
                          </Badge>
                        </React.Fragment>
                      ))}
                    </div>
                  </div>
                ))}
                <div className="flex flex-wrap items-center gap-2">
                  <span className="min-w-[108px] text-[0.72rem] font-bold uppercase tracking-wider text-[var(--muted)]">
                    Triage / Blocked
                  </span>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge>Triage: <code>{adminOverview.triage_model || "—"}</code></Badge>
                    {(adminOverview.blocked_primary_models || []).map((m) => (
                      <Badge key={m} variant="warning">Blocked: {m}</Badge>
                    ))}
                  </div>
                </div>
              </CardContent>
            )}
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle className="flex items-center gap-2">
                  <Cpu className="h-4 w-4 text-[var(--primary)]" />
                  Registered Agent Identities ({agentsList.length})
                </CardTitle>
                <CardDescription>
                  Click any agent card to inspect its output schema, allowed tools, budget, and HITL policy.
                </CardDescription>
              </div>
              <Badge variant="success">
                <CheckCircle2 className="h-3 w-3" />
                Least-Privilege Active
              </Badge>
            </CardHeader>
            <CardContent>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {agentsList.map((a) => {
                  const vis = AGENT_VISUALS[a.agent_id] || {
                    icon: Cpu,
                    cls: "bg-[var(--primary-soft)] text-[var(--primary)]",
                  };
                  const AgentIcon = vis.icon;
                  const memScopes = a.memory_scopes || [];
                  return (
                  <button
                    key={a.agent_id}
                    type="button"
                    onClick={() => setSelectedHarnessItem({ type: "agent", item: a })}
                    className="group flex flex-col justify-between rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] p-4 text-left transition-[border-color,box-shadow,transform] cursor-pointer hover:border-[var(--primary)] hover:shadow-[var(--shadow-md)] hover:-translate-y-0.5"
                  >
                    <div>
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="flex items-start gap-2.5">
                          <span className={cn("flex h-9 w-9 shrink-0 items-center justify-center rounded-xl", vis.cls)}>
                            <AgentIcon className="h-4.5 w-4.5" />
                          </span>
                          <div>
                            <code className="text-xs font-semibold text-[var(--primary)]">{a.agent_id}</code>
                            <div className="mt-0.5 text-sm font-bold text-[var(--text)]">{a.role}</div>
                          </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={a.enabled !== false ? "success" : "warning"}>
                            {a.enabled !== false ? "Enabled" : "Disabled"}
                          </Badge>
                          <Badge variant={a.requires_hitl ? "secondary" : "default"}>
                            {a.requires_hitl ? "HITL" : "Autonomous"}
                          </Badge>
                          {a.read_only && <Badge variant="outline">Read-Only</Badge>}
                        </div>
                      </div>
                      <p className="my-2 text-xs leading-relaxed text-[var(--muted)]">{a.description}</p>
                      <div className="mb-2 flex flex-wrap items-center gap-1.5">
                        <Database className="h-3 w-3 shrink-0 text-[var(--muted)]" />
                        {memScopes.length === 0 ? (
                          <span className="text-[11px] font-medium text-[var(--muted)]">Stateless</span>
                        ) : (
                          memScopes.map((scope) => (
                            <span
                              key={scope}
                              className="rounded-md border border-[var(--border)] bg-[var(--surface)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--muted)]"
                            >
                              {MEMORY_SCOPE_META[scope]?.label || scope}
                            </span>
                          ))
                        )}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-2.5 text-xs text-[var(--muted)]">
                      <div className="flex flex-wrap gap-3">
                        <span>Schema: <strong className="text-[var(--text)]">{a.output_schema}</strong></span>
                        <span>Calls: <strong className="tabular-nums text-[var(--text)]">{a.max_model_calls}</strong></span>
                        <span>Tools: <strong className="tabular-nums text-[var(--text)]">{(a.allowed_tools || []).length}</strong></span>
                        <span>Memory: <strong className="tabular-nums text-[var(--text)]">{memScopes.length}</strong></span>
                      </div>
                      <ChevronRight className="h-4 w-4 text-[var(--muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--primary)]" />
                    </div>
                  </button>
                  );
                })}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div>
                <CardTitle className="flex items-center gap-2">
                  <Wrench className="h-4 w-4 text-[var(--primary)]" />
                  Harness Tool &amp; MCP Registry ({filteredTools.length})
                </CardTitle>
                <CardDescription>
                  Click any tool row to inspect its full policy, parameter schema, timeout, and circuit breaker state.
                </CardDescription>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative w-52">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--muted)]" />
                  <Input
                    className="pl-8 text-xs"
                    value={toolSearch}
                    onChange={(e) => setToolSearch(e.target.value)}
                    placeholder="Filter tools or MCP…"
                  />
                </div>
                <div className="flex flex-wrap items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5">
                  {toolKinds.map((kind) => {
                    const active = toolKindFilter === kind;
                    const label = kind === "all" ? "All" : kindMeta(kind).label;
                    return (
                      <button
                        key={kind}
                        type="button"
                        onClick={() => setToolKindFilter(kind)}
                        className={cn(
                          "rounded-md px-2.5 py-1 text-xs font-semibold transition-colors cursor-pointer",
                          active
                            ? "bg-[var(--surface)] text-[var(--primary)] shadow-xs"
                            : "text-[var(--muted)] hover:text-[var(--text)]"
                        )}
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
              </div>
            </CardHeader>
            <CardContent className="overflow-x-auto p-0">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-y border-[var(--border)] bg-[var(--surface-subtle)] text-[0.72rem] font-bold uppercase tracking-wider text-[var(--muted)]">
                    <th className="px-5 py-2.5">Tool / MCP Name</th>
                    <th className="px-3 py-2.5">Kind</th>
                    <th className="px-3 py-2.5">Description</th>
                    <th className="px-3 py-2.5">Timeout</th>
                    <th className="px-3 py-2.5">Breaker</th>
                    <th className="w-8 px-3 py-2.5" aria-label="Inspect"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {filteredTools.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-5 py-8 text-center text-xs text-[var(--muted)]">
                        No tools match this filter.
                      </td>
                    </tr>
                  ) : (
                    filteredTools.map((t) => {
                      const km = kindMeta(t.source_kind);
                      const tv = TOOL_VISUALS[t.name] || TOOL_KIND_VISUALS[t.source_kind] || TOOL_KIND_VISUALS.native;
                      const ToolIcon = tv.icon;
                      return (
                        <tr
                          key={t.name}
                          onClick={() => setSelectedHarnessItem({ type: "tool", item: t })}
                          className="group cursor-pointer transition-colors hover:bg-[var(--surface-tint)]"
                        >
                          <td className="px-5 py-3">
                            <div className="flex items-center gap-2.5">
                              <span className={cn("flex h-7 w-7 shrink-0 items-center justify-center rounded-lg", tv.cls)}>
                                <ToolIcon className="h-3.5 w-3.5" />
                              </span>
                              <code className="text-[0.8rem] font-medium text-[var(--text)]">{t.name}</code>
                            </div>
                          </td>
                          <td className="px-3 py-3">
                            <Badge variant={km.variant}>{km.label}</Badge>
                          </td>
                          <td className="px-3 py-3 text-xs leading-relaxed text-[var(--muted)]">{t.description}</td>
                          <td className="px-3 py-3 font-mono text-xs tabular-nums text-[var(--text)]">{t.timeout_seconds}s</td>
                          <td className="px-3 py-3">
                            <span
                              className={cn(
                                "inline-flex items-center gap-1.5 text-xs font-semibold whitespace-nowrap",
                                t.circuit_breaker_open ? "text-[var(--danger)]" : "text-[var(--success)]"
                              )}
                            >
                              <span aria-hidden="true" className="text-[0.65rem]">
                                {t.circuit_breaker_open ? "▲" : "●"}
                              </span>
                              {t.circuit_breaker_open ? "Open" : "Closed"}
                            </span>
                          </td>
                          <td className="px-3 py-3 text-right">
                            <ChevronRight className="ml-auto h-4 w-4 text-[var(--muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--primary)]" />
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </>
      )}

      {/* LOGS TAB */}
      {adminSubTab === "logs" && (
        <Card>
          <CardHeader>
            <div>
              <CardTitle>All Session Logs (Succeeded, Failed &amp; Unapproved)</CardTitle>
              <CardDescription>Click any row to open the transcript and agent output below.</CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative w-52">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--muted)]" />
                <Input
                  className="pl-8 text-xs"
                  value={adminLogSearch}
                  onChange={(e) => setAdminLogSearch(e.target.value)}
                  placeholder="Search session, patient, error…"
                />
              </div>
              <div className="flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5">
                {[
                  { id: "all", label: "All" },
                  { id: "approved", label: "Approved" },
                  { id: "flagged", label: "Draft/Failed" },
                ].map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setAdminStatusFilter(f.id)}
                    className={cn(
                      "rounded-md px-2.5 py-1 text-xs font-semibold transition-colors cursor-pointer",
                      adminStatusFilter === f.id
                        ? "bg-[var(--surface)] text-[var(--primary)] shadow-xs"
                        : "text-[var(--muted)] hover:text-[var(--text)]"
                    )}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              <Badge>{filteredLogs.length} event(s)</Badge>
            </div>
          </CardHeader>
          <CardContent className="overflow-x-auto p-0">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-y border-[var(--border)] bg-[var(--surface-subtle)] text-[0.72rem] font-bold uppercase tracking-wider text-[var(--muted)]">
                  <th className="px-5 py-2.5">Session</th>
                  <th className="px-3 py-2.5">Patient</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Provider</th>
                  <th className="px-3 py-2.5">Error / Note</th>
                  <th className="px-5 py-2.5">Date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {filteredLogs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-5 py-8 text-center text-xs text-[var(--muted)]">
                      No matching session events.
                    </td>
                  </tr>
                ) : (
                  filteredLogs.map((l) => (
                    <tr
                      key={l.session_id}
                      onClick={() => openAdminSession(l.session_id)}
                      className="cursor-pointer transition-colors hover:bg-[var(--surface-tint)]"
                    >
                      <td className="px-5 py-3 font-mono text-xs font-semibold text-[var(--text)]">{l.session_id}</td>
                      <td className="px-3 py-3 text-xs text-[var(--text)]">{l.patient_id}</td>
                      <td className="px-3 py-3">
                        <Badge variant={l.status === "approved" ? "success" : "warning"}>
                          {l.status.toUpperCase()}
                        </Badge>
                      </td>
                      <td className="px-3 py-3 text-xs text-[var(--muted)]">{l.provider || "—"}</td>
                      <td className="px-3 py-3 text-xs text-[var(--muted)]">{l.error || "—"}</td>
                      <td className="px-5 py-3 font-mono text-xs tabular-nums text-[var(--muted)]">
                        {String(l.created_at || "").slice(0, 10)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      {/* EVALS TAB */}
      {adminSubTab === "evals" && (
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Session Evaluations (On-Demand / By Day)</CardTitle>
              <CardDescription>
                Runs 10 deterministic safety/ops metrics + 2 background AI judges asynchronously.
                {evalJob && (
                  <span>
                    {" "}· Latest job <strong>{evalJob.job_id}</strong>: <strong>{evalJob.status}</strong>
                    {evalJob.total_sessions > 0 ? ` (${evalJob.processed_sessions}/${evalJob.total_sessions})` : ""}
                  </span>
                )}
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="date"
                className="rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-xs text-[var(--text)]"
                value={evalDay}
                onChange={(e) => {
                  const v = e.target.value;
                  setEvalDay(v);
                  runAdminEvals(v);
                }}
              />
              <Button size="sm" onClick={() => triggerFullAsyncEval(evalDay)}>
                {evalJob && (evalJob.status === "queued" || evalJob.status === "running")
                  ? `Running (${evalJob.processed_sessions || 0}/${evalJob.total_sessions || 0})...`
                  : "Run Full Async Eval"}
              </Button>
              {evalDay && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setEvalDay("");
                    runAdminEvals("");
                  }}
                >
                  Clear Day
                </Button>
              )}
            </div>
          </CardHeader>
          <CardContent className="overflow-x-auto p-0">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-y border-[var(--border)] bg-[var(--surface-subtle)] text-[0.72rem] font-bold uppercase tracking-wider text-[var(--muted)]">
                  <th className="px-5 py-2.5">Session</th>
                  <th className="px-3 py-2.5">Patient</th>
                  <th className="px-3 py-2.5">Date</th>
                  <th className="px-3 py-2.5">Safety</th>
                  <th className="px-3 py-2.5">Issues</th>
                  <th className="px-3 py-2.5">Compliance</th>
                  <th className="px-3 py-2.5">Speed</th>
                  <th className="px-3 py-2.5">Edits</th>
                  <th className="px-3 py-2.5">Cost</th>
                  <th className="px-5 py-2.5">AI Review</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {evalResults.length === 0 ? (
                  <tr>
                    <td colSpan={10} className="px-5 py-8 text-center text-xs text-[var(--muted)]">
                      No approved sessions found for this filter.
                    </td>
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
                        onClick={() =>
                          setExpandedEvalSession(expandedEvalSession === r.session_id ? null : r.session_id)
                        }
                        className={cn(
                          "cursor-pointer transition-colors hover:bg-[var(--surface-tint)]",
                          expandedEvalSession === r.session_id && "bg-[var(--primary-soft)]"
                        )}
                      >
                        <td className="px-5 py-3 font-mono text-xs font-semibold text-[var(--text)]">{r.session_id}</td>
                        <td className="px-3 py-3 text-xs text-[var(--text)]">{r.patient_id}</td>
                        <td className="px-3 py-3 font-mono text-xs tabular-nums text-[var(--muted)]">{r.created_at.slice(0, 10)}</td>
                        <td className="px-3 py-3">
                          <Badge variant={clinicalPassed ? "success" : "warning"}>
                            {clinicalPassed ? "PASS" : "FAIL"}
                          </Badge>
                        </td>
                        <td className="px-3 py-3 text-xs tabular-nums">{safetyIssues === 0 ? "0 issues" : `${safetyIssues} flagged`}</td>
                        <td className="px-3 py-3 text-xs tabular-nums">{rxCompliance}%</td>
                        <td className="px-3 py-3 font-mono text-xs tabular-nums">{speedMs > 0 ? `${(speedMs / 1000).toFixed(1)}s` : "—"}</td>
                        <td className="px-3 py-3 text-xs tabular-nums">{r.metrics.edit_burden?.value ?? 0}</td>
                        <td className="px-3 py-3 font-mono text-xs tabular-nums">₹{Number(r.metrics.cost_per_visit_inr?.value || 0).toFixed(2)}</td>
                        <td className="px-5 py-3">
                          {r.judges_run ? (
                            <Badge
                              variant={
                                r.metrics.clinical_ambiguity_score?.passed && r.metrics.omission_check?.passed
                                  ? "success"
                                  : "warning"
                              }
                            >
                              {r.metrics.omission_check?.value
                                ? `${r.metrics.omission_check.value} missed`
                                : "Verified"}
                            </Badge>
                          ) : (
                            <span className="text-xs text-[var(--muted)]">Pending</span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      {/* HARNESS INSPECTOR DRAWER */}
      {selectedHarnessItem && (
        <div
          className="eval-drawer-backdrop"
          onClick={() => setSelectedHarnessItem(null)}
        >
          <aside className="eval-drawer" onClick={(e) => e.stopPropagation()}>
            <div className="eval-drawer-head">
              <div>
                <Badge variant="secondary" className="mb-1.5">
                  {selectedHarnessItem.type === "agent" ? "Agent Identity Spec" : "Tool / MCP Spec"}
                </Badge>
                <h3 className="m-0 text-base font-bold">
                  <code>
                    {selectedHarnessItem.type === "agent"
                      ? selectedHarnessItem.item.agent_id
                      : selectedHarnessItem.item.name}
                  </code>
                </h3>
                <div className="mt-0.5 text-xs text-[var(--muted)]">
                  {selectedHarnessItem.type === "agent"
                    ? `${selectedHarnessItem.item.role} · v${selectedHarnessItem.item.version || "1.0"}`
                    : `${kindMeta(selectedHarnessItem.item.source_kind).label} Tool`}
                </div>
              </div>
              <Button variant="ghost" size="icon" aria-label="Close inspector" onClick={() => setSelectedHarnessItem(null)}>
                <X className="h-4 w-4" />
              </Button>
            </div>

            <div className="eval-drawer-list">
              <div className="eval-drawer-item">
                <strong className="text-xs uppercase tracking-wider text-[var(--muted)]">Purpose</strong>
                <p className="mt-1 mb-0 text-xs leading-relaxed text-[var(--text)]">
                  {selectedHarnessItem.item.description}
                </p>
              </div>

              {selectedHarnessItem.type === "agent" ? (
                <>
                  <div className="eval-drawer-item">
                    <div className="eval-drawer-row">
                      <strong className="text-xs">Output Schema</strong>
                      <code className="text-xs">{selectedHarnessItem.item.output_schema}</code>
                    </div>
                  </div>
                  <div className="eval-drawer-item">
                    <div className="eval-drawer-row">
                      <strong className="text-xs">Model Chain</strong>
                      <code className="text-xs">{selectedHarnessItem.item.model_chain}</code>
                    </div>
                  </div>
                  <div className="eval-drawer-item">
                    <div className="eval-drawer-row">
                      <strong className="text-xs">Budget Limits</strong>
                      <span className="font-mono text-xs tabular-nums">
                        {selectedHarnessItem.item.max_model_calls} call(s) · {selectedHarnessItem.item.max_wall_time_sec}s wall
                      </span>
                    </div>
                  </div>
                  <div className="eval-drawer-item">
                    <div className="eval-drawer-row">
                      <strong className="text-xs">Governance</strong>
                      <div className="flex items-center gap-1.5">
                        <Badge variant={selectedHarnessItem.item.requires_hitl ? "success" : "default"}>
                          {selectedHarnessItem.item.requires_hitl ? "HITL Required" : "Autonomous"}
                        </Badge>
                        <Badge variant="outline">
                          {selectedHarnessItem.item.read_only ? "Read-Only" : "Read-Write"}
                        </Badge>
                      </div>
                    </div>
                  </div>
                  <div className="eval-drawer-item">
                    <div className="eval-drawer-row">
                      <strong className="flex items-center gap-1.5 text-xs">
                        <Lock className="h-3.5 w-3.5 text-[var(--warn-border)]" />
                        Admin Runtime Control
                      </strong>
                      <Badge variant="warning">Read-Only Lock (v1)</Badge>
                    </div>
                    <p className="mt-1.5 mb-2 text-xs text-[var(--muted)]">
                      Registry mutations via API are blocked in v1. Clicking below displays the lock warning.
                    </p>
                    <div className="flex items-center justify-between gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          updateAdminAgent(selectedHarnessItem.item.agent_id, {
                            enabled: selectedHarnessItem.item.enabled === false,
                          })
                        }
                      >
                        {selectedHarnessItem.item.enabled !== false ? "Disable Agent (Locked)" : "Enable Agent (Locked)"}
                      </Button>
                      <Input
                        type="number"
                        min={1}
                        max={10}
                        className="w-20 font-mono text-xs"
                        value={selectedHarnessItem.item.max_model_calls ?? 1}
                        onChange={(e) =>
                          updateAdminAgent(selectedHarnessItem.item.agent_id, {
                            max_model_calls: Number(e.target.value || 1),
                          })
                        }
                      />
                    </div>
                    {registryLockMsg && (
                      <div
                        role="status"
                        aria-live="polite"
                        className="mt-2 flex items-start gap-1.5 rounded-lg border border-[var(--warn-border)]/40 bg-[var(--warn-bg)] p-2 text-xs text-[var(--text)]"
                      >
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--warn-border)]" />
                        <span>{registryLockMsg}</span>
                      </div>
                    )}
                  </div>
                  <div className="eval-drawer-item">
                    <strong className="flex items-center gap-1.5 text-xs">
                      <Database className="h-3.5 w-3.5 text-[var(--primary)]" />
                      Assigned Memory Scopes ({(selectedHarnessItem.item.memory_scopes || []).length})
                    </strong>
                    {(selectedHarnessItem.item.memory_scopes || []).length === 0 ? (
                      <p className="mt-1 mb-0 text-xs text-[var(--muted)]">
                        Stateless — receives zero cross-turn or historical memory.
                      </p>
                    ) : (
                      <div className="mt-2 flex flex-col gap-1.5">
                        {selectedHarnessItem.item.memory_scopes.map((scope) => (
                          <div key={scope} className="rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-2">
                            <div className="flex items-center gap-1.5">
                              <Badge variant="secondary">{MEMORY_SCOPE_META[scope]?.label || scope}</Badge>
                              <code className="text-[10px] text-[var(--muted)]">{scope}</code>
                            </div>
                            {MEMORY_SCOPE_META[scope]?.desc && (
                              <p className="mt-1 mb-0 text-[11px] text-[var(--muted)]">{MEMORY_SCOPE_META[scope].desc}</p>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="eval-drawer-item">
                    <strong className="text-xs">Allowed Tools ({(selectedHarnessItem.item.allowed_tools || []).length})</strong>
                    {(selectedHarnessItem.item.allowed_tools || []).length === 0 ? (
                      <p className="mt-1 mb-0 text-xs text-[var(--muted)]">
                        None (<code>tools=[]</code> — pure structured extraction/repair).
                      </p>
                    ) : (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {selectedHarnessItem.item.allowed_tools.map((toolName) => (
                          <Badge key={toolName} variant="success">
                            <code>{toolName}</code>
                          </Badge>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <>
                  <div className="eval-drawer-item">
                    <div className="eval-drawer-row">
                      <strong className="text-xs">Source Kind</strong>
                      <Badge variant={kindMeta(selectedHarnessItem.item.source_kind).variant}>
                        {kindMeta(selectedHarnessItem.item.source_kind).label}
                      </Badge>
                    </div>
                  </div>
                  <div className="eval-drawer-item">
                    <div className="eval-drawer-row">
                      <strong className="text-xs">Timeout Budget</strong>
                      <span className="font-mono text-xs tabular-nums">{selectedHarnessItem.item.timeout_seconds}s</span>
                    </div>
                  </div>
                  <div className="eval-drawer-item">
                    <div className="eval-drawer-row">
                      <strong className="text-xs">Circuit Breaker</strong>
                      <span
                        className={cn(
                          "inline-flex items-center gap-1.5 text-xs font-semibold",
                          selectedHarnessItem.item.circuit_breaker_open ? "text-[var(--danger)]" : "text-[var(--success)]"
                        )}
                      >
                        <span aria-hidden="true" className="text-[0.65rem]">
                          {selectedHarnessItem.item.circuit_breaker_open ? "▲" : "●"}
                        </span>
                        {selectedHarnessItem.item.circuit_breaker_open ? "Open" : "Closed"}
                      </span>
                    </div>
                  </div>
                  <div className="eval-drawer-item">
                    <strong className="text-xs">Input Parameter Schema</strong>
                    {(() => {
                      const schema = selectedHarnessItem.item.input_schema || {};
                      const props = schema.properties || {};
                      const required = new Set(schema.required || []);
                      const entries = Object.entries(props);
                      if (entries.length === 0) {
                        return <p className="mt-1 mb-0 text-xs text-[var(--muted)]">No parameters required (empty input).</p>;
                      }
                      return (
                        <div className="mt-2 flex flex-col gap-2">
                          {entries.map(([pName, pMeta]) => (
                            <div key={pName} className="rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-2.5 text-xs">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <code className="font-semibold text-[var(--text)]">{pName}</code>
                                <Badge variant="outline">{pMeta.type || "any"}</Badge>
                                {required.has(pName) && <Badge variant="warning">required</Badge>}
                              </div>
                              {pMeta.description && (
                                <div className="mt-1 text-[var(--muted)]">{pMeta.description}</div>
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

      {/* 12-METRIC EVAL DRAWER */}
      {expandedEvalSession && (() => {
        const activeEval = evalResults.find((x) => x.session_id === expandedEvalSession);
        if (!activeEval) return null;
        return (
          <div className="eval-drawer-backdrop" onClick={() => setExpandedEvalSession(null)}>
            <aside className="eval-drawer" onClick={(e) => e.stopPropagation()}>
              <div className="eval-drawer-head">
                <div>
                  <h3 className="m-0 font-mono text-base font-bold">{activeEval.session_id}</h3>
                  <div className="mt-0.5 text-xs text-[var(--muted)]">
                    {activeEval.patient_id} · {activeEval.created_at.slice(0, 10)}
                  </div>
                </div>
                <Button variant="ghost" size="icon" aria-label="Close eval details" onClick={() => setExpandedEvalSession(null)}>
                  <X className="h-4 w-4" />
                </Button>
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
                          <strong className="text-xs">{label}</strong>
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
                        <Badge variant={mVal.passed ? "success" : "warning"}>
                          {fallback.format(mVal.value)}
                        </Badge>
                      </div>
                      {isOpen && meaning && <div className="metric-meaning-box">{meaning}</div>}
                      {mVal.detail && mVal.detail !== "not_recorded" && (
                        <p className="mt-1.5 mb-0 text-xs text-[var(--muted)]">{mVal.detail}</p>
                      )}
                    </div>
                  );
                })}
              </div>
            </aside>
          </div>
        );
      })()}

      {/* SESSION DETAIL CARD */}
      {selectedSessionDetail && (
        <Card>
          <CardHeader>
            <CardTitle>Agent Session View — <code className="text-sm">{selectedSessionDetail.session_id}</code></CardTitle>
            <Button variant="ghost" size="sm" onClick={() => setSelectedSessionDetail(null)}>
              Close
            </Button>
          </CardHeader>
          <CardContent>
            {selectedSessionDetail.log && (
              <div className="mb-3 rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-2.5 text-xs">
                <strong>Status:</strong> {String(selectedSessionDetail.log.status || "").toUpperCase()} |{" "}
                <strong>Provider:</strong> {selectedSessionDetail.log.provider || "—"} |{" "}
                <strong>Error:</strong> {selectedSessionDetail.log.error || "None"}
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
              <p className="text-xs text-[var(--muted)]">No draft saved for this session (failed).</p>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
