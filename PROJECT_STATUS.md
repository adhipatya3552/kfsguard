# KFSGuard - v0.3.2 FINAL ACCEPTANCE: DEMO-READY FOR THE VERIFIED TEXT-PDF WORKFLOW, WITH DOCUMENTED LIMITATIONS

Date: 2026-11-15. Implementation frozen. Next: hackathon pitch, application, demo.

## Verified (executed, not claimed)
- Backend: **141/141 tests pass (`pytest backend/tests/ -q`): deterministic APR (Annex B 17.07 / A 24.48 / B 18.0), strict field-specific AI validation (6 adversarial cases), confirm/unconfirmed gating, fee reconciliation (aggregation, duplicates, deducted gaps), day-unit safety, partial-document integrity, security gates.
- Frontend: `npm run lint` clean, `npm run typecheck` clean, `npm run build` clean (Next 16.4.6 + React 19.3.1).
- Browser E2E: **21/21 Playwright + free Chromium checks pass** against real backend + production frontend: A/B values, edit-to-26.77 with validated PDF (46000 + sanctioned 49000, no stale 24.48), E refusal with no stale APR, unknown-fee block, EN+HI reports, zero-fee disclosure, AI-honesty state, stale-banner behavior, sequential-edit preservation.
- Hindi PDF: rendered to PNG and visually inspected (Devanagari conjuncts correct, no overlap/clipping, tables wrap, PROVISIONAL banner renders).
- Versions unified at 0.3.2 (backend health + FastAPI + frontend package + docs).
- npm audit: 7 moderate dev-only (eslint transitive); `npm audit fix` changes nothing safe; not shipped.

## Implemented but NOT verified with the real dependency
- Scanned-PDF OCR success path (Tesseract exe absent; failed-page blocking + tracking tested).
- Live-Ollama assist (no local model; mocked + unavailable-path tests only).

## Optional and unavailable (not installed; install commands documented in README)
Ollama (`ollama pull qwen2.5:7b`, ~4.7GB); Tesseract exe + `hin.traineddata`; DLA directory matching intentionally omitted.

## Not implemented (by design)
Auth/payments/bank integrations/blockchain/agents; irregular-schedule APR (refuses safely); compliance certification claims; calendar-to-working-day conversion (refuses as cannot-verify instead).

## Known limitations (demo script must respect)
KFSGuard is not RBI-certified and does not guarantee legal compliance.
Fixed equal-monthly scope only. Unknown-timing fees block APR until timing confirmed. Later one-off charges refused. Missing field != non-compliance; paper checks are not proof of compliance. Synthetic samples only. Localhost demo. Logs carry sizes, never document contents.

## Run
Backend: `.\.venv\Scripts\python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000` (from KFSGuard/)
Frontend: `cd frontend; npm run dev` (or `npm run start -- -p 3100` after build)
Tests: `.\.venv\Scripts\python -m pytest backend/tests/ -q`
Quality: `cd frontend; npm run lint; npm run typecheck; npm run build`
Browser E2E: `.\.venv\Scripts\pip install playwright; .\.venv\Scripts\playwright install chromium` (once, free ~130MB) then `.\.venv\Scripts\python e2e/test_browser.py` with both servers running
