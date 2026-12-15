import { getDocument, GlobalWorkerOptions, PDFWorker } from "./pdf.min.mjs";

GlobalWorkerOptions.workerSrc = "/kfs/pdf.worker.min.mjs";
const pdfWorker = new PDFWorker();
const maxPixels = 10_000_000;

window.initKfsReader = async function initReader() {
  await pdfWorker.promise;
  const ocr = await window.Tesseract.createWorker(["eng", "hin"], 1, {
    workerPath: "/kfs/worker.min.js",
    workerBlobURL: false,
    corePath: "/kfs",
    langPath: "/kfs",
    cacheMethod: "none",
    errorHandler: () => {},
  });
  await ocr.reinitialize("eng");
  return (file, name) => readDocument(ocr, file, name);
};

function canvasFor(width, height, preferredScale) {
  const scale = Math.min(preferredScale, Math.sqrt(maxPixels / (width * height)), 8192 / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  return { canvas, scale };
}

function orient(image, angle) {
  const sideways = angle % 180 !== 0;
  const width = sideways ? image.height : image.width;
  const height = sideways ? image.width : image.height;
  const { canvas } = canvasFor(width, height, Math.max(1, 1800 / width));
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "white";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.rotate(angle * Math.PI / 180);
  ctx.imageSmoothingQuality = "high";
  const w = sideways ? canvas.height : canvas.width;
  const h = sideways ? canvas.width : canvas.height;
  ctx.drawImage(image, -w / 2, -h / 2, w, h);
  return canvas;
}

async function recognize(ocr, image, page, mode) {
  let best;
  // A sideways or upside-down scan can yield confident gibberish. Prefer
  // readable loan labels, and never infer or rewrite a digit from them.
  async function attempt(angle) {
    const canvas = orient(image, angle);
    try {
      const { data } = await ocr.recognize(canvas);
      const text = data.text.trim();
      const labels = text.match(/\b(?:loan|interest|EMI|APR|disbursed|amount|charges)\b|ऋण|किस्त|ब्याज|राशि/gi);
      const score = (labels?.length || 0) * 10 + (text.length >= 30 ? data.confidence : 0);
      if (!best || score > best.score) best = { text, score, angle, confidence: data.confidence };
    } finally {
      canvas.width = 0;
    }
  }
  for (const angle of [0, 90, 270, 180]) {
    await attempt(angle);
    if (best.score >= 100) break;
  }
  if (best.score < 100) {
    await ocr.reinitialize(["hin", "eng"]);
    try {
      for (const angle of new Set([best.angle, 0, 90, 270, 180])) {
        await attempt(angle);
        if (best.score >= 100) break;
      }
    } finally {
      await ocr.reinitialize("eng");
    }
  }
  if (best.text.length < 5) throw new Error("No readable text. Try a clearer scan.");
  return { page, mode, text: best.text, ocr_conf: best.confidence };
}

// Rebuild lines by position on the page, top to bottom and left to right, as a person reads.
// Lenders often print the figures onto a ready-made KFS form as a separate layer, so in file
// order every value comes after every label; reading by position puts each value beside its label.
// backend/extraction.py (_page_lines) does the same for the optional native service.
export function layoutText(items) {
  const parts = items
    .filter(item => "str" in item && item.str.trim())
    .map(item => ({ str: item.str.trim(), x: item.transform[4], y: item.transform[5], h: Math.abs(item.height) || 8 }))
    .sort((a, b) => b.y - a.y || a.x - b.x);
  const lines = [];
  for (const part of parts) {
    const line = lines[lines.length - 1];
    // Same line when the baselines are within half the taller text: a figure printed onto a form
    // a few points off its label still belongs to that row.
    if (line && Math.abs(line.y - part.y) <= Math.max(2, Math.max(line.h, part.h) * 0.5)) line.parts.push(part);
    else lines.push({ y: part.y, h: part.h, parts: [part] });
  }
  return lines.map(line => {
    // Drop footnote markers: a 1-2 character digit token, much smaller than the line's text and raised.
    const tall = line.parts.reduce((a, b) => (b.h > a.h ? b : a));
    const kept = line.parts.filter(p => !(/^[\d*†‡]{1,2}$/.test(p.str) && p.h <= tall.h * 0.7 && p.y - tall.y >= tall.h * 0.2));
    return kept.sort((a, b) => a.x - b.x).map(p => p.str).join("   ");
  }).filter(Boolean).join("\n");
}

async function readPage(ocr, pdfPage) {
  const page = pdfPage.pageNumber;
  const { items } = await pdfPage.getTextContent();
  const text = layoutText(items);
  if (text.trim().length >= 30) return { page, mode: "text", text };
  const { width, height } = pdfPage.getViewport({ scale: 1 });
  const { canvas, scale } = canvasFor(width, height, 300 / 72);
  try {
    await pdfPage.render({ canvas, viewport: pdfPage.getViewport({ scale }) }).promise;
    return await recognize(ocr, canvas, page, "scanned-ocr");
  } finally {
    canvas.width = 0;
  }
}

async function readDocument(ocr, file, name) {
  if (!file.size) throw new Error("Empty file");
  if (file.size > 10 * 1024 * 1024) throw new Error("File over 10 MB");
  const ext = name.toLowerCase().split(".").pop();
  const signature = { pdf: "%PDF", png: "\x89PNG", jpg: "\xff\xd8", jpeg: "\xff\xd8" }[ext];
  if (typeof signature !== "string") throw new Error("Only PDF/JPG/JPEG/PNG supported");
  const bytes = new Uint8Array(await file.arrayBuffer());
  if (!String.fromCharCode(...bytes.slice(0, 4)).startsWith(signature))
    throw new Error("File content does not match its type (extension spoof rejected)");
  if (ext !== "pdf") {
    const image = await createImageBitmap(file);
    try {
      return [await recognize(ocr, image, 1, "image-ocr")];
    } finally {
      image.close();
    }
  }
  const task = getDocument({
    data: bytes, worker: pdfWorker, isEvalSupported: false, useWasm: false,
    useWorkerFetch: false, useSystemFonts: true, stopAtErrors: true,
  });
  try {
    const pdf = await task.promise;
    if (!pdf.numPages || pdf.numPages > 30) throw new Error("Select a PDF with 1 to 30 pages.");
    const pages = [];
    for (let n = 1; n <= pdf.numPages; n++) {
      try {
        const page = await pdf.getPage(n);
        pages.push(await readPage(ocr, page));
        page.cleanup();
      } catch {
        pages.push({ page: n, mode: "failed", text: "" });
      }
    }
    if (pages.map(p => p.text).join("").trim().length < 30)
      throw new Error("No extractable text. Try a clearer scan or a text PDF.");
    return pages;
  } finally {
    await task.destroy();
  }
}
