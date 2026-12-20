"use client";
import { useEffect, useRef, useState } from "react";
import ScheduleEditor, { type SchedField } from "./ScheduleEditor";
import Icon from "./Icon";
import Hero from "./Hero";
import { checkHi, fieldHi, hindi, letterHi, sampleTitle, summaryHi, type Check, type Translate } from "./language";
import { correction, warningHi } from "./guidance";
import { localTools, type Analysis, type Calc, type Fields, type FVal } from "./localTools";
import { makeReport } from "./report";

// Only the explicit, optional AI integration on a locally served installation
// can contact the companion service. The public site always uses the browser.
const companion = "http://127.0.0.1:8000";
function localInstallation() {
  return ["127.0.0.1", "localhost", "[::1]"].includes(window.location.hostname);
}

const EDITABLE: [string, string][] = [
  ["Sanctioned Rs", "sanctioned_amount"], ["Net received Rs", "net_disbursed_amount"],
  ["EMI Rs", "emi_amount"], ["EMIs", "num_instalments"], ["Disclosed APR %", "disclosed_apr"],
  ["Processing fee Rs", "processing_fee"], ["Other charges Rs", "other_charges_re"],
  ["Third-party Rs", "third_party_charges"], ["Rate %", "interest_rate"],
];

// Turn a failed fetch into a readable message (FastAPI sends {"detail": ...}).
async function apiError(r: Response): Promise<Error> {
  const ct = r.headers.get("content-type") || "";
  try {
    if (ct.includes("json")) {
      const j = await r.json();
      const d = j?.detail;
      const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x: any) => x?.msg || JSON.stringify(x)).join("; ") : JSON.stringify(j);
      return new Error(msg.slice(0, 300));
    }
    return new Error((await r.text()).slice(0, 300) || `HTTP ${r.status}`);
  } catch { return new Error(`HTTP ${r.status}`); }
}

// Strict amount parsing: "1,00,000" and "₹ 2,496.21" are fine; "12abc" is NOT silently read as 12.
function parseAmount(raw: string): number | null {
  const t = raw.replace(/[,₹\s]/g, "").replace(/^rs\.?/i, "");
  if (t === "" || !/^-?(\d+\.?\d*|\.\d+)$/.test(t)) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
}

async function assistedAnalysis(file: Blob, name: string, digital: boolean): Promise<Analysis> {
  if (!localInstallation()) throw new Error("AI assistance requires a local installation.");
  const body = new FormData();
  body.append("file", file, name);
  const response = await fetch(`${companion}/analyze?is_digital_loan=${digital}&use_ai=true`, {
    method: "POST", body, redirect: "error",
  });
  if (!response.ok) throw await apiError(response);
  return response.json();
}

export default function Page() {
  const [samples, setSamples] = useState<string[]>([]);
  const [sel, setSel] = useState("");
  const [fileName, setFileName] = useState<string | null>(null);
  const [fields, setFields] = useState<Fields | null>(null);
  const [calc, setCalc] = useState<Calc | null>(null);
  const [calcErr, setCalcErr] = useState<string | null>(null);
  const [calcWarn, setCalcWarn] = useState<string | null>(null);
  const [checks, setChecks] = useState<Check[]>([]);
  const [expEn, setExpEn] = useState(""); const [expHi, setExpHi] = useState("");
  const [letter, setLetter] = useState("");
  const [lang, setLang] = useState<"en" | "hi">("en");
  const t: Translate = (en, hi) => lang === "hi" ? hi : en;
  const [failure, setFailure] = useState("");
  const [reveal, setReveal] = useState(0);
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      try { if (localStorage.getItem("kfs-lang") === "hi") setLang("hi"); } catch { /* Storage is optional. */ }
    });
    return () => cancelAnimationFrame(frame);
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = lang === "hi" ? "KFSGuard · लोन लेने से पहले उसकी लागत जानें" : "KFSGuard - Know Your Loan Before You Take It";
  }, [lang]);
  function chooseLanguage(next: "hi" | "en") {
    setLang(next);
    try { localStorage.setItem("kfs-lang", next); } catch { /* Session only. */ }
  }
  useEffect(() => {
    if (!reveal) return;
    const section = document.getElementById("results");
    section?.focus({ preventScroll: true });
    section?.scrollIntoView();
  }, [reveal]);
  const [digital, setDigital] = useState(true);
  const [loading, setLoading] = useState(false);
  const [stale, setStale] = useState(false);
  const [aiLabel, setAiLabel] = useState("");
  const [preparation, setPreparation] = useState<"loading" | "ready" | "failed">("loading");
  const [canAssist, setCanAssist] = useState(false);
  const [useAI, setUseAI] = useState(false);
  const [upfront, setUpfront] = useState("0");
  const [monthly, setMonthly] = useState("0");
  const [ackPartial, setAckPartial] = useState(false);
  const [pagesInfo, setPagesInfo] = useState<{ page: number; mode: string; ocr_conf?: number }[]>([]);
  const [ocrWarn, setOcrWarn] = useState<string | null>(null);
  const [compare, setCompare] = useState<{ a: Calc | null; b: Calc | null }>({ a: null, b: null });
  const [comparing, setComparing] = useState(false);

  const [dragging, setDragging] = useState(false);
  const [compareError, setCompareError] = useState("");
  // Name of the document being read right now; the previous results are dimmed until it finishes.
  const [reading, setReading] = useState("");
  const progressRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const root = document.documentElement;
    const onScroll = () => {
      const max = root.scrollHeight - root.clientHeight;
      progressRef.current?.style.setProperty("--p", String(max > 0 ? Math.min(1, root.scrollTop / max) : 0));
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)) {
      return () => window.removeEventListener("scroll", onScroll);
    }
    root.classList.add("reveal-ready");
    const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }),
      { threshold: 0, rootMargin: "0px 0px -6% 0px" });
    const scan = () => document.querySelectorAll("[data-reveal]:not(.in)").forEach(el => io.observe(el));
    scan();
    const mo = new MutationObserver(scan);
    mo.observe(document.body, { childList: true, subtree: true });
    return () => { window.removeEventListener("scroll", onScroll); io.disconnect(); mo.disconnect(); root.classList.remove("reveal-ready"); };
  }, []);

  useEffect(() => {
    let mounted = true;
    localTools().then(tools => {
      if (!mounted) return;
      setSamples(tools.names);
      setPreparation("ready");
    }).catch(() => { if (mounted) setPreparation("failed"); });
    if (localInstallation()) {
      fetch(companion + "/health", { redirect: "error" }).then(r => r.json()).then(status => {
        if (mounted) setCanAssist(Boolean(status.ollama?.available && status.ollama?.models?.length));
      }).catch(() => { /* The local companion is optional. */ });
    }
    return () => { mounted = false; };
  }, []);

  function closeComparison(returnFocus = false) {
    setCompare({ a: null, b: null }); setCompareError("");
    // The close button disappears with the card, so hand keyboard focus to the button that reopens it.
    if (returnFocus) requestAnimationFrame(() => document.getElementById("compare-btn")?.focus());
  }

  async function analyzeBlob(blob: Blob, name: string) {
    setLoading(true); setReading(name);
    setFailure("");
    // A new document replaces the A-vs-B comparison so the page shows only what was just opened.
    closeComparison();
    try {
      const j = useAI ? await assistedAnalysis(blob, name, digital) : await (await localTools()).analyze(blob, name, digital);
      // A new document starts clean: cashflow inputs and partial-risk consent belonged to the previous one.
      setUpfront("0"); setMonthly("0"); setAckPartial(false);
      setFields(j.fields); setCalc(j.calculation); setCalcErr(j.calculation_error || null);
      setCalcWarn(j.calculation_warning || null);
      setChecks(j.disclosures); setExpEn(j.explanation_en); setExpHi(j.explanation_hi); setLetter(j.clarification_letter);
      setAiLabel(j.ai_label || "On-device extraction"); setPagesInfo(j.pages || []); setOcrWarn(j.ocr_warning || null);
      setFileName(name); setStale(false);
    } catch (e: any) {
      const msg = String(e && e.message || e);
      setFailure(`Could not analyse ${name}: ${msg.slice(0, 250)}`);
    }
    setLoading(false); setReading("");
    setReveal(n => n + 1);
  }

  async function loadSample(name: string) {
    if (!name) return;
    setSel(name); setLoading(true); setReading(name); setFailure("");
    try {
      const tools = await localTools();
      await analyzeBlob(tools.sample(name), name);
    } catch (e: any) { setLoading(false); setReading(""); setSel(""); setFailure(String(e && e.message || e).slice(0, 300)); setReveal(n => n + 1); }
  }

  async function uploadFile(f: File) { setSel(""); analyzeBlob(f, f.name); }

  async function currentResult() {
    const separate = parseAmount(upfront);
    const recurring = parseAmount(monthly);
    if (separate === null || recurring === null)
      throw new Error(t("Enter both extra charges as numbers. Use 0 for none.", "दोनों अतिरिक्त शुल्क संख्याओं में भरें। शुल्क न हो तो 0 भरें।"));
    const tools = await localTools();
    return tools.evaluate({
      fields: { ...fields, _pages: pagesInfo }, is_digital_loan: digital,
      upfront_separate: separate, monthly_extra: recurring, acknowledge_partial: ackPartial,
    });
  }

  async function recalc() {
    if (!fields) return;
    setLoading(true); setFailure("");
    try {
      const j = await currentResult();
      if (j.calculation_error && !j.calculation) {
        // Failed recalculation must NOT leave the old APR on screen as current
        setCalc(null); setChecks(j.disclosures || []); setCalcErr(j.calculation_error);
        setCalcWarn(j.calculation_warning || null);
        setExpEn(j.explanation_en || ""); setExpHi(j.explanation_hi || "");
      } else {
        setCalc(j.calculation); setCalcErr(j.calculation_error || null); setCalcWarn(j.calculation_warning || null);
        setChecks(j.disclosures); setExpEn(j.explanation_en); setExpHi(j.explanation_hi);
      }
      setStale(false);
    } catch (e: any) { setFailure(String(e && e.message || e).slice(0, 300)); }
    setLoading(false);
    setReveal(n => n + 1);
  }

  function markStale() { setStale(true); }

  function confirmAI(k: string) {
    if (!fields?.[k]) return;
    setFields(prev => prev ? { ...prev, [k]: { ...prev[k], status: "found", confirmed: true, unconfirmed: false, needs_review: false, confidence: "user-confirmed", edited: true } } : prev);
    markStale();
  }

  function rejectAI(k: string) {
    if (!fields?.[k]) return;
    setFields(prev => prev ? { ...prev, [k]: { ...prev[k], value: null, raw: null, evidence: null, status: "missing", confidence: "none", needs_review: true, confirmed: false, unconfirmed: false, edited: true } } : prev);
    markStale();
  }

  function setTiming(k: string, timing: string) {
    if (!fields?.[k]) return;
    setFields(prev => prev ? { ...prev, [k]: { ...prev[k], timing, edited: true } } : prev);
    markStale();
  }

  function edit(k: string, raw: string) {
    const numKeys = ["sanctioned_amount","net_disbursed_amount","emi_amount","num_instalments","disclosed_apr","processing_fee","other_charges_re","third_party_charges","interest_rate"];
    let v: any = raw;
    if (raw.trim() === "") v = null;
    else if (numKeys.includes(k)) v = parseAmount(raw);
    setFields(prev => {
      if (!prev?.[k]) return prev;
      return { ...prev, [k]: { ...prev[k], value: v, raw, edited: true, needs_review: false, confidence: "user-edited", status: v === null ? "missing" : "found" } };
    });
    markStale();
  }

  async function compareAB() {
    const out: any = {};
    setComparing(true); setCompareError(""); setCompare({ a: null, b: null });
    for (const [key, name] of [["a", "offer_A_fee_heavy.pdf"], ["b", "offer_B_zero_fee.pdf"]] as const) {
      try {
        const tools = await localTools();
        const j = await tools.analyze(tools.sample(name), name, true);
        if (!j.calculation) throw new Error(`${name}: APR refused (${(j.calculation_error || "").slice(0, 120)})`);
        out[key] = j.calculation;
      } catch (e: any) { out[key] = null; setCompareError(`Compare failed: ${String(e && e.message || e).slice(0, 200)}`); }
    }
    setCompare(out); setComparing(false);
  }

  async function showComparison() {
    await compareAB();
    requestAnimationFrame(() => document.getElementById("compare")?.scrollIntoView());
  }

  async function downloadReport() {
    if (!fields) return;
    setLoading(true); setFailure("");
    try {
      const tools = await localTools();
      const result = await currentResult();
      const source = sel && sel === fileName ? t("Synthetic sample", "काल्पनिक नमूना") + " · " + sel : fileName || "KFS";
      const blob = await makeReport({ ...result, ai_label: aiLabel }, lang, source, tools.font);
      if (blob.size < 1000) throw new Error("Report PDF suspiciously small.");
      const a = document.createElement("a");
      const url = URL.createObjectURL(blob);
      a.href = url; a.download = `KFSGuard-report-${lang}.pdf`; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (e: any) {
      setFailure(`Report failed: ${String(e && e.message || e).slice(0, 300)}`);
      setReveal(n => n + 1);
    }
    setLoading(false);
  }

  const v = (k: string) => fields?.[k]?.value ?? "—";

  const flagged = EDITABLE.filter(([, key]) => {
    const field = fields?.[key];
    return !field?.edited && (field?.needs_review || field?.source === "ocr");
  });
  const aiPending = Object.values(fields || {}).some(f => f?.status === "found-ai" && !f.confirmed);
  const fix = fields && calcErr ? correction(calcErr, fields, t) : null;
  // Many official KFS forms have no "net amount received" row. RBI defines it as the sanctioned amount
  // minus the fees (Annex B row 7), so offer that figure for the user to accept; never assume it silently.
  const netHint = (() => {
    if (!fields || fix?.id !== "net_disbursed_amount" || fields.net_disbursed_amount?.value != null) return null;
    const sanctioned = Number(fields.sanctioned_amount?.value);
    if (!(sanctioned > 0)) return null;
    const keys = (["processing_fee", "other_charges_re", "third_party_charges"] as const)
      .filter(k => Number(fields[k]?.value) > 0);
    if (keys.some(k => !["unknown", "deducted_upfront"].includes(String(fields[k]?.timing || "unknown")))) return null;
    const fees = Math.round(keys.reduce((sum, k) => sum + Number(fields[k]?.value), 0) * 100) / 100;
    const net = Math.round((sanctioned - fees) * 100) / 100;
    return net > 0 ? { net, fees, keys } : null;
  })();
  function useSuggestedNet() {
    if (!netHint) return;
    setFields(prev => {
      if (!prev) return prev;
      const next: typeof prev = { ...prev, net_disbursed_amount: { ...prev.net_disbursed_amount, value: netHint.net, raw: String(netHint.net),
        edited: true, needs_review: false, confidence: "user-confirmed", status: "found",
        evidence: "Accepted by user: sanctioned amount minus listed fees" } };
      for (const k of netHint.keys) next[k] = { ...next[k], timing: "deducted_upfront", edited: true };
      return next;
    });
    markStale();
  }
  const target = fix?.id || (aiPending ? "ai" : flagged[0]?.[1]) || "summary";
  const nextLabel = fix ? t("Go to correction", "सुधार करें") :
    aiPending ? t("Review AI suggestions", "AI के सुझाव जाँचें") :
    flagged.length ? t(`Review flagged figures (${flagged.length})`, `चिह्नित आँकड़े जाँचें (${flagged.length})`) :
    t("See explanation & report", "सारांश और रिपोर्ट देखें");

  const fee = fields?.processing_fee;
  const net = fields?.net_disbursed_amount?.value;
  const sanctioned = fields?.sanctioned_amount?.value;
  const rate = fields?.interest_rate?.value;
  // ₹46,000.50 not ₹46,000.5: paise shown as two digits whenever present.
  const money = (n: number) => "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2 });
  const FEE_LABEL: Record<string, string> = { processing_fee: "Processing fee", other_charges_re: "Other charges", third_party_charges: "Third-party charges" };
  const TIMING_LABEL: Record<string, string> = { deducted_upfront: "Deducted upfront", paid_separately: "Paid separately at signing",
    recurring: "With each EMI", later_oneoff: "Charged later (one-off)", unknown: "Not sure yet" };
  const feeKeys = (["processing_fee", "other_charges_re", "third_party_charges"] as const).filter(k => fields?.[k]?.value);
  const deducted = fee?.timing === "deducted_upfront" && fee.value > 0 && net > 0 &&
    Math.abs(sanctioned - net - fee.value) < 0.01;
  const apr = calc?.nominal_apr_pct;
  const dated = calc?.method === "dated_schedule";
  const detail = (message: string) => lang === "hi" &&
    <details className="diagnostic"><summary>मूल तकनीकी विवरण</summary><p lang="en">{message}</p></details>;

  return (<>
    <a className="skip" href="#workbench">{t("Skip to the loan workbench", "लोन की जाँच पर जाएँ")}</a>
    <div className="progress" ref={progressRef} aria-hidden="true" />
    <nav className="nav" aria-label={t("Main", "मुख्य नेविगेशन")}>
      <div className="container nav-inner">
        <a className="brand" href="#top"><span className="brand-mark">K₹</span>KFSGuard</a>
        <div className="nav-links"><a href="#workbench">{t("Check a loan", "लोन जाँचें")}</a><a href="#results">{t("Results", "परिणाम")}</a><a href="#how">{t("How it works", "कैसे काम करता है")}</a></div>
        <div className="nav-tools">
          <a className="local" href="#privacy"><Icon name="lock" /> {t("Runs locally", "इसी डिवाइस पर")}</a>
          <div className="lang" role="group" aria-label={t("Website language", "वेबसाइट की भाषा")}>
            <button aria-pressed={lang === "en"} lang="en" aria-label="English" onClick={() => chooseLanguage("en")}>EN</button>
            <button aria-pressed={lang === "hi"} lang="hi" onClick={() => chooseLanguage("hi")}>हिंदी</button>
          </div>
        </div>
      </div>
    </nav>
    <main id="top">
    <Hero t={t} loading={loading} onSample={() => loadSample("offer_A_fee_heavy.pdf")} onCompare={showComparison} comparing={comparing} busy={loading} />
    <section className="container workbench" id="workbench" aria-labelledby="workbench-title">
      <div className="section-head" data-reveal>
        <h2 id="workbench-title">{t("Loan workbench", "लोन की जाँच")}</h2>
        <p>{t("Choose a statement or try a sample to check the APR and disclosures.", "APR और दी गई जानकारी जाँचने के लिए दस्तावेज़ चुनें या नमूना चुनें।")}</p>
      </div>
      <div className="card setup" data-reveal>
        <div className="source">
          <h3><Icon name="file"/> {t("Loan document", "लोन का दस्तावेज़")}</h3>
          <label className={`drop${dragging ? " dragging" : ""}`}
            onDragOver={e => { e.preventDefault(); if (!loading && !comparing) setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={e => { e.preventDefault(); setDragging(false); const f = e.dataTransfer.files?.[0]; if (f && !loading && !comparing) uploadFile(f); }}>
            <input type="file" aria-label={t("Upload KFS document", "KFS दस्तावेज़ अपलोड करें")} accept=".pdf,.jpg,.jpeg,.png" disabled={loading || comparing} onChange={e => { const f = e.target.files?.[0]; if (f) uploadFile(f); e.target.value = ""; }} />
            <span className="folder" aria-hidden="true"><i/><i/><Icon name="up"/></span>
            <strong>{dragging ? t("Drop to analyse", "जाँचने के लिए छोड़ें") : reading || fileName || t("Drop your KFS here", "अपना KFS यहाँ छोड़ें")}</strong>
            <span className="small">{reading ? t("Reading on this device…", "इसी डिवाइस पर पढ़ा जा रहा है…") : fileName ? (sel === fileName ? t("Synthetic sample", "काल्पनिक नमूना") : t("Selected document", "चुना हुआ दस्तावेज़")) + t(" · Drop another file to replace", " · बदलने के लिए दूसरी फ़ाइल छोड़ें") : t("PDF, JPG or PNG · Up to 10 MB", "PDF, JPG या PNG · अधिकतम 10 MB")}</span>
            <span className="browse">{fileName ? t("Change document", "दस्तावेज़ बदलें") : t("Browse files", "फ़ाइल चुनें")}</span>
          </label>
          <div className="sample-row">
            <div className="select-box">
              <Icon name="archive" />
              <select aria-label={t("Synthetic KFS sample", "काल्पनिक KFS नमूना")} value={sel} onChange={e => loadSample(e.target.value)} disabled={loading || comparing}>
                <option value="">{t("Try a sample KFS", "KFS का नमूना चुनें")}</option>
                {samples.map(s => <option key={s} value={s}>{sampleTitle(s, t)}</option>)}
              </select>
              <Icon name="chevron" />
            </div>
            <button id="compare-btn" className="btn secondary" onClick={showComparison} disabled={comparing || loading}><Icon name="compare"/>{comparing ? t("Comparing…", "तुलना जारी है…") : t("Compare A vs B", "A और B की तुलना करें")}</button>
          </div>
        </div>
        <div className="options">
          <h3><Icon name="settings"/> {t("Analysis settings", "जाँच के विकल्प")}</h3>
          <label className="setting">
            <span>{t("Digital loan rules", "डिजिटल लोन के नियम")}<small>{t("Include checks for digital lenders.", "डिजिटल ऋणदाताओं के नियम भी जाँचें।")}</small></span>
            <input type="checkbox" disabled={loading} checked={digital} onChange={e => { setDigital(e.target.checked); if (fields) markStale(); }} />
          </label>
          {/* Shown only when a local install detects the Ollama companion on this computer;
              on the public site it could never be enabled, so it is not shown at all. */}
          {canAssist && (<label className="setting">
            <span>{t("Use local AI-assisted extraction", "जानकारी निकालने में स्थानीय AI की मदद लें")}<small>{t("Optional on local installations. Sends the document to the companion on this computer for Ollama suggestions.", "स्थानीय इंस्टॉलेशन में यह विकल्प दस्तावेज़ इसी कंप्यूटर पर Ollama के सुझावों के लिए भेजता है।")}</small></span>
            <input type="checkbox" disabled={loading} checked={useAI} onChange={e => setUseAI(e.target.checked)} />
          </label>)}
          {/* Language is switched from the EN / हिंदी control in the navbar (site, summary and PDF). */}
          <div id="privacy" className="privacy" tabIndex={-1}>
            <div role="status" className="readiness">
              {preparation === "ready" ? <span className="ready">{t("Ready offline in this tab", "इस टैब में ऑफ़लाइन इस्तेमाल के लिए तैयार")}</span>
                : preparation === "loading" ? <span>{t("Loading offline tools…", "ऑफ़लाइन टूल लोड हो रहे हैं…")}</span>
                : <button className="btn" onClick={() => window.location.reload()}>{t("Loading failed. Reconnect and retry", "लोड नहीं हुआ। इंटरनेट जोड़कर फिर कोशिश करें")}</button>}
            </div>
            <p className="small">{t("Your statement and loan figures stay on this device.", "आपका दस्तावेज़ और लोन के आँकड़े इसी डिवाइस पर रहते हैं।")}</p>
            <details className="systems">
              <summary><Icon name="lock"/> {t("Verify local processing", "स्थानीय जाँच की पुष्टि करें")} <Icon name="chevron"/></summary>
              <p>{t("Once ready, keep this tab open, disconnect Wi-Fi or mobile data, then choose a new document. Check the APR, edit a figure and download your report. Reloading requires a connection.", "तैयार होने पर यह टैब खुला रखें। इंटरनेट बंद करके नया दस्तावेज़ चुनें। APR जाँचें, कोई आँकड़ा बदलें और रिपोर्ट डाउनलोड करें। पेज दोबारा खोलने के लिए इंटरनेट चाहिए।")}</p>
              <p>{t("This tab loads the reader, English and Hindi OCR, calculation rules and report font in advance. KFSGuard saves only your language preference.", "यह टैब पहले ही दस्तावेज़ रीडर, अंग्रेज़ी और हिंदी OCR, गणना के नियम और रिपोर्ट का फ़ॉन्ट लोड करता है। KFSGuard सिर्फ़ आपकी भाषा की पसंद सहेजता है।")}</p>
              <p>{canAssist ? t("Local AI helper (Ollama): available", "स्थानीय AI सहायक (Ollama): उपलब्ध")
                : t("Local AI helper: off. Not needed: every calculation follows fixed rules.", "स्थानीय AI सहायक: बंद। इसकी ज़रूरत नहीं: हर गणना तय नियमों से होती है।")}</p>
            </details>
          </div>
        </div>
      </div>
      {loading && !reading && <p className="notice busy" role="status">{t("Processing locally…", "इसी डिवाइस पर जाँच जारी है…")}</p>}
      {compareError && <p id="compare" className="notice err" role="alert">{t(compareError, "ऑफ़र की तुलना नहीं हो सकी। ऑफ़लाइन टूल लोड होने पर फिर कोशिश करें।")}</p>}
      {compare.a && compare.b && (<section className="card comparison" id="compare">
        <button type="button" className="close-compare" onClick={() => closeComparison(true)} aria-label={t("Close comparison", "तुलना बंद करें")} title={t("Close comparison", "तुलना बंद करें")}>×</button>
        <h3>{t("Offer A vs Offer B", "ऑफ़र A और B की तुलना")}</h3>
        <p>{t("Both samples have the same ₹50,000 loan and 24 EMIs of ₹2,496.21.", "दोनों नमूनों में ₹50,000 का लोन है और ₹2,496.21 की 24 किस्तें हैं।")}</p>
        <div className="grid2">
          <div className="apr-hero"><b>{t("Offer A · ₹3,000 fee", "ऑफ़र A · ₹3,000 फ़ीस")}</b><div className="big">~{compare.a.nominal_apr_pct}%</div><div>{t("₹47,000 received · Effective rate", "₹47,000 मिले · प्रभावी दर")} {compare.a.effective_apr_pct}%</div></div>
          <div className="apr-hero alt"><b>{t("Offer B · No fee", "ऑफ़र B · कोई फ़ीस नहीं")}</b><div className="big">~{compare.b.nominal_apr_pct}%</div><div>{t("₹50,000 received · Effective rate", "₹50,000 मिले · प्रभावी दर")} {compare.b.effective_apr_pct}%</div></div>
        </div>
        <p>{t("Offer A costs about 6.5 percentage points more in APR. Both use the RBI Annex B method (monthly IRR × 12). Effective rates are for reference.", "ऑफ़र A का APR लगभग 6.5 प्रतिशत अंक अधिक है। दोनों की गणना RBI के अनुलग्नक B (मासिक IRR × 12) से हुई है। प्रभावी दर सिर्फ़ जानकारी के लिए है।")}</p>
      </section>)}

      <section id="results" tabIndex={-1} aria-label={t("Results", "परिणाम")} aria-busy={Boolean(reading)} className={reading && fields ? "is-reading" : undefined}>
      {reading && <p className="notice busy reading-note" role="status">{t(`Reading ${reading} on this device…`, `${reading} इसी डिवाइस पर पढ़ा जा रहा है…`)}
        {fields && <span>{t(" The figures below are from the previous document.", " नीचे के आँकड़े पिछले दस्तावेज़ के हैं।")}</span>}</p>}
      {failure && <div className="notice err" role="alert">
        {t(failure, /Report failed/.test(failure) ? "रिपोर्ट नहीं बनी। आँकड़े जाँचकर फिर कोशिश करें।" :
          /over 10 MB/.test(failure) ? "10 MB तक की फ़ाइल चुनें।" :
          "जाँच पूरी नहीं हुई। फ़ाइल और ऑफ़लाइन टूल की स्थिति जाँचें।")}
        {fields && <p>{t("The previous results are still shown below.", "नीचे पिछले परिणाम दिख रहे हैं।")}</p>}
        {detail(failure)}
      </div>}
      {!fields ? <div className="awaiting"><Icon name="scan" /><div><b>{t("Results", "परिणाम")}</b><p>{t("Your APR, editable figures, disclosure checklist and explanation will appear here.", "आपका APR, संपादन योग्य आँकड़े, जाँच सूची और सारांश यहाँ दिखेंगे।")}</p></div></div> : <>
      <div className="result-head"><h2>{t("Results", "परिणाम")}</h2>
        <div className="small">{fileName} · {t(aiLabel || "Extraction", aiLabel.startsWith("AI-assisted") ? "AI की सहायता से पढ़ा गया, पुष्टि करें" : "बिना AI के पढ़ा गया")}
          {pagesInfo.length > 0 && <> · {t("Pages", "पृष्ठ")} {pagesInfo.map(p => `${p.page}: ${t(p.mode, hindi(p.mode))}${p.ocr_conf != null ? ` (OCR ${p.ocr_conf}%)` : ""}`).join(", ")}</>}
        </div>
      </div>
      {stale && <div className="notice warn" role="status"><b>{t("Unsaved changes.", "बदलाव बाकी हैं।")}</b> {t("Recalculate to refresh the APR, disclosures and explanation.", "APR, जाँच सूची और सारांश के लिए फिर गणना करें।")}</div>}
      {!stale && calcErr && fix && <div className="notice err" role="alert">
        <b>{t("APR couldn’t be calculated", "APR की गणना नहीं हो सकी")}</b>
        <p>{fix.text}</p>
        {netHint && <div className="net-hint">
          <p>{netHint.fees > 0
            ? t(`This KFS has no “net amount received” row. If the ${money(netHint.fees)} of fees are deducted from the loan, you receive ${money(netHint.net)}.`,
                `इस KFS में “मिली राशि” की पंक्ति नहीं है। अगर ${money(netHint.fees)} की फ़ीस लोन से काटी जाती है, तो आपको ${money(netHint.net)} मिलेंगे।`)
            : t(`This KFS has no “net amount received” row and lists no fees. If nothing is deducted, you receive the full ${money(netHint.net)}.`,
                `इस KFS में “मिली राशि” की पंक्ति नहीं है और कोई फ़ीस नहीं लिखी है। अगर कुछ नहीं कटता, तो आपको पूरे ${money(netHint.net)} मिलेंगे।`)}</p>
          <button type="button" className="btn" onClick={useSuggestedNet} disabled={loading}>{t(`Use ${money(netHint.net)} as the amount received`, `${money(netHint.net)} को मिली राशि मानें`)}</button>
          <p className="small">{t("Only if this matches your loan. If fees are paid separately, type the amount you actually receive instead.", "सिर्फ़ तभी चुनें जब यह आपके लोन से मेल खाए। फ़ीस अलग से देनी हो, तो असल में मिलने वाली राशि खुद भरें।")}</p>
        </div>}
        <details className="diagnostic"><summary>{t("Technical details", "मूल तकनीकी विवरण")}</summary><p className="small" lang="en">{calcErr}</p></details>
      </div>}
      {[calcWarn, ocrWarn].map((warning, i) => warning && <div key={i} className="notice warn">{t(warning, warningHi(warning))}{detail(warning)}</div>)}
      <div className={calc ? "apr-hero receipt" : "next-only"} key={reveal} data-reveal>
        {calc && <>
          <div className="apr-value"><b>{t("Independent APR", "स्वतंत्र गणना से APR")}{stale && t(" (STALE)", " (पुराना)")}</b>
            <div className="big">~{apr}%</div>
          </div>
          {!stale && <div className="reason">
            {deducted ? <>
              <b>{t(`${money(fee.value)} upfront processing fee`, `शुरू में ${money(fee.value)} प्रोसेसिंग फ़ीस कटी`)}</b>
              <p>{t(`You receive ${money(net)} of the ${money(sanctioned)} loan. `, `${money(sanctioned)} के लोन में आपको ${money(net)} मिलते हैं। `)}
                {t(dated ? "Your scheduled payments still apply. " : `You still pay ${v("num_instalments")} EMIs of ${money(fields.emi_amount.value)}. `,
                  dated ? "भुगतान तालिका के अनुसार ही देने हैं। " : `फिर भी आपको ${money(fields.emi_amount.value)} की ${v("num_instalments")} किस्तें देनी हैं। `)}
                {rate != null && calc.nominal_apr_pct > rate && !dated && !parseAmount(monthly) && !parseAmount(upfront) && !fields.interest_rate?.edited && !fields.emi_amount?.edited && !fields.num_instalments?.edited && !fields.sanctioned_amount?.edited
                  ? t(`Paying those instalments on a smaller amount is why the ${rate}% offer works out to ${apr}% APR.`, `इस कटौती की वजह से ${rate}% ब्याज वाले लोन की वार्षिक लागत (APR) ${apr}% तक पहुँचती है।`)
                  : t(`The APR reflects that smaller amount and the timing of your payments.`, "APR की गणना हाथ में मिली कम राशि पर होती है।")}</p>
            </> : <>
              <b>{t("What this rate includes", "इस दर में क्या शामिल है")}</b>
              <p>{t(`You receive ${money(net)}. The APR compares that amount with your repayments and the timing of included charges.`,
                `आपको ${money(net)} मिलते हैं। APR में इस राशि की तुलना आपकी किस्तों और शामिल शुल्क के भुगतान के समय से होती है।`)}</p>
            </>}
          </div>}
          <div className="totals">
            <div>{t("Total repayable", "कुल चुकाना है")}<strong>{money(calc.total_repayable)}</strong></div>
            <div>{t("Effective rate (info only)", "प्रभावी दर (जानकारी के लिए)")}<strong>{calc.effective_apr_pct}%</strong></div>
            {calc.apr_difference_pp != null && <div>{t("vs disclosed APR", "दर्ज APR से अंतर")}<strong>{calc.apr_difference_pp > 0 ? "+" : ""}{calc.apr_difference_pp} {t("pp", "प्रतिशत अंक")}</strong>{Math.abs(calc.apr_difference_pp) > 1 ? t("Ask lender in writing", "लिखित में पूछें") : t("Within 1 pp", "1 प्रतिशत अंक के भीतर")}</div>}
          </div>
          <div className="method">{dated && t(`Dated schedule (${calc.schedule_rows} payments) · `, `तारीखवार तालिका (${calc.schedule_rows} भुगतान) · `)}
            {t(calc.scope || "RBI Annex B (monthly IRR × 12)", (dated ? "" : "समान मासिक किस्तें · ") + "RBI अनुलग्नक B · मासिक IRR × 12। प्रभावी दर सिर्फ़ जानकारी के लिए है।")}
          </div>
        </>}
        {stale ? <button className="btn primary next" disabled={loading} onClick={recalc}>{t("Recalculate APR", "फिर से APR निकालें")}</button> :
          <a className="btn primary next" href={`#${target}`}>{nextLabel}<Icon name="down"/></a>}
      </div>

      <nav className="jump" aria-label={t("Review results", "परिणाम देखें")}>
        <a href="#values">{t("Extracted values", "दस्तावेज़ के आँकड़े")}</a>
        <a href="#disclosures">{t("Disclosure checklist", "जानकारी की जाँच सूची")}</a>
        <a href="#summary">{t("Explanation & PDF", "सारांश और PDF")} <Icon name="down"/></a>
      </nav>
      <div className="grid2 review">
        <fieldset disabled={loading} id="values" tabIndex={-1} className="card values" data-reveal>
          <h3><Icon name="edit"/> {t("Extracted values", "दस्तावेज़ के आँकड़े")}</h3>
          <p className="small">{t("Check each figure against the original, then recalculate after any edits.", "हर आँकड़ा मूल दस्तावेज़ से मिलाएँ। बदलाव के बाद फिर से गणना करें।")}</p>
          <table className="figures"><thead><tr><th>{t("Field", "मद")}</th><th>{t("Value", "आँकड़ा")}</th><th>{t("Evidence", "मूल प्रमाण")}</th></tr></thead><tbody>
              {EDITABLE.map(([label, k]) => (<tr key={k}>
                <td><b>{t(label, fieldHi[k])}</b>{fields[k]?.edited && <span className="pill edited" style={{ marginLeft: 6 }}>{t("edited", "बदला गया")}</span>}{fields[k]?.needs_review && !fields[k]?.edited && <span className="pill unknown" style={{ marginLeft: 6 }}>{t("review", "जाँचें")}</span>}{fields[k]?.source === "ocr" && !fields[k]?.edited && <span className="pill unknown" style={{ marginLeft: 6 }} title={t(`Read by OCR from a scan/photo${fields[k]?.ocr_conf != null ? ` (page confidence ${fields[k]?.ocr_conf}%)` : ""} — check against the document`, "OCR से पढ़ा गया। दस्तावेज़ से मिलाएँ।")}>OCR</span>}</td>
                <td><input id={k} aria-label={t(label, fieldHi[k])} inputMode="decimal" value={fields[k]?.edited ? (fields[k]?.raw ?? "") : (fields[k]?.value ?? "")} placeholder={t("Missing", "नहीं मिला")} onChange={e => edit(k, e.target.value)} />
                  {fields[k]?.edited && fields[k]?.raw && fields[k]?.value === null && <div className="small" style={{ color: "var(--rust)" }}>{t("not a number", "सही संख्या भरें")}</div>}</td>
                <td className="small">{fields[k]?.page && `${t("p.", "पृष्ठ")} ${fields[k].page} · `}{t(fields[k]?.confidence || "", hindi(fields[k]?.confidence || ""))}{fields[k]?.evidence ? ` • ${fields[k].evidence}` : ""}</td>
              </tr>))}
            </tbody></table>
            {calc && !stale && !aiPending && flagged.length > 0 && <a className="reviewed" href="#summary">{t("Figures look right? See explanation & report", "आँकड़े सही हैं? सारांश और रिपोर्ट देखें")} <Icon name="down" /></a>}
            <p className="small">{t("Lender", "ऋणदाता")} · {String(v("lender_name"))} • {t("Proposal", "प्रस्ताव")} · {String(v("kfs_proposal_no"))} • {t("Grievance", "शिकायत")} · {String(v("grievance_officer"))} / {String(v("grievance_contact"))}</p>
            {Object.keys(fields).filter(k => fields[k]?.status === "found-ai" && !fields[k]?.confirmed).length > 0 && (
              <div className="confirm-ai" id="ai" tabIndex={-1}>
                <b>{t("AI-suggested values need your confirmation", "AI के सुझाए आँकड़ों की पुष्टि करें")}</b>
                <p className="small">{t("Check these suggestions against the document before confirming them. Reject clears a suggestion.", "पुष्टि से पहले सुझावों को दस्तावेज़ से मिलाएँ। अस्वीकार करने पर सुझाव हट जाएगा।")}</p>
                {Object.keys(fields).filter(k => fields[k]?.status === "found-ai" && !fields[k]?.confirmed).map(k => (
                  <div key={k} className="fee-row">
                    <span className="small"><b>{t(k, hindi(k))}</b> = {String(fields[k]?.value)} <i>({String(fields[k]?.evidence || "").slice(0, 80)})</i></span>
                    <button className="btn green" onClick={() => confirmAI(k)}>{t("Confirm", "पुष्टि करें")}</button>
                    <button className="btn" onClick={() => rejectAI(k)}>{t("Reject", "अस्वीकार करें")}</button>
                  </div>))}
              </div>)}
            {feeKeys.length > 0 && <h4>{t("Fee timing (confirm how each charge is paid)", "शुल्क कब और कैसे चुकाएँगे")}</h4>}
            {feeKeys.map(k => (<div key={k} className="fee-row">
                <span className="small"><b>{t(FEE_LABEL[k], hindi(k).replace(" ₹", ""))}</b> · {typeof fields[k]?.value === "number" ? money(fields[k].value) : "₹" + String(fields[k]?.value)}</span>
                <select id={`timing-${k}`} aria-label={t(`When is the ${FEE_LABEL[k].toLowerCase()} paid?`, `${hindi(k)} के भुगतान का समय`)} value={String(fields[k]?.timing || "unknown")} onChange={e => setTiming(k, e.target.value)} style={{ maxWidth: 240 }}>
                  {["deducted_upfront", "paid_separately", "recurring", "later_oneoff", "unknown"].map(time => <option key={time} value={time}>{t(TIMING_LABEL[time], hindi(time))}</option>)}
                </select>
              </div>))}
            <ScheduleEditor t={t} field={fields.repayment_schedule as unknown as SchedField | undefined}
              emi={typeof fields.emi_amount?.value === "number" ? fields.emi_amount.value : null}
              count={typeof fields.num_instalments?.value === "number" ? fields.num_instalments.value : null}
              onChange={sf => { setFields(prev => prev ? { ...prev, repayment_schedule: sf as unknown as FVal } : prev); markStale(); }} />
            <div className="charges">
              <label>{t("Upfront separately-paid fees included in APR (Rs)", "शुरू में अलग से दिया शुल्क (₹) जो APR में जुड़ेगा")}<input id="upfront" value={upfront} onChange={e => { setUpfront(e.target.value); markStale(); }} /></label>
              <label>{t("Recurring extra per EMI included in APR (Rs)", "हर किस्त के साथ अतिरिक्त शुल्क (₹) जो APR में जुड़ेगा")}<input id="monthly" value={monthly} onChange={e => { setMonthly(e.target.value); markStale(); }} /></label>
            </div>
            <label style={{ display: "inline", marginTop: 8 }}><input id="partial" type="checkbox" checked={ackPartial} onChange={e => { setAckPartial(e.target.checked); markStale(); }} style={{ width: 16 }} /> {t("I accept partial-document risk (some pages failed processing)", "मैं अधूरे दस्तावेज़ का जोखिम स्वीकार करता हूँ (कुछ पृष्ठ पढ़े नहीं गए)")}</label>
            <div style={{ marginTop: 8 }}><button className="btn green" onClick={recalc} disabled={loading}>{t("Recalculate with my corrections", "मेरे सुधारों के साथ फिर गणना करें")}</button></div>
        </fieldset>
        <div id="disclosures" tabIndex={-1} className="card checklist" data-reveal>
          <h3><Icon name="checklist"/> {t("Disclosure checklist", "जानकारी की जाँच सूची")}</h3>
          <p className="small">{t("RBI KFS, 15 Apr 2024 · Digital Lending Directions, 8 May 2025", "RBI KFS, 15 अप्रैल 2024 · डिजिटल ऋण निर्देश, 8 मई 2025")}</p>
          {checks.length === 0 ? <p>{t("No checks available.", "कोई जाँच उपलब्ध नहीं है।")}</p> :
            checks.map((c, i) => (<div key={i} className="check">
              <div><b>{t(c.rule, hindi(c.rule))}</b><span className={`pill ${c.status === "found" ? "ok" : c.status === "not_found" ? "miss" : "unknown"}`}>{t(c.status.replaceAll("_", " "), hindi(c.status))}</span></div>
              <p className="small">{t(c.detail.replace(/^Found\. found: /, ""), checkHi(c))}</p><small>{c.source}</small>{lang === "hi" && <details><summary>मूल जाँच विवरण</summary><p className="small" lang="en">{c.detail}</p></details>}</div>))}
        </div>
      </div>

      <div tabIndex={-1} id="summary" className="card summary" data-reveal>
        <h3><Icon name="file"/> {t("Explanation (English)", "सरल सारांश (हिंदी)")}</h3>
        {stale && <p className="notice warn stale-note">{t("This explanation is for the figures before your edits. Recalculate to update it.", "यह सारांश आपके बदलाव से पहले के आँकड़ों का है। इसे अपडेट करने के लिए फिर से गणना करें।")}</p>}
        <pre lang={lang}>{lang === "en" ? (expEn || "Load a document.") : (summaryHi(expHi) || "दस्तावेज़ लोड करें।")}</pre>
        {letter && (<><h4>{t("Clarification letter", "स्पष्टीकरण के लिए पत्र")}</h4><p className="small">{t("Copy this letter to contact your lender. KFSGuard never sends it.", "ऋणदाता से संपर्क करने के लिए इस पत्र को कॉपी करें। KFSGuard इसे नहीं भेजता।")}</p><pre>{t(letter, letterHi(fields?.kfs_proposal_no?.value ? String(fields.kfs_proposal_no.value) : "[प्रस्ताव संख्या]"))}</pre>
          <button className="btn primary" onClick={downloadReport} disabled={!fields || !calc || stale || loading} aria-describedby={stale || !calc ? "report-hint" : undefined}><Icon name="download"/> {t("Download PDF report (current edited data)", "मौजूदा आँकड़ों की PDF रिपोर्ट डाउनलोड करें")}</button>
          {stale ? <p id="report-hint" className="small report-hint">{t("Recalculate first so the report matches your edits.", "पहले फिर से गणना करें, ताकि रिपोर्ट आपके बदलावों से मेल खाए।")} <button type="button" className="linklike" onClick={recalc} disabled={loading}>{t("Recalculate APR", "फिर से APR निकालें")}</button></p>
            : !calc && <p id="report-hint" className="small report-hint">{t("The APR could not be calculated yet. Fix the flagged figure above to create a report.", "APR अभी नहीं निकल सका। रिपोर्ट बनाने के लिए ऊपर चिह्नित आँकड़ा ठीक करें।")}{fix && <> <a href={`#${fix.id}`}>{t("Go to correction", "सुधार करें")}</a></>}</p>}</>)}
      </div>
      </>}
      </section>
    </section>
    <section className="how" id="how">
      <div className="container">
        <h2 data-reveal>{t("How it works", "कैसे काम करता है")}</h2>
        <div className="steps">
          <div className="step" data-reveal><b>{t("Read the document", "दस्तावेज़ पढ़ें")}</b><p>{t("Text PDFs are read directly. Scans and photos use OCR. Each figure keeps its source line and page.", "टेक्स्ट PDF सीधे पढ़ी जाती है। स्कैन और फ़ोटो के लिए OCR का उपयोग होता है। हर आँकड़े के साथ मूल पंक्ति और पृष्ठ दिए जाते हैं।")}</p></div>
          <div className="step" data-reveal><b>{t("Place every charge", "शुल्क का समय तय करें")}</b><p>{t("Fees can be deducted, paid at signing, monthly or later. An unknown payment time blocks the APR until you confirm it.", "शुल्क शुरू में कट सकता है या अलग से, हर महीने या बाद में देना पड़ सकता है। समय स्पष्ट होने पर ही APR निकलेगा।")}</p></div>
          <div className="step" data-reveal><b>{t("Compute the APR", "APR निकालें")}</b><p>{t("The RBI Annex B method uses monthly IRR × 12 on what you receive. It supports equal EMIs and dated, irregular schedules.", "RBI के अनुलग्नक B के अनुसार मिली राशि पर मासिक IRR × 12 से APR निकलता है। समान और अलग-अलग तारीखों वाली अनियमित किस्तें दोनों मान्य हैं।")}</p></div>
          <div className="step" data-reveal><b>{t("Check disclosures", "दी गई जानकारी जाँचें")}</b><p>{t("Each finding cites its RBI provision. Missing information alone does not prove non-compliance.", "हर निष्कर्ष के साथ RBI के नियम का संदर्भ है। सिर्फ़ जानकारी न मिलना नियम के उल्लंघन का प्रमाण नहीं है।")}</p></div>
        </div>
        <details className="limits"><summary>{t("Technical details and limits", "तकनीकी जानकारी और सीमाएँ")} <Icon name="chevron"/></summary>
          <p>{t("PDF.js reads each page. Tesseract.js checks scans for English and Hindi text. Check flagged figures against your statement. You can enter corrections manually. Missing values stay missing and zero counts as a value.", "PDF.js हर पृष्ठ पढ़ता है। Tesseract OCR पृष्ठ की दिशा ठीक कर अंग्रेज़ी या हिंदी पढ़ता है। चिह्नित आँकड़े दस्तावेज़ से मिलाकर सुधारें। खाली जगह को शून्य नहीं माना जाता। दर्ज शून्य मान्य है।")}</p>
          <p>{t("Irregular schedules and later one-off charges use dated cash flows. We calculate IRR with Newton’s method and a bisection fallback. Invalid amounts and fractional instalment counts block the calculation.", "अनियमित किस्तों और बाद में एक बार दिए जाने वाले शुल्क के लिए तारीखवार भुगतान लिए जाते हैं। IRR के लिए न्यूटन विधि और ज़रूरत पर द्विभाजन विधि का उपयोग होता है। अमान्य राशि या किस्तों की दशमलव संख्या से गणना रुक जाती है।")}</p>
          <p>{t("Checks distinguish fee types, grievance contacts, APR sheets, repayment schedules, validity and cooling-off periods. A lender name alone cannot verify an app listing. Ollama suggestions require validation and never perform calculations. Files are processed locally and are not stored.", "शुल्क के प्रकार, शिकायत संपर्क, APR गणना पत्रक, किस्तों की तालिका, वैधता और लोन से बाहर निकलने की अवधि अलग-अलग जाँची जाती हैं। केवल ऋणदाता का नाम ऐप की पुष्टि नहीं करता। Ollama के सुझावों की पुष्टि ज़रूरी है। वह गणना नहीं करता। फ़ाइलें इसी डिवाइस पर पढ़ी जाती हैं और सहेजी नहीं जातीं।")}</p>
        </details>
      </div>
    </section>
    </main>
    <footer className="footer">{t("KFSGuard is a prototype for borrower understanding. It is not RBI-certified and does not guarantee legal compliance. Not legal advice.", "KFSGuard लोन समझने में मदद के लिए एक प्रोटोटाइप है। यह RBI से प्रमाणित नहीं है और कानूनी अनुपालन की गारंटी नहीं देता। यह कानूनी सलाह नहीं है।")}</footer>
  </>);
}
