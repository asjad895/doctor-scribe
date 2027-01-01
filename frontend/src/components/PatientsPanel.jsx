import React from "react";
import { Calendar, MessageSquare, Pill, Plus, Send, Sparkles, Trash2, Users } from "lucide-react";
import RichAgentContent from "../RichAgentContent";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui/card";
import { Input } from "./ui/input";
import { cn } from "../lib/utils";

const STARTER_PROMPTS = [
  "Any drug allergies?",
  "Summarize last visit & Rx",
  "Any pending follow-ups or red flags?",
];

export default function PatientsPanel({
  patients,
  selectedPatient,
  selectPatient,
  visits,
  askMessages,
  askLoading,
  askInput,
  setAskInput,
  askPatientHistory,
  clearPatientAsk,
  onStartConsultForPatient,
  askScrollRef,
}) {
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[290px_minmax(0,1fr)] no-print">
      {/* Patient List */}
      <Card className="h-fit">
        <CardHeader>
          <div>
            <CardTitle className="flex items-center gap-2">
              <Users className="h-4 w-4 text-[var(--primary)]" />
              Patients
            </CardTitle>
            <CardDescription>{patients.length} patient record(s)</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          {patients.length === 0 ? (
            <p className="rounded-lg border border-dashed border-[var(--border)] bg-[var(--surface-subtle)] p-4 text-center text-xs text-[var(--muted)]">
              No approved visits saved yet.
            </p>
          ) : (
            patients.map((p) => {
              const active = selectedPatient === p.patient_id;
              return (
                <button
                  key={p.patient_id}
                  type="button"
                  onClick={() => selectPatient(p.patient_id)}
                  className={cn(
                    "flex w-full flex-col gap-0.5 rounded-xl border p-3 text-left transition-[border-color,background-color] cursor-pointer",
                    active
                      ? "border-[var(--primary)] bg-[var(--primary-soft)]"
                      : "border-[var(--border)] bg-[var(--surface-subtle)] hover:border-[var(--primary-border)]"
                  )}
                >
                  <strong className="truncate font-mono text-xs text-[var(--text)]">{p.patient_id}</strong>
                  <span className="text-[0.74rem] text-[var(--muted)] tabular-nums">
                    {p.visit_count} visit(s) · Last: {p.last_visit.slice(0, 10)}
                  </span>
                </button>
              );
            })
          )}
        </CardContent>
      </Card>

      {/* Selected Patient History & Q&A */}
      <div className="flex min-w-0 flex-col gap-4">
        <Card>
          <CardHeader>
            <div className="min-w-0">
              <CardTitle className="truncate">
                {selectedPatient ? (
                  <>
                    Patient: <code className="text-base text-[var(--primary)]">{selectedPatient}</code>
                  </>
                ) : (
                  "Select a patient to view approved visits"
                )}
              </CardTitle>
              {selectedPatient && (
                <CardDescription>
                  {visits.length} approved visit(s) on file · Read-only longitudinal view
                </CardDescription>
              )}
            </div>
            {selectedPatient && (
              <div className="flex flex-wrap items-center gap-2">
                {askMessages.length > 0 && (
                  <Button variant="ghost" size="sm" disabled={askLoading} onClick={clearPatientAsk}>
                    <Trash2 className="h-3.5 w-3.5" />
                    Clear Chat
                  </Button>
                )}
                {onStartConsultForPatient && (
                  <Button size="sm" onClick={() => onStartConsultForPatient(selectedPatient)}>
                    <Plus className="h-3.5 w-3.5" />
                    New Consult
                  </Button>
                )}
              </div>
            )}
          </CardHeader>

          {selectedPatient && (
            <CardContent className="flex flex-col gap-3">
              <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] p-3.5">
                <div className="mb-2.5 flex items-center gap-2 text-sm font-bold text-[var(--text)]">
                  <MessageSquare className="h-4 w-4 text-[var(--primary)]" />
                  Ask About This Patient
                </div>

                <div ref={askScrollRef} className="transcript-list" style={{ maxHeight: 340 }}>
                  {askMessages.length === 0 && !askLoading ? (
                    <div className="qa-empty-state">
                      <p className="text-xs text-[var(--muted)]">
                        Ask anything grounded in this patient&apos;s approved visit history:
                      </p>
                      <div className="mt-2 flex flex-wrap justify-center gap-2">
                        {STARTER_PROMPTS.map((prompt) => (
                          <button
                            key={prompt}
                            type="button"
                            onClick={() => askPatientHistory(prompt)}
                            className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs font-semibold text-[var(--text)] transition-[border-color,background-color,color] cursor-pointer hover:border-[var(--primary)] hover:bg-[var(--primary-soft)] hover:text-[var(--primary)]"
                          >
                            <Sparkles className="h-3 w-3 text-[var(--primary)]" />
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
                    <div className="turn role-patient" role="status" aria-live="polite">
                      <div className="turn-label">ASSISTANT</div>
                      <div className="qa-thinking-row">
                        <span className="spinner-dot" />
                        <span className="text-xs text-[var(--muted)]">Reviewing patient visits…</span>
                      </div>
                    </div>
                  )}
                </div>

                <div className="mt-3 flex items-center gap-2">
                  <Input
                    className="flex-1"
                    value={askInput}
                    onChange={(e) => setAskInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !askLoading && askInput.trim()) askPatientHistory();
                    }}
                    placeholder="Ask: What happened 1 month ago? Any allergy history?"
                  />
                  <Button
                    size="sm"
                    disabled={askLoading || !askInput.trim()}
                    onClick={() => askPatientHistory()}
                  >
                    <Send className="h-3.5 w-3.5" />
                    {askLoading ? "Thinking…" : "Ask"}
                  </Button>
                </div>
              </div>
            </CardContent>
          )}
        </Card>

        {visits.map((v) => (
          <Card key={v.session_id} className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-mono text-xs font-bold text-[var(--text)] tabular-nums">
                <Calendar className="h-3.5 w-3.5 text-[var(--primary)]" />
                {v.created_at.slice(0, 10)}
              </span>
              <Badge variant="success">Approved</Badge>
            </div>
            <div className="mt-2 text-xs text-[var(--muted)]">
              <strong className="text-[var(--text)]">Diagnosis:</strong>{" "}
              {(v.draft.provisional_diagnosis || []).join(", ") || "—"}
            </div>
            <div className="mt-1.5 flex items-start gap-1.5 text-xs text-[var(--text)]">
              <Pill className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--primary)]" />
              <span>
                {(v.draft.rx_items || []).map((r) => `${r.drug_name} (${r.frequency || ""})`).join(", ") || "None"}
              </span>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
