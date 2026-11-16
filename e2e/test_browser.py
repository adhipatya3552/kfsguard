"""KFSGuard browser E2E (Playwright + free Chromium headless shell).
Run: backend on :8000, frontend production on :3100, then:
  .venv/Scripts/python e2e/test_browser.py
Covers Report: A (Offer A 24.48) / B (Offer B 18.0) / C (edit 46000->26.77 + PDF) /
D (Offer E refuses) / E (unknown fee blocks) / F (EN+HI reports) / G (AI unavailable honesty).
"""
import os, sys, tempfile, pathlib

BASE = "http://127.0.0.1:3100"
TMP = pathlib.Path(tempfile.gettempdir()) / "kfsguard_e2e"
TMP.mkdir(exist_ok=True)

CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" | {detail}" if detail and not cond else ""))


def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(accept_downloads=True)
        page = ctx.new_page()
        page.goto(BASE, wait_until="networkidle")
        check("app loads", "KFSGuard" in page.title() or "Know Your Loan" in page.content())
        # Samples load async from /samples; wait for real options
        page.wait_for_function("() => document.querySelectorAll('select option').length > 1", timeout=20000)

        # A: Offer A
        page.select_option("select", "offer_A_fee_heavy.pdf")
        page.wait_for_selector("text=~24.48%", timeout=20000)
        body = page.content()
        check("A sanctioned 50000", "50000" in body)
        check("A net 47000", "47000" in body)
        check("A EMI 2496.21", "2496.21" in body)
        check("A APR 24.48", "24.48%" in body)

        # B: Offer B (wait on B-specific content, not "18%" which also appears on A)
        page.select_option("select", "offer_B_zero_fee.pdf")
        page.wait_for_selector("text=explicitly disclosed as 0", timeout=20000)
        body = page.content()
        check("B net 50000", "50000" in body)
        check("B APR 18", "18%" in body)
        check("B zero processing fee explicitly disclosed", "explicitly disclosed as 0" in body)

        # C: edit net 46000 (+ sanctioned 49000 for consistency) -> stale -> recalc 26.77 -> PDF
        page.select_option("select", "offer_A_fee_heavy.pdf")
        page.wait_for_selector("text=~24.48%", timeout=20000)
        net_input = page.locator('td:has-text("Net received Rs") + td input')
        san_input = page.locator('td:has-text("Sanctioned Rs") + td input')
        net_input.fill("46000")
        san_input.fill("49000")
        check("C stale banner", page.locator("text=Unsaved changes").count() > 0)
        page.click("text=Recalculate with my corrections")
        page.wait_for_selector("text=/26\\.77/", timeout=20000)
        check("C APR 26.77 after edit", "26.77" in page.content())
        with page.expect_download() as dl:
            page.click("text=Download PDF report")
        path = TMP / "c_report.pdf"
        dl.value.save_as(str(path))
        check("C PDF downloaded", path.exists() and path.stat().st_size > 2000, f"size={path.stat().st_size if path.exists() else 0}")
        import subprocess
        txt = subprocess.run([sys.executable, "-c",
            "import pymupdf,sys; print('\\n'.join(p.get_text() for p in pymupdf.open(sys.argv[1])))",
            str(path)], capture_output=True, text=True).stdout
        check("C PDF has 46000", "46000" in txt.replace(",", ""))
        check("C PDF has updated sanctioned 49000", "49000" in txt.replace(",", ""))
        check("C PDF has 26.77, no stale 24.48", "26.77" in txt and "24.48" not in txt)

        # D: Offer E refuses, no old APR
        page.select_option("select", "offer_E_incomplete_schedule.pdf")
        page.wait_for_selector("text=REFUSED", timeout=20000)
        check("D E refuses", "REFUSED" in page.content())
        check("D no stale APR shown", "~26.77%" not in page.content() and "~24.48%" not in page.content())

        # E: unknown-timing fee blocks definitive APR
        import pymupdf
        doc = pymupdf.open()
        pg = doc.new_page(); y = 72
        for ln in ["Key Facts Statement", "Lender: Demo Bank", "Sanctioned loan amount: Rs 50000",
                   "Net disbursed amount: Rs 47000", "Interest rate: 18% fixed", "Loan term: 24 months",
                   "Number of EMIs: 24", "EMI amount: Rs 2496.21", "Disclosed APR: 18%",
                   "Processing fee: Rs 2000", "Proposal no: DEMO-X"]:
            pg.insert_text((72, y), ln); y += 16
        upath = TMP / "unknown_fee.pdf"
        doc.save(upath)
        page.set_input_files('input[type="file"]', str(upath))
        page.wait_for_selector("text=REFUSED", timeout=20000)
        check("E unknown fee blocks APR", "UNKNOWN" in page.content())

        # F: language toggle + both reports
        page.select_option("select", "offer_A_fee_heavy.pdf")
        page.wait_for_selector("text=~24.48%", timeout=20000)
        page.click("text=Lang:")
        check("F Hindi explanation shown", "सरांश" in page.content() or "सारांश" in page.content())
        with page.expect_download() as dl2:
            page.click("text=Download PDF report")
        hip = TMP / "hi_report.pdf"
        dl2.value.save_as(str(hip))
        check("F Hindi PDF downloads", hip.exists() and hip.stat().st_size > 2000)

        # G: AI controls honest when Ollama absent
        check("G AI toggle present", page.locator("text=Use local AI-assisted").count() > 0)
        check("G AI unavailable stated", "unavailable" in page.content().lower())

        browser.close()

    failed = [n for n, ok, _ in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} browser checks passed")
    if failed:
        print("FAILED:", failed)
        sys.exit(1)


if __name__ == "__main__":
    main()
