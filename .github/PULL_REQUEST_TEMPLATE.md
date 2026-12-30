## Summary
Briefly describe what changed and why.

## Changes
- 

## Verification
- [ ] Backend tests pass: `.venv/bin/python -m pytest -q` (if backend changed)
- [ ] Frontend build passes: `cd frontend && npm run build` (if frontend changed)

## Safety & Architecture Checklist
- [ ] `backend/providers/` and `backend/tools/` do not import `backend.harness.*`
- [ ] Deterministic safety gate (`EvidenceLedger`) and HITL approval gate remain enforced
- [ ] No secrets, `.env` values, or real patient data (PHI) included
