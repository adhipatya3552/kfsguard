"use client";
import { useEffect, useState } from "react";
const API = "http://127.0.0.1:8000";

type FVal = { value: any; raw?: any; evidence?: string | null; page?: number | null; confidence?: string; status?: string; needs_review?: boolean; edited?: boolean; confirmed?: boolean; unconfirmed?: boolean; timing?: string; source?: string };
type Fields = Record<string, FVal>;
type Calc = { nominal_apr_pct: number; effective_apr_pct: number; total_repayable: number; apr_difference_pp?: number; scope?: string };
type Check = { rule: string; status: string; detail: string; source: string; detected?: string };

const EDITABLE: [string, string][] = [
  ["Sanctioned Rs", "sanctioned_amount"], ["Net received Rs", "net_disbursed_amount"],
  ["EMI Rs", "emi_amount"], ["EMIs", "num_instalments"], ["Disclosed APR %", "disclosed_apr"],
  ["Processing fee Rs", "processing_fee"], ["Other charges Rs", "other_charges_re"],
  ["Third-party Rs", "third_party_charges"], ["Rate %", "interest_rate"],
];

export default function Page() {
  const [samples, setSamples] = useState<string[]>([]);
  const [sel, setSel] = useState("offer_A_fee_heavy.pdf");
  const [fileName, setFileName] = useState<string | null>(null);
  const [fields, setFields] = useState<Fields | null>(null);
  const [calc, setCalc] = useState<Calc | null>(null);
  const [calcErr, setCalcErr] = useState<string | null>(null);
  const [calcWarn, setCalcWarn] = useState<string | null>(null);
  const [checks, setChecks] = useState<Check[]>([]);
  const [expEn, setExpEn] = useState(""); const [expHi, setExpHi] = useState("");
  const [letter, setLetter] = useState("");
  const [lang, setLang] = useState<"en" | "hi">("en");
  const [digital, setDigital] = useState(true);
  const [loading, setLoading] = useState(false);
  const [stale, setStale] = useState(false);
  const [aiLabel, setAiLabel] = useState("");
  const [aiAvail, setAiAvail] = useState<{ available: boolean; models: string[]; hint: string }>({ available: false, models: [], hint: "" });
  const [ocrAvail, setOcrAvail] = useState<{ available: boolean; langs: string[]; hint: string }>({ available: false, langs: [], hint: "" });
  const [useAI, setUseAI] = useState(false);
  const [upfront, setUpfront] = useState("0");
  const [monthly, setMonthly] = useState("0");
  const [ackPartial, setAckPartial] = useState(false);
  const [pagesInfo, setPagesInfo] = useState<{ page: number; mode: string }[]>([]);
  const [ocrWarn, setOcrWarn] = useState<string | null>(null);
  const [compare, setCompare] = useState<{ a: Calc | null; b: Calc | null }>({ a: null, b: null });
  const [lastBlob, setLastBlob] = useState<Blob | null>(null);
  const [lastName, setLastName] = useState("doc.pdf");

  useEffect(() => { fetch(`${API}/samples`).then(r => r.json()).then(j => {
    if (j.samples?.length) { setSamples(j.samples); setSel(j.samples[0]); }
  }).catch(() => {}); }, []);

  useEffect(() => { fetch(`${API}/health`).then(r => r.json()).then(j => {
    if (j.ollama) setAiAvail(j.ollama);
    if (j.tesseract) setOcrAvail(j.tesseract);
  }).catch(() => {}); }, []);

  async function analyzeBlob(blob: Blob, name: string) {
    setLoading(true); setCalcErr(null); setStale(false);
    const fd = new FormData(); fd.append("file", new File([blob], name, { type: "application/pdf" }));
    try {
      const r = await fetch(`${API}/analyze?is_digital_loan=${digital}&use_ai=${useAI}`, { method: "POST", body: fd });
      const ct = r.headers.get("content-type") || "";
      if (!r.ok) throw new Error(ct.includes("json") ? JSON.stringify(await r.json()).slice(0, 300) : await r.text().then(t => t.slice(0, 300)));
      const j = await r.json();
      if (!j.fields) throw new Error("Unexpected API response (no fields). Backend may be outdated - restart it.");
      setFields(j.fields); setCalc(j.calculation); setCalcErr(j.calculation_error || null);
      setCalcWarn(j.calculation_warning || null);
      setChecks(j.disclosures); setExpEn(j.explanation_en); setExpHi(j.explanation_hi); setLetter(j.clarification_letter);
      setAiLabel(j.ai_label || ""); setPagesInfo(j.pages || []); setOcrWarn(j.ocr_warning || null);
      setLastBlob(blob); setLastName(name); setFileName(name);
    } catch (e: any) { setCalcErr("Backend unreachable or error. Start it: .\\.venv\\Scripts\\python -m uvicorn backend.app:app --port 8000. " + String(e && e.message || e).slice(0, 200)); }
    setLoading(false);
  }

  async function loadSample(name: string) {
    if (!name) return;
    setSel(name);
    try {
      const r = await fetch(`${API}/sample/${encodeURIComponent(name)}`);
      if (!r.ok) throw new Error(`Sample ${name} not found on backend (${r.status})`);
      analyzeBlob(await r.blob(), name);
    } catch (e: any) { setCalcErr(String(e && e.message || e).slice(0, 300)); }
  }

  async function uploadFile(f: File) { setSel(""); analyzeBlob(f, f.name); }

  async function recalc() {
    if (!fields) return;
    setLoading(true);
    try {
      const r = await fetch(`${API}/recalculate`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fields: { ...fields, _pages: pagesInfo }, is_digital_loan: digital, upfront_separate: parseFloat(upfront) || 0,
          monthly_extra: parseFloat(monthly) || 0, acknowledge_partial: ackPartial }) });
      const ct = r.headers.get("content-type") || "";
      if (!r.ok) throw new Error(ct.includes("json") ? JSON.stringify(await r.json()).slice(0, 300) : await r.text().then(t => t.slice(0, 300)));
      const j = await r.json();
      if (!j.fields && !j.calculation && !j.calculation_error) throw new Error("Unexpected recalculate response.");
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
    } catch (e: any) { setCalc(null); setCalcErr(String(e && e.message || e).slice(0, 300)); }
    setLoading(false);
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
    else if (numKeys.includes(k)) { const n = parseFloat(raw.replace(/,/g, "")); v = isNaN(n) ? null : n; }
    setFields(prev => {
      if (!prev?.[k]) return prev;
      return { ...prev, [k]: { ...prev[k], value: v, raw, edited: true, needs_review: false, confidence: "user-edited", status: v === null ? "missing" : "found" } };
    });
    markStale();
  }

  async function compareAB() {
    // Genuine doc-based comparison: load both synthetic KFS through /sample + /analyze
    const out: any = {};
    for (const [key, name] of [["a", "offer_A_fee_heavy.pdf"], ["b", "offer_B_zero_fee.pdf"]] as const) {
      try {
        const sb = await (await fetch(`${API}/sample/${name}`));
        if (!sb.ok) throw new Error(`sample ${name}: ${sb.status}`);
        const fd = new FormData(); fd.append("file", new File([await sb.blob()], name, { type: "application/pdf" }));
        const r = await fetch(`${API}/analyze?is_digital_loan=true`, { method: "POST", body: fd });
        if (!r.ok) throw new Error(`analyze ${name}: ${r.status}`);
        const j = await r.json();
        if (!j.calculation) throw new Error(`${name}: APR refused (${(j.calculation_error || "").slice(0, 120)})`);
        out[key] = j.calculation;
      } catch (e: any) { out[key] = null; setCalcErr(`Compare failed: ${String(e && e.message || e).slice(0, 200)}`); }
    }
    setCompare(out);
  }

  async function downloadReport() {
    if (!fields) return;
    setLoading(true);
    try {
      const r = await fetch(`${API}/report_json`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fields: { ...fields, _pages: pagesInfo }, is_digital_loan: digital, lang, upfront_separate: parseFloat(upfront) || 0,
          monthly_extra: parseFloat(monthly) || 0, acknowledge_partial: ackPartial }) });
      const ct = r.headers.get("content-type") || "";
      if (!r.ok) throw new Error(ct.includes("json") ? JSON.stringify(await r.json()).slice(0, 300) : await r.text().then(t => t.slice(0, 300)));
      if (!ct.includes("pdf")) throw new Error("Report did not return a PDF.");
      const blob = await r.blob();
      if (blob.size < 1000) throw new Error("Report PDF suspiciously small.");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = "KFSGuard-report.pdf"; a.click();
    } catch (e: any) { setCalcErr(`Report failed: ${String(e && e.message || e).slice(0, 300)}`); }
    setLoading(false);
  }

  const v = (k: string) => fields?.[k]?.value ?? "—";

  return (<>
    <div className="header"><div className="wrap">
      <h1>KFSGuard — Know Your Loan Before You Take It</h1>
      <p>Upload KFS → extract → independent APR (RBI Annex B: monthly IRR × 12) → disclosure check → Hindi explanation. Offline, ₹0 APIs.</p>
    </div></div>
    <div className="wrap">
      <div className="card"><h3>1. Load a document (real workflow — no Explorer needed)</h3>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <select value={sel} onChange={e => loadSample(e.target.value)} style={{ maxWidth: 340 }}>
            <option value="">— choose synthetic KFS sample —</option>
            {samples.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
          <label style={{ display: "inline" }}><input type="checkbox" checked={digital} onChange={e => { setDigital(e.target.checked); if (fields) markStale(); }} style={{ width: 16 }} /> Digital loan rules</label>
          <label style={{ display: "inline" }} title="Optional: Ollama fills only missing/low-confidence fields with evidence; never calculates"><input type="checkbox" checked={useAI} onChange={e => setUseAI(e.target.checked)} style={{ width: 16 }} /> Use local AI-assisted extraction (Ollama)</label>
          <button className="btn" onClick={compareAB}>Compare A vs B (30-sec demo)</button>
          <button className="btn" onClick={() => setLang(lang === "en" ? "hi" : "en")}>Lang: {lang === "en" ? "English" : "हिंदी"}</button>
        </div>
        <div className="drop" onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files?.[0]; if (f) uploadFile(f); }} style={{ marginTop: 10 }}>
          <input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={e => { const f = e.target.files?.[0]; if (f) uploadFile(f); }} />
          <p className="small">{fileName ? `Loaded: ${fileName} (SYNTHETIC DEMO if sample)` : "Drag & drop PDF/JPG/PNG here, or pick a sample above."}</p>
        </div>
        {loading && <p>Analyzing locally…</p>}
        {calcErr && <p style={{ color: "#b91c1c" }}>{calcErr}</p>}
        {calcWarn && <p style={{ color: "#92400e" }}>⚠ {calcWarn}</p>}
      </div>

      {compare.a && compare.b && (<div className="card"><h3>Offer A vs Offer B (both ₹50,000 sanctioned, ₹2,496.21 × 24)</h3>
        <div className="grid2">
          <div className="apr-hero"><div>A: ₹3,000 fee, net ₹47,000</div><div className="big">~{compare.a.nominal_apr_pct}%</div><div>effective {compare.a.effective_apr_pct}%</div></div>
          <div className="apr-hero" style={{ background: "#14532d" }}><div>B: no fee, net ₹50,000</div><div className="big">~{compare.b.nominal_apr_pct}%</div><div>effective {compare.b.effective_apr_pct}%</div></div>
        </div>
        <p className="small">Same EMI, different net received → A costs ~6.5pp more. RBI Annex B method (monthly IRR × 12); effective is informational.</p>
      </div>)}

      <div className="card"><h3>Pipeline status</h3>
        <p className="small">Extraction: {aiLabel || "—"}{pagesInfo.length > 0 && <> • Pages: {pagesInfo.map(p => `${p.page}:${p.mode}`).join(", ")}</>}</p>
        <p className="small">Ollama (local AI): {aiAvail.available ? `available (${aiAvail.models.join(", ") || "no models listed"})` : `unavailable — ${aiAvail.hint || "not installed"}`} • Tesseract OCR: {ocrAvail.available ? `ready (${ocrAvail.langs.join(", ")})` : `missing — ${ocrAvail.hint || "not installed"}`}</p>
        {ocrWarn && <p style={{ color: "#92400e" }}>⚠ {ocrWarn}</p>}
      </div>

      {stale && (<div className="card" style={{ borderLeft: "4px solid #d97706" }}><b>Unsaved changes.</b> <span className="small">Values or loan-type changed — APR and checklist below are stale until you press Recalculate.</span></div>)}

      {calc && (<div className="apr-hero">
        <div>Independent APR — RBI Annex B (monthly IRR × 12){stale ? " (STALE — recalculate)" : ""}</div>
        <div className="big">~{calc.nominal_apr_pct}%</div>
        <div>Effective equivalent (info only) {calc.effective_apr_pct}% • Total ₹{calc.total_repayable?.toLocaleString("en-IN")}</div>
        {calc.apr_difference_pp !== undefined && <div>vs disclosed: {calc.apr_difference_pp > 0 ? "+" : ""}{calc.apr_difference_pp} pp {calc.apr_difference_pp > 1 ? "⚠ ask lender in writing" : "✓ close"}</div>}
        <div className="small" style={{ color: "#cbd5e1" }}>{calc.scope}</div>
      </div>)}

      <div className="grid2">
        <div className="card"><h3>2. Extracted values — click to correct, then Recalculate</h3>
          {!fields ? <p className="small">Load a sample or upload. No hardcoded numbers.</p> : (<>
            <table><tbody>
              {EDITABLE.map(([label, k]) => (<tr key={k}>
                <td><b>{label}</b>{fields[k]?.edited && <span className="pill miss" style={{ marginLeft: 6 }}>edited</span>}{fields[k]?.needs_review && !fields[k]?.edited && <span className="pill unknown" style={{ marginLeft: 6 }}>review</span>}</td>
                <td><input value={fields[k]?.value ?? ""} placeholder="missing — type value" onChange={e => edit(k, e.target.value)} /></td>
                <td className="small">{fields[k]?.confidence || ""}{fields[k]?.evidence ? ` • ${fields[k].evidence.slice(0, 60)}` : ""}</td>
              </tr>))}
            </tbody></table>
            <p className="small">Lender: {String(v("lender_name"))} • Proposal: {String(v("kfs_proposal_no"))} • Grievance: {String(v("grievance_officer"))} / {String(v("grievance_contact"))}</p>
            {Object.keys(fields).filter(k => fields[k]?.status === "found-ai" && !fields[k]?.confirmed).length > 0 && (
              <div style={{ border: "1px solid #d97706", borderRadius: 10, padding: 10, marginBottom: 10 }}>
                <b>AI-suggested values need your confirmation</b>
                <p className="small">Ollama filled these from document evidence — they do NOT affect APR or checklist until you confirm. Reject clears them.</p>
                {Object.keys(fields).filter(k => fields[k]?.status === "found-ai" && !fields[k]?.confirmed).map(k => (
                  <div key={k} style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 4 }}>
                    <span className="small"><b>{k}</b> = {String(fields[k]?.value)} <i>({String(fields[k]?.evidence || "").slice(0, 80)})</i></span>
                    <button className="btn green" onClick={() => confirmAI(k)}>Confirm</button>
                    <button className="btn" onClick={() => rejectAI(k)}>Reject</button>
                  </div>))}
              </div>)}
            <h4>Fee timing (confirm how each charge is paid)</h4>
            {(["processing_fee", "other_charges_re", "third_party_charges"] as const).map(k => (
              fields[k]?.value ? (<div key={k} style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 4 }}>
                <span className="small"><b>{k}</b>: ₹{String(fields[k]?.value)} • detected: {String(fields[k]?.timing || "unknown")}</span>
                <select value={String(fields[k]?.timing || "unknown")} onChange={e => setTiming(k, e.target.value)} style={{ maxWidth: 220 }}>
                  {["deducted_upfront", "paid_separately", "recurring", "later_oneoff", "unknown"].map(t => <option key={t} value={t}>{t}</option>)}
                </select>
              </div>) : null))}
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 8 }}>
              <label>Upfront separately-paid fees included in APR (Rs)<input value={upfront} onChange={e => { setUpfront(e.target.value); markStale(); }} /></label>
              <label>Recurring extra per EMI included in APR (Rs)<input value={monthly} onChange={e => { setMonthly(e.target.value); markStale(); }} /></label>
            </div>
            <label style={{ display: "inline", marginTop: 8 }}><input type="checkbox" checked={ackPartial} onChange={e => { setAckPartial(e.target.checked); markStale(); }} style={{ width: 16 }} /> I accept partial-document risk (some pages failed processing)</label>
            <div style={{ marginTop: 8 }}><button className="btn green" onClick={recalc} disabled={loading}>Recalculate with my corrections</button></div>
          </>)}
        </div>
        <div className="card"><h3>3. Disclosure checklist</h3>
          {checks.length === 0 ? <p className="small">Found / Not found / Cannot verify — per RBI KFS 15-Apr-2024 + DL Directions 8-May-2025.</p> :
            checks.map((c, i) => (<div key={i} style={{ marginBottom: 6 }}>
              <span className={`pill ${c.status === "found" ? "ok" : c.status === "not_found" ? "miss" : "unknown"}`}>{c.status}</span>
              <b> {c.rule}</b><div className="small">{c.detail} • {c.source}</div></div>))}
        </div>
      </div>

      <div className="card"><h3>4. Explanation ({lang === "en" ? "English" : "हिंदी"})</h3>
        <pre>{lang === "en" ? (expEn || "Load a document.") : (expHi || "दस्तावेज़ लोड करें।")}</pre>
        {letter && (<><h4>Clarification letter (copy-paste, never auto-sent)</h4><pre>{letter}</pre>
          <button className="btn" onClick={downloadReport} disabled={!fields || loading}>Download PDF report (current edited data)</button></>)}
      </div>

      <div className="card"><h3>How it works + limits</h3><p className="small">PyMuPDF text per page; scanned pages → Tesseract (needs exe + eng/hin) or manual entry — never silent empty. Regex per-page evidence; missing stays missing (zero is valid). IRR: Newton + bisection fallback; rejects NaN/inf/negative/fractional. Rules: fees split ×3, grievance name/contact split, APR≠sheet, EMI≠schedule, validity≠cooling-off, lender≠DLA-proof. Ollama optional JSON-only, validated, never for math. Nothing stored; localhost only.</p></div>
    </div>
  </>);
}
