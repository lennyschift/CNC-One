import { describe, expect, it } from "vitest";
import type { PDFPageProxy } from "pdfjs-dist";
import { detectDominantRotationDeg, extractTextInRect } from "./textExtraction";

// Real transforms captured from a pdf-lib-generated test drawing (font size
// 11, unrotated horizontal text) via pdfjs-dist's own getTextContent().
const ITEMS = [
  { str: "Testzeichnung — Bauteil XY", transform: [12, 0, 0, 12, 20, 270], width: 152.736, height: 12 },
  { str: "50 ±0.1", transform: [11, 0, 0, 11, 60, 230], width: 37.004, height: 11 },
  { str: "Ø20±0,05", transform: [11, 0, 0, 11, 260, 230], width: 48.62, height: 11 },
  { str: "12.5 +0.1 -0.05", transform: [11, 0, 0, 11, 60, 60], width: 74.305, height: 11 },
  { str: "30", transform: [11, 0, 0, 11, 260, 60], width: 12.232, height: 11 },
  { str: "Material: 1.4301", transform: [11, 0, 0, 11, 60, 20], width: 78.87, height: 11 },
];

function fakePage(): PDFPageProxy {
  return {
    getTextContent: async () => ({ items: ITEMS, styles: {}, lang: null }),
  } as unknown as PDFPageProxy;
}

describe("extractTextInRect", () => {
  it("finds text whose bbox intersects a rect drawn tightly around it", async () => {
    const page = fakePage();
    const text = await extractTextInRect(page, { x0: 55, y0: 225, x1: 100, y1: 245 });
    expect(text).toBe("50 ±0.1");
  });

  it("does not pick up an unrelated dimension far away on the page", async () => {
    const page = fakePage();
    const text = await extractTextInRect(page, { x0: 55, y0: 225, x1: 100, y1: 245 });
    expect(text).not.toContain("Ø20");
    expect(text).not.toContain("Material");
  });

  it("returns an empty string when the rect covers nothing", async () => {
    const page = fakePage();
    const text = await extractTextInRect(page, { x0: 300, y0: 300, x1: 320, y1: 320 });
    expect(text).toBe("");
  });

  it("joins multiple intersected items left-to-right", async () => {
    const page = fakePage();
    // A generous rect spanning both "50 ±0.1" and "Ø20±0,05" on the same row.
    const text = await extractTextInRect(page, { x0: 55, y0: 225, x1: 320, y1: 245 });
    expect(text).toBe("50 ±0.1 Ø20±0,05");
  });
});

describe("extractTextInRect with a tightly-stacked dimension chain", () => {
  // Models a real-world vertical Maßkette: a nominal value with its ±
  // tolerance in smaller text tucked just below-right of it (common CAD
  // layout), a datum letter ("B") off to the side, and the *next* dimension
  // in the chain only ~20pt further down — exactly the layout that leaked
  // neighbouring rows into the extracted text before switching to
  // center-of-bbox containment.
  const CHAIN_ITEMS = [
    { str: "43", transform: [9, 0, 0, 9, 55, 196], width: 10, height: 9 },
    { str: "51", transform: [9, 0, 0, 9, 50, 180], width: 9, height: 9 },
    { str: "0,05", transform: [6, 0, 0, 6, 62, 175], width: 16, height: 6 },
    { str: "B", transform: [9, 0, 0, 9, 15, 172], width: 6, height: 9 },
    { str: "55", transform: [9, 0, 0, 9, 50, 160], width: 9, height: 9 },
    { str: "0,1", transform: [6, 0, 0, 6, 62, 156], width: 12, height: 6 },
  ];

  function chainPage(): PDFPageProxy {
    return {
      getTextContent: async () => ({ items: CHAIN_ITEMS, styles: {}, lang: null }),
    } as unknown as PDFPageProxy;
  }

  it("picks up only the nominal + its own tolerance, not the datum letter or the next dimension", async () => {
    const page = chainPage();
    const text = await extractTextInRect(page, { x0: 45, y0: 172, x1: 82, y1: 192 });
    expect(text).toBe("51 0,05");
  });

  it("does not bleed into the neighbouring row even when the box is a little generous", async () => {
    const page = chainPage();
    // Box edge dips slightly toward "B" and the "55" row without their
    // *centers* actually falling inside it.
    const text = await extractTextInRect(page, { x0: 40, y0: 170, x1: 85, y1: 195 });
    expect(text).toBe("51 0,05");
  });
});

describe("extractTextInRect with a diameter symbol as its own text item", () => {
  // A GD&T symbol font is often switched to for just the "Ø" glyph, so it
  // frequently comes through as its own separate, narrow text item sitting
  // immediately left of the dimension value's item rather than fused into
  // the same string.
  const SYMBOL_ITEMS = [
    { str: "Ø", transform: [11, 0, 0, 11, 40, 100], width: 7, height: 11 },
    { str: "64", transform: [11, 0, 0, 11, 50, 100], width: 13, height: 11 },
  ];

  function symbolPage(): PDFPageProxy {
    return {
      getTextContent: async () => ({ items: SYMBOL_ITEMS, styles: {}, lang: null }),
    } as unknown as PDFPageProxy;
  }

  it("still includes an adjacent Ø symbol even when the drag box is drawn snugly around just the number", async () => {
    const page = symbolPage();
    const text = await extractTextInRect(page, { x0: 48, y0: 98, x1: 65, y1: 112 });
    expect(text).toBe("Ø 64");
  });
});

describe("extractTextInRect with vertically rotated dimension text", () => {
  // Two items rotated 90° CCW (transform a=0,b=fontSize — glyphs progress in
  // +Y, i.e. read bottom-to-top). "Top of page first" (what plain Y works
  // out to for upright text) is backwards here.
  const ROTATED_ITEMS = [
    { str: "4,8", transform: [0, 11, -11, 0, 100, 50], width: 20, height: 11 },
    { str: "+0,2", transform: [0, 11, -11, 0, 100, 90], width: 30, height: 11 },
  ];

  function rotatedPage(): PDFPageProxy {
    return {
      getTextContent: async () => ({ items: ROTATED_ITEMS, styles: {}, lang: null }),
    } as unknown as PDFPageProxy;
  }

  it("orders items along their own (rotated) writing direction, not by absolute page Y", async () => {
    const page = rotatedPage();
    const text = await extractTextInRect(page, { x0: 85, y0: 45, x1: 105, y1: 125 });
    expect(text).toBe("4,8 +0,2");
  });

  it("detects the 90° rotation for snippet auto-rotation", async () => {
    const page = rotatedPage();
    const deg = await detectDominantRotationDeg(page, { x0: 85, y0: 45, x1: 105, y1: 125 });
    expect(deg).toBe(90);
  });
});

describe("detectDominantRotationDeg", () => {
  it("is 0° for ordinary upright text", async () => {
    const page = {
      getTextContent: async () => ({
        items: [{ str: "50 ±0.1", transform: [11, 0, 0, 11, 60, 230], width: 37, height: 11 }],
        styles: {},
        lang: null,
      }),
    } as unknown as PDFPageProxy;
    const deg = await detectDominantRotationDeg(page, { x0: 55, y0: 225, x1: 100, y1: 245 });
    expect(deg).toBe(0);
  });

  it("is 0° when the rect has no text at all (nothing to orient by)", async () => {
    const page = {
      getTextContent: async () => ({ items: [], styles: {}, lang: null }),
    } as unknown as PDFPageProxy;
    const deg = await detectDominantRotationDeg(page, { x0: 0, y0: 0, x1: 10, y1: 10 });
    expect(deg).toBe(0);
  });
});

describe("Durchmesserzeichen als eigenes Textstück", () => {
  const seite = (items: unknown[]) => ({ getTextContent: async () => ({ items, styles: {}, lang: null }) }) as unknown as PDFPageProxy;
  it("findet das Zeichen vor senkrecht gedrehtem Text (unterhalb der Zahl)", async () => {
    // um 90° gedreht: Schreibrichtung nach oben, das „ϕ“ steht vor (unter) der „4“
    const page = seite([
      { str: "ϕ", transform: [0, 11, -11, 0, 50, 100], width: 8, height: 11 },
      { str: "4", transform: [0, 11, -11, 0, 50, 109], width: 6, height: 11 },
    ]);
    expect(await extractTextInRect(page, { x0: 38, y0: 108, x1: 51, y1: 116 })).toBe("ϕ 4");
  });
  it("nimmt ein Zeichen ohne Unicode-Zuordnung mit (wird zu U+E000)", async () => {
    const page = seite([
      { str: "\u0001", transform: [11, 0, 0, 11, 100, 100], width: 8, height: 11 },
      { str: "20", transform: [11, 0, 0, 11, 109, 100], width: 12, height: 11 },
    ]);
    expect(await extractTextInRect(page, { x0: 108, y0: 98, x1: 123, y1: 112 })).toBe(" 20");
  });
  it("AutoCAD-Symbolschrift: „n“ in anderer Schrift vor schräger, einzeln geschriebener Zahl wird ⌀20", async () => {
    // 35° gedreht wie an einer Hinweislinie; jedes Zeichen ein eigenes Stück, „n“ in der Symbolschrift
    const c = Math.cos((35 * Math.PI) / 180), s = Math.sin((35 * Math.PI) / 180);
    const t = (k: number) => [11 * c, 11 * s, -11 * s, 11 * c, 100 + k * c, 100 + k * s];
    const page = seite([
      { str: "n", transform: t(0), width: 8, height: 11, fontName: "g_f2" },
      { str: "2", transform: t(9), width: 6, height: 11, fontName: "g_f1" },
      { str: "0", transform: t(15), width: 6, height: 11, fontName: "g_f1" },
    ]);
    expect(await extractTextInRect(page, { x0: 104, y0: 109, x1: 115, y1: 117 })).toBe("⌀ 20");
    // ganzer Bereich mit dem „n“ darin
    expect(await extractTextInRect(page, { x0: 95, y0: 100, x1: 120, y1: 120 })).toBe("⌀ 20");
  });
  it("senkrecht: „n“ der Symbolschrift vor der 4", async () => {
    const page = seite([
      { str: "n", transform: [0, 11, -11, 0, 50, 100], width: 8, height: 11, fontName: "g_f2" },
      { str: "4", transform: [0, 11, -11, 0, 50, 109], width: 6, height: 11, fontName: "g_f1" },
    ]);
    expect(await extractTextInRect(page, { x0: 38, y0: 108, x1: 51, y1: 116 })).toBe("⌀ 4");
  });
  it("ein „n“ in derselben Schrift bleibt ein n", async () => {
    const page = seite([
      { str: "n", transform: [11, 0, 0, 11, 100, 100], width: 6, height: 11, fontName: "g_f1" },
      { str: "20", transform: [11, 0, 0, 11, 107, 100], width: 12, height: 11, fontName: "g_f1" },
    ]);
    expect(await extractTextInRect(page, { x0: 98, y0: 98, x1: 123, y1: 112 })).toBe("n 20");
  });
  it("kein fremdes Zeichen aus einer anderen Zeile", async () => {
    const page = seite([
      { str: "Ø", transform: [11, 0, 0, 11, 100, 130], width: 8, height: 11 },
      { str: "20", transform: [11, 0, 0, 11, 109, 100], width: 12, height: 11 },
    ]);
    expect(await extractTextInRect(page, { x0: 108, y0: 98, x1: 123, y1: 112 })).toBe("20");
  });
});
