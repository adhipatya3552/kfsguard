# PHASE 3.2 VERIFICATION — KFSGuard integrity hardening

> **Historical record (13 November 2026).** This describes the project before OCR, dated schedules, browser-only processing and RBI-format support were added. For the current state and test results see `PROJECT_STATUS.md`.

Date: 2026-11-13. Scope: final bounded engineering pass, no rebuild, no new idea, zero paid tech, isolated venv only.

## 1. Defects discovered (by inspection + testing)

1. **AI evidence flow bypass**: `/analyze` passed `_full_text(fields)` (evidence snippets only) to `ai_assist` — missing information was invisible to the model, and evidence pages could not be located.
2. **AI numeric validation substring bug**: `validate_ai_value` accepted a value whose digits were a substring of another number (24 vs 2496.21).
3. **AI overwrite scope too broad**: targets included medium-confidence deterministic values.
4. **Unconfirmed-AI disclosure branch unreachable in one path**: grievance-contact provenance message dropped the AI flag for the confirmed case.
5. **Fee warning instead of refusal**: unknown-timing positive fees produced APR + warning; separately-paid/recurring inputs were not reconciled against extracted fees (Rs 1 unlocked Rs 3000).
6. **Deducted-fee double counting unchecked**: net==sanctioned with deducted fees only warned.
7. **Calendar/working day equivalence**: validity compared numbers across units (3 calendar days counted as meeting 3 working days).
8. **Duration parsing polluted by neighbouring lines**: context window leaked "3 days" from the cooling-off line into validity parsing.
9. **Report used empty failed-pages list**: `/report_json` discarded page metadata, so partial-document state never reached the PDF.
10. **Recalculate treated every page as failed** (`mode` filter missing) — caught by browser E2E, not by API tests.
11. **Report table overflow**: plain-string cells overlapped ("24.48" over label); fixed with wrapped Paragraph cells.
12. **Weak test**: `assert "Non-digital" in text or True` (always true).
13. **Stale APR on failed recalculation**: old APR stayed visible — fixed to clear calculation on failed recalc (frontend) / 422 without result (backend).

## 2. Files modified

- `backend/extraction.py`: strict Decimal whole-token numeric validation (`_parse_decimal_token`, `_evidence_number_tokens` with grouping checks); evidence-line-first search; duration parsed from matched line only; `ai_assist(fields, full_text, pages)` with missing/low-only targets, page-located evidence, `unconfirmed` flags.
- `backend/disclosure.py`: unconfirmed found-ai never verified; confirmed AI keeps provenance; validity/cooling unit-aware (calendar≠working for the working-day minimum; cooling minimum stays 1 day); ambiguous text → cannot_verify.
- `backend/finance.py`: `calculate_kfs_apr_full` unchanged in math; APR scope notes kept; `emi_total_minus_net` documented as EMI-only.
- `backend/app.py`: full-text + pages preserved through analyze; AI-unconfirmed essentials REFUSE APR; unknown-timing fees REFUSE (names amounts); later-oneoff REFUSES; separate/recurring inputs reconciled to the paise (partial/excess/duplicate refused); deducted-upfront gap checked (material mismatch REFUSES, rounding warns); failed pages REFUSE without `acknowledge_partial`; `/report_json` derives failed pages and embeds a PROVISIONAL partial-document section; CORS allows :3100 dev origin.
- `backend/tests/`: +14 `test_phase32.py` (strict numerics incl. 24-vs-2496.21, grouping, cross-field evidence; confirm/unconfirm states; fee reconciliation incl. Rs-1-vs-3000; deducted mismatch; calendar-day rule; partial pages into report); `_tenure_validity` helper carries unit + new calendar test; report helper keeps edits internally consistent (net+3000 sanctioned).
- `frontend/app/page.tsx`: AI toggle (default OFF) + availability display + Confirm/Reject per AI field; fee-timing dropdowns (5 states) + timing questions; upfront-separately-paid and monthly-extra inputs; partial-risk checkbox; STALE banner + STALE APR tag; failed recalc clears old APR; validation of every API response; `/report_json` with current data (never trusts client APR).
- `e2e/test_browser.py` (new): 19-check Playwright journey A–G.
- `frontend/eslint.config.mjs`, `package.json` scripts: `lint` (eslint), `typecheck` (tsc), `build`.

## 3. Backend test results

`.\.venv\Scripts\python -m pytest backend/tests/ -q` → **95 passed, 0 failed** (68 Phase-1/2/3 + 13 Phase-3.1 + 14 Phase-3.2). No skipped/weakened tests; one `or True` assertion replaced with a real scope check; one arithmetic error in a new test corrected to the independently computed value (31.585%).

## 4. Frontend results

`npm run lint` clean • `npm run typecheck` clean • `npm run build` clean (static, 90.4 kB first load unchanged).

## 5. npm audit

7 moderate, all in eslint dev-only transitive deps (`@typescript-eslint/*` → minimatch DoS). `npm audit fix` changes nothing (needs upstream major bump; not applied to protect the pinned tree). Not shipped to production. Re-verified lint/typecheck/build after the attempt.

## 6. Browser E2E (Playwright + free Chromium headless shell, real Next.js prod + FastAPI)

**19/19 passed**: A (50000/47000/2496.21 → 24.48%) • B (net 50000, zero fee found, 18.0%) • C (stale banner on edit; 46000+49000 → 26.773%; PDF has 46000 + 26.77, no stale 24.48) • D (Offer E REFUSED, old APR cleared) • E (unknown-timing Rs 2000 blocks APR) • F (Hindi explanation visible; EN+HI PDFs download) • G (AI toggle present; Ollama honestly reported unavailable).

## 7. Optional local dependencies (honest status, from live `/health`)

- **Ollama**: NOT installed — AI assist unavailable; deterministic pipeline + manual entry fully work. To enable: install from ollama.com, run `ollama pull qwen2.5:7b` (~4.7 GB, check disk first). AI success path tested with mocks only.
- **Tesseract**: executable NOT installed — text PDFs verified; scanned pages report per-page `failed` and block definitive APR until reprocessed/acknowledged. To enable: `winget install UB-Mannheim.TesseractOCR`, add to PATH, add `hin.traineddata`. OCR success path untested live. Nothing was auto-installed.

## 8. Known limitations (explicit)

- Fixed equal-monthly scope only; later one-off charges refused (no dated-cashflow engine).
- DLA directory matching omitted (no free legal snapshot; self-reported listings are not approval).
- Missing field ≠ non-compliance; paper-only checks cannot prove operational compliance.
- Hindi PDF uses system Mangal font (no font files distributed); visually verified via rendered PNG inspection.
- No real-browser coverage of Tesseract-OCR or live-Ollama paths (dependencies absent).

## 9. Run KFSGuard (Windows PowerShell)

```powershell
cd D:\Builds\GIFT-FutureLab-Grand-Challenge\KFSGuard
.\.venv\Scripts\python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
# new terminal:
cd frontend; npm run dev            # http://localhost:3000 (E2E used: npm run start -- -p 3100)
# tests:
.\.venv\Scripts\python -m pytest backend/tests/ -q
cd frontend; npm run lint; npm run typecheck; npm run build
# browser E2E (needs: pip install playwright + playwright install chromium, free):
.\.venv\Scripts\python e2e/test_browser.py   # with both servers running
```

## Final acceptance audit (freeze) - defect hunt results

Re-inspected final implementations instead of assuming prior patches:

1. **AI numerics** (`validate_ai_value`): confirmed strict whole-token Decimal equality - no substring fallback remains (the only digits check compares pre-parsed token values for source presence, gated behind exact token equality). Spec cases verified by test: 24-vs-2496.21 reject, 2496.21 accept, 149.90-vs-149.09 reject, Indian grouping accept, malformed grouping reject, cross-field evidence reject.
2. **Confirmation gating**: extended the unconfirmed block from 3 fields to all 8 financial numerics (net/emi/n/sanctioned/3 fees/disclosed APR). Added: unconfirmed-EMI, unconfirmed-sanctioned, unconfirmed-net refusal tests; confirm-then-calc test (provenance retained); unconfirmed-disclosure test.
3. **Fee reconciliation**: separately-paid totals must equal the upfront input to the paise (2000+1000 vs 3000 accept; 2999/3001/0 refuse); recurring totals must equal monthly-extra; identical evidence in two fee fields refuses as double-count (same amount + different evidence accepted as genuine); deducted-upfront gap mismatch refuses; Offer A still 24.48.
4. **Day units**: calendar-day validity can never satisfy the working-day minimum (cannot_verify without dates); 1-working-day cases tested for both tenure bands; missing tenure/ambiguous cases covered; cooling keeps its numeric 1-day check.
5. **Partial metadata**: report without acknowledgement refused (422); with acknowledgement the PDF carries an explicit PROVISIONAL section naming failed page numbers (tested: page 2 named).
6. **Browser E2E**: fixed two real defects found by Playwright runs - (a) recalculate treated every page as failed (missing mode filter, blocked all recalculations); (b) rapid sequential edits overwrote each other via stale React closure (grievance detail now retains AI provenance too). Also fixed E2E self-bugs (B-wait matched stale A page; 26.77 regex). Final: **20/20 browser checks pass** (added Offer-B zero-fee assertion).
7. **Ollama/Tesseract**: re-checked via live `/health` - both unavailable; no auto-installs performed. Install commands documented. Live paths tested via mocks/error branches only.
8. **Versions unified to 0.3.2**: backend health + FastAPI version, frontend package.json, README, PROJECT_STATUS.

No new features, no refactoring, no paid tech, no global env changes (venv only).

## Final acceptance freeze (2026-11-15)

Three-issue pass completed with no architecture changes:

1. **AI evidence validation**: replaced the whole-document token fallback with snippet containment (`_norm_span`, punctuation-tolerant) PLUS per-page traceability (evidence must occur within a single source page). Added field-label cross-checks so a sanctioned-line snippet cannot validate a net-disbursed value (and tenure numbers cannot validate EMI amounts). Six adversarial tests A-F pass; prior substring hole closed and proven by `test_adv_B/D/E/F` failing under the old logic.
2. **Fee reconciliation**: unknown-timing positive fees REFUSE (was warn-then-calculate); separately-paid/recurring totals must match inputs to the paise (2999/3001/0/partial all refuse; 2000+1000 vs 3000 accepts); identical OR overlapping evidence for the same amount refuses as double-count (Case A), while equal amounts with distinct evidence are both counted (Case B: 52000/50000/2x1000 deducted accepts); deducted gaps beyond tolerance refuse. `validate`-time check `test_deducted_mismatch_blocks` plus full matrix above.
3. **Day units**: calendar-day validity can never satisfy the working-day minimum (cannot_verify without dates); 1-working-day passes only under a sub-7-day tenor; ambiguous/missing-tenure cases covered; cooling keeps its numeric 1-day check. No date-based counting implemented or claimed.
4. **Partial-document flow** verified end-to-end (analyze -> recalculate ack -> report_json PROVISIONAL naming page 2; without ack both refuse). Two real browser-found defects fixed this round: recalculate treated every page as failed (missing mode filter), and rapid sequential edits overwrote each other (stale React closure -> functional updates).
5. **Verification (superseded by final acceptance freeze below)**: at that time backend 130/130, frontend lint + typecheck + build clean, browser E2E 21/21 - all re-verified after final fixes, see below. (added zero-fee assertion + sanctioned-49000-in-PDF), npm audit 7 moderate dev-only (unchanged, not shipped), versions unified at **0.3.2** everywhere, Ollama + Tesseract confirmed absent via live `/health` (no auto-install; success paths mock/error-tested only).

No new features, no refactoring, no paid tech, no global env changes, no weakened tests.

## Final acceptance freeze (2026-11-15) - field-value association hardening

Only change made: `validate_ai_value` now requires the suggested number to be associated
with the requested field's label in the same local structure (same line, label text
immediately before the number, cut at line breaks and prior numbers), plus:
whole-token Decimal equality, Rs-marked currency for amount fields, whole-count check
for instalment counts, bounded evidence (<=300 chars, verified IN FULL against a single
source page - no first-160-chars shortcut), unrelated-field cross-check, and page
traceability. `ai_assist` passes pages through; `num_instalments` EMI terms split to
plural-only `emis` so EMI labels cannot pose as count labels.

Verified: backend **131/131** (incl. 9 new adversarial tests A-F + day-unit + duplicate
cases), frontend lint/typecheck/build clean, Playwright **21/21**, npm audit unchanged
(7 moderate dev-only), live `/health`: Ollama absent, Tesseract absent (no auto-install;
success paths mock/error-tested only). Version stays 0.3.2. No new features, no
refactoring, no weakened tests.

## Absolute freeze regression (2026-11-15) - long-evidence field association

Single focused correction: added regression tests proving a fabricated claim appended
after the first 160 genuine characters cannot pass, and that a valid complete 160-300
char snippet with correct association still passes. Implementation already verified the
COMPLETE snippet against a single source page (no prefix shortcut) - confirmed by
inspection, so no validator logic change was needed. Removed one dead helper
(`_field_label_ok`, superseded by the per-occurrence association check) to leave a
single validation path.
Verified: backend **133/133**, frontend lint/typecheck/build clean, Playwright **21/21**,
npm audit unchanged (7 moderate dev-only), versions stay 0.3.2, Ollama+Tesseract absent.

## Instalment-count disambiguation (2026-11-15) - final scoped fix
Duration words (`tenure`/`tenor`/`term`/`months`) removed from `num_instalments`
AI-validation labels: they never prove a repayment count. Count is accepted only for
explicit count wording (number of / No. of / total ... EMIs|instalments|repayments /
repayment count / bare count). Cross-field checks now use only labels that denote a
different monetary concept, so shared duration/count vocabulary cannot veto EMI
evidence or validate counts. EMI kept `emi|repayment|per month|monthly` (bare
"instalment" removed to stop count-context matching EMI). Added Tests A-E
(explicit count accepted x2, term-only rejected, tenure-only rejected, full EMI/count
cross-check incl. non-integral count rejection). No APR/fee/report/frontend changes.
Verified: backend **138/138**, Playwright **21/21** re-run green, frontend gates
unchanged (no frontend changes). Version stays 0.3.2.

## Regex edge-case fix (2026-11-15) - final scoped change
`num_instalments` AI-validation labels no longer accept bare duration wording:
`number of` now requires a repayment noun (`number of (emis|instalments?|repayments?)`),
bare `No. of` requires the noun, bare `count` removed as standalone proof (kept only
inside `repayment count` / `total ...`). Duration-only evidence ("Number/No. of months",
"Count: 24", "Loan term/tenure: 24 months") now fails association and goes to manual
review instead of validating. Verified: backend **141/141** (3 new Tests F/G/H),
Playwright **21/21 re-executed fresh against the final tree** (real FastAPI backend +
production Next.js build; the AI-path-only change cannot affect the deterministic
browser flow since `validate_ai_value` runs solely via `ai_assist` under `use_ai=true`,
which e2e never sets - confirmed by inspection), frontend ESLint + TypeScript
re-executed clean, production build retained (no frontend files changed since its last
successful build). Version stays 0.3.2.
