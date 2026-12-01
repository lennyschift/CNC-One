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
