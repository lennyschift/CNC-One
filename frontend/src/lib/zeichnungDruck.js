// Zeichnung mit den Notizen und Markierungen aus der Zeichnungsansicht als PDF zum Drucken: Sie werden als eigene Ebene
// auf eine Kopie gelegt, das Original bleibt unverändert. pdf-lib ist groß, daher diese Datei nur bei Bedarf laden.
import { BlendMode, LineCapStyle, LineJoinStyle, PDFDocument, StandardFonts, closePath, degrees, fill, lineTo, moveTo, popGraphicsState, pushGraphicsState, rgb, setFillingRgbColor, setLineCap, setLineJoin, setLineWidth, setStrokingRgbColor, stroke } from 'pdf-lib';

const FARBEN = { rot: [0xdc, 0x26, 0x26], gelb: [0xfa, 0xcc, 0x15], gruen: [0x16, 0xa3, 0x4a], blau: [0x25, 0x63, 0xeb] };
const farbe = (f) => (FARBEN[f] ?? FARBEN.rot).map((v) => v / 255);

// Punkt der Anzeige (Ursprung oben links) → Punkt im PDF; kasten = sichtbarer Bereich { x, y, w, h }, r = Drehung der Seite
export function inPdf({ x, y, w, h }, r, u, v) {
  if (r === 90) return [x + v, y + u];
  if (r === 180) return [x + w - u, y + v];
  if (r === 270) return [x + w - v, y + h - u];
  return [x + u, y + h - v];
}

// Die Standardschrift kennt nicht alle Zeichen: übliche ersetzen, unbekannte als „?“
const ERSATZ = { '⌀': 'Ø', '∅': 'Ø', '≤': '<=', '≥': '>=', '−': '-', '→': '->', '✓': 'x', '\t': ' ' };
export const druckText = (s, zeichen) => [...s].map((c) => ERSATZ[c] ?? c).join('').replace(/./gu, (c) => (zeichen.has(c.codePointAt(0)) ? c : '?'));

function sichtbar(seite) {
  const m = seite.getMediaBox();
  const c = seite.getCropBox();
  const x = Math.max(m.x, c.x);
  const y = Math.max(m.y, c.y);
  const w = Math.min(m.x + m.width, c.x + c.width) - x;
  const h = Math.min(m.y + m.height, c.y + c.height) - y;
  return w > 0 && h > 0 ? { x, y, w, h } : { x: m.x, y: m.y, w: m.width, h: m.height };
}

/** bytes der PDF + { markierungen, drehung } wie in der Zeichnungsansicht → bytes der PDF zum Drucken */
export async function mitNotizen(bytes, { markierungen = [], drehung = 0 } = {}) {
  let doc;
  try {
    doc = await PDFDocument.load(bytes, { updateMetadata: false });
  } catch (e) {
    throw new Error(/encrypt/i.test(e?.message ?? '') ? 'Die PDF ist geschützt: Notizen lassen sich nicht hineindrucken. Das Original lässt sich drucken.' : 'Die Notizen ließen sich nicht in die PDF übernehmen. Das Original lässt sich drucken.');
  }
  const font = markierungen.some((m) => m.typ === 'notiz') ? await doc.embedFont(StandardFonts.HelveticaBold) : null;
  const zeichen = font ? new Set(font.getCharacterSet()) : null;
  doc.getPages().forEach((seite, i) => {
    const r = ((seite.getRotation().angle % 360) + 360) % 360;
    const k = sichtbar(seite);
    const [b, h] = r % 180 ? [k.h, k.w] : [k.w, k.h]; // Maße der Anzeige
    const punkt = (x, y) => inPdf(k, r, x * b, y * h);
    const dick = Math.max(b, h) * 0.0024;
    const schrift = Math.max(b, h) * 0.015;
    const rechteck = (x, y, br, ho) => {
      const [x1, y1] = punkt(x, y);
      const [x2, y2] = punkt(x + br, y + ho);
      return { x: Math.min(x1, x2), y: Math.min(y1, y2), width: Math.abs(x2 - x1), height: Math.abs(y2 - y1) };
    };
    const linie = (punkte, f) => seite.pushOperators(pushGraphicsState(), setStrokingRgbColor(...farbe(f)), setLineWidth(dick), setLineCap(LineCapStyle.Round), setLineJoin(LineJoinStyle.Round), ...punkte.map(([x, y], j) => (j ? lineTo(x, y) : moveTo(x, y))), stroke(), popGraphicsState());
    for (const m of markierungen.filter((x) => (x.seite || 1) === i + 1)) {
      if (m.typ === 'marker') seite.drawRectangle({ ...rechteck(m.x, m.y, m.b, m.h), color: rgb(...farbe(m.farbe)), opacity: 0.35, blendMode: BlendMode.Multiply });
      else if (m.typ === 'rahmen') seite.drawRectangle({ ...rechteck(m.x, m.y, m.b, m.h), borderColor: rgb(...farbe(m.farbe)), borderWidth: dick });
      else if (m.typ === 'freihand') linie(m.punkte.map(([x, y]) => punkt(x, y)), m.farbe);
      else if (m.typ === 'pfeil') {
        const [ax, ay] = punkt(m.x1, m.y1);
        const [zx, zy] = punkt(m.x2, m.y2);
        const l = Math.hypot(zx - ax, zy - ay) || 1;
        const [ex, ey] = [(zx - ax) / l, (zy - ay) / l];
        const [fx, fy] = [zx - ex * dick * 5, zy - ey * dick * 5]; // Fuß der Spitze
        linie([[ax, ay], [fx, fy]], m.farbe);
        seite.pushOperators(pushGraphicsState(), setFillingRgbColor(...farbe(m.farbe)), moveTo(zx, zy), lineTo(fx - ey * dick * 2.5, fy + ex * dick * 2.5), lineTo(fx + ey * dick * 2.5, fy - ex * dick * 2.5), closePath(), fill(), popGraphicsState());
      } else if (m.typ === 'notiz') {
        const zeilen = String(m.text ?? '').split('\n').map((z) => druckText(z, zeichen));
        const breite = Math.max(...zeilen.map((z) => font.widthOfTextAtSize(z, schrift)));
        const rand = schrift * 0.2;
        seite.drawRectangle({ ...rechteck(m.x - rand / b, m.y - rand / h, (breite + 2 * rand) / b, (zeilen.length * schrift * 1.2 + rand) / h), color: rgb(1, 1, 1), opacity: 0.8 });
        zeilen.forEach((z, j) => {
          const [x, y] = inPdf(k, r, m.x * b, m.y * h + schrift * (0.8 + j * 1.2));
          seite.drawText(z, { x, y, size: schrift, font, color: rgb(...farbe(m.farbe)), rotate: degrees(r) });
        });
      }
    }
    if (drehung) seite.setRotation(degrees((r + drehung) % 360));
  });
  return doc.save();
}
