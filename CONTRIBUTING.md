# Contributing to Doctor Scribe

Thanks for helping improve Doctor Scribe! Before submitting a change, please review the project boundaries in [AGENTS.md](AGENTS.md).

## Local Setup

### Backend
```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/python -m pytest -q
```

### Frontend
```bash
cd frontend
npm ci
npm run build
```

## Architecture Boundaries
- `backend/providers/` and `backend/tools/` **must never import** `backend.harness.*`.
- Keep the deterministic safety gate (`EvidenceLedger`) **always on** regardless of LLM fallback.
- Never commit `.env` files, real API keys, or real patient data (use synthetic data only).
- Follow the 3-layer failure ratchet for bug fixes: rule/doc note, deterministic validator/guard, and unit test.

## Pull Request Checklist
- [ ] Changes stay minimal and focused on the issue.
- [ ] Backend tests pass: `.venv/bin/python -m pytest -q`
- [ ] Frontend builds cleanly: `cd frontend && npm run build`
- [ ] No real secrets, tokens, or PHI included.
