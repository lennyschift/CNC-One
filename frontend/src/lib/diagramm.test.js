import { describe, it, expect } from 'vitest';
import { achse, stapeln, wertebereich, ring, ringPfad, saeulenPfad, balkenPfad, wertText, beschriftungsSchritt } from './diagramm.js';
import { reactive } from 'vue';
import { VORLAGEN, ausVorlage, LEER, DARSTELLUNGEN, vollstaendig } from '../data/diagrammVorlagen.js';

describe('Diagramme: Rechenhilfen', () => {
  it('runde Achsenschritte ab 0', () => {
    expect(achse(0, 87)).toEqual({ min: 0, max: 100, schritte: [0, 20, 40, 60, 80, 100] });
    expect(achse(0, 0).max).toBe(1);
    expect(achse(-30, 70).min).toBe(-40);
    expect(achse(0, 12345).schritte.at(-1)).toBeGreaterThanOrEqual(12345);
  });

  it('Stapeln, auch mit negativen Werten', () => {
    const st = stapeln([{ werte: [2, 3] }, { werte: [5, -1] }]);
    expect(st[0]).toEqual([{ reihe: 0, von: 0, bis: 2, wert: 2 }, { reihe: 1, von: 2, bis: 7, wert: 5 }]);
    expect(st[1][1]).toEqual({ reihe: 1, von: -1, bis: 0, wert: -1 });
    expect(wertebereich([{ werte: [2, 3] }, { werte: [5, -1] }], true)).toEqual([-1, 7]);
    expect(wertebereich([{ werte: [2, 3] }, { werte: [5, -1] }], false)).toEqual([-1, 5]);
    expect(wertebereich([], true)).toEqual([0, 0]);
  });

  it('Ring: Anteile ab 12 Uhr, Null und negativ zählen nicht', () => {
    const r = ring([1, 0, 3, -2]);
    expect(r.map((s) => s.index)).toEqual([0, 2]);
    expect(r[0].anteil).toBe(0.25);
    expect(r[0].start).toBeCloseTo(-Math.PI / 2);
    expect(r[1].ende).toBeCloseTo(1.5 * Math.PI);
    expect(ring([0, 0])).toEqual([]);
    expect(ringPfad(50, 50, 40, 25, r[0].start, r[0].ende)).toMatch(/^M50\.00 10\.00 A40 40 0 0 1 /);
  });

  it('Säulen und Balken mit Rundung am Datenende', () => {
    expect(saeulenPfad(10, 100, 40, 20)).toBe('M10 100 V44 Q10 40 14 40 H26 Q30 40 30 44 V100 Z');
    expect(saeulenPfad(10, 100, 100, 20)).toBe('');
    expect(saeulenPfad(10, 100, 130, 20)).toContain('V126 Q10 130');
    expect(balkenPfad(0, 50, 10, 12)).toBe('M0 10 H46 Q50 10 50 14 V18 Q50 22 46 22 H0 Z');
  });

  it('Zahlen und Beschriftungsabstand', () => {
    expect(wertText(1234.5, { geld: true })).toMatch(/^1\.234,50\s€$/);
    expect(wertText(125000, { geld: true, kurz: true })).toMatch(/^125.*€$/);
    expect(wertText(3.5, { einheit: 'h' })).toBe('3,5 h');
    expect(wertText(25000, { kurz: true })).toMatch(/25/);
    expect(beschriftungsSchritt(52, 520)).toBe(6);
    expect(beschriftungsSchritt(6, 520)).toBe(1);
  });

  it('Vorlagen sind vollständig', () => {
    for (const v of VORLAGEN) {
      const d = ausVorlage(v);
      expect(Object.keys(d).sort()).toEqual(Object.keys(LEER).sort());
      expect(DARSTELLUNGEN[d.darstellung]).toBeTruthy();
      expect(d.titel).toBeTruthy();
    }
  });

  it('gespeichertes Diagramm aus dem Store (reaktiv) lässt sich zum Bearbeiten kopieren', () => {
    const gespeichert = reactive({ defn: ausVorlage(VORLAGEN[0]) });
    expect(() => structuredClone(gespeichert.defn)).toThrow(); // genau das war der Fehler beim Bearbeiten
    const k = vollstaendig(gespeichert.defn);
    expect(k.titel).toBe(VORLAGEN[0].defn.titel);
    k.zeitraum.n = 3;
    expect(gespeichert.defn.zeitraum.n).toBe(12); // echte Kopie, das Gespeicherte bleibt
    expect(vollstaendig({ titel: 'alt' }).darstellung).toBe(LEER.darstellung); // fehlende Felder ergänzt
  });
});
