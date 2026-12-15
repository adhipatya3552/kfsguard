"""RBI's official KFS format (circular of 15-Apr-2024, Annex A/B/C) is read correctly, and its
row references are never mistaken for amounts."""
import os
from backend.extraction import extract_fields, extract_pages, extract_schedule
from backend.analysis import _analyze_fields

SAMPLE = os.path.join(os.path.dirname(__file__), "..", "samples", "offer_I_RBI_format.pdf")
TEXT = [{"page": 1, "mode": "text"}]


def _read(text):
    return extract_pages([(1, text)], TEXT)


def _sample():
    with open(SAMPLE, "rb") as f:
        return extract_fields("offer_I_RBI_format.pdf", f.read())


def test_offer_i_reads_every_official_row():
    f = _sample()
    want = {"kfs_proposal_no": "DEMO-I-001", "sanctioned_amount": 20000, "net_disbursed_amount": 19600,
            "loan_tenure_months": 24, "emi_amount": 970, "num_instalments": 24, "interest_rate": 15,
            "processing_fee": 240, "third_party_charges": 160, "other_charges_re": 0, "disclosed_apr": 17.07,
            "total_amount_payable": 23274}
    for k, v in want.items():
        assert f[k]["value"] == v, (k, f[k]["value"])
    assert f["penal_charges"]["value"].startswith("2% per month")
    assert f["foreclosure_charges"]["value"] == "Nil"


def test_offer_i_apr_matches_rbi_illustration():
    r = _analyze_fields(_sample(), True)
    calc = r["calculation"]
    assert r["calculation_error"] is None and not r["calculation_warning"]
    # RBI prints 17.07% from the unrounded EPI 969.73; the KFS shows Rs 970, which gives 17.10%.
    assert abs(calc["nominal_apr_pct"] - 17.07) < 0.05
    st = {d["rule"]: d["status"] for d in r["disclosures"]}
    for rule in ("Contingent charges (penal, foreclosure)", "APR computation sheet", "Amortisation schedule",
                 "Fee disclosure: Other charges by the lender", "Fee disclosure: Third-party charges collected by the lender"):
        assert st[rule] == "found", rule


def test_fee_timing_inferred_only_when_net_reconciles():
    f = _sample()
    assert f["processing_fee"]["timing"] == f["third_party_charges"]["timing"] == "deducted_upfront"
    assert f["processing_fee"].get("timing_inferred")
    g = _read("Sanctioned Loan amount (in Rupees) 20,000\nNet disbursed amount (1-6) (in Rupees) 19,500\n"
              "(i) Processing fees One-time 240\n")
    assert g["processing_fee"]["timing"] == "unknown"      # Rs 500 gap vs Rs 240 fee: still asked


def test_row_reference_is_never_an_amount():
    f = _read("Net disbursed amount (1-6) (in Rupees)\nSome other line 5\n")
    assert f["net_disbursed_amount"]["value"] is None
    f = _read("Net disbursed amount (1-6) 97,820\n")
    assert f["net_disbursed_amount"]["value"] == 97820


def test_official_labels_on_one_line():
    f = _read("1 Loan proposal/ account No. HL/2026/00123 Type of Loan Personal Loan\n"
              "Loan term (year/months/days) 2 years\nNumber of EPIs 24\nEPI (₹) 4707.35\n"
              "Interest rate (%) and type (fixed or floating or hybrid) 12% Fixed\n")
    assert f["kfs_proposal_no"]["value"] == "HL/2026/00123"
    assert f["loan_tenure_months"]["value"] == 24
    assert f["emi_amount"]["value"] == 4707.35 and f["num_instalments"]["value"] == 24
    assert f["interest_rate"]["value"] == 12


def test_instalment_header_table():
    f = _read("Type of instalments Number of EPIs EPI (₹) Commencement of repayment, post sanction\n"
              "Monthly 36 3,321.43 30 days\n")
    assert f["num_instalments"]["value"] == 36 and f["emi_amount"]["value"] == 3321.43
    bad = _read("Sanctioned loan amount: Rs 1,00,000\nNet disbursed amount: Rs 1,00,000\n"
                "Type of instalments Number of EPIs EPI (₹)\nMonthly 36.5 3,321\n")
    r = _analyze_fields(bad, True)
    assert r["calculation"] is None and r["calculation_error"]   # a fractional count is refused, never rounded


def test_na_fee_rows_are_explicit_zero_and_never_borrow_the_next_row():
    f = _read("(iii) Valuation fees NA\n(iv) Any other (please specify) NA\n9 Annual Percentage Rate (APR) (%) 17.07%\n")
    assert f["other_charges_re"]["value"] == 0
    assert f["processing_fee"]["value"] is None


def test_amortisation_table_used_only_when_complete():
    rows = "\n".join(f"{k} {b:,} {p} {i} 970" for k, b, p, i in [(1, 20000, 720, 250), (2, 19280, 729, 241)])
    partial = extract_schedule([(1, "Repayment Schedule\n" + rows + "\n")])
    assert partial["status"] == "ambiguous" and partial["value"] is None   # 2 rows do not repay Rs 20,000
    bad_sum = extract_schedule([(1, "Repayment Schedule\n1 20,000 720 250 990\n2 19,280 729 241 970\n")])
    assert bad_sum["status"] == "ambiguous"                                # 720 + 250 is not 990


def test_total_payable_mismatch_is_reported():
    f = _sample()
    f["total_amount_payable"]["value"] = 25000.0
    w = _analyze_fields(f, True)["calculation_warning"] or ""
    assert "total repayable of Rs 25,000" in w


def test_browser_shaped_text():
    """PDF.js output (frontend/local/reader.mjs): cells joined by '   ' and an empty line after a
    header row. The instalment table must still be read, and a lone ',' is never a number."""
    f = _read("Type of instalments   Number of EPIs   EPI (Rs)   Commencement of repayment, post sanction \n\n"
              "Monthly   24   970   30 days\n"
              "a)   No. of instalments for payment of principal, in case of non-equated periodic loans   -\n")
    assert f["num_instalments"]["value"] == 24 and f["emi_amount"]["value"] == 970
    g = _read("a)   No. of instalments for payment of principal, in case of non-equated periodic loans   -\n")
    assert g["num_instalments"]["status"] == "missing"
