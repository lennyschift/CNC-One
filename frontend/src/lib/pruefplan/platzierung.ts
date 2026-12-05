// Wohin ein neuer Balloon zu einem Maß kommt: neben, über oder schräg über den Rahmen, auf eine freie Stelle der
// Zeichnung (keine Linien, kein Text) und nicht auf einen anderen Balloon. Alles in PDF-Punkten (y nach oben).
import type { Rect } from './coordinates';

export interface Punkt { x: number; y: number }

/** Richtungen in Vorzugsreihenfolge (Grad, mathematisch): schräg rechts oben, oben, rechts, schräg links oben, links,
 * schräg rechts unten, unten, schräg links unten. */
const RICHTUNGEN = [45, 90, 0, 135, 180, -45, -90, -135];
const ABSTAENDE = [1, 1.8, 2.8];

/**
 * Sucht die beste Stelle. `tinte(p, r)` liefert den Anteil gezeichneter Pixel (0…1) im Kreis um p, oder null, wenn
 * die Stelle außerhalb der Seite liegt. `andere` sind die Balloons derselben Seite.
 */
export function freieStelle(rect: Rect, r: number, andere: Punkt[], tinte: (p: Punkt, r: number) => number | null): Punkt {
  const cx = (rect.x0 + rect.x1) / 2;
  const cy = (rect.y0 + rect.y1) / 2;
  const w2 = (rect.x1 - rect.x0) / 2;
  const h2 = (rect.y1 - rect.y0) / 2;
  const luft = r * 0.35;
  let best: { p: Punkt; wert: number } | null = null;
  RICHTUNGEN.forEach((grad, rang) => {
    const a = (grad * Math.PI) / 180;
    const dx = Math.round(Math.cos(a));
    const dy = Math.round(Math.sin(a));
    ABSTAENDE.forEach((k, stufe) => {
      const weg = r + luft + (k - 1) * r * 1.2;
      // außen an den Rahmen (Seite bzw. Ecke), der Kreis überdeckt das Maß nie
      const p = { x: cx + dx * (w2 + weg), y: cy + dy * (h2 + weg) };
      if (andere.some((b) => Math.hypot(b.x - p.x, b.y - p.y) < 2 * r + luft)) return;
      const t = tinte(p, r);
      if (t === null) return;
      const wert = t * 100 + rang * 0.6 + stufe * 2.5;
      if (!best || wert < best.wert) best = { p, wert };
    });
  });
  return best ? (best as { p: Punkt }).p : { x: rect.x1 + r + luft, y: cy };
}
