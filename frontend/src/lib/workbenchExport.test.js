import { describe, it, expect } from 'vitest';
import { exportDaten, zeitenVon, auswahlVorgabe } from './workbenchExport.js';

const teil = (extra = {}) => ({
  id: 't1', name: 'Flansch ZZ', teilenummer: 'ZZ-100', zeichnungsnr: 'Z-100', revision: 'B', menge: 10,
  material: '1.4404', materialPreisArt: 'stueck', materialStueckFest: 8, pauschalMaterial: 20, gewichtKg: 0.4,
  liefertermin: '2027-01-15', preisart: 'kalkuliert', festpreis: 0, inStueckpreis: { ruest: true }, messkosten: 50,
  staffel: { aktiv: false, stufen: [] },
  arbeitsgaenge: [
    { id: 'a', name: 'Drehen', typ: 'intern', maschine: 'ZZ-Drehmaschine', satz: 90, ruestMin: 60, stueckMin: 10 },
    { id: 'b', name: 'Fräsen', typ: 'intern', maschine: 'ZZ-Fräse', satz: 120, ruestDirekt: true, ruestEuro: 60, stueckMin: 5 },
    { id: 'c', name: 'Eloxieren', typ: 'fremd', lieferant: 'ZZ Galvanik', fremdProStk: 3, fremdEinmal: 40 },
  ],
  ...extra,
});
const kalk = (d) => d.blaetter[0].zeilen;
const zeile = (d, name) => kalk(d).find((z) => z.werte[0] === name && z.stil !== 'abschnitt');

describe('Workbench-Export wie die Kalkulation', () => {
  it('Zeiten je Arbeitsgang, direkter Betrag über den Satz zurückgerechnet', () => {
    const z = zeitenVon(teil());
    expect(z).toMatchObject({ ruest: 90, stueck: 15, maschinen: 'ZZ-Drehmaschine, ZZ-Fräse' });
    expect(z.liste.map((x) => [x.name, x.ruest, x.stueck])).toEqual([['Drehen', 60, 10], ['Fräsen', 30, 5]]);
  });

  it('Block je Bauteil: Titel, Kopf, Material, Arbeitsgänge, einmalige Kosten, Summen, Laufzeit', () => {
    const d = exportDaten([teil()], {}, { angebotId: 'ANG-ZZ', kundeName: 'ZZ Kunde' });
    expect(d.dateiname).toBe('Kalkulation ANG-ZZ ZZ Kunde.xlsx');
    expect(d.blaetter.map((b) => b.name)).toEqual(['Kalkulation', 'Übersicht']);
    const stile = kalk(d).map((z) => `${z.stil}:${z.werte[0] ?? ''}`);
    expect(stile.slice(0, 4)).toEqual(['titel:1  Flansch ZZ', 'kopf:Kostenart', 'abschnitt:Material', 'normal:Material']);
    expect(stile).toContain('abschnitt:Arbeitsgänge und Fremdvergabe');
    expect(stile.indexOf('normal:Drehen')).toBeLessThan(stile.indexOf('normal:Eloxieren'));
    expect(stile.indexOf('abschnitt:Einmalige Kosten')).toBeLessThan(stile.indexOf('summe:Selbstkosten je Stück'));
    expect(stile.indexOf('preis:Stückpreis')).toBeLessThan(stile.indexOf('abschnitt:Laufzeit'));
    expect(kalk(d)[0].werte[1]).toContain('Teilenummer ZZ-100');
    expect(kalk(d)[1].werte[4]).toBe('10 Stk');
  });

  it('Beträge wie in der Workbench: Rüsten, je Stück, Anteil am Stückpreis', () => {
    const d = exportDaten([teil()], {}, {});
    expect(zeile(d, 'Material').werte.slice(2)).toEqual([20, 8, 10]);
    // Drehen: Rüsten 90 €, je Stück 15 €, im Stückpreis 15 + 9 = 24
    expect(zeile(d, 'Drehen').werte.slice(2)).toEqual([90, 15, 24]);
    expect(zeile(d, 'Drehen').werte[1]).toContain('ZZ-Drehmaschine');
    expect(zeile(d, 'Eloxieren').werte.slice(2)).toEqual([40, 3, 3]);
    expect(zeile(d, 'Messkosten').werte[1]).toBe('eigene Zeile im Angebot');
    expect(zeile(d, 'Selbstkosten je Stück').werte[4]).toBe(53);
    expect(zeile(d, 'Stückpreis').werte[4]).toBe(53);
    // 530 + Fremd einmalig 40 + Messkosten 50
    expect(zeile(d, 'Gesamt netto').werte[4]).toBe(620);
    expect(zeile(d, 'zzgl. einmalig (eigene Zeilen im Angebot)').werte[4]).toBe(90);
  });

  it('Laufzeit je Arbeitsgang und gesamt in Stunden je Menge', () => {
    const d = exportDaten([teil({ staffel: { aktiv: true, stufen: [{ menge: 6, extra: 0 }, { menge: 60, extra: 0 }] } })], {}, {});
    const gesamt = zeile(d, 'Laufzeit gesamt');
    expect(gesamt.werte.slice(2)).toEqual([90, 15, 3, 16.5]);
    expect(gesamt.arten).toEqual(['text', 'text', 'min', 'min', 'h', 'h']);
    // Drehen bei 6 Stk: (60 + 10 × 6) / 60 = 2 h
    expect(kalk(d).find((z) => z.werte[0] === 'Drehen' && z.arten).werte[4]).toBe(2);
    expect(kalk(d)[1].werte.slice(4)).toEqual(['6 Stk (Summe)', '60 Stk']);
  });

  it('Auswahl: nur die zählende Menge, ohne Laufzeit, mit Zielpreis, ohne Übersicht', () => {
    const t = teil({ zielpreis: 60, staffel: { aktiv: true, stufen: [{ menge: 10, extra: 0 }, { menge: 50, extra: 0 }] } });
    const d = exportDaten([t], {}, {}, { staffeln: false, laufzeit: false, ziel: true, uebersicht: false });
    expect(d.blaetter).toHaveLength(1);
    expect(kalk(d)[1].werte).toHaveLength(5);
    expect(zeile(d, 'Laufzeit gesamt')).toBeUndefined();
    // 60 − Material 10 − Fremd 3 − 40/10 = 43; Fertigung 40 → Ergebnis 3
    expect(zeile(d, 'Bleibt für die Fertigung je Stück').werte[4]).toBe(43);
    expect(zeile(d, 'Ergebnis je Stück').werte[4]).toBe(3);
    // Zeit aus der Kalkulation: 15 min + 90 min / 10 = 24 min; 40 € → Satz 100 €/h; 43 € in 24 min = 107,50 €/h
    expect(zeile(d, 'Fertigungszeit je Stück').werte[4]).toBe(24);
    expect(zeile(d, '− Fertigungskosten je Stück').werte[4]).toBe(-40);
    expect(zeile(d, 'Stundensatz für den Zielpreis').werte[4]).toBe(107.5);
    expect(zeile(d, 'Satz der Kalkulation').werte[4]).toBe(100);
  });

  it('ohne Stundensätze und Zeiten: keine Sätze, Minuten, Laufzeit', () => {
    const d = exportDaten([teil({ zielpreis: 60 })], {}, {}, { intern: false, laufzeit: true, ziel: true });
    expect(zeile(d, 'Drehen').werte[1]).toBe('ZZ-Drehmaschine');
    expect(zeile(d, 'Laufzeit gesamt')).toBeUndefined();
    expect(zeile(d, 'Fertigungszeit je Stück')).toBeUndefined();
    expect(zeile(d, 'Stundensatz für den Zielpreis')).toBeUndefined();
    expect(zeile(d, 'Ergebnis je Stück').werte[4]).toBe(3);
    const text = JSON.stringify(d.blaetter);
    expect(text).not.toMatch(/€\/h| min\b|"min"|eurh|"h"/);
    expect(d.blaetter[1].zeilen[0]).toHaveLength(11);
  });

  it('Übersicht: je Bauteil eine Zeile mit Kostenarten, Preis, Laufzeit und Summe', () => {
    const d = exportDaten([teil(), { ...teil(), id: 't2', name: 'Deckel ZZ' }], {}, {});
    const u = d.blaetter[1];
    expect(u.zeilen).toHaveLength(2);
    expect(u.zeilen[0]).toEqual([1, 'Flansch ZZ', 'ZZ-100', 10, 10, 40, 3, 53, 53, 90, 620, 4]);
    expect(u.summe[1]).toBe('Summe');
    expect(u.summe[10]).toBe(1240);
    expect(u.summe[11]).toBe(8);
    expect(kalk(d).at(-1).werte.slice(0, 2)).toEqual(['Angebotssumme netto', '2 Positionen']);
  });

  it('Vorgabe der Auswahl', () => {
    expect(auswahlVorgabe()).toEqual({ staffeln: true, intern: true, laufzeit: true, angaben: true, ziel: false, uebersicht: true });
  });
});
