/**
 * Zeichnungserkennung nach Regeln, aufgebaut wie das Schwärzen: ein Standard-Regelsatz für alle Kunden (in den Stammdaten
 * änderbar) und je Kunde ein eigener, der vorgeht. Jede Regel hat ein ZIEL-FELD (Teilenummer, Rohmaterial, Oberfläche …)
 * und eine Art:
 *  - „stichwort“: ein oder mehrere Stichwörter („Material“, „Werkstoff“); der Wert steht hinter dem Stichwort, in seiner
 *    Zelle, in der Zelle rechts daneben oder darunter (wie die Zellen-Regel beim Schwärzen),
 *  - „bereich“: eine feste Stelle in mm von einer Blattecke (Schriftfelder sind auf A4 wie A3 gleich groß),
 *  - „muster“: ein Suchmuster über den ganzen Text (z. B. „ISO 2768-…“ oder bekannte Werkstoffe).
 * Hier nur das Format, die Ziel-Felder, Grenzen und der Standard; die Erkennung steht in erkennen.ts.
 */
import type { Richtung } from "../schwaerzen/zellen";

export type FeldId =
  | "teilenummer" | "zeichnungsnr" | "revision" | "bezeichnung" | "werkstoff" | "oberflaeche" | "waermebehandlung"
  | "toleranz" | "zeichnungsdatum" | "gewicht" | "konstrukteur" | "telefon" | "abteilung" | "kunde";

export interface FeldZiel {
  id: FeldId;
  label: string;
  /** Wohin der Wert in der Workbench geht (zur Anzeige). */
  ziel: string;
}

/** Felder, in die eine Regel schreiben kann (Reihenfolge = Anzeige). */
export const FELD_ZIELE: FeldZiel[] = [
  { id: "teilenummer", label: "Teilenummer", ziel: "Teilenummer des Bauteils" },
  { id: "zeichnungsnr", label: "Zeichnungsnummer", ziel: "Zeichnungsnummer des Bauteils" },
  { id: "revision", label: "Index / Revision", ziel: "Revision des Bauteils" },
  { id: "bezeichnung", label: "Bezeichnung", ziel: "Name des Bauteils" },
  { id: "werkstoff", label: "Rohmaterial (Werkstoff)", ziel: "Rohmaterial aus den Stammdaten" },
  { id: "oberflaeche", label: "Oberflächenbehandlung", ziel: "Angabe am Bauteil" },
  { id: "waermebehandlung", label: "Wärmebehandlung", ziel: "Angabe am Bauteil" },
  { id: "toleranz", label: "Allgemeintoleranz", ziel: "Angabe am Bauteil" },
  { id: "zeichnungsdatum", label: "Zeichnungsdatum", ziel: "Zeichnungsdatum des Bauteils" },
  { id: "gewicht", label: "Gewicht", ziel: "Angabe am Bauteil" },
  { id: "konstrukteur", label: "Konstrukteur", ziel: "Angabe am Bauteil, Ansprechpartner Konstruktion beim Kunden" },
  { id: "telefon", label: "Telefon (Konstrukteur)", ziel: "Telefon des Ansprechpartners Konstruktion" },
  { id: "abteilung", label: "Abteilung (Konstrukteur)", ziel: "Abteilung des Ansprechpartners Konstruktion" },
  { id: "kunde", label: "Kunde", ziel: "Kunde des Angebots (wenn noch leer)" },
];
export const FELD_IDS = FELD_ZIELE.map((f) => f.id);
export const feldLabel = (id: string) => FELD_ZIELE.find((f) => f.id === id)?.label ?? id;

export type RegelArt = "stichwort" | "bereich" | "muster";
export type Ecke = "ol" | "or" | "ul" | "ur";

/** Feste Stelle: Abstand der linken oberen Ecke des Bereichs von der gewählten Blattecke in mm, dazu Breite/Höhe in mm. */
export interface BereichMm {
  ecke: Ecke;
  dx: number;
  dy: number;
  b: number;
  h: number;
}

export interface FeldRegel {
  id: string;
  feld: FeldId;
  art: RegelArt;
  /** art „stichwort“: eins davon muss vorkommen (ganze Wörter, Groß-/Kleinschreibung egal). */
  stichworte: string[];
  /** art „stichwort“: wo der Wert steht. „auto“: hinter dem Stichwort, in seiner Zelle, rechts daneben, sonst darunter. */
  richtung: Richtung;
  bereich?: BereichMm;
  /** art „muster“: regulärer Ausdruck (die erste Klammer ist der Wert) oder „@werkstoff“ (bekannte Werkstoffe). */
  muster?: string;
  aktiv: boolean;
}

export const REGEL_GRENZEN = { maxRegeln: 200, maxStichworte: 30, maxLaenge: 80, maxMuster: 200 } as const;
export const RICHTUNG_TEXT: Record<Richtung, string> = {
  auto: "automatisch (dahinter, Zelle, rechts, darunter)",
  selbe: "in derselben Zelle / dahinter",
  rechts: "rechts daneben",
  unten: "darunter",
};
export const ART_TEXT: Record<RegelArt, string> = { stichwort: "Stichwort", bereich: "feste Stelle", muster: "Muster" };

let zaehler = 0;
export const neueId = () => `r${Date.now().toString(36)}${(zaehler++).toString(36)}`;

const sw = (feld: FeldId, stichworte: string[], richtung: Richtung = "auto"): FeldRegel => ({ id: `std-${feld}-${stichworte[0]}`.replace(/[^\w-]+/g, "_"), feld, art: "stichwort", stichworte, richtung, aktiv: true });

/** Standard für alle Kunden (in den Stammdaten änderbar): die üblichen deutschen und englischen Beschriftungen. */
export function standardRegeln(): FeldRegel[] {
  return [
    sw("teilenummer", ["Sachnummer", "Sach-Nr.", "Teilenummer", "Teile-Nr.", "Teil-Nr.", "Artikelnummer", "Artikel-Nr.", "Art.-Nr.", "Materialnummer", "Material-Nr.", "Ident-Nr.", "Identnummer", "Id.-No.", "Part No.", "Part Number", "P/N", "Item No.", "Item Number"]),
    sw("zeichnungsnr", ["Zeichnungsnummer", "Zeichnungs-Nr.", "Zeichn.-Nr.", "Zeichnung Nr.", "Zchn.-Nr.", "Drawing No.", "Drawing Number", "Dwg. No.", "Dwg No."]),
    sw("revision", ["Änderungsindex", "Änd.-Index", "Index", "Rev.", "Revision", "Ausgabe", "Version"]),
    sw("bezeichnung", ["Benennung", "Bezeichnung", "Teilebezeichnung", "Titel", "Title", "Description", "Designation", "Part Name"]),
    sw("werkstoff", ["Werkstoff", "Werkstoff-Nr.", "Material", "Raw Material", "Halbzeug"]),
    { id: "std-werkstoff-muster", feld: "werkstoff", art: "muster", stichworte: [], richtung: "auto", muster: "@werkstoff", aktiv: true },
    sw("oberflaeche", ["Oberfläche", "Oberflächenbehandlung", "Oberflächenschutz", "Beschichtung", "Finish", "Surface", "Surface Treatment", "Coating"]),
    sw("waermebehandlung", ["Wärmebehandlung", "Wärmebeh.", "Härte", "Vergütung", "Heat Treatment", "Hardness"]),
    sw("toleranz", ["Allgemeintoleranz", "Allgemeintoleranzen", "Freimaßtoleranz", "General Tolerance", "General Tolerances", "Tolerancing"]),
    { id: "std-toleranz-muster", feld: "toleranz", art: "muster", stichworte: [], richtung: "auto", muster: String.raw`ISO\s?2768[\s-]*[fmcv][HKL]?`, aktiv: true },
    sw("zeichnungsdatum", ["Datum", "Erstellt am", "Date"], "auto"),
    sw("gewicht", ["Gewicht", "Masse", "Weight", "Mass"]),
    sw("konstrukteur", ["Konstrukteur", "Konstr.", "Gezeichnet", "Gez.", "Bearb.", "Bearbeiter", "Erstellt", "Ersteller", "Drawn by", "Drawn", "Designer", "Designed by", "Created by"]),
    sw("telefon", ["Telefon", "Tel.", "Tel", "Phone", "Durchwahl"]),
    sw("abteilung", ["Abteilung", "Abt.", "Dept.", "Department", "Kostenstelle"]),
    sw("kunde", ["Kunde", "Auftraggeber", "Customer", "Client"]),
  ];
}

const text = (v: unknown, max: number = REGEL_GRENZEN.maxLaenge) => String(v ?? "").replace(/\s+/g, " ").trim().slice(0, max);
const zahl = (v: unknown, lo: number, hi: number) => {
  const n = Number(v);
  return Number.isFinite(n) ? Math.min(hi, Math.max(lo, Math.round(n * 100) / 100)) : null;
};

/** Eine Regel aus beliebiger Eingabe (Datenbank, Formular) prüfen; ungültige liefern null. */
export function regelBereinigen(roh: unknown): FeldRegel | null {
  const r = (roh && typeof roh === "object" ? roh : {}) as Partial<FeldRegel>;
  if (!FELD_IDS.includes(r.feld as FeldId)) return null;
  const art: RegelArt = r.art === "bereich" || r.art === "muster" ? r.art : "stichwort";
  const stichworte = [...new Set((Array.isArray(r.stichworte) ? r.stichworte : []).map((s) => text(s)).filter(Boolean))].slice(0, REGEL_GRENZEN.maxStichworte);
  const richtung: Richtung = ["auto", "selbe", "rechts", "unten"].includes(String(r.richtung)) ? (r.richtung as Richtung) : "auto";
  const regel: FeldRegel = { id: text(r.id, 40) || neueId(), feld: r.feld as FeldId, art, stichworte, richtung, aktiv: r.aktiv !== false };
  if (art === "stichwort" && !stichworte.length) return null;
  if (art === "bereich") {
    const b = r.bereich as Partial<BereichMm> | undefined;
    const ecke = ["ol", "or", "ul", "ur"].includes(String(b?.ecke)) ? (b!.ecke as Ecke) : null;
    const werte = [zahl(b?.dx, -2000, 2000), zahl(b?.dy, -2000, 2000), zahl(b?.b, 0.5, 2000), zahl(b?.h, 0.5, 2000)];
    if (!ecke || werte.some((x) => x === null)) return null;
    regel.bereich = { ecke, dx: werte[0]!, dy: werte[1]!, b: werte[2]!, h: werte[3]! };
  }
  if (art === "muster") {
    const m = text(r.muster, REGEL_GRENZEN.maxMuster);
    if (!m) return null;
    regel.muster = m;
  }
  return regel;
}

export function regelnBereinigen(roh: unknown): FeldRegel[] {
  return (Array.isArray(roh) ? roh : []).map(regelBereinigen).filter((r): r is FeldRegel => !!r).slice(0, REGEL_GRENZEN.maxRegeln);
}

/** Eine Regel in Worten (für Listen und Vorschläge). */
export function regelText(r: FeldRegel): string {
  if (r.art === "bereich" && r.bereich) {
    const ecke = { ol: "oben links", or: "oben rechts", ul: "unten links", ur: "unten rechts" }[r.bereich.ecke];
    return `feste Stelle ${r.bereich.dx} × ${r.bereich.dy} mm von ${ecke}, ${r.bereich.b} × ${r.bereich.h} mm`;
  }
  if (r.art === "muster") return r.muster === "@werkstoff" ? "bekannte Werkstoffe im ganzen Text" : `Muster ${r.muster}`;
  const w = r.stichworte.map((s) => `„${s}“`).join(", ");
  return `${w} → ${RICHTUNG_TEXT[r.richtung]}`;
}
