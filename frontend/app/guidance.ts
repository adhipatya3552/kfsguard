import type { Translate } from "./language";

type Values = Record<string, { value: unknown; timing?: string }>;

// Errors originate in the calculator. Keep its full diagnostic alongside the shorter instruction.
export function correction(message: string, fields: Values, t: Translate) {
  const fix = (id: string, en: string, hi: string) => ({ id, text: t(en, hi) });
  const fees = ["processing_fee", "other_charges_re", "third_party_charges"];
  const fee = fees.find(k => message.includes(k) && fields[k]?.value) || "processing_fee";
  if (/pages .*could not be processed/i.test(message))
    return fix("partial", "Upload a clearer copy. Only accept a partial document if you understand which pages are missing.", "साफ़ प्रति अपलोड करें। अधूरा दस्तावेज़ तभी स्वीकार करें जब आपको छूटे हुए पृष्ठों की जानकारी हो।");
  if (/UNCONFIRMED/.test(message))
    return fix("ai", "Check and confirm the AI suggestions against the statement.", "AI के सुझावों को दस्तावेज़ से मिलाकर पुष्टि करें।");
  if (/UNKNOWN payment timing/i.test(message))
    return fix("timing-" + fee, "Choose when the fee is paid, then recalculate.", "शुल्क कब देना है यह चुनें, फिर गणना करें।");
  if (/recurring|monthly.extra/i.test(message))
    return fix("monthly", "Enter the recurring charges per instalment, then recalculate.", "हर किस्त का अतिरिक्त शुल्क दर्ज करें, फिर गणना करें।");
  if (/separately-paid fees total/i.test(message)) {
    // The entered total must equal the fees marked "paid separately" (to the paisa).
    const need = message.match(/total Rs ([\d.,]+)/i)?.[1];
    const amount = need ? "₹" + Number(need.replace(/,/g, "")).toLocaleString("en-IN", { maximumFractionDigits: 2 }) : "";
    return fix("upfront", `Enter ${amount || "the total of the fees paid separately at signing"} in “Upfront separately-paid fees”. It must equal the fees marked as paid separately.`,
      `“शुरू में अलग से दिया शुल्क” में ${amount || "अलग से दी गई कुल फ़ीस"} भरें। यह अलग से चुकाए गए शुल्क के बराबर होना चाहिए।`);
  }
  if (/separately-paid|upfront.separate/i.test(message))
    return fix("upfront", "Check the total paid separately at signing. It must be less than the amount received.", "शुरू में अलग से दी गई कुल फ़ीस जाँचें। यह मिली राशि से कम होनी चाहिए।");
  if (/later one-off/i.test(message))
    return fix("schedule", "Add the later fee as a charge in the schedule with its payment month or date.", "बाद का शुल्क तालिका में उसके महीने या तारीख के साथ दर्ज करें।");
  if (/incomplete schedule|net amount required/i.test(message)) {
    const missing = [
      ["net_disbursed_amount", "net amount received", "मिली हुई राशि"],
      ["emi_amount", "EMI amount", "मासिक किस्त"],
      ["num_instalments", "number of instalments", "किस्तों की संख्या"],
    ].filter(([key]) => fields[key]?.value == null && (!/net amount required/i.test(message) || key === "net_disbursed_amount"));
    if (missing.length) return fix(missing[0][0], `Enter the ${missing.map(m => m[1]).join(" and ")} from your statement, then recalculate.`,
      `दस्तावेज़ से ${missing.map(m => m[2]).join(" और ")} भरें, फिर गणना करें।`);
  }
  if (/schedule|disbursal date/i.test(message)) {
    const row = message.match(/schedule row (\d+)/i)?.[1];
    if (/disbursal date/i.test(message)) return fix("schedule", "Enter the correct disbursal date before the first payment.", "पहले भुगतान से पहले की सही लोन वितरण तारीख भरें।");
    if (row) return fix("schedule", `Check row ${row}. Enter a positive amount and a valid month or date after disbursal.`, `पंक्ति ${row} में धनात्मक राशि और लोन मिलने के बाद का सही महीना या तारीख भरें।`);
    return fix("schedule", "Check the repayment rows and dates. Enter unreadable rows manually before recalculating.", "किस्तें और तारीखें जाँचें। जो पंक्तियाँ पढ़ी नहीं गईं उन्हें खुद भरें, फिर गणना करें।");
  }
  if (/instalment count|monthly instalments/i.test(message))
    return fix("num_instalments", "Enter the number of instalments as a whole number from 1 to 600.", "किस्तों की संख्या 1 से 600 के बीच पूर्णांक में भरें।");
  if (/double-count|non-negative amount/i.test(message))
    return fix(fee, "Check the fee amounts. Enter each charge only once and use non-negative amounts.", "हर शुल्क सिर्फ़ एक बार दर्ज करें और ऋणात्मक राशि न भरें।");
  if (/sanctioned amount must/i.test(message))
    return fix("sanctioned_amount", "Enter a positive sanctioned amount.", "स्वीकृत राशि शून्य से अधिक भरें।");
  if (/deducted-upfront|net disbursed|net amount/i.test(message))
    return fix("net_disbursed_amount", "Check the amount received against the sanctioned amount minus upfront deductions.", "स्वीकृत राशि से शुरुआती कटौती घटाकर मिली राशि जाँचें।");
  return fix("emi_amount", "Check the EMI, repayment count and amount received against the statement before recalculating.", "मासिक किस्त, किस्तों की संख्या और मिली राशि दस्तावेज़ से मिलाकर फिर गणना करें।");
}

export function warningHi(text: string) {
  const notes = [
    [/OCR/i, "स्कैन से पढ़े गए हर आँकड़े को दस्तावेज़ से मिलाएँ।"],
    [/pages|partial document/i, "कुछ पृष्ठ पढ़े नहीं गए। जाँच अधूरी हो सकती है।"],
    [/differs from/i, "दर्ज किस्त और तालिका अलग हैं। APR के लिए विस्तृत तालिका ली गई है।"],
    [/rounding/i, "कटौती और मिली राशि में मामूली अंतर है।"],
    [/withheld/i, "कटौती का कारण नहीं मिला। ऋणदाता से लिखित में पूछें।"],
    [/more than sanctioned/i, "मिली राशि स्वीकृत राशि से अधिक है। दोनों की जाँच करें।"],
    [/not matched/i, "तालिका के अतिरिक्त शुल्क का मिलान नहीं हुआ।"],
  ] as const;
  return notes.filter(([pattern]) => pattern.test(text)).map(([,note]) => note).join(" ") || "आँकड़े मूल दस्तावेज़ से मिलाएँ।";
}
