"""Document intelligence: PyMuPDF text + per-page regex, Tesseract OCR, optional Ollama assist.
No invented values: missing stays None. Zero is a valid present value.
AI only fills missing/uncertain fields with evidence validated against source text.
"""
from __future__ import annotations
import re, io

NUM = r"([\d,]+(?:\.\d+)?)"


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
            t = page.get_text("text") or ""
        except Exception:
            t, status = "", "failed"
            pages.append((i + 1, t)); info.append({"page": i + 1, "mode": status})
            continue
        if len(t.strip()) >= 30:
            pages.append((i + 1, t)); info.append({"page": i + 1, "mode": "text"})
        else:
            try:
                t = _ocr_pdf_page(page)
                pages.append((i + 1, t)); info.append({"page": i + 1, "mode": "scanned-ocr"})
            except ValueError as e:
                pages.append((i + 1, "")); info.append({"page": i + 1, "mode": "failed", "reason": str(e)[:160]})
    full = "\n".join(t for _, t in pages)
    if len(full.strip()) < 30:
        failed = [p["page"] for p in info if p["mode"] == "failed"]
        raise ValueError("No extractable text" + (f" (pages failed OCR: {failed})." if failed else ".") +
                         " Install Tesseract executable (winget install UB-Mannheim.TesseractOCR) or enter values manually.")
    return pages, info


def tesseract_status() -> dict:
    try:
        import pytesseract  # type: ignore
    except ImportError:
        return {"installed": False, "exe": False, "langs": [],
                "hint": "pip install pytesseract (in .venv) + install Tesseract executable"}
    try:
        from pytesseract import get_tesseract_version
        ver = str(get_tesseract_version())
    except Exception:
        return {"installed": True, "exe": False, "langs": [],
                "hint": "Tesseract executable not found. Windows: winget install UB-Mannheim.TesseractOCR, then add to PATH. Needs eng+hin packs."}
    try:
        import pytesseract
        langs = pytesseract.get_languages()
    except Exception:
        langs = []
    return {"installed": True, "exe": True, "version": ver, "langs": langs,
            "hint": "Add Hindi: install hin.traineddata into tessdata." if "hin" not in langs else "eng+hin ready"}


def _ocr_image_bytes(data: bytes) -> tuple[str, str]:
    st = tesseract_status()
    if not st.get("exe"):
        raise ValueError("OCR required but Tesseract executable not found. " + st.get("hint", ""))
    import pytesseract  # type: ignore
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    lang = "eng+hin" if "hin" in st.get("langs", []) else "eng"
    return pytesseract.image_to_string(img, lang=lang), lang


def _ocr_pdf_page(pymupdf_page, dpi: int = 200) -> str:
    st = tesseract_status()
    if not st.get("exe"):
        raise ValueError("Scanned page needs OCR but Tesseract executable missing. " + st.get("hint", ""))
    import pytesseract  # type: ignore
    from PIL import Image
    pix = pymupdf_page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    lang = "eng+hin" if "hin" in st.get("langs", []) else "eng"
    return pytesseract.image_to_string(img, lang=lang)


def get_pages(filename: str, data: bytes) -> tuple[list[tuple[int, str]], list[dict]]:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        return _get_text_pdf(data)
    elif lower.endswith((".jpg", ".jpeg", ".png")):
        txt, lang = _get_text_image(data)
        if len(txt.strip()) < 5:
            raise ValueError("Image has no readable text (OCR empty). Retake photo or enter values manually.")
        return [(1, txt)], [{"page": 1, "mode": f"image-ocr({lang})"}]
    raise ValueError("Only PDF/JPG/JPEG/PNG supported")


def _get_text_image(data: bytes) -> tuple[str, str]:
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
            conf = "high" if ("₹" in (ev or "") or "Rs" in (ev or "")) else "medium"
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
                            "foreclosure", "penal", "late fee", "bounce", "at the end"]):
        return "later_oneoff"
    return "unknown"


TIMING_LABEL = {
    "deducted_upfront": "deducted upfront (already reflected in net disbursed)",
    "paid_separately": "paid separately at signing (add to day-0 cashflow to include)",
    "recurring": "recurring (add to each EMI to include)",
    "later_oneoff": "later one-off (unsupported schedule - definitive APR refused)",
    "unknown": "timing unknown (clarify before trusting APR)",
}


TIMING_QUESTION = {
    "processing_fee": "Is this processing fee deducted from disbursement, paid separately at signing, or charged later? (affects APR)",
    "other_charges_re": "When is this charge paid — deducted upfront, separately at signing, monthly, or later?",
    "third_party_charges": "Is this third-party charge collected upfront (deducted/paid at signing) or later/monthly?",
}


def extract_fields(filename: str, data: bytes) -> dict:
    pages, page_info = get_pages(filename, data)
    F: dict = {}
    F["lender_name"] = _field(pages, [r"(?:lender|bank|nbfc|finance)[\s:]*([A-Za-z][A-Za-z0-9 .&()\-]{2,60})"])
    F["sanctioned_amount"] = _field(pages, [rf"sanctioned[^0-9₹]{{0,25}}₹?\s?{NUM}"], True)
    F["net_disbursed_amount"] = _field(pages, [rf"net disbursed[^0-9₹]{{0,25}}₹?\s?{NUM}", rf"net amount[^0-9₹]{{0,25}}₹?\s?{NUM}"], True)
    F["interest_rate"] = _field(pages, [rf"(?:interest rate|rate of interest)[^0-9]{{0,25}}({NUM})\s?%"], True)
    F["interest_rate_type"] = _field(pages, [r"(fixed|floating|hybrid)"])
    F["loan_tenure_months"] = _field(pages, [rf"(?:tenure|loan term|loan tenure)[^0-9]{{0,25}}({NUM})\s?(?:months|month|mo)\b"], True)
    F["emi_amount"] = _field(pages, [rf"emi amount[^0-9₹]{{0,25}}₹?\s?{NUM}", rf"instalment amount[^0-9₹]{{0,25}}₹?\s?{NUM}", rf"\bemi\b\s*:\s*₹\s?{NUM}"], True)
    F["num_instalments"] = _field(pages, [rf"(?:number of|no\.? of)[^0-9]{{0,40}}(?:emis|epis|instalments)[^0-9]{{0,25}}({NUM})"], True)
    F["processing_fee"] = _field(pages, [rf"processing fee[^0-9₹]{{0,25}}₹?\s?{NUM}"], True)
    F["other_charges_re"] = _field(pages, [rf"other charges[^0-9₹]{{0,25}}₹?\s?{NUM}"], True)
    F["third_party_charges"] = _field(pages, [rf"third[- ]party[^0-9₹]{{0,40}}₹?\s?{NUM}", rf"insurance (?:charges?)?[^0-9₹]{{0,25}}₹?\s?{NUM}"], True)
    for fk in ("processing_fee", "other_charges_re", "third_party_charges"):
        if F[fk].get("value") is not None:
            F[fk]["timing"] = _fee_timing(F[fk].get("context"))
            F[fk]["timing_question"] = TIMING_QUESTION[fk]
        else:
            F[fk]["timing"] = "unknown"
    F["disclosed_apr"] = _field(pages, [rf"\bapr\b[^0-9]{{0,25}}({NUM})\s?%"], True)
    F["grievance_officer"] = _field(pages, [r"grievance officer[^:0-9]{0,40}:\s*([A-Za-z .]{3,60})", r"grievance[^:0-9]{0,40}:\s*([A-Za-z .]{3,60})"])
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
    F["kfs_proposal_no"] = _field(pages, [r"proposal[^:0-9]{0,25}[:#]?\s*([A-Za-z0-9/\-]{3,30})"])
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


def ollama_status() -> dict:
    import urllib.request, json
    try:
        req = urllib.request.Request("http://localhost:11434/api/tags")
        with urllib.request.urlopen(req, timeout=3) as r:
            tags = json.load(r)
        models = [m.get("name", "") for m in tags.get("models", [])]
        return {"available": True, "models": models}
    except Exception:
        return {"available": False, "models": [],
                "hint": "Install Ollama from ollama.com, then run: ollama pull qwen2.5:7b (~4.7GB). Optional; deterministic pipeline works without it."}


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
        req = urllib.request.Request("http://localhost:11434/api/generate",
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
