"use client";
import type { Translate } from "./language";
import { useState } from "react";

// One payment in a dated / irregular repayment schedule. Either `month` (months after
// disbursal, may be fractional) or `due` (YYYY-MM-DD, needs a disbursal date) places it in time.
export type SchedRow = { month?: number | null; due?: string | null; amount: number | null; amount_raw?: string; kind: "instalment" | "charge"; label?: string };
export type SchedField = {
  value: SchedRow[] | null; status?: string; source?: string | null; disbursal_date?: string | null;
  ambiguous_rows?: string[]; partial_rows?: SchedRow[]; edited?: boolean; evidence?: string | null;
};

const num = (s: string): number | null => {
  const t = s.replace(/[,₹\s]/g, "").replace(/^rs\.?/i, "");
  if (t === "" || !/^(\d+\.?\d*|\.\d+)$/.test(t)) return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
};

export default function ScheduleEditor({ field, emi, count, onChange, t }: {
  t: Translate;
  field: SchedField | undefined; emi: number | null; count: number | null; onChange: (f: SchedField) => void;
}) {
  const f: SchedField = field || { value: null, status: "missing" };
  const rows: SchedRow[] = Array.isArray(f.value) ? f.value : [];
  const active = rows.length > 0 && f.status !== "cleared" && f.status !== "missing";
  const [block, setBlock] = useState({ from: "1", to: "6", amount: "" });
  const [open, setOpen] = useState(false);
  const show = open || active || f.status === "ambiguous" || f.status === "needs_disbursal_date";

  function commit(next: SchedRow[]) {
    onChange({ ...f, value: next.length ? next : null, status: next.length ? "user" : "cleared",
      source: f.source === "document" ? "document-edited" : (f.source ?? "user"), edited: true });
  }
  const setRow = (i: number, patch: Partial<SchedRow>) => commit(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  const statusText = t(
    f.status === "found" ? `Read from the document: ${rows.length} payments — check them, they drive the APR.` :
    f.status === "needs_disbursal_date" ? "Schedule has due dates — enter the disbursal date so each payment can be placed in time." :
    f.status === "ambiguous" ? "The document has a repayment schedule that could not be read reliably. Enter it below (APR is refused until you do, or clear it)." :
    active ? `Using your schedule: ${rows.length} payments.` :
    "Not used — APR assumes equal monthly EMIs (EMI × count).",
    f.status === "found" ? `दस्तावेज़ से ${rows.length} भुगतान मिले। APR इन पर आधारित है। इन्हें जाँचें।` :
    f.status === "needs_disbursal_date" ? "भुगतान की तारीखें मिलीं। लोन मिलने की तारीख दर्ज करें।" :
    f.status === "ambiguous" ? "तालिका ठीक से पढ़ी नहीं जा सकी। APR के लिए किस्तें दर्ज करें या तालिका हटाएँ।" :
    active ? `आपकी तालिका में ${rows.length} भुगतान हैं।` :
    "तालिका के बिना सभी मासिक किस्तें बराबर मानी जाती हैं।"
  );

  return (
    <div id="schedule" tabIndex={-1} className="schedule">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <b>{t("Repayment schedule (irregular / step-up / dated)", "किस्तों की तालिका (अनियमित, बढ़ती या तारीखवार)")}</b>
        {!show && <button className="btn" onClick={() => setOpen(true)}>{t("Enter a schedule", "तालिका भरें")}</button>}
      </div>
      <p className="small" style={{ margin: "6px 0" }}>{statusText}</p>
      {f.status === "ambiguous" && (f.ambiguous_rows?.length ?? 0) > 0 && (
        <p className="small" style={{ color: "#92400e" }}>{t("Unreadable lines", "अस्पष्ट पंक्तियाँ")} · {f.ambiguous_rows!.slice(0, 3).join(" • ")}</p>)}
      {show && (<>
        <label style={{ display: "block", maxWidth: 260 }}> {t("Disbursal date (needed for due dates)", "लोन मिलने की तारीख (देय तारीखों के लिए ज़रूरी)")}
          <input type="date" aria-label={t("Disbursal date", "लोन मिलने की तारीख")} value={f.disbursal_date || ""}
            onChange={e => onChange({ ...f, disbursal_date: e.target.value || null,
              status: rows.length ? "user" : f.status, edited: true })} /></label>
        <div className="schedule-scroll">
          <table className="sched" aria-label={t("Repayment schedule rows", "किस्तों की पंक्तियाँ")}><thead><tr className="small"><th>#</th><th>{t("Month no.", "महीना")}</th><th>{t("or due date", "या देय तारीख")}</th><th>{t("Amount Rs", "राशि ₹")}</th><th>{t("Type", "प्रकार")}</th><th></th></tr></thead>
            <tbody>{rows.map((r, i) => (
              <tr key={i}>
                <td className="small">{i + 1}</td>
                <td data-label={t("Month no.", "महीना")}><input aria-label={t(`Row ${i + 1} month`, `पंक्ति ${i + 1} महीना`)} inputMode="decimal" value={r.month ?? ""}
                  onChange={e => setRow(i, { month: e.target.value === "" ? null : num(e.target.value), due: e.target.value ? null : r.due })} /></td>
                <td data-label={t("Or due date", "या देय तारीख")}><input aria-label={t(`Row ${i + 1} due date`, `पंक्ति ${i + 1} देय तारीख`)} type="date" value={r.due || ""}
                  onChange={e => setRow(i, { due: e.target.value || null, month: e.target.value ? null : r.month })} /></td>
                <td data-label={t("Amount Rs", "राशि ₹")}><input aria-label={t(`Row ${i + 1} amount`, `पंक्ति ${i + 1} राशि`)} inputMode="decimal"
                  value={r.amount_raw ?? (r.amount ?? "")} onChange={e => setRow(i, { amount_raw: e.target.value, amount: num(e.target.value) })} /></td>
                <td data-label={t("Type", "प्रकार")}><select aria-label={t(`Row ${i + 1} type`, `पंक्ति ${i + 1} प्रकार`)} value={r.kind} onChange={e => setRow(i, { kind: e.target.value as SchedRow["kind"] })}>
                  <option value="instalment">{t("instalment", "किस्त")}</option><option value="charge">{t("charge", "शुल्क")}</option></select></td>
                <td><button className="btn x" aria-label={t(`Remove row ${i + 1}`, `पंक्ति ${i + 1} हटाएँ`)} onClick={() => commit(rows.filter((_, j) => j !== i))}>✕</button></td>
              </tr>))}</tbody></table>
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "end", marginTop: 8 }}>
          <button className="btn" onClick={() => {
            const last = rows.length ? Number(rows[rows.length - 1].month ?? rows.length) : 0;
            commit([...rows, { month: Math.floor(last) + 1, amount: null, kind: "instalment" }]);
          }}>{t("+ Add row", "+ पंक्ति जोड़ें")}</button>
          <button className="btn" disabled={!emi || !count || count > 600}
            title={t("Fill months 1..count with the stated EMI, then edit the rows that differ", "पहले समान किस्तें भरें, फिर बदली हुई किस्तें संपादित करें")}
            onClick={() => commit(Array.from({ length: count || 0 }, (_, k) => ({ month: k + 1, amount: emi, kind: "instalment" as const })))}>
            {t("Start from EMI × count", "मासिक किस्त × संख्या से भरें")}</button>
          <div className="block-range">
            <label>{t("From month", "पहला महीना")}<input aria-label={t("Block from month", "पहला महीना")} value={block.from} onChange={e => setBlock({ ...block, from: e.target.value })} /></label>
            <label>{t("To month", "अंतिम महीना")}<input aria-label={t("Block to month", "अंतिम महीना")} value={block.to} onChange={e => setBlock({ ...block, to: e.target.value })} /></label>
            <label>{t("Amount Rs", "राशि ₹")}<input aria-label={t("Block amount", "हर महीने की राशि")} value={block.amount} onChange={e => setBlock({ ...block, amount: e.target.value })} /></label>
          </div>
          <button className="btn" onClick={() => {
            const a = Math.round(Number(block.from)), b = Math.round(Number(block.to)), amt = num(block.amount);
            if (!(a >= 1 && b >= a && b <= 600) || amt === null) return;
            const kept = rows.filter(r => !(r.kind === "instalment" && r.month != null && r.month >= a && r.month <= b));
            const add = Array.from({ length: b - a + 1 }, (_, k) => ({ month: a + k, amount: amt, kind: "instalment" as const }));
            commit([...kept, ...add].sort((x, y) => (x.month ?? 999) - (y.month ?? 999)));
          }}>{t("Set block", "इन महीनों की राशि भरें")}</button>
          <button className="btn" onClick={() => { commit([]); setOpen(false); }}>{t("Clear schedule (use EMI × count)", "तालिका हटाएँ (समान किस्तें इस्तेमाल करें)")}</button>
        </div>
        <p className="small">{t("A later one-off fee (e.g. an annual charge) goes in as a charge row at its month/date. Fees paid at signing belong in “Upfront separately-paid fees”, not here.", "बाद में एक बार लिए जाने वाले शुल्क को उसके महीने या तारीख के साथ शुल्क की पंक्ति में जोड़ें। शुरू में अलग से दी गई फ़ीस नीचे दर्ज करें।")}</p>
      </>)}
    </div>
  );
}
