/**
 * Anlernen der Zeichnungserkennung (wie beim Schwärzen): der Nutzer klickt den Wert in der Zeichnung an oder zieht einen
 * Rahmen darum und wählt das Feld. Vorgeschlagen werden Regeln, die den Wert künftig von selbst finden — zuerst über ein
 * Stichwort (Beschriftung in derselben Zelle, links daneben oder darüber), zuletzt als feste Stelle. Jeder Vorschlag zeigt,
 * was er auf dieser Zeichnung findet; passende stehen vorne.
 */
import { zelleAn, innen, type Box } from "../schwaerzen/zellen";
import { bereichAus, regelProbe, stichwortPruefer, type Fund, type Seite, type Segment } from "./erkennen";
import { neueId, type FeldId, type FeldRegel } from "./regeln";
import type { Richtung } from "../schwaerzen/zellen";

export interface Vorschlag {
  regel: FeldRegel;
  /** Was die Regel tut, in Worten. */
  text: string;
  probe: (Fund & { lage: { x: number; y: number; b: number; h: number } | null }) | null;
  /** Findet die Regel genau den gewählten Wert? */
  passt: boolean;
}

const norm = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();
const mitte = (b: Box) => ({ x: (b.x0 + b.x1) / 2, y: (b.y0 + b.y1) / 2 });
const lesen = (a: Segment, b: Segment) => (a.zeile === b.zeile ? a.box.x0 - b.box.x0 : a.box.y0 - b.box.y0);
// erster Teil einer zweisprachigen Beschriftung („Werkstoff / Material:“ → „Werkstoff“)
const beschriftungText = (t: string) => t.split(/\s*[/|]\s*/)[0]!.replace(/[:\s]+$/, "").trim();
const BEKANNT = /^(datum|date|name|gez|gezeichnet|gepr|geprüft|norm|bearb|erstellt|freigegeben|werkstoff|material|benennung|title|titel|projekt|project|kunde|customer|index|rev|revision|version|änderung|aenderung|maßstab|scale|status|gewicht|weight|oberfläche|surface|härte|teilenummer|sachnummer|zeichnungsnummer)$/i;
/** Sieht ein Textblock wie eine Beschriftung aus (nicht wie ein Wert)? */
export function beschriftungArtig(t: string, wert?: Segment, seg?: Segment): boolean {
  const s = t.trim();
  if (/:\s*$/.test(s) || /[/|]/.test(s) || BEKANNT.test(s.replace(/[.:\s]+$/, ""))) return true;
  if (!/\p{L}{2,}/u.test(s) || s.length > 40) return false;
  // kleiner geschrieben als der Wert, oder ohne Ziffern und kurz
  return (!!wert && !!seg && seg.fs < wert.fs * 0.95) || (!/\d/.test(s) && s.split(" ").length <= 4);
}

/** Textblöcke, die zu einer Auswahl gehören: im Rahmen (Mitte drin) oder am Klickpunkt (pt). */
export function auswahlSegmente(seite: Seite, a: Box): Segment[] {
  const flaeche = (a.x1 - a.x0) * (a.y1 - a.y0);
  if (flaeche > 4) {
    const drin = seite.segmente.filter((x) => innen(a, x.box));
    if (drin.length) return drin.sort(lesen);
  }
  const p = mitte(a);
  const treffer = seite.segmente.filter((x) => p.x >= x.box.x0 - 1 && p.x <= x.box.x1 + 1 && p.y >= x.box.y0 - 1 && p.y <= x.box.y1 + 1);
  if (treffer.length) return [treffer.sort((x, y) => (x.box.x1 - x.box.x0) - (y.box.x1 - y.box.x0))[0]!];
  return [];
}

/**
 * Vorschläge zu einer Auswahl (pt) für ein Feld. `andere`: alle übrigen Regeln (erkennen Beschriftungen als solche).
 * Liefert { wert, vorschlaege } – wert ist der gewählte Text (bei „Beschriftung: Wert“ nur der Wert).
 */
export function vorschlaege(seite: Seite, auswahl: Box, feld: FeldId, andere: readonly FeldRegel[] = []): { wert: string; box: Box | null; vorschlaege: Vorschlag[] } {
  const segs = auswahlSegmente(seite, auswahl);
  if (!segs.length) return { wert: "", box: null, vorschlaege: [] };
  const istSW = stichwortPruefer(andere);
  let wert = segs.map((x) => x.text).join(" ").replace(/\s+/g, " ").trim();
  const box: Box = { x0: Math.min(...segs.map((x) => x.box.x0)), y0: Math.min(...segs.map((x) => x.box.y0)), x1: Math.max(...segs.map((x) => x.box.x1)), y1: Math.max(...segs.map((x) => x.box.y1)) };
  const kandidaten: { stichwort: string; richtung: Richtung; text: string }[] = [];
  const dazu = (stichwort: string, richtung: Richtung, text: string) => {
    const s = beschriftungText(stichwort);
    if (s.length < 2 || s.length > 60 || !/\p{L}/u.test(s)) return;
    if (!kandidaten.some((k) => norm(k.stichwort) === norm(s) && k.richtung === richtung)) kandidaten.push({ stichwort: s, richtung, text: text.replace("{s}", s) });
  };
  // „Werkstoff: 1.4301“ in einem Textblock: Beschriftung und Wert trennen
  const doppelpunkt = segs.length === 1 ? /^([^:]*\p{L}[^:]*):\s*(.+)$/u.exec(wert) : null;
  if (doppelpunkt) {
    wert = doppelpunkt[2]!.trim();
    dazu(doppelpunkt[1]!, "selbe", "Wert hinter „{s}“");
  }
  const erstes = segs[0]!;
  const m = mitte(box);
  const dims = { breite: seite.breite, hoehe: seite.hoehe };
  const zelle = zelleAn(seite.linien, m.x, m.y, dims);
  const texteIn = (k: Box) => seite.segmente.filter((x) => innen(k, x.box) && !segs.includes(x)).sort(lesen);
  if (zelle) {
    const eigen = texteIn(zelle).filter((x) => (x.box.y1 <= box.y0 + 1 || x.box.x1 <= box.x0 + 1) && (istSW(x.text) || beschriftungArtig(x.text, erstes, x)));
    if (eigen[0]) dazu(eigen[0].text, "selbe", "in der Zelle mit „{s}“");
    const links = zelleAn(seite.linien, zelle.x0 - 1.5, m.y, dims);
    const lt = links ? texteIn(links) : [];
    if (lt[0] && (istSW(lt[0].text) || beschriftungArtig(lt[0].text, erstes, lt[0]))) dazu(lt[0].text, "rechts", "Zelle rechts von „{s}“");
    const oben = zelleAn(seite.linien, m.x, zelle.y0 - 1.5, dims);
    const ot = oben ? texteIn(oben) : [];
    if (ot[0] && (istSW(ot[0].text) || beschriftungArtig(ot[0].text, erstes, ot[0]))) dazu(ot[0].text, "unten", "Zelle unter „{s}“");
  }
  // ohne Zelle (oder zusätzlich): Beschriftung links in derselben Zeile, sonst darüber
  const links = seite.segmente.filter((x) => x.zeile === erstes.zeile && x.e <= erstes.s && !segs.includes(x)).sort((a, b) => b.s - a.s)[0];
  if (links && beschriftungArtig(links.text, erstes, links)) dazu(links.text, zelle ? "auto" : "rechts", "rechts neben „{s}“");
  const fs = erstes.fs;
  const darueber = seite.segmente
    .filter((x) => !segs.includes(x) && x.box.y1 <= box.y0 + 1 && box.y0 - x.box.y1 < 3 * fs && x.box.x1 > box.x0 - fs && x.box.x0 < box.x1 + fs)
    .sort((a, b) => b.box.y1 - a.box.y1)[0];
  if (darueber && beschriftungArtig(darueber.text, erstes, darueber)) dazu(darueber.text, zelle ? "auto" : "unten", "unter „{s}“");

  const regeln: { regel: FeldRegel; text: string }[] = kandidaten.map((k) => ({
    regel: { id: neueId(), feld, art: "stichwort", stichworte: [k.stichwort], richtung: k.richtung, aktiv: true },
    text: k.text,
  }));
  regeln.push({ regel: { id: neueId(), feld, art: "bereich", stichworte: [], richtung: "auto", bereich: bereichAus(box, seite), aktiv: true }, text: "feste Stelle auf dem Blatt (mm von der Ecke)" });
  const out = regeln.map(({ regel, text }) => {
    const probe = regelProbe(seite, regel, andere);
    return { regel, text, probe, passt: !!probe && norm(probe.wert) === norm(wert) };
  });
  // nur Vorschläge, die hier etwas finden; passende zuerst, die feste Stelle als letzte Wahl
  const brauchbar = out.filter((v) => v.probe);
  out.length = 0;
  out.push(...brauchbar);
  out.sort((a, b) => Number(b.passt) - Number(a.passt) || Number(a.regel.art === "bereich") - Number(b.regel.art === "bereich"));
  return { wert, box, vorschlaege: out };
}
