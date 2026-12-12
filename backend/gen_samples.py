"""Generate synthetic KFS demo documents (fictional lenders, clearly marked): A-F text PDFs,
G a scanned (image-only) PDF and H a phone photo, for the OCR path."""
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

# --- Irregular schedule: step-up EMIs + a later one-off charge (dated-cashflow engine) ---
make("offer_F_irregular_schedule.pdf", [
    "Key Facts Statement (SYNTHETIC DEMO)", "Lender: Demo StepUp Finance (fictional)",
    "KFS proposal no: DEMO-F-001", "Sanctioned loan amount: Rs 60,000",
    "Processing fee: Rs 1,200 deducted upfront", "Net disbursed amount: Rs 58,800",
    "Other charges: Rs 500 annual maintenance charge payable at month 12",
    "Interest rate: 16% fixed (step-up repayment)", "Loan term: 24 months",
    "Disclosed APR: 18.5%",
    "Repayment schedule:",
    "Months 1-6: Rs 2,000 per month",
    "Months 7-24: Rs 3,300 per month",
    "Month 12: Annual maintenance charge Rs 500",
    "Grievance officer: Anil Mehta, grievance@demostepup.example, 1800-000-006",
    "Cooling-off period: 3 days.", "Validity: 3 working days.",
])

# --- Scanned and photographed copies (OCR path). Image-only: no text layer at all. ---
def _raster(src_pdf, dpi=200):
    import pymupdf
    from PIL import Image
    pix = pymupdf.open(os.path.join(OUT, src_pdf))[0].get_pixmap(dpi=dpi)
    return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

def make_scanned(src_pdf, out_pdf):
    import pymupdf
    img = _raster(src_pdf, 200).convert("L")
    p = os.path.join(OUT, out_pdf)
    tmp = io.BytesIO(); img.save(tmp, format="PNG")
    doc = pymupdf.open(); page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=tmp.getvalue())
    doc.save(p); print("wrote", p)

def make_photo(src_pdf, out_jpg):
    import random
    from PIL import Image, ImageFilter, ImageEnhance
    random.seed(7)
    img = _raster(src_pdf, 150)
    img = img.crop((0, 0, img.width, int(img.height * 0.45)))         # phone shot of the top half
    img = img.rotate(-2.5, expand=True, fillcolor=(214, 208, 196))   # slight tilt, desk background
    img = ImageEnhance.Brightness(img).enhance(0.9)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    px = img.load()
    for _ in range(img.width * img.height // 60):                     # sensor noise
        x, y = random.randrange(img.width), random.randrange(img.height)
        v = random.randint(-40, 40); r, g, b = px[x, y]
        px[x, y] = (max(0, min(255, r + v)), max(0, min(255, g + v)), max(0, min(255, b + v)))
    p = os.path.join(OUT, out_jpg); img.save(p, quality=70); print("wrote", p)

import io
make_scanned("offer_A_fee_heavy.pdf", "offer_G_scanned_copy_of_A.pdf")
make_photo("offer_B_zero_fee.pdf", "offer_H_phone_photo_of_B.jpg")
