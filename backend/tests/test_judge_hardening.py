"""Regression tests for the pre-finale worst-case audit (2026-11-29).
Each test pins a defect that was reproduced against the live API before it was fixed."""
import copy, io, os, time
import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.app import app
from backend.finance import AprError, calculate_kfs_apr, calculate_kfs_apr_full
from backend.explain import _inr, build_explanation
import backend.extraction as ex

client = TestClient(app)
SAMPLES = os.path.join(os.path.dirname(__file__), "..", "samples")


def _analyze(name):
    with open(os.path.join(SAMPLES, name), "rb") as f:
        r = client.post("/analyze", files={"file": (name, f.read(), "application/pdf")})
    assert r.status_code == 200
    return r.json()


@pytest.fixture(scope="module")
def offer_a():
    return _analyze("offer_A_fee_heavy.pdf")["fields"]


def _recalc(fields, **kw):
    r = client.post("/recalculate", json={"fields": fields, **kw})
    assert r.status_code == 200, r.text
    return r.json()


# --- finance: impossible results are refused, never displayed -------------------------

def test_repaying_less_than_received_is_refused_even_without_sanctioned():
    with pytest.raises(AprError, match="LESS than the amount received"):
        calculate_kfs_apr(47000, 1000, 24)          # was: -57.59% shown as a result


def test_absurd_apr_is_refused():
    with pytest.raises(AprError):
        calculate_kfs_apr(47000, 40000, 24)          # ~1020% a year: typo, not a KFS


def test_instalment_count_upper_bound():
    with pytest.raises(AprError, match="outside scope"):
        calculate_kfs_apr(47000, 2496.21, 10_000_000)


def test_zero_interest_is_exactly_zero_not_negative_zero():
    r = calculate_kfs_apr(24000, 1000, 24)
    assert r.nominal_apr == 0.0 and str(round(r.nominal_apr * 100, 3)) == "0.0"
    r2 = calculate_kfs_apr_full(24000, 1000, 24, upfront_separate=0.0, monthly_extra=0.0)
    assert r2.nominal_apr == 0.0


def test_benchmarks_unchanged():
    assert round(calculate_kfs_apr(47000, 2496.21, 24, 50000).nominal_apr * 100, 2) == 24.48
    assert round(calculate_kfs_apr(50000, 2496.21, 24, 50000).nominal_apr * 100, 2) == 18.0


# --- API: untrusted field maps never cause a 500 ---------------------------------------

def test_non_dict_field_values_do_not_crash(offer_a):
    f = copy.deepcopy(offer_a)
    f["emi_amount"] = 5
    f["cooling_off_days"] = [1]
    f["_pages"] = 5
    j = _recalc(f)
    assert j["calculation"] is None and "REFUSED" in j["calculation_error"]


def test_report_with_non_list_pages_does_not_crash(offer_a):
    r = client.post("/report_json", json={"fields": {**offer_a, "_pages": 5}})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")


def test_negative_fee_is_refused_not_ignored(offer_a):
    f = copy.deepcopy(offer_a)
    f["processing_fee"]["value"] = -3000
    j = _recalc(f)
    assert j["calculation"] is None and "non-negative" in j["calculation_error"]


@pytest.mark.parametrize("lender", ["M&M Financial Services", "A<B Finance", "<b>x</b> & <script>"])
def test_report_survives_markup_characters_in_document_text(offer_a, lender):
    f = copy.deepcopy(offer_a)
    f["lender_name"]["value"] = lender
    f["kfs_proposal_no"]["value"] = "P&Q<1>"
    for lang in ("en", "hi"):
        r = client.post("/report_json", json={"fields": f, "lang": lang})
        assert r.status_code == 200, r.text            # was: 500 on '&' in a lender name
        text = "".join(p.get_text() for p in pymupdf.open(stream=r.content, filetype="pdf"))
        assert lender.split()[0] in text


# --- new warning: withheld amount with no disclosed deduction --------------------------

def test_unexplained_withholding_is_flagged():
    j = _analyze("offer_C_missing_grievance.pdf")   # sanctioned 30,000 / received 28,500 / no fee
    assert j["calculation"] is not None
    assert "1,500 is withheld" in (j["calculation_warning"] or "")


def test_explained_withholding_is_not_flagged():
    j = _analyze("offer_A_fee_heavy.pdf")
    assert not j["calculation_warning"]


def test_warning_reaches_the_pdf():
    f = _analyze("offer_C_missing_grievance.pdf")["fields"]
    r = client.post("/report_json", json={"fields": f})
    text = "".join(p.get_text() for p in pymupdf.open(stream=r.content, filetype="pdf"))
    assert "withheld" in text


# --- readability ------------------------------------------------------------------------

def test_indian_grouping():
    assert _inr(47000.0) == "47,000" and _inr(2496.21) == "2,496.21" and _inr(1234567.5) == "12,34,567.50"


def test_explanation_shows_zero_apr_and_clean_numbers():
    fields = {"net_disbursed_amount": {"value": 24000.0}, "sanctioned_amount": {"value": 24000.0},
              "emi_amount": {"value": 1000.0}, "num_instalments": {"value": 24.0}}
    txt = build_explanation(fields, {"nominal_apr_pct": 0.0}, [], "en")
    assert "~0%" in txt and "0.0%" not in txt and "Rs 24,000" in txt and "x 24 months" in txt and "24000.0" not in txt


# --- performance: the optional-AI probe must not tax every request ----------------------

def test_ollama_probe_is_cached(monkeypatch):
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise OSError("refused")

    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    ex._OLLAMA_CACHE.update(at=0.0, value=None)
    t = time.monotonic()
    for _ in range(5):
        assert ex.ollama_status()["available"] is False
    assert len(calls) == 1 and time.monotonic() - t < 1.0
    ex._OLLAMA_CACHE.update(at=0.0, value=None)
