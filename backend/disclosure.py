"""Rule-based disclosure checker. KFS 15-Apr-2024 vs Digital Lending 8-May-2025 kept separate.
Statuses: found / not_found / cannot_verify. value_state adds explicit_zero/positive/missing/ambiguous_timing/na.
Never claims compliance.
"""
from __future__ import annotations


def _fmt(v) -> str:
    """Numbers as people write them (25,000 / 2,496.21 / 3); text unchanged."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return str(v)
    if float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.2f}"


def _unit(u) -> str:
    return {"working_days": "working days", "calendar_days": "calendar days"}.get(u, "days")


_TIMING_WORDS = {"deducted_upfront": "deducted upfront", "paid_separately": "paid separately at signing",
                 "recurring": "recurring with each EMI", "later_oneoff": "charged later (one-off)", "unknown": "timing unknown"}

def _present(fields: dict, key: str):
    """AI-unconfirmed values are NEVER treated as verified. Returns (present, detail, value_state)."""
    f = fields.get(key)
    if not isinstance(f, dict):
        return False, "not in document", "missing"
    if f.get("status") == "found-ai" and not f.get("confirmed"):
        return False, (f"AI-suggested value {f.get('value')} is UNCONFIRMED (evidence: {(f.get('evidence') or '')[:120]}). "
                       "Confirm it before it can count as disclosed; currently treated as not verified."), "ai_unconfirmed"
    v = f.get("value")
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return False, "not in document", "missing"
    if isinstance(v, (int, float)) and v == 0:
        return True, f"explicitly disclosed as 0 (source: {(f.get('evidence') or '')[:120]})", "explicit_zero"
    if f.get("status") == "found-ai":
        return True, f"AI-suggested, USER-CONFIRMED: {_fmt(v)} (source: {(f.get('evidence') or '')[:120]})", "ai_confirmed"
    return True, f"{_fmt(v)} (source: {(f.get('evidence') or '')[:120]})", "positive"


def _days_value(fields: dict, key: str):
    d = fields.get(key)
    if isinstance(d, dict) and isinstance(d.get("value"), (int, float)):
        return float(d["value"])
    return None


def check_disclosures(fields: dict, is_digital_loan: bool = True) -> list[dict]:
    out: list[dict] = []
    tenure = (fields.get("loan_tenure_months") or {}).get("value")

    def add(rule, status, detail, source, detected="", value_state=""):
        out.append({"rule": rule, "status": status, "detail": detail, "source": source,
                    "detected": detected, "value_state": value_state})

    p, d, vs = _present(fields, "kfs_proposal_no")
    add("KFS proposal number", "found" if p else "not_found",
        d if p else "Not found in the supplied document. Ask the lender in writing; absence here does not prove non-compliance.",
        "RBI KFS 15-Apr-2024 para 5", d, vs if p else "missing")

    p, d, vs = _present(fields, "sanctioned_amount")
    add("Sanctioned amount", "found" if p else "not_found",
        d if p else "Not found in the supplied document.", "RBI KFS Annex A Part 1 item 2", d, vs if p else "missing")

    p, d, vs = _present(fields, "loan_tenure_months")
    add("Tenure", "found" if p else "not_found",
        d if p else "Not found in the supplied document.", "RBI KFS Annex A Part 1 item 4", d, vs if p else "missing")

    pe, de, _ = _present(fields, "emi_amount"); pn, dn, _ = _present(fields, "num_instalments")
    sch = fields.get("repayment_schedule") if isinstance(fields.get("repayment_schedule"), dict) else {}
    sch_rows = sch.get("value") if isinstance(sch.get("value"), list) and sch.get("status") not in ("cleared", "missing") else None
    sch_doc = bool(sch_rows) and sch.get("source") == "document"
    if sch_rows:
        add("Repayment instalments (EMI count + amount)", "found",
            f"Repayment schedule with {len(sch_rows)} rows " + ("read from the document." if sch_doc else "entered by the user (not from the document)."),
            "RBI KFS Annex A Part 1 item 5", f"{len(sch_rows)} rows", "positive" if sch_doc else "user")
    elif sch.get("status") == "ambiguous":
        add("Repayment instalments (EMI count + amount)", "cannot_verify",
            "A repayment schedule is present but could not be read reliably; enter it manually to verify.",
            "RBI KFS Annex A Part 1 item 5", "", "ambiguous_timing")
    elif pe and pn:
        add("Repayment instalments (EMI count + amount)", "found", f"EMI {de}; number of EMIs {dn}.",
            "RBI KFS Annex A Part 1 item 5", f"{de} | {dn}", "positive")
    else:
        add("Repayment instalments (EMI count + amount)", "not_found",
            ("EMI amount and number of instalments are both missing" if not (pe or pn) else
             "EMI amount is missing" if not pe else "Number of instalments is missing")
            + ". Both are needed. Ask the lender for the dated repayment schedule.",
            "RBI KFS Annex A Part 1 item 5", "", "missing")

    p, d, vs = _present(fields, "interest_rate")
    pt = (fields.get("interest_rate_type") or {}).get("value")
    add("Interest rate (+ type if shown)", "found" if p else "not_found",
        (f"{d}" + (f" · {str(pt).lower()} rate" if pt else "") if p else "Not found in the supplied document."),
        "RBI KFS Annex A Part 1 item 6", d, vs if p else "missing")

    # Fees with ambiguity states
    for key, label in [("processing_fee", "Processing fee"), ("other_charges_re", "Other charges by the lender"),
                       ("third_party_charges", "Third-party charges collected by the lender")]:
        p, d, vs = _present(fields, key)
        timing = (fields.get(key) or {}).get("timing", "unknown")
        if vs == "ai_unconfirmed":
            add(f"Fee disclosure: {label}", "cannot_verify",
                f"{label} is AI-suggested and UNCONFIRMED and cannot count as disclosed. {d}",
                "RBI KFS Annex A Part 1 item 8; paras 6-7", d, "ai_unconfirmed")
        elif not p:
            add(f"Fee disclosure: {label}", "not_found",
                f"{label} not found in the supplied document (an explicit 0 would count as disclosed). Absence here does not prove non-compliance.",
                "RBI KFS Annex A Part 1 item 8; paras 6-7", "", "missing")
        elif vs == "explicit_zero":
            add(f"Fee disclosure: {label}", "found", f"{label} explicitly disclosed as 0. " + d,
                "RBI KFS Annex A Part 1 item 8; paras 6-7", d, "explicit_zero")
        elif timing == "unknown":
            add(f"Fee disclosure: {label}", "cannot_verify",
                f"{label}: {d}. When it is paid is unclear. Ask whether it is deducted upfront, paid separately, monthly or later; the APR depends on it.",
                "RBI KFS Annex A Part 1 item 8; paras 6-7", d, "ambiguous_timing")
        else:
            add(f"Fee disclosure: {label}", "found", f"{d} (payment: {_TIMING_WORDS.get(timing, timing)})",
                "RBI KFS Annex A Part 1 item 8; paras 6-7", d, "positive")

    # Contingent charges are outside the APR but must be stated (penal charges: RBI circular of 18-Aug-2023).
    stated = []
    for key, name in (("penal_charges", "Penal charges"), ("foreclosure_charges", "Foreclosure charges")):
        pc, _, _ = _present(fields, key)
        if pc:
            stated.append(f"{name}: {str((fields.get(key) or {}).get('value')).strip()}")
    if stated:
        add("Contingent charges (penal, foreclosure)", "found",
            "; ".join(stated) + ". These are not part of the APR; they apply only if a payment is late or the loan is closed early.",
            "RBI KFS Annex A Part 1 item 10", "; ".join(stated), "positive")
    else:
        add("Contingent charges (penal, foreclosure)", "not_found",
            "Penal and foreclosure charges were not found in the supplied document. RBI's KFS format lists them under "
            "'Details of Contingent Charges'; ask the lender in writing. Absence here does not prove non-compliance.",
            "RBI KFS Annex A Part 1 item 10", "", "missing")

    pa, da, _ = _present(fields, "disclosed_apr")
    add("APR figure in KFS", "found" if pa else "not_found",
        da if pa else "No APR figure found in the supplied document.", "RBI KFS para 6", da, "positive" if pa else "missing")
    ps, ds, _ = _present(fields, "apr_computation_sheet")
    if ps:
        add("APR computation sheet", "found",
            f"An APR computation sheet is included ({ds}). KFSGuard recalculates the APR independently; compare the two.",
            "RBI KFS para 6; Annex B", ds, "positive")
    else:
        add("APR computation sheet", "cannot_verify",
            "A printed APR number does not prove its computation sheet is attached. Ask for the sheet + amortisation schedule; verify against independent recalculation.",
            "RBI KFS para 6; Annex B", "", "na")
    if sch_doc:
        add("Amortisation schedule", "found",
            f"A repayment schedule ({len(sch_rows)} rows) is printed in the document and was used for the APR. "
            "Paper check only: confirm it matches the loan agreement.", "RBI KFS para 6; Annex C", "", "positive")
    elif pe and pn:
        add("Amortisation schedule", "cannot_verify",
            "The EMI and count alone do not show that the full dated schedule is attached. Ask for the schedule.",
            "RBI KFS para 6; Annex C", "", "na")
    else:
        add("Amortisation schedule", "not_found",
            "Cannot assess: repayment details are incomplete in the supplied document.", "RBI KFS para 6; Annex C", "", "missing")

    gn, dn_, _ = _present(fields, "grievance_officer")
    add("Grievance officer name", "found" if gn else "not_found",
        dn_ if gn else "No grievance officer name found in the supplied document.", "RBI KFS Annex A Part 2 item 3", dn_, "positive" if gn else "missing")
    gc = fields.get("grievance_contact") or {}
    if gc.get("status") == "found-ai" and not gc.get("confirmed"):
        add("Grievance contact (email/phone, linked to grievance section)", "cannot_verify",
            f"AI-suggested contact {gc.get('value')} is UNCONFIRMED. Confirm it before it counts.",
            "RBI KFS Annex A Part 2 item 3; DL para 11", str(gc.get("value")), "ai_unconfirmed")
    elif gc.get("value") and gc.get("linked_to_grievance"):
        prov = " (AI-suggested, USER-CONFIRMED - provenance retained)" if gc.get("status") == "found-ai" else ""
        add("Grievance contact (email/phone, linked to grievance section)", "found",
            f"Contact found inside grievance section: {gc.get('value')}.{prov}", "RBI KFS Annex A Part 2 item 3; DL para 11",
            str(gc.get("value")), "ai_confirmed" if gc.get("status") == "found-ai" else "positive")
    elif gc.get("value"):
        add("Grievance contact (email/phone, linked to grievance section)", "not_found",
            f"An email/phone ({gc.get('value')}) appears elsewhere but NOT inside the grievance section — an unrelated lender email must not count. Ask for the grievance officer's contact.",
            "RBI KFS Annex A Part 2 item 3; DL para 11", str(gc.get("value")), "ambiguous_timing")
    else:
        add("Grievance contact (email/phone, linked to grievance section)", "not_found",
            "No grievance contact found. Ask the lender in writing.", "RBI KFS Annex A Part 2 item 3; DL para 11", "", "missing")

    # Validity with duration vs tenure-based minimum; unit preserved (working vs calendar days)
    vv = _present(fields, "kfs_validity")
    vd = _days_value(fields, "kfs_validity_days")
    vunit = ((fields.get("kfs_validity_days") or {}).get("unit")) or "days?"
    if vv[2] == "ai_unconfirmed":
        add("KFS validity period (pre-agreement thinking time)", "cannot_verify",
            f"Validity duration is AI-suggested and UNCONFIRMED: {vv[1]} Confirm before assessing.",
            "RBI KFS para 5", vv[1], "ai_unconfirmed")
    elif tenure is None:
        add("KFS validity period (pre-agreement thinking time)", "cannot_verify",
            (f"Validity text: {vv[1]}. " if vv[0] else "No validity period found. ")
            + "The loan tenure is also unknown, so the minimum (3 working days for loans of 7 days or more, otherwise 1 day) cannot be checked.",
            "RBI KFS para 5", vv[1], "missing")
    elif vd is None:
        add("KFS validity period (pre-agreement thinking time)", "cannot_verify" if vv[0] else "not_found",
            (f"A validity period is mentioned but its length is unclear ({vv[1]}). Ask for an explicit number of days. " if vv[0]
             else "No validity period found. ") + f"For a ~{_fmt(tenure)}-month loan the KFS should state its validity in working days.",
            "RBI KFS para 5", vv[1], "ambiguous_timing" if vv[0] else "missing")
    else:
        tenor_days = float(tenure) * 30
        minimum = 3.0 if tenor_days >= 7 else 1.0
        if vunit != "working_days":
            add("KFS validity period (pre-agreement thinking time)", "cannot_verify",
                f"Stated {_fmt(vd)} {_unit(vunit)} - the minimum is {_fmt(minimum)} WORKING days and calendar days are not equivalent "
                "(3 calendar days do not prove 3 working days). Actual issue dates would be needed to count working days.",
                "RBI KFS para 5", f"{_fmt(vd)} {vunit}", "ambiguous_timing")
        elif vd >= minimum:
            add("KFS validity period (pre-agreement thinking time)", "found",
                f"Stated {_fmt(vd)} working days meets the minimum of {_fmt(minimum)} working days for a ~{tenor_days:.0f}-day loan. The lender is bound by these terms if you agree within this period.",
                "RBI KFS para 5", f"{_fmt(vd)} {vunit}", "positive")
        else:
            add("KFS validity period (pre-agreement thinking time)", "not_found",
                f"Stated {_fmt(vd)} {_unit(vunit)} appears below minimum {_fmt(minimum)} working days for a ~{tenor_days:.0f}-day loan. Confirm in writing; this reads the document only and is not a compliance verdict.",
                "RBI KFS para 5", f"{_fmt(vd)} {vunit}", "positive")

    add("Recovery agent clause reference", "cannot_verify",
        "Requires full loan agreement clause; not verifiable from KFS excerpt alone.",
        "RBI KFS Annex A Part 2 item 1", "", "na")

    if not is_digital_loan:
        add("Cooling-off exit option (digital loans: Board-set, min 1 day)", "cannot_verify",
            "Not assessed: loan marked non-digital. Applies to digital lending scope only.",
            "DL Directions 8-May-2025 para 10", "", "na")
        add("Lender name stated (DLA match needs dated snapshot)", "cannot_verify",
            "Not assessed: loan marked non-digital.", "DL Directions paras 8-9", "", "na")
    else:
        cd = _days_value(fields, "cooling_off_days")
        co = fields.get("cooling_off") or {}
        cod = fields.get("cooling_off_days") or {}
        cunit = _unit(cod.get("unit"))
        if cod.get("status") == "found-ai" and not cod.get("confirmed"):
            add("Cooling-off exit option (digital loans: Board-set, min 1 day)", "cannot_verify",
                "Cooling-off duration is AI-suggested and UNCONFIRMED. Confirm before assessing.",
                "DL Directions 8-May-2025 para 10; KFS footnote 1", "", "ai_unconfirmed")
        elif cd is None:
            add("Cooling-off exit option (digital loans: Board-set, min 1 day)",
                "not_found" if not co.get("value") else "cannot_verify",
                ("No cooling-off period found in the supplied document. The exit right cannot be confirmed from paper alone." if not co.get("value")
                 else f"A cooling-off period is mentioned but its length is unclear ({co.get('evidence')}). Ask for an explicit number of days; the minimum is 1 day."),
                "DL Directions 8-May-2025 para 10; KFS footnote 1", str(co.get("evidence") or ""), "missing")
        elif cd <= 0:
            add("Cooling-off exit option (digital loans: Board-set, min 1 day)", "not_found",
                f"Stated {_fmt(cd)} {cunit} does not meet the 1-day minimum. Confirm in writing; the actual exit process needs bank records.",
                "DL Directions 8-May-2025 para 10", f"{_fmt(cd)} {cunit}", "positive")
        else:
            add("Cooling-off exit option (digital loans: Board-set, min 1 day)", "found",
                f"Stated {_fmt(cd)} {cunit} meets the 1-day minimum. You can exit by repaying the principal and proportionate APR, with no penalty (only a disclosed one-time processing fee may be kept). Paper check only.",
                "DL Directions 8-May-2025 para 10", f"{_fmt(cd)} {cunit}", "positive")
        ln, dn3, _ = _present(fields, "lender_name")
        if ln:
            add("Lender name stated (DLA match needs dated snapshot)", "found",
                f"{dn3}. Being listed in an app directory is not RBI approval.",
                "DL Directions paras 8-9", dn3, "positive")
        else:
            add("Lender name stated (DLA match needs dated snapshot)", "not_found",
                "Lender name not found, so the lending app's lender cannot be confirmed.", "DL Directions paras 8-9", "", "missing")
    return out
