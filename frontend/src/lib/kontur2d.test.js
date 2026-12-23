import { describe, it, expect } from 'vitest';
import { programmKontur, auswahl, alsDxf, alsDinPlus, verteilen, massbild, einpassen, elementText } from './kontur2d.js';

// Büchse 40 lang, ⌀30 mit Fase 1×45° links, R2 am rechten Ende, Bohrung ⌀10 durch; z läuft im Modell von 100 bis 140
const bogen = Array.from({ length: 7 }, (_, i) => { const t = ((i / 6) * Math.PI) / 2; return [138 + 2 * Math.sin(t), 13 + 2 * Math.cos(t)]; });
const E = (von, bis, mehr = {}) => ({ art: 'Linie', von, bis, punkte: [von, bis], genau: true, cad: true, cadEcke: true, zug: 0, ...mehr });
const elemente = [
  E([100, 5], [100, 14]), E([100, 14], [101, 15]), E([101, 15], [138, 15]),
  { ...E([138, 15], [140, 13]), art: 'Bogen', radius: 2, mitte: [138, 13], punkte: bogen },
  E([140, 13], [140, 5]), E([140, 5], [100, 5]),
];
const zug = elemente.flatMap((e, i) => (i ? e.punkte.slice(1) : e.punkte));
const profil = { zuege: [{ punkte: zug }], elemente, zMin: 100, zMax: 140, rMax: 15, pruefung: { ok: true } };
const zahl = (x, n) => String(Math.round(x * 10 ** n) / 10 ** n);

describe('Kontur zum Programmieren', () => {
  const k = programmKontur(profil);

  it('beginnt rechts innen, läuft außen nach links; X ist der Durchmesser, Z0 rechts', () => {
    expect(k.punkte.map((p) => [p.x, p.z])).toEqual([[10, 0], [26, 0], [30, -2], [30, -39], [28, -40], [10, -40]]);
    expect(k.elemente.map((e) => e.innen)).toEqual([false, false, false, false, false, true]);
    expect(k.punkte.map((p) => p.innen)).toEqual([true, false, false, false, false, true]);
  });

  it('Nullpunkt links und zweite Aufspannung', () => {
    expect(programmKontur(profil, { nullZ: -40 }).punkte.map((p) => p.z)).toEqual([40, 40, 38, 1, 0, 0]);
    const g = programmKontur(profil, { gedreht: true });
    expect(g.punkte.map((p) => [p.x, p.z])).toEqual([[10, 0], [28, 0], [30, -1], [30, -38], [26, -40], [10, -40]]);
    const b = g.elemente.find((e) => e.art === 'Bogen');
    expect([b.links, b.mz, b.mr]).toEqual([true, -38, 13]);
  });

  it('DIN PLUS: G3 links herum, I als Radiusmaß und K zur Mitte', () => {
    expect(alsDinPlus(k).split('\r\n')).toEqual(['N1 G0 X10 Z0', 'N2 G1 X26', 'N3 G3 X30 Z-2 I0 K-2', 'N4 G1 Z-39', 'N5 G1 X28 Z-40', 'N6 G1 X10', 'N7 G1 Z0']);
    expect(alsDinPlus(k, 'innen').split('\r\n')).toEqual(['N1 G0 X10 Z-40', 'N2 G1 Z0']);
    expect(auswahl(k, 'aussen').length).toBe(5);
  });

  it('Hohlkehle rechts herum ist G2', () => {
    // Absatz ⌀10 → ⌀20 mit R1 innen: Mitte bei Z-9, Radius 6
    const el = [E([0, 0], [0, 10]), E([0, 10], [10, 10]), E([10, 10], [10, 6]), { ...E([10, 6], [11, 5]), art: 'Bogen', radius: 1, mitte: [11, 6], punkte: [[10, 6], [11 - Math.SQRT1_2, 6 - Math.SQRT1_2], [11, 5]] }, E([11, 5], [20, 5]), E([20, 5], [20, 0])];
    const p = programmKontur({ zuege: [{ punkte: el.flatMap((e) => e.punkte) }], elemente: el, zMin: 0, zMax: 20, rMax: 10 });
    expect(p.elemente.some((e) => e.achse)).toBe(true); // auf der Drehmitte geschlossen
    expect(alsDinPlus(p, 'aussen')).toContain('G2 X12 Z-10 I1 K0');
  });

  it('DXF: nur LINE und ARC, Radius in Y, geschlossen', () => {
    const z = alsDxf(k).split('\r\n');
    expect(z.filter((x) => x === 'LINE').length).toBe(5);
    const i = z.indexOf('ARC');
    const w = (code) => Number(z[z.indexOf(code, i) + 1]);
    expect([w('10'), w('20'), w('40'), w('50'), w('51')]).toEqual([-2, 13, 2, 0, 90]);
    expect(z[z.length - 2]).toBe('EOF');
  });

  it('Beschriftungen überdecken sich nicht und behalten die Reihenfolge', () => {
    const v = verteilen([0, 1, 2, 50, 51], 10);
    for (let i = 1; i < v.length; i++) expect(v[i] - v[i - 1]).toBeGreaterThanOrEqual(10 - 1e-9);
    expect(v[1]).toBeCloseTo(1);
    const m = massbild(k, einpassen(k, 900, 600), { zahl });
    expect(m.texte.filter((t) => t.art === 'mass').map((t) => t.t)).toEqual(expect.arrayContaining(['Z0', 'Z-2', 'Z-39', 'Z-40', '⌀30', '⌀28', '⌀26', '⌀10']));
    expect(JSON.stringify(m)).not.toMatch(/NaN|null,/);
  });

  it('Text je Abschnitt', () => {
    expect(k.elemente.map((e) => elementText(e, zahl))).toEqual(['plan 8', 'R2', 'längs 37', '45° · 1 lang', 'plan 9', 'längs 40']);
  });
});
