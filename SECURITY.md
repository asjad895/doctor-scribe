# Security Policy

Doctor Scribe is a clinical documentation assistant. Protecting credentials, privacy, and human-in-the-loop safety gates is critical.

## Supported Versions
Only the latest commit on `main` is actively maintained and receives security fixes.

## Reporting a Vulnerability
Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report vulnerabilities privately via GitHub's **Security Advisories** (`Security` tab → `Report a vulnerability`). Include:
- Affected file/endpoint or workflow
- Minimal reproduction steps (with **synthetic data only** — never real patient data or real keys)
- Expected vs. actual behavior

## Security & Privacy Rules
- Never commit `.env` files, API keys, or raw patient audio/transcripts.
- Raw audio is cleared after transcription and never stored in cross-session memory.
- All exports and EHR saves require `doctor_approved == true` (enforced by `PolicyEngine`).
- Configure `DOCTOR_SCRIBE_API_KEY` and strict CORS origins before any production deployment.
