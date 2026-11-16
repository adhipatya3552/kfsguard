"""Phase 3.1: AI-unconfirmed gating, fee-timing 5 states, later-oneoff refusal,
validity/cooling units, OCR-partial safety, weak-test replacements."""
import io
from fastapi.testclient import TestClient
from backend.app import app
from backend.extraction import extract_fields, _fee_timing
from backend.disclosure import check_disclosures

c = TestClient(app)


def _pdf(lines: list[str]) -> bytes:
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for ln in lines:
        page.insert_text((72, y), ln)
        y += 16
    buf = io.BytesIO(); doc.save(buf)
    return buf.getvalue()


BASE = ["Key Facts Statement", "Lender: Demo Bank", "Sanctioned loan amount: Rs 50000",
        "Net disbursed amount: Rs 47000", "Interest rate: 18% fixed", "Loan term: 24 months",
        "Number of EMIs: 24", "EMI amount: Rs 2496.21", "Disclosed APR: 18%",
        "Grievance officer: R Khan", "Contact: grievance@demo.example in grievance cell: grievance@demo.example",
        "Cooling-off period: 3 days", "Validity: 3 working days", "Proposal no: DEMO-1"]
# Note: grievance contact line contains 'grievance' so linkage holds.


def _analyze(data: bytes, **kw):
    q = "?" + "&".join(f"{k}={str(v).lower()}" for k, v in kw.items()) if kw else ""
    return c.post(f"/analyze{q}", files={"file": ("t.pdf", data, "application/pdf")}).json()


def test_fee_timing_five_states():
    assert _fee_timing("Processing fee Rs 3000 deducted upfront from disbursal") == "deducted_upfront"
    assert _fee_timing("Processing fee Rs 3000 paid separately at signing") == "paid_separately"
    assert _fee_timing("Monthly charge Rs 100 every month") == "recurring"
    assert _fee_timing("Processing fee Rs 3000 payable after disbursement") == "later_oneoff"
    assert _fee_timing("Processing fee Rs 3000") == "unknown"
    # Amount alone never implies timing
    assert _fee_timing("Rs 3000") == "unknown"


def test_unknown_timing_blocks_apr():
    data = _pdf(BASE + ["Processing fee: Rs 2000"])
    j = _analyze(data)
    assert j["calculation"] is None
    assert "UNKNOWN" in (j["calculation_error"] or "")
    assert "2000" in (j["calculation_error"] or "")
    fee_checks = [d for d in j["disclosures"] if d["rule"].startswith("Fee disclosure: Processing")]
    assert fee_checks and fee_checks[0]["status"] == "cannot_verify"


def test_later_oneoff_refuses_apr():
    data = _pdf(BASE + ["Processing fee: Rs 2000 payable after disbursement"])
    j = _analyze(data)
    assert j["calculation"] is None
    assert "later one-off" in (j["calculation_error"] or "").lower()


def test_paid_separately_mismatch_refuses():
    data = _pdf(BASE + ["Processing fee: Rs 3000 paid separately at signing"])
    j = _analyze(data)
    # upfront_separate defaults to 0, fee needs 3000 -> refuse, naming both amounts
    assert j["calculation"] is None
    assert "3000" in (j["calculation_error"] or "")
    assert "0.00" in (j["calculation_error"] or "")


def test_deducted_upfront_no_double_count_warning():
    # Offer A: fee deducted, net reflects it (50000-47000=3000) -> no inconsistency warning
    data = open("backend/samples/offer_A_fee_heavy.pdf", "rb").read()
    j = _analyze(data)
    assert j["calculation"]["nominal_apr_pct"] == 24.48
    assert not j["calculation_warning"] or "should be lower" not in j["calculation_warning"]


def test_ai_unconfirmed_blocks_apr():
    data = _pdf(BASE)
    j = _analyze(data)
    f = dict(j["fields"])
    f["net_disbursed_amount"] = dict(f["net_disbursed_amount"])
    f["net_disbursed_amount"]["status"] = "found-ai"
    f["net_disbursed_amount"]["unconfirmed"] = True
    f["net_disbursed_amount"]["confirmed"] = False
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r["calculation"] is None
    assert "UNCONFIRMED" in (r["calculation_error"] or "")
    # After user confirms, APR works
    f["net_disbursed_amount"]["confirmed"] = True
    r2 = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r2["calculation"] is not None


def test_ai_never_overwrites_high_confidence(monkeypatch=None):
    # ai_assist targets only missing/low-confidence; medium stays deterministic
    import backend.extraction as ex
    fields = {"emi_amount": {"value": 2496.21, "status": "found", "confidence": "medium", "needs_review": True}}
    called = {}
    import urllib.request, json as _json

    class R:
        def read(self): return _json.dumps({"response": _json.dumps({"emi_amount": {"value": 1.0, "evidence": "emi 1"}})}).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False

    orig = urllib.request.urlopen
    urllib.request.urlopen = lambda *a, **k: R()
    try:
        out, st = ex.ai_assist(fields, "emi amount 2496.21", [(1, "emi amount 2496.21")])
    finally:
        urllib.request.urlopen = orig
    assert out["emi_amount"]["value"] == 2496.21  # untouched


def test_validity_unit_preserved_and_minimum():
    data = _pdf(["Key Facts Statement", "Loan term: 1 months", "Validity: 1 working days", "Proposal no: X1",
                 "Sanctioned loan amount: Rs 10000", "Net disbursed amount: Rs 10000",
                 "EMI amount: Rs 1000", "Number of EMIs: 10"])
    j = _analyze(data)
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")]
    # 1-month tenor (~30 days) needs >=3 working days -> 1 day is insufficient
    assert v and v[0]["status"] == "not_found" and "below minimum" in v[0]["detail"]
    data2 = _pdf(["Key Facts Statement", "Loan term: 1 months", "Validity: 3 working days", "Proposal no: X1",
                  "Sanctioned loan amount: Rs 10000", "Net disbursed amount: Rs 10000",
                  "EMI amount: Rs 1000", "Number of EMIs: 10"])
    j2 = _analyze(data2)
    v2 = [d for d in j2["disclosures"] if d["rule"].startswith("KFS validity")]
    assert v2 and v2[0]["status"] == "found"
    assert "working" in v2[0]["detail"].lower()


def test_validity_ambiguous_not_verified():
    no_validity = [l for l in BASE if not l.startswith("Validity:")]
    data = _pdf(no_validity + ["Validity: as per policy"])
    j = _analyze(data)
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")]
    assert v and v[0]["status"] == "cannot_verify"


def test_cooling_zero_vs_one():
    zero = _pdf([l.replace("Cooling-off period: 3 days", "Cooling-off period: 0 days") for l in BASE])
    one = _pdf([l.replace("Cooling-off period: 3 days", "Cooling-off period: 1 day") for l in BASE])
    z = _analyze(zero)
    o = _analyze(one)
    cz = [d for d in z["disclosures"] if d["rule"].startswith("Cooling-off")][0]
    co = [d for d in o["disclosures"] if d["rule"].startswith("Cooling-off")][0]
    assert cz["status"] == "not_found" and co["status"] == "found"


def test_ocr_partial_blocks_apr():
    data = _pdf(BASE)
    j = _analyze(data)
    f = dict(j["fields"])
    f["_pages"] = [{"page": 2, "mode": "failed", "reason": "ocr missing"}]
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r["calculation"] is None and "INCOMPLETE" in (r["calculation_error"] or "")
    r2 = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "acknowledge_partial": True}).json()
    assert r2["calculation"] is not None
    assert r2["calculation_warning"] and "Partial document" in r2["calculation_warning"]


def test_report_uses_validated_not_stale():
    data = open("backend/samples/offer_A_fee_heavy.pdf", "rb").read()
    j = _analyze(data)
    f = dict(j["fields"])
    # Consistent edit: deducted fee is 3000, so sanctioned must stay net+3000
    f["sanctioned_amount"] = dict(f["sanctioned_amount"])
    f["sanctioned_amount"]["value"] = 49000.0
    f["sanctioned_amount"]["edited"] = True
    f["net_disbursed_amount"] = dict(f["net_disbursed_amount"])
    f["net_disbursed_amount"]["value"] = 46000.0
    f["net_disbursed_amount"]["edited"] = True
    r = c.post("/report_json", json={"fields": f, "is_digital_loan": True, "lang": "en"})
    assert r.status_code == 200
    import pymupdf
    text = "\n".join(p.get_text() for p in pymupdf.open(stream=r.content, filetype="pdf"))
    assert "46000" in text.replace(",", "")
    assert "24.48" not in text
    assert "26.77" in text
