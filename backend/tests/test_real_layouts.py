"""Layouts seen in real lenders' published KFS forms (December 2026 test against Jana SFB, IDFC FIRST
and CSB Bank forms). The bank files are not redistributed; each case is rebuilt here."""
import pymupdf
from backend.extraction import extract_fields, extract_pages, _page_lines

TEXT = [{"page": 1, "mode": "text"}]


def _read(text):
    return extract_pages([(1, text)], TEXT)


def _overlay_pdf(rows, value_dy=-3.0, footnote=None):
    """A ready-made form whose labels are drawn first and whose figures are printed afterwards
    (a separate layer), slightly off the label baseline, as lender systems do."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 100
    for label, _ in rows:
        page.insert_text((60, y), label, fontsize=11, fontname="helv")
        if footnote and label == footnote:
            page.insert_text((60 + pymupdf.get_text_length(label, "helv", 11) + 1, y - 4), "3", fontsize=6, fontname="helv")
        y += 20
    y = 100
    for _, value in rows:
        if value:
            page.insert_text((360, y + value_dy), value, fontsize=8, fontname="helv")
        y += 20
    return doc


def test_figures_printed_as_a_separate_layer_sit_beside_their_labels():
    doc = _overlay_pdf([("Loan proposal/ account No.", "JSFB/PL/2026/0457"), ("Sanctioned Loan amount (in Rupees)", "50,000"),
                        ("Loan term (year/months/days)", "36 months"), ("Annual Percentage Rate (APR) (%)", "17.17%")])
    f = extract_fields("overlay.pdf", doc.tobytes())
    assert f["kfs_proposal_no"]["value"] == "JSFB/PL/2026/0457"
    assert f["sanctioned_amount"]["value"] == 50000 and f["loan_tenure_months"]["value"] == 36
    assert f["disclosed_apr"]["value"] == 17.17


def test_footnote_marker_is_never_a_value():
    blank = _overlay_pdf([("Sanctioned Loan amount (in Rupees)", None), ("3   Disbursal schedule", None),
                          ("Loan term (year/months/days)", None)], footnote="Sanctioned Loan amount (in Rupees)")
    assert "3" not in _page_lines(blank[0]).splitlines()[0]
    assert extract_fields("blank.pdf", blank.tobytes())["sanctioned_amount"]["value"] is None
    filled = _overlay_pdf([("Sanctioned Loan amount (in Rupees)", "50,000")], footnote="Sanctioned Loan amount (in Rupees)")
    assert extract_fields("filled.pdf", filled.tobytes())["sanctioned_amount"]["value"] == 50000


def test_blank_official_form_invents_nothing():
    """Browser-shaped text of a blank Annex A (labels, row numbers and footnote lines only)."""
    f = _read("1   Loan proposal/ account No.   Type of Loan\n2   Sanctioned Loan amount (in Rupees)\n3   Disbursal schedule\n"
              "4   Loan term (year/months/days)\n5   Instalment details\n"
              "Type of instalments   Number of EPIs   EPI   (₹)   C   ommencement of   r   epayment   , post sanction\n"
              "8   Fee/ Charges\n(i)   Processing fees\n(ii)   Insurance charges\n9   Annual Percentage Rate (APR) (%)\n"
              "(i)   Penal charges, if any, in case of delayed payment\n(iii)   Foreclosure charges, if applicable\n"
              "Penal Charges (Applicable on the overdue Amount)\nForeclosure Charges (on the sanctioned loan amount)\n\n"
              "1. Charges will be in addition to the interest.\n"
              "8. The Bank shall, without reference to or any intimation to the Borrower, be absolutely entitled\n"
              "B. Grievance Redressal Mechanism:   Customers can register complaints through various channels\n")
    for k in ("kfs_proposal_no", "lender_name", "sanctioned_amount", "loan_tenure_months", "emi_amount", "num_instalments",
              "processing_fee", "third_party_charges", "disclosed_apr", "penal_charges", "foreclosure_charges", "grievance_officer"):
        assert f[k]["value"] is None, (k, f[k]["value"])


def test_number_after_a_table_heading_is_not_the_count():
    assert _read("Type of instalments   Number of EPIs   EPI (   )   2\nsanction\n")["num_instalments"]["value"] is None


def test_percentage_on_another_row_is_not_the_apr():
    f = _read("financed by the Bank). (APR) (%)\n10   Schedule of disbursement as per terms and conditions\n100% upfront for single\n")
    assert f["disclosed_apr"]["value"] is None
    assert _read("Annual Percentage rate (APR) (%)\n22.98%\n")["disclosed_apr"]["value"] == 22.98


def test_split_words_in_the_instalment_heading():
    f = _read("Type of instalments   Number of EPIs   EPI   (₹)   C   ommencement of   r   epayment   , post sanction\n"
              "Monthly   36   1,733.27   30 days\n(iv)   Any other (please   specify)   NA\n")
    assert f["num_instalments"]["value"] == 36 and f["emi_amount"]["value"] == 1733.27
    assert f["other_charges_re"]["value"] == 0
