import type { PDFPageProxy } from "pdfjs-dist";
import type { Rect } from "./coordinates";

/**
 * Renders a small, high-resolution PNG snippet of exactly the drag-selected
 * rectangle — a visual fallback for anything text extraction can't reliably
 * read (GD&T feature-control frames, a diameter symbol drawn as vector art
 * rather than a font glyph, welding symbols, …). Kept alongside the raw text
 * on every drag-select, not just when parsing fails, since it's cheap and
 * useful either way as a "what did the drawing actually show" reference for
 * whoever performs the inspection later.
 *
 * Renders only the crop rectangle (via pdf.js's `transform` render option,
 * a device-space offset applied after the viewport scale) rather than the
 * whole page at high resolution — output quality is independent of page
 * size this way, and cost only depends on the (small) selection area.
 *
 * `rotationDeg` (from textExtraction.detectDominantRotationDeg, always a
 * multiple of 90) rotates the *output* so a snippet of vertically-oriented
 * dimension text still comes out reading horizontally, exactly as it would
 * if you'd tilted your head to read the original — a plain crop of rotated
 * text is tall, narrow, and awkward in a table thumbnail or a printed report.
 */
/** Längste Seite eines Ausschnitts in Pixeln (der Server lehnt größere ab). */
export const MAX_PX = 2000;

export async function captureSnippetDataUrl(
  page: PDFPageProxy,
  rectPdf: Rect,
  rotationDeg = 0,
  targetScale = 4,
  padPx = 8,
): Promise<string> {
  // Größe begrenzen: ein Rahmen über eine ganze A0-Seite ergäbe sonst ein Bild von über 9.000 × 13.000 Pixeln
  const roh = page.getViewport({ scale: 1 });
  const a0 = roh.convertToViewportPoint(rectPdf.x0, rectPdf.y0);
  const a1 = roh.convertToViewportPoint(rectPdf.x1, rectPdf.y1);
  const seite = Math.max(Math.abs(a1[0] - a0[0]), Math.abs(a1[1] - a0[1]), 1);
  const scale = Math.min(targetScale, (MAX_PX - 2 * padPx) / seite);
  const viewport = page.getViewport({ scale });
  const p0 = viewport.convertToViewportPoint(rectPdf.x0, rectPdf.y0);
  const p1 = viewport.convertToViewportPoint(rectPdf.x1, rectPdf.y1);
  const left = Math.min(p0[0], p1[0]) - padPx;
  const top = Math.min(p0[1], p1[1]) - padPx;
  const width = Math.max(1, Math.ceil(Math.abs(p1[0] - p0[0]) + padPx * 2));
  const height = Math.max(1, Math.ceil(Math.abs(p1[1] - p0[1]) + padPx * 2));

  const source = document.createElement("canvas");
  source.width = width;
  source.height = height;
  const sourceCtx = source.getContext("2d");
  if (!sourceCtx) throw new Error("Canvas 2D context nicht verfügbar");
  sourceCtx.fillStyle = "#ffffff";
  sourceCtx.fillRect(0, 0, width, height);

  const renderTask = page.render({
    canvasContext: sourceCtx,
    canvas: source,
    viewport,
    transform: [1, 0, 0, 1, -left, -top],
    background: "#ffffff",
  });
  await renderTask.promise;

  // Normalized PDF-space rotation angle (counter-clockwise-positive, math
  // convention) needs the *same* numeric value applied as a canvas rotation
  // (clockwise-positive, since canvas is Y-down) to cancel out — the Y-flip
  // baked into pdf.js's viewport transform swaps rotational handedness once,
  // which is exactly what makes these two conventions line up here.
  const normalized = ((Math.round(rotationDeg / 90) * 90) % 360 + 360) % 360;
  if (normalized === 0) {
    return source.toDataURL("image/png");
  }

  const swapDims = normalized === 90 || normalized === 270;
  const out = document.createElement("canvas");
  out.width = swapDims ? height : width;
  out.height = swapDims ? width : height;
  const outCtx = out.getContext("2d");
  if (!outCtx) throw new Error("Canvas 2D context nicht verfügbar");
  outCtx.fillStyle = "#ffffff";
  outCtx.fillRect(0, 0, out.width, out.height);
  outCtx.translate(out.width / 2, out.height / 2);
  outCtx.rotate((normalized * Math.PI) / 180);
  outCtx.drawImage(source, -width / 2, -height / 2);

  return out.toDataURL("image/png");
}
