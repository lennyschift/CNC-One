// Schwärzen in CNC One: verbindet den geprüften Kern (pipeline.ts, detect.ts …, übernommen aus dem Schwärz-Werkzeug)
// mit CNC One. Alles läuft im Browser — die Zeichnung verlässt den Rechner nur als fertige, geprüfte Bild-PDF zum
// eigenen Server (api/schwaerzen.py), der sie noch einmal unabhängig prüft.
import { pdfjs } from '../pdf.js';
import { runDetection } from './detect';
import { runRedaction } from './pipeline';
import { browserRenderer } from './browserRenderer';
import { sha256Hex } from './hash';
import { normalizeForMatch } from './sensitive';
import { regelnBereinigen } from './rules';
import { DEFAULT_EXPORT_SETTINGS } from './types';
import { seitenDaten } from './anlernen';
import { detectAnnotations } from './annotations';
import { verkleinerungsStufen } from './verkleinern';
import { wrapCanvas, mindestStrich, strichPx } from './browserRenderer';
import { normToPixelRect, planRenderScale } from './geometry';
import { paintAreas } from './paintAreas';
import { SW_SCHWELLE, helligkeit } from './rasterEncode';
import { parseHexColor } from './types';

export { vorschlaege, regelProbe } from './anlernen';
// Text, Zeilen und Tabellenlinien einer Seite (für Anlernen und Regel-Probe)
export const seitenDatenLaden = (doc, nr) => seitenDaten(doc, nr, browserRenderer);

let zaehler = 0;
export const neueId = () => `b${Date.now().toString(36)}${(zaehler++).toString(36)}`;

// Original holen (als Bytes, für die Prüfsumme) und mit pdf.js öffnen
export async function pdfLaden(url) {
  const r = await fetch(url, { credentials: 'same-origin' });
  if (!r.ok) throw new Error(`Die Zeichnung ließ sich nicht laden (${r.status}).`);
  const bytes = new Uint8Array(await r.arrayBuffer());
  const doc = await pdfjs.getDocument({ isEvalSupported: false, data: bytes.slice() }).promise;
  return { bytes, doc, sha: await sha256Hex(bytes) };
}

export const pdfOeffnen = (bytes) => pdfjs.getDocument({ isEvalSupported: false, data: new Uint8Array(bytes) }).promise;

// Regeln für die Erkennung: Regelsatz (Standard + Kunde) und die Begriffe aus den Stammdaten des Kunden als Stichwörter
export function regelnMitKunde(antwort) {
  const r = regelnBereinigen(antwort?.regeln ?? {});
  const begriffe = antwort?.kundenBegriffe ?? [];
  return { ...r, directKeywords: [...new Set([...r.directKeywords, ...begriffe])] };
}

// Prüfbegriffe für die Nachprüfung der fertigen Datei: Stichwörter, Begriffe des Kunden, Texte aus Stempeln/Feldern
export function pruefBegriffe(regeln, annotationTexts = []) {
  const alle = [...regeln.directKeywords, ...annotationTexts].map((t) => normalizeForMatch(String(t))).filter((t) => t.length >= 2);
  return [...new Set(alle)].slice(0, 300);
}

// Automatische Erkennung: Vorschläge als Bereiche (Lage 0…1 je Seite)
export async function erkennen(doc, regeln, signal) {
  const s = await runDetection({ doc, rules: regeln, signal });
  return {
    bereiche: s.rects.map((r) => ({ ...r, id: neueId(), source: 'auto' })),
    hinweise: s.notes,
    annotationTexts: s.annotationTexts ?? [],
  };
}

// Schwärzen und prüfen: neue PDF nur aus Bildern + Prüfprotokoll (ohne Inhalte)
export async function schwaerzen({ doc, bereiche, begriffe, farbe = 'weiss', art = 'sw', signal, onProgress }) {
  const r = await runRedaction({
    doc,
    rects: bereiche,
    settings: { ...DEFAULT_EXPORT_SETTINGS, fillHex: farbe === 'schwarz' ? '#000000' : '#ffffff', speicherart: art },
    manualTerms: begriffe,
    renderer: browserRenderer,
    openResult: pdfOeffnen,
    fontBytes: null,
    onProgress,
    signal,
  });
  return { bytes: r.bytes, protokoll: r.report };
}

// Nur die Texte aus Stempeln/Feldern (für die Nachprüfung), ohne die ganze Erkennung — schnell
export async function anmerkungsTexte(doc) {
  return (await detectAnnotations(doc)).texts ?? [];
}

// ---- Sofort-Vorschau „so wird verschickt“: dieselbe Malroutine wie beim Speichern (eng ziehen, Tabellenlinien neu
// zeichnen, Füllfarbe) auf ein zwischengespeichertes Bild der Seite — Umschalten und Rahmen verschieben malen nur neu.
const basen = []; // [{ doc, key, canvas, scale, w, h }], höchstens 2 (bei 450 DPI ≈ 160 MB je A3-Seite)
async function basis(doc, nr, scale) {
  const key = `${nr}@${scale.toFixed(3)}`;
  const hit = basen.find((b) => b.doc === doc && b.key === key);
  if (hit) return hit;
  const page = await doc.getPage(nr);
  const vp1 = page.getViewport({ scale: 1 });
  const canvas = document.createElement('canvas');
  const vp = page.getViewport({ scale });
  canvas.width = Math.ceil(vp.width);
  canvas.height = Math.ceil(vp.height);
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  mindestStrich(ctx, strichPx(scale)); // wie beim Speichern
  await page.render({ canvas, viewport: vp }).promise;
  // wie beim Speichern: Linien kräftiger, bevor geschwärzt wird (sonst wirkt das Ergebnis dunkler als die Vorschau)
  if (DEFAULT_EXPORT_SETTINGS.linienStaerken) wrapCanvas(canvas).thicken(Math.max(1, Math.round((scale * 72) / 450)));
  const b = { doc, key, canvas, scale, w: vp1.width, h: vp1.height };
  basen.unshift(b);
  while (basen.length > 2) { const alt = basen.pop(); alt.canvas.width = 0; alt.canvas.height = 0; }
  return b;
}
/** Seite im Hintergrund rendern, damit die Vorschau beim Umschalten sofort da ist. */
export const vorschauVorbereiten = (doc, nr, scale) => basis(doc, nr, scale);
/** Maßstab der Vorschau: dieselbe Auflösung wie die gespeicherte Datei (450 DPI, unabhängig vom Zoom) — damit Linien,
 *  Strichstärke und Graustufen genau gleich aussehen; bei weniger als ~300 DPI gälten dicke Schriftfeldlinien zudem als
 *  „Balken“ und würden nicht nachgezeichnet. Sehr große Blätter werden wie beim Speichern begrenzt. */
export function vorschauMassstab(wPt, hPt) {
  return planRenderScale(wPt, hPt, DEFAULT_EXPORT_SETTINGS.dpi).scale;
}
/** Malt Seite `nr` mit den Bereichen (0…1, `keepLines` je Bereich, Standard an) in die Leinwand `ziel`. */
export async function vorschauMalen(doc, nr, bereiche, { farbe = 'weiss', art = 'farbe', scale, anzeigeBreite = 0 }, ziel) {
  const b = await basis(doc, nr, scale);
  const work = document.createElement('canvas');
  work.width = b.canvas.width;
  work.height = b.canvas.height;
  work.getContext('2d').drawImage(b.canvas, 0, 0);
  const seite = wrapCanvas(work);
  const areas = bereiche.map((r) => normToPixelRect(r, b.w * scale, b.h * scale, work.width, work.height, 1));
  paintAreas(seite, areas, parseHexColor(farbe === 'schwarz' ? '#000000' : '#ffffff'), bereiche.map((r) => r.keepLines ?? true), scale);
  // Vorschau wie die gespeicherte Datei: bei Schwarz-Weiß dieselbe Schwelle, bei Graustufen grau
  if (art !== 'farbe') aufSpeicherart(work, art);
  // angezeigt wird in Bildschirmauflösung (spart Speicher), gerechnet in voller Auflösung
  const f = anzeigeBreite > 0 ? Math.min(1, anzeigeBreite / work.width) : 1;
  ziel.width = Math.round(work.width * f);
  ziel.height = Math.round(work.height * f);
  const klein = stufenweiseVerkleinern(work, ziel.width);
  const zc = ziel.getContext('2d');
  zc.imageSmoothingEnabled = true;
  zc.imageSmoothingQuality = 'high';
  zc.drawImage(klein, 0, 0, ziel.width, ziel.height);
  for (const c of new Set([work, klein])) { c.width = 0; c.height = 0; }
}

// Malt die Seite so, wie sie gespeichert wird (rasterEncode: Schwelle SW_SCHWELLE bzw. Helligkeit)
function aufSpeicherart(canvas, art) {
  const ctx = canvas.getContext('2d');
  const band = Math.max(1, Math.floor(2_000_000 / (canvas.width * 4)));
  for (let y0 = 0; y0 < canvas.height; y0 += band) {
    const h = Math.min(band, canvas.height - y0);
    const bild = ctx.getImageData(0, y0, canvas.width, h);
    const d = bild.data;
    for (let p = 0; p < d.length; p += 4) {
      const a = d[p + 3] / 255;
      const l = helligkeit(d[p] * a + 255 * (1 - a), d[p + 1] * a + 255 * (1 - a), d[p + 2] * a + 255 * (1 - a));
      const v = art === 'sw' ? (l < SW_SCHWELLE ? 0 : 255) : Math.round(l);
      d[p] = d[p + 1] = d[p + 2] = v;
      d[p + 3] = 255;
    }
    ctx.putImageData(bild, 0, y0);
  }
}

function stufenweiseVerkleinern(quelle, zielBreite) {
  let src = quelle;
  for (const w of verkleinerungsStufen(quelle.width, zielBreite)) {
    const c = document.createElement('canvas');
    c.width = w;
    c.height = Math.max(1, Math.round((src.height * w) / src.width));
    const x = c.getContext('2d');
    x.imageSmoothingEnabled = true;
    x.imageSmoothingQuality = 'high';
    x.drawImage(src, 0, 0, c.width, c.height);
    if (src !== quelle) { src.width = 0; src.height = 0; }
    src = c;
  }
  return src;
}

// Bytes → Base64 in Stücken (große Dateien sprengen sonst String.fromCharCode)
export function base64(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

// Für die Anzeige der Prüfung: Status je Prüfpunkt
export const PRUEF_FARBE = { ok: 'text-ok', warn: 'text-warn', fail: 'text-accent' };
