import { describe, it, expect } from "vitest";
import { linienAusBild, zelleUm, wertZellen, type Linien } from "./zellen";
import { zellenWerte, assembleLines } from "./textRules";
import type { PageTextItem } from "./textItems";

// Schriftfeld (erfunden) in pt: drei Spalten 400 | 460 | 520 | 600, zwei Zeilen 700 | 715 | 730
//   | Gez.  | 12.03.26 | Muster |
//   | Werkstoff (Kopf über die ganze Breite)            |
const LINIEN: Linien = {
  h: [700, 715, 730, 760].map((y) => ({ y, x0: 400, x1: 600 })),
  v: [
    ...[400, 600].map((x) => ({ x, y0: 700, y1: 760 })),
    ...[460, 520].map((x) => ({ x, y0: 700, y1: 715 })),
  ],
};
const SEITE = { breite: 842, hoehe: 842 };

describe("Tabellenlinien aus dem Bild", () => {
  it("findet waagrechte und senkrechte Linien, Schrift (kurze Striche) nicht", () => {
    const w = 200;
    const h = 120;
    const px = new Uint8ClampedArray(w * h * 4).fill(255);
    const dunkel = (x: number, y: number) => { const p = (y * w + x) * 4; px[p] = px[p + 1] = px[p + 2] = 0; };
    for (let x = 10; x < 190; x++) { dunkel(x, 20); dunkel(x, 21); dunkel(x, 100); } // 2 px dicke Linie + dünne
    for (let y = 20; y < 101; y++) dunkel(10, y);
    for (let x = 50; x < 56; x++) dunkel(x, 60); // „Buchstabe“: zu kurz
    const bild = { width: w, height: h, readRows: (a: number, b: number) => px.subarray(a * w * 4, b * w * 4) };
    const l = linienAusBild(bild, 2); // 2 px je pt
    expect(l.h.map((x) => Math.round(x.y))).toEqual([11, 50]);
    expect(l.h[0]!.x1 - l.h[0]!.x0).toBeCloseTo(90, 0);
    expect(l.v).toHaveLength(1);
    expect(Math.round(l.v[0]!.x)).toBe(5);
  });
});

describe("Zelle um ein Stichwort und Wert daneben/darunter", () => {
  const inhalt = (texte: { box: { x0: number; y0: number; x1: number; y1: number }; text: string }[]) => (z: { x0: number; y0: number; x1: number; y1: number }) =>
    texte.filter((t) => { const cx = (t.box.x0 + t.box.x1) / 2; const cy = (t.box.y0 + t.box.y1) / 2; return cx > z.x0 && cx < z.x1 && cy > z.y0 && cy < z.y1; });
  const T = [
    { box: { x0: 470, y0: 704, x1: 505, y1: 711 }, text: "12.03.26" },
    { box: { x0: 530, y0: 704, x1: 560, y1: 711 }, text: "Muster" },
    { box: { x0: 405, y0: 717, x1: 440, y1: 724 }, text: "Werkstoff" },
    { box: { x0: 420, y0: 740, x1: 470, y1: 748 }, text: "1.4404" },
  ];
  it("Gez.: Zelle links, Wert in den Zellen rechts", () => {
    const z = zelleUm(LINIEN, { x0: 405, y0: 704, x1: 420, y1: 711 }, SEITE)!;
    expect(z).toEqual({ x0: 400, y0: 700, x1: 460, y1: 715 });
    const zellen = wertZellen(LINIEN, z, SEITE, inhalt(T), () => false);
    expect(zellen.map((x) => x.x0)).toEqual([460, 520]);
  });
  it("Werkstoff: eigene Zelle hat keinen Wert, rechts nichts, also darunter", () => {
    const z = zelleUm(LINIEN, T[2]!.box, SEITE)!;
    const zellen = wertZellen(LINIEN, z, SEITE, (zz) => inhalt(T)(zz).filter((t) => t.text !== "Werkstoff"), () => false);
    expect(zellen).toEqual([{ x0: 400, y0: 730, x1: 600, y1: 760 }]);
  });
  it("ohne Linien drumherum keine Zelle", () => {
    expect(zelleUm(LINIEN, { x0: 100, y0: 100, x1: 120, y1: 110 }, SEITE)).toBeNull();
  });
});

describe("Zellen-Regel beim Schwärzen", () => {
  const item = (str: string, x: number, y: number, w: number): PageTextItem =>
    ({ str, matrix: [8, 0, 0, -8, x, y], fontSize: 8, widthPt: w, bbox: { x0: x, y0: y - 8, x1: x + w, y1: y + 2 } }) as unknown as PageTextItem;
  it("schwärzt Datum und Name rechts neben „Gez.“, nicht das Stichwort", () => {
    const items = [item("Gez.", 405, 711, 15), item("12.03.26", 470, 711, 35), item("Muster", 530, 711, 30)];
    const r = zellenWerte(assembleLines(items), LINIEN, 842, 842, ["Gez."]);
    expect(r.map((d) => d.kind)).toEqual(["cell", "cell"]);
    expect(r.every((d) => d.rect.x0 >= 460)).toBe(true);
  });
  it("eine Kopfzeile rechts daneben ist kein Wert", () => {
    const items = [item("Gez.", 405, 711, 15), item("Datum", 470, 711, 25), item("Name", 530, 711, 22)];
    expect(zellenWerte(assembleLines(items), LINIEN, 842, 842, ["Gez."], {}, ["Datum", "Name"])).toEqual([]);
  });
});

describe("Änderungstabelle über die Tabellenlinien (keine Seitenzonen)", () => {
  // nach oben wachsende Tabelle mitten auf dem Blatt, darunter das Schriftfeld mit eigenem „Name“:
  //   y 300 |  B  | AN-1 | 03.06.26 | MUSTER  |
  //   y 315 |  A  | AN-2 | 24.03.26 | BEISPIEL|
  //   y 330 | Rev.| Änd. | Datum    | Name    |   ← Kopf
  //   y 345 | Gez.        | 12.03.26 | Name    |   (Schriftfeld: hier steht „Name“ als Beschriftung, darüber anderes Raster)
  const xs = [100, 130, 200, 260, 330];
  const L: Linien = {
    h: [300, 315, 330, 345, 360].map((y) => ({ y, x0: 100, x1: 330 })),
    v: [...xs.map((x) => ({ x, y0: 300, y1: 345 })), { x: 100, y0: 345, y1: 360 }, { x: 260, y0: 345, y1: 360 }, { x: 330, y0: 345, y1: 360 }, { x: 200, y0: 345, y1: 360 }],
  };
  const item = (str: string, x: number, y: number, w: number): PageTextItem =>
    ({ str, matrix: [8, 0, 0, -8, x, y], fontSize: 8, widthPt: w, bbox: { x0: x, y0: y - 8, x1: x + w, y1: y + 2 } }) as unknown as PageTextItem;
  const items = [
    item("B", 110, 311, 6), item("AN-1", 140, 311, 25), item("03.06.26", 205, 311, 35), item("MUSTER", 270, 311, 40),
    item("A", 110, 326, 6), item("AN-2", 140, 326, 25), item("24.03.26", 205, 326, 35), item("BEISPIEL", 270, 326, 45),
    item("Rev.", 105, 341, 15), item("Änderungen", 135, 341, 50), item("Datum", 210, 341, 25), item("Name", 280, 341, 22),
    item("Gez.", 105, 356, 15), item("12.03.26", 205, 356, 35), item("Name", 280, 356, 22),
  ];
  const regeln = { directKeywords: [], headerKeywords: [], changeTableKeywords: [], columnAboveKeywords: ["Name"], detectEmail: false, detectPhone: false } as never;
  it("schwärzt die Namen über „Name“, nicht die Beschriftungen, und zwar bis zum Tabellenende", async () => {
    const { detectTextRules } = await import("./textRules");
    const r = detectTextRules({ items, pageWidthPt: 842, pageHeightPt: 595, rules: regeln, linien: L });
    const spalte = r.filter((d) => d.kind === "changeTable");
    const cy = spalte.map((d) => Math.round((d.rect.y0 + d.rect.y1) / 2)).sort();
    expect(cy).toEqual([308, 323]);
    expect(spalte.every((d) => d.rect.x0 >= 260 && d.rect.x1 <= 330)).toBe(true);
  });
  it("Spalte darunter: gleicher Weg nach unten", async () => {
    const { detectTextRules } = await import("./textRules");
    const oben = items.map((i) => ({ ...i, matrix: [8, 0, 0, -8, (i as never as { matrix: number[] }).matrix[4], 660 - (i as never as { matrix: number[] }).matrix[5] + 8] }) as unknown as PageTextItem);
    const L2: Linien = { h: L.h.map((l) => ({ ...l, y: 660 - l.y })), v: L.v.map((l) => ({ ...l, y0: 660 - l.y1, y1: 660 - l.y0 })) };
    const r = detectTextRules({ items: oben, pageWidthPt: 842, pageHeightPt: 900, rules: { ...(regeln as object), columnAboveKeywords: [], changeTableKeywords: ["Datum"] } as never, linien: L2 });
    expect(r.filter((d) => d.kind === "changeTable").length).toBe(2);
  });
});
