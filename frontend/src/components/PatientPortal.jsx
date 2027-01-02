import React, { useEffect, useState } from "react";
import { AlertTriangle, CalendarClock, CheckCircle2, MessageCircle, Moon, Pill, Sun, Sunrise } from "lucide-react";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui/card";

const LANG_OPTIONS = [
  { id: "hinglish", label: "Hinglish" },
  { id: "en", label: "English" },
  { id: "hi", label: "हिंदी" },
];

function renderInlineBold(text) {
  const parts = String(text || "").split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? (
      <strong key={i} className="font-semibold text-[var(--text)]">
        {part.slice(2, -2)}
      </strong>
    ) : (
      <React.Fragment key={i}>{part}</React.Fragment>
    )
  );
}

function FormattedAnswer({ text }) {
  const raw = String(text || "")
    // Normalize inline bullet lists like "here: * **Med:**" onto separate lines
    .replace(/\s+\*\s+(?=\*\*|[A-Z])/g, "\n* ");
  const lines = raw.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const blocks = [];
  let listItems = [];

  const flushList = () => {
    if (listItems.length) {
      blocks.push({ type: "ul", items: listItems });
      listItems = [];
    }
  };

  for (const line of lines) {
    if (/^([*\-•]|\d+[.)])\s+/.test(line)) {
      listItems.push(line.replace(/^([*\-•]|\d+[.)])\s+/, ""));
    } else {
      flushList();
      blocks.push({ type: "p", text: line });
    }
  }
  flushList();

  return (
    <div className="space-y-1.5 leading-relaxed">
      {blocks.map((block, idx) =>
        block.type === "ul" ? (
          <ul key={idx} className="my-1 list-disc space-y-1 pl-4">
            {block.items.map((item, j) => (
              <li key={j}>{renderInlineBold(item)}</li>
            ))}
          </ul>
        ) : (
          <p key={idx} className="m-0">
            {renderInlineBold(block.text)}
          </p>
        )
      )}
    </div>
  );
}

export default function PatientPortal({ token, apiBase }) {
  const [lang, setLang] = useState("hinglish");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [asking, setAsking] = useState(false);

  async function handleAsk(e) {
    e.preventDefault();
    const q = question.trim();
    if (!q || asking) return;
    const historyPayload = messages
      .slice(-6)
      .map((m) => ({ role: m.role, text: String(m.text || "") }));
    setQuestion("");
    setMessages((prev) => [...prev, { role: "user", text: q }]);
    setAsking(true);
    try {
      const res = await fetch(`${apiBase}/patient-portal/${encodeURIComponent(token)}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, lang, history: historyPayload }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setMessages((prev) => [
          ...prev,
          { role: "assistant", text: body.detail || "Could not answer right now.", escalated: false },
        ]);
      } else {
        setMessages((prev) => [
          ...prev,
          { role: "assistant", text: body.answer, escalated: Boolean(body.escalated) },
        ]);
      }
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: "Connection error — please contact your clinic.", escalated: false },
      ]);
    } finally {
      setAsking(false);
    }
  }

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const res = await fetch(`${apiBase}/patient-portal/${encodeURIComponent(token)}?lang=${encodeURIComponent(lang)}`);
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.detail || "This link is invalid or has expired.");
        }
        const json = await res.json();
        if (active) setData(json);
      } catch (err) {
        if (active) setError(err.message || "Could not load your visit summary.");
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => { active = false; };
  }, [token, apiBase, lang]);

  if (loading) {
    return (
      <div className="mx-auto flex min-h-screen max-w-xl items-center justify-center p-6 text-sm text-[var(--muted)]">
        Loading your visit summary…
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="mx-auto flex min-h-screen max-w-xl items-center justify-center p-6">
        <Card className="w-full">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-[var(--danger)]">
              <AlertTriangle className="h-5 w-5" />
              Link Unavailable
            </CardTitle>
            <CardDescription>{error || "Please ask your clinic for a fresh visit link."}</CardDescription>
          </CardHeader>
        </Card>
      </div>
    );
  }

  const clinic = data.clinic || {};
  const summary = data.patient_summary || {};
  const medicines = summary.medicines || [];
  const priorVisits = data.prior_visits || [];

  return (
    <div className="mx-auto flex min-h-screen max-w-xl flex-col gap-4 bg-[var(--bg)] p-4 pb-10">
      {/* Clinic Letterhead & Language Switch */}
      <Card>
        <CardHeader className="items-start gap-3">
          <div>
            <div className="text-base font-bold text-[var(--primary)]">{clinic.doctor_name || "Doctor Scribe Clinic"}</div>
            <div className="text-xs text-[var(--muted)]">
              {[clinic.qualifications, clinic.reg_no].filter(Boolean).join(" · ")}
            </div>
            {clinic.clinic && <div className="mt-0.5 text-xs text-[var(--muted)]">{clinic.clinic}</div>}
          </div>
          <Badge variant="success">
            <CheckCircle2 className="h-3 w-3" />
            Verified Visit
          </Badge>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center justify-between gap-2 pt-0">
          <span className="text-xs text-[var(--muted)]">{summary.greeting}</span>
          <div className="flex gap-1">
            {LANG_OPTIONS.map((opt) => (
              <Button
                key={opt.id}
                size="sm"
                variant={lang === opt.id ? "default" : "secondary"}
                onClick={() => setLang(opt.id)}
              >
                {opt.label}
              </Button>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Visual Medicines Schedule */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Pill className="h-4 w-4 text-[var(--primary)]" />
            Your Medicines
          </CardTitle>
          <CardDescription>Simple daily schedule approved by your doctor.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-2.5">
          {medicines.length === 0 ? (
            <p className="m-0 text-xs text-[var(--muted)]">No medicines were prescribed for this visit.</p>
          ) : (
            medicines.map((med, idx) => {
              const s = med.schedule || {};
              return (
                <div
                  key={`${med.drug_name}-${idx}`}
                  className="rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-sm font-bold text-[var(--text)]">
                        {med.drug_name || med.generic_name}
                        {med.strength ? ` · ${med.strength}` : ""}
                      </div>
                      {med.generic_name && (
                        <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--primary)]">
                          {med.generic_name}
                        </div>
                      )}
                    </div>
                    {med.duration && <Badge>{med.duration}</Badge>}
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                    <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--surface)] px-2.5 py-0.5 font-medium">
                      {s.morning && <Sunrise className="h-3 w-3 text-amber-500" />}
                      {s.afternoon && <Sun className="h-3 w-3 text-orange-500" />}
                      {s.night && <Moon className="h-3 w-3 text-indigo-400" />}
                      {med.schedule_label}
                    </span>
                    <Badge variant="outline">{med.timing_label}</Badge>
                    {med.total_quantity && (
                      <span className="font-mono text-[11px] tabular-nums text-[var(--muted)]">
                        Qty: {med.total_quantity}
                      </span>
                    )}
                  </div>
                  {med.notes && <p className="mt-1.5 mb-0 text-xs text-[var(--muted)]">{med.notes}</p>}
                </div>
              );
            })
          )}
        </CardContent>
      </Card>

      {/* Care Advice & Follow-up */}
      {((summary.advice || []).length > 0 || summary.follow_up) && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <CalendarClock className="h-4 w-4 text-[var(--primary)]" />
              Care Advice &amp; Next Visit
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-1.5 text-sm">
            {(summary.advice || []).length > 0 && (
              <ul className="m-0 list-disc space-y-1 pl-5 text-xs text-[var(--text)]">
                {summary.advice.map((tip, i) => <li key={i}>{tip}</li>)}
              </ul>
            )}
            {summary.follow_up && (
              <div className="mt-2 rounded-lg border border-[var(--primary-border)] bg-[var(--primary-soft)] px-3 py-2 text-xs font-semibold text-[var(--primary)]">
                Next Follow-up: {summary.follow_up}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Red Flags */}
      {(summary.red_flags || []).length > 0 && (
        <Card className="border-red-300 bg-red-50/70 dark:border-red-900 dark:bg-red-950/30">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm text-red-700 dark:text-red-300">
              <AlertTriangle className="h-4 w-4" />
              Return Urgently If You Notice
            </CardTitle>
          </CardHeader>
          <CardContent className="pt-0 text-xs text-red-800 dark:text-red-200">
            <ul className="m-0 list-disc space-y-1 pl-5">
              {summary.red_flags.map((rf, i) => <li key={i}>{rf}</li>)}
            </ul>
          </CardContent>
        </Card>
      )}

      {/* Prior Approved Visits Timeline */}
      {priorVisits.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Past Approved Visits ({priorVisits.length})</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 pt-0">
            {priorVisits.map((v) => (
              <div key={v.session_id} className="flex items-center justify-between rounded-lg border border-[var(--border)] px-3 py-2 text-xs">
                <div>
                  <div className="font-semibold text-[var(--text)]">
                    {(v.provisional_diagnosis || []).join(", ") || "OPD Consultation"}
                  </div>
                  <div className="font-mono text-[11px] tabular-nums text-[var(--muted)]">{String(v.created_at || "").slice(0, 10)}</div>
                </div>
                <Badge>{(v.rx_items || []).length} med(s)</Badge>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Read-Only Follow-Up Chat (controlled by Doctor Settings) */}
      <Card>
        {!data.chat_enabled ? (
          <CardContent className="flex items-center gap-3 p-4 text-xs text-[var(--muted)]">
            <MessageCircle className="h-4 w-4 shrink-0 text-[var(--primary)]" />
            <span>
              Patient Q&amp;A chat is disabled for this clinic. Please contact your doctor for medication changes.
            </span>
          </CardContent>
        ) : (
          <>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <MessageCircle className="h-4 w-4 text-[var(--primary)]" />
                Ask About My Visit
              </CardTitle>
              <CardDescription>
                Explains only this approved prescription. Never diagnoses or changes doses.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-2.5 pt-0">
              {messages.length > 0 && (
                <div className="flex max-h-60 flex-col gap-2 overflow-y-auto rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-2.5">
                  {messages.map((m, idx) => (
                    <div
                      key={idx}
                      className={
                        m.role === "user"
                          ? "ml-auto max-w-[85%] rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs text-white"
                          : m.escalated
                            ? "mr-auto max-w-[90%] rounded-lg border border-red-300 bg-red-50 px-3 py-1.5 text-xs font-medium text-red-800 dark:border-red-900 dark:bg-red-950/50 dark:text-red-200"
                            : "mr-auto max-w-[90%] rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs text-[var(--text)]"
                      }
                    >
                      {m.role === "assistant" ? <FormattedAnswer text={m.text} /> : m.text}
                    </div>
                  ))}
                </div>
              )}
              <form className="flex gap-2" onSubmit={handleAsk}>
                <input
                  type="text"
                  className="flex-1 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs text-[var(--text)] outline-none focus:border-[var(--primary)]"
                  placeholder="e.g. When should I take Metformin?"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                />
                <Button type="submit" size="sm" disabled={asking || !question.trim()}>
                  {asking ? "…" : "Ask"}
                </Button>
              </form>
            </CardContent>
          </>
        )}
      </Card>
    </div>
  );
}
