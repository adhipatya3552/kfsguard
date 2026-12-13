import type { Check } from "./language";

export type FVal = { value: any; raw?: any; evidence?: string | null; page?: number | null; confidence?: string; status?: string; needs_review?: boolean; edited?: boolean; confirmed?: boolean; unconfirmed?: boolean; timing?: string; source?: string | null; ocr_conf?: number; disbursal_date?: string | null; ambiguous_rows?: string[] };
export type Fields = Record<string, FVal>;
export type Calc = { nominal_apr_pct: number; effective_apr_pct: number; total_repayable: number; apr_difference_pp?: number; scope?: string; method?: string; schedule_rows?: number; emi_total_minus_net: number; schedule_payments?: { when: string; amount: number; kind: string }[] };


type PageInfo = { page: number; mode: string; ocr_conf?: number };
type ReadDocument = (file: Blob, name: string) => Promise<(PageInfo & {text: string})[]>;
export type Analysis = {
  fields: Fields; calculation: Calc | null; calculation_error?: string; calculation_warning?: string;
  disclosures: Check[]; explanation_en: string; explanation_hi: string; clarification_letter: string;
  pages: PageInfo[]; ocr_warning?: string; ai_label?: string;
};

declare global {
  interface Window {
    initKfsReader: () => Promise<ReadDocument>;
    pdfMake: {
      createPdf: (document: object, layouts: object, fonts: object, files: object) => {
        getBlob: (callback: (blob: Blob) => void) => void;
      };
    };
  }
}

function script(name: string) {
  return new Promise<void>((resolve, reject) => {
    const tag = document.createElement("script");
    if (name.endsWith(".mjs")) tag.type = "module";
    tag.src = "/kfs/" + name;
    tag.onload = () => resolve();
    tag.onerror = () => reject(new Error("Could not load " + name));
    document.head.appendChild(tag);
  });
}

async function asset(name: string) {
  const response = await fetch("/kfs/" + name);
  if (!response.ok) throw new Error("Could not load " + name);
  return response;
}

function startEngine() {
  const worker = new Worker("/kfs/engine.js");
  const jobs = new Map<number, { resolve: (result: Analysis) => void; reject: (reason: Error) => void }>();
  let sequence = 0;
  let crashed = false;
  const evaluate = (payload: object) => new Promise<Analysis>((resolve, reject) => {
    if (crashed) return reject(new Error("Reload the page to restart local analysis."));
    const id = ++sequence;
    jobs.set(id, { resolve, reject });
    worker.postMessage({ id, payload });
  });
  return new Promise<typeof evaluate>((resolve, reject) => {
    worker.onerror = () => {
      crashed = true;
      const failure = new Error("Reload the page to restart local analysis.");
      reject(failure);
      jobs.forEach(job => job.reject(failure));
      jobs.clear();
    };
    worker.onmessage = ({ data }) => {
      if (data.ready) return resolve(evaluate);
      const job = jobs.get(data.id);
      if (!job) return reject(new Error(data.error));
      jobs.delete(data.id);
      if (data.error) job.reject(new Error(data.error));
      else job.resolve(data.result);
    };
  });
}

async function prepare() {
  const [evaluate, read, samples, font] = await Promise.all([
    startEngine(),
    Promise.all([script("tesseract.min.js"), script("reader.mjs")]).then(() => window.initKfsReader()),
    asset("samples.json").then(r => r.json() as Promise<Record<string, string>>),
    asset("Mukta-Regular.ttf").then(r => r.arrayBuffer()).then(buffer => {
      const bytes = new Uint8Array(buffer);
      let raw = "";
      for (let i = 0; i < bytes.length; i += 8192) raw += String.fromCharCode(...bytes.subarray(i, i + 8192));
      return btoa(raw);
    }),
    script("pdfmake.min.js"),
    document.fonts.load("400 16px Mukta", "हिंदी"),
    document.fonts.load("600 16px Mukta", "हिंदी"),
  ]);
  if (!window.pdfMake?.createPdf) throw new Error("Report tools failed to load.");
  return {
    evaluate, font, names: Object.keys(samples),
    sample(name: string) {
      const bytes = Uint8Array.from(atob(samples[name]), c => c.charCodeAt(0));
      return new Blob([bytes], { type: name.endsWith(".pdf") ? "application/pdf" : "image/jpeg" });
    },
    async analyze(file: Blob, name: string, digital: boolean) {
      return evaluate({ pages: await read(file, name), is_digital_loan: digital });
    },
  };
}

// Hold the initialized tools and synthetic fixtures in memory for this tab.
let runtime: ReturnType<typeof prepare> | undefined;
export function localTools() {
  return runtime ??= prepare();
}
