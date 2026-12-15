export type Translate = (english: string, hindi: string) => string;

export const fieldHi: Record<string, string> = {
  sanctioned_amount: "स्वीकृत राशि ₹", net_disbursed_amount: "मिली राशि ₹",
  emi_amount: "मासिक किस्त ₹", num_instalments: "किस्तों की संख्या", disclosed_apr: "दर्ज APR %",
  processing_fee: "प्रोसेसिंग फ़ीस ₹", other_charges_re: "अन्य शुल्क ₹",
  third_party_charges: "तीसरे पक्ष का शुल्क ₹", interest_rate: "ब्याज दर %",
  interest_rate_type: "ब्याज का प्रकार", lender_name: "ऋणदाता", loan_tenure_months: "अवधि (महीने)",
  grievance_officer: "शिकायत अधिकारी", grievance_contact: "शिकायत के लिए संपर्क",
  kfs_proposal_no: "प्रस्ताव संख्या", kfs_validity: "KFS की वैधता", kfs_validity_days: "वैधता के दिन",
  cooling_off: "लोन से बाहर निकलने की अवधि", cooling_off_days: "लोन से बाहर निकलने के दिन",
};

const terms: Record<string, string> = {
  found: "मिला", not_found: "नहीं मिला", cannot_verify: "पुष्टि बाकी",
  high: "उच्च विश्वास", medium: "मध्यम विश्वास", low: "कम विश्वास", none: "उपलब्ध नहीं",
  "user-edited": "आपने बदला", "user-confirmed": "आपने पुष्टि की", text: "पाठ", failed: "विफल", ocr: "OCR",
  "scanned-ocr": "स्कैन OCR", "image-ocr": "फ़ोटो OCR",
  deducted_upfront: "शुरू में कटौती", paid_separately: "अलग से भुगतान", recurring: "हर किस्त के साथ",
  later_oneoff: "बाद में एक बार", unknown: "पता नहीं",
  "KFS proposal number": "KFS प्रस्ताव संख्या", "Sanctioned amount": "स्वीकृत राशि", Tenure: "लोन की अवधि",
  "Repayment instalments (EMI count + amount)": "किस्तों की संख्या और राशि",
  "Interest rate (+ type if shown)": "ब्याज दर और प्रकार",
  "Fee disclosure: Processing fee": "प्रोसेसिंग फ़ीस", "Fee disclosure: Other charges by the lender": "ऋणदाता के अन्य शुल्क",
  "Fee disclosure: Third-party charges collected by the lender": "तीसरे पक्ष को दिए जाने वाले शुल्क",
  "Contingent charges (penal, foreclosure)": "देरी का दंड और समय से पहले लोन बंद करने का शुल्क",
  "APR figure in KFS": "KFS में दर्ज APR", "APR computation sheet": "APR गणना पत्रक",
  "Amortisation schedule": "किस्तवार मूलधन और ब्याज का विवरण",
  "Grievance officer name": "शिकायत अधिकारी का नाम",
  "Grievance contact (email/phone, linked to grievance section)": "शिकायत अनुभाग में ईमेल या फ़ोन",
  "KFS validity period (pre-agreement thinking time)": "KFS की वैधता (समझौते से पहले सोचने का समय)",
  "Recovery agent clause reference": "वसूली एजेंट से जुड़ी शर्त",
  "Cooling-off exit option (digital loans: Board-set, min 1 day)": "डिजिटल लोन से बाहर निकलने की अवधि (कम से कम एक दिन)",
  "Lender name stated (DLA match needs dated snapshot)": "ऋणदाता का नाम और ऐप से संबंध",
};

export const hindi = (key: string) => terms[key] ?? fieldHi[key] ?? key;

const samples: Record<string, string> = {
  A: "शुरुआती फ़ीस", B: "बिना फ़ीस", C: "शिकायत संपर्क नहीं", D: "शुल्क की जानकारी नहीं",
  E: "अधूरी किस्तें", F: "अनियमित किस्तें", G: "A की स्कैन कॉपी", H: "B की फ़ोटो", I: "RBI का आधिकारिक प्रारूप",
};

export function sampleTitle(file: string, t: Translate) {
  const name = file.replace(/\.[^.]+$/, "").replaceAll("_", " ").replace("offer ", "Offer ");
  const id = file.split("_")[1];
  return t(name, samples[id] ? `ऑफ़र ${id} · ${samples[id]}` : name);
}

export function summaryHi(summary: string) {
  return Object.entries(terms).reduce((s, [key, value]) =>
    key.length > 8 ? s.replaceAll(key, value) : s, summary)
    .replaceAll("grievance officer", "शिकायत अधिकारी").replaceAll("Annex B", "अनुलग्नक B")
    // Short terms are skipped above to avoid partial-word swaps; translate this one as a whole word.
    .replace(/\bTenure\b/g, terms.Tenure);
}

export function letterHi(proposal: string) {
  return `नमस्ते,

कृपया लोन प्रस्ताव ${proposal} के लिए ये विवरण आधिकारिक ईमेल या लेटरहेड पर लिखित में भेजें।

1. स्वीकृत राशि, मिली राशि और सभी शुल्क (प्रोसेसिंग, बीमा व अन्य) अलग-अलग
2. वार्षिक APR, गणना पत्रक और किस्तवार मूलधन व ब्याज का विवरण
3. पहली किस्त की तारीख और हर किस्त की राशि व तारीख
4. लोन से बाहर निकलने की अवधि और शिकायत अधिकारी का नाम, ईमेल व फ़ोन
5. KFS प्रस्ताव संख्या और उसकी वैधता

सादर,
ऋण लेने वाला व्यक्ति (KFSGuard की मदद से समीक्षा। यह कानूनी सलाह नहीं है।)`;
}

export type Check = { rule: string; status: string; detail: string; source: string; detected?: string; value_state?: string };

// Keep quoted evidence in the source language. Never replace words within a lender's text.
export function checkHi({ rule, status, detail, detected, value_state }: Check) {
  const found = status === "found";
  const evidence = (detected || "").split(" | ").map(part => part
    .replace(/^found: /, "").replace(/^explicitly disclosed as 0/, "स्पष्ट रूप से 0")
    .replace(" (source: ", " (स्रोत · ").replace(/working_days$/, "कार्य दिवस").replace(/calendar_days$/, "कैलेंडर दिन")).join(" · ");
  if (/UNCONFIRMED/.test(detail)) return "AI का सुझाव है। दस्तावेज़ से मिलाकर पुष्टि करें।";
  if (/non-digital/.test(detail)) return "डिजिटल लोन का विकल्प बंद है। यह जाँच लागू नहीं की गई।";
  if (rule.startsWith("Fee disclosure")) {
    if (value_state === "missing") return "शुल्क का उल्लेख नहीं मिला। स्पष्ट रूप से लिखा 0 भी मान्य है। जानकारी न मिलना उल्लंघन का प्रमाण नहीं है।";
    if (!found) return `भुगतान कब होना है, इसकी पुष्टि करें। ${evidence}`;
    const words: Record<string, string> = { "deducted upfront": "deducted_upfront", "paid separately at signing": "paid_separately",
      "recurring with each EMI": "recurring", "charged later (one-off)": "later_oneoff" };
    const timing = words[detail.match(/\(payment: (.+)\)$/)?.[1] || ""];
    return timing ? `${hindi(timing)} · ${evidence}` : evidence;
  }
  if (rule.startsWith("Repayment")) {
    if (/rows/.test(detail)) return `${/read from/.test(detail) ? "दस्तावेज़ में मिली" : "आपकी दर्ज की गई"} भुगतान तालिका · ${detail.match(/\d+/)?.[0]} पंक्तियाँ।`;
    if (!found) return status === "cannot_verify" ? "तालिका पढ़ी नहीं जा सकी। किस्तें खुद दर्ज करें।" : "राशि और किस्तों की संख्या दोनों चाहिए। तारीख सहित तालिका माँगें।";
  }
  if (rule.startsWith("APR computation") && found) return "APR गणना पत्रक दस्तावेज़ में शामिल है। KFSGuard ने APR अलग से निकाला है; दोनों को मिलाएँ।";
  if (rule.startsWith("Contingent")) return found
    ? `${(detected || "").replace("Penal charges:", "देरी का दंड:").replace("Foreclosure charges:", "समय से पहले बंद करने का शुल्क:")} · ये APR में शामिल नहीं हैं; केवल किस्त में देरी या लोन जल्दी बंद करने पर लगते हैं।`
    : "देरी का दंड और समय से पहले लोन बंद करने का शुल्क नहीं मिला। ऋणदाता से लिखित में पूछें। जानकारी न मिलना उल्लंघन का प्रमाण नहीं है।";
  if (rule.startsWith("APR computation")) return "केवल APR लिखा होना गणना पत्रक का प्रमाण नहीं है। गणना पत्रक और किस्तों की तालिका माँगें और परिणाम मिलाएँ।";
  if (rule.startsWith("Amortisation")) return found ? "दस्तावेज़ की तालिका से APR निकाला गया। इसे समझौते से मिलाएँ।" : "पूरी तालिका की पुष्टि नहीं हुई। तारीख सहित सभी किस्तों का विवरण माँगें।";
  if (rule.startsWith("Recovery")) return "इस शर्त की पुष्टि के लिए पूरा लोन समझौता चाहिए।";
  if (rule.startsWith("Grievance contact") && !found && detected) return `${detected} शिकायत अनुभाग से जुड़ा नहीं है। अधिकारी का संपर्क माँगें।`;
  if (rule.startsWith("KFS validity")) {
    if (found) return `${evidence} · दर्ज अवधि न्यूनतम शर्त पूरी करती है।`;
    if (/below minimum/.test(detail)) return `${evidence} · अवधि न्यूनतम से कम लगती है। लिखित पुष्टि माँगें।`;
    return "लोन की अवधि और वैधता के कार्य दिवसों की पुष्टि करें। कैलेंडर दिन और कार्य दिवस अलग हो सकते हैं।";
  }
  if (rule.startsWith("Cooling")) return found ? `${parseFloat(evidence)} दिन · न्यूनतम अवधि पूरी होती है। बाहर निकलने की वास्तविक प्रक्रिया की पुष्टि करें।` : "अवधि की पुष्टि नहीं हुई या यह एक दिन से कम है। ऋणदाता से लिखित में पूछें।";
  if (rule.startsWith("Lender") && found) return `${evidence} · ऐप की सूची में होना RBI की मंज़ूरी नहीं है।`;
  return found ? evidence : "दस्तावेज़ में नहीं मिला। ऋणदाता से लिखित में पूछें।";
}

