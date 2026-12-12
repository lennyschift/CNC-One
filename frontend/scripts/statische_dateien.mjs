// Dateien, die der Browser zur Laufzeit nachlädt, aus node_modules nach public kopieren. Vite legt sie beim Bauen
// unverändert ins Ausgabeverzeichnis (/assets/cnc_one/frontend/…), es geht nichts an fremde Server.
//  - ocr/: Texterkennung (tesseract.js): Worker, WASM-Kern, Sprachdaten Deutsch und Englisch. Geladen erst, wenn eine
//    Bestellung ein Scan ohne Text ist (lib/ocr.js).
//  - pdfjs-wasm/: Dekoder von pdf.js für gescannte PDFs (CCITT/JBIG2, JPEG 2000, Farbprofile), siehe lib/pdf.js.
import { copyFileSync, mkdirSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const wurzel = join(dirname(fileURLToPath(import.meta.url)), "..");
const nm = join(wurzel, "node_modules");
const ziel = join(wurzel, "public", "ocr");
mkdirSync(ziel, { recursive: true });
const dateien = [
  ["tesseract.js/dist/worker.min.js", "worker.min.js"],
  ["tesseract.js-core/tesseract-core-lstm.wasm.js", "tesseract-core-lstm.wasm.js"],
  ["tesseract.js-core/tesseract-core-simd-lstm.wasm.js", "tesseract-core-simd-lstm.wasm.js"],
  ["@tesseract.js-data/deu/4.0.0_best_int/deu.traineddata.gz", "deu.traineddata.gz"],
  ["@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz", "eng.traineddata.gz"],
];
for (const [von, nach] of dateien) copyFileSync(join(nm, von), join(ziel, nach));

const pdfQuelle = join(nm, "pdfjs-dist", "wasm");
const pdfZiel = join(wurzel, "public", "pdfjs-wasm");
mkdirSync(pdfZiel, { recursive: true });
for (const f of readdirSync(pdfQuelle)) if (!f.startsWith("LICENSE")) copyFileSync(join(pdfQuelle, f), join(pdfZiel, f));
