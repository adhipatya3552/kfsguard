"""Rule-based disclosure checker. KFS 15-Apr-2024 vs Digital Lending 8-May-2025 kept separate.
Statuses: found / not_found / cannot_verify. value_state adds explicit_zero/positive/missing/ambiguous_timing/na.
Never claims compliance.
"""
from __future__ import annotations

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
        return True, f"explicitly disclosed as 0 (evidence: {(f.get('evidence') or '')[:120]})", "explicit_zero"
    if f.get("status") == "found-ai":
        return True, f"AI-suggested, USER-CONFIRMED: {v} (evidence: {(f.get('evidence') or '')[:120]})", "ai_confirmed"
    return True, f"found: {v} (evidence: {(f.get('evidence') or '')[:120]})", "positive"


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
        ("Found. " if p else "Not found in supplied document; ask lender in writing. Absence here does not prove non-compliance. ") + d,
        "RBI KFS 15-Apr-2024 para 5", d, vs if p else "missing")

    p, d, vs = _present(fields, "sanctioned_amount")
    add("Sanctioned amount", "found" if p else "not_found",
        ("Found. " if p else "Not found. ") + d, "RBI KFS Annex A Part 1 item 2", d, vs if p else "missing")

    p, d, vs = _present(fields, "loan_tenure_months")
    add("Tenure", "found" if p else "not_found",
        ("Found. " if p else "Not found in supplied document. ") + d, "RBI KFS Annex A Part 1 item 4", d, vs if p else "missing")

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
        add("Repayment instalments (EMI count + amount)", "found", f"Both present. {de} | {dn}",
            "RBI KFS Annex A Part 1 item 5", f"{de} | {dn}", "positive")
    else:
        add("Repayment instalments (EMI count + amount)", "not_found",
            f"EMI present={pe}, count present={pn}. Both required. Ask lender for dated schedule.",
            "RBI KFS Annex A Part 1 item 5", "", "missing")

    p, d, vs = _present(fields, "interest_rate")
    pt = (fields.get("interest_rate_type") or {}).get("value")
    add("Interest rate (+ type if shown)", "found" if p else "not_found",
        (f"Rate found, type={pt}. " if p else "Not found. ") + d, "RBI KFS Annex A Part 1 item 6", d, vs if p else "missing")

    # Fees with ambiguity states
    for key, label in [("processing_fee", "Processing fee"), ("other_charges_re", "Other charges to RE"),
                       ("third_party_charges", "Third-party charges via RE")]:
        p, d, vs = _present(fields, key)
        timing = (fields.get(key) or {}).get("timing", "unknown")
        if vs == "ai_unconfirmed":
            add(f"Fee disclosure: {label}", "cannot_verify",
                f"{label} is AI-suggested and UNCONFIRMED and cannot count as disclosed. {d}",
                "RBI KFS Annex A Part 1 item 8; paras 6-7", d, "ai_unconfirmed")
        elif not p:
            add(f"Fee disclosure: {label}", "not_found",
                f"{label} not found in supplied document (an explicit 0 would count as disclosed). Absence here does not prove non-compliance.",
                "RBI KFS Annex A Part 1 item 8; paras 6-7", "", "missing")
        elif vs == "explicit_zero":
            add(f"Fee disclosure: {label}", "found", f"{label} explicitly disclosed as 0. " + d,
                "RBI KFS Annex A Part 1 item 8; paras 6-7", d, "explicit_zero")
        elif timing == "unknown":
            add(f"Fee disclosure: {label}", "cannot_verify",
                f"{label} amount found but payment timing unclear ({d}). Clarify: deducted upfront, paid separately, monthly, or later? APR scope may exclude it.",
                "RBI KFS Annex A Part 1 item 8; paras 6-7", d, "ambiguous_timing")
        else:
            add(f"Fee disclosure: {label}", "found", f"{label} disclosed (timing hint: {timing}). " + d,
                "RBI KFS Annex A Part 1 item 8; paras 6-7", d, "positive")

    pa, da, _ = _present(fields, "disclosed_apr")
    add("APR figure in KFS", "found" if pa else "not_found",
        (f"APR number found. " if pa else "APR number not found. ") + da, "RBI KFS para 6", da, "positive" if pa else "missing")
    add("APR computation sheet", "cannot_verify",
        "A printed APR number does not prove its computation sheet is attached. Ask for the sheet + amortisation schedule; verify against independent recalculation.",
        "RBI KFS para 6; Annex B", "", "na")
    if sch_doc:
        add("Amortisation schedule", "found",
            f"A repayment schedule ({len(sch_rows)} rows) is printed in the document and was used for the APR. "
            "Paper check only: confirm it matches the loan agreement.", "RBI KFS para 6; Annex C", "", "positive")
    elif pe and pn:
        add("Amortisation schedule", "cannot_verify",
            "EMI + count alone do not prove the full dated schedule is attached. Ask for the schedule.",
            "RBI KFS para 6; Annex C", "", "na")
    else:
        add("Amortisation schedule", "not_found",
            "Cannot assess: repayment details incomplete in supplied document.", "RBI KFS para 6; Annex C", "", "missing")

    gn, dn_, _ = _present(fields, "grievance_officer")
    add("Grievance officer name", "found" if gn else "not_found",
        (f"Name found. " if gn else "Name not found. ") + dn_, "RBI KFS Annex A Part 2 item 3", dn_, "positive" if gn else "missing")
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
            "No contact found. Ask lender in writing.", "RBI KFS Annex A Part 2 item 3; DL para 11", "", "missing")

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
            f"Validity text: {vv[1]} Tenure unknown, so the applicable minimum (3 working days if tenor>=7 days, else 1 day) cannot be established. Provide tenure + validity days.",
            "RBI KFS para 5", vv[1], "missing")
    elif vd is None:
        add("KFS validity period (pre-agreement thinking time)", "cannot_verify" if vv[0] else "not_found",
            (f"Validity text present but duration ambiguous/unparsed ({vv[1]}). Ambiguous text is not verification; state explicit days. " if vv[0]
             else "Validity text not found. ") + f"Tenure ~{tenure} months needs evidence of validity days.",
            "RBI KFS para 5", vv[1], "ambiguous_timing" if vv[0] else "missing")
    else:
        tenor_days = float(tenure) * 30
        minimum = 3.0 if tenor_days >= 7 else 1.0
        if vunit != "working_days":
            add("KFS validity period (pre-agreement thinking time)", "cannot_verify",
                f"Stated {vd} {vunit} - the minimum is {minimum} WORKING days and calendar days are not equivalent "
                "(3 calendar days do not prove 3 working days). Actual issue dates would be needed to count working days.",
                "RBI KFS para 5", f"{vd} {vunit}", "ambiguous_timing")
        elif vd >= minimum:
            add("KFS validity period (pre-agreement thinking time)", "found",
                f"Stated {vd} working days meets minimum {minimum} working days for ~{tenor_days:.0f}-day tenor (unit as stated). RE is bound if borrower agrees in window.",
                "RBI KFS para 5", f"{vd} {vunit}", "positive")
        else:
            add("KFS validity period (pre-agreement thinking time)", "not_found",
                f"Stated {vd} {vunit} appears below minimum {minimum} working days for ~{tenor_days:.0f}-day tenor. Confirm in writing; reading from document only, not a compliance verdict.",
                "RBI KFS para 5", f"{vd} {vunit}", "positive")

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
        cunit = cod.get("unit") or "day(s)"
        if cod.get("status") == "found-ai" and not cod.get("confirmed"):
            add("Cooling-off exit option (digital loans: Board-set, min 1 day)", "cannot_verify",
                "Cooling-off duration is AI-suggested and UNCONFIRMED. Confirm before assessing.",
                "DL Directions 8-May-2025 para 10; KFS footnote 1", "", "ai_unconfirmed")
        elif cd is None:
            add("Cooling-off exit option (digital loans: Board-set, min 1 day)",
                "not_found" if not co.get("value") else "cannot_verify",
                ("Cooling-off text not found in supplied document. Exit right cannot be confirmed from paper alone; operational compliance needs bank records. " if not co.get("value")
                 else f"Cooling-off mentioned but days ambiguous/unparsed ({co.get('evidence')}). Ambiguous text is not verification; state explicit days. Minimum is 1 day. "),
                "DL Directions 8-May-2025 para 10; KFS footnote 1", str(co.get("evidence") or ""), "missing")
        elif cd <= 0:
            add("Cooling-off exit option (digital loans: Board-set, min 1 day)", "not_found",
                f"Stated {cd} {cunit} does not meet the 1-day minimum (checked numerically). Confirm in writing; operational exit needs bank records.",
                "DL Directions 8-May-2025 para 10", f"{cd} {cunit}", "positive")
        else:
            add("Cooling-off exit option (digital loans: Board-set, min 1 day)", "found",
                f"Stated {cd} {cunit} meets the 1-day minimum (checked numerically). Exit = principal + proportionate APR, no penalty (only disclosed one-time processing fee may be retained). Paper check only.",
                "DL Directions 8-May-2025 para 10", f"{cd} {cunit}", "positive")
        ln, dn3, _ = _present(fields, "lender_name")
        if ln:
            add("Lender name stated (DLA match needs dated snapshot)", "found",
                f"Lender name found: {dn3} Directory matching is secondary; self-reported listings are not RBI approval.",
                "DL Directions paras 8-9", dn3, "positive")
        else:
            add("Lender name stated (DLA match needs dated snapshot)", "not_found",
                "Lender name not found; DLA association cannot be confirmed.", "DL Directions paras 8-9", "", "missing")
    return out
