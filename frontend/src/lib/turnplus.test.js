import { describe, it, expect } from 'vitest';
import { programmKontur } from './kontur2d.js';
import { alsGtc, gtcElemente, gtcMasse, gtcNameOk } from './turnplus.js';

// Kontur aus Punkten [Z, ⌀, { bogen: [radius, mz, mr, links], achse, innen }]; die Angabe gilt für das Stück ab dem Punkt
function kontur(l) {
  const punkte = l.map(([z, x], i) => ({ nr: i + 1, z, x, r: x / 2 }));
  const elemente = l.map(([, , m = {}], i) => {
    const a = punkte[i]; const b = punkte[(i + 1) % l.length];
    const e = { von: a.nr, bis: b.nr, art: 'Linie', achse: !!m.achse, innen: !!m.innen, bahn: [[a.z, a.r], [b.z, b.r]] };
    return m.bogen ? { ...e, art: 'Bogen', radius: m.bogen[0], mz: m.bogen[1], mr: m.bogen[2], links: m.bogen[3] } : e;
  });
  return { punkte, elemente };
}
// dieselben Teile wie werkzeuge/turnplus/testdateien.py
const WELLE = kontur([[0, 0], [0, 28], [-1, 30], [-19, 30, { bogen: [1, -19, 16, false] }], [-20, 32], [-20, 38], [-21, 40], [-35, 40], [-35, 0, { achse: true }]]);
const BUECHSE = kontur([[0, 14], [0, 20], [-15, 30], [-25, 30], [-25, 40, { bogen: [5, -30, 20, true] }], [-30, 50], [-40, 50], [-40, 12, { innen: true }], [-1, 12, { innen: true }]]);

function lesen(bytes) {
  const bloecke = [];
  for (let i = 0; i < bytes.length; i += 160) { const d = new DataView(bytes.buffer, i, 160); if (d.getUint32(0) === 0x67312e34) bloecke.push([]); bloecke[bloecke.length - 1].push(d); }
  return bloecke;
}
const stange = { durchmesser: 45, vorn: 1, hinten: 2 };

describe('TURN PLUS Komplettdatei', () => {
  it('erkennt Fase, Rundung, Kegel und Bogen', () => {
    const w = gtcElemente(WELLE);
    expect(w.map((e) => (e.fase ? `F${e.fase}` : e.radius ? `R${e.radius}` : e.ziffer ?? '-'))).toEqual([8, 'F1', 4, 'R1', 8, 'F1', 4, 2, '-']);
    expect(w[1].ecke).toEqual([0, 15]);
    expect(w[3].ecke).toEqual([-20, 15]);
    const b = gtcElemente(BUECHSE);
    expect(b[1].ziffer).toBe(0); // Kegel ist keine Fase
    expect(b[4].radius).toBe(5); // Außenrundung zwischen Plan- und Längsfläche
    expect(b[8]).toMatchObject({ fase: 1, ecke: [0, 6] });
    expect(b[7].lage).toBe(0x20);
  });

  it('verkettet jeden Datensatz und schließt die Kontur', () => {
    for (const k of [WELLE, BUECHSE]) {
      const bl = lesen(alsGtc(k, { name: '88', stange: { ...stange, durchmesser: 55 } }));
      expect(bl.map((b) => b[0].getUint32(0x5c))).toEqual([0x400, 0x1100, 0x1a00, 0x2200, 0x201, 0x601]);
      const koepfe = bl.map((b) => b[0]);
      koepfe.forEach((d, i) => {
        expect(d.getUint32(0x44)).toBe(i ? koepfe[i - 1].getUint32(0x80) : 0);
        expect(d.getUint32(0x48)).toBe(koepfe[i + 1]?.getUint32(0x80) ?? 0);
      });
      for (const b of bl) {
        const ids = new Map(b.slice(1).map((d) => [d.getUint32(8), d]));
        expect(ids.size).toBe(b.length - 1);
        expect(b[0].getUint32(0x54)).toBe(b[1].getUint32(8));
        expect(ids.has(b[0].getUint32(0x58, true))).toBe(true);
        b.slice(1).forEach((d, i) => {
          const n = d.getUint32(0x0c);
          if (ids.has(n)) expect(ids.get(n).getUint32(4)).toBe(d.getUint32(8));
          else expect(n).toBe(i === b.length - 2 ? 0 : 0x53757a65);
        });
      }
      const el = bl[4].slice(1).filter((d) => d.getUint32(0x40) !== 8);
      el.forEach((d, i) => { const n = el[(i + 1) % el.length]; expect([d.getFloat64(0x62), d.getFloat64(0x6a)]).toEqual([n.getFloat64(0x1c), n.getFloat64(0x24)]); });
    }
  });

  it('Rohteil: Stange mit Aufmaß vorn und hinten, Schnittbegrenzung dahinter', () => {
    const bl = lesen(alsGtc(WELLE, { name: '88', stange }));
    const s = bl[5].find((d) => d.getUint32(0x40) === 7);
    expect([s.getFloat64(0x1c), s.getFloat64(0x44), s.getFloat64(0x4c)]).toEqual([1, 38, 45]);
    expect(bl[1][1].getFloat64(0x6a)).toBe(-39);
    expect(gtcMasse(WELLE)).toEqual({ zMax: 0, zMin: -35, rMax: 20, rMin: 0 });
    expect(() => alsGtc(WELLE, { name: '88', stange: { ...stange, durchmesser: 39 } })).toThrow('Rohteil');
  });

  it('Bogenmitte passt nach dem Runden genau zu beiden Enden', () => {
    const k = kontur([[0, 0], [0, 20.00004], [-3.33333, 26.66667, { bogen: [7.12345, -8.3, 8.2, true] }], [-8.44444, 30.64641], [-20, 30.64641], [-20, 0, { achse: true }]]);
    const { bogen, von, bis } = gtcElemente(k)[2];
    for (const p of [von, bis]) expect(Math.hypot(p[0] - bogen.mz, p[1] - bogen.mr)).toBeCloseTo(Math.abs(bogen.radius), 10);
  });

  it('nimmt die Kontur aus dem Maßblatt, auch in der 2. Aufspannung', () => {
    const E = (von, bis, mehr = {}) => ({ art: 'Linie', von, bis, punkte: [von, bis], genau: true, zug: 0, ...mehr });
    const el = [E([100, 0], [100, 14]), E([100, 14], [101, 15]), E([101, 15], [138, 15]), E([138, 15], [140, 13], { art: 'Bogen', radius: 2, mitte: [138, 13], punkte: [[138, 15], [138 + Math.SQRT2, 13 + Math.SQRT2], [140, 13]] }), E([140, 13], [140, 0])];
    const profil = { zuege: [{ punkte: el.flatMap((e) => e.punkte) }], elemente: el, zMin: 100, zMax: 140, rMax: 15 };
    const arten = (k) => gtcElemente(k).map((e) => (e.fase ? `F${e.fase}` : e.radius ? `R${e.radius}` : e.lage === 0x80 ? 'Achse' : e.ziffer));
    expect(arten(programmKontur(profil))).toEqual([8, 'R2', 4, 'F1', 2, 'Achse']);
    expect(arten(programmKontur(profil, { gedreht: true }))).toEqual([8, 'F1', 4, 'R2', 2, 'Achse']);
    expect(alsGtc(programmKontur(profil), { name: '90', stange }).length % 160).toBe(0);
  });

  it('Name höchstens 8 Zeichen, Ziffern innen auf sechs Stellen', () => {
    expect(['88', 'ABC-1', '', '123456789', 'a b', 'ä'].map(gtcNameOk)).toEqual([true, true, false, false, false, false]);
    const d = lesen(alsGtc(WELLE, { name: '88', stange }))[2].at(-1);
    expect(String.fromCharCode(...Array.from({ length: 6 }, (_, i) => d.getUint8(0x44 + i)))).toBe('000088');
  });
});
