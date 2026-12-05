import type { PageViewport } from "pdfjs-dist";

export interface Point {
  x: number;
  y: number;
}

export interface Rect {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

/** Converts a point relative to the rendered canvas (CSS pixels) into PDF user-space points. */
export function canvasPointToPdfPoint(viewport: PageViewport, canvasPoint: Point): Point {
  const [x, y] = viewport.convertToPdfPoint(canvasPoint.x, canvasPoint.y);
  return { x, y };
}

/** Converts a PDF user-space point into canvas pixel coordinates for overlay rendering. */
export function pdfPointToCanvasPoint(viewport: PageViewport, pdfPoint: Point): Point {
  const [x, y] = viewport.convertToViewportPoint(pdfPoint.x, pdfPoint.y);
  return { x, y };
}

/** Normalizes two arbitrary corner points into a rect with x0<=x1 and y0<=y1. */
export function normalizeRect(a: Point, b: Point): Rect {
  return {
    x0: Math.min(a.x, b.x),
    y0: Math.min(a.y, b.y),
    x1: Math.max(a.x, b.x),
    y1: Math.max(a.y, b.y),
  };
}

export function rectsIntersect(a: Rect, b: Rect): boolean {
  return a.x0 <= b.x1 && a.x1 >= b.x0 && a.y0 <= b.y1 && a.y1 >= b.y0;
}

export function rectArea(r: Rect): number {
  return Math.max(0, r.x1 - r.x0) * Math.max(0, r.y1 - r.y0);
}
