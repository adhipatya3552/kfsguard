"""Shared calculation and disclosure pipeline for the API and browser worker."""
from __future__ import annotations
import math

from backend.finance import calculate_kfs_apr, calculate_kfs_apr_full, calculate_schedule_apr, months_between, AprError
from backend.extraction import parse_date
from backend.disclosure import check_disclosures
from backend.explain import build_explanation, CLARIFICATION_TEMPLATE


def _strict_n(v):
    if v is None:
        return None
    if isinstance(v, bool):
        raise AprError("REFUSED: instalment count must be a positive integer.")
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v) or not v.is_integer():
            raise AprError(f"REFUSED: fractional instalment count {v}.")
        return int(v)
    if isinstance(v, int):
        if v <= 0:
            raise AprError("REFUSED: instalment count must be positive.")
        return v
    raise AprError("REFUSED: instalment count must be a positive integer.")


def _clean_fields(fields) -> tuple[dict, list]:
    """Client-supplied field maps are untrusted: keep only dict-valued fields, read the
    page metadata safely whatever its shape, and drop internal keys. Never raises."""
    if not isinstance(fields, dict):
        return {}, []
    raw_pages = fields.get("_pages")
    failed = []
    if isinstance(raw_pages, list):
        failed = [p.get("page") for p in raw_pages if isinstance(p, dict) and p.get("mode") == "failed"]
    clean = {k: v for k, v in fields.items() if isinstance(k, str) and not k.startswith("_") and isinstance(v, dict)}
    return clean, failed


def _schedule_apr(sched_f: dict, rows_in: list, net: float, pos: dict, later: list, recur: list,
                  emi, n_raw, upfront_separate: float, monthly_extra: float):
    """Dated-schedule APR with the same reconciliation discipline as the equal-EMI path.
    Rows: {month: number} or {due: 'YYYY-MM-DD'} (+ disbursal_date on the field), amount, kind."""
    disb = parse_date(sched_f.get("disbursal_date")) if sched_f.get("disbursal_date") else None
    if sched_f.get("disbursal_date") and not disb:
        raise AprError(f"REFUSED: disbursal date '{sched_f.get('disbursal_date')}' is not a valid date (use YYYY-MM-DD).")
    flows, inst_amounts, charge_total, payments = [], [], 0.0, []
    for i, row in enumerate(rows_in, 1):
        if not isinstance(row, dict):
            raise AprError(f"REFUSED: schedule row {i} is malformed.")
        amt = row.get("amount")
        if isinstance(amt, str):
            try:
                amt = float(amt.replace(",", ""))
            except ValueError:
                raise AprError(f"REFUSED: schedule row {i} amount '{row.get('amount')}' is not a number.")
        if amt is None or isinstance(amt, bool) or not isinstance(amt, (int, float)) or math.isnan(amt) or math.isinf(amt) or amt <= 0:
            raise AprError(f"REFUSED: schedule row {i} needs a positive amount.")
        kind = "charge" if row.get("kind") == "charge" else "instalment"
        if row.get("due"):
            due = parse_date(str(row["due"]))
            if not due:
                raise AprError(f"REFUSED: schedule row {i} due date '{row['due']}' is not a valid date.")
            if not disb:
                raise AprError("REFUSED: schedule rows have due dates but the disbursal date is missing - "
                               "enter it so each payment can be placed in time.")
            t = months_between(disb, due)
            when = due.isoformat()
        else:
            m = row.get("month")
            try:
                t = float(m)
            except (TypeError, ValueError):
                raise AprError(f"REFUSED: schedule row {i} needs a month number or a due date.")
            when = f"month {t:g}"
        if kind == "instalment":
            amt = float(amt) + monthly_extra
            inst_amounts.append(float(amt))
        else:
            charge_total += float(amt)
        flows.append((t, float(amt)))
        payments.append({"when": when, "amount": round(float(amt), 2), "kind": kind})
    if not inst_amounts:
        raise AprError("REFUSED: the schedule has no instalment rows - only charges. Add the repayments.")
    warn = ""
    if later:
        need = round(sum(pos[k]["value"] for k in later), 2)
        if abs(need - round(charge_total, 2)) > 0.01:
            raise AprError(f"REFUSED: later one-off fees total Rs {need:.2f} ({', '.join(later)}) but the schedule's charge "
                           f"rows total Rs {charge_total:.2f}. Add each later charge as a 'charge' row with its month/date.")
    elif charge_total > 0:
        warn += (f"Schedule includes Rs {charge_total:,.2f} of charges not matched to a disclosed later one-off fee; "
                 "they are included in the APR. Ask the lender to disclose them in the KFS. ")
    if recur and not monthly_extra:
        raise AprError("REFUSED: recurring charges exist; enter the per-EMI total so it is added to each instalment row.")
    if emi is not None and n_raw is not None:
        try:
            same = len(inst_amounts) == int(float(n_raw)) and all(abs(a - monthly_extra - float(emi)) < 0.01 for a in inst_amounts)
        except (TypeError, ValueError):
            same = False
        if not same:
            warn += (f"The schedule ({len(inst_amounts)} instalments) differs from the stated EMI Rs {emi} x {n_raw}; "
                     "APR uses the detailed schedule. ")
    r = calculate_schedule_apr(net, flows, upfront_separate=upfront_separate)
    payments.sort(key=lambda p: (p["when"] if p["when"][0].isdigit() else f"~{float(p['when'][6:]):09.3f}"))
    return r, {"rows": len(flows), "payments": payments[:600], "warn": warn}


def _calc_from_fields(fields: dict, upfront_separate: float = 0.0, monthly_extra: float = 0.0,
                       allow_partial: bool = False, failed_pages: list | None = None):
    gv = lambda k: (fields.get(k) or {}).get("value")
    gst = lambda k: (fields.get(k) or {}).get("status")
    calc, err, warn = None, None, None
    try:
        # 0. Partial-document safety: failed pages may hide material figures
        if failed_pages and not allow_partial:
            err = (f"REFUSED: pages {failed_pages} could not be processed. The document is INCOMPLETE - "
                   "an unprocessed page may contain fees or schedule changes. Reprocess or tick "
 "'I accept partial-document risk' to continue with manual review.")
            return None, err, None
        # 1. Unconfirmed AI financials block definitive APR (net/emi/n/sanctioned/fees/disclosed)
        unconf = [k for k in ("net_disbursed_amount", "emi_amount", "num_instalments",
                              "sanctioned_amount", "processing_fee", "other_charges_re",
                              "third_party_charges", "disclosed_apr")
                  if gst(k) == "found-ai" and not (fields.get(k) or {}).get("confirmed")]
        if unconf:
            err = (f"REFUSED: essential inputs {unconf} are AI-suggested and UNCONFIRMED. "
                   "Confirm or correct them before APR can be calculated.")
            return None, err, None
        net, emi, n_raw = gv("net_disbursed_amount"), gv("emi_amount"), gv("num_instalments")
        # Mode: a usable dated/irregular schedule replaces the equal-EMI model; otherwise unchanged.
        sched_f = fields.get("repayment_schedule") or {}
        sched_status = sched_f.get("status")
        sched_rows = sched_f.get("value") if isinstance(sched_f.get("value"), list) else None
        if sched_status == "ambiguous" and not sched_rows:
            amb = "; ".join((sched_f.get("ambiguous_rows") or [])[:3])
            err = ("REFUSED: the document contains a repayment schedule that could not be read reliably"
                   + (f" (e.g. '{amb}')" if amb else "") + ". A wrong schedule gives a wrong APR. Enter it in the "
                   "schedule editor, or clear the schedule to use EMI x count.")
            return None, err, None
        use_schedule = bool(sched_rows) and sched_status not in ("cleared", "missing")
        if net is None or (not use_schedule and (emi is None or n_raw is None)):
            err = ("REFUSED: net amount required." if use_schedule else
                   "REFUSED: incomplete schedule - net amount, EMI and instalment count required "
                   "(or a dated repayment schedule). Enter missing values manually.")
            return None, err, None
        n = None if use_schedule else _strict_n(float(n_raw) if isinstance(n_raw, float) else n_raw)
        # 2. Fee-timing gate: every material fee must be accounted for or explicitly excluded by refusal
        FEE_KEYS = ("processing_fee", "third_party_charges", "other_charges_re")
        fees = {k: (fields.get(k) or {}) for k in FEE_KEYS}
        for k, f in fees.items():
            fv = f.get("value")
            if fv is not None and (isinstance(fv, bool) or not isinstance(fv, (int, float))
                                   or math.isnan(fv) or math.isinf(fv) or fv < 0):
                err = f"REFUSED: {k} must be a non-negative amount (got {fv!r}). Correct or clear it."
                return None, err, None
        pos = {k: f for k, f in fees.items() if isinstance(f.get("value"), (int, float)) and not isinstance(f.get("value"), bool) and f["value"] > 0}
        # Duplicate-source check: same evidence text in two fee fields = one charge
        # counted twice. Same AMOUNT in different evidence is genuine - never dedupe on amount.
        seen: dict = {}
        import re as _re
        def _norm_ev(t):
            return _re.sub(r"\s+", " ", (t or "").lower().replace(",", ""))
        for k, f in pos.items():
            ev = (f.get("evidence") or "").strip().lower()
            if ev:
                if ev in seen:
                    err = (f"REFUSED: possible double-count - '{k}' and '{seen[ev]}' cite the same source text "
                           f"({ev[:100]}). Confirm whether this is one charge or two, then correct the fields.")
                    return None, err, None
                seen[ev] = k
        # Overlapping (not identical) evidence for the SAME amount: e.g. one field cites
        # 'Processing fee Rs 1000 deducted upfront' and another cites 'Rs 1000 deducted
        # upfront'. When overlap cannot be resolved safely, refuse rather than double-count.
        # Different amounts are never merged (no dedup by amount alone).
        keys = list(pos.keys())
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                fi, fj = pos[keys[i]], pos[keys[j]]
                if fi["value"] != fj["value"]:
                    continue
                ni, nj = _norm_ev(fi.get("evidence")), _norm_ev(fj.get("evidence"))
                if ni and nj and ni != nj and (ni in nj or nj in ni):
                    err = (f"REFUSED: possible double-count - '{keys[i]}' and '{keys[j]}' have overlapping "
                           f"source evidence. If these are two genuine charges, make their source evidence distinct; "
                           "otherwise keep only one. Manual clarification required.")
                    return None, err, None
        later = [k for k, f in pos.items() if f.get("timing") == "later_oneoff"]
        if later and not use_schedule:
            err = (f"REFUSED: {later} is a later one-off charge the fixed equal-monthly model cannot place. "
                   "Add it as a 'charge' row (with its month or due date) in the repayment schedule editor for a "
                   "dated-cashflow APR, or remove it. Not ignored.")
            return None, err, None
        unknown = [k for k, f in pos.items() if f.get("timing", "unknown") == "unknown"]
        if unknown:
            tot = sum(pos[k]["value"] for k in unknown)
            err = (f"REFUSED: Rs {tot:.0f} in disclosed fees ({', '.join(unknown)}) has UNKNOWN payment timing. "
                   "A definitive APR would silently exclude material cost. Clarify each charge as deducted upfront, "
                   "paid separately at signing, recurring monthly, or later one-off - then recalculate.")
            return None, err, None
        separate = [k for k, f in pos.items() if f.get("timing") == "paid_separately"]
        recur = [k for k, f in pos.items() if f.get("timing") == "recurring"]
        if separate:
            need = round(sum(pos[k]["value"] for k in separate), 2)
            got = round(float(upfront_separate or 0.0), 2)
            if abs(need - got) > 0.01:
                err = (f"REFUSED: separately-paid fees total Rs {need:.2f} ({', '.join(separate)}) but the cashflow input "
                       f"is Rs {got:.2f}. Partial, excessive or duplicate inclusion changes APR - enter the exact total.")
                return None, err, None
        if recur:
            need = round(sum(pos[k]["value"] for k in recur), 2)
            got = round(float(monthly_extra or 0.0), 2)
            if abs(need - got) > 0.01:
                err = (f"REFUSED: recurring charges total Rs {need:.2f} ({', '.join(recur)}) but the monthly-extra input "
                       f"is Rs {got:.2f}. Enter the exact per-EMI total.")
                return None, err, None
        # 3. Deducted-upfront cross-check: net must reflect the deduction
        sanc = gv("sanctioned_amount")
        ded = sum(pos[k]["value"] for k, f in pos.items() if f.get("timing") == "deducted_upfront")
        if sanc is not None and net is not None and ded:
            gap = float(sanc) - float(net)
            if abs(gap) < 0.01:
                err = (f"REFUSED: fees marked deducted-upfront (Rs {ded:.0f}) but net equals sanctioned. "
                       "Net should be lower - confirm amounts before any APR is shown.")
                return None, err, None
            if abs(gap - ded) > max(1.0, 0.05 * ded):
                err = (f"REFUSED: deducted-upfront fees total Rs {ded:.0f} but sanctioned-minus-net is Rs {gap:.0f} "
                       "(material discrepancy). Confirm which charges were actually deducted before trusting APR.")
                return None, err, None
            if abs(gap - ded) > 0.01:
                warn = (f"Deducted-upfront fees Rs {ded:.0f} vs sanctioned-net gap Rs {gap:.0f}: minor rounding-level "
                        "difference, APR computed on net as stated. ")
        if sanc is not None and not ded:
            try:
                wgap = float(sanc) - float(net)
            except (TypeError, ValueError):
                wgap = 0.0
            if wgap >= 1.0:
                warn = (warn or "") + (
                    f"Rs {wgap:,.0f} is withheld (sanctioned Rs {float(sanc):,.0f} vs received Rs {float(net):,.0f}) "
                    "but no deducted fee explaining it is disclosed. APR is computed on what you actually receive; "
                    "ask the lender in writing what this deduction is. ")
        if sanc is not None:
            try:
                if float(net) - float(sanc) >= 1.0:
                    warn = (warn or "") + (f"Net received Rs {float(net):,.0f} is MORE than sanctioned Rs {float(sanc):,.0f} - "
                                           "one of them is probably misread or mistyped. Check both against the document. ")
            except (TypeError, ValueError):
                pass
        # Annex B row 8 states the total the borrower repays. RBI's own example differs from
        # EPI x count by Rs 6 because the EPI is printed rounded, so only a larger gap is reported.
        try:
            tot = (fields.get("total_amount_payable") or {}).get("value")
            if tot and emi is not None and n_raw is not None:
                repay = float(emi) * float(n_raw)
                if abs(repay - float(tot)) > max(10.0, 0.005 * float(tot)):
                    warn = (warn or "") + (
                        f"The KFS states a total repayable of Rs {float(tot):,.0f}, but EMI Rs {float(emi):,.2f} x {float(n_raw):g} "
                        f"is Rs {repay:,.0f}. One of these figures may be misread or misprinted; check them against the document. ")
        except (TypeError, ValueError):
            pass
        ocr_keys = [k for k in ("net_disbursed_amount", "emi_amount", "num_instalments", "sanctioned_amount",
                                "processing_fee", "other_charges_re", "third_party_charges", "repayment_schedule")
                    if (fields.get(k) or {}).get("source") == "ocr" and not (fields.get(k) or {}).get("edited")]
        if ocr_keys:
            confs = [c for c in ((fields.get(k) or {}).get("ocr_conf") for k in ocr_keys) if isinstance(c, (int, float))]
            warn = (warn or "") + (f"{len(ocr_keys)} figure(s) were read by OCR from a scan/photo"
                                   + (f" (lowest page OCR confidence {min(confs):.0f}%)" if confs else "")
                                   + ": check each against the document before relying on this APR. ")
        if use_schedule:
            r, info = _schedule_apr(sched_f, sched_rows, float(net), pos, later, recur, emi, n_raw,
                                    float(upfront_separate or 0.0), float(monthly_extra or 0.0))
            if info.get("warn"):
                warn = (warn or "") + info["warn"]
            scope = ("Dated repayment schedule (irregular amounts/dates supported): monthly IRR x 12, same convention "
                     "as RBI Annex B. Effective is informational.")
        else:
            fn = calculate_kfs_apr_full if (upfront_separate or monthly_extra) else calculate_kfs_apr
            r = fn(float(net), float(emi), n,
                   **({"upfront_separate": float(upfront_separate), "monthly_extra": float(monthly_extra)} if (upfront_separate or monthly_extra) else {}),
                   sanctioned=float(sanc) if sanc is not None else None)
            info = {}
            scope = "Fixed equal-monthly repayments (RBI Annex B: monthly IRR x 12). Effective is informational."
        calc = {"monthly_rate_pct": round(r.monthly_rate * 100, 4),
                "nominal_apr_pct": round(r.nominal_apr * 100, 3),
                "effective_apr_pct": round(r.effective_apr * 100, 3),
                "total_repayable": round(r.total_repayable, 2),
                "emi_total_minus_net": round(r.total_interest_and_charges, 2),
                "method": "dated_schedule" if use_schedule else "equal_monthly",
                "scope": scope,
                "excluded_note": r.excluded_note}
        if use_schedule:
            calc["schedule_rows"] = info["rows"]
            calc["schedule_payments"] = info["payments"]
        if gv("disclosed_apr") is not None:
            calc["apr_difference_pp"] = round(calc["nominal_apr_pct"] - float(gv("disclosed_apr")), 3)
    except AprError as e:
        err = str(e)
    except Exception as e:
        err = f"Calculation error: {e}. Manual review required."
    return calc, err, warn


def _full_text(fields: dict) -> str:
    parts = []
    for f in fields.values():
        if isinstance(f, dict):
            for k in ("evidence", "context", "raw"):
                if f.get(k):
                    parts.append(str(f[k]))
    return "\n".join(parts)


def _analyze_fields(fields: dict, is_digital_loan: bool, upfront_separate=0.0, monthly_extra=0.0,
                    ai_status=None, failed_pages: list | None = None, allow_partial: bool = False):
    calc, err, warn = _calc_from_fields(fields, upfront_separate, monthly_extra,
                                        allow_partial=allow_partial, failed_pages=failed_pages)
    if failed_pages and allow_partial:
        # Safety warning comes first and is never hidden by another warning.
        warn = (f"Partial document accepted by user: pages {failed_pages} unprocessed. APR may miss figures - manual review required. "
                + (warn or ""))
    checks = check_disclosures(fields, is_digital_loan)
    return {"fields": fields, "calculation": calc, "calculation_error": err, "calculation_warning": warn,
            "ai": ai_status or {"attempted": False, "available": False, "reason": "not requested"},
            "disclosures": checks,
            "explanation_en": build_explanation(fields, calc, checks, "en"),
            "explanation_hi": build_explanation(fields, calc, checks, "hi"),
            "clarification_letter": CLARIFICATION_TEMPLATE.format(
                proposal=(fields.get("kfs_proposal_no") or {}).get("value") or "[proposal no]"),
            "disclaimer": "Document-analysis only. Not RBI-approved/certified. Missing field != non-compliance. Verify at cms.rbi.org.in / sachet / 1930. Not legal advice."}
