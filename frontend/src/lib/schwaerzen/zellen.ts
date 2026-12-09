/**
 * Zellen des Zeichnungskopfs (CNC One). Ein Stichwort wie „Gez.“, „Werkstoff“ oder „Oberfläche“ legt die ZELLE fest, in
 * der es steht: das Rechteck aus den gezeichneten Tabellenlinien drumherum. Der Wert ist der Text in derselben Zelle
 * (hinter dem Stichwort), sonst in der Zelle rechts daneben (Zeile „Gez. | Datum | Name“), sonst in der Zelle darunter
 * (Spaltenkopf). Das ist unabhängig davon, wo das Schriftfeld auf dem Blatt steht und wie groß das Blatt ist —
 * anders als eine gemerkte Position.
 *
 * Die Linien kommen aus dem gerenderten Bild (auch CAD-Zeichnungen, deren Linien keine PDF-Tabellen sind). Alle Maße hier
 * in pt der angezeigten Seite (Ursprung oben links, wie die Textstücke in textRules.ts).
 */
import type { RasterSource } from "./rasterEncode";

export interface Box {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}
/** Waagrechte Linie: y, von x0 bis x1. Senkrechte: x, von y0 bis y1. */
export interface HLinie {
  y: number;
  x0: number;
  x1: number;
}
export interface VLinie {
  x: number;
  y0: number;
  y1: number;
}
export interface Linien {
  h: HLinie[];
  v: VLinie[];
}

/** Kürzeste Linie (pt), die als Tabellenlinie zählt; Buchstaben sind kürzer. */
const MIN_LAENGE_PT = 14;
/** Dickste Linie (pt); breitere dunkle Flächen sind Balken oder Füllungen. */
const MAX_DICKE_PT = 2.5;
const DUNKEL = 170;

/**
 * Tabellenlinien aus einem Bild der Seite. `pxJePt`: Pixel je pt des Bildes. Waagrechte und senkrechte dunkle Läufe ab
 * MIN_LAENGE_PT; benachbarte Pixelzeilen einer Linie (Strichstärke) werden zu einer Linie zusammengefasst.
 */
export function linienAusBild(src: RasterSource, pxJePt: number): Linien {
  const { width: w, height: h } = src;
  const rows = src.readRows(0, h);
  const dunkel = new Uint8Array(w * h);
  for (let i = 0, p = 0; i < w * h; i++, p += 4) {
    const a = rows[p + 3]! / 255;
    const l = 0.299 * (rows[p]! * a + 255 * (1 - a)) + 0.587 * (rows[p + 1]! * a + 255 * (1 - a)) + 0.114 * (rows[p + 2]! * a + 255 * (1 - a));
    dunkel[i] = l < DUNKEL ? 1 : 0;
  }
  const minLen = Math.max(6, Math.round(MIN_LAENGE_PT * pxJePt));
  const maxDicke = Math.max(2, Math.round(MAX_DICKE_PT * pxJePt));
  const lauf = (n: number, an: (i: number) => boolean) => {
    const out: [number, number][] = [];
    let start = -1;
    for (let i = 0; i <= n; i++) {
      const d = i < n && an(i);
      if (d && start < 0) start = i;
      if (!d && start >= 0) {
        if (i - start >= minLen) out.push([start, i]);
        start = -1;
      }
    }
    return out;
  };
  // Läufe je Pixelzeile/-spalte, dann über Nachbarzeilen zu Linien zusammenfassen
  const zusammen = (laeufe: [number, number, number][]) => {
    // [quer, von, bis] sortiert nach quer
    const offen: { q0: number; q1: number; a: number; b: number }[] = [];
    const fertig: { q0: number; q1: number; a: number; b: number }[] = [];
    for (const [q, a, b] of laeufe) {
      const treffer = offen.find((o) => o.q1 >= q - 1 && Math.min(o.b, b) - Math.max(o.a, a) > 0.8 * Math.min(o.b - o.a, b - a));
      if (treffer) {
        treffer.q1 = q;
        treffer.a = Math.min(treffer.a, a);
        treffer.b = Math.max(treffer.b, b);
      } else offen.push({ q0: q, q1: q, a, b });
      for (let i = offen.length - 1; i >= 0; i--) if (offen[i]!.q1 < q - 1) fertig.push(...offen.splice(i, 1));
    }
    fertig.push(...offen);
    return fertig.filter((l) => l.q1 - l.q0 + 1 <= maxDicke);
  };
  const hl: [number, number, number][] = [];
  for (let y = 0; y < h; y++) for (const [a, b] of lauf(w, (x) => dunkel[y * w + x] === 1)) hl.push([y, a, b]);
  const vl: [number, number, number][] = [];
  for (let x = 0; x < w; x++) for (const [a, b] of lauf(h, (y) => dunkel[y * w + x] === 1)) vl.push([x, a, b]);
  return {
    h: zusammen(hl).map((l) => ({ y: (l.q0 + l.q1 + 1) / 2 / pxJePt, x0: l.a / pxJePt, x1: l.b / pxJePt })),
    v: zusammen(vl).map((l) => ({ x: (l.q0 + l.q1 + 1) / 2 / pxJePt, y0: l.a / pxJePt, y1: l.b / pxJePt })),
  };
}

/** Linien ohne die Striche großer Schrift: eine „Linie“, die ganz in einem Textstück liegt, ist ein Buchstabe. */
export function ohneSchrift(linien: Linien, schrift: readonly Box[]): Linien {
  const in_ = (x0: number, y0: number, x1: number, y1: number) => schrift.some((b) => x0 >= b.x0 - 1 && x1 <= b.x1 + 1 && y0 >= b.y0 - 1.5 && y1 <= b.y1 + 1.5);
  return {
    h: linien.h.filter((l) => !in_(l.x0, l.y, l.x1, l.y)),
    v: linien.v.filter((l) => !in_(l.x, l.y0, l.x, l.y1)),
  };
}

const TOL = 1.5;
const MAX_ZELLE_BREITE = 0.45;
const MAX_ZELLE_HOEHE = 0.2;

/** Die Zelle um einen Punkt (pt) oder null, wenn nicht ringsum Linien sind (kein Schriftfeld). */
export function zelleAn(linien: Linien, x: number, y: number, seite: { breite: number; hoehe: number }): Box | null {
  const links = linien.v.filter((l) => l.x < x && l.y0 - TOL <= y && l.y1 + TOL >= y).reduce((m, l) => Math.max(m, l.x), -Infinity);
  const rechts = linien.v.filter((l) => l.x > x && l.y0 - TOL <= y && l.y1 + TOL >= y).reduce((m, l) => Math.min(m, l.x), Infinity);
  const oben = linien.h.filter((l) => l.y < y && l.x0 - TOL <= x && l.x1 + TOL >= x).reduce((m, l) => Math.max(m, l.y), -Infinity);
  const unten = linien.h.filter((l) => l.y > y && l.x0 - TOL <= x && l.x1 + TOL >= x).reduce((m, l) => Math.min(m, l.y), Infinity);
  if (![links, rechts, oben, unten].every(Number.isFinite)) return null;
  const z = { x0: links, y0: oben, x1: rechts, y1: unten };
  if (z.x1 - z.x0 < 3 || z.y1 - z.y0 < 3) return null;
  if (z.x1 - z.x0 > MAX_ZELLE_BREITE * seite.breite || z.y1 - z.y0 > MAX_ZELLE_HOEHE * seite.hoehe) return null;
  return z;
}

/** Die Zelle, in der ein Kasten (z. B. ein Stichwort) steht. */
export function zelleUm(linien: Linien, b: Box, seite: { breite: number; hoehe: number }): Box | null {
  return zelleAn(linien, (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2, seite);
}

/** Nachbarzelle rechts bzw. unten (gleiche Zeile/Spalte), oder null. */
export function nachbar(linien: Linien, z: Box, richtung: "rechts" | "unten", seite: { breite: number; hoehe: number }): Box | null {
  if (richtung === "rechts") return zelleAn(linien, z.x1 + 1.5, (z.y0 + z.y1) / 2, seite);
  return zelleAn(linien, (z.x0 + z.x1) / 2, z.y1 + 1.5, seite);
}

/**
 * Spalte einer Tabelle ab der Kopfzelle: die Zellen darüber bzw. darunter, solange sie genau so breit sind wie die
 * Kopfzelle (gleiche senkrechte Linien links und rechts). Endet an einer breiteren/schmaleren Zelle (z. B. Blattformat-
 * Feld über der Änderungstabelle) oder wo die Linien aufhören. Unabhängig von der Lage auf dem Blatt.
 */
export function spalteZellen(linien: Linien, kopf: Box, richtung: "oben" | "unten", seite: { breite: number; hoehe: number }, max = 60): Box[] {
  const start = zelleUm(linien, kopf, seite);
  if (!start) return [];
  const cx = (start.x0 + start.x1) / 2;
  const out: Box[] = [];
  let z: Box = start;
  for (let i = 0; i < max; i++) {
    const n = richtung === "oben" ? zelleAn(linien, cx, z.y0 - 1.5, seite) : zelleAn(linien, cx, z.y1 + 1.5, seite);
    if (!n || Math.abs(n.x0 - start.x0) > 2 || Math.abs(n.x1 - start.x1) > 2) break;
    out.push(n);
    z = n;
  }
  return out;
}

export const innen = (z: Box, b: Box) => {
  const cx = (b.x0 + b.x1) / 2;
  const cy = (b.y0 + b.y1) / 2;
  return cx > z.x0 && cx < z.x1 && cy > z.y0 && cy < z.y1;
};

export type Richtung = "auto" | "selbe" | "rechts" | "unten";

/**
 * Wo steht der Wert zum Stichwort? `inhalt(zelle)` liefert die Textkästen einer Zelle ohne das Stichwort selbst;
 * `istStichwort(text)` erkennt Beschriftungen (dann ist eine Nachbarzelle kein Wert, sondern ein weiterer Kopf).
 * Liefert die Zellen mit Wert in der Reihenfolge des Lesens (bei „rechts“ bis zu `maxRechts` Zellen: „Datum | Name“).
 */
export function wertZellen(
  linien: Linien,
  zelle: Box,
  seite: { breite: number; hoehe: number },
  inhalt: (z: Box) => { box: Box; text: string }[],
  istStichwort: (text: string) => boolean,
  richtung: Richtung = "auto",
  maxRechts = 2,
  maxUnten = 1,
): Box[] {
  const wert = (t: { text: string }[]) => t.some((x) => !istStichwort(x.text));
  // eine Zelle, die mit einer Beschriftung beginnt („Teilenummer: …“, „Datum“), ist ein eigenes Feld, kein Wert
  const nurKopf = (t: { box: Box; text: string }[]) => {
    if (!t.length) return false;
    const erstes = [...t].sort((x, y) => x.box.y0 - y.box.y0 || x.box.x0 - y.box.x0)[0]!;
    return istStichwort(erstes.text) || t.every((x) => istStichwort(x.text));
  };
  const eigen = wert(inhalt(zelle));
  if ((richtung === "auto" && eigen) || richtung === "selbe") return eigen ? [zelle] : [];
  const rechtsListe: Box[] = [];
  if (richtung === "auto" || richtung === "rechts") {
    let z: Box | null = zelle;
    for (let i = 0; i < maxRechts; i++) {
      z = z ? nachbar(linien, z, "rechts", seite) : null;
      if (!z || Math.abs(z.y0 - zelle.y0) > 2 || Math.abs(z.y1 - zelle.y1) > 2) break;
      const t = inhalt(z);
      if (nurKopf(t)) break; // Kopfzeile einer Tabelle: der Wert steht darunter
      if (wert(t)) rechtsListe.push(z);
    }
    if (rechtsListe.length || richtung === "rechts") return rechtsListe;
  }
  // darunter: bei einem Spaltenkopf („Name“ über „Datum | Name“) bis zu `maxUnten` Zellen der Spalte, bis zur nächsten Beschriftung
  const unten: Box[] = [];
  let u: Box | null = zelle;
  for (let i = 0; i < maxUnten; i++) {
    u = u ? nachbar(linien, u, "unten", seite) : null;
    if (!u) break;
    const t = inhalt(u);
    if (nurKopf(t)) break;
    if (wert(t)) unten.push(u);
  }
  return unten;
}

/**
 * Inhalt der Zelle, in der das Stichwort selbst steht: nur was HINTER ihm in derselben Zeile oder UNTER ihm in seiner
 * Spalte steht. Die Spalte reicht bis zum nächsten Stichwort in derselben Zeile („Projekt:   Firma:“ nebeneinander, die
 * Werte darunter). Unter dem Stichwort zählt nur ein zusammenhängender Block; die nächste Beschriftung beendet ihn.
 */
export function nachDemStichwort<T extends { box: Box; text: string }>(kaesten: T[], label: Box, istStichwort: (text: string) => boolean): T[] {
  const hoehe = Math.max(label.y1 - label.y0, 4);
  const lcy = (label.y0 + label.y1) / 2;
  const zeile = (k: T) => Math.abs((k.box.y0 + k.box.y1) / 2 - lcy) < 0.6 * hoehe;
  // rechte Grenze: das nächste Stichwort rechts in derselben Zeile
  const grenze = kaesten.filter((k) => zeile(k) && k.box.x0 >= label.x1 - 1 && istStichwort(k.text)).reduce((m, k) => Math.min(m, k.box.x0), Infinity);
  const out: T[] = [];
  for (const k of kaesten.filter((x) => zeile(x) && x.box.x0 >= label.x1 - 1 && x.box.x0 < grenze).sort((a, b) => a.box.x0 - b.box.x0)) {
    if (istStichwort(k.text)) break;
    out.push(k);
  }
  const unter = kaesten
    .filter((k) => !zeile(k) && (k.box.y0 + k.box.y1) / 2 > label.y1 && k.box.x0 >= label.x0 - 1.5 * hoehe && k.box.x0 < grenze)
    .sort((a, b) => a.box.y0 - b.box.y0 || a.box.x0 - b.box.x0);
  let unterkante = label.y1;
  for (const k of unter) {
    if (istStichwort(k.text)) break;
    if (k.box.y0 - unterkante > 1.5 * hoehe) break; // große Lücke: der Wert ist zu Ende
    out.push(k);
    unterkante = Math.max(unterkante, k.box.y1);
  }
  return out;
}
