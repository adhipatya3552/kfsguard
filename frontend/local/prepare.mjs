// Assemble a same-origin runtime before Next starts. A frontend-only checkout
// (including a Vercel upload from frontend/) uses the last synced snapshot.
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { gzipSync, gunzipSync } from "node:zlib";

const out = "public/kfs";
mkdirSync(out, { recursive: true });
const copy = (from, name = from.split("/").pop()) => copyFileSync(from, out + "/" + name);
for (const file of ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"])
  copy("node_modules/pyodide/" + file);
for (const file of ["pdf.min.mjs", "pdf.worker.min.mjs"])
  copy("node_modules/pdfjs-dist/build/" + file);
for (const file of ["tesseract.min.js", "worker.min.js"])
  copy("node_modules/tesseract.js/dist/" + file);
for (const variant of ["", "simd-"])
  copy("node_modules/tesseract.js-core/tesseract-core-" + variant + "lstm.wasm.js");
for (const lang of ["eng", "hin"])
  copy("node_modules/@tesseract.js-data/" + lang + "/4.0.0_best_int/" + lang + ".traineddata.gz");
copy("node_modules/pdfmake/build/pdfmake.min.js");
for (const file of ["reader.mjs", "engine.js", "bridge.py", "Mukta-Regular.ttf", "OFL.txt"])
  copy("local/" + file);

// Only distribute the explicit synthetic fixtures. Never sweep an upload folder.
const offers = [
  "offer_A_fee_heavy.pdf", "offer_B_zero_fee.pdf", "offer_C_missing_grievance.pdf",
  "offer_D_missing_charges.pdf", "offer_E_incomplete_schedule.pdf", "offer_F_irregular_schedule.pdf",
  "offer_G_scanned_copy_of_A.pdf", "offer_H_phone_photo_of_B.jpg", "offer_I_RBI_format.pdf",
];
const snapshot = "local/standalone.json.gz";
let bundle;
if (existsSync("../backend")) {
  const modules = ["finance", "disclosure", "explain", "extraction", "analysis"];
  const source = Object.fromEntries(modules.map(name => [
    name, readFileSync("../backend/" + name + ".py", "utf8").replaceAll("\r\n", "\n"),
  ]));
  const samples = Object.fromEntries(offers.map(name => [
    name, readFileSync("../backend/samples/" + name).toString("base64"),
  ]));
  bundle = { source, samples };
  const json = JSON.stringify(bundle);
  if (!existsSync(snapshot) || gunzipSync(readFileSync(snapshot)).toString() !== json)
    writeFileSync(snapshot, gzipSync(json));
} else {
  bundle = JSON.parse(gunzipSync(readFileSync(snapshot)));
}
writeFileSync(out + "/engine.json", JSON.stringify(bundle.source));
writeFileSync(out + "/samples.json", JSON.stringify(bundle.samples));
