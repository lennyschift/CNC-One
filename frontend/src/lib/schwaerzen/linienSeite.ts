import type { PDFPageProxy } from "pdfjs-dist";
import type { PageRenderer } from "./renderer";
import { linienAusBild, type Linien } from "./zellen";

/** Höchstens so viele Pixel für die Linien-Suche (A0 bei 2 px/pt wären 30 Mio.). */
const MAX_PIXEL = 9_000_000;

/** Tabellenlinien einer Seite in pt der angezeigten Seite (für die Zellen-Regel), aus einem Bild mit ca. 2 px je pt. */
export async function linienDerSeite(page: PDFPageProxy, renderer: PageRenderer): Promise<Linien> {
  const vp = page.getViewport({ scale: 1 });
  const scale = Math.min(2, Math.sqrt(MAX_PIXEL / Math.max(1, vp.width * vp.height)));
  const bild = await renderer.render(page, scale);
  try {
    return linienAusBild(bild, bild.width / vp.width);
  } finally {
    bild.dispose();
  }
}
