"""Generate 5 synthetic KFS demo PDFs (fictional lenders, clearly marked)."""
import os
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = os.path.join(os.path.dirname(__file__), "samples")
os.makedirs(OUT, exist_ok=True)

def make(fname, lines):
    p = os.path.join(OUT, fname)
    c = canvas.Canvas(p, pagesize=A4)
    w, h = A4
    y = h - 50
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, "SYNTHETIC DEMO - NOT A REAL LOAN - KFSGuard sample")
    y -= 24
    c.setFont("Helvetica", 10)
    for ln in lines:
        c.drawString(40, y, ln[:105]); y -= 14
        if y < 60:
            c.showPage(); y = h - 50; c.setFont("Helvetica", 10)
    c.showPage(); c.save()
    print("wrote", p)

EMI = "2496.21"  # 50000 @18% 24mo

make("offer_A_fee_heavy.pdf", [
    "Key Facts Statement (SYNTHETIC DEMO)", "Lender: Demo Finserve NBFC (fictional)",
    "KFS proposal no: DEMO-A-001", "Sanctioned loan amount: Rs 50,000",
    "Processing fee: Rs 3,000 deducted upfront", "Net disbursed amount: Rs 47,000",
    "Interest rate: 18% fixed", "Loan term: 24 months", "Number of EMIs: 24",
    f"EMI amount: Rs {EMI}", "First repayment: 30 days after disbursal",
    "Disclosed APR: 18%", "Grievance officer: Ramesh Kumar, grievance@demofin.example, 1800-000-001",
    "Cooling-off period: 3 days. You may exit paying principal + proportionate APR.",
    "Validity: 3 working days.",
])
make("offer_B_zero_fee.pdf", [
    "Key Facts Statement (SYNTHETIC DEMO)", "Lender: Demo Finserve NBFC (fictional)",
    "KFS proposal no: DEMO-B-001", "Sanctioned loan amount: Rs 50,000",
    "Processing fee: Rs 0", "Net disbursed amount: Rs 50,000",
    "Interest rate: 18% fixed", "Loan term: 24 months", "Number of EMIs: 24",
    f"EMI amount: Rs {EMI}", "First repayment: 30 days after disbursal",
    "Disclosed APR: 18%", "Grievance officer: Ramesh Kumar, grievance@demofin.example, 1800-000-001",
    "Cooling-off period: 3 days.", "Validity: 3 working days.",
])
make("offer_C_missing_grievance.pdf", [
    "Key Facts Statement (SYNTHETIC DEMO)", "Lender: Demo Credit Ltd (fictional)",
    "KFS proposal no: DEMO-C-001", "Sanctioned loan amount: Rs 30,000",
    "Net disbursed amount: Rs 28,500", "Interest rate: 20% fixed",
    "Loan term: 12 months", "Number of EMIs: 12", "EMI amount: Rs 2630",
    "Disclosed APR: 20%",
    # grievance intentionally missing, cooling missing
])
make("offer_D_missing_charges.pdf", [
    "Key Facts Statement (SYNTHETIC DEMO)", "Lender: Demo Microfin (fictional)",
    "KFS proposal no: DEMO-D-001", "Sanctioned loan amount: Rs 40,000",
    "Net disbursed amount: Rs 40,000", "Interest rate: 16% fixed",
    "Loan term: 24 months", "Number of EMIs: 24", "EMI amount: Rs 1950",
    "Disclosed APR: 16%", "Grievance officer: Sita Devi, care@demomicro.example",
    # no fee lines at all
])
make("offer_E_incomplete_schedule.pdf", [
    "Key Facts Statement (SYNTHETIC DEMO)", "Lender: Demo Loans (fictional)",
    "Sanctioned loan amount: Rs 25,000", "Net disbursed amount: Rs 24,000",
    "Interest rate: 22% fixed",
    # tenure/EMI missing on purpose
    "Grievance officer: Help Desk, help@demoloans.example",
])
print("done")
