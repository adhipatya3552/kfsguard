"""Report + security tests: validated data, stale APR, Hindi PDFs, spoof/oversize/malformed."""
from fastapi.testclient import TestClient
from backend.app import app

c = TestClient(app)

def _bytes(name):
    with open(name, "rb") as f:
        return f.read()

A = "backend/samples/offer_A_fee_heavy.pdf"


def _fields_for_report(net=46000.0):
    j = c.post("/analyze", files={"file": ("a.pdf", _bytes(A), "application/pdf")}).json()
    f = j["fields"]
    # Keep the edit internally consistent: deducted fee is 3000, so sanctioned must be net+3000
    f["sanctioned_amount"] = dict(f["sanctioned_amount"]); f["sanctioned_amount"]["value"] = net + 3000.0
    f["sanctioned_amount"]["edited"] = True
    f["net_disbursed_amount"] = dict(f["net_disbursed_amount"]); f["net_disbursed_amount"]["value"] = net
    f["net_disbursed_amount"]["edited"] = True
    return f


def test_report_reflects_corrected_values():
    f = _fields_for_report(46000.0)
    r = c.post("/report_json", json={"fields": f, "is_digital_loan": True, "lang": "en"})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert len(r.content) > 2000
    # corrected net must appear in PDF text layer
    import pymupdf
    doc = pymupdf.open(stream=r.content, filetype="pdf")
    text = "\n".join(p.get_text() for p in doc)
    assert "46000" in text.replace(",", "")
    assert "24.48" not in text  # stale APR from unedited analysis must NOT appear


def test_report_nondigital_preserved():
    f = _fields_for_report()
    r = c.post("/report_json", json={"fields": f, "is_digital_loan": False, "lang": "en"})
    assert r.status_code == 200
    import pymupdf
    doc = pymupdf.open(stream=r.content, filetype="pdf")
    text = "\n".join(p.get_text() for p in doc)
    # Report must preserve the non-digital scope visibly (digital-only rules marked not-assessed scope)
    assert "non-digital" in text.lower()
    assert "46000" in text.replace(",", "")
    # non-digital path must not claim cooling-off found
    j = c.post("/recalculate", json={"fields": f, "is_digital_loan": False}).json()
    cooling = [d for d in j["disclosures"] if d["rule"].startswith("Cooling-off")]
    assert cooling and cooling[0]["status"] == "cannot_verify"


def test_report_hindi_renders():
    f = _fields_for_report()
    r = c.post("/report_json", json={"fields": f, "is_digital_loan": True, "lang": "hi"})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    import pymupdf
    doc = pymupdf.open(stream=r.content, filetype="pdf")
    text = "\n".join(p.get_text() for p in doc)
    dev = [ch for ch in text if "\u0900" <= ch <= "\u097F"]
    assert len(dev) > 20, "Hindi glyphs missing - Devanagari font not applied"


def test_report_english_renders():
    f = _fields_for_report()
    r = c.post("/report_json", json={"fields": f, "is_digital_loan": True, "lang": "en"})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_report_refuses_without_apr():
    e = _bytes("backend/samples/offer_E_incomplete_schedule.pdf")
    j = c.post("/analyze", files={"file": ("e.pdf", e, "application/pdf")}).json()
    r = c.post("/report_json", json={"fields": j["fields"], "is_digital_loan": True, "lang": "en"})
    assert r.status_code == 422


def test_spoofed_pdf_rejected():
    r = c.post("/analyze", files={"file": ("x.pdf", b"hello world not a pdf", "application/pdf")})
    assert r.status_code == 400


def test_malformed_pdf_rejected():
    r = c.post("/analyze", files={"file": ("x.pdf", b"%PDF-1.4 broken %%EOF garbage" * 10, "application/pdf")})
    assert r.status_code in (400, 422)


def test_oversize_streaming_rejected():
    big = b"%PDF" + b"0" * (10 * 1024 * 1024 + 1)
    r = c.post("/analyze", files={"file": ("big.pdf", big, "application/pdf")})
    assert r.status_code == 400


def test_excessive_pages_rejected():
    import pymupdf
    doc = pymupdf.open()
    for _ in range(31):
        p = doc.new_page()
        p.insert_text((72, 72), "Key Facts Statement filler text " * 10)
    import io
    buf = io.BytesIO(); doc.save(buf); data = buf.getvalue()
    r = c.post("/analyze", files={"file": ("big.pdf", data, "application/pdf")})
    assert r.status_code == 400


def test_cors_only_trusts_this_projects_origins():
    from fastapi.testclient import TestClient
    from backend.app import app
    c = TestClient(app)
    ok = {"https://kfsguard-adhipatya.vercel.app",
          "https://kfsguard-adhipatya-3ezqfwopx-adhipatya3552s-projects.vercel.app", "http://localhost:3100"}
    bad = {"https://kfsguard-adhipatya-evil.vercel.app", "https://kfsguard-adhipatya-x-other-projects.vercel.app",
           "https://evil.example"}
    for origin in ok | bad:
        r = c.get("/health", headers={"Origin": origin})
        assert (r.headers.get("access-control-allow-origin") == origin) == (origin in ok), origin


def test_oversized_json_body_is_refused_before_parsing():
    from fastapi.testclient import TestClient
    from backend.app import app
    r = TestClient(app).post("/recalculate", content=b"{}", headers={"Content-Type": "application/json", "Content-Length": str(50 * 1024 * 1024)})
    assert r.status_code == 413
