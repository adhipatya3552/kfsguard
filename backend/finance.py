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


MAX_INSTALMENTS = 600          # 50 years of monthly EMIs - beyond this is a data-entry error
MAX_MONTHLY_RATE = 0.5         # 50%/month (600% nominal APR) - beyond this the inputs are implausible


def _sanity(r: float, total: float, net: float) -> float:
    """Refuse economically impossible results instead of displaying them."""
    if total < net - 0.005:
        raise AprError(f"REFUSED: total EMI repayments Rs {total:,.2f} are LESS than the amount received Rs {net:,.2f} - "
                       "that would be a negative APR. One of net / EMI / instalment count is wrong. Please correct the values.")
    if r > MAX_MONTHLY_RATE:
        raise AprError(f"REFUSED: implied cost is {r * 1200:,.0f}% a year - implausible for a KFS. "
                       "Check EMI, net amount and instalment count for a typo. Manual review required.")
    if abs(total - net) < 0.005 or abs(r) < 1e-7:
        return 0.0  # zero-cost loan: exact 0, never "-0.0%" from solver noise
    return r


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
    if n > MAX_INSTALMENTS:
        raise AprError(f"REFUSED: {n} monthly instalments (over {MAX_INSTALMENTS // 12} years) is outside scope - check the count.")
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
    total = e * n
    if sanctioned is not None and float(sanctioned) > 0 and total < net * 0.5:
        raise AprError("REFUSED: inconsistent values - total repayable far below net disbursed. Manual review required.")
    r = _sanity(monthly_irr(net, e, n), total, net)
    nominal = r * 12.0
    effective = (1 + r) ** 12 - 1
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
    total = eff_emi * n
    r = _sanity(monthly_irr(eff_net, eff_emi, n), total, eff_net)
    note = (f"Includes upfront-separate Rs {float(upfront_separate):.2f} and monthly-extra Rs {float(monthly_extra):.2f}. "
            "Use only when payment timing is confirmed by the borrower/lender.")
    return AprResult(monthly_rate=r, nominal_apr=r * 12.0, effective_apr=(1 + r) ** 12 - 1,
                     total_repayable=total, total_interest_and_charges=total - eff_net, excluded_note=note)


# ---------------------------------------------------------------------------------------
# Dated / irregular schedules (step-up or step-down EMIs, skipped months, balloon payments,
# later one-off charges). Same convention as Annex B so results are comparable:
#   net received at t=0  =  sum( amount_k / (1 + r) ** t_k ),   t_k in MONTHS from disbursal
#   nominal APR = r * 12, effective = (1 + r) ** 12 - 1 (informational)
# With dates, t_k = days_since_disbursal * 12 / 365. An equal-monthly schedule (t_k = 1..n)
# reproduces calculate_kfs_apr exactly.
# ---------------------------------------------------------------------------------------

DAYS_PER_MONTH = 365.0 / 12.0


def months_between(start, end) -> float:
    """Fractional months between two dates (actual days x 12 / 365)."""
    return (end - start).days / DAYS_PER_MONTH


def _schedule_irr(net: float, rows: list[tuple[float, float]]) -> float:
    def f(r: float) -> float:
        return net - sum(a / (1.0 + r) ** t for t, a in rows)

    def fp(r: float) -> float:
        return sum(t * a / (1.0 + r) ** (t + 1.0) for t, a in rows)

    # f is strictly increasing in r (all t > 0, all a > 0): bracket, then Newton with bisection guard.
    lo, hi = -0.9, 5.0
    flo, fhi = f(lo), f(hi)
    if flo > 0 or fhi < 0:
        raise AprError("APR did not converge for this schedule (no solution in -90%..500%/month). Manual review required.")
    r = 0.01
    for _ in range(200):
        fr = f(r)
        if abs(fr) < 1e-10:
            return r
        if fr > 0:
            hi = r
        else:
            lo = r
        d = fp(r)
        nr = r - fr / d if d > 0 else (lo + hi) / 2
        if not (lo < nr < hi) or math.isnan(nr):
            nr = (lo + hi) / 2
        if abs(nr - r) < 1e-14:
            return nr
        r = nr
    return r


def calculate_schedule_apr(net_disbursed, schedule, upfront_separate=0.0) -> AprResult:
    """APR for an arbitrary dated schedule.
    schedule: iterable of (t_months, amount) with t_months > 0 (time from disbursal, may be fractional)
    and amount > 0. upfront_separate: fees paid separately at signing (t = 0), reduces day-0 cash.
    Refuses (AprError) on anything that would make the number untrustworthy."""
    net = _as_positive("net disbursed amount", net_disbursed)
    if not isinstance(upfront_separate, (int, float)) or isinstance(upfront_separate, bool) \
            or math.isnan(upfront_separate) or math.isinf(upfront_separate) or upfront_separate < 0:
        raise AprError("REFUSED: upfront_separate must be a finite number >= 0.")
    if schedule is None:
        raise AprError("REFUSED: repayment schedule is required.")
    rows: list[tuple[float, float]] = []
    for i, item in enumerate(schedule, 1):
        try:
            t, a = item
        except (TypeError, ValueError):
            raise AprError(f"REFUSED: schedule row {i} must be (month, amount).")
        for label, v in (("month", t), ("amount", a)):
            if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) or math.isnan(v) or math.isinf(v):
                raise AprError(f"REFUSED: schedule row {i} has an invalid {label} ({v!r}).")
        if t <= 0:
            raise AprError(f"REFUSED: schedule row {i} is due at or before disbursal (month {t}). "
                           "A payment at signing belongs in 'upfront separately-paid fees', not the schedule.")
        if t > MAX_INSTALMENTS:
            raise AprError(f"REFUSED: schedule row {i} is due after {MAX_INSTALMENTS // 12} years - outside scope.")
        if a <= 0:
            raise AprError(f"REFUSED: schedule row {i} amount must be > 0 (got {a}).")
        rows.append((float(t), float(a)))
    if not rows:
        raise AprError("REFUSED: repayment schedule is empty.")
    if len(rows) > MAX_INSTALMENTS:
        raise AprError(f"REFUSED: more than {MAX_INSTALMENTS} schedule rows - outside scope.")
    rows.sort()
    eff_net = net - float(upfront_separate)
    if eff_net <= 0:
        raise AprError("REFUSED: upfront separate charges >= net disbursed; confirm amounts.")
    total = sum(a for _, a in rows)
    if total < eff_net - 0.005:  # explain the impossible case before the solver fails on it
        _sanity(0.0, total, eff_net)
    r = _sanity(_schedule_irr(eff_net, rows), total, eff_net)
    note = (f"Dated schedule: {len(rows)} payments from month {rows[0][0]:g} to {rows[-1][0]:g}"
            + (f"; includes upfront-separate Rs {float(upfront_separate):.2f}" if upfront_separate else "") + ".")
    return AprResult(monthly_rate=r, nominal_apr=r * 12.0, effective_apr=(1 + r) ** 12 - 1,
                     total_repayable=total, total_interest_and_charges=total - eff_net, excluded_note=note)
