import type { Analysis } from "./localTools";
import { checkHi, hindi, summaryHi } from "./language";
import { warningHi } from "./guidance";

export function makeReport(result: Analysis, lang: "en" | "hi", filename: string, font: string) {
  const { fields, calculation: calc, disclosures, calculation_warning: warning } = result;
  if (!calc) throw new Error(result.calculation_error || "Review the figures before generating a report.");
  const t = (en: string, hi: string) => lang === "hi" ? hi : en;
  const value = (key: string) => fields[key]?.value ?? "—";
  // ₹50,000 / ₹2,496.21 — Indian grouping, paise only when present.
  const rs = (n: unknown) => typeof n === "number" && Number.isFinite(n)
    ? "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2 }) : "—";
  const money = (key: string) => rs(fields[key]?.value);
  const FEE_LABEL: Record<string, string> = { processing_fee: "Processing fee", other_charges_re: "Other charges", third_party_charges: "Third-party charges" };
  const TIMING: Record<string, string> = { deducted_upfront: "deducted upfront", paid_separately: "paid separately at signing",
    recurring: "with each EMI", later_oneoff: "charged later (one-off)", unknown: "timing not stated" };
  const heading = (text: string) => ({ text, color: "#423197", fontSize: 15, margin: [0, 12, 0, 4] });
  const table = (body: (string | number)[][], widths: (number | string)[]) => ({
    layout: "lightHorizontalLines",
    table: { headerRows: 1, widths, body: body.map(row => row.map(cell => ({ text: String(cell) }))) },
  });
  const payments = calc.schedule_payments || [];
  const failed = result.pages.filter(p => p.mode === "failed").map(p => p.page);
  const content: object[] = [
    { text: t("KFSGuard  /  Loan review", "KFSGuard  /  लोन की जाँच"), fontSize: 20, color: "#181735" },
    { text: filename, color: "#68677a" },
  ];
  if (failed.length) content.push({
    text: t("PROVISIONAL - PARTIAL DOCUMENT. Unread pages", "अधूरे दस्तावेज़ पर आधारित अंतरिम परिणाम। छूटे पृष्ठ") + " · " + failed.join(", "),
    color: "#9b262f", fontSize: 14,
  });
  content.push(
    heading(t("Independent APR", "स्वतंत्र गणना से APR") + "   " + calc.nominal_apr_pct + "%"),
    table([
      [t("Item", "मद"), t("Value", "आँकड़ा")],
      [t("Lender", "ऋणदाता"), value("lender_name")],
      [t("Sanctioned amount", "स्वीकृत राशि"), money("sanctioned_amount")],
      [t("Amount received (net disbursed)", "मिली राशि"), money("net_disbursed_amount")],
      [t("EMI × number of EMIs", "मासिक किस्त × संख्या"), money("emi_amount") + " × " + value("num_instalments")],
      ...["processing_fee", "other_charges_re", "third_party_charges"].map(key => {
        const timing = fields[key]?.timing || "unknown";
        const amount = fields[key]?.value;
        return [t(FEE_LABEL[key], hindi(key).replace(" ₹", "")),
          amount == null ? t("Not in document", "दस्तावेज़ में नहीं") :
          // A ₹0 fee is never paid, so a payment time would be meaningless ("₹0 · timing not stated").
          Number(amount) === 0 ? money(key) + " · " + t("none charged", "कोई शुल्क नहीं") :
          money(key) + " · " + t(TIMING[timing] || timing, hindi(timing))];
      }),
      [t("Disclosed APR", "दर्ज APR"), value("disclosed_apr") === "—" ? "—" : value("disclosed_apr") + "%"],
      [t("APR method", "गणना विधि"), payments.length ? t("Dated schedule", "तारीखवार तालिका") : t("Equal monthly EMIs", "समान मासिक किस्तें")],
      [t("Effective rate (reference)", "प्रभावी दर (संदर्भ)"), calc.effective_apr_pct + "%"],
      [t("Difference vs disclosed APR", "दर्ज APR से अंतर"), calc.apr_difference_pp == null ? "—"
        : (calc.apr_difference_pp > 0 ? "+" : "") + calc.apr_difference_pp + t(" percentage points", " प्रतिशत अंक")],
      [t("Total repayable", "कुल भुगतान"), rs(calc.total_repayable)],
      [t("Total cost (repayments minus amount received)", "भुगतान और मिली राशि का अंतर"), rs(calc.emi_total_minus_net)],
      [t("Extraction", "जानकारी का स्रोत"), t(result.ai_label || "On-device extraction",
        result.ai_label?.startsWith("AI-assisted") ? "AI की सहायता से पढ़ा गया" : "इसी डिवाइस पर पढ़ा गया")],
    ], [222, "*"]),
    { text: t("RBI Annex B · Monthly IRR × 12. The EMI difference excludes separate payments.", "RBI अनुलग्नक B · मासिक IRR × 12। किस्तों के अंतर में अलग भुगतान शामिल नहीं हैं।") },
  );
  if (warning) content.push({ text: t(warning, warningHi(warning)), color: "#954900" });
  if (payments.length) content.push(
    heading(t("Repayment schedule used for APR", "APR में शामिल भुगतान तालिका")),
    table([
      ["#", t("When", "समय"), t("Amount", "राशि"), t("Type", "प्रकार")],
      ...payments.map((p, i) => [i + 1, p.when, "₹" + p.amount.toLocaleString("en-IN", { minimumFractionDigits: 2 }),
        t(p.kind, p.kind === "charge" ? "शुल्क" : "किस्त")]),
    ], [30, "*", 115, 110]),
  );
  content.push(heading(t("Explanation", "सारांश")), { text: t(result.explanation_en, summaryHi(result.explanation_hi)) },
    heading(t("Disclosure checklist", "जानकारी की जाँच सूची")));
  for (const check of disclosures) {
    content.push(
      { text: t(check.rule, hindi(check.rule)) + " · " + t(check.status.replaceAll("_", " "), hindi(check.status)),
        fontSize: 12, margin: [0, 7, 0, 1], color: "#302461" },
      { text: t(check.detail.replace(/^Found\. /, ""), checkHi(check)) },
      { text: check.source, fontSize: 9, color: "#606070" },
    );
  }
  content.push({ margin: [0, 15, 0, 0], text: t(
    "Document review only. Missing information alone does not establish non-compliance. KFSGuard is not RBI-certified. This is not legal advice.",
    "सिर्फ़ दस्तावेज़ की जाँच। अधूरी जानकारी से उल्लंघन सिद्ध नहीं होता। KFSGuard को RBI से प्रमाणन प्राप्त नहीं है। यह कानूनी सलाह नहीं है।") });

  const fonts = { Mukta: { normal: "Mukta.ttf" } };
  const document = { content, defaultStyle: { font: "Mukta", fontSize: 10, color: "#171732" } };
  return new Promise<Blob>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Report generation timed out.")), 30000);
    window.pdfMake.createPdf(document, {}, fonts, { "Mukta.ttf": font }).getBlob(blob => {
      clearTimeout(timer);
      resolve(blob);
    });
  });
}
