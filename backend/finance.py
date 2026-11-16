"""KFSGuard deterministic financial engine.
RBI KFS circular 15 Apr 2024 (RBI/2024-25/18) Annex B:
APR on NET disbursed amount, reducing-balance IRR,
annualised as monthly_IRR * 12 (RBI Annex B convention).
Effective (1+r)^12-1 is INFORMATIONAL only. Fixed equal-monthly scope.
"""
from __future__ import annotations
import math
from dataclasses import dataclass


@dataclass
class AprResult:
    monthly_rate: float
    nominal_apr: float
    effective_apr: float
    total_repayable: float  # EMI total only (emi*n); excludes any outside-EMI payments
    total_interest_and_charges: float  # = total_repayable - net_disbursed (EMI-implied only; excludes separately-paid/recurring charges - see excluded_note)
    excluded_note: str = ""


class AprError(ValueError):
    pass


def _as_int_count(n) -> int:
    if n is None or isinstance(n, bool):
        raise AprError("REFUSED: instalment count is required (no assumption made).")
    if isinstance(n, float):
        if math.isnan(n) or math.isinf(n):
            raise AprError("REFUSED: instalment count must be finite.")
        if not n.is_integer():
            raise AprError(f"REFUSED: fractional instalment count {n} - provide integer months.")
        n = int(n)
    if not isinstance(n, int) or n <= 0:
        raise AprError("REFUSED: instalment count must be a positive integer.")
    return n


def _as_positive(name: str, v) -> float:
    if v is None or isinstance(v, bool):
        raise AprError(f"REFUSED: {name} is missing - no assumption made. Please correct the values.")
    if not isinstance(v, (int, float)):
        raise AprError(f"REFUSED: {name} must be a number.")
    if math.isnan(v) or math.isinf(v):
        raise AprError(f"REFUSED: {name} is not finite.")
    if v <= 0:
        raise AprError(f"REFUSED: {name} must be > 0 (got {v}).")
    return float(v)


def emi_for_principal(principal: float, annual_nominal_rate: float, n: int) -> float:
    principal = _as_positive("principal", principal)
    n = _as_int_count(n)
    if not isinstance(annual_nominal_rate, (int, float)) or math.isnan(annual_nominal_rate) or math.isinf(annual_nominal_rate):
        raise AprError("REFUSED: interest rate must be finite.")
    if annual_nominal_rate < 0:
        raise AprError("REFUSED: negative interest rate.")
    i = float(annual_nominal_rate) / 12.0
    if abs(i) < 1e-12:
        return principal / n
    f = (1 + i) ** n
    return principal * i * f / (f - 1)


def _pv(emi: float, r: float, n: int) -> float:
    if abs(r) < 1e-12:
        return emi * n
    return emi * (1 - (1 + r) ** -n) / r


def monthly_irr(net_disbursed: float, emi: float, n: int) -> float:
    net_disbursed = _as_positive("net disbursed amount", net_disbursed)
    emi = _as_positive("EMI amount", emi)
    n = _as_int_count(n)
    # Newton first
    try:
        r = 0.01
        for _ in range(100):
            pv = _pv(emi, r, n)
            f = net_disbursed - pv
            h = 1e-8
            pv2 = _pv(emi, r + h, n)
            fp = ((net_disbursed - pv2) - (net_disbursed - pv)) / h
            if fp == 0:
                break
            r_new = r - f / fp
            if r_new <= -0.9999 or math.isnan(r_new) or math.isinf(r_new):
                break
            if abs(r_new - r) < 1e-13:
                return r_new
            r = r_new
        else:
            return r
    except Exception:
        pass
    # Bracketed bisection fallback: f(r)=net-PV(r), PV decreasing in r
    def f(rr: float) -> float:
        return net_disbursed - _pv(emi, rr, n)
    lo, hi = -0.9, 5.0
    flo, fhi = f(lo), f(hi)
    if flo == 0:
        return lo
    if flo * fhi > 0:
        # No sign change in wide bracket -> unsolvable
        raise AprError("APR did not converge; check cashflows (no solution in -90%..500%/month). Manual review required.")
    for _ in range(200):
        mid = (lo + hi) / 2
        fm = f(mid)
        if abs(fm) < 1e-9 or (hi - lo) < 1e-13:
            return mid
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


def calculate_kfs_apr(net_disbursed, emi, n, sanctioned=None) -> AprResult:
    net = _as_positive("net disbursed amount", net_disbursed)
    e = _as_positive("EMI amount", emi)
    n = _as_int_count(n)
    if sanctioned is not None and not isinstance(sanctioned, bool):
        if not isinstance(sanctioned, (int, float)) or math.isnan(sanctioned) or math.isinf(sanctioned):
            raise AprError("REFUSED: sanctioned amount must be finite.")
        if sanctioned <= 0:
            raise AprError("REFUSED: sanctioned amount must be > 0.")
    r = monthly_irr(net, e, n)
    nominal = r * 12.0
    effective = (1 + r) ** 12 - 1
    total = e * n
    if sanctioned is not None and float(sanctioned) > 0 and total < net * 0.5:
        raise AprError("inconsistent values: total repayable far below net disbursed. Manual review required.")
    return AprResult(monthly_rate=r, nominal_apr=nominal, effective_apr=effective,
                     total_repayable=total, total_interest_and_charges=total - net,
                     excluded_note="EMI-total minus net only; excludes any charges paid outside EMIs.")


def calculate_kfs_apr_full(net_disbursed, emi, n, upfront_separate=0.0, monthly_extra=0.0,
                           sanctioned=None) -> AprResult:
    """Full-scope APR when fee timing is KNOWN:
    - upfront_separate: fees paid separately at signing (not deducted from disbursement)
    - monthly_extra: recurring charges added to every EMI (outside base EMI)
    Day-0 net cash = net_disbursed - upfront_separate; effective EMI = emi + monthly_extra.
    Raises AprError if timing inputs invalid. Use only with confirmed timing.
    """
    for label, v in (("upfront_separate", upfront_separate), ("monthly_extra", monthly_extra)):
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise AprError(f"REFUSED: {label} must be a number.")
        if math.isnan(v) or math.isinf(v):
            raise AprError(f"REFUSED: {label} is not finite.")
        if v < 0:
            raise AprError(f"REFUSED: {label} must be >= 0.")
    net = _as_positive("net disbursed amount", net_disbursed)
    e = _as_positive("EMI amount", emi)
    n = _as_int_count(n)
    eff_net = net - float(upfront_separate)
    if eff_net <= 0:
        raise AprError("REFUSED: upfront separate charges >= net disbursed; confirm amounts.")
    eff_emi = e + float(monthly_extra)
    r = monthly_irr(eff_net, eff_emi, n)
    total = eff_emi * n
    note = (f"Includes upfront-separate Rs {float(upfront_separate):.2f} and monthly-extra Rs {float(monthly_extra):.2f}. "
            "Use only when payment timing is confirmed by the borrower/lender.")
    return AprResult(monthly_rate=r, nominal_apr=r * 12.0, effective_apr=(1 + r) ** 12 - 1,
                     total_repayable=total, total_interest_and_charges=total - eff_net, excluded_note=note)
