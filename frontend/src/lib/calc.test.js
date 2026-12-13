import { describe, it, expect } from 'vitest';
import { berechne, stueckpreisBei, kostenTabelle, zielpreisVon, zielSatzVon, zielMinVon, fertigungsMinuten, rueckwaerts } from './calc.js';

const teil = (extra = {}) => ({
  name: 'Testteil',
  menge: 10,
  ruestMin: 60,
  satzRuest: 100,
  stueckMin: 6,
  satzStueck: 100,
  gewichtKg: 0.5,
  materialPreisKg: 8,
  pauschalMaterial: 0,
  messkosten: 20,
  sonderkosten: 0,
  expresskosten: 0,
  inStueckpreis: {},
  staffel: { aktiv: false, stufen: [] },
  ...extra,
});

describe('Schnelle Kalkulation ohne Arbeitsplan', () => {
  it('rechnet mit reinen Beträgen für Rüsten und je Stück', () => {
    const r = berechne(teil({ ruestMin: 0, stueckMin: 0, ruestBetrag: 100, stueckBetrag: 10 }));
    expect(r.gesamt).toBe(100 + (10 + 4) * 10 + 20);
  });
  it('ältere Zeiten zählen zusätzlich, bis sie als Betrag übernommen sind', () => {
    const r = berechne(teil({ ruestBetrag: 50 }));
    expect(r.gesamt).toBe(260 + 50);
    const t = kostenTabelle(teil({ ruestMin: 0, stueckMin: 0, ruestBetrag: 100, stueckBetrag: 10, inStueckpreis: { ruest: true } }));
    expect(t.zeilen.fertigung.je[0]).toBe(20);
  });
});

describe('Einzelpreis', () => {
  it('Rüst + (Stück + Material) × Menge + Messkosten', () => {
    const r = berechne(teil());
    expect(r.gesamt).toBe(260);
    expect(r.stueckpreis).toBe(26);
  });

  it('Material als fester Betrag je Stück statt Gewicht × €/kg', () => {
    expect(berechne(teil({ materialPreisArt: 'stueck', materialStueckFest: 7 })).gesamt).toBe(290);
    expect(berechne(teil({ materialPreisArt: 'stueck', materialStueckFest: 0 })).gesamt).toBe(220); // beigestellt
    expect(berechne(teil({ materialPreisArt: 'kg', materialStueckFest: 7 })).gesamt).toBe(260); // fester Betrag zählt nur im Modus €/Stk
  });

  it('Rüstkosten im Stückpreis ändern nur die Darstellung, nicht die Summe', () => {
    const r = berechne(teil({ inStueckpreis: { ruest: true } }));
    expect(r.gesamt).toBe(260);
    expect(r.zeilen[0].einzel).toBe(24);
    expect(r.zeilen.find((z) => z.label === 'Rüstkosten')).toBeUndefined();
  });

  it('Menge unter 1 wird auf 1 gesetzt', () => {
    expect(berechne(teil({ menge: 0 })).menge).toBe(1);
  });

  it('ungültige Zahlen zählen als 0', () => {
    const r = berechne(teil({ messkosten: 'abc', gewichtKg: null }));
    expect(r.gesamt).toBe(100 + 10 * 10);
  });
});

describe('Staffelpreise', () => {
  const staffel = { aktiv: true, stufen: [{ menge: 25, extra: 0 }, { menge: 5, extra: 0 }] };

  it('sortiert Stufen und rechnet Rüstkosten auf die Menge um', () => {
    const r = berechne(teil({ staffel }));
    expect(r.stufen.map((s) => s.menge)).toEqual([5, 25]);
    expect(r.stufen[0].stueckpreis).toBe(34);
    expect(r.stufen[0].gesamt).toBe(190);
    expect(r.stufen[1].stueckpreis).toBe(18);
    expect(r.stufen[1].gesamt).toBe(470);
  });

  it('die kleinste Staffel zählt für die Angebotssumme', () => {
    const r = berechne(teil({ staffel }));
    expect(r.gesamt).toBe(190);
  });

  it('eingerechnete Messkosten verschieben nur Stückpreis und Zeilen', () => {
    const r = berechne(teil({ staffel, inStueckpreis: { mess: true } }));
    expect(r.stufen[0].stueckpreis).toBe(38);
    expect(r.stufen[0].gesamt).toBe(190);
    expect(r.zeilen).toHaveLength(0);
  });

  it('Extra-Spalte wird auf den Stückpreis addiert', () => {
    const r = berechne(teil({ staffel: { aktiv: true, stufen: [{ menge: 5, extra: 2 }] } }));
    expect(r.stufen[0].stueckpreis).toBe(36);
    expect(r.stufen[0].gesamt).toBe(200);
  });

  it('ohne gültige Stufen ist die Summe 0', () => {
    expect(berechne(teil({ staffel: { aktiv: true, stufen: [] } })).gesamt).toBe(0);
  });
});

describe('Arbeitsplan', () => {
  const plan = [
    { id: 'a', name: 'Drehen', typ: 'intern', maschine: 'CTX400', satz: 90, ruestMin: 30, stueckMin: 4 },
    { id: 'b', name: 'Fräsen', typ: 'intern', maschine: 'Hermle C42', satz: 120, ruestMin: 60, stueckMin: 3 },
  ];

  it('Rüst- und Stückkosten kommen aus den Arbeitsgängen (Zeit × Satz je Maschine)', () => {
    const r = berechne(teil({ arbeitsgaenge: plan, messkosten: 0 }));
    // Rüsten: 30/60*90 + 60/60*120 = 45 + 120 = 165; Stück: 4/60*90 + 3/60*120 = 6 + 6 = 12; Material 4
    expect(r.setup).toBe(165);
    expect(r.unit).toBe(12);
    expect(r.gesamt).toBe(165 + (12 + 4) * 10);
  });

  it('Rüst- und Stückkosten je Arbeitsgang auch direkt in Euro', () => {
    const direkt = [
      { ...plan[0], ruestDirekt: true, ruestEuro: 50 }, // Rüsten 50 € statt 45, Stück 4/60*90 = 6
      { ...plan[1], stueckDirekt: true, stueckEuro: 2.5 }, // Rüsten 120, Stück 2,50 € statt 6
    ];
    const r = berechne(teil({ arbeitsgaenge: direkt, messkosten: 0 }));
    expect(r.setup).toBe(170);
    expect(r.unit).toBe(8.5);
  });

  it('ohne interne Arbeitsgänge gelten die einfachen Felder', () => {
    expect(berechne(teil({ arbeitsgaenge: [] })).gesamt).toBe(260);
  });

  it('Fremdvergabe je Stück erhöht die Stückkosten', () => {
    const fremd = { id: 'f', name: 'Oberflächenbehandlung', typ: 'fremd', fremdProStk: 1.5, fremdEinmal: 0 };
    const r = berechne(teil({ arbeitsgaenge: [fremd], messkosten: 0 }));
    expect(r.unit).toBe(10 + 1.5);
    expect(r.gesamt).toBe(100 + (11.5 + 4) * 10);
  });

  it('einmalige Fremdkosten erscheinen als eigene Zeile mit dem Namen des Arbeitsgangs', () => {
    const fremd = { id: 'f', name: 'Härten', typ: 'fremd', fremdProStk: 0, fremdEinmal: 80 };
    const r = berechne(teil({ arbeitsgaenge: [fremd], messkosten: 0 }));
    expect(r.zeilen.find((z) => z.label === 'Fremdvergabe Härten').betrag).toBe(80);
    expect(r.gesamt).toBe(100 + 14 * 10 + 80);
  });

  it('einmalige Fremdkosten zählen in jeder Staffel einmal', () => {
    const fremd = { id: 'f', name: 'Härten', typ: 'fremd', fremdProStk: 0, fremdEinmal: 80 };
    const r = berechne(teil({ arbeitsgaenge: [fremd], messkosten: 0, staffel: { aktiv: true, stufen: [{ menge: 5, extra: 0 }] } }));
    expect(r.stufen[0].gesamt).toBe(170 + 80);
  });
});

describe('Preiskurve', () => {
  it('sinkt mit steigender Menge', () => {
    const p = teil();
    expect(stueckpreisBei(p, 1)).toBeGreaterThan(stueckpreisBei(p, 100));
  });
});

describe('Kalkulationstabelle', () => {
  const plan = [
    { id: 'a', typ: 'intern', satz: 60, ruestMin: 60, stueckMin: 3 },
    { id: 'b', typ: 'intern', ruestDirekt: true, ruestEuro: 40, stueckDirekt: true, stueckEuro: 1.5 },
    { id: 'c', typ: 'fremd', fremdProStk: 2, fremdEinmal: 30 },
  ];
  it('Staffeln: Zeilen ergeben je Spalte den Stückpreis, Fremd einmalig als eigene Zeile', () => {
    const p = teil({ arbeitsgaenge: plan, pauschalMaterial: 10, inStueckpreis: { mess: true }, staffel: { aktiv: true, stufen: [{ menge: 10, extra: 1 }, { menge: 50, extra: 0 }] } });
    const t = kostenTabelle(p);
    expect(t.spalten.map((s) => s.menge)).toEqual([10, 50]);
    // Spalte 10 Stk: Material 4 + 1 Pauschale, a: 6 + 3, b: 4 + 1,5, Fremd 2, Mess 2 = 23,5
    expect(t.zeilen.material.je[0]).toBeCloseTo(5, 6);
    expect(t.zeilen['ag-a'].je[0]).toBeCloseTo(9, 6);
    expect(t.selbstkosten[0]).toBe(23.5);
    expect(t.stueckpreis[0]).toBe(24.5); // + Aufschlag 1
    expect(t.einzeln[0]).toBe(30);
    expect(t.gesamt[0]).toBe(275);
    for (let k = 0; k < 2; k++) expect(t.stueckpreis[k]).toBeCloseTo(t.selbstkosten[k] + t.spalten[k].extra, 2);
    expect(t.haupt).toBe(0);
  });
  it('Ohne Staffeln: Rüsten als eigene Zeile oder im Stückpreis, Gesamt wie im Angebot', () => {
    const p = teil();
    const t = kostenTabelle(p);
    expect(t.zeilen.fertigung.je[0]).toBe(10);
    expect(t.zeilen.fertigung.einzeln).toBe(100);
    expect(t.stueckpreis[0]).toBeCloseTo(t.selbstkosten[0], 2);
    expect(t.gesamt[0]).toBe(berechne(p).gesamt);
    const q = teil({ inStueckpreis: { ruest: true } });
    expect(kostenTabelle(q).stueckpreis[0]).toBe(berechne(q).zeilen[0].einzel);
  });
});

describe('Zielpreis: rückwärts kalkulieren', () => {
  const basis = (extra = {}) => ({
    menge: 10, materialPreisArt: 'stueck', materialStueckFest: 8, pauschalMaterial: 20, messkosten: 50,
    preisart: 'kalkuliert', festpreis: 0, staffel: { aktiv: false, stufen: [] },
    arbeitsgaenge: [
      { id: 'a', typ: 'intern', satz: 90, ruestMin: 60, stueckMin: 10 },
      { id: 'b', typ: 'fremd', name: 'Eloxieren', fremdProStk: 3, fremdEinmal: 40 },
    ],
    ...extra,
  });

  it('Zielpreis: eigener, je Staffel, sonst der feste Stückpreis', () => {
    expect(zielpreisVon(basis())).toBe(0);
    expect(zielpreisVon(basis({ zielpreis: 50 }))).toBe(50);
    expect(zielpreisVon(basis({ preisart: 'fest', festpreis: 42 }))).toBe(42);
    const st = basis({ zielpreis: 50, staffel: { aktiv: true, stufen: [{ menge: 5, ziel: 60 }, { menge: 50 }] } });
    expect(zielpreisVon(st, 0)).toBe(60);
    expect(zielpreisVon(st, 1)).toBe(50);
    expect(zielpreisVon(basis({ preisart: 'fest', festpreis: 42, staffel: { aktiv: true, stufen: [{ menge: 5, preis: 45 }] } }), 0)).toBe(45);
  });

  it('Material und Fremdvergabe gehen ab, der Rest bleibt für die Fertigung', () => {
    const r = rueckwaerts(basis(), 10, 50);
    // Material 8 + 20/10 = 10; Fremd 3 + 40/10 = 7; bleibt 33
    expect(r).toMatchObject({ material: 10, fremd: 7, bleibt: 33 });
    // kalkulierte Fertigung: 10 min × 90 €/h = 15 je Stk, Rüsten 90 € / 10 = 9 → 24
    expect(r).toMatchObject({ stueck: 15, ruest: 90, fertigung: 24, ergebnis: 9, gesamt: 90, prozent: 18 });
    // Zeit aus der Kalkulation: 10 min + 60 min / 10 = 16 min; 33 € in 16 min = 123,75 €/h
    expect(r).toMatchObject({ kalkMinuten: 16, minuten: 16, eigeneZeit: false, satz: 90, erzielterSatz: 123.75 });
  });

  it('eigene Fertigungszeit: Kosten zum Satz der Kalkulation', () => {
    const r = rueckwaerts(basis(), 10, 50, { minuten: 20 });
    expect(r).toMatchObject({ kalkMinuten: 16, minuten: 20, eigeneZeit: true, fertigung: 30, ergebnis: 3, erzielterSatz: 99 });
    expect(zielMinVon(basis({ zielMin: 20 }))).toBe(20);
    expect(zielMinVon(basis({ zielMin: 20, staffel: { aktiv: true, stufen: [{ menge: 5, zielMin: 25 }, { menge: 50 }] } }), 0)).toBe(25);
  });

  it('Betrag statt Zeit wird über den Satz in Minuten umgerechnet', () => {
    expect(fertigungsMinuten(basis({ arbeitsgaenge: [{ typ: 'intern', satz: 60, ruestDirekt: true, ruestEuro: 30, stueckMin: 4 }] }))).toEqual({ ruest: 30, stueck: 4 });
  });

  it('Messkosten zählen nicht (eigene Zeile), Verlust wird negativ', () => {
    const r = rueckwaerts(basis(), 10, 30);
    expect(r.bleibt).toBe(13);
    expect(r.ergebnis).toBe(-11);
    expect(r.prozent).toBe(-36.7);
  });

  it('ohne Zeiten kein Ergebnis, mit eigener Zeit zum vorgegebenen Satz', () => {
    const r = rueckwaerts(basis({ arbeitsgaenge: [] }), 4, 50, { satz: 120 });
    expect(r).toMatchObject({ material: 13, fremd: 0, bleibt: 37, hatZeiten: false, ergebnis: null, gesamt: null, erzielterSatz: null });
    const e = rueckwaerts(basis({ arbeitsgaenge: [] }), 4, 50, { minuten: 20, satz: 120 });
    expect(e).toMatchObject({ fertigung: 40, ergebnis: -3, erzielterSatz: 111 });
  });

  it('Stundensatz: eingegeben, sonst der Arbeitsgang mit der längsten Stückzeit, sonst Vorgabe', () => {
    expect(zielSatzVon(basis({ zielSatz: 75 }))).toBe(75);
    expect(zielSatzVon(basis({ arbeitsgaenge: [{ typ: 'intern', satz: 60, stueckMin: 2 }, { typ: 'intern', satz: 110, stueckMin: 8 }] }))).toBe(110);
    expect(zielSatzVon(basis({ arbeitsgaenge: [] }), 95)).toBe(95);
  });
});
