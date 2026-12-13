"""Disclosure checker tests: false-positive fixes + validity/cooling/grievance/fees/scope."""
from backend.disclosure import check_disclosures

def _fields(**kw):
    d = {}
    for k, v in kw.items():
        d[k] = {"value": v, "evidence": f"ev {v}", "page": 1, "confidence": "high", "status": "found"}
    return d

def _timed(amount, timing):
    return {"value": amount, "evidence": f"ev {amount}", "page": 1, "confidence": "high",
            "status": "found", "timing": timing}

def _run(fields, digital=True):
    return {c["rule"]: c for c in check_disclosures(fields, is_digital_loan=digital)}

def test_explicit_zero_fee_counts():
    f = _fields(processing_fee=0.0)
    f["processing_fee"]["timing"] = "unknown"
    assert _run(f)["Fee disclosure: Processing fee"]["status"] == "found"

def test_partial_fees_timing_unknown_is_ambiguous():
    f = _fields(processing_fee=3000.0)
    f["processing_fee"]["timing"] = "unknown"
    st = _run(f)
    assert st["Fee disclosure: Processing fee"]["status"] == "cannot_verify"
    assert st["Fee disclosure: Other charges by the lender"]["status"] == "not_found"
    assert st["Fee disclosure: Third-party charges collected by the lender"]["status"] == "not_found"

def test_fee_with_known_timing_is_found():
    f = _fields()
    f["processing_fee"] = _timed(3000.0, "deducted_upfront?")
    assert _run(f)["Fee disclosure: Processing fee"]["status"] == "found"

def test_grievance_split():
    f = _fields(grievance_officer="Ramesh Kumar")
    st = _run(f)
    assert st["Grievance officer name"]["status"] == "found"
    assert st["Grievance contact (email/phone, linked to grievance section)"]["status"] == "not_found"

def test_unrelated_email_does_not_count():
    f = _fields(lender_name="Demo Bank")
    f["grievance_contact"] = {"value": "care@demobank.example", "evidence": "care@demobank.example",
                              "page": 1, "confidence": "low", "status": "found",
                              "linked_to_grievance": False}
    c = _run(f)["Grievance contact (email/phone, linked to grievance section)"]
    assert c["status"] == "not_found"
    assert "NOT inside the grievance section" in c["detail"]

def test_linked_grievance_contact_counts():
    f = _fields()
    f["grievance_contact"] = {"value": "grievance@demo.example", "evidence": "grievance officer: X, grievance@demo.example",
                              "page": 1, "confidence": "medium", "status": "found",
                              "linked_to_grievance": True}
    assert _run(f)["Grievance contact (email/phone, linked to grievance section)"]["status"] == "found"

def test_apr_without_sheet():
    f = _fields(disclosed_apr=18.0)
    st = _run(f)
    assert st["APR figure in KFS"]["status"] == "found"
    assert st["APR computation sheet"]["status"] == "cannot_verify"

def test_emi_without_amortisation():
    f = _fields(emi_amount=2496.21, num_instalments=24.0)
    assert _run(f)["Amortisation schedule"]["status"] == "cannot_verify"

def test_nondigital_skips_digital():
    f = _fields()
    st = _run(f, digital=False)
    assert st["Cooling-off exit option (digital loans: Board-set, min 1 day)"]["status"] == "cannot_verify"
    assert st["Lender name stated (DLA match needs dated snapshot)"]["status"] == "cannot_verify"

def _tenure_validity(days_text, days_val, tenure_months, unit="working_days"):
    f = _fields(loan_tenure_months=float(tenure_months))
    f["kfs_validity"] = {"value": days_text, "evidence": days_text, "page": 1, "confidence": "high", "status": "found"}
    if days_val is None:
        f["kfs_validity_days"] = {"value": None, "status": "missing", "unit": None}
    else:
        f["kfs_validity_days"] = {"value": float(days_val), "evidence": days_text, "status": "found", "unit": unit}
    return _run(f)["KFS validity period (pre-agreement thinking time)"]


def test_validity_calendar_days_needs_dates():
    c = _tenure_validity("Validity: 3 calendar days", 3.0, 24, unit="calendar_days")
    assert c["status"] == "cannot_verify"

def test_validity_sufficient():
    c = _tenure_validity("Validity: 3 working days", 3.0, 24)
    assert c["status"] == "found"

def test_validity_insufficient():
    c = _tenure_validity("Validity: 1 working day", 1.0, 24)
    assert c["status"] == "not_found"
    assert "below minimum" in c["detail"]

def test_validity_missing_days():
    c = _tenure_validity("Validity: as per policy", None, 24)
    assert c["status"] == "cannot_verify"

def _cooling(days_val, has_text=True):
    f = _fields()
    if has_text:
        f["cooling_off"] = {"value": "cooling-off applies", "evidence": "cooling-off applies", "page": 1, "confidence": "medium", "status": "found"}
    if days_val is None:
        f["cooling_off_days"] = {"value": None, "status": "missing"}
    else:
        f["cooling_off_days"] = {"value": float(days_val), "evidence": str(days_val), "status": "found"}
    return _run(f)["Cooling-off exit option (digital loans: Board-set, min 1 day)"]

def test_cooling_zero_days():
    c = _cooling(0.0)
    assert c["status"] == "not_found"

def test_cooling_one_day():
    c = _cooling(1.0)
    assert c["status"] == "found"

def test_cooling_missing():
    c = _cooling(None, has_text=False)
    assert c["status"] == "not_found"
