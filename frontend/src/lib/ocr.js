// Texterkennung (OCR) für eingescannte PDFs ohne Text, z. B. eine Bestellung vom Kopierer. Läuft im Browser mit
// tesseract.js. Worker, WASM-Kern und Sprachdaten (Deutsch, Englisch) liefert CNC One selbst aus (public/ocr, siehe
// scripts/statische_dateien.mjs), es geht nichts an fremde Server. Das Ergebnis hat dieselbe Form wie textAusSeite
// (zeichnungText.js): { breite, hoehe, elemente: [{ text, x, y, b, h }] } mit Lage 0 bis 1, Ursprung oben links.
// Die Bestellerkennung (bestellung.js) arbeitet damit unverändert weiter.

// Unter so vielen Textstücken gilt eine Seite als Scan (ein Kopierer setzt höchstens einen Stempel o. ä. als Text)
export const SCAN_GRENZE = 5;
export const istScan = (seiten) => (seiten ?? []).length > 0
  && (seiten ?? []).reduce((n, s) => n + (s?.elemente?.length ?? 0), 0) < SCAN_GRENZE;

// Wörter mit wenig Sicherheit oder ohne Buchstaben/Ziffern sind meist Flecken, Linien oder Schatten im Scan
const MIN_SICHERHEIT = 30;
const sinnvoll = (t) => /[\p{L}\p{N}]/u.test(t);
const runden = (v) => Math.round(v * 10000) / 10000;

// Ergebnis von tesseract (blocks → paragraphs → lines → words, Lage in Pixeln) → Textstücke wie aus dem PDF-Text.
// Alle Wörter einer erkannten Zeile bekommen deren Oberkante und Höhe. So landen sie in zeilenAus in derselben
// Zeile, auch wenn Buchstaben mit und ohne Oberlänge gemischt sind. Als Schrifthöhe gilt 3/4 der Zeilenhöhe,
// weil die Zeile Unterlängen mitzählt.
export function elementeAusOcr(blocks, breite, hoehe) {
  const elemente = [];
  if (!(breite > 0) || !(hoehe > 0)) return elemente;
  for (const block of blocks ?? []) {
    for (const absatz of block?.paragraphs ?? []) {
      for (const zeile of absatz?.lines ?? []) {
        const zb = zeile?.bbox;
        if (!zb) continue;
        const h = Math.max(1, (zb.y1 - zb.y0) * 0.75);
        for (const w of zeile.words ?? []) {
          const text = String(w?.text ?? '').replace(/\s+/g, ' ').trim();
          if (!text || !sinnvoll(text) || (w.confidence ?? 100) < MIN_SICHERHEIT || !w.bbox) continue;
          elemente.push({
            text,
            x: runden(w.bbox.x0 / breite),
            y: runden(zb.y0 / hoehe),
            b: runden(Math.max(1, w.bbox.x1 - w.bbox.x0) / breite),
            h: runden(h / hoehe),
          });
        }
      }
    }
  }
  return elemente;
}

// Auflösung für die Erkennung: 300 dpi lesen Scans vom Kopierer sicher, mehr kostet nur Zeit
const DPI = 300;

// Ein Worker für mehrere Seiten. tesseract.js wird erst hier geladen, also nur, wenn ein Scan kommt.
export async function ocrStarten() {
  const { createWorker } = await import('tesseract.js');
  const basis = `${import.meta.env.BASE_URL ?? '/'}ocr/`;
  const worker = await createWorker(['deu', 'eng'], 1, {
    workerPath: `${basis}worker.min.js`,
    corePath: basis,
    langPath: basis.replace(/\/$/, ''),
    workerBlobURL: false,
    gzip: true,
  });
  return {
    // eine Seite aus pdf.js: als Bild zeichnen und lesen
    async seite(seite) {
      const vp = seite.getViewport({ scale: DPI / 72 });
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(vp.width);
      canvas.height = Math.round(vp.height);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#fff';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      await seite.render({ canvasContext: ctx, viewport: vp }).promise;
      const { data } = await worker.recognize(canvas, {}, { blocks: true });
      const vp1 = seite.getViewport({ scale: 1 });
      const ergebnis = { breite: Math.round(vp1.width), hoehe: Math.round(vp1.height), elemente: elementeAusOcr(data.blocks, canvas.width, canvas.height) };
      canvas.width = canvas.height = 0;
      return ergebnis;
    },
    beenden: () => worker.terminate(),
  };
}
