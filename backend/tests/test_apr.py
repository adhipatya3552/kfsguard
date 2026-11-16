"""Mandatory APR unit tests - must pass before financial module is complete."""
from backend.finance import calculate_kfs_apr, emi_for_principal, AprError
import pytest


def test_rbi_annex_b_benchmark():
    # RBI Annex B: sanctioned 20000, fees 400, net 19600, 24 instalments.
    # Displayed EMI 970 is rounded; unrounded 969.732960939 reproduces 17.07%.
    r = calculate_kfs_apr(net_disbursed=19600, emi=969.732960939, n=24, sanctioned=20000)
    assert abs(r.nominal_apr * 100 - 17.07) < 0.15, f"got {r.nominal_apr*100}"


def test_zero_fee_loan():
    emi = emi_for_principal(50000, 0.18, 24)
    assert abs(emi - 2496.205) < 0.05, f"emi {emi}"
    r = calculate_kfs_apr(net_disbursed=50000, emi=emi, n=24, sanctioned=50000)
    assert abs(r.nominal_apr * 100 - 18.0) < 0.25, f"got {r.nominal_apr*100}"


def test_upfront_fee_loan():
    emi = emi_for_principal(50000, 0.18, 24)
    r = calculate_kfs_apr(net_disbursed=47000, emi=emi, n=24, sanctioned=50000)
    # Same schedule, 3000 deducted upfront -> ~24.48% nominal
    assert abs(r.nominal_apr * 100 - 24.48) < 0.35, f"got {r.nominal_apr*100}"


def test_missing_schedule_refused():
    with pytest.raises(AprError):
        calculate_kfs_apr(net_disbursed=None, emi=2496.0, n=24)
    with pytest.raises(AprError):
        calculate_kfs_apr(net_disbursed=47000, emi=None, n=24)


def test_inconsistent_values_flagged():
    # Repays far less than received -> manual review error
    with pytest.raises(AprError):
        calculate_kfs_apr(net_disbursed=47000, emi=500, n=24, sanctioned=50000)
