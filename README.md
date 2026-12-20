# KFSGuard — Know Your Loan Before You Take It

<div align="center">

![KFSGuard](https://img.shields.io/badge/KFSGuard-Loan%20Transparency-teal?style=for-the-badge)
![Next.js](https://img.shields.io/badge/Next.js-16.4-black?style=for-the-badge&logo=next.js)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-blue?style=for-the-badge&logo=typescript)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python)

**A locally runnable loan-document analysis prototype: upload a loan Key Facts Statement — text PDF, scanned PDF or phone photo — and get an independently calculated nominal APR from supported and user-confirmed loan information, for equal EMIs or irregular / dated repayment schedules.**

</div>

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Demo](#-demo)
- [Features](#-features)
- [Architecture](#-architecture)
- [Tech Stack](#-tech-stack)
- [Project Structure](#-project-structure)
- [Getting Started](#-getting-started)
- [API Reference](#-api-reference)
- [Testing](#-testing)
- [Sample Documents](#-sample-documents)
- [Known Limitations](#-known-limitations)
- [Roadmap](#-roadmap)

---

## 🏦 Overview

**KFSGuard** helps borrowers understand the cost of a loan using the money they actually receive, the repayments they must make, and the charges disclosed in their loan documents.

Two loan offers with the same advertised interest rate can have different borrowing costs because of upfront fees, deductions and other charges. KFSGuard's demo proves it: two synthetic offers both advertised at 18% compute to **24.48%** and **18.00%** nominal APR — a 6.48 percentage-point difference from a single ₹3,000 upfront deduction.

How it works:

- 📄 **Upload a KFS** (PDF/JPG/PNG) or pick a built-in synthetic sample — no file browsing needed
- 🏛️ **RBI's official KFS format** — reads the standard Annex A form (EPI table, "(in Rupees)" labels, fee table, contingent charges), the Annex B APR sheet and the Annex C repayment table
- 📷 **Scans and phone photos** — Tesseract OCR (English; Hindi on Devanagari pages) with orientation fix; every OCR-read figure is flagged for review
- 📅 **Irregular schedules** — step-up/step-down EMIs, skipped months, balloon payments and later one-off charges via a dated-cashflow APR
- 🔍 **Evidence-traced extraction** — every figure carries its source snippet, page number, and confidence
- 🧮 **Independent APR** — monthly IRR × 12 (RBI Annex B convention) computed from net received, never from the headline rate
- ✅ **Disclosure checklist** — each required disclosure verdict: found / not found / cannot-verify, with the RBI provision cited
- 🌐 **English + Hindi** explanations, clarification letter, and PDF report rebuilt in the browser from current data
- 🛑 **Refusal-first design** — missing or inconsistent inputs produce an explicit REFUSED with the reason, never an invented number

> KFSGuard is a prototype for borrower understanding. It is not RBI-certified and does not guarantee legal compliance.

---

## 🎬 Demo

**Offer A vs Offer B (both state 18% interest, same 24 × ₹2,496.21 EMIs):**

| | Offer A | Offer B |
|---|---|---|
| Sanctioned | ₹50,000 | ₹50,000 |
| Processing fee | ₹3,000 deducted upfront | ₹0 |
| Net received | **₹47,000** | **₹50,000** |
| Calculated nominal APR | **≈24.48%** | **≈18.00%** |

**Judge demo**

1. Select **Try a sample** → APR **~24.48%** (fee auto-detected as deducted upfront).
2. Compare A vs B → same EMI, ₹3,000 fee difference.
3. Change net to 46000 and sanctioned to 49000 to keep the ₹3,000 fee consistent. Recalculate and verify **~26.77%** in the downloaded report.
4. `offer_E_incomplete_schedule.pdf` → refuses with a named reason instead of guessing.
5. `offer_I_RBI_format.pdf` → a KFS laid out exactly like RBI's official form, using RBI's own worked example (₹20,000, ₹400 fees, 24 × ₹970). KFSGuard reads every row and gets **~17.10%** against RBI's **17.07%** (RBI computed with the unrounded instalment ₹969.73; the form prints ₹970).

---

## ✨ Features

| Feature | Description |
|---------|-------------|
| 📄 **Document Upload** | PDF/JPG/JPEG/PNG with extension, magic-byte, 10 MB size and 30-page guards |
| 🔍 **Evidence-Backed Extraction** | PDF.js per-page text, every value carries evidence snippet + page + confidence |
| ✏️ **Manual Correction** | Edit any field; edits flagged, STALE banner until recalculated; failed recalc clears old APR |
| 🤖 **Optional AI Assist (OFF by default)** | Local Ollama fills only missing/low-confidence fields; never overwrites confident values or touches APR; AI values marked unconfirmed and **block** APR until Confirmed/Rejected |
| 💰 **Fee Timing (5 states)** | deducted_upfront / paid_separately / recurring / later_oneoff / unknown — user-correctable; unknown positives block APR; separate/recurring reconciled to the paise |
| 📷 **OCR for scans & photos** | Tesseract.js reads images and rendered PDF pages with bundled English and Hindi models. Check flagged figures against the document. |
| 📅 **Dated / irregular schedule APR** | Schedule read from the KFS (month rows, month ranges, dated rows) or entered in the editor; IRR over (time, amount) with the same monthly-IRR × 12 convention, exactly equal to Annex B for equal EMIs; later one-off fees reconciled to charge rows to the paisa; ambiguous schedule tables refused, never guessed |
| 🏛️ **Official RBI KFS format** | Annex A labels (Sanctioned Loan amount (in Rupees), Number of EPIs, EPI (₹), loan term in years, fee table payable to the RE / third party, NA rows as explicit zero), row references such as "(1-6)" never read as amounts, Annex B total cross-checked against EPI × count, Annex C amortisation table used only when it is complete and each row adds up |
| 📋 **Disclosure Checklist** | found / not_found / cannot_verify per rule, with RBI circular provision cited (now including contingent charges and the APR computation sheet); validity vs cooling-off kept separate; calendar days never accepted as working days |
| 🛡️ **Partial-Document Safety** | Failed OCR pages tracked per page, block APR until reprocessed or explicitly acknowledged (PDF marked PROVISIONAL) |
| 🌐 **Hindi + English** | Explanations, clarification letter, and PDF report in both languages (bundled Mukta font) |
| 📄 **Validated PDF Reports** | The browser worker recalculates APR from the current fields before PDF generation |

---

## 🏗️ Architecture

```
Browser (Next.js)
   ├─ PDF.js / Tesseract.js → page text and OCR confidence
   ├─ Pyodide worker → shared Python extraction, APR, disclosures and explanations
   └─ pdfmake → local PDF from a fresh calculation

Optional FastAPI service (backend/app.py)
   ├─ GET  /health ............ service + Tesseract/Ollama availability
   ├─ POST /extract ........... fields + per-page processing report
   ├─ POST /calculate ......... APR from raw numbers (utility path)
   ├─ POST /analyze ........... full pipeline: extract → (optional AI) → APR + disclosures + explanations
   ├─ POST /recalculate ....... same pipeline on user-corrected fields (no re-upload)
   ├─ POST /report ............ legacy file-based PDF
   ├─ POST /report_json ....... validated PDF from CURRENT screen data; server recalculates APR
   ├─ GET  /samples, /sample/{name} .. synthetic fixture listing/download
   ▼
backend/extraction.py ... PyMuPDF text per page → regex fields + fee timing;
                          scanned pages → Tesseract OCR or per-page `failed`;
                          optional Ollama assist (localhost:11434) with field-specific evidence validation
backend/finance.py ...... deterministic APR engine: equal-EMI (Newton-Raphson + bisection) and dated-schedule IRR
                          (calculate_schedule_apr); AprError REFUSED on bad input
backend/disclosure.py ... rule checks vs RBI KFS circular 15-Apr-2024 + Digital Lending Directions 8-May-2025
backend/explain.py ....... deterministic EN/HI templates + clarification letter
_report_pdf (app.py) .... ReportLab PDF for the optional API (Mangal on Windows, FreeSans on Linux); the website builds its PDF with pdfmake
```

---

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **Frontend** | Next.js 16.4.6 + React 19.3.1 + TypeScript 5.9 | Single-page analysis UI |
| **Backend** | FastAPI 0.115.6 + uvicorn + pydantic (Python 3.13, isolated venv) | API + validation |
| **PDF parsing** | PDF.js in browser, PyMuPDF in API | Per-page text extraction |
| **OCR** | Tesseract.js in browser, pytesseract in API | Scanned PDFs and phone photos |
| **Optional AI** | Ollama `qwen2.5:7b` at localhost (not installed here) | Gap-filling with evidence validation |
| **PDF reports** | pdfmake in browser, ReportLab in API | EN/HI reports |
| **Testing** | pytest + Playwright | Backend + browser E2E |

The public frontend downloads the tools and samples from its own origin. The selected file, page text, corrected figures, and generated reports stay on the device. The app saves the language preference in local storage. A user can save a report as a file.

On a localhost installation the UI checks the local companion at 127.0.0.1:8000 for Ollama. Enabling that option sends the file to the companion on that computer. Use the default browser path for the offline demo.

---

## 📁 Project Structure

```
KFSGuard/
├── backend/
│   ├── app.py                 # FastAPI routes and native PDF builder
│   ├── analysis.py            # Shared fee gates and analysis pipeline
│   ├── extraction.py          # PDF text, field regexes, fee timing, AI validation
│   ├── finance.py             # Deterministic APR engine (monthly IRR × 12)
│   ├── disclosure.py          # KFS disclosure rule checks
│   ├── explain.py             # EN/HI explanation templates + lender letter
│   ├── gen_samples.py         # Synthetic samples A–H
│   ├── gen_sample_rbi_format.py  # Sample I in RBI's official KFS format
│   ├── requirements.txt       # Pinned free dependencies
│   ├── samples/               # 9 synthetic samples (A–I): text PDFs, a scan, a phone photo, RBI format
│   └── tests/                 # 15 test modules (APR, extraction, RBI format, OCR, schedules, disclosure, API, reports, security)
├── frontend/
│   ├── app/page.tsx           # Upload → extract → edit → recalculate → report UI
│   ├── app/Hero.tsx, ScheduleEditor.tsx, report.ts, language.ts, guidance.ts, localTools.ts
│   ├── local/                 # Browser runtime: PDF.js/Tesseract.js reader, Pyodide engine, bundle script
│   └── package.json           # Next 16 + React 19
├── e2e/
│   └── test_browser.py        # 70 offline Playwright checks against the production UI
├── PHASE_3_2_VERIFICATION.md  # Historical verification trail (November 2026)
├── PROJECT_STATUS.md          # Current status, verification results and run commands
└── README.md
```

---

## 🌐 Live demo

- **App (Vercel):** https://kfsguard-adhipatya.vercel.app — all document processing happens inside your browser tab; documents are never uploaded.
- **Optional API (Render, Docker): suspended.** The website never needed it. To run the API yourself, use the `Dockerfile` / `render.yaml` or the native service below; the website still cannot reach it (see the security policy below).

## Verify that documents stay on your device

1. **Offline test.** Open the site and wait for **Ready offline in this tab** (the first visit downloads the Python runtime, OCR models, PDF libraries, fonts and synthetic samples). Disconnect from the internet, then select a fresh PDF or photo, edit a value, recalculate and download a report. Everything works with no network. Reloading the site needs connectivity.
2. **Network panel.** Open DevTools → Network, clear it, analyse a document: no request carries the file.
3. **Browser-enforced policy.** Every page is served with a `Content-Security-Policy` whose `connect-src` allows only the site itself, in-memory `data:` URIs (the OCR engine loads itself from one; they cannot send anything off the device) and the optional companion on this computer (`127.0.0.1:8000`). The browser blocks any attempt to send data elsewhere. Try it in the DevTools console: `fetch('https://example.com', {method: 'POST', body: 'x'})` is refused with a CSP violation.
4. **Automated proof.** `e2e/test_browser.py` analyses documents and runs OCR offline, asserts that no request is made, and checks that the browser blocks an outside upload.

## 🚀 Getting Started

### Browser app

Use Node.js 24 in the frontend directory. Run `npm ci`, `npm run build` and `npm run start -- --port 3100`. For development use `npm run dev`. The production build is appropriate for offline testing because the development server uses live updates.

For Vercel use `frontend/` as the root and `npm run build` as the build command. Deploys are made with `npx vercel deploy --prod` from `frontend/`; the root `vercel.json` turns off Vercel's automatic GitHub builds, which would otherwise build the repository root and fail. The browser path ignores `NEXT_PUBLIC_API_URL`. The `Dockerfile` and `render.yaml` remain for anyone who wants to host the API separately; the hosted instance is suspended.

The npm prebuild and predev steps run `local/prepare.mjs`. When the backend folder is present this refreshes `frontend/local/standalone.json.gz` from the five Python modules and eight explicitly listed samples. Include this snapshot when shipping a frontend-only checkout. The script also assembles the self-hosted runtime in `public/kfs/` from the locked npm packages. The bundled Mukta font is distributed under the license in `local/OFL.txt`.

### Optional native service

For the Python API use Python 3.13. Install Tesseract with English and Hindi data for native OCR. Local AI suggestions also require Ollama and a local model.

```powershell
cd KFSGuard
python -m venv .venv
.\.venv\Scripts\Activate.ps1
.\.venv\Scripts\pip install -r backend\requirements.txt
.\.venv\Scripts\python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

## 📡 API Reference

| Endpoint | Purpose |
|----------|---------|
| `GET /health` | Service version + live Tesseract/Ollama availability |
| `POST /extract` | Fields + per-page processing report for an upload |
| `POST /calculate` | APR from raw numbers (utility/testing path) |
| `POST /analyze` | Full pipeline: extract → optional AI → APR + disclosures + explanations |
| `POST /recalculate` | Same pipeline on user-corrected fields, no re-upload |
| `POST /report` | Legacy file-based PDF (re-analyzes the upload) |
| `POST /report_json` | Validated PDF from current screen data; backend recalculates APR itself |
| `GET /samples`, `GET /sample/{name}` | Synthetic fixture listing/download |

---

## 🧪 Testing

```powershell
# From the project root, with the Python environment and Playwright installed
.\.venv\Scripts\python -m pytest backend/tests/ -q
# Run against the production web app on port 3100
.\.venv\Scripts\python e2e/test_browser.py
# Frontend validation
cd frontend
npm run lint
npm run typecheck
npm run build
```

Current results: **210 backend tests** and **70 browser checks** pass (the browser checks also run against the live site with `KFS_BASE_URL=https://kfsguard-adhipatya.vercel.app`). Test files cover: APR benchmarks (Annex B 17.07 / A 24.48 / B 18.0), RBI's official KFS format, extraction, OCR, dated schedules, AI evidence validation (incl. adversarial cases), disclosure rules, fee reconciliation, day-unit safety, partial-document integrity, API security, report validity, offline operation and the browser's upload block.

---

## 📄 Sample Documents

All synthetic, fictional, clearly watermarked — in `backend/samples/`:

| File | Purpose |
|------|---------|
| `offer_A_fee_heavy.pdf` | ₹3,000 deducted fee → 24.48% APR demo |
| `offer_B_zero_fee.pdf` | Zero fee → 18.00% APR demo |
| `offer_C_missing_grievance.pdf` | Missing-grievance disclosure demo |
| `offer_D_missing_charges.pdf` | Missing-charge disclosure demo |
| `offer_E_incomplete_schedule.pdf` | Incomplete schedule → refusal demo (enter a schedule to unlock it) |
| `offer_F_irregular_schedule.pdf` | Step-up EMIs (₹2,000 × 6, then ₹3,300 × 18) + ₹500 charge at month 12 → **18.503%** via dated schedule |
| `offer_G_scanned_copy_of_A.pdf` | Image-only scan of Offer A → OCR → same **24.48%** |
| `offer_H_phone_photo_of_B.jpg` | Tilted, noisy phone photo of Offer B → OCR → same **18.00%** |
| `offer_I_RBI_format.pdf` | RBI's official KFS layout (Annex A Part 1 and 2, Annex B APR sheet, Annex C repayment table) with RBI's illustration figures → **~17.10%** (RBI: 17.07%) |

---

## ⚠️ Known Limitations

- Tested on three public KFS forms published by Indian banks (Jana Small Finance Bank, IDFC FIRST Bank, CSB Bank; December 2026). Blank forms produce no invented figures; Jana's form filled with test figures is read completely and, after the user accepts the suggested net amount (that form has no such row; KFSGuard offers sanctioned minus fees as a one-click choice), gives exactly the APR printed on it. Filled KFS documents of real borrowers are private, so a consented pilot is still needed. Some PDFs have a damaged text layer (IDFC's sample is partly blanked); missing figures are then asked for, never guessed.
- Irregular schedules need a recognised shape (month rows, month ranges, dated rows, or a complete amortisation table whose principal and interest add up) or entry in the editor; anything else is refused as ambiguous rather than guessed.
- OCR is verified on synthetic scans/photos (scan, tilted photo, sideways photo, PNG of a schedule); real-world photos can still misread digits — that is why OCR figures are flagged and the APR carries a check-the-document warning. Field labels are matched in English; Hindi-language KFS text is OCR'd but not yet parsed into fields.
- Ollama model absent here: the live-AI path is tested via mocks/error branches only.
- DLA directory matching intentionally omitted (no free legal snapshot).
- Missing field ≠ non-compliance; paper checks are not proof of compliance.
- **KFSGuard is not RBI-certified and does not guarantee legal compliance.**

---

## 🗺️ Roadmap (proposed, not implemented)

- [ ] Live Ollama extraction with a real local model
- [x] Tesseract OCR for scanned PDFs and phone photos (eng + hin)
- [x] Dated-cashflow engine for irregular schedules and later one-off charges
- [x] RBI's official KFS format (Annex A/B/C) and complete amortisation tables
- [ ] Pilot on 30–50 real KFS documents collected with consent
- [ ] Hindi-label field parsing
- [ ] Official RBI DLA directory integration
- [ ] More Indian languages

---

<div align="center">

Built for borrowers who deserve to understand their loan before signing it. Prototype for GIFT FutureLab Grand Challenge 2026–27.

</div>
