// pdf.js einmal laden und für Ansicht und Erkennung teilen. Der Worker wird als .js gebündelt (nginx liefert .mjs nicht als JavaScript aus).
import * as pdfjs from 'pdfjs-dist';
import PdfWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?worker';

pdfjs.GlobalWorkerOptions.workerPort ??= new PdfWorker();

export { pdfjs };
