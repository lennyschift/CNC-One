// pdf.js einmal laden und für Ansicht und Erkennung teilen. Der Worker wird als .js gebündelt (nginx liefert .mjs nicht als JavaScript aus).
// Gescannte PDFs (Kopierer: CCITT-/JBIG2-Bilder, JPEG 2000) dekodiert pdf.js mit eigenen WASM-Dateien. Ohne `wasmUrl`
// fehlt beim Anzeigen die Schicht mit der Schrift, die Seite wirkt leer und blass. Die Dateien liefert CNC One selbst
// aus (public/pdfjs-wasm, siehe scripts/statische_dateien.mjs); jeder Aufruf von getDocument bekommt sie.
import * as pdfjsDist from 'pdfjs-dist';
import PdfWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?worker';

pdfjsDist.GlobalWorkerOptions.workerPort ??= new PdfWorker();

const wasmUrl = typeof location === 'undefined' ? undefined : new URL(`${import.meta.env.BASE_URL ?? '/'}pdfjs-wasm/`, location.href).href;
const pdfjs = { ...pdfjsDist, getDocument: (quelle) => pdfjsDist.getDocument(wasmUrl ? { wasmUrl, ...quelle } : quelle) };

export { pdfjs };
