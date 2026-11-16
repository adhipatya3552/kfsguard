"""API tests: health, analyze, invalid/oversized, calculate, report, samples."""
from fastapi.testclient import TestClient
from backend.app import app

c = TestClient(app)
SAMPLE_A = "backend/samples/offer_A_fee_heavy.pdf"

def _bytes(name):
    with open(name, "rb") as f:
        return f.read()

def test_health_reports_systems():
    j = c.get("/health").json()
    assert j["ok"] is True
    assert "tesseract" in j and "ollama" in j
    assert isinstance(j["tesseract"].get("available"), bool)

def test_analyze_offer_a():
    r = c.post("/analyze", files={"file": ("offer_A_fee_heavy.pdf", _bytes(SAMPLE_A), "application/pdf")})
    assert r.status_code == 200, r.text[:300]
    j = r.json()
    assert j["calculation"]["nominal_apr_pct"] == 24.48
    assert any(x["status"] == "found" for x in j["disclosures"])

def test_invalid_file_rejected():
    r = c.post("/analyze", files={"file": ("evil.exe", b"MZ fake", "application/octet-stream")})
    assert r.status_code == 400

def test_spoofed_content_rejected():
    r = c.post("/analyze", files={"file": ("fake.pdf", b"not a pdf at all", "application/pdf")})
    assert r.status_code == 400

def test_oversized_rejected():
    big = b"%PDF" + b"0" * (10 * 1024 * 1024 + 1)
    r = c.post("/analyze", files={"file": ("big.pdf", big, "application/pdf")})
    assert r.status_code == 400

def test_calculate_endpoint():
    r = c.post("/calculate", json={"net_disbursed": 50000, "emi": 2496.21, "n": 24})
    assert r.status_code == 200 and r.json()["nominal_apr_pct"] == 18.0

def test_report_pdf():
    r = c.post("/report", files={"file": ("offer_A_fee_heavy.pdf", _bytes(SAMPLE_A), "application/pdf")})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"

def test_samples_and_sample_file():
    j = c.get("/samples").json()
    assert "offer_A_fee_heavy.pdf" in j["samples"]
    r = c.get("/sample/offer_A_fee_heavy.pdf")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
