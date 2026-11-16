"""Phase 3.2: strict AI numerics, confirmed/unconfirmed, fee reconciliation,
calendar/working days, partial-page metadata into reports."""
import io
import pytest
from fastapi.testclient import TestClient
from backend.app import app
from backend.extraction import validate_ai_value
from backend.disclosure import check_disclosures

c = TestClient(app)
FULL = "Key Facts: EMI amount Rs 2496.21 for 24 months. Sanctioned Rs 50000."


def test_ai_24_vs_2496_rejected():
    ok, reason = validate_ai_value("num_instalments", 24, "EMI amount: Rs 2496.21", FULL)
    assert ok is False


def test_ai_2496_vs_2496_accepted():
    ok, _ = validate_ai_value("emi_amount", 2496.21, "EMI amount: Rs 2496.21", FULL)
    assert ok is True


def test_ai_149_90_vs_149_09_rejected():
    ok, _ = validate_ai_value("emi_amount", 149.90, "EMI: Rs 149.09", "EMI: Rs 149.09 due")
    assert ok is False


def test_ai_bad_thousands_separator_rejected():
    ok, reason = validate_ai_value("emi_amount", 100000.0, "EMI: Rs 10,00,00", "EMI: Rs 10,00,00 total")
    assert ok is False and ("malformed" in reason or "manual review" in reason)


def test_ai_indian_grouping_accepted():
    ok, _ = validate_ai_value("sanctioned_amount", 100000.0, "Sanctioned: Rs 1,00,000", "Sanctioned: Rs 1,00,000 loan")
    assert ok is True


def test_ai_evidence_from_unrelated_field_rejected():
    # Value belongs to net, evidence shows sanctioned figure
    ok, _ = validate_ai_value("net_disbursed_amount", 47000.0, "Sanctioned: Rs 50000", "Sanctioned: Rs 50000. Net: Rs 47000.")
    assert ok is False


def test_unconfirmed_ai_never_verified():
    f = {"grievance_contact": {"value": "g@x.example", "evidence": "g@x.example", "page": 1,
                               "confidence": "ai-low", "status": "found-ai", "confirmed": False,
                               "linked_to_grievance": True}}
    st = {d["rule"]: d for d in check_disclosures(f)}
    assert st["Grievance contact (email/phone, linked to grievance section)"]["status"] == "cannot_verify"


def test_confirmed_ai_counts_but_keeps_provenance():
    f = {"grievance_contact": {"value": "g@x.example", "evidence": "g@x.example", "page": 1,
                               "confidence": "ai-low", "status": "found-ai", "confirmed": True,
                               "linked_to_grievance": True}}
    st = {d["rule"]: d for d in check_disclosures(f)}
    c0 = st["Grievance contact (email/phone, linked to grievance section)"]
    assert c0["status"] == "found"
    assert "USER-CONFIRMED" in c0["detail"] or "confirmed" in c0["detail"].lower()


def _pdf(lines):
    import pymupdf
    doc = pymupdf.open(); pg = doc.new_page(); y = 72
    for ln in lines:
        pg.insert_text((72, y), ln); y += 16
    buf = io.BytesIO(); doc.save(buf)
    return buf.getvalue()


BASE = ["Key Facts Statement", "Lender: Demo Bank", "Sanctioned loan amount: Rs 50000",
        "Net disbursed amount: Rs 47000", "Interest rate: 18% fixed", "Loan term: 24 months",
        "Number of EMIs: 24", "EMI amount: Rs 2496.21", "Disclosed APR: 18%",
        "Grievance officer: R Khan", "Contact: x in grievance cell: grievance@demo.example",
        "Cooling-off period: 3 days", "Proposal no: DEMO-1"]


def test_trivial_separate_amount_refused():
    data = _pdf(BASE + ["Processing fee: Rs 3000 paid separately at signing"])
    j = c.post("/analyze", files={"file": ("t.pdf", data, "application/pdf")}).json()
    assert j["calculation"] is None
    # entering Rs 1 must not unlock it
    f = dict(j["fields"]); f.pop("_pages", None); f.pop("_full_text", None)
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "upfront_separate": 1.0}).json()
    assert r["calculation"] is None and "1.00" in (r["calculation_error"] or "")
    # exact amount unlocks with full-scope APR (separately-paid on top of net 47000
    # costs more than the deducted case: ~31.59% nominal, not 24.48%)
    r2 = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "upfront_separate": 3000.0}).json()
    assert r2["calculation"] is not None
    assert abs(r2["calculation"]["nominal_apr_pct"] - 31.585) < 0.35
    assert r2["calculation"]["nominal_apr_pct"] > 24.48


def test_recurring_reconcile():
    data = _pdf(BASE + ["Monthly charge Rs 100 every month"])
    j = c.post("/analyze", files={"file": ("t.pdf", data, "application/pdf")}).json()
    f = dict(j["fields"]); f.pop("_pages", None); f.pop("_full_text", None)
    # timing 'recurring' detected? other_charges pattern needs 'other charges' - craft explicit field
    f["other_charges_re"] = {"value": 100.0, "raw": "100", "evidence": "Monthly charge Rs 100 every month",
                             "page": 1, "confidence": "medium", "status": "found", "timing": "recurring"}
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "monthly_extra": 50.0}).json()
    assert r["calculation"] is None and "100.00" in (r["calculation_error"] or "")
    r2 = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "monthly_extra": 100.0}).json()
    assert r2["calculation"] is not None and r2["calculation"]["nominal_apr_pct"] > 24.48


def test_deducted_mismatch_blocks():
    data = _pdf([l.replace("Rs 47000", "Rs 46000") for l in BASE] + ["Processing fee: Rs 3000 deducted upfront"])
    j = c.post("/analyze", files={"file": ("t.pdf", data, "application/pdf")}).json()
    assert j["calculation"] is None and "discrepancy" in (j["calculation_error"] or "").lower()


def test_calendar_days_not_equivalent():
    data = _pdf(BASE + ["Validity: 3 calendar days"])
    j = c.post("/analyze", files={"file": ("t.pdf", data, "application/pdf")}).json()
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")][0]
    assert v["status"] == "cannot_verify" and "calendar" in v["detail"].lower()


def test_working_days_meets_minimum():
    data = _pdf(BASE + ["Validity: 3 working days"])
    j = c.post("/analyze", files={"file": ("t.pdf", data, "application/pdf")}).json()
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")][0]
    assert v["status"] == "found"


def test_partial_pages_survive_into_report():
    a = open("backend/samples/offer_A_fee_heavy.pdf", "rb").read()
    j = c.post("/analyze", files={"file": ("a.pdf", a, "application/pdf")}).json()
    f = dict(j["fields"])
    f["_pages"] = [{"page": 1, "mode": "text"}, {"page": 2, "mode": "failed", "reason": "ocr missing"}]
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r["calculation"] is None and "INCOMPLETE" in (r["calculation_error"] or "")
    r2 = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "acknowledge_partial": True}).json()
    assert r2["calculation"] is not None and "Partial" in (r2["calculation_warning"] or "")
    rp = c.post("/report_json", json={"fields": f, "is_digital_loan": True, "lang": "en", "acknowledge_partial": True})
    assert rp.status_code == 200
    import pymupdf
    text = "\n".join(p.get_text() for p in pymupdf.open(stream=rp.content, filetype="pdf"))
    assert "provisional" in text.lower() or "partial" in text.lower()
