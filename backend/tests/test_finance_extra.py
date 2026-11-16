"""Extended financial tests: NaN/inf, negatives, fractional, convergence, zero-interest."""
import math
import pytest
from backend.finance import calculate_kfs_apr, emi_for_principal, AprError


def test_offer_a_2448():
    r = calculate_kfs_apr(47000, 2496.21, 24, 50000)
    assert abs(r.nominal_apr * 100 - 24.48) < 0.35


def test_offer_b_18():
    r = calculate_kfs_apr(50000, 2496.21, 24, 50000)
    assert abs(r.nominal_apr * 100 - 18.0) < 0.25


def test_zero_interest():
    r = calculate_kfs_apr(24000, 1000, 24)
    assert abs(r.nominal_apr * 100) < 0.05


def test_missing_net_refused():
    with pytest.raises(AprError):
        calculate_kfs_apr(None, 1000, 12)


def test_missing_emi_refused():
    with pytest.raises(AprError):
        calculate_kfs_apr(10000, None, 12)


def test_fractional_n_rejected():
    with pytest.raises(AprError):
        calculate_kfs_apr(10000, 900, 12.5)


def test_integer_float_n_accepted():
    r = calculate_kfs_apr(10000, 900, 12.0)
    assert r.nominal_apr > 0


def test_negative_rejected():
    with pytest.raises(AprError):
        calculate_kfs_apr(-5000, 1000, 12)
    with pytest.raises(AprError):
        calculate_kfs_apr(5000, -100, 12)
    with pytest.raises(AprError):
        calculate_kfs_apr(5000, 1000, 0)


def test_nan_inf_rejected():
    with pytest.raises(AprError):
        calculate_kfs_apr(math.nan, 1000, 12)
    with pytest.raises(AprError):
        calculate_kfs_apr(10000, math.inf, 12)


def test_convergence_failure_unsolvable():
    # Repay far less than received with absurd params -> either negative rate or flagged
    with pytest.raises(AprError):
        calculate_kfs_apr(47000, 500, 24, 50000)


def test_emi_helper():
    assert abs(emi_for_principal(50000, 0.18, 24) - 2496.21) < 0.5
    assert emi_for_principal(12000, 0.0, 12) == 1000.0
