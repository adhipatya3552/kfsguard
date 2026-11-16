"""Deterministic Hindi/English explanations. Templates only; LLM optional and never alters numbers."""
from __future__ import annotations

def build_explanation(fields: dict, calc: dict | None, checks: list[dict], lang: str = "en") -> str:
    g = lambda k: (fields.get(k) or {}).get("value")
    sanc, net, emi, n = g("sanctioned_amount"), g("net_disbursed_amount"), g("emi_amount"), g("num_instalments")
    calc_apr = (calc or {}).get("nominal_apr_pct")
    disc_apr = g("disclosed_apr")
    missing = [c["rule"] for c in checks if c["status"] == "not_found"]
    if lang == "hi":
        lines = ["KFSGuard सरल सारांश (केवल दस्तावेज़ के आधार पर):"]
        lines.append(f"- आपको वास्तव में मिलेंगे: ₹{net} (स्वीकृत ₹{sanc})।" if net else "- मिलने वाली राशि दस्तावेज़ में नहीं मिली।")
        lines.append(f"- आपको चुकाने हैं: ₹{emi} x {n} माह।" if emi and n else "- किस्त विवरण अधूरा है।")
        if calc_apr: lines.append(f"- हमारी गणना (RBI Annex B तरीका): वार्षिक APR लगभग {calc_apr}%।")
        if disc_apr: lines.append(f"- दस्तावेज़ में लिखा APR: {disc_apr}%। अंतर हो तो लिखित में पूछें।")
        lines.append(f"- नहीं मिली जानकारी: {', '.join(missing[:4])}।" if missing else "- मुख्य जानकारी मिली।")
        lines.append("अगला कदम: KFS प्रपोजल नंबर, APR शीट और grievance officer का ईमेल लिखित में माँगें। यह कानूनी सलाह नहीं है।")
        return "\n".join(lines)
    lines = ["KFSGuard plain-English summary (from this document only):"]
    lines.append(f"- You actually receive: Rs {net} (sanctioned Rs {sanc})." if net else "- Net amount not found in document.")
    lines.append(f"- You repay: Rs {emi} x {n} months." if emi and n else "- Repayment schedule incomplete.")
    if calc_apr: lines.append(f"- Our independent APR (RBI Annex B method, monthly IRR x12): ~{calc_apr}%.")
    if disc_apr: lines.append(f"- Document states APR: {disc_apr}%. If different, ask lender in writing.")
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
