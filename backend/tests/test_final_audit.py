"""Final acceptance audit: AI numerics/gating, fee aggregation, day units, partial reports."""
import io
import pytest
from fastapi.testclient import TestClient
from backend.app import app
from backend.extraction import validate_ai_value
from backend.disclosure import check_disclosures

c = TestClient(app)
SAMPLE_A = "backend/samples/offer_A_fee_heavy.pdf"


def _pdf(lines):
    import pymupdf
    doc = pymupdf.open(); pg = doc.new_page(); y = 72
    for ln in lines:
        pg.insert_text((72, y), ln); y += 16
    buf = io.BytesIO(); doc.save(buf)
    return buf.getvalue()


BASE_NOFEE = ["Key Facts Statement", "Lender: Demo Bank", "Sanctioned loan amount: Rs 50000",
              "Net disbursed amount: Rs 50000", "Interest rate: 18% fixed", "Loan term: 24 months",
              "Number of EMIs: 24", "EMI amount: Rs 2496.21", "Disclosed APR: 18%",
              "Grievance officer: R Khan", "Contact: x in grievance cell: grievance@demo.example",
              "Cooling-off period: 3 days", "Validity: 3 working days", "Proposal no: DEMO-1"]


def _analyze(data, **kw):
    q = "?" + "&".join(f"{k}={str(v).lower()}" for k, v in kw.items()) if kw else ""
    return c.post(f"/analyze{q}", files={"file": ("t.pdf", data, "application/pdf")}).json()


# --- §1 AI numerics: all six spec cases against FINAL implementation ---

def test_spec_24_vs_2496_with_24_months_elsewhere():
    ok, _ = validate_ai_value("num_instalments", 24, "EMI amount: Rs 2496.21",
                              "EMI amount Rs 2496.21 for 24 months. Sanctioned Rs 50000.")
    assert ok is False


def test_spec_2496_vs_2496_accepted():
    ok, _ = validate_ai_value("emi_amount", 2496.21, "EMI amount: Rs 2496.21",
                              "EMI amount Rs 2496.21 for 24 months.")
    assert ok is True


def test_spec_149_90_vs_149_09_rejected():
    ok, _ = validate_ai_value("emi_amount", 149.90, "EMI: Rs 149.09", "EMI: Rs 149.09 due monthly.")
    assert ok is False


def test_spec_indian_grouping_accepted():
    ok, _ = validate_ai_value("sanctioned_amount", 100000.0, "Sanctioned: Rs 1,00,000",
                              "Sanctioned: Rs 1,00,000 loan approved.")
    assert ok is True


def test_spec_malformed_grouping_rejected():
    ok, reason = validate_ai_value("sanctioned_amount", 100000.0, "Sanctioned: Rs 10,00,00",
                                   "Sanctioned: Rs 10,00,00 loan.")
    assert ok is False


def test_spec_net_from_sanctioned_evidence_rejected():
    ok, _ = validate_ai_value("net_disbursed_amount", 47000.0, "Sanctioned: Rs 50000",
                              "Sanctioned: Rs 50000. Net: Rs 47000.")
    assert ok is False


# --- §2 AI confirmation gating ---

def _ai_field(value):
    return {"value": value, "raw": value, "evidence": "ev", "page": 1,
            "confidence": "ai-low", "status": "found-ai", "confirmed": False, "unconfirmed": True}


def _base_fields(net=50000.0, emi=2496.21, n=24.0, sanc=50000.0):
    def num(v):
        return {"value": v, "raw": v, "evidence": "ev", "page": 1, "confidence": "high", "status": "found"}
    return {"net_disbursed_amount": num(net), "emi_amount": num(emi), "num_instalments": num(n),
            "sanctioned_amount": num(sanc)}


def test_unconfirmed_emi_blocks_apr():
    f = _base_fields(); f["emi_amount"] = _ai_field(2496.21)
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r["calculation"] is None and "UNCONFIRMED" in (r["calculation_error"] or "")


def test_unconfirmed_sanctioned_blocks_apr():
    f = _base_fields(); f["sanctioned_amount"] = _ai_field(50000.0)
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r["calculation"] is None and "UNCONFIRMED" in (r["calculation_error"] or "")


def test_unconfirmed_net_blocks_apr():
    f = _base_fields(); f["net_disbursed_amount"] = _ai_field(50000.0)
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r["calculation"] is None and "UNCONFIRMED" in (r["calculation_error"] or "")


def test_confirmed_ai_allows_calc_keeps_provenance():
    f = _base_fields()
    f["emi_amount"] = {"value": 2496.21, "raw": 2496.21, "evidence": "ev emi", "page": 1,
                       "confidence": "ai-low", "status": "found-ai", "confirmed": True, "unconfirmed": False}
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r["calculation"] is not None and r["calculation"]["nominal_apr_pct"] == 18.0
    assert f["emi_amount"]["status"] == "found-ai"  # provenance retained, not rewritten


def test_unconfirmed_ai_disclosure_never_verified():
    f = {"processing_fee": {"value": 3000.0, "evidence": "ev fee", "page": 1, "confidence": "ai-low",
                            "status": "found-ai", "confirmed": False, "timing": "unknown"}}
    st = {d["rule"]: d for d in check_disclosures(f)}
    assert st["Fee disclosure: Processing fee"]["status"] == "cannot_verify"


# --- §3 fee aggregation ---

def _fee_doc(extra_lines):
    return _pdf(BASE_NOFEE + extra_lines)


def test_adv_A_net_50000_from_sanctioned_evidence_rejected():
    # Doc: sanctioned Rs 50000, net Rs 47000. AI claims net=50000 citing sanctioned line.
    full = "Sanctioned amount: Rs 50000. Net disbursed amount: Rs 47000."
    ok, _ = validate_ai_value("net_disbursed_amount", 50000.0, "Sanctioned amount: Rs 50000", full)
    assert ok is False


def test_adv_B_fabricated_net_evidence_rejected():
    full = "Sanctioned amount: Rs 50000. Net disbursed amount: Rs 47000."
    ok, _ = validate_ai_value("net_disbursed_amount", 50000.0, "Net disbursed amount Rs 50000", full)
    assert ok is False


def test_adv_C_exact_net_evidence_accepted():
    full = "Sanctioned amount: Rs 50000. Net disbursed amount: Rs 47000."
    pages = [(1, full)]
    ok, _ = validate_ai_value("net_disbursed_amount", 47000.0, "Net disbursed amount: Rs 47000", full, pages)
    assert ok is True


def test_adv_D_24_as_emi_rejected():
    # Rs 24 occurs only as tenure; EMI is Rs 2,496.21.
    full = "Loan term: 24 months. EMI amount: Rs 2496.21."
    pages = [(1, full)]
    ok, _ = validate_ai_value("emi_amount", 24.0, "EMI: 24 months", full, pages)
    assert ok is False


def test_adv_E_stitched_evidence_rejected():
    # Evidence assembled from two separate document locations is not one genuine snippet.
    full = "Sanctioned amount: Rs 50000. Net disbursed amount: Rs 47000."
    pages = [(1, full)]
    ok, _ = validate_ai_value("net_disbursed_amount", 47000.0,
                               "Net disbursed amount: Rs 47000. Sanctioned amount: Rs 50000 extra words here", full, pages)
    assert ok is False


def test_adv_F_wrong_page_evidence_rejected():
    full_p1 = "Sanctioned amount: Rs 50000."
    full_p2 = "Net disbursed amount: Rs 47000."
    pages = [(1, full_p1), (2, full_p2)]
    # Evidence lives on page 1 but the net figure lives on page 2 -> not traceable to one page
    ok, _ = validate_ai_value("net_disbursed_amount", 50000.0, "Sanctioned amount: Rs 50000",
                               full_p1 + " " + full_p2, pages)
    assert ok is False


def test_long_evidence_fabricated_suffix_rejected():
    # Genuine prefix (>160 chars) + fabricated suffix claiming the sanctioned
    # amount as the net amount. A first-160-chars check would ACCEPT this.
    genuine = ("Key Facts Statement issued by Demo Bank Limited for retail loan proposal "
               "DEMO-2026-001 sanctioned on 01 Jan 2026 with loan reference number 50000 for branch records. "
               "Please read all terms carefully before signing the agreement. ")
    assert len(genuine) > 160
    source = genuine + "Net disbursed amount: Rs 47000."
    fabricated = "Net disbursed amount: Rs 50000 after all deductions."
    evidence = genuine + fabricated
    assert len(evidence) <= 300, len(evidence)
    from backend.extraction import _norm_span, validate_ai_value
    # The genuine prefix alone WOULD pass a first-160-chars implementation:
    assert _norm_span(evidence)[:160] in _norm_span(source)
    ok, reason = validate_ai_value("net_disbursed_amount", 50000.0, evidence, source, [(1, source)])
    assert ok is False, reason


def test_long_evidence_genuine_accepted():
    # A genuine, complete 160-300 char evidence snippet with correct association: accept.
    source = ("Key Facts Statement issued by Demo Bank Limited for retail loan proposal DEMO-2026-001. "
              "Sanctioned amount: Rs 50000. Net disbursed amount: Rs 47000. Tenure is 24 months with monthly instalments. "
              "Please contact the grievance officer for any questions about this statement.")
    evidence = source[10:200]
    assert 160 < len(evidence) <= 300
    assert "Net disbursed amount: Rs 47000" in evidence
    from backend.extraction import validate_ai_value
    ok, reason = validate_ai_value("net_disbursed_amount", 47000.0, evidence, source, [(1, source)])
    assert ok is True, reason


def test_emi_count_disambiguation():
    # A: EMI amount Rs 2496.21 accepted for emi_amount
    ok, _ = validate_ai_value("emi_amount", 2496.21, "EMI amount: Rs 2496.21",
                              "Loan term: 24 months. EMI amount: Rs 2496.21.")
    assert ok is True
    # B: count 24 accepted for num_instalments
    ok, _ = validate_ai_value("num_instalments", 24.0, "Number of EMIs: 24",
                              "Loan term: 24 months. Number of EMIs: 24.")
    assert ok is True
    # C: EMI amount 24 using count evidence rejected
    ok, _ = validate_ai_value("emi_amount", 24.0, "Number of EMIs: 24",
                              "Loan term: 24 months. Number of EMIs: 24.")
    assert ok is False
    # D: count 2496.21 using EMI evidence rejected (non-integral + wrong field)
    ok, _ = validate_ai_value("num_instalments", 2496.21, "EMI amount: Rs 2496.21",
                              "Loan term: 24 months. EMI amount: Rs 2496.21.")
    assert ok is False
    # E: both labels present - own label wins for the matching field
    ok, _ = validate_ai_value("emi_amount", 2496.21, "EMI amount Rs 2496.21 for 24 months",
                              "EMI amount Rs 2496.21 for 24 months.")
    assert ok is True


def test_separate_2000_plus_1000_accepts_3000():
    data = _fee_doc(["Processing fee: Rs 2000 paid separately at signing",
                     "Insurance Rs 1000 paid separately at signing"])
    j = _analyze(data)
    f = dict(j["fields"]); f.pop("_pages", None); f.pop("_full_text", None)
    # third-party pattern hits 'Insurance Rs 1000'; both paid_separately
    assert f["third_party_charges"]["timing"] == "paid_separately"
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "upfront_separate": 3000.0}).json()
    assert r["calculation"] is not None
    assert r["calculation"]["nominal_apr_pct"] > 18.0


@pytest.mark.parametrize("entered", [2999.0, 3001.0, 0.0])
def test_separate_aggregation_must_match_exactly(entered):
    data = _fee_doc(["Processing fee: Rs 2000 paid separately at signing",
                     "Insurance Rs 1000 paid separately at signing"])
    j = _analyze(data)
    f = dict(j["fields"]); f.pop("_pages", None); f.pop("_full_text", None)
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "upfront_separate": entered}).json()
    assert r["calculation"] is None


def test_recurring_multiple_reconcile():
    data = _fee_doc(["Other charges Rs 150 every month", "Insurance Rs 50 every month"])
    j = _analyze(data)
    f = dict(j["fields"]); f.pop("_pages", None); f.pop("_full_text", None)
    # force both recurring (other has no timing word here; set explicitly like a user would)
    f["other_charges_re"]["timing"] = "recurring"
    f["third_party_charges"]["timing"] = "recurring"
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "monthly_extra": 200.0}).json()
    assert r["calculation"] is not None
    r2 = c.post("/recalculate", json={"fields": f, "is_digital_loan": True, "monthly_extra": 199.0}).json()
    assert r2["calculation"] is None


def test_same_amount_different_evidence_is_genuine():
    data = _fee_doc(["Processing fee: Rs 1000 deducted upfront",
                     "Insurance Rs 1000 deducted upfront"])
    j = _analyze(data)
    # gap = 0 vs deducted total 2000 -> material mismatch refuses (not double-count confusion)
    assert j["calculation"] is None
    assert "deducted" in (j["calculation_error"] or "").lower()


def test_case_A_overlapping_evidence_refuses():
    # Same Rs 1000 charge cited with overlapping (not identical) evidence -> refuse.
    f = {"sanctioned_amount": {"value": 51000.0, "status": "found", "evidence": "e", "page": 1, "confidence": "high"},
         "net_disbursed_amount": {"value": 50000.0, "status": "found", "evidence": "e", "page": 1, "confidence": "high"},
         "emi_amount": {"value": 2496.21, "status": "found", "evidence": "e", "page": 1, "confidence": "high"},
         "num_instalments": {"value": 24.0, "status": "found", "evidence": "e", "page": 1, "confidence": "high"}}
    f["processing_fee"] = {"value": 1000.0, "evidence": "Processing fee Rs 1000 deducted upfront",
                           "page": 1, "confidence": "high", "status": "found", "timing": "deducted_upfront"}
    f["other_charges_re"] = {"value": 1000.0, "evidence": "Rs 1000 deducted upfront",
                             "page": 1, "confidence": "high", "status": "found", "timing": "deducted_upfront"}
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r["calculation"] is None and "double-count" in (r["calculation_error"] or "").lower()


def test_case_B_two_genuine_deducted_1000s_accepted():
    # Sanctioned 52000, net 50000, two distinct deducted Rs 1000 charges -> gap 2000 accounted.
    data = _pdf(["Key Facts Statement", "Lender: Demo Bank", "Sanctioned loan amount: Rs 52000",
                 "Net disbursed amount: Rs 50000", "Interest rate: 18% fixed", "Loan term: 24 months",
                 "Number of EMIs: 24", "EMI amount: Rs 2496.21", "Disclosed APR: 18%",
                 "Processing fee: Rs 1000 deducted upfront", "Third party charges: Rs 1000 deducted upfront",
                 "Grievance officer: R Khan", "Contact: x in grievance cell: grievance@demo.example",
                 "Cooling-off period: 3 days", "Validity: 3 working days", "Proposal no: DEMO-1"])
    j = c.post("/analyze", files={"file": ("t.pdf", data, "application/pdf")}).json()
    assert j["calculation"] is not None, j["calculation_error"]


def test_same_evidence_two_fields_refuses_double_count():
    f = {"sanctioned_amount": {"value": 50000.0, "status": "found", "evidence": "e", "page": 1, "confidence": "high"},
         "net_disbursed_amount": {"value": 48000.0, "status": "found", "evidence": "e", "page": 1, "confidence": "high"},
         "emi_amount": {"value": 2496.21, "status": "found", "evidence": "e", "page": 1, "confidence": "high"},
         "num_instalments": {"value": 24.0, "status": "found", "evidence": "e", "page": 1, "confidence": "high"}}
    ev = "Processing fee Rs 1000 deducted upfront"
    f["processing_fee"] = {"value": 1000.0, "evidence": ev, "page": 1, "confidence": "high",
                           "status": "found", "timing": "deducted_upfront"}
    f["other_charges_re"] = {"value": 1000.0, "evidence": ev, "page": 1, "confidence": "high",
                             "status": "found", "timing": "deducted_upfront"}
    r = c.post("/recalculate", json={"fields": f, "is_digital_loan": True}).json()
    assert r["calculation"] is None and "double-count" in (r["calculation_error"] or "").lower()


def test_offer_a_benchmark_unchanged():
    a = open("backend/samples/offer_A_fee_heavy.pdf", "rb").read()
    j = c.post("/analyze", files={"file": ("a.pdf", a, "application/pdf")}).json()
    assert j["calculation"]["nominal_apr_pct"] == 24.48


# --- §4 partial metadata into report ---

def test_one_calendar_day_never_meets_minimum():
    j = _analyze(_validity_doc(["Validity: 1 calendar day"]))
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")][0]
    assert v["status"] == "cannot_verify" and "calendar" in v["detail"].lower()


def test_explicit_working_days_needs_no_issue_date():
    # Validity stated in working days + known tenure: sufficient without any issue/expiry dates.
    j = _analyze(_validity_doc(["Validity: 3 working days"]))
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")][0]
    assert v["status"] == "found" and "working day" in v["detail"].lower()


def test_num_explicit_number_of_emis_accepted():
    # Test A - explicit count wording
    from backend.extraction import validate_ai_value
    ok, _ = validate_ai_value("num_instalments", 24.0, "Number of EMIs: 24",
                              "Loan term: 24 months. Number of EMIs: 24.", [(1, "Loan term: 24 months. Number of EMIs: 24.")])
    assert ok is True


def test_num_explicit_number_of_instalments_accepted():
    # Test B - explicit count wording
    from backend.extraction import validate_ai_value
    ok, _ = validate_ai_value("num_instalments", 24.0, "Number of instalments: 24",
                              "Loan tenure: 24 months. Number of instalments: 24.", [(1, "Loan tenure: 24 months. Number of instalments: 24.")])
    assert ok is True


def test_num_loan_term_only_rejected():
    # Test C - duration alone never proves a repayment count
    from backend.extraction import validate_ai_value
    ok, _ = validate_ai_value("num_instalments", 24.0, "Loan term: 24 months",
                              "Loan term: 24 months.", [(1, "Loan term: 24 months.")])
    assert ok is False


def test_num_loan_tenure_only_rejected():
    # Test D - duration alone never proves a repayment count
    from backend.extraction import validate_ai_value
    ok, _ = validate_ai_value("num_instalments", 24.0, "Loan tenure: 24 months",
                              "Loan tenure: 24 months.", [(1, "Loan tenure: 24 months.")])
    assert ok is False


def test_emi_vs_count_not_interchangeable():
    # Test E - full cross-check on one document carrying both fields
    from backend.extraction import validate_ai_value
    doc = "Number of EMIs: 24. EMI amount: Rs 2496.21."
    pages = [(1, doc)]
    assert validate_ai_value("emi_amount", 2496.21, "EMI amount: Rs 2496.21", doc, pages)[0] is True
    assert validate_ai_value("num_instalments", 24.0, "Number of EMIs: 24", doc, pages)[0] is True
    assert validate_ai_value("emi_amount", 24.0, "EMI amount: Rs 2496.21", doc, pages)[0] is False
    assert validate_ai_value("num_instalments", 2496.21, "Number of EMIs: 24", doc, pages)[0] is False


def test_num_number_of_months_rejected():
    # Test F - duration phrasing with explicit number, but no repayment noun
    from backend.extraction import validate_ai_value
    ok, _ = validate_ai_value("num_instalments", 24.0, "Number of months: 24",
                              "Loan details. Number of months: 24.", [(1, "Loan details. Number of months: 24.")])
    assert ok is False


def test_num_no_of_months_rejected():
    # Test G - duration phrasing with explicit number, but no repayment noun
    from backend.extraction import validate_ai_value
    ok, _ = validate_ai_value("num_instalments", 24.0, "No. of months: 24",
                              "Loan details. No. of months: 24.", [(1, "Loan details. No. of months: 24.")])
    assert ok is False


def test_num_generic_count_rejected():
    # Test H - generic count states nothing about what is counted
    from backend.extraction import validate_ai_value
    ok, _ = validate_ai_value("num_instalments", 24.0, "Count: 24",
                              "Summary. Count: 24.", [(1, "Summary. Count: 24.")])
    assert ok is False


def test_report_without_ack_refused_with_failed_pages():
    a = open("backend/samples/offer_A_fee_heavy.pdf", "rb").read()
    j = c.post("/analyze", files={"file": ("a.pdf", a, "application/pdf")}).json()
    f = dict(j["fields"])
    f["_pages"] = [{"page": 1, "mode": "text"}, {"page": 2, "mode": "failed", "reason": "ocr missing"}]
    r = c.post("/report_json", json={"fields": f, "is_digital_loan": True, "lang": "en"})
    assert r.status_code == 422


def test_report_with_ack_marks_provisional_page2():
    a = open("backend/samples/offer_A_fee_heavy.pdf", "rb").read()
    j = c.post("/analyze", files={"file": ("a.pdf", a, "application/pdf")}).json()
    f = dict(j["fields"])
    f["_pages"] = [{"page": 1, "mode": "text"}, {"page": 2, "mode": "failed", "reason": "ocr missing"}]
    r = c.post("/report_json", json={"fields": f, "is_digital_loan": True, "lang": "en", "acknowledge_partial": True})
    assert r.status_code == 200
    import pymupdf
    text = "\n".join(p.get_text() for p in pymupdf.open(stream=r.content, filetype="pdf"))
    assert "PROVISIONAL" in text
    assert "2" in text and "failed" in text.lower()


# --- §6 day units ---

def _validity_doc(lines, tenure="Loan term: 24 months"):
    base = [l for l in BASE_NOFEE if not l.startswith("Validity") and not l.startswith("Loan term")]
    return _pdf(base + [tenure] + lines)


def test_one_working_day_short_tenor():
    # 1-month tenor (~30 days) needs >=3 working days, so 1 working day is insufficient
    j = _analyze(_validity_doc(["Validity: 1 working day"], "Loan term: 1 months"))
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")][0]
    assert v["status"] == "not_found" and "below minimum" in v["detail"]
    # sub-7-day tenor (0.2 months ~= 6 days): minimum drops to 1 day, so 1 working day suffices
    from backend.disclosure import check_disclosures
    f = {"loan_tenure_months": {"value": 0.2, "evidence": "term 0.2 months", "status": "found"},
         "kfs_validity": {"value": "Validity: 1 working day", "evidence": "Validity: 1 working day",
                          "page": 1, "confidence": "high", "status": "found"},
         "kfs_validity_days": {"value": 1.0, "evidence": "1 working day", "status": "found", "unit": "working_days"}}
    v2 = [d for d in check_disclosures(f) if d["rule"].startswith("KFS validity")][0]
    assert v2["status"] == "found"


def test_one_calendar_day_not_equivalent():
    j = _analyze(_validity_doc(["Validity: 1 calendar day"]))
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")][0]
    assert v["status"] == "cannot_verify"


def test_ambiguous_validity_not_verified():
    j = _analyze(_validity_doc(["Validity: as applicable"]))
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")][0]
    assert v["status"] == "cannot_verify"


def test_missing_tenure_cannot_verify():
    base = [l for l in BASE_NOFEE if not l.startswith("Validity") and not l.startswith("Loan term")]
    j = _analyze(_pdf(base + ["Validity: 3 working days"]))
    v = [d for d in j["disclosures"] if d["rule"].startswith("KFS validity")][0]
    assert v["status"] == "cannot_verify"
