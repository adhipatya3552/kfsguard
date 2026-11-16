"""Financial charge-cashflow tests: separate/recurring fees, missing timing, APR meaning."""
import pytest
from backend.finance import calculate_kfs_apr, calculate_kfs_apr_full, AprError


def test_full_separate_upfront_fee_raises_apr():
    base = calculate_kfs_apr(50000, 2496.21, 24)
    full = calculate_kfs_apr_full(50000, 2496.21, 24, upfront_separate=3000.0)
    assert full.nominal_apr > base.nominal_apr
    assert abs(full.nominal_apr * 100 - 24.48) < 0.6  # same economics as deducted-fee Offer A


def test_full_monthly_extra_raises_apr():
    base = calculate_kfs_apr(50000, 2496.21, 24)
    full = calculate_kfs_apr_full(50000, 2496.21, 24, monthly_extra=100.0)
    assert full.nominal_apr > base.nominal_apr


def test_full_rejects_excessive_upfront():
    with pytest.raises(AprError):
        calculate_kfs_apr_full(50000, 2496.21, 24, upfront_separate=60000.0)


def test_full_rejects_negative_extra():
    with pytest.raises(AprError):
        calculate_kfs_apr_full(50000, 2496.21, 24, monthly_extra=-50.0)


def test_full_zero_extras_equals_base():
    a = calculate_kfs_apr(47000, 2496.21, 24)
    b = calculate_kfs_apr_full(47000, 2496.21, 24, upfront_separate=0.0, monthly_extra=0.0)
    assert abs(a.nominal_apr - b.nominal_apr) < 1e-9


def test_emi_total_meaning_documented():
    r = calculate_kfs_apr(47000, 2496.21, 24)
    assert abs(r.total_repayable - 2496.21 * 24) < 0.01
    assert "outside" in r.excluded_note.lower() or "exclud" in r.excluded_note.lower()


def test_offer_a_b_unchanged():
    assert abs(calculate_kfs_apr(47000, 2496.21, 24).nominal_apr * 100 - 24.48) < 0.35
    assert abs(calculate_kfs_apr(50000, 2496.21, 24).nominal_apr * 100 - 18.0) < 0.25
