// Zeichnungsvergleich im Browser: beide PDF-Seiten mit pdf.js gleich fein rastern, Texte mit Lage lesen, dann die reinen
// Rechenschritte aus zeichnungsvergleich.js anwenden. Ergebnis für RevisionVergleichDialog.vue.
import { pdfjs } from './pdf.js';
import { tinte, verschiebung, verschieben, unterschied, bereiche, textAbgleich, zusammenfuehren, pixelIn } from './zeichnungsvergleich.js';

const DPI = 150; // reicht für Maße und Toleranzen (Strich ±2 Pixel = ±0,34 mm)
const MAX_PIXEL = 9e6; // große Blätter (A0) etwas gröber, damit der Speicher reicht

async function dokument(url) {
  const r = await fetch(url, { credentials: 'same-origin' });
  if (!r.ok) throw new Error(`Die Zeichnung ließ sich nicht laden (${r.status}).`);
  const aufgabe = pdfjs.getDocument({ isEvalSupported: false, data: new Uint8Array(await r.arrayBuffer()) });
  const doc = await aufgabe.promise;
  return { doc, aufgabe };
}

// Seite rastern: { breite, hoehe, maske, texte (in Pixeln), skala }
async function rastern(doc, nr, skala) {
  const seite = await doc.getPage(Math.min(nr, doc.numPages));
  const vp = seite.getViewport({ scale: skala });
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(vp.width);
  canvas.height = Math.round(vp.height);
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  await seite.render({ canvasContext: ctx, viewport: vp }).promise;
  const maske = tinte(ctx.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height);
  const inhalt = await seite.getTextContent();
  const texte = [];
  for (const it of inhalt.items) {
    const text = (it.str ?? '').replace(/\s+/g, ' ').trim();
    if (!text) continue;
    const t = pdfjs.Util.transform(vp.transform, it.transform);
    const h = Math.hypot(t[2], t[3]) || 8;
    const b = Math.max((it.width || h * text.length * 0.5) * skala, h * 0.5);
    // gedrehter Text (senkrechte Maße): Kasten um den Anfangspunkt reicht für die Zuordnung
    const senkrecht = Math.abs(t[1]) > Math.abs(t[0]);
    texte.push(senkrecht ? { text, x: t[4] - h, y: t[5] - b, b: h, h: b } : { text, x: t[4], y: t[5] - h, b, h });
  }
  canvas.width = 0; // Speicher freigeben
  return { breite: Math.round(vp.width), hoehe: Math.round(vp.height), maske, texte, seiten: doc.numPages };
}

// Auf gemeinsame Größe bringen (die neue Seite gibt sie vor; was übersteht, fällt weg, was fehlt, bleibt leer)
function angleichen(s, breite, hoehe) {
  if (s.breite === breite && s.hoehe === hoehe) return s.maske;
  const m = new Uint8Array(breite * hoehe);
  for (let y = 0; y < Math.min(hoehe, s.hoehe); y++) for (let x = 0; x < Math.min(breite, s.breite); x++) m[y * breite + x] = s.maske[y * s.breite + x];
  return m;
}

// Vergleich einer Seite. Ergebnis: { breite, hoehe, dx, dy, neu, alt, entfallen, hinzu, bereiche, seiten, texteNeu }
export async function zeichnungenVergleichen(altUrl, neuUrl, { seite = 1, toleranz = 2 } = {}) {
  const [{ doc: da, aufgabe: aa }, { doc: dn, aufgabe: an }] = await Promise.all([dokument(altUrl), dokument(neuUrl)]);
  try {
    const p = await dn.getPage(Math.min(seite, dn.numPages));
    const vp = p.getViewport({ scale: DPI / 72 });
    const skala = (DPI / 72) * Math.min(1, Math.sqrt(MAX_PIXEL / (vp.width * vp.height)));
    const [a, n] = await Promise.all([rastern(da, seite, skala), rastern(dn, seite, skala)]);
    const { breite, hoehe } = n;
    const altMaske = angleichen(a, breite, hoehe);
    const v = verschiebung(altMaske, n.maske, breite, hoehe, { max: Math.round(skala * 20) }); // bis 20 pt (7 mm) Versatz
    const alt = verschieben(altMaske, breite, hoehe, v.dx, v.dy);
    const u = unterschied(alt, n.maske, breite, hoehe, toleranz);
    const kaesten = bereiche([u.entfallen, u.hinzu], breite, hoehe, { zelle: Math.round(skala * 4), abstand: 2, minPixel: 10 });
    const texteAlt = a.texte.map((t) => ({ ...t, x: t.x + v.dx, y: t.y + v.dy }));
    const aenderungen = textAbgleich(texteAlt, n.texte, { naehe: skala * 3 });
    const liste = zusammenfuehren(kaesten, aenderungen, { rand: skala * 2 }).map((k, i) => ({
      ...k, nr: i + 1, rot: pixelIn(u.entfallen, breite, k), gruen: pixelIn(u.hinzu, breite, k),
    }));
    return {
      breite, hoehe, dx: v.dx, dy: v.dy, skala, neu: n.maske, alt, entfallen: u.entfallen, hinzu: u.hinzu, bereiche: liste,
      seiten: Math.max(a.seiten, n.seiten), texteNeu: n.texte,
    };
  } finally {
    aa.destroy();
    an.destroy();
  }
}

// Bild des Vergleichs: Unverändertes blass, entfallen rot, neu grün. modus: 'beide' | 'neu' | 'alt'
export function vergleichsbild(e, modus = 'beide') {
  const bild = new ImageData(e.breite, e.hoehe);
  const d = bild.data;
  for (let i = 0, p = 0; i < e.neu.length; i++, p += 4) {
    let r = 255, g = 255, b = 255;
    if (modus === 'neu') { if (e.neu[i]) { r = g = b = 30; } }
    else if (modus === 'alt') { if (e.alt[i]) { r = g = b = 30; } }
    else if (e.entfallen[i]) { r = 220; g = 38; b = 38; }
    else if (e.hinzu[i]) { r = 22; g = 163; b = 74; }
    else if (e.neu[i]) { r = g = b = 175; }
    d[p] = r; d[p + 1] = g; d[p + 2] = b; d[p + 3] = 255;
  }
  return bild;
}

// Stellen mit dem Revisionsbuchstaben (Kreise wie Ⓑ an geänderten Maßen): einzelne Zeichen gleich der neuen Revision
export function revisionsKennzeichen(texte, revision) {
  const r = String(revision ?? '').trim().toUpperCase();
  if (!r || r.length > 2) return [];
  return texte.filter((t) => t.text.trim().toUpperCase() === r);
}
