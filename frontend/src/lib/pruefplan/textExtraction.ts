import type { PDFPageProxy } from "pdfjs-dist";
import { rectArea, type Rect } from "./coordinates";

/**
 * Minimal shape of pdf.js's TextItem, declared locally instead of imported
 * from pdfjs-dist's internal `types/src/display/api` path (not part of the
 * package's public type exports, and liable to move between versions).
 */
interface PdfTextItem {
  str: string;
  transform: [number, number, number, number, number, number];
  width: number;
  height: number;
  fontName?: string;
}

interface BoundedTextItem {
  str: string;
  bbox: Rect;
  /** Glyph origin (transform's e/f) and the direction subsequent glyphs in
   * this item progress in (transform's a/b, magnitude-normalized) — used to
   * order items along their own writing direction instead of assuming
   * horizontal text (see sortInReadingOrder). */
  origin: { x: number; y: number };
  dir: { x: number; y: number };
  /** Länge entlang der Schreibrichtung und Schrifthöhe (PDF-Punkte). */
  w: number;
  h: number;
  /** pdf.js-Schriftkennung des Stücks (zum Erkennen eines Symbolschrift-Wechsels). */
  font: string;
}

/** Zeichen ohne Unicode-Zuordnung (Symbolschrift der CAD): Steuerzeichen, Ersatzzeichen U+FFFD oder privater Bereich.
 * pdf.js liefert solche Glyphen als diese Zeichen; sie werden einheitlich zu U+E000, das die Erkennung vor einer Zahl als
 * „vermutlich Ø“ behandelt. */
const UNBEKANNT_RE = /^[\u0000-\u0008\u000E-\u001F\uFFFD\uE000-\uF8FF]+$/;
function lesbar(str: string): string {
  return str.length && UNBEKANNT_RE.test(str) ? "\uE000" : str;
}

function isTextItem(item: unknown): item is PdfTextItem {
  return (
    typeof item === "object" &&
    item !== null &&
    "str" in item &&
    typeof (item as PdfTextItem).str === "string" &&
    "transform" in item
  );
}

/**
 * Transforms an item's local (width x height) box by its render matrix into
 * an axis-aligned PDF-space bbox.
 *
 * pdf.js's `item.width`/`item.height` are already true PDF-space lengths
 * (not unitless glyph-space units) — the font-size scale is baked into
 * `transform`'s a/b/c/d, so only the matrix's *direction* (not its
 * magnitude) may be reused, or the extent gets multiplied by the font size
 * a second time. This mirrors how pdf.js's own TextLayer positions text
 * (see `angle = atan2(tx[1], tx[0])` / `fontHeight = hypot(tx[2], tx[3])` in
 * pdf.js's display/text_layer.js) rather than naively re-applying the full
 * matrix to the width/height as if they were unit vectors.
 */
function boundTextItem(item: PdfTextItem): BoundedTextItem {
  const [a, b, c, d, e, f] = item.transform;
  const magX = Math.hypot(a, b) || 1;
  const magY = Math.hypot(c, d) || 1;
  const dirX = { x: a / magX, y: b / magX };
  const dirY = { x: c / magY, y: d / magY };

  const corners = [
    { w: 0, h: 0 },
    { w: item.width, h: 0 },
    { w: item.width, h: item.height },
    { w: 0, h: item.height },
  ].map((p) => ({
    x: e + p.w * dirX.x + p.h * dirY.x,
    y: f + p.w * dirX.y + p.h * dirY.y,
  }));

  const xs = corners.map((p) => p.x);
  const ys = corners.map((p) => p.y);
  const bbox = { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
  return { str: lesbar(item.str), bbox, origin: { x: e, y: f }, dir: dirX, w: item.width, h: item.height || magY, font: item.fontName ?? "" };
}

function isCenterInRect(bbox: Rect, rect: Rect): boolean {
  const cx = (bbox.x0 + bbox.x1) / 2;
  const cy = (bbox.y0 + bbox.y1) / 2;
  return cx >= rect.x0 && cx <= rect.x1 && cy >= rect.y0 && cy <= rect.y1;
}

/**
 * Orders selected items into reading order. Most dimension text is upright
 * (dir ≈ (1,0)), where "top row first, then left to right" is correct and
 * is what the row/x sort below does. But drawings also carry dimension text
 * rotated 90° along a vertical dimension line — there each item's own
 * *writing direction* (dir, from its transform) points along +Y or -Y
 * instead of +X, and "top to bottom on the page" is backwards half the
 * time (e.g. text meant to be read bottom-to-top by tilting your head
 * right). Detected via the widest item's direction and, when non-horizontal,
 * items are ordered purely by their projection onto that direction instead
 * — which is exactly "how far along the text's own baseline" each item
 * sits, so it comes out right regardless of rotation.
 */
function sortInReadingOrder(items: BoundedTextItem[]): BoundedTextItem[] {
  if (items.length <= 1) return items;

  const reference = items.reduce((a, b) => (rectArea(b.bbox) > rectArea(a.bbox) ? b : a));
  // nicht nur senkrecht: auch schräg stehender Text (z. B. 35° an einer Durchmesser-Hinweislinie) wird entlang seiner
  // eigenen Schreibrichtung gelesen, sonst kommen die Stücke nach Höhe auf der Seite in falscher Reihenfolge
  const isRotated = Math.abs(reference.dir.y) > Math.sin((10 * Math.PI) / 180);

  if (!isRotated) {
    return [...items].sort((x, y) => {
      const rowDelta = y.bbox.y1 - x.bbox.y1;
      if (Math.abs(rowDelta) > 1) return rowDelta;
      return x.bbox.x0 - y.bbox.x0;
    });
  }

  const project = (item: BoundedTextItem) => item.origin.x * reference.dir.x + item.origin.y * reference.dir.y;
  return [...items].sort((x, y) => project(x) - project(y));
}

/** A diameter/radius symbol is frequently rendered as its own text item
 * (a dedicated GD&T symbol font, switched to just for that one glyph) sitting
 * immediately to the left of the dimension value's item — close enough to
 * visually read as one unit, but with its own separate, narrow bounding box.
 * A drag-select drawn snugly around the *number* can then miss the symbol's
 * center by a point or two even though the user clearly meant to include it.
 * Restricted to the known symbol glyphs (not just "any short item") so this
 * can't accidentally pull in an unrelated short neighbour like a datum letter. */
const DIAMETER_RADIUS_SYMBOL_RE = /^(?:[ØøΦφϕ∅⌽R\u2300\uE000-\uF8FF]|%%[cC])$/;

/** AutoCADs Symbolschrift AIGDT/GDT legt das Durchmesserzeichen auf den Buchstaben „n“; ohne Unicode-Zuordnung liest
 * pdf.js dann ein einzelnes „n“. Erkannt wird es daran, dass es in einer anderen Schrift steht als die Zahl daneben. */
function istSchriftDurchmesser(item: BoundedTextItem, zahl: BoundedTextItem): boolean {
  return item.str.trim() === "n" && !!item.font && item.font !== zahl.font && /^\s*[\d(]/.test(zahl.str);
}

function findAdjacentLeadingSymbol(items: BoundedTextItem[], selected: BoundedTextItem[]): BoundedTextItem | null {
  if (selected.length === 0) return null;
  // in Schreibrichtung des Textes suchen: bei gedrehtem Text (z. B. senkrecht entlang einer Maßlinie) liegt das
  // Zeichen davor nicht links, sondern unter bzw. über der Zahl
  const ref = selected.reduce((a, b) => (rectArea(b.bbox) > rectArea(a.bbox) ? b : a));
  const d = ref.dir;
  const n = { x: -d.y, y: d.x };
  const entlang = (p: { x: number; y: number }) => p.x * d.x + p.y * d.y;
  const quer = (p: { x: number; y: number }) => p.x * n.x + p.y * n.y;
  const erstes = selected.reduce((a, b) => (entlang(b.origin) < entlang(a.origin) ? b : a));
  const hoehe = erstes.h || 1;
  let best: BoundedTextItem | null = null;
  let bestAbstand = Infinity;
  for (const item of items) {
    if (selected.includes(item)) continue;
    if (!DIAMETER_RADIUS_SYMBOL_RE.test(item.str.trim()) && !istSchriftDurchmesser(item, erstes)) continue;
    if (Math.abs(quer(item.origin) - quer(erstes.origin)) > hoehe * 0.6) continue;
    const luecke = entlang(erstes.origin) - (entlang(item.origin) + (item.w || hoehe * 0.6));
    if (luecke < -hoehe * 0.3 || luecke > hoehe * 1.2) continue;
    if (luecke < bestAbstand) { best = item; bestAbstand = luecke; }
  }
  if (best && istSchriftDurchmesser(best, erstes)) return { ...best, str: "⌀" };
  return best;
}

/**
 * Fetches the page's text content and returns the items whose center falls
 * inside `rect` (plus an adjacent leading symbol, if any) — the shared first
 * half of both extractTextInRect and detectDominantRotationDeg, so a
 * drag-select only has to walk the page's text content once per use.
 */
async function selectItemsInRect(page: PDFPageProxy, rect: Rect): Promise<BoundedTextItem[]> {
  const content = await page.getTextContent();

  // Cast to unknown[] first: content.items is `(TextItem | TextMarkedContent)[]`
  // from pdfjs-dist's public types, and TS won't narrow a filter predicate's
  // type guard to our locally-declared PdfTextItem across that union.
  const items: BoundedTextItem[] = (content.items as unknown[])
    .filter(isTextItem)
    .filter((item) => item.str.trim().length > 0)
    .map(boundTextItem);

  // An item counts as "in" the drag rect only if its *center* falls inside
  // it, not merely on any overlap — with a marquee drawn tightly around one
  // small dimension callout, "any overlap" is prone to also catching a
  // neighbouring row (e.g. the next value in a stacked dimension chain) whose
  // bbox just grazes the rect's edge. Center-containment is the same
  // convention rubber-band/marquee selection uses in most drawing tools.
  const selected = items.filter((item) => isCenterInRect(item.bbox, rect) && rectArea(item.bbox) > 0);
  // „n“ der Symbolschrift mitten in der Auswahl
  for (let i = 0; i < selected.length; i++) {
    const it = selected[i];
    if (it.str.trim() === "n" && selected.some((z) => z !== it && istSchriftDurchmesser(it, z))) selected[i] = { ...it, str: "⌀" };
  }

  const adjacentSymbol = findAdjacentLeadingSymbol(items, selected);
  if (adjacentSymbol) selected.push(adjacentSymbol);

  return selected;
}

/**
 * Extracts the text under a drag-selection rectangle (in PDF user-space
 * points) using the PDF's own embedded text layer. Purely local — no OCR,
 * no network call, no AI. Returns '' if nothing intersects (e.g. a scanned
 * drawing with no text layer, or an empty area).
 */
export async function extractTextInRect(page: PDFPageProxy, rect: Rect): Promise<string> {
  const selected = await selectItemsInRect(page, rect);
  const sortiert = sortInReadingOrder(selected).filter((item) => item.str.trim());
  // Stücke mit Leerzeichen trennen, außer eine Zahl ist in einzelne Ziffern zerlegt (manche CAD schreibt jedes Zeichen
  // einzeln): dann ohne Lücke anhängen, sonst würde aus „20“ „2 0“
  let text = "";
  sortiert.forEach((item, i) => {
    const s = item.str.trim();
    const vor = sortiert[i - 1];
    if (!vor) { text = s; return; }
    const d = vor.dir;
    const luecke = (item.origin.x - vor.origin.x) * d.x + (item.origin.y - vor.origin.y) * d.y - vor.w;
    const zifferAnZiffer = /[\d.,]$/.test(text) && /^[\d.,]/.test(s);
    text += zifferAnZiffer && luecke < (vor.h || 1) * 0.25 ? s : " " + s;
  });
  return text;
}

/**
 * Detects the dominant text-rotation angle within a rect (degrees, snapped
 * to the nearest 90° step — dimension text is essentially always rotated in
 * exact 90° increments, never an arbitrary angle), using the same
 * widest-item heuristic as sortInReadingOrder. Used to auto-rotate a
 * captured snippet image (see snippet.ts) so it always reads horizontally
 * in the table/report, regardless of how the text itself sits on the
 * drawing. Returns 0 (no rotation) when the rect has no text at all — e.g. a
 * pure vector-drawn symbol with no underlying characters — since there's
 * nothing to orient by in that case.
 */
export async function detectDominantRotationDeg(page: PDFPageProxy, rect: Rect): Promise<number> {
  const selected = await selectItemsInRect(page, rect);
  if (selected.length === 0) return 0;
  const reference = selected.reduce((a, b) => (rectArea(b.bbox) > rectArea(a.bbox) ? b : a));
  const angleDeg = (Math.atan2(reference.dir.y, reference.dir.x) * 180) / Math.PI;
  const snapped = Math.round(angleDeg / 90) * 90;
  return ((snapped % 360) + 360) % 360;
}
