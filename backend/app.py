"""KFSGuard FastAPI backend. Local-only, no external calls, no permanent storage."""
from __future__ import annotations
import io, logging, math
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response
from pydantic import BaseModel, field_validator

from backend.finance import calculate_kfs_apr, calculate_kfs_apr_full, AprError
from backend.extraction import extract_fields, tesseract_status, ollama_status, ai_assist
from backend.disclosure import check_disclosures
from backend.explain import build_explanation, CLARIFICATION_TEMPLATE

log = logging.getLogger("kfsguard")
logging.basicConfig(level=logging.INFO)
app = FastAPI(title="KFSGuard", version="0.3.2")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000",
                   "http://localhost:3100", "http://127.0.0.1:3100"],
                   allow_methods=["*"], allow_headers=["*"])

ALLOWED = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_MB = 10
MAX_BYTES = MAX_MB * 1024 * 1024


class CalcIn(BaseModel):
    net_disbursed: float | None = None
    emi: float | None = None
    n: int | None = None
    sanctioned: float | None = None
    disclosed_apr: float | None = None
    upfront_separate: float = 0.0
    monthly_extra: float = 0.0

    @field_validator("n", mode="before")
    @classmethod
    def _strict_n(cls, v):
        if v is None:
            return v
        if isinstance(v, bool):
            raise ValueError("instalment count must be a positive integer")
        if isinstance(v, float):
            if math.isnan(v) or math.isinf(v) or not v.is_integer():
                raise ValueError(f"fractional instalment count {v} rejected")
            return int(v)
        return v


class RecalcIn(BaseModel):
    fields: dict
    is_digital_loan: bool = True
    upfront_separate: float = 0.0
    monthly_extra: float = 0.0
    acknowledge_partial: bool = False


class ReportIn(BaseModel):
    fields: dict
    is_digital_loan: bool = True
    lang: str = "en"
    upfront_separate: float = 0.0
    monthly_extra: float = 0.0
    acknowledge_partial: bool = False

    @field_validator("lang", mode="before")
    @classmethod
    def _lang(cls, v):
        return "hi" if str(v).lower().startswith("hi") else "en"


async def _read_limited(file: UploadFile) -> bytes:
    """Stream upload with hard cap enforced DURING read (no unbounded buffering)."""
    buf = io.BytesIO()
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_BYTES:
            raise HTTPException(400, f"File over {MAX_MB} MB (limit enforced while reading)")
        buf.write(chunk)
    return buf.getvalue()


def _sniff(filename: str, data: bytes) -> None:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED:
        raise HTTPException(400, "Only PDF/JPG/JPEG/PNG supported")
    if not data:
        raise HTTPException(400, "Empty file")
    if ext == ".pdf" and data[:4] != b"%PDF":
        raise HTTPException(400, "File content is not a PDF (extension spoof rejected)")
    if ext in (".jpg", ".jpeg") and data[:2] != b"\xff\xd8":
        raise HTTPException(400, "File content is not a JPEG (extension spoof rejected)")
    if ext == ".png" and data[:4] != b"\x89PNG":
        raise HTTPException(400, "File content is not a PNG (extension spoof rejected)")


@app.get("/health")
def health():
    ts = tesseract_status()
    ol = ollama_status()
    return {"ok": True, "service": "KFSGuard", "version": "0.3.2",
            "tesseract": {"available": bool(ts.get("exe")), "langs": ts.get("langs", []), "hint": ts.get("hint", "")},
            "ollama": {"available": bool(ol.get("available")), "models": ol.get("models", []),
                       "hint": ol.get("hint", "") if not ol.get("available") else "ready for optional assist"}}


def _strict_n(v):
    if v is None:
        return None
    if isinstance(v, bool):
        raise AprError("REFUSED: instalment count must be a positive integer.")
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v) or not v.is_integer():
            raise AprError(f"REFUSED: fractional instalment count {v}.")
        return int(v)
    if isinstance(v, int):
        if v <= 0:
            raise AprError("REFUSED: instalment count must be positive.")
        return v
    raise AprError("REFUSED: instalment count must be a positive integer.")


def _calc_from_fields(fields: dict, upfront_separate: float = 0.0, monthly_extra: float = 0.0,
                       allow_partial: bool = False, failed_pages: list | None = None):
    gv = lambda k: (fields.get(k) or {}).get("value")
    gst = lambda k: (fields.get(k) or {}).get("status")
    calc, err, warn = None, None, None
    try:
        # 0. Partial-document safety: failed pages may hide material figures
        if failed_pages and not allow_partial:
            err = (f"REFUSED: pages {failed_pages} could not be processed. The document is INCOMPLETE - "
                   "an unprocessed page may contain fees or schedule changes. Reprocess or tick "
 "'I accept partial-document risk' to continue with manual review.")
            return None, err, None
        # 1. Unconfirmed AI financials block definitive APR (net/emi/n/sanctioned/fees/disclosed)
        unconf = [k for k in ("net_disbursed_amount", "emi_amount", "num_instalments",
                              "sanctioned_amount", "processing_fee", "other_charges_re",
                              "third_party_charges", "disclosed_apr")
                  if gst(k) == "found-ai" and not (fields.get(k) or {}).get("confirmed")]
        if unconf:
            err = (f"REFUSED: essential inputs {unconf} are AI-suggested and UNCONFIRMED. "
                   "Confirm or correct them before APR can be calculated.")
            return None, err, None
        net, emi, n_raw = gv("net_disbursed_amount"), gv("emi_amount"), gv("num_instalments")
        if net is None or emi is None or n_raw is None:
            err = "REFUSED: incomplete schedule - net amount, EMI and instalment count required. Enter missing values manually."
            return None, err, None
        n = _strict_n(float(n_raw) if isinstance(n_raw, float) else n_raw)
        # 2. Fee-timing gate: every material fee must be accounted for or explicitly excluded by refusal
        FEE_KEYS = ("processing_fee", "third_party_charges", "other_charges_re")
        fees = {k: (fields.get(k) or {}) for k in FEE_KEYS}
        pos = {k: f for k, f in fees.items() if isinstance(f.get("value"), (int, float)) and not isinstance(f.get("value"), bool) and f["value"] > 0}
        # Duplicate-source check: same evidence text in two fee fields = one charge
        # counted twice. Same AMOUNT in different evidence is genuine - never dedupe on amount.
        seen: dict = {}
        import re as _re
        def _norm_ev(t):
            return _re.sub(r"\s+", " ", (t or "").lower().replace(",", ""))
        for k, f in pos.items():
            ev = (f.get("evidence") or "").strip().lower()
            if ev:
                if ev in seen:
                    err = (f"REFUSED: possible double-count - '{k}' and '{seen[ev]}' cite the same source text "
                           f"({ev[:100]}). Confirm whether this is one charge or two, then correct the fields.")
                    return None, err, None
                seen[ev] = k
        # Overlapping (not identical) evidence for the SAME amount: e.g. one field cites
        # 'Processing fee Rs 1000 deducted upfront' and another cites 'Rs 1000 deducted
        # upfront'. When overlap cannot be resolved safely, refuse rather than double-count.
        # Different amounts are never merged (no dedup by amount alone).
        keys = list(pos.keys())
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                fi, fj = pos[keys[i]], pos[keys[j]]
                if fi["value"] != fj["value"]:
                    continue
                ni, nj = _norm_ev(fi.get("evidence")), _norm_ev(fj.get("evidence"))
                if ni and nj and ni != nj and (ni in nj or nj in ni):
                    err = (f"REFUSED: possible double-count - '{keys[i]}' and '{keys[j]}' have overlapping "
                           f"source evidence. If these are two genuine charges, make their source evidence distinct; "
                           "otherwise keep only one. Manual clarification required.")
                    return None, err, None
        later = [k for k, f in pos.items() if f.get("timing") == "later_oneoff"]
        if later:
            err = (f"REFUSED: {later} is a later one-off charge the fixed equal-monthly model cannot place. "
                   "Provide its exact payment date/amount for a dated-cashflow calculation, or remove it. Not ignored.")
            return None, err, None
        unknown = [k for k, f in pos.items() if f.get("timing", "unknown") == "unknown"]
        if unknown:
            tot = sum(pos[k]["value"] for k in unknown)
            err = (f"REFUSED: Rs {tot:.0f} in disclosed fees ({', '.join(unknown)}) has UNKNOWN payment timing. "
                   "A definitive APR would silently exclude material cost. Clarify each charge as deducted upfront, "
                   "paid separately at signing, recurring monthly, or later one-off - then recalculate.")
            return None, err, None
        separate = [k for k, f in pos.items() if f.get("timing") == "paid_separately"]
        recur = [k for k, f in pos.items() if f.get("timing") == "recurring"]
        if separate:
            need = round(sum(pos[k]["value"] for k in separate), 2)
            got = round(float(upfront_separate or 0.0), 2)
            if abs(need - got) > 0.01:
                err = (f"REFUSED: separately-paid fees total Rs {need:.2f} ({', '.join(separate)}) but the cashflow input "
                       f"is Rs {got:.2f}. Partial, excessive or duplicate inclusion changes APR - enter the exact total.")
                return None, err, None
        if recur:
            need = round(sum(pos[k]["value"] for k in recur), 2)
            got = round(float(monthly_extra or 0.0), 2)
            if abs(need - got) > 0.01:
                err = (f"REFUSED: recurring charges total Rs {need:.2f} ({', '.join(recur)}) but the monthly-extra input "
                       f"is Rs {got:.2f}. Enter the exact per-EMI total.")
                return None, err, None
        # 3. Deducted-upfront cross-check: net must reflect the deduction
        sanc = gv("sanctioned_amount")
        ded = sum(pos[k]["value"] for k, f in pos.items() if f.get("timing") == "deducted_upfront")
        if sanc is not None and net is not None and ded:
            gap = float(sanc) - float(net)
            if abs(gap) < 0.01:
                err = (f"REFUSED: fees marked deducted-upfront (Rs {ded:.0f}) but net equals sanctioned. "
                       "Net should be lower - confirm amounts before any APR is shown.")
                return None, err, None
            if abs(gap - ded) > max(1.0, 0.05 * ded):
                err = (f"REFUSED: deducted-upfront fees total Rs {ded:.0f} but sanctioned-minus-net is Rs {gap:.0f} "
                       "(material discrepancy). Confirm which charges were actually deducted before trusting APR.")
                return None, err, None
            if abs(gap - ded) > 0.01:
                warn = (f"Deducted-upfront fees Rs {ded:.0f} vs sanctioned-net gap Rs {gap:.0f}: minor rounding-level "
                        "difference, APR computed on net as stated. ")
        fn = calculate_kfs_apr_full if (upfront_separate or monthly_extra) else calculate_kfs_apr
        r = fn(float(net), float(emi), n,
               **({"upfront_separate": float(upfront_separate), "monthly_extra": float(monthly_extra)} if (upfront_separate or monthly_extra) else {}),
               sanctioned=float(sanc) if sanc is not None else None)
        calc = {"monthly_rate_pct": round(r.monthly_rate * 100, 4),
                "nominal_apr_pct": round(r.nominal_apr * 100, 3),
                "effective_apr_pct": round(r.effective_apr * 100, 3),
                "total_repayable": round(r.total_repayable, 2),
                "emi_total_minus_net": round(r.total_interest_and_charges, 2),
                "scope": "Fixed equal-monthly repayments (RBI Annex B: monthly IRR x 12). Effective is informational.",
                "excluded_note": r.excluded_note}
        if gv("disclosed_apr") is not None:
            calc["apr_difference_pp"] = round(calc["nominal_apr_pct"] - float(gv("disclosed_apr")), 3)
    except AprError as e:
        err = str(e)
    except Exception as e:
        err = f"Calculation error: {e}. Manual review required."
    return calc, err, warn


def _full_text(fields: dict) -> str:
    parts = []
    for f in fields.values():
        if isinstance(f, dict):
            for k in ("evidence", "context", "raw"):
                if f.get(k):
                    parts.append(str(f[k]))
    return "\n".join(parts)


def _analyze_fields(fields: dict, is_digital_loan: bool, upfront_separate=0.0, monthly_extra=0.0,
                    ai_status=None, failed_pages: list | None = None, allow_partial: bool = False):
    calc, err, warn = _calc_from_fields(fields, upfront_separate, monthly_extra,
                                        allow_partial=allow_partial, failed_pages=failed_pages)
    if failed_pages and allow_partial and not warn:
        warn = (f"Partial document accepted by user: pages {failed_pages} unprocessed. APR may miss figures - manual review required.")
    checks = check_disclosures(fields, is_digital_loan)
    return {"fields": fields, "calculation": calc, "calculation_error": err, "calculation_warning": warn,
            "ai": ai_status or {"attempted": False, "available": False, "reason": "not requested"},
            "disclosures": checks,
            "explanation_en": build_explanation(fields, calc, checks, "en"),
            "explanation_hi": build_explanation(fields, calc, checks, "hi"),
            "clarification_letter": CLARIFICATION_TEMPLATE.format(
                proposal=(fields.get("kfs_proposal_no") or {}).get("value") or "[proposal no]"),
            "disclaimer": "Document-analysis only. Not RBI-approved/certified. Missing field != non-compliance. Verify at cms.rbi.org.in / sachet / 1930. Not legal advice."}


@app.post("/extract")
async def extract(file: UploadFile = File(...)):
    data = await _read_limited(file)
    log.info("extract request: name_len=%d size=%d", len(file.filename or ""), len(data))
    _sniff(file.filename or "doc.pdf", data)
    try:
        fields = extract_fields(file.filename or "doc.pdf", data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    pages = fields.pop("_pages", [])
    fields.pop("_full_text", None)
    return {"fields": fields, "pages": pages,
            "ocr_note": "Pages tracked individually; failed pages must be reviewed manually."}


@app.post("/calculate")
def calculate(inp: CalcIn):
    try:
        fn = calculate_kfs_apr_full if (inp.upfront_separate or inp.monthly_extra) else calculate_kfs_apr
        kw = {} if not (inp.upfront_separate or inp.monthly_extra) else {
            "upfront_separate": inp.upfront_separate, "monthly_extra": inp.monthly_extra}
        r = fn(inp.net_disbursed, inp.emi, inp.n, sanctioned=inp.sanctioned, **kw)
    except AprError as e:
        raise HTTPException(422, str(e))
    out = {"monthly_rate_pct": round(r.monthly_rate * 100, 4),
           "nominal_apr_pct": round(r.nominal_apr * 100, 3),
           "effective_apr_pct": round(r.effective_apr * 100, 3),
           "total_repayable": round(r.total_repayable, 2),
           "emi_total_minus_net": round(r.total_interest_and_charges, 2),
           "scope": "Fixed equal-monthly repayments (RBI Annex B: monthly IRR x 12). Effective is informational.",
           "excluded_note": r.excluded_note}
    if inp.disclosed_apr is not None:
        out["apr_difference_pp"] = round(out["nominal_apr_pct"] - inp.disclosed_apr, 3)
    return out


@app.post("/analyze")
async def analyze(file: UploadFile = File(...), is_digital_loan: bool = True, use_ai: bool = False):
    data = await _read_limited(file)
    log.info("analyze request: size=%d digital=%s ai=%s", len(data), is_digital_loan, use_ai)
    _sniff(file.filename or "doc.pdf", data)
    try:
        fields = extract_fields(file.filename or "doc.pdf", data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    pages = fields.pop("_pages", [])
    full_text = fields.pop("_full_text", "")
    ai_status: dict = {"attempted": False, "available": ollama_status()["available"],
                       "reason": "AI assist off by default; pass use_ai=true to attempt"}
    if use_ai:
        fields, ai_status = ai_assist(fields, full_text, pages)
    res = _analyze_fields(fields, is_digital_loan, ai_status=ai_status,
                          failed_pages=[p["page"] for p in pages if p.get("mode") == "failed"])
    res["pages"] = pages
    failed = [p["page"] for p in pages if p.get("mode") == "failed"]
    res["ocr_warning"] = (f"Pages failed processing: {failed}. Analysis may be incomplete; review manually."
                          if failed else None)
    # Honest AI label
    res["ai_label"] = ("AI-assisted extraction (validated, review required)" if ai_status.get("filled")
                       else "Deterministic extraction only (AI unavailable or not needed)")
    return res


@app.post("/recalculate")
def recalculate(inp: RecalcIn):
    fields = inp.fields or {}
    ai_status = {"attempted": False, "available": ollama_status()["available"], "reason": "manual recalculation"}
    failed = [p.get("page") for p in fields.pop("_pages", []) if isinstance(p, dict) and p.get("mode") == "failed"] if isinstance(fields.get("_pages"), list) else []
    fields.pop("_full_text", None)
    return _analyze_fields(fields, inp.is_digital_loan, inp.upfront_separate, inp.monthly_extra, ai_status,
                           failed_pages=failed, allow_partial=inp.acknowledge_partial)


def _report_pdf(fields: dict, res: dict, lang: str, filename: str, failed_pages: list | None = None) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import os
    # Devanagari: Mangal ships with Windows (Devanagari coverage); Nirmala if present.
    # System/OFL fonts only - nothing bundled or distributed. Subset embedded by ReportLab.
    font_normal, font_bold = "Helvetica", "Helvetica-Bold"
    candidates = [("C:/Windows/Fonts/mangal.ttf", "Mangal"), ("C:/Windows/Fonts/mangalb.ttf", "Mangal-Bold"),
                  ("C:/Windows/Fonts/Nirmala.ttf", "Nirmala"), ("C:/Windows/Fonts/NirmalaB.ttf", "Nirmala-Bold")]
    try:
        for path, name in candidates:
            if os.path.isfile(path) and name not in pdfmetrics.getRegisteredFontNames():
                try:
                    pdfmetrics.registerFont(TTFont(name, path))
                except Exception as e:
                    log.warning("font register failed %s: %s", path, str(e)[:120])
        if "Nirmala" in pdfmetrics.getRegisteredFontNames():
            font_normal = "Nirmala"
            font_bold = "Nirmala-Bold" if "Nirmala-Bold" in pdfmetrics.getRegisteredFontNames() else "Nirmala"
        elif "Mangal-Bold" in pdfmetrics.getRegisteredFontNames():
            font_normal, font_bold = "Mangal", "Mangal-Bold"
        elif "Mangal" in pdfmetrics.getRegisteredFontNames():
            font_normal, font_bold = "Mangal", "Mangal"
    except Exception as e:
        log.warning("devanagari font register failed: %s", str(e)[:120])
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    for st in ("Normal", "Title", "Heading2"):
        styles[st].fontName = font_bold if st != "Normal" else font_normal
        styles[st].leading = 13
    cell_style = styles["Normal"].__class__("Cell", parent=styles["Normal"])
    cell_style.fontName = font_normal
    cell_style.fontSize = 9
    cell_style.leading = 11
    cell_bold = styles["Normal"].__class__("CellB", parent=styles["Normal"])
    cell_bold.fontName = font_bold
    cell_bold.fontSize = 9
    cell_bold.leading = 11
    story = [Paragraph("KFSGuard Loan Transparency Report", styles["Title"]),
             Paragraph("SYNTHETIC DEMO where marked. Document-analysis only; not legal advice.", styles["Normal"]),
             Spacer(1, 12)]
    if failed_pages:
        story.append(Paragraph(
            f"<b>PROVISIONAL - PARTIAL DOCUMENT:</b> pages {failed_pages} FAILED processing (OCR unavailable or unreadable) and are excluded. "
            "Figures below may miss material information. Reprocess or confirm manually before relying on this report.",
            styles["Normal"]))
        story.append(Spacer(1, 12))
    gv = lambda k: (fields.get(k) or {}).get("value")
    calc = res.get("calculation") or {}
    ai_txt = str((res.get("ai") or {}).get("filled") or res.get("ai_label", "") or "—")[:120]
    def cell(t, bold=False):
        from xml.sax.saxutils import escape as _esc
        return Paragraph(_esc(t), cell_bold if bold else cell_style)
    rows = [[cell("Item", True), cell("Value", True)],
            [cell("File"), cell((filename or "")[:60])],
            [cell("Lender"), cell(str(gv("lender_name") or "—"))],
            [cell("Sanctioned Rs"), cell(str(gv("sanctioned_amount") or "—"))],
            [cell("Net disbursed Rs"), cell(str(gv("net_disbursed_amount") or "—"))],
            [cell("EMI Rs x months"), cell(f"{gv('emi_amount') or '—'} x {gv('num_instalments') or '—'}")],
            [cell("Fees (processing / other / third-party)"), cell(f"{gv('processing_fee')} / {gv('other_charges_re')} / {gv('third_party_charges')}")],
            [cell("Disclosed APR %"), cell(str(gv("disclosed_apr") or "—"))],
            [cell("Independent APR nominal (RBI Annex B) %"), cell(str(calc.get("nominal_apr_pct", "N/A")))],
            [cell("Effective equivalent (info) %"), cell(str(calc.get("effective_apr_pct", "N/A")))],
            [cell("EMI-total minus net (excl. outside-EMI payments) Rs"), cell(str(calc.get("emi_total_minus_net", "N/A")))],
            [cell("Difference vs disclosed (pp)"), cell(str(calc.get("apr_difference_pp", "N/A")))],
            [cell("AI stage"), cell(ai_txt)]]
    t = Table(rows, colWidths=[250, 265], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b1e3a")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9),
                           ("FONTNAME", (0, 0), (-1, -1), font_normal),
                           ("FONTNAME", (0, 0), (-1, 0), font_bold)]))
    story += [t, Spacer(1, 12), Paragraph("Disclosure checklist", styles["Heading2"])]
    for d in res["disclosures"]:
        story.append(Paragraph(f"<b>[{d['status']}] {d['rule']}</b><br/>{d['detail']}<br/><i>{d['source']}</i>", styles["Normal"]))
        story.append(Spacer(1, 6))
    story += [Paragraph("Explanation", styles["Heading2"]),
              Paragraph(((res["explanation_hi"] if lang == "hi" else res["explanation_en"]) or "").replace("\n", "<br/>"), styles["Normal"]),
              Spacer(1, 12),
              Paragraph("Limitations: analysis of supplied data only. Fixed equal-monthly scope. EMI-total-minus-net excludes outside-EMI payments. Missing field != non-compliance. Verify lender at cms.rbi.org.in / sachet / 1930. Not RBI-approved/certified.", styles["Normal"]),
              Paragraph(f"Font: {font_normal} (Devanagari-capable)" if font_normal != "Helvetica" else "Font: Helvetica (no Devanagari; Hindi may not render - install Nirmala/Noto)", styles["Normal"])]
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


@app.post("/report")
async def report(file: UploadFile = File(...), lang: str = Query("en")):
    """Legacy file-based report (re-analyzes upload). Prefer /report_json for edited data."""
    data = await _read_limited(file)
    _sniff(file.filename or "doc.pdf", data)
    try:
        fields = extract_fields(file.filename or "doc.pdf", data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    fields.pop("_pages", None)
    fields.pop("_full_text", None)
    res = _analyze_fields(fields, True)
    pdf = _report_pdf(fields, res, "hi" if str(lang).lower().startswith("hi") else "en", file.filename or "doc.pdf")
    return StreamingResponse(io.BytesIO(pdf), media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=KFSGuard-report.pdf"})


@app.post("/report_json")
def report_json(inp: ReportIn):
    """Validated report from CURRENT data (incl. user corrections). Server recalculates APR; never trusts client math."""
    fields = inp.fields or {}
    failed = [p.get("page") for p in fields.pop("_pages", []) if isinstance(p, dict) and p.get("mode") == "failed"]
    fields.pop("_full_text", None)
    ai_fields = [k for k, f in fields.items() if isinstance(f, dict) and f.get("status") == "found-ai"]
    if ai_fields:
        ai_status = {"attempted": True, "available": True, "filled": ai_fields,
                     "reason": "report includes AI-suggested fields; confirm them before relying on this report"}
    else:
        ai_status = {"attempted": False, "available": False, "reason": "validated report data"}
    res = _analyze_fields(fields, inp.is_digital_loan, inp.upfront_separate, inp.monthly_extra, ai_status,
                          failed_pages=failed, allow_partial=inp.acknowledge_partial)
    if res["calculation"] is None:
        raise HTTPException(422, res["calculation_error"] or "Cannot generate report without a valid APR")
    pdf = _report_pdf(fields, res, inp.lang, "kfsguard-validated-data.pdf", failed_pages=failed)
    return StreamingResponse(io.BytesIO(pdf), media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=KFSGuard-report.pdf"})


@app.get("/samples")
def samples():
    import os
    d = os.path.join(os.path.dirname(__file__), "samples")
    if not os.path.isdir(d):
        return {"samples": []}
    return {"samples": sorted([f for f in os.listdir(d) if f.lower().endswith(".pdf")])}


@app.get("/sample/{name}")
def get_sample(name: str):
    import os
    if "/" in name or "\\" in name or not name.lower().endswith(".pdf"):
        raise HTTPException(400, "Invalid sample name")
    p = os.path.join(os.path.dirname(__file__), "samples", name)
    if not os.path.isfile(p):
        raise HTTPException(404, "Sample not found")
    with open(p, "rb") as f:
        data = f.read()
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{name}"',
                             "X-Synthetic-Demo": "true - fictional data, not a real loan"})
