import { describe, it, expect } from "vitest";
import zeichnungen from "../testdaten/zeichnungen.json";
import { felderErkennen, seiteAusElementen, bereichBox, regelProbe, type Regelsatz } from "./erkennen";
import { vorschlaege } from "./anlernen";
import { standardRegeln, regelBereinigen, regelnBereinigen, type FeldRegel } from "./regeln";

/* eslint-disable @typescript-eslint/no-explicit-any */
const Z: any = zeichnungen;
const STANDARD: Regelsatz = { quelle: "Standard", regeln: standardRegeln() };
const werte = (r: { felder: Record<string, { wert: string } | undefined> }) => Object.fromEntries(Object.entries(r.felder).map(([k, v]) => [k, v!.wert]));
const regel = (x: Partial<FeldRegel>): FeldRegel => regelBereinigen({ aktiv: true, richtung: "auto", stichworte: [], art: "stichwort", ...x })!;

describe("Standardregeln an den eigenen Testzeichnungen", () => {
  it("deutsches Schriftfeld, Wert unter dem Stichwort", () => {
    const r = felderErkennen(seiteAusElementen(Z["ZZ-3D-001_Flansch.pdf"]), [STANDARD], "ZZ-3D-001_Flansch.pdf");
    expect(werte(r)).toMatchObject({
      bezeichnung: "Flansch DN25", teilenummer: "ZZ-3D-001", zeichnungsnr: "Z-ZZ-3D-001", revision: "B",
      werkstoff: "1.4404 (X2CrNiMo17-12-2)", oberflaeche: "gebeizt und passiviert", toleranz: "ISO 2768-mK", kunde: "ZZ Testkunde GmbH",
    });
    expect(r.werkstoffNr).toBe("1.4404");
    expect(r.felder.teilenummer).toMatchObject({ sicherheit: "hoch", quelle: expect.stringMatching(/^Standard/) });
    expect(r.felder.teilenummer!.lage).toMatchObject({ x: expect.any(Number), y: expect.any(Number) });
  });

  it("englisches Schriftfeld in einer Zeile", () => {
    const r = felderErkennen(seiteAusElementen(Z["ZZ-3D-002_Halteblock.pdf"]), [STANDARD]);
    expect(werte(r)).toMatchObject({
      bezeichnung: "Holding block", teilenummer: "ZZ-3D-002", zeichnungsnr: "D-77-0042", revision: "03",
      werkstoff: "EN AW-6082 T651", oberflaeche: "Anodized black", toleranz: "ISO 2768-f", kunde: "ZZ Example Ltd.",
    });
  });

  it("Wert rechts daneben, Angaben mit Doppelpunkt im Text", () => {
    const r = felderErkennen(seiteAusElementen(Z["ZZ-3D-003_Huelse.pdf"]), [STANDARD]);
    expect(werte(r)).toMatchObject({
      teilenummer: "ZZ-3D-003", bezeichnung: "Distanzhülse lang", zeichnungsnr: "ZN 3003-01", revision: "A2", werkstoff: "X5CrNi18-10", toleranz: "ISO 2768-mK",
    });
    expect(r.werkstoffNr).toBe("1.4301");
  });
});

describe("Text wie beim Schwärzen zusammengesetzt", () => {
  // jeder Buchstabe ein eigenes Textstück, wie es manche CAD-Programme schreiben
  const buchstaben = (text: string, x: number, y: number, h = 0.012) => [...text].map((c, i) => ({ text: c, x: x + i * h * 0.6 * (595 / 842), y, b: h * 0.6 * (595 / 842), h }));
  it("Stichwort und Wert aus einzelnen Buchstaben", () => {
    const seite = seiteAusElementen({ breite: 842, hoehe: 595, elemente: [...buchstaben("Material:", 0.6, 0.9), ...buchstaben("1.4301", 0.7, 0.9), ...buchstaben("Sach-Nr.", 0.6, 0.93), ...buchstaben("4711-22", 0.7, 0.93)] });
    expect(seite.segmente.map((s) => s.text)).toEqual(["Material:", "1.4301", "Sach-Nr.", "4711-22"]);
    expect(werte(felderErkennen(seite, [STANDARD]))).toMatchObject({ werkstoff: "1.4301", teilenummer: "4711-22" });
  });

  it("ein Stichwort mitten im Satz ist keine Beschriftung, ein Datum keine Teilenummer", () => {
    const seite = seiteAusElementen({ breite: 842, hoehe: 595, elemente: [
      { text: "Teilenummer", x: 0.1, y: 0.1, b: 0.1, h: 0.01 }, { text: "12.10.2026", x: 0.1, y: 0.112, b: 0.08, h: 0.01 },
      { text: "Material laut Anfrage beistellen", x: 0.1, y: 0.5, b: 0.3, h: 0.01 },
    ] });
    const r = felderErkennen(seite, [STANDARD]);
    expect(r.felder.teilenummer).toBeUndefined();
    expect(r.felder.werkstoff).toBeUndefined();
  });
});

// Erfundenes Schriftfeld mit Linien (pt, Seite 842 × 842): „Gez. | Datum | Name“, darunter „Werkstoff“, darunter der Wert
const W = 842;
const el = (text: string, x: number, y: number, b: number, h = 7) => ({ text, x: x / W, y: y / W, b: b / W, h: h / W });
const LINIEN = {
  h: [700, 715, 730, 760].map((y) => ({ y, x0: 400, x1: 600 })),
  v: [...[400, 600].map((x) => ({ x, y0: 700, y1: 760 })), ...[460, 520].map((x) => ({ x, y0: 700, y1: 715 }))],
};
const ZELLEN = { breite: W, hoehe: W, linien: LINIEN, elemente: [el("Gez.", 405, 704, 15), el("12.03.26", 470, 704, 35), el("Muster", 530, 704, 30), el("Werkstoff", 405, 717, 35, 6), el("1.4404 (X2CrNiMo17-12-2)", 410, 740, 120, 8)] };

describe("Konstrukteur mit Telefon und Abteilung", () => {
  it("Telefonnummer und Abteilung hinter ihrer Beschriftung", () => {
    const seite = seiteAusElementen({ breite: 842, hoehe: 595, elemente: [
      { text: "Konstrukteur: M. Muster", x: 0.6, y: 0.9, b: 0.12, h: 0.01 }, { text: "Tel.: +49 711 4711-22", x: 0.6, y: 0.92, b: 0.12, h: 0.01 },
      { text: "Abteilung: TE-3", x: 0.6, y: 0.94, b: 0.1, h: 0.01 }, { text: "Datum: 12.03.2026", x: 0.6, y: 0.96, b: 0.1, h: 0.01 },
    ] });
    expect(werte(felderErkennen(seite, [STANDARD]))).toMatchObject({ konstrukteur: "M. Muster", telefon: "+49 711 4711-22", abteilung: "TE-3", zeichnungsdatum: "12.03.2026" });
  });
});

describe("Zellen im Schriftfeld", () => {
  it("Werkstoff in der Zelle darunter, Konstrukteur rechts neben „Gez.“ ohne Datum", () => {
    const r = felderErkennen(seiteAusElementen(ZELLEN), [STANDARD]);
    expect(r.felder.werkstoff).toMatchObject({ wert: "1.4404 (X2CrNiMo17-12-2)", sicherheit: "hoch" });
    expect(r.felder.werkstoff!.quelle).toMatch(/Zelle darunter/);
    expect(r.felder.konstrukteur?.wert).toBe("Muster");
  });

  it("Richtung fest vorgegeben: „rechts“ findet unter dem Stichwort nichts", () => {
    const seite = seiteAusElementen(ZELLEN);
    expect(regelProbe(seite, regel({ feld: "werkstoff", stichworte: ["Werkstoff"], richtung: "unten" }))?.wert).toBe("1.4404 (X2CrNiMo17-12-2)");
    expect(regelProbe(seite, regel({ feld: "werkstoff", stichworte: ["Werkstoff"], richtung: "rechts" }))).toBeNull();
  });
});

// Schriftfeld eines Kunden mit eigener Beschriftung, die der Standard nicht kennt
const kundenSeite = (nr = "4711-0815-A", name = "Halter links", breite = 842, hoehe = 595) => seiteAusElementen({ breite, hoehe, elemente: [
  { text: "Ident-Nr. Kunde", x: 0.6, y: 0.9, b: 0.08, h: 0.01 }, { text: nr, x: 0.7, y: 0.9, b: 0.07, h: 0.012 },
  { text: "Teil", x: 0.6, y: 0.92, b: 0.03, h: 0.01 }, { text: name, x: 0.7, y: 0.92, b: 0.09, h: 0.012 },
  { text: "Sachnummer", x: 0.1, y: 0.9, b: 0.06, h: 0.01 }, { text: "INT-99", x: 0.1, y: 0.912, b: 0.04, h: 0.012 },
] });

describe("Regeln des Kunden mit Ziel-Feld", () => {
  it("ohne Kundenregel greift der Standard (interne Sachnummer)", () => {
    expect(felderErkennen(kundenSeite(), [STANDARD]).felder.teilenummer?.wert).toBe("INT-99");
  });

  it("Kundenregel geht vor: Stichwort „Ident-Nr. Kunde“ → Teilenummer, „Teil“ → Bezeichnung", () => {
    const kunde: Regelsatz = { quelle: "Kunde", regeln: [regel({ feld: "teilenummer", stichworte: ["Ident-Nr. Kunde"], richtung: "rechts" }), regel({ feld: "bezeichnung", stichworte: ["Teil"] })] };
    const r = felderErkennen(kundenSeite("4711-0999-B", "Halter rechts lang"), [kunde, STANDARD]);
    expect(werte(r)).toMatchObject({ teilenummer: "4711-0999-B", bezeichnung: "Halter rechts lang" });
    expect(r.felder.teilenummer!.quelle).toMatch(/^Regel des Kunden/);
  });

  it("feste Stelle in mm von der Ecke gilt auf A4 wie auf A3", () => {
    const a4 = kundenSeite("4711-0815-A", "Halter", 842, 595);
    const vorschlag = vorschlaege(a4, { x0: 0.705 * 842, y0: 0.905 * 595, x1: 0.71 * 842, y1: 0.91 * 595 }, "teilenummer");
    const stelle = vorschlag.vorschlaege.find((v) => v.regel.art === "bereich")!.regel;
    expect(stelle.bereich!.ecke).toBe("ur");
    // A3: dieselben Abstände von der rechten unteren Ecke
    const a3 = seiteAusElementen({ breite: 1191, hoehe: 842, elemente: [{ text: "9999-1", x: (1191 - (842 - 0.7 * 842)) / 1191, y: (842 - (595 - 0.9 * 595)) / 842, b: 0.05, h: 0.008 }] });
    expect(regelProbe(a3, stelle)?.wert).toBe("9999-1");
    expect(bereichBox(stelle.bereich!, a3).x1).toBeLessThanOrEqual(1191);
  });

  it("Muster als Regel: Werkstoff im Fließtext", () => {
    const seite = seiteAusElementen({ breite: 842, hoehe: 595, elemente: [{ text: "Mat. AlZnMgCu1,5 T6", x: 0.1, y: 0.1, b: 0.2, h: 0.01 }] });
    const r = felderErkennen(seite, [STANDARD]);
    expect(r.felder.werkstoff).toMatchObject({ wert: "Mat. AlZnMgCu1,5 T6", sicherheit: "mittel" });
    expect(r.werkstoffNr).toBe("EN AW-7075");
    const eigen = regel({ feld: "oberflaeche", art: "muster", muster: "(eloxiert\\s+\\w+)" });
    expect(regelProbe(seiteAusElementen({ breite: 842, hoehe: 595, elemente: [{ text: "Teil eloxiert schwarz, entgratet", x: 0.1, y: 0.2, b: 0.3, h: 0.01 }] }), eigen)?.wert).toBe("eloxiert schwarz");
  });

  it("ohne Schriftfeld hilft der Dateiname, mit niedriger Sicherheit", () => {
    const r = felderErkennen(seiteAusElementen({ breite: 842, hoehe: 595, elemente: [{ text: "⌀40 h7", x: 0.3, y: 0.3, b: 0.05, h: 0.02 }] }), [STANDARD], "P27.135.322_Distanzhuelse_Rev3.pdf");
    expect(r.felder.teilenummer).toMatchObject({ wert: "P27.135.322", sicherheit: "niedrig", quelle: "Dateiname" });
  });

  it("ungültige Regeln fallen beim Bereinigen weg", () => {
    expect(regelnBereinigen([{ feld: "gibtsnicht", stichworte: ["x"] }, { feld: "werkstoff", stichworte: [] }, { feld: "werkstoff", art: "muster" }, { feld: "werkstoff", stichworte: [" Material "] }]))
      .toEqual([expect.objectContaining({ feld: "werkstoff", stichworte: ["Material"], richtung: "auto", art: "stichwort" })]);
  });
});

describe("Anlernen: Wert anklicken, Regel vorschlagen", () => {
  it("Klick auf den Wert schlägt die Beschriftung links vor und zeigt, was sie findet", () => {
    const seite = kundenSeite();
    const r = vorschlaege(seite, { x0: 0.72 * 842, y0: 0.905 * 595, x1: 0.72 * 842, y1: 0.905 * 595 }, "teilenummer");
    expect(r.wert).toBe("4711-0815-A");
    expect(r.vorschlaege[0]).toMatchObject({ passt: true, regel: { feld: "teilenummer", art: "stichwort", stichworte: ["Ident-Nr. Kunde"] } });
    expect(r.vorschlaege.at(-1)!.regel.art).toBe("bereich");
    // die gewählte Regel findet den Wert auf der nächsten Zeichnung
    const naechste = felderErkennen(kundenSeite("4711-1234-C"), [{ quelle: "Kunde", regeln: [r.vorschlaege[0]!.regel] }, STANDARD]);
    expect(naechste.felder.teilenummer?.wert).toBe("4711-1234-C");
  });

  it("Zellen: Wert unter „Werkstoff“ ergibt eine Regel „Zelle darunter“", () => {
    const seite = seiteAusElementen(ZELLEN);
    const r = vorschlaege(seite, { x0: 420, y0: 742, x1: 420, y1: 742 }, "werkstoff");
    expect(r.wert).toBe("1.4404 (X2CrNiMo17-12-2)");
    expect(r.vorschlaege.find((v) => v.passt && v.regel.art === "stichwort")!.regel).toMatchObject({ stichworte: ["Werkstoff"], richtung: "unten" });
  });

  it("„Beschriftung: Wert“ in einem Textblock wird getrennt", () => {
    const seite = seiteAusElementen({ breite: 842, hoehe: 595, elemente: [{ text: "Mat.-Kurzz.: S355J2", x: 0.1, y: 0.1, b: 0.2, h: 0.01 }] });
    const r = vorschlaege(seite, { x0: 0.15 * 842, y0: 0.105 * 595, x1: 0.15 * 842, y1: 0.105 * 595 }, "werkstoff");
    expect(r.wert).toBe("S355J2");
    expect(r.vorschlaege[0]).toMatchObject({ passt: true, regel: { stichworte: ["Mat.-Kurzz."], richtung: "selbe" } });
  });
});
