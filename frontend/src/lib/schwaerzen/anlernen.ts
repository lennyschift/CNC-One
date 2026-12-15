/**
 * Anlernen im Schwärz-Editor (CNC One): zu einem von Hand gezogenen Bereich eine REGEL vorschlagen, die denselben Bereich
 * künftig von selbst findet — über ein Stichwort, nicht über die Lage auf dem Blatt. Der Nutzer wählt einen Vorschlag,
 * kann das Stichwort und die Richtung ändern und sieht vor dem Speichern, was die Regel auf dieser Zeichnung findet.
 */
import type { PDFDocumentProxy } from "pdfjs-dist";
import type { PageRenderer } from "./renderer";
import type { RuleSet } from "./rules";
import { assembleLines, detectTextRules, type Line } from "./textRules";
import { toPageTextItems, type PageTextItem } from "./textItems";
import { linienDerSeite } from "./linienSeite";
import { ohneSchrift, zelleAn, type Box, type Linien, type Richtung } from "./zellen";
import type { NormRect } from "./types";

export type Liste = "cellKeywords" | "labelRightKeywords" | "headerKeywords" | "directKeywords";

export interface SeitenDaten {
  items: PageTextItem[];
  lines: Line[];
  linien: Linien;
  breite: number;
  hoehe: number;
}

export interface Vorschlag {
  liste: Liste;
  wort: string;
  richtung?: Richtung;
  /** Für die Anzeige: was die Regel tut. */
  text: string;
}

export async function seitenDaten(doc: PDFDocumentProxy, nr: number, renderer: PageRenderer): Promise<SeitenDaten> {
  const page = await doc.getPage(nr);
  const vp = page.getViewport({ scale: 1 });
  const items = toPageTextItems((await page.getTextContent()).items, vp.transform);
  const lines = assembleLines(items);
  const roh = await linienDerSeite(page, renderer).catch(() => ({ h: [], v: [] }));
  const linien = ohneSchrift(roh, lines.flatMap((l) => l.items.map((li) => li.geo.tight)));
  return { items, lines, linien, breite: vp.width, hoehe: vp.height };
}

const mitte = (b: Box) => ({ x: (b.x0 + b.x1) / 2, y: (b.y0 + b.y1) / 2 });
const drin = (z: Box, b: Box) => {
  const m = mitte(b);
  return m.x > z.x0 && m.x < z.x1 && m.y > z.y0 && m.y < z.y1;
};
const sauber = (t: string) => t.replace(/\s+/g, " ").trim().replace(/[:\s]+$/, "");
const brauchbar = (t: string) => t.length >= 2 && t.length <= 40 && /\p{L}/u.test(t);
// Sieht der Text wie eine Beschriftung aus (und nicht wie ein Wert, z. B. ein Name)? Bekanntes Wort, oder mit „:“ / „.“ am
// Ende oder zweisprachig mit „/“.
const BEKANNT = /^(datum|date|name|gez|gezeichnet|gezeich|gepr|geprüft|kontroll|kontr|norm|bearb|bearbeiter|erstellt|freigegeben|freig|konstrukteur|konstr|werkstoff|material|benennung|title|titel|projekt|project|firma|company|kunde|customer|abt|dept|abteilung|telefon|phone|e-?mail|index|rev|änderung|aenderung|maßstab|scale|status|drawn|checked|approved|designer)$/i;
const beschriftung = (t: string) => {
  const s = t.trim();
  return /:\s*$|\.\s*$|[/|]/.test(s) || BEKANNT.test(s.replace(/[.:\s]+$/, ""));
};

/** Texte (Textstücke) in einem Kasten, ohne die im Bereich selbst, gelesen von oben links. */
function texteIn(d: SeitenDaten, z: Box, ohne: Box | null): { box: Box; text: string }[] {
  const out: { box: Box; text: string }[] = [];
  for (const l of d.lines) for (const li of l.items) {
    if (!drin(z, li.geo.tight) || (ohne && drin(ohne, li.geo.tight)) || !/\S/u.test(li.item.str)) continue;
    out.push({ box: li.geo.tight, text: li.item.str });
  }
  return out.sort((a, b) => a.box.y0 - b.box.y0 || a.box.x0 - b.box.x0);
}

/** Vorschläge zu einem Bereich (normiert 0…1), die besten zuerst. */
export function vorschlaege(d: SeitenDaten, bereich: NormRect, mitKunde: boolean): Vorschlag[] {
  const W = d.breite;
  const H = d.hoehe;
  const b: Box = { x0: bereich.x0 * W, y0: bereich.y0 * H, x1: bereich.x1 * W, y1: bereich.y1 * H };
  const m = mitte(b);
  const seite = { breite: W, hoehe: H };
  const out: Vorschlag[] = [];
  const dazu = (v: Vorschlag) => {
    if (brauchbar(v.wort) && !out.some((x) => x.liste === v.liste && x.wort.toLowerCase() === v.wort.toLowerCase() && x.richtung === v.richtung)) out.push(v);
  };
  const zelle = zelleAn(d.linien, m.x, m.y, seite);
  if (zelle) {
    const eigen = texteIn(d, zelle, b)[0];
    if (eigen) dazu({ liste: "cellKeywords", wort: sauber(eigen.text), richtung: "selbe", text: `Inhalt der Zelle mit „${sauber(eigen.text)}“` });
    const links = zelleAn(d.linien, zelle.x0 - 1.5, m.y, seite);
    const lt = links ? texteIn(d, links, b) : [];
    if (lt.length && beschriftung(lt[0]!.text)) dazu({ liste: "cellKeywords", wort: sauber(lt.map((x) => x.text).join(" ")), richtung: "rechts", text: `Zelle rechts neben „${sauber(lt.map((x) => x.text).join(" "))}“` });
    const oben = zelleAn(d.linien, m.x, zelle.y0 - 1.5, seite);
    const ot = oben ? texteIn(d, oben, b) : [];
    if (ot.length && beschriftung(ot[0]!.text)) dazu({ liste: "cellKeywords", wort: sauber(ot.map((x) => x.text).join(" ")), richtung: "unten", text: `Zelle unter „${sauber(ot.map((x) => x.text).join(" "))}“` });
  } else {
    // kein Schriftfeld drumherum: Beschriftung links in derselben Zeile, sonst Text direkt darüber
    const zeile = d.lines.find((l) => l.items.some((li) => drin(b, li.geo.tight)));
    const links = zeile?.items.filter((li) => li.geo.tight.x1 <= b.x0 + 1).at(-1);
    if (links && beschriftung(links.item.str)) dazu({ liste: "labelRightKeywords", wort: sauber(links.item.str), text: `Felder rechts neben „${sauber(links.item.str)}“` });
    const darueber = d.lines
      .flatMap((l) => l.items)
      .filter((li) => li.geo.tight.y1 <= b.y0 + 1 && b.y0 - li.geo.tight.y1 < 3 * (li.geo.fs || 8) && li.geo.tight.x1 > b.x0 && li.geo.tight.x0 < b.x1)
      .sort((p, q) => q.geo.tight.y1 - p.geo.tight.y1)[0];
    if (darueber) dazu({ liste: "headerKeywords", wort: sauber(darueber.item.str), text: `Text unter „${sauber(darueber.item.str)}“` });
  }
  if (mitKunde) {
    const selbst = sauber(texteIn(d, b, null).map((x) => x.text).join(" "));
    if (selbst) dazu({ liste: "directKeywords", wort: selbst.slice(0, 40), text: `„${selbst.slice(0, 40)}“ selbst überall schwärzen (nur dieser Kunde)` });
  }
  return out;
}

const LEER: RuleSet = {
  version: 1, name: "Probe", directKeywords: [], headerKeywords: [], changeTableKeywords: [], labelRightKeywords: [], columnAboveKeywords: [],
  cellKeywords: [], cellDirections: {}, ausgabeFarbe: "weiss", ausgabeArt: "sw", detectEmail: false, detectPhone: false, logoThreshold: 0.45, logos: [],
  logoOptions: {}, disabledFolderLogos: [],
};

/** Was eine einzelne Regel auf dieser Seite findet (normiert 0…1) — für die Vorschau vor dem Speichern. */
export function regelProbe(d: SeitenDaten, v: Pick<Vorschlag, "liste" | "wort" | "richtung">): NormRect[] {
  const rules: RuleSet = { ...LEER, [v.liste]: [v.wort], cellDirections: v.richtung ? { [v.wort.toLowerCase().trim()]: v.richtung } : {} };
  return detectTextRules({ items: d.items, pageWidthPt: d.breite, pageHeightPt: d.hoehe, rules, linien: d.linien }).map((x) => ({
    x0: x.rect.x0 / d.breite, y0: x.rect.y0 / d.hoehe, x1: x.rect.x1 / d.breite, y1: x.rect.y1 / d.hoehe,
  }));
}
