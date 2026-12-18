"""KFSGuard FastAPI backend. Local-only, no external calls, no permanent storage."""
from __future__ import annotations
import io, logging, math
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response
from pydantic import BaseModel, field_validator

from backend.finance import calculate_kfs_apr, calculate_kfs_apr_full, AprError
from backend.extraction import extract_fields, tesseract_status, ollama_status, ai_assist
from backend.analysis import _analyze_fields, _clean_fields

log = logging.getLogger("kfsguard")
logging.basicConfig(level=logging.INFO)
app = FastAPI(title="KFSGuard", version="0.3.2")
import os as _os
# Local dev origins + any extra origins for a hosted frontend (comma-separated env var),
# plus the project's own Vercel URLs (production and preview deployments).
_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:3100", "http://127.0.0.1:3100"] + \
    [o.strip().rstrip("/") for o in _os.environ.get("KFSGUARD_ALLOWED_ORIGINS", "").split(",") if o.strip()]
# Exact production origin, plus preview deployments of THIS Vercel account only. The old pattern
# 'kfsguard-adhipatya(-...)?.vercel.app' also matched a project any other account could name
# 'kfsguard-adhipatya-anything', which would then have been allowed to read API responses.
app.add_middleware(CORSMiddleware, allow_origins=_ORIGINS + ["https://kfsguard-adhipatya.vercel.app"],
                   allow_origin_regex=r"https://kfsguard-adhipatya-[a-z0-9]+-adhipatya3552s-projects\.vercel\.app",
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

# Uploads are capped while streaming; JSON bodies (/recalculate, /report_json) are capped here so a
# huge request cannot exhaust memory before validation runs.
MAX_BODY = 12 * 1024 * 1024


@app.middleware("http")
async def _limit_body(request, call_next):
    size = request.headers.get("content-length")
    if size is not None and (not size.isdigit() or int(size) > MAX_BODY):
        return Response("Request too large (limit 12 MB).", status_code=413)
    return await call_next(request)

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
    fields, failed = _clean_fields(inp.fields)
    ai_status = {"attempted": False, "available": ollama_status()["available"], "reason": "manual recalculation"}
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
    # ReportLab has no per-glyph font fallback, so ONE font must cover both English and
    # Devanagari. A Devanagari-only font (e.g. Noto Sans Devanagari) renders every English
    # word invisible - that shipped once on Linux. Each candidate is verified for both scripts.
    candidates = [("C:/Windows/Fonts/mangal.ttf", "Mangal"), ("C:/Windows/Fonts/mangalb.ttf", "Mangal-Bold"),
                  ("C:/Windows/Fonts/Nirmala.ttf", "Nirmala"), ("C:/Windows/Fonts/NirmalaB.ttf", "Nirmala-Bold"),
                  # Linux (Docker/Render): GNU FreeFont covers Latin + Devanagari (fonts-freefont-ttf)
                  ("/usr/share/fonts/truetype/freefont/FreeSans.ttf", "FreeSans"),
                  ("/usr/share/fonts/truetype/freefont/FreeSansBold.ttf", "FreeSans-Bold")]

    def _covers_both(tt) -> bool:
        cmap = getattr(getattr(tt, "face", None), "charToGlyph", {}) or {}
        return all(ord(c) in cmap for c in "Aa1क")

    try:
        for path, name in candidates:
            if os.path.isfile(path) and name not in pdfmetrics.getRegisteredFontNames():
                try:
                    tt = TTFont(name, path)
                    if _covers_both(tt):
                        pdfmetrics.registerFont(tt)
                    else:
                        log.warning("font %s skipped: lacks Latin or Devanagari glyphs", name)
                except Exception as e:
                    log.warning("font register failed %s: %s", path, str(e)[:120])
        reg = pdfmetrics.getRegisteredFontNames()
        for normal, bold in (("Nirmala", "Nirmala-Bold"), ("Mangal", "Mangal-Bold"), ("FreeSans", "FreeSans-Bold")):
            if normal in reg:
                font_normal, font_bold = normal, (bold if bold in reg else normal)
                break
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
        return Paragraph(_esc(str(t)), cell_bold if bold else cell_style)
    rows = [[cell("Item", True), cell("Value", True)],
            [cell("File"), cell((filename or "")[:60])],
            [cell("Lender"), cell(str(gv("lender_name") or "—"))],
            [cell("Sanctioned Rs"), cell(str(gv("sanctioned_amount") or "—"))],
            [cell("Net disbursed Rs"), cell(str(gv("net_disbursed_amount") or "—"))],
            [cell("EMI Rs x months"), cell(f"{gv('emi_amount') or '—'} x {gv('num_instalments') or '—'}")],
            [cell("APR method"), cell("Dated repayment schedule (irregular)" if calc.get("method") == "dated_schedule"
                                      else "Equal monthly EMIs")],
            [cell("Fees (processing / other / third-party)"), cell(f"{gv('processing_fee')} / {gv('other_charges_re')} / {gv('third_party_charges')}")],
            [cell("Disclosed APR %"), cell(str(gv("disclosed_apr") or "—"))],
            [cell("Independent APR nominal (RBI Annex B) %"), cell(str(calc.get("nominal_apr_pct", "N/A")))],
            [cell("Effective equivalent (info) %"), cell(str(calc.get("effective_apr_pct", "N/A")))],
            [cell("Total repayments minus net (schedule) Rs" if calc.get("method") == "dated_schedule"
                  else "EMI-total minus net (excl. outside-EMI payments) Rs"), cell(str(calc.get("emi_total_minus_net", "N/A")))],
            [cell("Difference vs disclosed (pp)"), cell(str(calc.get("apr_difference_pp", "N/A")))],
            [cell("AI stage"), cell(ai_txt)]]
    t = Table(rows, colWidths=[250, 265], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b1e3a")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9),
                           ("FONTNAME", (0, 0), (-1, -1), font_normal),
                           ("FONTNAME", (0, 0), (-1, 0), font_bold)]))
    story += [t, Spacer(1, 12)]
    if res.get("calculation_warning"):
        from xml.sax.saxutils import escape as _xw
        story += [Paragraph(f"<b>Warning:</b> {_xw(str(res['calculation_warning']))}", styles["Normal"]), Spacer(1, 12)]
    pays = calc.get("schedule_payments") or []
    if pays:
        story.append(Paragraph(f"Repayment schedule used for APR ({len(pays)} payments)", styles["Heading2"]))
        srows = [[cell("#", True), cell("When", True), cell("Amount Rs", True), cell("Type", True)]]
        for i, p in enumerate(pays[:120], 1):
            srows.append([cell(i), cell(p.get("when", "")), cell(f"{p.get('amount', 0):,.2f}"), cell(p.get("kind", ""))])
        st_ = Table(srows, colWidths=[30, 185, 150, 150], repeatRows=1)
        st_.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0"))]))
        story += [st_] + ([Paragraph(f"... {len(pays) - 120} more rows omitted from print.", styles["Normal"])] if len(pays) > 120 else []) + [Spacer(1, 12)]
    story.append(Paragraph("Disclosure checklist", styles["Heading2"]))
    from xml.sax.saxutils import escape as _x
    for d in res["disclosures"]:
        story.append(Paragraph(f"<b>[{_x(str(d['status']))}] {_x(str(d['rule']))}</b><br/>{_x(str(d['detail']))}<br/><i>{_x(str(d['source']))}</i>", styles["Normal"]))
        story.append(Spacer(1, 6))
    story += [Paragraph("Explanation", styles["Heading2"]),
              Paragraph(_x((res["explanation_hi"] if lang == "hi" else res["explanation_en"]) or "").replace("\n", "<br/>"), styles["Normal"]),
              Spacer(1, 12),
              Paragraph("Limitations: analysis of supplied data only. Equal-monthly EMIs or a dated schedule supplied/confirmed by the user. EMI-total-minus-net excludes outside-EMI payments. Missing field != non-compliance. Verify lender at cms.rbi.org.in / sachet / 1930. Not RBI-approved/certified.", styles["Normal"]),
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
    fields, failed = _clean_fields(inp.fields)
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


SAMPLE_TYPES = (".pdf", ".jpg", ".jpeg", ".png")


def _sample_mime(name: str) -> str:
    return {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}[name.lower().rsplit(".", 1)[-1]]


@app.get("/samples")
def samples():
    import os
    d = os.path.join(os.path.dirname(__file__), "samples")
    if not os.path.isdir(d):
        return {"samples": []}
    return {"samples": sorted([f for f in os.listdir(d) if f.lower().endswith(SAMPLE_TYPES)])}


@app.get("/sample/{name}")
def get_sample(name: str):
    import os
    if "/" in name or "\\" in name or ".." in name or not name.lower().endswith(SAMPLE_TYPES):
        raise HTTPException(400, "Invalid sample name")
    p = os.path.join(os.path.dirname(__file__), "samples", name)
    if not os.path.isfile(p):
        raise HTTPException(404, "Sample not found")
    with open(p, "rb") as f:
        data = f.read()
    return Response(content=data, media_type=_sample_mime(name),
                    headers={"Content-Disposition": f'inline; filename="{name}"',
                             "X-Synthetic-Demo": "true - fictional data, not a real loan"})
