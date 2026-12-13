"""Deterministic Hindi/English explanations. Templates only; LLM optional and never alters numbers."""
from __future__ import annotations


def _inr(v) -> str:
    """Indian digit grouping (1,23,456.78); whole amounts without '.0'. Non-numbers pass through."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return str(v)
    neg, v = v < 0, abs(float(v))
    whole, frac = divmod(round(v * 100), 100)
    digits = str(int(whole))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups + [tail])
    out = digits + (f".{int(frac):02d}" if frac else "")
    return ("-" if neg else "") + out


def _num(v) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)

def build_explanation(fields: dict, calc: dict | None, checks: list[dict], lang: str = "en") -> str:
    g = lambda k: (fields.get(k) or {}).get("value")
    sanc, net, emi, n = g("sanctioned_amount"), g("net_disbursed_amount"), g("emi_amount"), g("num_instalments")
    calc_apr = (calc or {}).get("nominal_apr_pct")
    has_apr = isinstance(calc_apr, (int, float))
    disc_apr = g("disclosed_apr")
    missing = [c["rule"] for c in checks if c["status"] == "not_found"]
    pays = (calc or {}).get("schedule_payments") or []
    if pays:
        tot = sum(p.get("amount", 0) for p in pays)
        inst = [p for p in pays if p.get("kind") == "instalment"]
        lo, hi = min(p["amount"] for p in inst), max(p["amount"] for p in inst)
        sched_en = f"- You repay {len(pays)} payments totalling Rs {_inr(tot)} (instalments vary Rs {_inr(lo)} to Rs {_inr(hi)}; irregular schedule)."
        sched_hi = f"- आपको कुल {len(pays)} भुगतान करने हैं, कुल ₹{_inr(tot)} (किस्तें ₹{_inr(lo)} से ₹{_inr(hi)} तक बदलती हैं; अनियमित अनुसूची)।"
    else:
        sched_en = sched_hi = None
    if lang == "hi":
        lines = ["KFSGuard सरल सारांश (केवल दस्तावेज़ के आधार पर):"]
        lines.append(f"- आपको वास्तव में मिलेंगे: ₹{_inr(net)} (स्वीकृत ₹{_inr(sanc) if sanc is not None else '—'})।" if net else "- मिलने वाली राशि दस्तावेज़ में नहीं मिली।")
        lines.append(sched_hi or (f"- आपको चुकाने हैं: ₹{_inr(emi)} x {_num(n)} माह।" if emi and n else "- किस्त विवरण अधूरा है।"))
        if has_apr: lines.append(f"- हमारी गणना (RBI Annex B तरीका): वार्षिक APR लगभग {_num(calc_apr)}%।")
        if disc_apr is not None: lines.append(f"- दस्तावेज़ में लिखा APR: {_num(disc_apr)}%। अंतर हो तो लिखित में पूछें।")
        lines.append(f"- नहीं मिली जानकारी: {', '.join(missing[:4])}।" if missing else "- मुख्य जानकारी मिली।")
        lines.append("अगला कदम: KFS प्रपोजल नंबर, APR शीट और grievance officer का ईमेल लिखित में माँगें। यह कानूनी सलाह नहीं है।")
        return "\n".join(lines)
    lines = ["KFSGuard plain-English summary (from this document only):"]
    lines.append(f"- You actually receive: Rs {_inr(net)} (sanctioned Rs {_inr(sanc) if sanc is not None else '—'})." if net else "- Net amount not found in document.")
    lines.append(sched_en or (f"- You repay: Rs {_inr(emi)} x {_num(n)} months." if emi and n else "- Repayment schedule incomplete."))
    if has_apr: lines.append(f"- Our independent APR (RBI Annex B method, monthly IRR x12): ~{_num(calc_apr)}%.")
    if disc_apr is not None: lines.append(f"- Document states APR: {_num(disc_apr)}%. If different, ask lender in writing.")
    lines.append(f"- Missing in document: {', '.join(missing[:4])}." if missing else "- Key fields found.")
    lines.append("Next: ask for KFS proposal no, APR sheet and grievance officer email in writing. Not legal advice; verify at cms.rbi.org.in / sachet / 1930.")
    return "\n".join(lines)

CLARIFICATION_TEMPLATE = """Namaste,

Please share in writing on letterhead / official email for loan proposal {proposal}:
1. Sanctioned amount, net disbursed amount, all fees (processing, insurance, other) separately
2. Annualised APR with computation sheet + amortisation schedule
3. First EMI date, every instalment amount and date
4. Cooling-off days and grievance officer name/email/phone
5. KFS proposal number and validity

Regards,
Borrower (KFSGuard-assisted review; not legal advice)
"""
