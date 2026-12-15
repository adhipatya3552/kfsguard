"""Document intelligence: PyMuPDF text + per-page regex, Tesseract OCR, optional Ollama assist.
No invented values: missing stays None. Zero is a valid present value.
AI only fills missing/uncertain fields with evidence validated against source text.
"""
from __future__ import annotations
import re, io

# A number must start with a digit: a bare "," in "principal, in case" is not an amount.
NUM = r"(\d[\d,]*(?:\.\d+)?)"


def _page_lines(page) -> str:
    """Page text rebuilt by position, top to bottom and left to right, exactly as the browser
    reader does (layoutText in frontend/local/reader.mjs). get_text("text") puts every table cell
    on its own line, and file order is not reading order: lenders often print the figures onto a
    ready-made KFS form as a separate layer, so in file order every value follows every label."""
    words = sorted((page.get_text("words", sort=False) or []), key=lambda w: (round(w[3], 1), w[0]))
    lines: list[dict] = []
    for x0, y0, x1, y1, word, *_ in words:
        h = max(y1 - y0, 1.0)
        line = lines[-1] if lines else None
        # Same row when baselines are within half the taller text (a figure printed slightly off its label).
        if line and abs(line["y"] - y1) <= max(2.0, max(line["h"], h) * 0.5):
            line["w"].append((x0, y1, h, word))
        else:
            lines.append({"y": y1, "h": h, "w": [(x0, y1, h, word)]})
    out = []
    for line in lines:
        _, ty, th, _ = max(line["w"], key=lambda w: w[2])
        # Drop footnote markers: 1-2 digit tokens much smaller than the row's text and raised above it.
        kept = [w for w in line["w"] if not (re.fullmatch(r"[\d*†‡]{1,2}", w[3]) and w[2] <= th * 0.7 and ty - w[1] >= th * 0.2)]
        if kept:
            out.append(" ".join(w[3] for w in sorted(kept)))
    return "\n".join(out)


def _get_text_pdf(data: bytes) -> tuple[list[tuple[int, str]], list[dict]]:
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf  # type: ignore
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise ValueError("Malformed PDF: cannot be opened. Try re-exporting the document.")
    if getattr(doc, "is_encrypted", False):
        raise ValueError("Encrypted PDF not supported")
    if len(doc) == 0:
        raise ValueError("Empty PDF")
    if len(doc) > 30:
        raise ValueError("Document has more than 30 pages; KFS analysis supports up to 30 pages.")
    pages, info = [], []
    for i, page in enumerate(doc):
        try:
            t = _page_lines(page)
        except Exception:
            t, status = "", "failed"
            pages.append((i + 1, t)); info.append({"page": i + 1, "mode": status})
            continue
        if len(t.strip()) >= 30:
            pages.append((i + 1, t)); info.append({"page": i + 1, "mode": "text"})
        else:
            try:
                t, conf = _ocr_pdf_page(page)
                if len(t.strip()) < 5:
                    raise ValueError("OCR found no readable text on this page")
                pages.append((i + 1, t)); info.append({"page": i + 1, "mode": "scanned-ocr", "ocr_conf": conf})
            except ValueError as e:
                pages.append((i + 1, "")); info.append({"page": i + 1, "mode": "failed", "reason": str(e)[:160]})
    full = "\n".join(t for _, t in pages)
    if len(full.strip()) < 30:
        failed = [p["page"] for p in info if p["mode"] == "failed"]
        raise ValueError("No extractable text" + (f" (pages failed OCR: {failed})." if failed else ".") +
                         " Install Tesseract executable (winget install UB-Mannheim.TesseractOCR) or enter values manually.")
    return pages, info


_TESS_CACHE: dict = {"value": None}
_LOCAL_TESSDATA = __import__("os").path.join(__import__("os").path.dirname(__file__), "tessdata")


def _find_tesseract() -> str | None:
    """TESSERACT_CMD env > PATH > standard Windows install locations. No PATH change needed."""
    import os, shutil
    cands = [os.environ.get("TESSERACT_CMD"), shutil.which("tesseract"),
             r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
             "/usr/bin/tesseract", "/usr/local/bin/tesseract", "/opt/homebrew/bin/tesseract"]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def _tess_config() -> str:
    """Prefer the project-local tessdata (eng+hin, no admin rights needed) when present."""
    import os
    d = os.environ.get("KFSGUARD_TESSDATA") or (_LOCAL_TESSDATA if os.path.isfile(os.path.join(_LOCAL_TESSDATA, "eng.traineddata")) else None)
    if d:
        # Via env, not --tessdata-dir: pytesseract's Windows arg split keeps quote marks in paths.
        os.environ["TESSDATA_PREFIX"] = d
    return ""


def tesseract_status(refresh: bool = False) -> dict:
    if _TESS_CACHE["value"] is not None and not refresh:
        return dict(_TESS_CACHE["value"])
    try:
        import pytesseract  # type: ignore
    except ImportError:
        return {"installed": False, "exe": False, "langs": [],
                "hint": "pip install pytesseract (in .venv) + install Tesseract executable"}
    exe = _find_tesseract()
    if exe:
        pytesseract.pytesseract.tesseract_cmd = exe
    try:
        ver = str(pytesseract.get_tesseract_version())
    except Exception:
        out = {"installed": True, "exe": False, "langs": [],
               "hint": "Tesseract executable not found. Windows: winget install UB-Mannheim.TesseractOCR (no PATH change needed). Needs eng+hin packs."}
        _TESS_CACHE["value"] = out  # cached so a missing exe is not re-probed per page
        return dict(out)
    try:
        _tess_config()
        langs = [l for l in pytesseract.get_languages() if l != "osd"]
    except Exception:
        langs = []
    out = {"installed": True, "exe": True, "path": exe, "version": ver, "langs": langs,
           "hint": "Add Hindi: put hin.traineddata in backend/tessdata." if "hin" not in langs else "eng+hin ready"}
    _TESS_CACHE["value"] = out
    return dict(out)


def _prepare_image(img, info: dict | None = None):
    """Phone photos / scans -> OCR-friendly image: honour EXIF rotation, fix 90/180/270 orientation
    (Tesseract OSD), grayscale, upscale small images, stretch contrast. OSD's detected script is
    written to info['script'] so the caller can pick the OCR language."""
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("L", "RGB"):
        img = img.convert("RGB")
    g = ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=1)

    def _fit(x, lo=1800, hi=4000):
        # Scale on the text axis (width after orientation is fixed); resample only once.
        if x.width < lo:
            return x.resize((lo, int(x.height * lo / x.width)), Image.LANCZOS)
        if x.width > hi:  # bound work on huge camera images
            return x.resize((hi, int(x.height * hi / x.width)), Image.LANCZOS)
        return x
    # 1) orientation + script on a temporary copy; 2) lossless transpose of the real image;
    # 3) only then upscale. (Upscaling sideways and rotating afterwards resampled twice and
    # turned '2496.21' into '2496.24' on a sideways phone photo.)
    try:
        import pytesseract  # type: ignore
        s = 1800 / max(g.size)
        probe = g if s <= 1 else g.resize((int(g.width * s), int(g.height * s)), Image.LANCZOS)
        osd = pytesseract.image_to_osd(probe, config=_tess_config() + " --psm 0", output_type=pytesseract.Output.DICT, timeout=30)
        rot = int(osd.get("rotate", 0) or 0)
        if info is not None:
            info["script"] = str(osd.get("script", "") or "")
            info["script_conf"] = float(osd.get("script_conf", 0) or 0)
        if rot in (90, 180, 270) and float(osd.get("orientation_conf", 0) or 0) >= 2.0:
            g = g.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                             270: Image.Transpose.ROTATE_90}[rot])
            if info is not None:
                info["rotated"] = rot
    except Exception:
        pass  # OSD needs enough text; orientation left as-is
    return _fit(g)


def _ocr_image(img) -> tuple[str, str, float]:
    """Returns (text, lang, mean word confidence 0-100)."""
    st = tesseract_status()
    if not st.get("exe"):
        raise ValueError("OCR required but Tesseract executable not found. " + st.get("hint", ""))
    import pytesseract  # type: ignore
    info: dict = {}
    try:
        g = _prepare_image(img, info)
        # Language by detected script: mixing the Hindi model into Latin pages makes English worse
        # (seen: 'loan' read as '1081'), so Hindi is added only when the page is Devanagari.
        has_hin = "hin" in st.get("langs", [])
        lang = "hin+eng" if (has_hin and info.get("script") == "Devanagari") else "eng"
        cfg = _tess_config() + " --psm 3"
        data = pytesseract.image_to_data(g, lang=lang, config=cfg, output_type=pytesseract.Output.DICT, timeout=90)
    except (pytesseract.TesseractError, RuntimeError, OSError) as e:
        raise ValueError(f"OCR failed: {str(e)[:140]}")
    if lang == "eng" and has_hin and not info.get("script"):
        # Script unknown (too little text for OSD): try Hindi too and keep the more confident read.
        try:
            d2 = pytesseract.image_to_data(g, lang="hin+eng", config=cfg, output_type=pytesseract.Output.DICT, timeout=90)
            c1 = [float(c) for c, w in zip(data["conf"], data["text"]) if str(w).strip() and float(c) >= 0]
            c2 = [float(c) for c, w in zip(d2["conf"], d2["text"]) if str(w).strip() and float(c) >= 0]
            if c2 and (not c1 or sum(c2) / len(c2) > sum(c1) / len(c1) + 5):
                data, lang = d2, "hin+eng"
        except (pytesseract.TesseractError, RuntimeError, OSError):
            pass
    confs = [float(c) for c, w in zip(data["conf"], data["text"]) if str(w).strip() and float(c) >= 0]
    conf = round(sum(confs) / len(confs), 1) if confs else 0.0
    # Rebuild lines in reading order (block, paragraph, line) so label + value stay on one line.
    lines: dict = {}
    for i, w in enumerate(data["text"]):
        if str(w).strip():
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines.setdefault(key, []).append(str(w))
    text = "\n".join(" ".join(ws) for _, ws in sorted(lines.items()))
    return _ocr_clean(text), lang, conf


def _ocr_clean(t: str) -> str:
    """Conservative OCR normalisation. Only unambiguous fixes: never rewrites digits."""
    t = t.replace("\u2014", "-").replace("\u2013", "-")
    t = re.sub(r"\bR[s5][.,]?\s?(?=\d)", "Rs ", t)            # 'R5 50,000' / 'Rs.50,000' -> 'Rs 50,000'
    t = re.sub(r"(?<=\d)\s?,\s?(?=\d{2,3}\b)", ",", t)      # '50 ,000' -> '50,000'
    return t


def _ocr_image_bytes(data: bytes) -> tuple[str, str, float]:
    from PIL import Image, UnidentifiedImageError
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError):
        raise ValueError("Image cannot be opened (corrupt or unsupported). Re-save as JPG/PNG.")
    if img.width * img.height > 60_000_000:
        raise ValueError("Image too large to OCR safely (over 60 megapixels). Resize and retry.")
    return _ocr_image(img)


def _ocr_pdf_page(pymupdf_page, dpi: int = 300) -> tuple[str, float]:
    st = tesseract_status()
    if not st.get("exe"):
        raise ValueError("Scanned page needs OCR but Tesseract executable missing. " + st.get("hint", ""))
    from PIL import Image
    pix = pymupdf_page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    text, _, conf = _ocr_image(img)
    return text, conf


def get_pages(filename: str, data: bytes) -> tuple[list[tuple[int, str]], list[dict]]:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        return _get_text_pdf(data)
    elif lower.endswith((".jpg", ".jpeg", ".png")):
        txt, lang, conf = _get_text_image(data)
        if len(txt.strip()) < 5:
            raise ValueError("Image has no readable text (OCR empty). Retake photo or enter values manually.")
        return [(1, txt)], [{"page": 1, "mode": f"image-ocr({lang})", "ocr_conf": conf}]
    raise ValueError("Only PDF/JPG/JPEG/PNG supported")


def _get_text_image(data: bytes) -> tuple[str, str, float]:
    return _ocr_image_bytes(data)


def _search_pages(pattern: str, pages: list[tuple[int, str]]) -> tuple[str | None, str | None, int | None, str | None]:
    rx = re.compile(pattern, re.IGNORECASE | re.DOTALL)
    for pg, text in pages:
        m = rx.search(text)
        if m:
            val = m.group(1).strip() if m.lastindex else m.group(0).strip()
            # Evidence: prefer the line containing the actual match; value-only fallback second
            line = ""
            for ln in text.splitlines():
                if m.group(0)[:20] in ln:
                    line = ln.strip()[:200]
                    break
            if not line and val:
                for ln in text.splitlines():
                    if val[:15] in ln:
                        line = ln.strip()[:200]
                        break
            ctx = text[max(0, m.start() - 150):m.end() + 150]
            return val, (line or m.group(0).strip()[:200]), pg, ctx[:300]
    return None, None, None, None


def _num(s: str | None) -> float | None:
    if s is None or s == "":
        return None
    try:
        return float(s.replace(",", "").replace("Rs", "").replace("₹", "").strip())
    except Exception:
        return None


def _field(pages, patterns: list[str], num: bool = False):
    for p in patterns:
        v, ev, pg, ctx = _search_pages(p, pages)
        if v is not None and v != "":
            if num and _num(v) is None:
                continue  # matched text that is not a number: try the next label pattern
            # RBI's KFS format labels amounts '(in Rupees)' instead of printing the rupee sign.
            conf = "high" if ("₹" in (ev or "") or "Rs" in (ev or "") or "rupees" in (ev or "").lower()) else "medium"
            return {"value": _num(v) if num else v, "raw": v, "evidence": ev, "context": ctx,
                    "page": pg, "confidence": conf, "status": "found", "needs_review": conf == "medium"}
    return {"value": None, "raw": None, "evidence": None, "context": None, "page": None,
            "confidence": "none", "status": "missing", "needs_review": True}


def _fee_timing(context: str | None) -> str:
    """5-state timing from surrounding words only - never from the amount."""
    if not context:
        return "unknown"
    t = context.lower()
    if "paid separately" in t or "pay separately" in t or "separately at signing" in t:
        return "paid_separately"
    if any(k in t for k in ["deduct", "adjusted against", "net of", "upfront", "up-front"]):
        return "deducted_upfront"
    if any(k in t for k in ["per month", "monthly", "recurring", "every month", "each month"]):
        return "recurring"
    if any(k in t for k in ["after disbursement", "payable later", "on maturity", "at closure",
                            "foreclosure", "penal", "late fee", "bounce", "at the end",
                            "annual", "yearly", "per annum charge"]) or \
            re.search(r"\b(payable|due|charged|collected)\s+(at|in|on|after)\s+(month|year)\s*\d+", t):
        return "later_oneoff"
    return "unknown"


def _fee_timing_for(field: dict) -> str:
    """Timing from the charge's OWN line; if that line is silent, from the immediately following
    line only when it is a continuation (no amount of its own, no other fee label). Never from
    lines above - a neighbouring 'deducted upfront' must not relabel a different charge."""
    ev = field.get("evidence") or ""
    t = _fee_timing(ev)
    if t != "unknown":
        return t
    ctx = field.get("context") or ""
    lines = [l.strip() for l in ctx.splitlines()]
    key = ev.strip()[:40]
    for i, l in enumerate(lines):
        if key and key in l and i + 1 < len(lines):
            nxt = lines[i + 1]
            if nxt and not re.search(r"(rs\.?|₹)\s?\d|\d[\d,]{2,}", nxt, re.I) and \
                    not re.search(r"fee|charge|insurance|premium|amount|rate|apr|emi", nxt, re.I):
                return _fee_timing(nxt)
            break
    return "unknown"


_NUM_TOKEN = re.compile(r"(?<![\d.,])\d[\d,]*(?:\.\d+)?(?![\d.,]*\d)")


def _instalment_table(pages: list[tuple[int, str]]) -> dict:
    """RBI KFS Annex A item 5 is a header row ('Type of instalments | Number of EPIs | EPI (Rs) |
    Commencement of repayment, post sanction') with the values in the row below. Map the numbers
    of the value row to the numeric columns in header order. Returns {} unless the result is sane."""
    cols_rx = {"count": r"(?:numberof|no\.?of|nos\.?of)e[mp]is", "amount": r"e[mp]i\((?:₹|rs\.?|inrupees|in₹|inr)\)",
               "start": r"commencementofrepayment"}
    for pg, text in pages:
        lines = text.splitlines()
        for i, ln in enumerate(lines[:-1]):
            low = re.sub(r"\s+", "", ln.lower())
            pos = {k: m.start() for k, rx in cols_rx.items() if (m := re.search(rx, low))}
            if "count" not in pos or "amount" not in pos:
                continue
            # The browser reader can leave an empty line between the header row and the value row.
            nxt = next((l for l in lines[i + 1:i + 4] if l.strip()), "")
            nums = _NUM_TOKEN.findall(nxt)
            order = sorted(pos, key=pos.get)
            if len(nums) < 2 or len(nums) > len(order):
                return {}
            got = dict(zip(order, nums))
            count, amount = _num(got.get("count")), _num(got.get("amount"))
            if count is None or amount is None or count != int(count) or not 1 <= count <= 600 or amount <= 0:
                return {}
            evidence = f"{ln.strip()} | {nxt.strip()}"[:200]
            ctx = "\n".join(lines[max(0, i - 2):i + 3])[:300]
            # The EPI column is explicitly a rupee column ('EPI (Rs)' / 'EPI (₹)').
            mk = lambda v, raw: {"value": v, "raw": raw, "evidence": evidence, "context": ctx, "page": pg,
                                 "confidence": "high", "status": "found", "needs_review": False,
                                 "read_from": "instalment table (header row + value row)"}
            return {"num_instalments": mk(count, got["count"]), "emi_amount": mk(amount, got["amount"])}
    return {}


def _infer_deducted_fees(F: dict) -> None:
    """RBI defines net disbursed = sanctioned amount - fees/charges (Annex B row 7). When the KFS states
    no timing for its fees but sanctioned - net equals them to the paisa, they were deducted upfront.
    Any other case keeps 'unknown', so the user is still asked."""
    try:
        sanc = float(F["sanctioned_amount"]["value"]); net = float(F["net_disbursed_amount"]["value"])
    except (TypeError, ValueError, KeyError):
        return
    fees = [F[k] for k in ("processing_fee", "other_charges_re", "third_party_charges")
            if isinstance(F.get(k, {}).get("value"), (int, float)) and F[k]["value"] > 0]
    unknown = [f for f in fees if f.get("timing") == "unknown"]
    if not unknown or any(f.get("timing") not in ("unknown", "deducted_upfront") for f in fees):
        return
    if abs((sanc - net) - sum(f["value"] for f in fees)) < 0.01:
        for f in unknown:
            f["timing"] = "deducted_upfront"
            f["timing_inferred"] = "sanctioned amount minus net disbursed equals the listed fees"
        # Three independent figures agree to the paisa, so none of them needs a separate review flag.
        for f in fees + [F["sanctioned_amount"], F["net_disbursed_amount"]]:
            if f.get("status") == "found" and f.get("confidence") == "medium":
                f["confidence"], f["needs_review"] = "high", False


TIMING_LABEL = {
    "deducted_upfront": "deducted upfront (already reflected in net disbursed)",
    "paid_separately": "paid separately at signing (add to day-0 cashflow to include)",
    "recurring": "recurring (add to each EMI to include)",
    "later_oneoff": "later one-off (place it as a charge row in the repayment schedule)",
    "unknown": "timing unknown (clarify before trusting APR)",
}


TIMING_QUESTION = {
    "processing_fee": "Is this processing fee deducted from disbursement, paid separately at signing, or charged later? (affects APR)",
    "other_charges_re": "When is this charge paid — deducted upfront, separately at signing, monthly, or later?",
    "third_party_charges": "Is this third-party charge collected upfront (deducted/paid at signing) or later/monthly?",
}


def extract_fields(filename: str, data: bytes) -> dict:
    pages, page_info = get_pages(filename, data)
    return extract_pages(pages, page_info)


def extract_pages(pages: list[tuple[int, str]], page_info: list[dict]) -> dict:
    """Apply the same evidence rules to text from native and browser document readers."""
    F: dict = {}
    # Lender only from an explicit label ('Lender: X'); prose such as 'The Bank shall ...' is not a name.
    F["lender_name"] = _field(pages, [r"(?:\blender|name of (?:the )?(?:lender|bank|nbfc|re))(?: name)?[ \t]*[:\-][ \t]*([A-Za-z][A-Za-z0-9 .&()\-]{2,60})"])
    CUR = r"(?:Rs\.?|₹|INR)[ \t]?"
    # RBI's KFS format (Annex A/B) writes labels such as 'Net disbursed amount (1-6) (in Rupees) 19,600'
    # or 'Rate of Interest (Sl No. 6 of the KFS template - Part 1) 15%'. GAP lets a label reach its
    # value on the same line across words and whole bracketed notes (which may contain row numbers),
    # never across a bare digit; VAL refuses a number that is itself a row reference like '1-6'.
    GAP = r"(?:[^0-9₹\n(]|\([^)\n]{0,70}\)){0,90}?"
    VAL = rf"(?:{CUR})?(?<![\d(])({NUM[1:-1]})(?![\d,]*\s*[-–]\s*\d)"
    F["sanctioned_amount"] = _field(pages, [rf"sanctioned[^\n₹]{{0,40}}?{CUR}{NUM}", rf"sanctioned{GAP}{VAL}",
                                            rf"sanctioned[^0-9₹\n]{{0,25}}₹?[ \t]?{NUM}"], True)
    F["net_disbursed_amount"] = _field(pages, [rf"net disbursed[^\n₹(]{{0,40}}?{CUR}{NUM}", rf"net disbursed{GAP}{VAL}",
                                               rf"net amount[^\n₹(]{{0,40}}?{CUR}{NUM}", rf"net amount{GAP}{VAL}"], True)
    F["interest_rate"] = _field(pages, [rf"(?:interest rate|rate of interest){GAP}({NUM[1:-1]})\s?%",
                                        rf"(?:interest rate|rate of interest)[^0-9\n]{{0,25}}({NUM})[ \t]?%"], True)
    F["interest_rate_type"] = _field(pages, [r"(fixed|floating|hybrid)"])
    F["loan_tenure_months"] = _field(pages, [rf"(?:tenure|tenor|loan term|loan tenure)[^0-9\n]{{0,25}}({NUM})\s?(?:months|month|mo)\b"], True)
    if F["loan_tenure_months"]["value"] is None:
        # 'Loan term (year/months/days): 2 years' -> 24 months. Days are left unconverted (no guessing).
        yrs = _field(pages, [rf"(?:tenure|loan term|loan tenure){GAP}({NUM[1:-1]})\s?(?:years?|yrs?)\b"], True)
        if isinstance(yrs.get("value"), (int, float)) and 0 < yrs["value"] <= 50:
            yrs["value"] = round(yrs["value"] * 12, 4)
            F["loan_tenure_months"] = yrs
    table = _instalment_table(pages)
    F["emi_amount"] = table.get("emi_amount") or _field(pages, [
        rf"emi amount[^\n₹]{{0,40}}?{CUR}{NUM}", rf"emi amount[^0-9₹\n]{{0,25}}₹?[ \t]?{NUM}", rf"instalment amount[^0-9₹\n]{{0,25}}₹?[ \t]?{NUM}",
        rf"\bemi\b\s*:\s*₹\s?{NUM}", rf"amount of each e[mp]i{GAP}{VAL}",
        rf"\be[mp]i\s*\((?:₹|rs\.?|in rupees|in ₹|inr)\)[ \t:]*{VAL}"], True)
    F["num_instalments"] = table.get("num_instalments") or _field(pages, [
        rf"(?:number of|no\.? of)[^0-9\n]{{0,40}}(?:emis|epis|instalments)(?:(?!\be[mp]i\b)[^0-9\n]){{0,25}}({NUM})"], True)
    # OCR sometimes drops the capital I in EMIs or reads it as a lowercase L.
    # Require an EMI amount on the same scan and keep the original evidence.
    if F["num_instalments"]["value"] is None and F["emi_amount"]["value"] is not None:
        emi_page = F["emi_amount"]["page"]
        if any(p["page"] == emi_page and "ocr" in p["mode"] for p in page_info):
            scanned = [(n, text) for n, text in pages if n == emi_page]
            label = r"(?m)^[ \t]*Number of EMl?s[ \t]*:[ \t]*(\d{1,3})[ \t]*$"
            if sum(len(re.findall(label, text, re.IGNORECASE)) for _, text in scanned) == 1:
                F["num_instalments"] = _field(scanned, [label], True)
    F["processing_fee"] = _field(pages, [rf"processing fee[^\n₹]{{0,40}}?{CUR}{NUM}", rf"processing fee[^0-9₹\n]{{0,25}}₹?[ \t]?{NUM}"], True)
    # Fee values must sit on the label's own line: in a KFS table the next line is another row
    # ('Valuation fees NA' must not borrow the number from the row below).
    F["other_charges_re"] = _field(pages, [rf"other charges[^\n₹]{{0,40}}?{CUR}{NUM}", rf"other charges{GAP}{VAL}"], True)
    F["third_party_charges"] = _field(pages, [rf"third[- ]party{GAP}{VAL}", rf"insurance (?:charges?)?[^0-9₹\n]{{0,25}}₹?[ \t]?{NUM}"], True)
    # A fee row that says 'NA' / 'Nil' is an explicit zero, not a missing disclosure.
    NIL = r"[ \t:\-]*(n\.?a\.?|nil|not applicable)[ \t]*$"
    for fk, label in (("processing_fee", r"processing fees?"), ("third_party_charges", r"insurance charges?"),
                      ("other_charges_re", r"any other\s*\(please\s+specify\)")):
        if F[fk].get("value") is None:
            z = _field(pages, [rf"(?mi)^[^\n]*?{label}(?:[ \t]+one-?time|[ \t]+recurring)?{NIL}"])
            if z.get("value") is not None:
                z.update({"value": 0.0, "confidence": "high", "needs_review": False})
                F[fk] = z
    for fk in ("processing_fee", "other_charges_re", "third_party_charges"):
        if F[fk].get("value") is not None:
            F[fk]["timing"] = _fee_timing_for(F[fk])
            F[fk]["timing_question"] = TIMING_QUESTION[fk]
        else:
            F[fk]["timing"] = "unknown"
    _infer_deducted_fees(F)
    F["disclosed_apr"] = _field(pages, [rf"\bapr\b[^0-9\n]{{0,25}}({NUM})[ \t]?%",
                                        rf"\bapr\b\)?[ \t]*\(%\)[ \t]*\n[ \t]*({NUM})[ \t]?%[ \t]*(?:\n|$)"], True)
    F["grievance_officer"] = _field(pages, [r"grievance(?: redressal)? officer[^:0-9\n]{0,40}:[ \t]*([A-Za-z.]+(?:[ \t][A-Za-z.]+){0,4})(?=[ \t]*(?:,|;|$|\n|[^A-Za-z .]))"])
    # Grievance contact: prefer address inside grievance section (linked), else doc-wide unlinked
    full = "\n".join(t for _, t in pages)
    gm = re.search(r"grievance[^\n]{0,80}\n?(?:[^\n]*\n?){0,6}", full, re.IGNORECASE)
    block = gm.group(0) if gm else ""
    linked = None
    for pat in [r"([\w.\-]+@[\w.\-]+\.\w+)", r"(\+?91[\s\-]?\d{10})", r"(1800[\s\-]?\d{3}[\s\-]?\d{3,4})"]:
        m = re.search(pat, block)
        if m:
            linked = (m.group(1), True)
            break
    if linked:
        F["grievance_contact"] = {"value": linked[0], "raw": linked[0], "evidence": linked[0],
                                  "context": block[:300], "page": None, "confidence": "medium",
                                  "status": "found", "needs_review": True, "linked_to_grievance": True}
    else:
        g = _field(pages, [r"([\w.\-]+@[\w.\-]+\.\w+)", r"(\+?91[\s\-]?\d{10})", r"(1800[\s\-]?\d{3}[\s\-]?\d{3,4})"])
        g["linked_to_grievance"] = False
        if g["value"] is not None:
            g["needs_review"] = True
            g["confidence"] = "low"
        F["grievance_contact"] = g
    F["cooling_off"] = _field(pages, [r"(cooling[- ]off[^.\n]{0,150})"])
    # Duration parsed from the matched validity/cooling line ONLY (evidence),
    # never from wide context - neighbouring lines would pollute the number.
    F["cooling_off_days"] = _parse_days(F["cooling_off"].get("evidence") or "")
    F["kfs_validity"] = _field(pages, [r"(validity[^.\n]{0,150})", r"(valid for[^.\n]{0,120})"])
    F["kfs_validity_days"] = _parse_days(F["kfs_validity"].get("evidence") or "")
    # 'Loan proposal/ account No. HL/2026/00123' keeps its leading letters.
    F["kfs_proposal_no"] = _field(pages, [
        r"proposal(?:\s*/\s*account)?\s*(?:no\.?|number)\s*[:#.]?\s*((?=[A-Za-z/\-]*\d)[A-Za-z0-9][A-Za-z0-9/\-]{2,30})",
        r"proposal[^:0-9\n]{0,25}[:#]?[ \t]*((?=[A-Za-z/\-]*\d)[A-Za-z0-9/\-]{3,30})"])
    F["apr_computation_sheet"] = _field(pages, [r"((?:computation|calculation) of (?:the )?(?:apr|annual percentage rate)[^\n]{0,60})"])
    # Annex B totals: used only to cross-check EPI x number of EPIs, never in the APR itself.
    F["total_amount_payable"] = _field(pages, [rf"total amount to be paid{GAP}{VAL}"], True)
    # Annex A Part 1 item 10: contingent charges (not part of APR, but a required disclosure).
    STATED = r"((?=[^\n]*(?:\d|%|\bnil\b|\bn\.?a\.?\b|not applicable|as per))[^,(\s][^\n]{0,99})$"
    F["penal_charges"] = _field(pages, [r"(?mi)^[^\n]*?(?<!other )penal charges?(?:,? if any)?(?:,? in case of delayed payment)?(?:\s*\([^)\n]{0,60}\))?[ \t:\-]*" + STATED])
    F["foreclosure_charges"] = _field(pages, [r"(?mi)^[^\n]*?(?:fore-?closure|pre-?payment) charges?(?:,? if applicable)?(?:\s*\([^)\n]{0,60}\))?[ \t:\-]*" + STATED])
    F["repayment_schedule"] = extract_schedule(pages)
    # Counts and percentages are never written with ₹/Rs, so the currency-marker rule in
    # _field() would always rate them "medium" and flag them for review even when read
    # cleanly from a labelled line of a text PDF. Treat a labelled match as high confidence.
    # (OCR-read values are re-flagged for review just below.)
    for k in ("num_instalments", "disclosed_apr", "interest_rate", "loan_tenure_months"):
        f = F.get(k) or {}
        if f.get("status") == "found" and f.get("confidence") == "medium" and isinstance(f.get("value"), (int, float)):
            f["confidence"], f["needs_review"] = "high", False
    # Values read by OCR are transcriptions of an image: flag them for review and say so.
    ocr_pages = {p["page"]: p.get("ocr_conf") for p in page_info if "ocr" in str(p.get("mode", "")) and p.get("mode") != "failed"}
    if ocr_pages:
        for k, f in F.items():
            if isinstance(f, dict) and f.get("status") == "found" and f.get("page") in ocr_pages:
                f["source"] = "ocr"
                f["ocr_conf"] = ocr_pages[f["page"]]
                f["needs_review"] = True
                if f.get("confidence") == "high":
                    f["confidence"] = "ocr"
    F["_pages"] = page_info
    F["_full_text"] = full
    F["_full_text_len"] = len(full)
    return F


def _parse_days(text: str) -> dict:
    if not text:
        return {"value": None, "status": "missing", "unit": None}
    m = re.search(r"(\d+(?:\.\d+)?)\s?((working\s+)?days?|day)\b", text, re.IGNORECASE)
    if m:
        try:
            unit = "working_days" if "working" in m.group(2).lower() else "calendar_days"
            return {"value": float(m.group(1)), "evidence": m.group(0), "status": "found", "unit": unit}
        except Exception:
            pass
    if re.search(r"\bone\b\s*(working\s+)?days?\b", text, re.IGNORECASE):
        w = re.search(r"\bone\b\s*(working\s+)?days?\b", text, re.IGNORECASE)
        unit = "working_days" if w and "working" in w.group(0).lower() else "calendar_days"
        return {"value": 1.0, "evidence": "one day", "status": "found", "unit": unit}
    if re.search(r"\bthree\b\s*(working\s+)?days?\b", text, re.IGNORECASE):
        w = re.search(r"\bthree\b\s*(working\s+)?days?\b", text, re.IGNORECASE)
        unit = "working_days" if w and "working" in w.group(0).lower() else "calendar_days"
        return {"value": 3.0, "evidence": "three days", "status": "found", "unit": unit}
    return {"value": None, "status": "not_parsed", "unit": None, "note": "duration words not recognised"}


_OLLAMA_CACHE: dict = {"at": 0.0, "value": None}
_OLLAMA_TTL_S = 30.0


def ollama_status() -> dict:
    """Probe local Ollama. 127.0.0.1 (not 'localhost': on Windows that tries ::1 first and
    a refused connection costs ~2 s per address family) with a short timeout, cached
    briefly so every /analyze and /recalculate does not pay the probe again."""
    import urllib.request, json, time
    now = time.monotonic()
    if _OLLAMA_CACHE["value"] is not None and now - _OLLAMA_CACHE["at"] < _OLLAMA_TTL_S:
        return dict(_OLLAMA_CACHE["value"])
    try:
        req = urllib.request.Request("http://127.0.0.1:11434/api/tags")
        with urllib.request.urlopen(req, timeout=1.5) as r:
            tags = json.load(r)
        models = [m.get("name", "") for m in tags.get("models", [])]
        out = {"available": True, "models": models}
    except Exception:
        out = {"available": False, "models": [],
               "hint": "Install Ollama from ollama.com, then run: ollama pull qwen2.5:7b (~4.7GB). Optional; deterministic pipeline works without it."}
    _OLLAMA_CACHE.update(at=now, value=out)
    return dict(out)


OLLAMA_SCHEMA_KEYS = ["lender_name", "sanctioned_amount", "net_disbursed_amount", "interest_rate",
                      "emi_amount", "num_instalments", "processing_fee", "disclosed_apr",
                      "grievance_officer", "cooling_off"]


def _normalize(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower().replace(",", "").replace("₹", "rs"))


def _norm_span(s: str) -> str:
    """Aggressive normalization for snippet-containment checks: case, punctuation
    (: ; , ₹) and whitespace differences must not break genuine matches."""
    t = (s or "").lower().replace("₹", "").replace("rs.", "rs")
    t = re.sub(r"[:,;]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _parse_decimal_token(tok: str) -> "Decimal | None":
    """Strict financial token parse. Returns None for malformed separators."""
    from decimal import Decimal, InvalidOperation
    t = tok.strip().replace("Rs", "").replace("₹", "").replace(" ", "")
    if not t:
        return None
    if "," in t:
        # Western 1,000,000 or Indian 1,00,000 grouping only; else malformed
        if not (re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", t) or re.fullmatch(r"\d{1,2}(,\d{2})*(,\d{3})(\.\d+)?", t)):
            return None
        t = t.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d+)?", t):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def _evidence_number_tokens(evidence: str) -> list:
    """All numeric tokens: (raw, Decimal-or-None, start, end, currency_marked).
    Malformed grouping parses to None so callers can demand manual review."""
    from decimal import Decimal
    toks = []
    for m in re.finditer(r"Rs\.?\s?[\d,]+(?:\.\d+)?|₹\s?[\d,]+(?:\.\d+)?|(?<![\d.,])\d[\d,]*(?:\.\d+)?(?![\d.])", evidence):
        raw = m.group(0)
        val = _parse_decimal_token(raw)
        curr = bool(re.match(r"\s*(Rs\.?|₹)", raw, re.IGNORECASE))
        toks.append((raw, val, m.start(), m.end(), curr))
    return toks


_RS_FIELDS = {"sanctioned_amount", "net_disbursed_amount", "emi_amount",
              "processing_fee", "other_charges_re", "third_party_charges"}
_MAX_EVIDENCE_CHARS = 300


def _association_window(evidence: str, tok_start: int) -> str:
    """Label window for one numeric token: same line, after the previous number,
    at most 100 chars back. Never reaches across lines or numbers."""
    line_start = evidence.rfind("\n", 0, tok_start) + 1
    prev_end = line_start
    for m in re.finditer(r"[\d,]+\.\d+|\d[\d,]*", evidence[line_start:tok_start]):
        prev_end = line_start + m.end()
    return evidence[max(line_start, prev_end, tok_start - 100):tok_start]


_AMOUNT_FIELD_LABELS = {
    "sanctioned_amount": [r"sanction"],
    "net_disbursed_amount": [r"net\s+disburs", r"net\s+amount", r"disburs", r"receiv", r"credit", r"\bnet\b"],
    "emi_amount": [r"\bemi\b", r"repayment", r"per month", r"monthly"],
    # Count-only wording: duration words (tenure/tenor/term/months) alone NEVER
    # prove a repayment count - only explicit count phrasing counts.
    # Count wording must name EMIs/instalments/repayments explicitly: bare
    # "number of", "months" or "count" alone never proves a repayment count.
    "num_instalments": [r"number of\s+(emis|instalments?|repayments?)",
                        r"\bno\.\s*of\s+(emis|instalments?|repayments?)",
                        r"total\s+(number\s+of\s+)?(emis|instalments?|repayments?)",
                        r"repayment\s+count"],
    "processing_fee": [r"processing"],
    "other_charges_re": [r"other\s+charge"],
    "third_party_charges": [r"third", r"insurance"],
    "disclosed_apr": [r"\bapr\b"],
    "interest_rate": [r"interest"],
}

# Labels that unambiguously denote a DIFFERENT monetary concept. Shared
# duration/count vocabulary is deliberately excluded: duration alone never
# proves a repayment count, and count words must not veto EMI evidence.
_STRONG_CONCEPT_KEYS = ("sanctioned_amount", "net_disbursed_amount", "processing_fee",
                        "other_charges_re", "third_party_charges", "disclosed_apr", "interest_rate")


def validate_ai_value(key: str, value, evidence: str | None, full_text: str,
                    pages: list[tuple[int, str]] | None = None) -> tuple[bool, str]:
    """Field-specific validation. The suggested number must be associated with the
    requested field's label in the same local structure (same line, label before
    the number). Whole-token Decimal equality only; evidence bounded to 300 chars
    and verified IN FULL against a single source page (or the full text when no
    pages are given). Ambiguous or unassociated evidence is rejected for manual
    confirmation. Returns (ok, reason)."""
    from decimal import Decimal, InvalidOperation
    if value is None:
        return False, "null value"
    if not evidence or len(evidence.strip()) < 2:
        return False, "no evidence snippet supplied"
    if len(evidence) > _MAX_EVIDENCE_CHARS:
        return False, f"evidence exceeds {_MAX_EVIDENCE_CHARS}-char verifiable bound - manual review required"
    norm_full = _norm_span(full_text)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            want = Decimal(str(value))
        except InvalidOperation:
            return False, "value is not a number - rejected"
        toks = _evidence_number_tokens(evidence)
        if not toks:
            return False, "evidence contains no parseable number - rejected"
        malformed = [raw for raw, v, _, _, _ in toks if v is None]
        if malformed:
            return False, f"evidence has malformed separator {malformed[0]!r} - manual review required"
        cands = [(raw, st, en, cu) for raw, v, st, en, cu in toks if v == want]
        if not cands:
            return False, "value does not exactly equal any number in evidence - rejected"
        if key == "num_instalments" and want != int(want):
            return False, "instalment count must be a whole number - rejected"
        if key in _RS_FIELDS and not any(cu for _, _, _, cu in cands):
            return False, "amount is not currency-denominated (no Rs/₹ marker) in evidence - manual review required"
        # Label-value association per occurrence: the field's own label must appear
        # in the same local window before the number.
        supports, contradicts = 0, 0
        own_pats = _AMOUNT_FIELD_LABELS.get(key, [])
        other_pats = [p for k, ps in _AMOUNT_FIELD_LABELS.items() if k != key and k in _STRONG_CONCEPT_KEYS
                        for p in ps]
        for _, st, _, _ in cands:
            win = _norm_span(_association_window(evidence, st))
            own = any(re.search(pt, win) for pt in own_pats) if own_pats else True
            other = any(re.search(pt, win) for pt in other_pats)
            if own and not other:
                supports += 1
            elif other and not own:
                contradicts += 1
            # neither: neutral (label-free window) - not counted either way
        if contradicts:
            return False, "evidence associates the number with a different field - rejected"
        if not supports:
            return False, "no clear field-label association for the number - manual review required"
        # Traceability: the COMPLETE normalized snippet must occur in one source.
        nev = _norm_span(evidence)
        if pages:
            if not any(nev in _norm_span(t) for _, t in pages):
                return False, "evidence not traceable to a single source page - rejected"
        elif nev not in norm_full:
            return False, "evidence not present in source text - rejected"
        return True, "exact field-associated evidence verified in source"
    v = _normalize(str(value))
    if len(v) < 3:
        return False, "value too short - rejected"
    norm_ev = _norm_span(evidence or "")
    if v in norm_ev and norm_ev in norm_full:
        return True, "text evidence matches source"
    if v in norm_ev and pages and any(norm_ev in _norm_span(t) for _, t in pages):
        return True, "text evidence matches source page"
    return False, "evidence not present in source text - rejected"


def _locate_evidence_page(evidence: str | None, pages: list[tuple[int, str]]) -> int | None:
    if not evidence:
        return None
    needle = _norm_span(evidence)
    if len(needle) > _MAX_EVIDENCE_CHARS:
        return None
    for pg, text in pages:
        if needle and needle in _norm_span(text):
            return pg
    return None


def ai_assist(fields: dict, full_text: str, pages: list[tuple[int, str]] | None = None) -> tuple[dict, dict]:
    """Fill ONLY missing or low-confidence fields via Ollama.
    Never overwrites medium/high-confidence deterministic extraction.
    Every value needs source-text evidence; page located from original pages.
    AI fields are marked unconfirmed and must be user-confirmed before use in APR/disclosure.
    """
    pages = pages or []
    targets = [k for k in OLLAMA_SCHEMA_KEYS
               if (fields.get(k) or {}).get("value") is None
               or (fields.get(k) or {}).get("confidence") == "low"]
    status: dict = {"attempted": False, "available": False, "filled": [], "rejected": [],
                     "note": "AI never overwrites medium/high-confidence deterministic values."}
    st = ollama_status()
    status["available"] = st["available"]
    if not st["available"]:
        status["reason"] = st.get("hint", "")
        return fields, status
    if not targets:
        status["reason"] = "no missing/low-confidence fields - deterministic extraction sufficient"
        return fields, status
    import urllib.request, json
    model = next((m for m in st["models"] if "qwen2.5" in m.lower()), None) or (st["models"][0] if st["models"] else "qwen2.5:7b")
    schema = ("Return ONLY JSON with keys for these fields: " + ", ".join(targets) +
              '. Each key maps to {"value": number|string|null, "evidence": "exact snippet <=200 chars copied from text"}. Use null if absent. Do not invent.')
    try:
        req = urllib.request.Request("http://127.0.0.1:11434/api/generate",
            data=json.dumps({"model": model, "prompt": schema + "\n\nDocument text:\n" + full_text[:3500],
                             "stream": False, "format": "json"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.loads(r.read().decode())
        parsed = json.loads(out.get("response", "{}"))
        status.update({"attempted": True, "model": model})
        for k in targets:
            item = parsed.get(k)
            if not isinstance(item, dict):
                continue
            ok, reason = validate_ai_value(k, item.get("value"), item.get("evidence"), full_text, pages)
            if ok:
                v = item["value"]
                try:
                    if k in ("sanctioned_amount", "net_disbursed_amount", "interest_rate", "emi_amount",
                              "num_instalments", "processing_fee", "disclosed_apr"):
                        v = float(str(v).replace(",", ""))
                except Exception:
                    status["rejected"].append({"field": k, "reason": "non-numeric for numeric field"})
                    continue
                fields[k] = {"value": v, "raw": v, "evidence": item["evidence"][:200],
                             "page": _locate_evidence_page(item.get("evidence"), pages),
                             "confidence": "ai-low", "status": "found-ai", "needs_review": True,
                             "unconfirmed": True, "confirmed": False,
                             "source": f"ollama:{model}"}
                status["filled"].append(k)
            else:
                status["rejected"].append({"field": k, "reason": reason})
    except Exception as e:
        status.update({"attempted": True, "model": model, "error": f"Ollama call failed: {e}. Deterministic pipeline retained."})
    return fields, status


# ---------------------------------------------------------------------------------------
# Repayment-schedule extraction (irregular / step-up / dated schedules).
# Refusal-first: rows are read only in recognised shapes; any row inside the schedule
# section that looks like a payment but cannot be read unambiguously marks the whole
# schedule "ambiguous" so it is never used silently - the user enters it instead.
# ---------------------------------------------------------------------------------------
import datetime as _dt

_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_DATE_RX = (r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|"
            r"\d{1,2}[\s\-](?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[\s\-,]+\d{4})")
_AMT_RX = r"(?:rs\.?|₹|inr)\s?([\d,]+(?:\.\d{1,2})?)"
_SCHED_HEAD = re.compile(r"(repayment|amortisation|amortization|instal+ment|payment)\s+schedule", re.I)
_AMORT_ROW = re.compile(r"(\d{1,3})\s+([\d,]+(?:\.\d+)?)\s+([\d,]+(?:\.\d+)?)\s+([\d,]+(?:\.\d+)?)(?:\s+([\d,]+(?:\.\d+)?))?\s*")
_CHARGE_WORDS = re.compile(r"\b(fee|charge|charges|premium|insurance|maintenance|stamp|documentation)\b", re.I)


def parse_date(s: str | None):
    """dd-mm-yyyy, dd/mm/yyyy, yyyy-mm-dd, '05 Jan 2027', '5-Jan-2027'. Day-first (Indian usage). None if unreadable."""
    if not s:
        return None
    t = s.strip().lower().replace(",", " ")
    try:
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
        if m:
            return _dt.date(int(m[1]), int(m[2]), int(m[3]))
        m = re.fullmatch(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", t)
        if m:
            return _dt.date(int(m[3]), int(m[2]), int(m[1]))
        m = re.fullmatch(r"(\d{1,2})[\s\-]+([a-z]{3})[a-z]*[\s\-]+(\d{4})", t)
        if m and m[2] in _MONTHS:
            return _dt.date(int(m[3]), _MONTHS[m[2]], int(m[1]))
    except ValueError:
        return None
    return None


def _amount(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def extract_schedule(pages: list[tuple[int, str]]) -> dict:
    """Returns a field dict for 'repayment_schedule'. value = list of rows
    {month | due, amount, kind: instalment|charge, label, evidence, page}."""
    empty = {"value": None, "status": "missing", "confidence": "none", "needs_review": True,
             "disbursal_date": None, "source": None}
    full = "\n".join(t for _, t in pages)
    dm = re.search(r"(?:disburs\w*|loan)\s+date[^0-9a-z]{0,10}(?:[:\-]\s*)?" + _DATE_RX, full, re.I)
    disb = parse_date(dm.group(1)) if dm else None
    rows, ambiguous, in_section, page_of_head, amort = [], [], False, None, []
    for pg, text in pages:
        for raw in text.splitlines():
            ln = raw.strip()
            if not ln:
                continue
            if _SCHED_HEAD.search(ln):
                in_section, page_of_head = True, pg
                continue
            if not in_section:
                continue
            low = ln.lower()
            # Amortisation table row (RBI Annex C): 'No. | Outstanding principal | Principal | Interest |
            # Instalment', or without the balance column. Accepted only when principal + interest add up
            # to the instalment, so a misaligned column can never pass as a payment.
            am = _AMORT_ROW.fullmatch(re.sub(r"(?:rs\.?|₹|inr)\s?", "", low))
            if am:
                nums = [_amount(x) for x in am.groups() if x is not None]
                k, (p_, i_, e_) = int(nums[0]), nums[-3:]
                if None not in (p_, i_, e_) and 1 <= k <= 600 and e_ > 0 and abs(p_ + i_ - e_) <= max(1.0, 0.002 * e_):
                    amort.append((k, nums[1] if len(nums) == 5 else None, p_))
                    rows.append({"month": k, "amount": e_, "kind": "instalment", "label": ln[:80],
                                 "evidence": ln[:200], "page": pg, "from": "amortisation table"})
                else:
                    ambiguous.append(ln)
                continue
            kind = "charge" if _CHARGE_WORDS.search(low) else "instalment"
            amts = re.findall(_AMT_RX, low)
            # Month range: "Months 7-24: Rs 3,300 per month" / "Month 7 to 24 ..."
            m = re.match(r"months?\s+(\d{1,3})\s*(?:-|–|to)\s*(\d{1,3})\b", low)
            if m:
                a, b = int(m[1]), int(m[2])
                if len(amts) == 1 and 1 <= a <= b <= 600:
                    v = _amount(amts[0])
                    rows += [{"month": k, "amount": v, "kind": kind, "label": ln[:80], "evidence": ln[:200], "page": pg}
                             for k in range(a, b + 1)]
                else:
                    ambiguous.append(ln)
                continue
            # Single month: "Month 12: Annual maintenance charge Rs 500" / "Instalment 3 (month 3): Rs 2,000"
            m = re.match(r"(?:month|instal+ment|emi)\s+(?:no\.?\s*)?(\d{1,3})\b", low)
            if m:
                mm = re.search(r"month\s+(\d{1,3})", low)
                month = int(mm[1]) if mm else int(m[1])
                if len(amts) == 1 and 1 <= month <= 600:
                    rows.append({"month": month, "amount": _amount(amts[0]), "kind": kind, "label": ln[:80],
                                 "evidence": ln[:200], "page": pg})
                else:
                    ambiguous.append(ln)
                continue
            # Dated row: "1  05-Jan-2027  Rs 2,000"  or  "05/01/2027  Rs 2,000"
            dmatch = re.search(_DATE_RX, low)
            if dmatch:
                due = parse_date(dmatch.group(1))
                if due and len(amts) == 1:
                    rows.append({"due": due.isoformat(), "amount": _amount(amts[0]), "kind": kind, "label": ln[:80],
                                 "evidence": ln[:200], "page": pg})
                elif amts or re.search(r"\d[\d,]{2,}", low.replace(dmatch.group(1), "")):
                    ambiguous.append(ln)
                continue
            # Anything else carrying money inside the section is unreadable -> ambiguous;
            # plain prose (no amount) ends nothing and is ignored.
            if amts and not re.match(r"(total|sum)\b", low):
                ambiguous.append(ln)
    if amort:
        # Use an amortisation table only when it is the whole loan: instalments 1..N in order, at least
        # two, and (with a balance column) principal repayments that add up to the opening balance.
        ks, first_bal, n_am = [a[0] for a in amort], amort[0][1], len(amort)
        complete = ks == list(range(1, n_am + 1)) and n_am >= 2
        if complete and first_bal:
            complete = abs(sum(a[2] for a in amort) - first_bal) <= max(1.0 * n_am, 0.005 * first_bal)
        if not complete:
            ambiguous.append(f"amortisation table is incomplete or out of order ({n_am} row(s) read)")
    if not rows and not ambiguous:
        return empty
    out = {"value": rows or None, "status": "found" if rows and not ambiguous else "ambiguous",
           "confidence": "medium", "needs_review": True, "page": page_of_head, "source": "document",
           "disbursal_date": disb.isoformat() if disb else None,
           "evidence": f"{len(rows)} schedule rows read" + (f"; {len(ambiguous)} unreadable" if ambiguous else "")}
    if ambiguous:
        out["ambiguous_rows"] = [a[:120] for a in ambiguous[:10]]
        out["value"] = None  # never use a partially-read schedule
        out["partial_rows"] = rows[:600]
    if any("due" in r for r in rows) and not disb and not ambiguous:
        out["status"] = "needs_disbursal_date"
    return out
