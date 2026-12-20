"""KFSGuard browser E2E (Playwright + free Chromium headless shell).
Run: frontend production on :3100, then:
  .venv/Scripts/python e2e/test_browser.py
Covers Report: A (Offer A 24.48) / B (Offer B 18.0) / C (edit 46000->26.77 + PDF) /
D (Offer E refuses) / E (unknown fee blocks) / F (EN+HI reports) / G (AI unavailable honesty).
"""
import os, sys, tempfile, pathlib

BASE = os.getenv("KFS_BASE_URL", "http://127.0.0.1:3100")
TMP = pathlib.Path(tempfile.gettempdir()) / "kfsguard_e2e"
TMP.mkdir(exist_ok=True)

CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f" | {detail}" if detail and not cond else ""))


def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception:  # bundled Chromium not downloaded: use installed Edge/Chrome instead
            try:
                browser = pw.chromium.launch(channel="msedge")
            except Exception:
                browser = pw.chromium.launch(channel="chrome")
        ctx = browser.new_context(accept_downloads=True)
        page = ctx.new_page()
        page.goto(BASE, wait_until="networkidle")
        check("app loads", "KFSGuard" in page.title() or "Know Your Loan" in page.content())
        # Tools, models, fonts and samples must all be present before disconnecting.
        page.on("pageerror", lambda exc: print("Browser error:", str(exc)[:220]))
        page.wait_for_selector("#privacy .ready", timeout=60000)
        requests = []
        def record(req):
            if req.url.startswith(("http:", "https:")):
                requests.append((req.method, req.url))
        ctx.on("request", record)
        ctx.set_offline(True)
        page.wait_for_function("() => document.querySelectorAll('select option').length > 1", timeout=20000)

        # A: the primary borrower action and the one-click demo coexist
        check("Borrower CTA", page.locator(".hero .primary").get_attribute("href") == "#workbench")
        page.get_by_role("button", name="Try a sample", exact=True).click()
        page.wait_for_selector("text=~24.48%", timeout=20000)
        body = page.content()
        page.wait_for_function("document.activeElement.id === 'results'")
        check("A picked in selector", page.locator(".sample-row select").input_value() == "offer_A_fee_heavy.pdf")
        check("A explains the fee", all(s in page.inner_text(".reason") for s in ["₹3,000", "₹47,000", "18%", "24.48%"]))
        page.click(".next")
        check("A review focuses flagged figure", page.evaluate("document.activeElement.closest('tr')?.innerText.includes('review')"))
        check("A sanctioned 50000", "50000" in body)
        check("A net 47000", "47000" in body)
        check("A EMI 2496.21", "2496.21" in body)
        check("A APR 24.48 (result card, not the hero illustration)", "24.48%" in page.inner_text(".apr-hero"))

        # B: Offer B (wait on B-specific content, not "18%" which also appears on A)
        page.select_option("select", "offer_B_zero_fee.pdf")
        page.wait_for_selector("text=explicitly disclosed as 0", timeout=20000)
        body = page.content()
        check("B net 50000", "50000" in body)
        check("B APR 18 (result card)", "18%" in page.inner_text(".apr-hero") and "24.48" not in page.inner_text(".apr-hero"))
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
            str(path)], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        check("C PDF has 46000", "46000" in txt.replace(",", ""))
        check("C PDF has updated sanctioned 49000", "49000" in txt.replace(",", ""))
        check("C PDF has 26.77, no stale 24.48", "26.77" in txt and "24.48" not in txt)

        # D: Offer E refuses, no old APR
        page.select_option("select", "offer_E_incomplete_schedule.pdf")
        page.wait_for_selector(".notice.err[role=alert]", timeout=20000)  # raw REFUSED text sits in "Technical details"
        check("D action points to missing EMI", page.get_attribute(".next", "href") == "#emi_amount")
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
        page.wait_for_selector("text=Choose when the fee is paid", timeout=20000)
        check("E fee timing action", page.get_attribute(".next", "href") == "#timing-processing_fee")
        check("E unknown fee blocks APR", "UNKNOWN" in page.content())

        # F: language toggle + both reports
        page.select_option("select", "offer_A_fee_heavy.pdf")
        page.wait_for_selector("text=~24.48%", timeout=20000)
        page.click('.nav button[lang="hi"]')
        page.wait_for_selector('html[lang="hi"]')
        check("F full Hindi interface", "लोन जाँचें" in page.inner_text(".hero") and "प्रोसेसिंग फ़ीस" in page.inner_text(".reason")
              and "शिकायत" in page.inner_text(".checklist") and "कैसे काम करता है" in page.inner_text(".how"))
        check("F Hindi explanation shown", "सरांश" in page.content() or "सारांश" in page.content())
        with page.expect_download() as dl2:
            page.click("text=PDF रिपोर्ट डाउनलोड करें")
        hip = TMP / "hi_report.pdf"
        dl2.value.save_as(str(hip))
        check("F Hindi PDF downloads", hip.exists() and hip.stat().st_size > 2000)

        page.click('.nav button[lang="en"]')
        page.wait_for_selector('html[lang="en"]')
        check("F language preserves loaded values", page.locator("#net_disbursed_amount").input_value() == "47000")
        # G: AI controls honest when Ollama absent
        check("G AI switch hidden when no local AI exists", page.locator("text=Use local AI-assisted").count() == 0)
        check("G language has one control (navbar)", page.locator('button[aria-pressed]:has-text("हिंदी")').count() == 1)
        check("G AI absence stated plainly", "Local AI helper: off" in page.content())

        ctx.set_offline(False)
        page.wait_for_timeout(1000)
        check("No requests during analysis or on reconnect", not requests, str(requests))
        ctx.remove_listener("request", record)
        # H: pre-finale hardening (2026-11-29)
        page.goto(BASE, wait_until="networkidle")
        page.wait_for_function("() => document.querySelectorAll('select option').length > 1", timeout=20000)
        requests.clear()
        ctx.on("request", record)
        ctx.set_offline(True)
        check("H dropdown starts on placeholder (picking Offer A is a real change)",
              page.eval_on_selector("select", "s => s.value") == "")
        page.select_option("select", "offer_A_fee_heavy.pdf")
        page.wait_for_selector("text=~24.48%", timeout=20000)
        emi = page.locator('td:has-text("EMI Rs") + td input')
        emi.click(); emi.press("Control+a"); emi.press_sequentially("2,600.50")
        check("H decimals survive keyboard typing", emi.input_value() == "2,600.50", emi.input_value())
        page.click("text=Recalculate with my corrections")
        page.wait_for_selector("text=/28\\.86/", timeout=20000)
        check("H APR recomputed from typed decimal EMI", "28.86" in page.content())
        bad = TMP / "not_a_pdf.pdf"
        bad.write_bytes(b"hello, I am not a PDF")
        page.set_input_files('input[type="file"]', str(bad))
        page.wait_for_selector("text=extension spoof rejected", timeout=20000)
        check("H upload error is readable (no raw JSON)", '{"detail"' not in page.inner_text("body"))
        page.select_option("select", "offer_C_missing_grievance.pdf")
        page.wait_for_selector("text=is withheld", timeout=20000)
        check("H unexplained Rs 1,500 deduction flagged on Offer C", "1,500 is withheld" in page.content())

        # I: irregular / dated schedule (2026-12-12)
        # rendered text: the caption is styled uppercase, so compare case-insensitively
        hero = lambda: page.inner_text(".apr-hero").lower() if page.locator(".apr-hero").count() else ""
        page.select_option("select", "offer_F_irregular_schedule.pdf")
        page.wait_for_selector("text=/18\\.503%/", timeout=20000)
        check("I Offer F step-up schedule -> 18.503% via dated schedule", "dated schedule (25 payments)" in hero())
        amt2 = page.get_by_label("Row 2 amount")
        amt2.click(); amt2.press("Control+a"); amt2.press_sequentially("9,000")
        page.click("text=Recalculate with my corrections")
        page.wait_for_selector("text=/30\\.176%/", timeout=20000)
        check("I editing one schedule row recomputes APR (30.176%)", "30.176" in hero() and "stale" not in hero())
        with page.expect_download() as dl3:
            page.click("text=Download PDF report")
        sp = TMP / "schedule_report.pdf"
        dl3.value.save_as(str(sp))
        stxt = subprocess.run([sys.executable, "-c",
            "import pymupdf,sys; print('\\n'.join(p.get_text() for p in pymupdf.open(sys.argv[1])))",
            str(sp)], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout
        check("I PDF has schedule table + edited APR", "Repayment schedule used for APR" in stxt and "30.176" in stxt and "9,000.00" in stxt)
        page.click("text=Clear schedule (use EMI × count)")
        page.click("text=Recalculate with my corrections")
        page.wait_for_selector(".notice.err[role=alert]", timeout=20000)  # raw REFUSED text sits in "Technical details"
        check("I clearing the schedule falls back to the old safe refusal", "REFUSED" in page.content() and not hero())

        # J: OCR - scanned PDF and phone photo
        page.select_option("select", "offer_G_scanned_copy_of_A.pdf")
        page.wait_for_selector(".apr-hero >> text=/24\\.48%/", timeout=60000)  # the hero illustration also says 24.48%
        body = page.inner_text("body")
        check("J scanned PDF -> same 24.48% as the text PDF", "24.48%" in hero())
        check("J OCR shown in pipeline + fields flagged", "scanned-ocr" in body and "read by OCR" in body
              and page.locator(".pill", has_text="OCR").count() >= 3)
        page.select_option("select", "offer_H_phone_photo_of_B.jpg")
        page.wait_for_selector("text=image-ocr", timeout=60000)
        page.wait_for_selector("text=/~18(\\.0)?%/", timeout=60000)
        check("J phone photo -> 18% with values matching Offer B",
              "18%" in hero() and page.get_by_label("Sanctioned Rs").input_value() == "50000")

        page.click(".compare-link")
        page.wait_for_selector("#compare .apr-hero.alt")
        check("Offline A/B comparison", "24.48%" in page.inner_text("#compare") and "18%" in page.inner_text("#compare"))
        page.select_option("select", "offer_C_missing_grievance.pdf")
        page.wait_for_selector("#compare", state="detached", timeout=60000)
        page.wait_for_selector("#results .apr-hero:has-text('19.26%')", timeout=60000)
        res = lambda: page.inner_text("#results .apr-hero")
        check("Q opening a new document clears the A/B comparison", page.locator("#compare").count() == 0 and "19.26%" in res())
        page.click(".compare-link")
        page.wait_for_selector("#compare .apr-hero.alt")
        check("Q comparison keeps the loaded result", "19.26%" in res())
        page.click("#compare .close-compare")
        check("Q close button removes the comparison", page.locator("#compare").count() == 0 and "19.26%" in res())
        check("R focus returns to the Compare button after closing", page.evaluate("document.activeElement.id") == "compare-btn")
        # R: one action at a time, and the previous result is visibly out of date while a new one is read
        page.select_option("select", "offer_G_scanned_copy_of_A.pdf")
        page.wait_for_selector("#results.is-reading", timeout=5000)
        check("R compare buttons wait while a document is read",
              page.locator("#compare-btn").is_disabled() and page.locator(".compare-link").is_disabled())
        check("R previous result dimmed and labelled while reading",
              "offer_G_scanned_copy_of_A.pdf" in page.inner_text(".reading-note") and "previous document" in page.inner_text(".reading-note")
              and page.get_attribute("#results", "aria-busy") == "true")
        page.wait_for_selector("#results:not(.is-reading)", timeout=120000)
        check("R new result replaces the dim state", "24.48%" in res() and page.locator(".reading-note").count() == 0)
        page.click("#compare-btn")
        check("R document controls wait while comparing",
              page.locator("select").first.is_disabled() and page.locator("input[type=file]").is_disabled())
        page.wait_for_selector("#compare .apr-hero.alt", timeout=60000)
        page.click("#compare .close-compare")
        page.get_by_label("Sanctioned Rs").fill("50000.00")  # same amount, retyped: marks the result stale but stays valid
        check("R stale report explains itself", "Recalculate first" in page.inner_text("#report-hint")
              and page.locator(".stale-note").is_visible() and page.locator("button:has-text('Download PDF report')").is_disabled())
        page.click("#report-hint .linklike")
        page.wait_for_selector("#report-hint", state="detached", timeout=20000)
        check("R hint's Recalculate enables the report", page.locator("button:has-text('Download PDF report')").is_enabled()
              and page.locator(".stale-note").count() == 0)
        page.select_option("select", "offer_E_incomplete_schedule.pdf")
        page.wait_for_selector(".notice.err[role=alert]", timeout=60000)
        check("R refused APR says why the report is unavailable", "could not be calculated" in page.inner_text("#report-hint"))
        check("R correction link looks like a link",
              page.eval_on_selector("#report-hint a", "a => getComputedStyle(a).textDecorationLine") == "underline")
        page.click('.nav button[lang="hi"]')
        page.wait_for_selector('html[lang="hi"]')
        stxt = page.inner_text("#summary")
        check("R Hindi summary and letter have no English leftovers",
              "Tenure" not in stxt and "लोन की अवधि" in stxt and "[प्रस्ताव संख्या]" in stxt and "प्रस्ताव — " not in stxt)
        page.click('.nav button[lang="en"]')
        page.wait_for_selector('html[lang="en"]')
        # S: RBI's official KFS format (Annex A/B/C) with RBI's own APR illustration
        page.select_option("select", "offer_I_RBI_format.pdf")
        page.wait_for_selector("text=offer_I_RBI_format.pdf", timeout=60000)
        page.wait_for_selector("#results:not(.is-reading) .apr-hero", timeout=60000)
        apr_i = page.inner_text("#results .apr-hero")
        check("S official RBI format -> APR ~17.1% (RBI: 17.07%)", "17.099%" in apr_i, apr_i[:80])
        check("S EPI table, row references and fees read",
              page.get_by_label("EMI Rs").input_value() == "970" and page.get_by_label("EMIs", exact=True).input_value() == "24"
              and page.get_by_label("Net received Rs").input_value() == "19600"
              and page.locator(".notice.err[role=alert]").count() == 0)
        chk = page.inner_text("#disclosures")
        check("S contingent charges and APR sheet found", "Contingent charges" in chk and "2% per month" in chk
              and "APR computation sheet is included" in chk)
        # T: a KFS without a "net amount received" row gets a one-click, user-confirmed suggestion
        page.select_option("select", "offer_A_fee_heavy.pdf")
        page.wait_for_selector("text=offer_A_fee_heavy.pdf", timeout=60000)
        page.wait_for_selector("#results:not(.is-reading) .apr-hero", timeout=60000)
        page.get_by_label("Net received Rs", exact=True).fill("")
        page.click("text=Recalculate with my corrections")
        page.wait_for_selector(".net-hint button", timeout=20000)
        check("T missing net offers sanctioned minus fees", "₹47,000" in page.inner_text(".net-hint"))
        page.click(".net-hint button")
        check("T suggestion fills the field but waits for recalculation",
              page.get_by_label("Net received Rs", exact=True).input_value() == "47000" and page.locator("text=Unsaved changes").count() > 0)
        page.click("text=Recalculate with my corrections")
        page.wait_for_selector("#results .apr-hero:has-text('24.48%')", timeout=20000)
        check("T accepted suggestion gives the same 24.48%", page.locator(".net-hint").count() == 0)
        ctx.set_offline(False)
        page.wait_for_timeout(1000)
        check("No requests during OCR or on reconnect", not requests, str(requests))
        ctx.remove_listener("request", record)
        # K: mobile language persistence and the clean-result path
        page.set_viewport_size({"width": 375, "height": 812})
        page.click('.nav button[lang="hi"]')
        page.reload(wait_until="networkidle")
        page.wait_for_selector('html[lang="hi"]')
        page.wait_for_selector("#privacy .ready", timeout=60000)
        ctx.set_offline(True)
        page.click(".hero .secondary")
        page.wait_for_selector(".receipt .reason")
        check("K Hindi mobile result fits", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        check("K Hindi retained on reload", "₹3,000" in page.inner_text(".reason") and "फ़ीस" in page.inner_text(".reason"))
        page.click('.nav button[lang="en"]')
        for field, value in [("num_instalments", "24.0"), ("interest_rate", "18.0"),
                             ("disclosed_apr", "18.0"), ("other_charges_re", "0"), ("third_party_charges", "0")]:
            page.locator("#" + field).fill(value)
        page.click("button.next")
        page.wait_for_selector('a.next[href="#summary"]')
        page.click("a.next")
        check("K report is next after review", page.evaluate("document.activeElement.id === 'summary'"))
        check("K English mobile result fits", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

        # P: the browser itself enforces "documents never leave the device" (Content-Security-Policy)
        ctx.set_offline(False)
        csp = page.goto(BASE, wait_until="networkidle").headers.get("content-security-policy", "")
        connect = next((d.strip() for d in csp.split(";") if d.strip().startswith("connect-src")), "")
        check("P CSP limits connections to this site and this computer",
              connect.split()[1:] and all(s in ("'self'", "data:", "http://127.0.0.1:8000", "http://localhost:8000") for s in connect.split()[1:]), csp)
        blocked = page.evaluate("""async () => {
            const seen = new Promise(r => document.addEventListener('securitypolicyviolation', e => r(e.violatedDirective), { once: true }));
            let sent = true;
            try { await fetch('https://example.com/upload', { method: 'POST', body: 'test' }); } catch { sent = false; }
            return { sent, directive: await Promise.race([seen, new Promise(r => setTimeout(() => r(null), 3000))]) };
        }""")
        check("P browser blocks an upload to an outside server", not blocked["sent"] and (blocked["directive"] or "").startswith("connect-src"), str(blocked))
        browser.close()

    failed = [n for n, ok, _ in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} browser checks passed")
    if failed:
        print("FAILED:", failed)
        sys.exit(1)


if __name__ == "__main__":
    main()
