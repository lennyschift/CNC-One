import { describe, it, expect } from 'vitest';
import { berechne, kostenTabelle, rueckwaerts, aufschlagProzent } from './calc.js';

// Hartcoatieren beim Lieferanten 35,33 € je Stück, dazu eigener Aufschlag 10 % (Aufwand) und 60 € Fahrt
const teil = (extra = {}) => ({
  name: 'Testteil', menge: 10, inStueckpreis: {}, staffel: { aktiv: false, stufen: [] },
  arbeitsgaenge: [{ id: 'c', name: 'Hartcoatieren', typ: 'fremd', fremdProStk: 35.33, fremdEinmal: 0, eigenProzent: 10, eigenEinmal: 60 }],
  ...extra,
});

describe('Fremdvergabe mit eigenen Kosten', () => {
  it('Aufschlag auf den Lieferantenpreis und Fahrt stecken im Stückpreis', () => {
    const e = berechne(teil());
    // 35,33 × 1,1 = 38,86 je Stück, 60 € / 10 Stk = 6 €
    expect(e.zeilen).toEqual([{ typ: 'teil', label: 'Testteil', menge: 10, einzel: 44.86, betrag: 448.6 }]);
    expect(e.gesamt).toBe(448.6);
  });

  it('die Tabelle zeigt die Fremdvergabe mit eigenen Kosten', () => {
    const t = kostenTabelle(teil());
    expect(t.zeilen['ag-c'].je[0]).toBeCloseTo(44.863, 3);
    expect(t.zeilen['ag-c'].einzeln).toBe(0);
    expect(t.zeilen.aufschlag).toBeUndefined();
  });

  it('die einmaligen Kosten des Lieferanten bleiben eine eigene Zeile', () => {
    const p = teil();
    p.arbeitsgaenge[0].fremdEinmal = 80;
    const e = berechne(p);
    expect(e.zeilen[1]).toEqual({ typ: 'kosten', label: 'Fremdvergabe Hartcoatieren', menge: 1, betrag: 80 });
  });

  it('der Zielpreis rechnet die eigenen Kosten zur Fremdvergabe', () => {
    expect(rueckwaerts(teil(), 10, 60).fremd).toBe(44.86);
  });
});

describe('Rabatt und Aufschlag je Bauteil', () => {
  it('Rabatt 10 % auf alles Kalkulierte', () => {
    const e = berechne(teil({ aufschlagProzent: -10 }));
    // (38,863 + 6) × 0,9
    expect(e.zeilen[0].einzel).toBe(40.37);
    expect(e.gesamt).toBe(403.74);
  });

  it('gilt auch für Rüstkosten als eigene Zeile, nicht für Messkosten', () => {
    const p = { name: 'T', menge: 4, ruestBetrag: 100, stueckBetrag: 5, messkosten: 30, inStueckpreis: {}, staffel: { aktiv: false, stufen: [] }, arbeitsgaenge: [], aufschlagProzent: 20 };
    const e = berechne(p);
    expect(e.zeilen).toEqual([
      { typ: 'teil', label: 'T', menge: 4, einzel: 6, betrag: 24 },
      { typ: 'kosten', label: 'Rüstkosten', menge: 1, betrag: 120 },
      { typ: 'kosten', label: 'Messkosten', menge: 1, betrag: 30 },
    ]);
  });

  it('bei Staffeln vor dem Aufschlag je Stück in €', () => {
    const p = { name: 'T', menge: 1, ruestBetrag: 100, stueckBetrag: 5, inStueckpreis: {}, arbeitsgaenge: [], aufschlagProzent: 10, staffel: { aktiv: true, stufen: [{ menge: 10, extra: 2 }] } };
    // (100/10 + 5) × 1,1 + 2
    expect(berechne(p).stufen[0]).toEqual({ menge: 10, extra: 2, stueckpreis: 18.5, gesamt: 185 });
    const t = kostenTabelle(p);
    expect(t.selbstkosten[0]).toBe(15);
    expect(t.zeilen.aufschlag.je[0]).toBeCloseTo(1.5, 6);
    expect(t.stueckpreis[0]).toBe(18.5);
  });

  it('beim festen Stückpreis zählt er nicht, und nicht unter −100 %', () => {
    expect(aufschlagProzent({ preisart: 'fest', aufschlagProzent: 15 })).toBe(0);
    expect(aufschlagProzent({ aufschlagProzent: -150 })).toBe(-100);
    expect(berechne(teil({ preisart: 'fest', festpreis: 12, aufschlagProzent: -50 })).gesamt).toBe(120);
  });
});
