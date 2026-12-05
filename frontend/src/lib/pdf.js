// pdf.js einmal laden und für Ansicht und Erkennung teilen. Der Worker wird als .js gebündelt (nginx liefert .mjs nicht als JavaScript aus).
import * as pdfjs from 'pdfjs-dist';
import PdfWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?worker';
import { textAusSeite } from './zeichnungText.js';

pdfjs.GlobalWorkerOptions.workerPort ??= new PdfWorker();

export { pdfjs };

// Text der ersten Seite einer Zeichnung mit Lage (für die Erkennung der Schriftfeld-Angaben)
export async function zeichnungLesen(url) {
  const aufgabe = pdfjs.getDocument({ isEvalSupported: false, url, withCredentials: true });
  try {
    const doc = await aufgabe.promise;
    const page = await doc.getPage(1);
    const seite = await textAusSeite(page);
    // Tabellenlinien des Schriftfelds für die Zellen-Erkennung (Stichwort → Wert in seiner Zelle); ohne sie gilt die Nachbarsuche
    try {
      const [{ linienDerSeite }, { browserRenderer }, { ohneSchrift }] = await Promise.all([import('./schwaerzen/linienSeite'), import('./schwaerzen/browserRenderer'), import('./schwaerzen/zellen')]);
      const vp = page.getViewport({ scale: 1 });
      const schrift = seite.elemente.map((e) => ({ x0: e.x * vp.width, y0: e.y * vp.height, x1: (e.x + e.b) * vp.width, y1: (e.y + e.h) * vp.height }));
      seite.linien = ohneSchrift(await linienDerSeite(page, browserRenderer), schrift);
      seite.breite = vp.width;
      seite.hoehe = vp.height;
    } catch { /* ohne Linien */ }
    return seite;
  } finally {
    aufgabe.destroy();
  }
}
