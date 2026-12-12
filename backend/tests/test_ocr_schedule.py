"""OCR (scans + phone photos) and dated / irregular-schedule APR (2026-12-12)."""
import datetime as dt, io, os
import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from backend.app import app
from backend.finance import AprError, calculate_kfs_apr, calculate_schedule_apr, months_between
from backend.extraction import extract_schedule, parse_date, tesseract_status, _fee_timing_for, extract_fields

client = TestClient(app)
SAMPLES = os.path.join(os.path.dirname(__file__), "..", "samples")
HAS_OCR = tesseract_status().get("exe", False)
needs_ocr = pytest.mark.skipif(not HAS_OCR, reason="Tesseract executable not installed")


def _post(name, data=None, mime="application/pdf"):
    data = data if data is not None else open(os.path.join(SAMPLES, name), "rb").read()
    return client.post("/analyze", files={"file": (name, data, mime)})


def _pdf(lines):
    doc = pymupdf.open(); pg = doc.new_page(); y = 60
    for ln in lines:
        pg.insert_text((50, y), ln, fontsize=10); y += 15
    return doc.tobytes()


BASE = ["Key Facts Statement", "Lender: Demo Bank (fictional)", "KFS proposal no: T-1",
        "Sanctioned loan amount: Rs 50,000", "Net disbursed amount: Rs 50,000", "Interest rate: 18% fixed"]


# ---------------- finance engine -------------------------------------------------------

def test_equal_schedule_reproduces_annex_b_exactly():
    a = calculate_kfs_apr(47000, 2496.21, 24, 50000)
    b = calculate_schedule_apr(47000, [(k, 2496.21) for k in range(1, 25)])
    assert abs(a.nominal_apr - b.nominal_apr) < 1e-12
    rbi = calculate_schedule_apr(19600, [(k, 969.732960939) for k in range(1, 25)])
    assert round(rbi.nominal_apr * 100, 2) == 17.07


def test_step_up_with_later_charge():
    s = [(k, 2000) for k in range(1, 7)] + [(k, 3300) for k in range(7, 25)] + [(12, 500)]
    r = calculate_schedule_apr(58800, s)
    assert round(r.nominal_apr * 100, 3) == 18.503 and r.total_repayable == 71900


def test_later_charge_raises_apr_and_timing_matters():
    base = [(k, 2496.21) for k in range(1, 25)]
    early = calculate_schedule_apr(50000, base + [(1, 1000)]).nominal_apr
    late = calculate_schedule_apr(50000, base + [(24, 1000)]).nominal_apr
    plain = calculate_schedule_apr(50000, base).nominal_apr
    assert plain < late < early          # the same rupee costs more the earlier you pay it


def test_balloon_and_skipped_months():
    s = [(k, 1000) for k in range(4, 24)] + [(24, 31000)]
    r = calculate_schedule_apr(45000, s)
    assert 0.05 < r.nominal_apr < 0.40


def test_dates_convert_by_actual_days():
    d0 = dt.date(2026, 12, 5)
    assert abs(months_between(d0, dt.date(2027, 12, 5)) - 12.0) < 1e-9
    rows = [(months_between(d0, dt.date(2027, m, 5)), 8800) for m in range(1, 7)]
    r = calculate_schedule_apr(50000, rows)
    assert 0.15 < r.nominal_apr < 0.25


@pytest.mark.parametrize("rows,msg", [
    ([], "empty"), ([(0, 1000)], "at or before disbursal"), ([(1, -5)], "> 0"),
    ([(1, float("nan"))], "invalid amount"), ([(1, 1000)], "LESS than"), ([(601, 99999999)], "outside scope"),
    ([("x", 1000)], "invalid month"),
])
def test_schedule_refusals(rows, msg):
    with pytest.raises(AprError, match=msg):
        calculate_schedule_apr(50000, rows)


# ---------------- schedule extraction --------------------------------------------------

def test_parse_date_formats():
    assert parse_date("05-Jan-2027") == dt.date(2027, 1, 5)
    assert parse_date("05/01/2027") == dt.date(2027, 1, 5)          # day-first (India)
    assert parse_date("2027-01-05") == dt.date(2027, 1, 5)
    assert parse_date("31/02/2027") is None and parse_date("soon") is None


def test_extract_ranges_and_charges():
    s = extract_schedule([(1, "Repayment schedule:\nMonths 1-3: Rs 2,000 per month\nMonths 4-6: Rs 3,000 per month\n"
                              "Month 6: Annual fee Rs 500\n")])
    assert s["status"] == "found" and len(s["value"]) == 7
    assert [r["kind"] for r in s["value"]].count("charge") == 1


def test_extract_dated_rows_need_disbursal_date():
    txt = "Repayment schedule\n1  05-Jan-2027  Rs 8,800\n2  05-Feb-2027  Rs 8,800\n"
    assert extract_schedule([(1, txt)])["status"] == "needs_disbursal_date"
    s = extract_schedule([(1, "Disbursal date: 05-Dec-2026\n" + txt)])
    assert s["status"] == "found" and s["disbursal_date"] == "2026-12-05" and s["value"][0]["due"] == "2027-01-05"


def test_ambiguous_schedule_is_never_used():
    s = extract_schedule([(1, "Repayment schedule\n1  50,000  1,746  750  Rs 2,496\nMonths 2-24: Rs 2,496\n")])
    assert s["status"] == "ambiguous" and s["value"] is None and s["ambiguous_rows"]


def test_fee_timing_not_polluted_by_neighbour_line():
    f = extract_fields("t.pdf", _pdf(BASE + ["Processing fee: Rs 1,200 deducted upfront",
                                             "Other charges: Rs 500 annual maintenance charge payable at month 12"]))
    assert f["processing_fee"]["timing"] == "deducted_upfront"
    assert f["other_charges_re"]["timing"] == "later_oneoff"      # was: 'deducted_upfront' from the line above
    assert _fee_timing_for({"evidence": "Processing fee: Rs 2000",
                            "context": "Processing fee: Rs 2000\n(deducted from disbursal)"}) == "deducted_upfront"
    assert _fee_timing_for({"evidence": "Processing fee: Rs 2000",
                            "context": "Upfront fee Rs 9\nProcessing fee: Rs 2000\nEMI Rs 10"}) == "unknown"


# ---------------- API: schedule mode ---------------------------------------------------

def test_offer_f_dated_schedule_end_to_end():
    j = _post("offer_F_irregular_schedule.pdf").json()
    c = j["calculation"]
    assert c and c["method"] == "dated_schedule" and c["schedule_rows"] == 25 and c["nominal_apr_pct"] == 18.503
    assert abs(c["apr_difference_pp"]) < 0.01 and not j["calculation_error"]
    st = {d["rule"]: d["status"] for d in j["disclosures"]}
    assert st["Amortisation schedule"] == "found" and st["Repayment instalments (EMI count + amount)"] == "found"
    assert "irregular schedule" in j["explanation_en"] and "अनियमित" in j["explanation_hi"]


def test_clearing_schedule_restores_old_refusal():
    f = _post("offer_F_irregular_schedule.pdf").json()["fields"]
    f["emi_amount"] = {"value": 2900.0, "status": "found", "edited": True}       # pretend an equal EMI was stated
    f["num_instalments"] = {"value": 24.0, "status": "found", "edited": True}
    f["repayment_schedule"] = {**f["repayment_schedule"], "value": None, "status": "cleared"}
    j = client.post("/recalculate", json={"fields": f}).json()
    assert j["calculation"] is None and "later one-off" in j["calculation_error"].lower()


def test_later_fee_must_match_charge_rows():
    f = _post("offer_F_irregular_schedule.pdf").json()["fields"]
    f["repayment_schedule"]["value"] = [r for r in f["repayment_schedule"]["value"] if r["kind"] != "charge"]
    f["repayment_schedule"]["status"] = "user"
    j = client.post("/recalculate", json={"fields": f}).json()
    assert j["calculation"] is None and "charge rows total Rs 0.00" in j["calculation_error"]


def test_user_schedule_unlocks_incomplete_offer_e():
    f = _post("offer_E_incomplete_schedule.pdf").json()["fields"]
    f["repayment_schedule"] = {"status": "user", "source": "user", "disbursal_date": "2026-12-05",
                               "value": [{"due": f"2027-{m:02d}-05", "amount": 4200, "kind": "instalment"} for m in range(1, 7)]}
    j = client.post("/recalculate", json={"fields": f}).json()
    assert j["calculation"] and j["calculation"]["method"] == "dated_schedule", j["calculation_error"]
    f["repayment_schedule"]["disbursal_date"] = None
    j2 = client.post("/recalculate", json={"fields": f}).json()
    assert j2["calculation"] is None and "disbursal date" in j2["calculation_error"]


def test_malformed_user_rows_refused_not_500():
    f = _post("offer_E_incomplete_schedule.pdf").json()["fields"]
    for bad in (["x"], [{"month": 1, "amount": "abc"}], [{"amount": 100}], [{"month": 1, "amount": 100, "kind": "charge"}]):
        f["repayment_schedule"] = {"status": "user", "value": bad}
        r = client.post("/recalculate", json={"fields": f})
        assert r.status_code == 200 and r.json()["calculation"] is None and "REFUSED" in r.json()["calculation_error"]


def test_ambiguous_document_schedule_refuses():
    data = _pdf(BASE + ["Number of EMIs: 24", "EMI amount: Rs 2496.21", "Repayment schedule",
                        "1  50,000  1,746  750  Rs 2,496"])
    j = _post("amb.pdf", data).json()
    assert j["calculation"] is None and "could not be read reliably" in j["calculation_error"]


def test_report_contains_schedule_table():
    f = _post("offer_F_irregular_schedule.pdf").json()["fields"]
    r = client.post("/report_json", json={"fields": f})
    assert r.status_code == 200
    text = "".join(p.get_text() for p in pymupdf.open(stream=r.content, filetype="pdf"))
    assert "Repayment schedule used for APR (25 payments)" in text and "18.503" in text and "Dated repayment schedule" in text


def test_equal_emi_documents_unchanged():
    for n, apr in (("offer_A_fee_heavy.pdf", 24.48), ("offer_B_zero_fee.pdf", 18.0)):
        c = _post(n).json()["calculation"]
        assert c["nominal_apr_pct"] == apr and c["method"] == "equal_monthly"


# ---------------- OCR ------------------------------------------------------------------

def test_samples_endpoint_serves_photo():
    assert "offer_H_phone_photo_of_B.jpg" in client.get("/samples").json()["samples"]
    r = client.get("/sample/offer_H_phone_photo_of_B.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert client.get("/sample/..%5Capp.py").status_code in (400, 404)


@needs_ocr
def test_scanned_pdf_matches_text_pdf():
    a = _post("offer_A_fee_heavy.pdf").json()
    g = _post("offer_G_scanned_copy_of_A.pdf").json()
    assert g["pages"][0]["mode"] == "scanned-ocr" and g["pages"][0]["ocr_conf"] > 80
    for k in ("sanctioned_amount", "net_disbursed_amount", "emi_amount", "num_instalments", "processing_fee", "disclosed_apr"):
        assert g["fields"][k]["value"] == a["fields"][k]["value"], k
        assert g["fields"][k]["source"] == "ocr"
    assert g["calculation"]["nominal_apr_pct"] == 24.48
    assert "read by OCR" in g["calculation_warning"]


@needs_ocr
def test_phone_photo_matches_text_pdf():
    b = _post("offer_B_zero_fee.pdf").json()
    h = _post("offer_H_phone_photo_of_B.jpg", mime="image/jpeg").json()
    assert h["pages"][0]["mode"].startswith("image-ocr")
    for k in ("sanctioned_amount", "net_disbursed_amount", "emi_amount", "num_instalments", "processing_fee"):
        assert h["fields"][k]["value"] == b["fields"][k]["value"], k   # was: sanctioned misread as 1081
    assert h["calculation"]["nominal_apr_pct"] == 18.0


@needs_ocr
def test_sideways_photo_is_rotated_back():
    img = Image.open(os.path.join(SAMPLES, "offer_H_phone_photo_of_B.jpg")).rotate(90, expand=True)
    buf = io.BytesIO(); img.save(buf, format="JPEG", quality=85)
    j = _post("sideways.jpg", buf.getvalue(), "image/jpeg").json()
    assert j["fields"]["emi_amount"]["value"] == 2496.21 and j["calculation"]["nominal_apr_pct"] == 18.0


@needs_ocr
def test_png_scan_of_irregular_schedule():
    pix = pymupdf.open(os.path.join(SAMPLES, "offer_F_irregular_schedule.pdf"))[0].get_pixmap(dpi=200)
    j = _post("f_scan.png", pix.tobytes("png"), "image/png").json()
    c = j["calculation"]
    assert c and c["method"] == "dated_schedule" and c["nominal_apr_pct"] == 18.503, j["calculation_error"]


@needs_ocr
def test_devanagari_page_uses_hindi():
    font = None
    for path in ("C:/Windows/Fonts/Nirmala.ttc", "C:/Windows/Fonts/Nirmala.ttf", "C:/Windows/Fonts/mangal.ttf"):
        if os.path.isfile(path):
            font = ImageFont.truetype(path, 44); break
    if font is None:
        pytest.skip("no Devanagari font")
    img = Image.new("RGB", (1600, 500), "white"); d = ImageDraw.Draw(img)
    d.text((40, 40), "मुख्य तथ्य विवरण", font=font, fill="black")
    d.text((40, 140), "स्वीकृत ऋण राशि: Rs 50,000", font=font, fill="black")
    d.text((40, 240), "शिकायत अधिकारी का ईमेल लिखित में माँगें", font=font, fill="black")
    buf = io.BytesIO(); img.save(buf, format="PNG")
    r = _post("hindi.png", buf.getvalue(), "image/png")
    assert r.status_code == 200
    assert "hin" in r.json()["pages"][0]["mode"]


def test_unreadable_images_rejected_cleanly():
    assert _post("x.png", b"\x89PNG\r\n\x1a\n" + b"junk" * 10, "image/png").status_code == 400
    if HAS_OCR:
        blank = io.BytesIO(); Image.new("RGB", (800, 600), "white").save(blank, format="PNG")
        r = _post("blank.png", blank.getvalue(), "image/png")
        assert r.status_code == 400 and "no readable text" in r.json()["detail"].lower()


def test_missing_tesseract_still_fails_safely(monkeypatch):
    import backend.extraction as ex
    monkeypatch.setattr(ex, "tesseract_status", lambda refresh=False: {"exe": False, "langs": [], "hint": "absent"})
    r = _post("offer_G_scanned_copy_of_A.pdf")
    assert r.status_code == 400 and "Tesseract" in r.json()["detail"]
