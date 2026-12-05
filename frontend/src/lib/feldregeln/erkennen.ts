/**
 * Zeichnungserkennung nach Feldregeln (siehe regeln.ts). Grundlage ist der Text der Seite wie beim Schwärzen: die
 * Textstücke von pdf.js werden zu ZEILEN zusammengesetzt (assembleLines) und jede Zeile in TEXTBLÖCKE geteilt (Wörter mit
 * kleinem Abstand gehören zusammen, eine große Lücke trennt Tabellenzellen). So werden Stichwörter auch gefunden, wenn ein
 * CAD-Programm jeden Buchstaben einzeln schreibt. Die Tabellenlinien des Schriftfelds kommen aus dem Bild der Seite
 * (zellen.ts): ein Stichwort legt seine Zelle fest, der Wert steht dahinter, in derselben Zelle, rechts daneben oder darunter.
 *
 * Alle Maße in pt der angezeigten Seite (Ursprung oben links). Ergebnisse tragen zusätzlich die Lage als Anteil der Seite
 * (0…1) für die Markierung in der Zeichnungsansicht.
 */
import { assembleLines, type Line } from "../schwaerzen/textRules";
import type { PageTextItem } from "../schwaerzen/textItems";
import { zelleUm, wertZellen, nachDemStichwort, innen, type Box, type Linien, type Richtung } from "../schwaerzen/zellen";
import { FELD_IDS, type BereichMm, type Ecke, type FeldId, type FeldRegel } from "./regeln";
import { werkstoffNummer, ausDateiname } from "../erkennung.js";
import { datumAus } from "../mailtabelle.js";

export const PT_MM = 25.4 / 72;

export interface Segment {
  /** Text wie auf der Zeichnung (Groß-/Kleinschreibung erhalten, Leerraum zusammengefasst). */
  text: string;
  box: Box;
  fs: number;
  zeile: number;
  /** Anfang und Ende in der Zeile (Zeichen). */
  s: number;
  e: number;
}

export interface Zeile {
  line: Line;
  /** Text der Zeile wie auf der Zeichnung, gleich lang wie line.text (klein geschrieben). */
  orig: string;
  /** Lage jedes Zeichens (x von/bis). */
  x: [number, number][];
  /** Nummer des Textstücks je Zeichen (-1: Leerzeichen zwischen zwei Textstücken). */
  stueck: number[];
  y0: number;
  y1: number;
  fs: number;
}

export interface Seite {
  breite: number;
  hoehe: number;
  zeilen: Zeile[];
  segmente: Segment[];
  linien: Linien;
}

export interface Fund {
  wert: string;
  box: Box;
  /** Wie der Wert gefunden wurde, in Worten („Zelle rechts von „Material““). */
  wie: string;
}

export interface FeldErgebnis {
  wert: string;
  sicherheit: "hoch" | "mittel" | "niedrig";
  quelle: string;
  regelId: string;
  /** Lage als Anteil der Seite, für die Markierung. */
  lage: { x: number; y: number; b: number; h: number } | null;
}

export interface Regelsatz {
  quelle: "Kunde" | "Standard";
  regeln: FeldRegel[];
}

// ------------------------------------------------------------------ Seite aufbereiten

/** Zeilen und Textblöcke aus den Textstücken der Seite; `linien` aus dem Bild (zellen.ts). */
export function seiteBauen(items: readonly PageTextItem[], linien: Linien, breite: number, hoehe: number): Seite {
  const lines = assembleLines(items);
  const zeilen: Zeile[] = lines.map((line) => {
    const n = line.text.length;
    const orig = [...line.text];
    const x: [number, number][] = Array.from({ length: n }, () => [0, 0] as [number, number]);
    const stueck: number[] = Array(n).fill(-1);
    let y0 = Infinity, y1 = -Infinity, fs = 0;
    line.items.forEach((li, k) => {
      const t = li.geo.tight;
      y0 = Math.min(y0, t.y0);
      y1 = Math.max(y1, t.y1);
      fs = Math.max(fs, li.geo.fs);
      const str = li.item.str;
      const laenge = li.end - li.start;
      for (let i = 0; i < laenge; i++) {
        const ch = laenge === str.length ? str[i]! : line.text[li.start + i]!;
        orig[li.start + i] = /\s/u.test(ch) ? " " : ch;
        stueck[li.start + i] = k;
        x[li.start + i] = [t.x0 + ((t.x1 - t.x0) * i) / Math.max(1, laenge), t.x0 + ((t.x1 - t.x0) * (i + 1)) / Math.max(1, laenge)];
      }
      // eingefügtes Leerzeichen zwischen zwei Textstücken: von hier bis zum nächsten
      const naechstes = line.items[k + 1];
      for (let i = li.end; naechstes && i < naechstes.start; i++) x[i] = [t.x1, naechstes.geo.tight.x0];
    });
    return { line, orig: orig.join(""), x, stueck, y0, y1, fs: fs || 8 };
  });
  const segmente: Segment[] = [];
  zeilen.forEach((z, zi) => {
    // Wörter (Läufe ohne Leerzeichen), dann zu Blöcken: im selben Textstück trennen nur mehrere Leerzeichen, zwischen zwei
    // Textstücken eine große Lücke (neue Zelle); kleine Lücken sind Wort- oder Buchstabenabstand
    const woerter: { s: number; e: number }[] = [];
    for (const m of z.orig.matchAll(/\S+/gu)) woerter.push({ s: m.index!, e: m.index! + m[0].length });
    let block: { s: number; e: number } | null = null;
    const fertig = () => {
      if (!block) return;
      const text = z.orig.slice(block.s, block.e).replace(/\s+/g, " ").trim();
      if (text) segmente.push({ text, box: { x0: z.x[block.s]![0], y0: z.y0, x1: z.x[block.e - 1]![1], y1: z.y1 }, fs: z.fs, zeile: zi, s: block.s, e: block.e });
      block = null;
    };
    for (const w of woerter) {
      if (block) {
        const luecke = z.x[w.s]![0] - z.x[block.e - 1]![1];
        const leer = w.s - block.e;
        const anderesStueck = z.stueck[w.s] !== z.stueck[block.e - 1];
        if ((anderesStueck && luecke > 0.9 * z.fs) || leer >= 3) fertig();
      }
      block = block ? { s: block.s, e: w.e } : { s: w.s, e: w.e };
    }
    fertig();
  });
  return { breite, hoehe, zeilen, segmente, linien };
}

/**
 * Seite aus Textstücken im alten Format { text, x, y, b, h } (Anteile der Seite, y = Oberkante), z. B. aus Testdaten.
 */
export function seiteAusElementen(alt: { breite: number; hoehe: number; elemente: { text: string; x: number; y: number; b: number; h: number }[]; linien?: Linien }): Seite {
  const W = alt.breite, H = alt.hoehe;
  const items: PageTextItem[] = alt.elemente.map((e) => {
    const fs = e.h * H;
    const grund = (e.y + e.h) * H;
    return {
      str: e.text,
      matrix: [fs, 0, 0, -fs, e.x * W, grund],
      bbox: { x0: e.x * W, y0: e.y * H, x1: (e.x + e.b) * W, y1: grund },
      fontSize: fs,
      widthPt: e.b * W,
    };
  });
  return seiteBauen(items, alt.linien ?? { h: [], v: [] }, W, H);
}

// ------------------------------------------------------------------ Stichwörter

const ZWEITSPRACHE = /^\s*[/|]\s*[\p{L} .-]{1,25}[.:]?\s*$/u;
const IST_DATUM = /^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$/;
/** Übliche Beschriftungen im Schriftfeld (auch wenn keine Regel sie sucht): solche Textblöcke sind nie ein Wert. */
const BESCHRIFTUNGEN = [
  "datum", "date", "name", "gez", "gezeichnet", "gepr", "geprüft", "norm", "bearb", "erstellt", "freigegeben", "maßstab", "massstab",
  "scale", "werkstoff", "material", "benennung", "title", "titel", "blatt", "sheet", "index", "rev", "änderung", "aenderung", "zust", "zustand",
  "drawn", "checked", "approved", "designer", "konstrukteur", "abt", "dept", "gewicht", "weight", "format", "ersatz für", "ersetzt durch",
  "teilenummer", "part number", "zeichnungsnummer", "drawing number", "artikelnummer", "article number", "status", "oberfläche", "surface",
  "allgemeintoleranz", "general tolerances", "projekt", "project", "firma", "company", "kunde", "customer", "von", "of", "page", "seite",
  "version", "zeichnungs-nr", "material-nr", "sachnummer", "benennung / description", "description",
];

const norm = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();
const kern = (s: string) => norm(s).replace(/\s*[/|].*$/, "").replace(/[.:\s]+$/, "");
const esc = (c: string) => c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Suchmuster zu einem Stichwort: ganze Wörter, Leerzeichen/Sperrschrift egal, Punkt/Doppelpunkt am Ende freiwillig. */
export function stichwortMuster(kw: string): RegExp | null {
  const n = norm(kw).replace(/[.:]+$/, "");
  if (!n) return null;
  const body = [...n].map((c) => (c === " " ? "\\s*" : esc(c))).join("\\s?");
  return new RegExp(`(?<![\\p{L}\\p{N}])${body}\\.?(?![\\p{L}\\p{N}])`, "gu");
}

export function stichwortPruefer(regeln: readonly FeldRegel[]): (text: string) => boolean {
  const alle = new Set([...BESCHRIFTUNGEN, ...regeln.flatMap((r) => r.stichworte.map(kern))].filter(Boolean));
  return (text: string) => {
    if (ZWEITSPRACHE.test(text)) return true;
    const k = kern(text);
    if (!k) return false;
    if (alle.has(k)) return true;
    // „Material-Nr.: …“ beginnt mit einer Beschriftung und Doppelpunkt
    return [...alle].some((a) => a.length >= 3 && k.startsWith(a) && /^\s*[:]/.test(norm(text).slice(a.length)));
  };
}

// ------------------------------------------------------------------ Werte prüfen

const PRUEFEN: Record<FeldId, (v: string) => boolean> = {
  teilenummer: (v) => /\d/.test(v) && v.length <= 60 && !IST_DATUM.test(v),
  zeichnungsnr: (v) => /\d/.test(v) && v.length <= 60 && !IST_DATUM.test(v),
  revision: (v) => v.length <= 10 && /^[\p{L}\d][\p{L}\d.\-/ ]*$/u.test(v),
  bezeichnung: (v) => /\p{L}{2,}/u.test(v) && v.length <= 150,
  werkstoff: (v) => v.length <= 150 && /[\p{L}\d]/u.test(v),
  oberflaeche: (v) => v.length <= 150 && /[\p{L}\d]/u.test(v),
  waermebehandlung: (v) => v.length <= 150 && /[\p{L}\d]/u.test(v),
  toleranz: (v) => v.length <= 80 && /[\p{L}\d]/u.test(v),
  zeichnungsdatum: (v) => !!datumAus(v),
  gewicht: (v) => /\d/.test(v) && v.length <= 40,
  konstrukteur: (v) => /\p{L}{2,}/u.test(v) && v.length <= 60 && !IST_DATUM.test(v),
  telefon: (v) => (v.match(/\d/g) ?? []).length >= 3 && v.length <= 40 && /^[+\d\s()/.\-]+$/.test(v),
  abteilung: (v) => /[\p{L}\d]/u.test(v) && v.length <= 60 && !IST_DATUM.test(v),
  kunde: (v) => /\p{L}{2,}/u.test(v) && v.length <= 100,
};
export const wertPasst = (feld: FeldId, wert: string) => !!wert.trim() && PRUEFEN[feld](wert.trim());

// ------------------------------------------------------------------ Regeln anwenden

const vereinigung = (bs: Box[]): Box => ({ x0: Math.min(...bs.map((b) => b.x0)), y0: Math.min(...bs.map((b) => b.y0)), x1: Math.max(...bs.map((b) => b.x1)), y1: Math.max(...bs.map((b) => b.y1)) });
const mitte = (b: Box) => ({ x: (b.x0 + b.x1) / 2, y: (b.y0 + b.y1) / 2 });

/** Textblöcke in Lesereihenfolge zu einem Wert (Zeilen nacheinander). */
function verbinden(teile: { box: Box; text: string }[]): { text: string; box: Box } | null {
  if (!teile.length) return null;
  const sortiert = [...teile].sort((a, b) => {
    const h = Math.max(4, Math.min(a.box.y1 - a.box.y0, b.box.y1 - b.box.y0));
    return Math.abs(mitte(a.box).y - mitte(b.box).y) < 0.5 * h ? a.box.x0 - b.box.x0 : a.box.y0 - b.box.y0;
  });
  return { text: sortiert.map((t) => t.text.trim()).join(" ").replace(/\s+/g, " ").trim(), box: vereinigung(sortiert.map((t) => t.box)) };
}

interface Kontext {
  istStichwort: (t: string) => boolean;
}

/** Lage der Zeichen [s, e) einer Zeile. */
function zeichenBox(z: Zeile, s: number, e: number): Box {
  return { x0: z.x[s]![0], y0: z.y0, x1: z.x[Math.max(s, e - 1)]![1], y1: z.y1 };
}

/** Alle Treffer eines Stichworts mit dem Wert dazu (der Schriftfeld-Treffer weiter unten auf der Seite zuerst). */
function stichwortFunde(seite: Seite, regel: FeldRegel, ctx: Kontext): Fund[] {
  const dims = { breite: seite.breite, hoehe: seite.hoehe };
  const out: Fund[] = [];
  for (const kw of regel.stichworte) {
    const re = stichwortMuster(kw);
    if (!re) continue;
    const treffer: { zi: number; s: number; e: number }[] = [];
    seite.zeilen.forEach((z, zi) => {
      re.lastIndex = 0;
      for (const m of z.line.text.matchAll(re)) treffer.push({ zi, s: m.index!, e: m.index! + m[0].length });
    });
    treffer.sort((a, b) => seite.zeilen[b.zi]!.y0 - seite.zeilen[a.zi]!.y0);
    for (const t of treffer) {
      const z = seite.zeilen[t.zi]!;
      const seg = seite.segmente.find((x) => x.zeile === t.zi && t.s >= x.s && t.s < x.e);
      // nur am Anfang eines Textblocks (oder nach „/“ einer zweisprachigen Beschriftung), nicht mitten im Satz
      const davor = seg ? z.orig.slice(seg.s, t.s).trim() : "";
      if (davor && !/[/|]$/.test(davor) && !ctx.istStichwort(davor)) continue;
      const label = zeichenBox(z, t.s, t.e);
      const r = regel.richtung;
      const funde: Fund[] = [];
      // 1) dahinter im selben Textblock: „Werkstoff: 1.4301“, „Rev. B“
      if (seg && (r === "auto" || r === "selbe")) {
        const roh = z.orig.slice(t.e, seg.e).replace(/^[/|]\s*[\p{L} .-]{1,25}(?=[.:])/u, "");
        const mitDoppelpunkt = /^\s*\.?\s*:/.test(roh);
        // eine weitere Angabe im selben Textblock („ISO 2768-mK · entgratet“) gehört nicht dazu
        const rest = roh.replace(/^[\s.:#=–-]+/u, "").split(/\s+[·|;]\s+|\s{3,}/)[0]!.trim();
        // ohne Doppelpunkt nur bei Nummern („Rev. B“, „Sach-Nr. 4711“) oder fest vorgegebener Richtung „dahinter“
        const ohneGeht = r === "selbe" || ["teilenummer", "zeichnungsnr", "revision", "gewicht", "zeichnungsdatum"].includes(regel.feld);
        if (rest && (mitDoppelpunkt || ohneGeht) && !ZWEITSPRACHE.test(rest) && !ctx.istStichwort(rest)) {
          const anfang = z.orig.indexOf(rest, t.e);
          funde.push({ wert: rest, box: anfang >= 0 ? zeichenBox(z, anfang, anfang + rest.length) : seg.box, wie: `hinter „${kw}“` });
        }
      }
      // 2) Zellen des Schriftfelds
      const zelle = zelleUm(seite.linien, label, dims);
      if (zelle && !funde.length) {
        const imKasten = (k: Box) => seite.segmente.filter((x) => x !== seg && innen(k, x.box)).map((x) => ({ box: x.box, text: x.text }));
        const inhalt = (k: Box) => (k === zelle ? nachDemStichwort(imKasten(k), label, ctx.istStichwort) : imKasten(k));
        const zellen = wertZellen(seite.linien, zelle, dims, inhalt, ctx.istStichwort, r, regel.feld === "konstrukteur" ? 2 : 1, 1);
        let teile = zellen.flatMap((k) => inhalt(k)).filter((x) => !ctx.istStichwort(x.text));
        if (regel.feld === "konstrukteur") teile = teile.filter((x) => !IST_DATUM.test(x.text.trim()));
        const v = verbinden(teile);
        if (v) {
          const wo = zellen[0] === zelle ? "in der Zelle" : Math.abs(zellen[0]!.y0 - zelle.y0) < 2 ? "Zelle rechts" : "Zelle darunter";
          funde.push({ wert: v.text, box: v.box, wie: `${wo} von „${kw}“` });
        }
      }
      // 3) ohne Zelle: rechts in derselben Zeile, sonst darunter
      if (!funde.length && !zelle && r !== "selbe") {
        const fs = z.fs;
        if (r === "auto" || r === "rechts") {
          const rechts = seite.segmente
            .filter((x) => x.zeile === t.zi && x.s >= (seg ? seg.e : t.e) && x.box.x0 - label.x1 < 0.35 * seite.breite)
            .sort((a, b) => a.s - b.s)[0];
          if (rechts && !ctx.istStichwort(rechts.text)) funde.push({ wert: rechts.text, box: rechts.box, wie: `rechts neben „${kw}“` });
        }
        if (!funde.length && (r === "auto" || r === "unten")) {
          const unten = seite.segmente
            .filter((x) => x.box.y0 > label.y1 - 0.3 * fs && x.box.y0 - label.y1 < 3 * fs && x.box.x0 < label.x1 + 3 * fs && x.box.x1 > label.x0 - fs)
            .sort((a, b) => a.box.y0 - b.box.y0 || Math.abs(a.box.x0 - label.x0) - Math.abs(b.box.x0 - label.x0))[0];
          if (unten && !ctx.istStichwort(unten.text)) funde.push({ wert: unten.text, box: unten.box, wie: `unter „${kw}“` });
        }
      }
      out.push(...funde);
    }
  }
  return out;
}

/** Bereich einer festen Stelle in pt auf dieser Seite. */
export function bereichBox(b: BereichMm, seite: Pick<Seite, "breite" | "hoehe">): Box {
  const wmm = seite.breite * PT_MM, hmm = seite.hoehe * PT_MM;
  const x0 = b.ecke.endsWith("r") ? wmm - b.dx : b.dx;
  const y0 = b.ecke.startsWith("u") ? hmm - b.dy : b.dy;
  return { x0: x0 / PT_MM, y0: y0 / PT_MM, x1: (x0 + b.b) / PT_MM, y1: (y0 + b.h) / PT_MM };
}

/** Feste Stelle zu einem Kasten (pt): von der nächsten Blattecke aus in mm. */
export function bereichAus(box: Box, seite: Pick<Seite, "breite" | "hoehe">, randMm = 1.5): BereichMm {
  const m = mitte(box);
  const rechts = m.x >= seite.breite / 2, unten = m.y >= seite.hoehe / 2;
  const ecke = `${unten ? "u" : "o"}${rechts ? "r" : "l"}` as Ecke;
  const wmm = seite.breite * PT_MM, hmm = seite.hoehe * PT_MM;
  const x0 = box.x0 * PT_MM - randMm, y0 = box.y0 * PT_MM - randMm;
  const r2 = (v: number) => Math.round(v * 10) / 10;
  return { ecke, dx: r2(rechts ? wmm - x0 : x0), dy: r2(unten ? hmm - y0 : y0), b: r2((box.x1 - box.x0) * PT_MM + 2 * randMm), h: r2((box.y1 - box.y0) * PT_MM + 2 * randMm) };
}

function bereichFunde(seite: Seite, regel: FeldRegel, ctx: Kontext): Fund[] {
  if (!regel.bereich) return [];
  const k = bereichBox(regel.bereich, seite);
  const v = verbinden(seite.segmente.filter((x) => innen(k, x.box) && !ctx.istStichwort(x.text)));
  return v ? [{ wert: v.text, box: v.box, wie: "feste Stelle" }] : [];
}

function musterFunde(seite: Seite, regel: FeldRegel): Fund[] {
  const unten = [...seite.segmente].sort((a, b) => b.box.y0 - a.box.y0);
  if (regel.muster === "@werkstoff") {
    return unten.filter((x) => werkstoffNummer(x.text, { allgemein: false })).map((x) => ({ wert: x.text, box: x.box, wie: "bekannter Werkstoff" }));
  }
  let re: RegExp;
  try { re = new RegExp(regel.muster ?? "", "iu"); } catch { return []; }
  const out: Fund[] = [];
  for (const x of unten) {
    const m = re.exec(x.text);
    if (m) out.push({ wert: (m[1] ?? m[0]).replace(/\s+/g, " ").trim(), box: x.box, wie: "Muster" });
  }
  return out;
}

/** Erster brauchbarer Wert einer Regel auf dieser Seite (oder null). */
export function regelAnwenden(seite: Seite, regel: FeldRegel, ctx: Kontext): Fund | null {
  const funde = regel.art === "bereich" ? bereichFunde(seite, regel, ctx) : regel.art === "muster" ? musterFunde(seite, regel) : stichwortFunde(seite, regel, ctx);
  return funde.find((f) => wertPasst(regel.feld, f.wert)) ?? null;
}

const lage = (b: Box, seite: Seite) => ({ x: b.x0 / seite.breite, y: b.y0 / seite.hoehe, b: (b.x1 - b.x0) / seite.breite, h: (b.y1 - b.y0) / seite.hoehe });

/**
 * Alle Felder einer Zeichnung. `saetze`: zuerst der Regelsatz des Kunden, dann der Standard; je Feld gilt die erste Regel,
 * die etwas findet. Zuletzt hilft der Dateiname (Teilenummer, Bezeichnung, Revision), mit niedriger Sicherheit.
 */
export function felderErkennen(seite: Seite, saetze: readonly Regelsatz[], dateiname = ""): { felder: Partial<Record<FeldId, FeldErgebnis>>; werkstoffNr: string } {
  const ctx: Kontext = { istStichwort: stichwortPruefer(saetze.flatMap((s) => s.regeln)) };
  const felder: Partial<Record<FeldId, FeldErgebnis>> = {};
  for (const feld of FELD_IDS) {
    suche: for (const satz of saetze) {
      for (const regel of satz.regeln) {
        if (regel.feld !== feld || !regel.aktiv) continue;
        const f = regelAnwenden(seite, regel, ctx);
        if (!f) continue;
        felder[feld] = {
          wert: f.wert,
          sicherheit: satz.quelle === "Kunde" || regel.art === "stichwort" ? "hoch" : "mittel",
          quelle: `${satz.quelle === "Kunde" ? "Regel des Kunden" : "Standard"}: ${f.wie}`,
          regelId: regel.id,
          lage: lage(f.box, seite),
        };
        break suche;
      }
    }
  }
  const datei = ausDateiname(dateiname);
  const raten = (feld: FeldId, wert: string) => {
    if (!felder[feld] && wert) felder[feld] = { wert, sicherheit: "niedrig", quelle: "Dateiname", regelId: "", lage: null };
  };
  raten("teilenummer", datei.teilenummer);
  raten("bezeichnung", datei.bezeichnung);
  raten("revision", datei.revision);
  return { felder, werkstoffNr: werkstoffNummer(felder.werkstoff?.wert ?? "") };
}

/** Was eine einzelne Regel auf der Seite findet (Vorschau beim Anlernen und im Regel-Editor). */
export function regelProbe(seite: Seite, regel: FeldRegel, alleRegeln: readonly FeldRegel[] = []): (Fund & { lage: FeldErgebnis["lage"] }) | null {
  const f = regelAnwenden(seite, regel, { istStichwort: stichwortPruefer([regel, ...alleRegeln]) });
  return f ? { ...f, lage: lage(f.box, seite) } : null;
}
