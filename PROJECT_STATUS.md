# KFSGuard — current status (15 December 2026)

Live: https://kfsguard-adhipatya.vercel.app · Code: https://github.com/adhipatya3552/kfsguard

## What it does now
- Everything runs in the browser tab: PDF.js and Tesseract.js read the document, the Python engine runs in Pyodide, pdfmake builds the report. A Content-Security-Policy lets the page connect only to itself (and an optional companion on the same computer), so documents cannot be uploaded anywhere. The optional FastAPI service (Render) is suspended and unused.
- Reads RBI's official KFS format (Annex A Part 1/2, Annex B APR sheet, Annex C repayment table) as well as simpler layouts, scanned PDFs and phone photos (English; Hindi pages are OCR'd).
- Independent APR by RBI's Annex B method (monthly IRR × 12) for equal EMIs and for dated or irregular schedules; refuses with a named reason when inputs are missing, inconsistent or unconfirmed.
- Disclosure checklist (now including contingent charges and the APR computation sheet), English and Hindi explanations, clarification letter and PDF report.

## Verified on 15 December 2026
- Backend: **210 tests pass** (`.venv\Scripts\python -m pytest backend/tests -q`, run from `KFSGuard/`).
- Browser: **70 Playwright checks pass** against the production build and against the live site, including offline analysis with zero network requests and a blocked outside upload.
- Sample I (RBI's own APR illustration in the official layout) reads every row and gives ~17.10% against RBI's 17.07% (RBI used the unrounded instalment ₹969.73; the form prints ₹970).
- Real bank forms (Jana SFB, IDFC FIRST, CSB; public, blank): no invented figures. Jana's form filled with test figures printed as a separate layer is read completely, and gives the printed 17.17% once the user accepts the suggested net amount (sanctioned minus listed fees). The test exposed and fixed: reading in file order instead of page position, footnote markers read as values, values borrowed from the next line, label text taken as a lender/officer name. Rebuilt cases are pinned in `backend/tests/test_real_layouts.py`.

## Known limitations
- All samples are synthetic; real lender KFS documents still need a consented pilot. KFSGuard is not RBI-certified and does not guarantee legal compliance; a missing field is not proof of non-compliance.
- Hindi-language KFS labels are not parsed into fields yet; local AI assistance needs Ollama and a model on the user's computer; DLA directory matching is omitted (no dated official snapshot).

---

The sections below are the earlier history of the project, kept for the record. Figures in them (test counts, scope) describe the project at that date.

## History: v0.3.2 acceptance (15 November 2026)
### Verified (executed, not claimed)
- Backend: **141/141 tests pass (`pytest backend/tests/ -q`): deterministic APR (Annex B 17.07 / A 24.48 / B 18.0), strict field-specific AI validation (6 adversarial cases), confirm/unconfirmed gating, fee reconciliation (aggregation, duplicates, deducted gaps), day-unit safety, partial-document integrity, security gates.
- Frontend: `npm run lint` clean, `npm run typecheck` clean, `npm run build` clean (Next 16.4.6 + React 19.3.1).
- Browser E2E: **21/21 Playwright + free Chromium checks pass** against real backend + production frontend: A/B values, edit-to-26.77 with validated PDF (46000 + sanctioned 49000, no stale 24.48), E refusal with no stale APR, unknown-fee block, EN+HI reports, zero-fee disclosure, AI-honesty state, stale-banner behavior, sequential-edit preservation.
- Hindi PDF: rendered to PNG and visually inspected (Devanagari conjuncts correct, no overlap/clipping, tables wrap, PROVISIONAL banner renders).
- Versions unified at 0.3.2 (backend health + FastAPI + frontend package + docs).
- npm audit: 7 moderate dev-only (eslint transitive); `npm audit fix` changes nothing safe; not shipped.

### Implemented but NOT verified with the real dependency
- Scanned-PDF OCR success path (Tesseract exe absent; failed-page blocking + tracking tested).
- Live-Ollama assist (no local model; mocked + unavailable-path tests only).

### Optional and unavailable (not installed; install commands documented in README)
Ollama (`ollama pull qwen2.5:7b`, ~4.7GB); Tesseract exe + `hin.traineddata`; DLA directory matching intentionally omitted.

### Not implemented (by design)
Auth/payments/bank integrations/blockchain/agents; irregular-schedule APR (refuses safely); compliance certification claims; calendar-to-working-day conversion (refuses as cannot-verify instead).

### Known limitations (demo script must respect)
KFSGuard is not RBI-certified and does not guarantee legal compliance.
Fixed equal-monthly scope only. Unknown-timing fees block APR until timing confirmed. Later one-off charges refused. Missing field != non-compliance; paper checks are not proof of compliance. Synthetic samples only. Localhost demo. Logs carry sizes, never document contents.

### Run
Backend: `.\.venv\Scripts\python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000` (from KFSGuard/)
Frontend: `cd frontend; npm run dev` (or `npm run start -- -p 3100` after build)
Tests: `.\.venv\Scripts\python -m pytest backend/tests/ -q`
Quality: `cd frontend; npm run lint; npm run typecheck; npm run build`
Browser E2E: `.\.venv\Scripts\pip install playwright; .\.venv\Scripts\playwright install chromium` (once, free ~130MB) then `.\.venv\Scripts\python e2e/test_browser.py` with both servers running

### Pre-finale worst-case audit (2026-11-29)
Defects reproduced against the live app, fixed, and pinned by `backend/tests/test_judge_hardening.py` + E2E section H:
- Every request paid a ~4 s Ollama probe (Windows `localhost` refused-connection retries): now 127.0.0.1, 1.5 s timeout, 30 s cache. `/analyze` 4.3 s -> 0.13 s; backend suite 271 s -> 12 s.
- PDF report crashed (HTTP 500) when document text contained `&` or `<` (e.g. a lender named "M&M Finance"): all report text is now XML-escaped.
- Impossible results were displayed: repaying less than received gave a negative APR (-57.6%); a mistyped EMI gave 25-billion-% APR; 10 million instalments accepted. All now REFUSED with a named reason. Zero-interest loans show 0.0%, not -0.0%.
- Negative fee amounts were silently ignored -> now refused.
- Non-dict field values / malformed `_pages` from the client caused HTTP 500 -> sanitised.
- New warning: an amount withheld (sanctioned > received) with no disclosed deduction is flagged (Offer C: Rs 1,500), on screen and in the PDF. Partial-document warning can no longer be hidden by another warning.
- UI: sample dropdown pre-showed Offer A so selecting it did nothing; edit boxes could not accept decimals ("2496." collapsed to "2496") and read "12abc" as 12; previous document's cashflow inputs and partial-risk consent leaked into the next document; "-5 pp vs disclosed" showed "close"; raw JSON error text; re-uploading the same file did nothing.
- README: stray non-English word removed; page description no longer claims "AI-powered" (AI is off by default).
Verified: backend **158/158**, frontend lint + typecheck + build clean, Playwright **26/26** against real backend + production build.

### OCR + irregular-schedule APR (2026-12-12)
Implemented, with nothing existing removed (all 158 earlier backend tests and 26 earlier browser checks still pass).
- **OCR**: Tesseract 5.4 installed (winget, UB Mannheim); found automatically (no PATH change); project-local `backend/tessdata` (eng + hin + osd, git-ignored). Photos: EXIF transpose, OSD orientation fix with lossless transpose *before* a single upscale, grayscale + autocontrast. Language chosen by detected script: eng+hin on Latin pages misread "loan" as "1081" (sanctioned ₹1,081), so Hindi is used only on Devanagari pages. Amount fields prefer the currency-marked number on the line. OCR fields carry `source: ocr` + page confidence, show an `OCR` tag, and the APR carries a check-against-document warning until edited. New warning: net received > sanctioned (likely misread). Verified: scanned Offer A and photographed Offer B extract every field identically to the text PDFs; a sideways photo (initially misread 2496.21 as 2496.24, fixed by the resample order) and a PNG scan of the irregular schedule pass.
- **Dated / irregular schedules**: `calculate_schedule_apr` (IRR over month offsets; dates → days × 12/365; equal EMIs reproduce Annex B to 1e-12; RBI 17.07% reproduced). `extract_schedule` reads month rows, month ranges and dated rows (+ disbursal date); any unreadable money line in the schedule section makes it `ambiguous` and the APR is refused. Later one-off fees must equal the charge rows to the paisa; recurring extras are added per instalment; separate fees reduce day-0 cash as before. Schedule editor in the UI (rows by month or due date, step-up blocks, start from EMI × count, clear → old equal-EMI behaviour). Report prints the schedule; explanation EN/HI and disclosure checks are schedule-aware. Fee-timing bug fixed: timing now comes from the charge's own line (a neighbouring "deducted upfront" had relabelled the ₹500 later charge).
- New samples F (step-up + later charge, 18.503%), G (scanned copy of A), H (phone photo of B). Samples A–E regenerated with identical text.
Verified: backend **191/191**, frontend lint + typecheck + build clean, Playwright **33/33** (falls back to installed Edge when Playwright's Chromium is not downloaded).
