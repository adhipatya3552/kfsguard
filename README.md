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
- 📷 **Scans and phone photos** — Tesseract OCR (English; Hindi on Devanagari pages) with orientation fix; every OCR-read figure is flagged for review
- 📅 **Irregular schedules** — step-up/step-down EMIs, skipped months, balloon payments and later one-off charges via a dated-cashflow APR
- 🔍 **Evidence-traced extraction** — every figure carries its source snippet, page number, and confidence
- 🧮 **Independent APR** — monthly IRR × 12 (RBI Annex B convention) computed from net received, never from the headline rate
- ✅ **Disclosure checklist** — each required disclosure verdict: found / not found / cannot-verify, with the RBI provision cited
- 🌐 **English + Hindi** explanations, clarification letter, and PDF report rebuilt server-side from current data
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

**30-second judge flow:**
1. Sample dropdown → `offer_A_fee_heavy.pdf` → APR **~24.48%** (fee auto-detected as deducted upfront).
2. Compare A vs B → same EMI, ₹3,000 fee difference.
3. Edit net to 46000 → STALE banner → Recalculate → **~26.77%**; the downloaded PDF contains the edited figures, no stale APR.
4. `offer_E_incomplete_schedule.pdf` → refuses with a named reason instead of guessing.

---

## ✨ Features

| Feature | Description |
|---------|-------------|
| 📄 **Document Upload** | PDF/JPG/JPEG/PNG with extension, magic-byte, 10 MB streaming and 30-page guards |
| 🔍 **Evidence-Backed Extraction** | PyMuPDF per-page text; every value carries evidence snippet + page + confidence |
| ✏️ **Manual Correction** | Edit any field; edits flagged, STALE banner until recalculated; failed recalc clears old APR |
| 🤖 **Optional AI Assist (OFF by default)** | Local Ollama fills only missing/low-confidence fields; never overwrites confident values or touches APR; AI values marked unconfirmed and **block** APR until Confirmed/Rejected |
| 💰 **Fee Timing (5 states)** | deducted_upfront / paid_separately / recurring / later_oneoff / unknown — user-correctable; unknown positives block APR; separate/recurring reconciled to the paise |
| 📷 **OCR for scans & photos** | Tesseract 5 auto-located (no PATH change); EXIF + 90/180/270° orientation fix, grayscale, contrast, single resample; language chosen by detected script (Hindi model only on Devanagari pages — mixing it into Latin pages caused misreads); per-page confidence; OCR-read figures tagged `OCR` and a warning until edited/checked |
| 📅 **Dated / irregular schedule APR** | Schedule read from the KFS (month rows, month ranges, dated rows) or entered in the editor; IRR over (time, amount) with the same monthly-IRR × 12 convention, exactly equal to Annex B for equal EMIs; later one-off fees reconciled to charge rows to the paisa; ambiguous schedule tables refused, never guessed |
| 📋 **Disclosure Checklist** | found / not_found / cannot_verify per rule, with RBI circular provision cited; validity vs cooling-off kept separate; calendar days never accepted as working days |
| 🛡️ **Partial-Document Safety** | Failed OCR pages tracked per page, block APR until reprocessed or explicitly acknowledged (PDF marked PROVISIONAL) |
| 🌐 **Hindi + English** | Explanations, clarification letter, and PDF report in both languages (system Mangal font, visually inspected) |
| 📄 **Validated PDF Reports** | `/report_json` recalculates APR on the backend — never trusts frontend numbers |

---

## 🏗️ Architecture

```
Browser (Next.js 16 + React 19, frontend/app/page.tsx)
   │  multipart upload / JSON
   ▼
FastAPI backend (backend/app.py)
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
_report_pdf (app.py) .... ReportLab platypus PDF (system Mangal font for Devanagari), EN or HI
```

---

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **Frontend** | Next.js 16.4.6 + React 19.3.1 + TypeScript 5.9 | Single-page analysis UI |
| **Backend** | FastAPI 0.115.6 + uvicorn + pydantic (Python 3.13, isolated venv) | API + validation |
| **PDF parsing** | PyMuPDF | Per-page text extraction |
| **OCR** | pytesseract + Tesseract 5.4 (UB Mannheim build), eng + hin traineddata | Scanned PDFs and phone photos |
| **Optional AI** | Ollama `qwen2.5:7b` at localhost (not installed here) | Gap-filling with evidence validation |
| **PDF reports** | ReportLab 5.0.0 | Server-side EN/HI reports |
| **Testing** | pytest (191 tests) + Playwright (33 checks) | Backend + browser E2E |

No paid APIs, no cloud calls, no API keys. The only network call the code can make is to local Ollama, disabled by default.

---

## 📁 Project Structure

```
KFSGuard/
├── backend/
│   ├── app.py                 # FastAPI routes, validation, fee gates, report builder
│   ├── extraction.py          # PDF text, field regexes, fee timing, AI validation
│   ├── finance.py             # Deterministic APR engine (monthly IRR × 12)
│   ├── disclosure.py          # KFS disclosure rule checks
│   ├── explain.py             # EN/HI explanation templates + lender letter
│   ├── gen_samples.py         # Synthetic KFS fixture generator
│   ├── requirements.txt       # Pinned free dependencies
│   ├── samples/               # 5 synthetic demo PDFs (A–E)
│   └── tests/                 # 12 test modules (APR, extraction, AI, disclosure, API, reports, security)
├── frontend/
│   ├── app/page.tsx           # Upload → extract → edit → recalculate → report UI
│   ├── app/layout.tsx / globals.css
│   └── package.json           # Next 16 + React 19 (v0.3.2)
├── e2e/
│   └── test_browser.py        # 33-check Playwright journey (needs both servers up)
├── PHASE_3_2_VERIFICATION.md  # Full verification evidence trail
├── PROJECT_STATUS.md          # Frozen acceptance status + run commands
└── README.md
```

---

## 🌐 Live demo

- **App (Vercel):** https://kfsguard-adhipatya.vercel.app
- **API (Render, Docker):** https://kfsguard-adhipatya.onrender.com/health

The API runs on Render's free plan: after ~15 minutes idle it sleeps, and the first request takes about a minute to wake it. Phone-photo OCR takes ~30 s there (shared CPU).

Deploy setup: `Dockerfile` + `render.yaml` (backend with Tesseract eng+hin and FreeSans for PDF reports; CORS via `KFSGUARD_ALLOWED_ORIGINS`), and the Vercel project `kfsguard-adhipatya` (root `frontend/`, `NEXT_PUBLIC_API_URL` = the Render URL).

---

## 🚀 Getting Started

### Prerequisites

- **Python** 3.13 + **Node.js** 24 (Windows PowerShell assumed below)
- For scans/photos: Tesseract — `winget install UB-Mannheim.TesseractOCR` (found automatically, no PATH change). For Hindi pages, put `hin.traineddata` (from github.com/tesseract-ocr/tessdata) plus a copy of the installed `eng.traineddata` and `osd.traineddata` in `backend/tessdata/` (git-ignored)
- Optional: Ollama + `ollama pull qwen2.5:7b` (~4.7 GB) for AI-assisted gap-filling

### 1. Backend

```powershell
cd KFSGuard
python -m venv .venv
.\.venv\Scripts\Activate.ps1
.\.venv\Scripts\pip install -r backend\requirements.txt
.\.venv\Scripts\python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

### 2. Frontend (new terminal)

```powershell
cd frontend
npm install
npm run dev   # http://localhost:3000
```

### 3. Try the demo

Pick `offer_A_fee_heavy.pdf` from the sample dropdown → compare with Offer B → edit → recalculate → download the PDF. No login, no keys, no cloud.

---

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
# Backend (isolated venv) — 191/191 passing (~30 s; OCR tests skip if Tesseract is absent)
.\.venv\Scripts\python -m pytest backend/tests/ -q

# Frontend
cd frontend; npm run lint; npm run typecheck; npm run build

# Browser E2E (both servers running; Playwright + free Chromium)
.\.venv\Scripts\python e2e/test_browser.py   # 33/33 checks: A/B values, edits, refusals, EN+HI reports, input hardening, schedules, OCR
```

Test files cover: APR benchmarks (Annex B 17.07 / A 24.48 / B 18.0), extraction, AI evidence validation (incl. adversarial cases), disclosure rules, fee reconciliation, day-unit safety, partial-document integrity, API security, and report validity.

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

---

## ⚠️ Known Limitations

- Irregular schedules need the schedule printed in a recognised shape (month rows, month ranges, or dated rows with one amount each) or entered in the editor; multi-column amortisation tables are refused as ambiguous rather than guessed.
- OCR is verified on synthetic scans/photos (scan, tilted photo, sideways photo, PNG of a schedule); real-world photos can still misread digits — that is why OCR figures are flagged and the APR carries a check-the-document warning. Field labels are matched in English; Hindi-language KFS text is OCR'd but not yet parsed into fields.
- Ollama model absent here: the live-AI path is tested via mocks/error branches only.
- DLA directory matching intentionally omitted (no free legal snapshot).
- Missing field ≠ non-compliance; paper checks are not proof of compliance.
- **KFSGuard is not RBI-certified and does not guarantee legal compliance.**
- 7 moderate npm audit findings (eslint dev-only transitives; no safe fix; not shipped).

---

## 🗺️ Roadmap (proposed, not implemented)

- [ ] Live Ollama extraction with a real local model
- [x] Tesseract OCR for scanned PDFs and phone photos (eng + hin)
- [x] Dated-cashflow engine for irregular schedules and later one-off charges
- [ ] Hindi-label field parsing; multi-column amortisation-table reading
- [ ] Official RBI DLA directory integration
- [ ] More Indian languages

---

<div align="center">

Built for borrowers who deserve to understand their loan before signing it. Prototype for GIFT FutureLab Grand Challenge 2026–27.

</div>
