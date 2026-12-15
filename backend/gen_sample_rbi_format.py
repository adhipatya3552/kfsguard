"""Offer I: a synthetic KFS laid out in RBI's official format (KFS circular of 15 April 2024).

Page 1 follows Annex A Part 1, page 2 Annex A Part 2 and the Annex B APR computation sheet,
page 3 the Annex C repayment schedule. The loan figures are RBI's own Annex B illustration
(Rs 20,000; Rs 240 + Rs 160 fees; Rs 19,600 received; 24 monthly EPIs of Rs 970 at 15% fixed;
APR 17.07%). The lender, names and contacts are fictional and every page says so.

Run from the project root:  python -m backend.gen_sample_rbi_format
"""
import os
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = os.path.join(os.path.dirname(__file__), "samples", "offer_I_RBI_format.pdf")
W, H = A4
L, R = 40, W - 40


def _banner(c, title):
    c.setFont("Helvetica-Bold", 11)
    c.drawString(L, H - 40, "SYNTHETIC DEMO - NOT A REAL LOAN - KFSGuard sample in RBI KFS format (Annex A/B/C)")
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(W / 2, H - 62, title)


def _row(c, y, cells, bold=False, size=8.5):
    """Draw one table row: cells are (x, text). Same baseline, so text readers keep it on one line."""
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    for x, text in cells:
        c.drawString(x, y, text)
    c.setLineWidth(0.4)
    c.line(L, y - 4, R, y - 4)
    return y - 15


def page1(c):
    _banner(c, "Key Facts Statement - Part 1 (Interest rate and fees/charges)")
    c.setFont("Helvetica", 9)
    c.drawString(L, H - 80, "Lender: Demo Sahayak Finance Ltd (fictional NBFC)")
    c.drawString(L, H - 92, "Validity of this KFS: 3 working days")
    y = H - 110
    y = _row(c, y, [(L, "1"), (L + 18, "Loan proposal/ account No. DEMO-I-001"), (330, "Type of Loan: Personal Loan")])
    y = _row(c, y, [(L, "2"), (L + 18, "Sanctioned Loan amount (in Rupees)"), (330, "20,000")])
    y = _row(c, y, [(L, "3"), (L + 18, "Disbursal schedule: Disbursement in stages or 100% upfront"), (330, "100% upfront")])
    y = _row(c, y, [(L, "4"), (L + 18, "Loan term (year/months/days)"), (330, "24 months")])
    y = _row(c, y, [(L, "5"), (L + 18, "Instalment details")], bold=True)
    y = _row(c, y, [(L + 18, "Type of instalments"), (150, "Number of EPIs"), (240, "EPI (Rs)"),
                    (330, "Commencement of repayment, post sanction")], size=8)
    y = _row(c, y, [(L + 18, "Monthly"), (150, "24"), (240, "970"), (330, "30 days")])
    y = _row(c, y, [(L, "6"), (L + 18, "Interest rate (%) and type (fixed or floating or hybrid)"), (330, "15% Fixed")])
    y = _row(c, y, [(L, "7"), (L + 18, "Additional information in case of floating rate of interest"), (330, "Not applicable (fixed rate)")])
    y = _row(c, y, [(L, "8"), (L + 18, "Fee/ Charges")], bold=True)
    y = _row(c, y, [(L + 18, "Charge"), (190, "Payable to the RE (A)"), (380, "Payable to a third party through RE (B)")], size=8)
    y = _row(c, y, [(190, "One-time/ Recurring"), (290, "Amount (in Rs)"), (380, "One-time/ Recurring"), (480, "Amount (in Rs)")], size=8)
    y = _row(c, y, [(L, "(i)"), (L + 18, "Processing fees"), (190, "One-time"), (290, "240")])
    y = _row(c, y, [(L, "(ii)"), (L + 18, "Insurance charges"), (380, "One-time"), (480, "160")])
    y = _row(c, y, [(L, "(iii)"), (L + 18, "Valuation fees"), (190, "NA")])
    y = _row(c, y, [(L, "(iv)"), (L + 18, "Any other (please specify)"), (190, "NA")])
    y = _row(c, y, [(L, "9"), (L + 18, "Annual Percentage Rate (APR) (%)"), (330, "17.07%")])
    y = _row(c, y, [(L, "10"), (L + 18, "Details of Contingent Charges (in Rs or %, as applicable)")], bold=True)
    y = _row(c, y, [(L, "(i)"), (L + 18, "Penal charges, if any, in case of delayed payment"), (330, "2% per month on the overdue instalment")])
    y = _row(c, y, [(L, "(ii)"), (L + 18, "Other penal charges, if any"), (330, "NA")])
    y = _row(c, y, [(L, "(iii)"), (L + 18, "Foreclosure charges, if applicable"), (330, "Nil")])
    y = _row(c, y, [(L, "(iv)"), (L + 18, "Charges for switching of loans from floating to fixed rate"), (330, "NA")])
    y = _row(c, y, [(L, "(v)"), (L + 18, "Any other charges (please specify)"), (330, "NA")])


def page2(c):
    _banner(c, "Key Facts Statement - Part 2 (Other qualitative information)")
    y = H - 90
    y = _row(c, y, [(L, "1"), (L + 18, "Clause of Loan agreement relating to engagement of recovery agents"), (400, "Clause 12")])
    y = _row(c, y, [(L, "2"), (L + 18, "Clause of Loan agreement which details grievance redressal mechanism"), (400, "Clause 14")])
    y = _row(c, y, [(L, "3"), (L + 18, "Phone number and email id of the nodal grievance redressal officer")])
    y = _row(c, y, [(L + 18, "Grievance officer: Meera Iyer, grievance@demosahayak.example, 1800-000-009")])
    y = _row(c, y, [(L, "4"), (L + 18, "Whether the loan is, or in future maybe, subject to transfer to other REs or securitisation"), (470, "No")])
    y = _row(c, y, [(L, "5"), (L + 18, "Collaborative lending arrangements (e.g., co-lending/ outsourcing)"), (470, "NA")])
    y = _row(c, y, [(L, "6"), (L + 18, "Digital loans: Cooling off/look-up period without penalty on prepayment"), (470, "3 days")])
    y -= 18
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(W / 2, y, "Annex B - Computation of APR (illustration figures)")
    y -= 20
    for no, label, value in [
        ("1", "Sanctioned Loan amount (in Rupees) (Sl no. 2 of the KFS template - Part 1)", "20,000"),
        ("2", "Loan Term (in years/ months/ days) (Sl No.4 of the KFS template - Part 1)", "24 months"),
        ("a)", "No. of instalments for payment of principal, in case of non-equated periodic loans", "-"),
        ("b)", "Type of EPI", "Monthly"),
        ("", "Amount of each EPI (in Rupees)", "970"),
        ("", "nos. of EPIs (e.g., no. of EMIs in case of monthly instalments)", "24"),
        ("c)", "No. of instalments for payment of capitalised interest, if any", "-"),
        ("d)", "Commencement of repayments, post sanction (Sl No. 5 of the KFS template - Part 1)", "30 days"),
        ("3", "Interest rate type (fixed or floating or hybrid) (Sl No. 6 of the KFS template - Part 1)", "Fixed"),
        ("4", "Rate of Interest (Sl No. 6 of the KFS template - Part 1)", "15%"),
        ("5", "Total Interest Amount to be charged during the entire tenor of the loan (in Rupees)", "3,274"),
        ("6", "Fee/ Charges payable (in Rupees)", "400"),
        ("A", "Payable to the RE (Sl No.8A of the KFS template-Part 1)", "240"),
        ("B", "Payable to third-party routed through RE (Sl No.8B of the KFS template - Part 1)", "160"),
        ("7", "Net disbursed amount (1-6) (in Rupees)", "19,600"),
        ("8", "Total amount to be paid by the borrower (sum of 1 and 5) (in Rupees)", "23,274"),
        ("9", "Annual Percentage rate - Effective annualized interest rate (in percentage)", "17.07%"),
        ("10", "Schedule of disbursement as per terms and conditions", "100% upfront"),
        ("11", "Due date of payment of instalment and interest", "5th of each month"),
    ]:
        y = _row(c, y, [(L, no), (L + 22, label), (480, value)], size=8)


def page3(c):
    _banner(c, "Annex C - Repayment Schedule under Equated Periodic Instalment")
    y = H - 92
    y = _row(c, y, [(L + 10, "Instalment No."), (150, "Outstanding Principal (in Rupees)"), (310, "Principal (in Rupees)"),
                    (410, "Interest (in Rupees)"), (500, "Instalment (in Rupees)")], bold=True, size=8)
    # RBI's table: interest at 15%/12 on the running balance, EPI Rs 969.73 shown rounded to Rs 970.
    bal, rate, epi = 20000.0, 0.15 / 12, 969.732960939
    for k in range(1, 25):
        interest = bal * rate
        principal = epi - interest
        y = _row(c, y, [(L + 30, str(k)), (180, f"{round(bal):,}"), (330, f"{round(principal):,}"),
                        (430, f"{round(interest):,}"), (520, "970")])
        bal -= principal


def main():
    c = canvas.Canvas(OUT, pagesize=A4)
    c.setTitle("Synthetic KFS in RBI format (KFSGuard demo)")
    for draw in (page1, page2, page3):
        draw(c)
        c.showPage()
    c.save()
    print("wrote", OUT)


if __name__ == "__main__":
    main()
