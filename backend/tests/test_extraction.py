"""Extraction tests: 5 samples, EMI fix, zero vs missing, evidence/page, no invented values."""
import os
from backend.extraction import extract_fields, extract_pages

S = os.path.join(os.path.dirname(__file__), "..", "samples")


def test_ocr_count_requires_one_label_and_emi_evidence_on_same_page():
    def count(text, mode="scanned-ocr"):
        return extract_pages([(1, text)], [{"page": 1, "mode": mode}])["num_instalments"]

    for label in ["Number of EMls: 24", "Number of EMs: 24"]:
        text = label + "\nEMI amount: Rs 2496.21"
        field = count(text)
        assert field["value"] == 24 and field["source"] == "ocr" and field["needs_review"]
        assert field["evidence"] == label
        assert count(label)["value"] is None
        assert count(text, "text")["value"] is None
        assert count(text + "\nNumber of EMs: 36")["value"] is None
        assert count(text.replace("24\n", "24.5\n"))["value"] is None

def _load(name):
    with open(os.path.join(S, name), "rb") as f:
        return extract_fields(name, f.read())

def test_offer_a_amounts():
    fl = _load("offer_A_fee_heavy.pdf")
    assert fl["sanctioned_amount"]["value"] == 50000.0
    assert fl["net_disbursed_amount"]["value"] == 47000.0
    assert abs(fl["emi_amount"]["value"] - 2496.21) < 0.01, f"EMI bug: {fl['emi_amount']}"
    assert fl["num_instalments"]["value"] == 24.0
    assert fl["processing_fee"]["value"] == 3000.0

def test_offer_b_zero_fee_is_present():
    fl = _load("offer_B_zero_fee.pdf")
    assert fl["processing_fee"]["value"] == 0.0
    assert fl["processing_fee"]["status"] == "found"

def test_emi_not_count():
    for name in ["offer_A_fee_heavy.pdf", "offer_B_zero_fee.pdf", "offer_C_missing_grievance.pdf", "offer_D_missing_charges.pdf"]:
        fl = _load(name)
        if fl["emi_amount"]["value"] is not None:
            assert fl["emi_amount"]["value"] > 100, f"{name} EMI regression: {fl['emi_amount']['value']}"

def test_missing_net_stays_none():
    # Craft minimal doc without net line: must NOT invent sanctioned as net
    import io
    try:
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Key Facts Statement\nSanctioned loan amount: Rs 25000\nEMI amount: Rs 1000\nNumber of EMIs: 12")
        buf = io.BytesIO(); doc.save(buf); data = buf.getvalue()
    except Exception:
        return  # pymupdf unavailable in test env
    fl = extract_fields("mini.pdf", data)
    assert fl["sanctioned_amount"]["value"] == 25000.0
    assert fl["net_disbursed_amount"]["value"] is None
    assert fl["net_disbursed_amount"]["status"] == "missing"

def test_evidence_and_page():
    fl = _load("offer_A_fee_heavy.pdf")
    for key in ["sanctioned_amount", "net_disbursed_amount", "emi_amount"]:
        f = fl[key]
        assert f["evidence"], key
        assert f["page"] == 1, key
        assert f["confidence"] in ("high", "medium"), key
        assert f["status"] == "found", key

def test_all_five_parse():
    import glob
    files = sorted(glob.glob(os.path.join(S, "*.pdf")))
    assert len(files) >= 5
    for p in files:
        with open(p, "rb") as f:
            fl = extract_fields(os.path.basename(p), f.read())
        assert isinstance(fl, dict) and "sanctioned_amount" in fl
