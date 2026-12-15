import { describe, it, expect } from 'vitest';
import { geteilteFlaechenZusammenfassen, flaecheAnalysieren, flaecheGenau, drehachsen, rohrRundung } from './messen.js';
import { cadKanten } from './kanten.js';

// Netz aus Gitterflächen: jede Fläche eigene Eckpunkte (wie aus dem STEP-Leser). gitter(i, j) → { p, n }
function netzAus(flaechen) {
  const pos = []; const nor = []; const idx = []; const bereiche = [];
  for (const { nu, nv, gitter } of flaechen) {
    const basis = pos.length / 3;
    const erstes = idx.length / 3;
    for (let i = 0; i <= nu; i++) for (let j = 0; j <= nv; j++) { const { p, n } = gitter(i, j); pos.push(...p); nor.push(...n); }
    const v = (i, j) => basis + i * (nv + 1) + j;
    for (let i = 0; i < nu; i++) for (let j = 0; j < nv; j++) idx.push(v(i, j), v(i + 1, j), v(i + 1, j + 1), v(i, j), v(i + 1, j + 1), v(i, j + 1));
    bereiche.push([erstes, idx.length / 3 - 1]);
  }
  return { position: Float32Array.from(pos), normal: Float32Array.from(nor), index: Uint32Array.from(idx), flaechen: bereiche };
}

// Halbschale eines Zylinders um Z (Radius r, Höhe h), Winkel von w0 bis w0 + 180°
const halbschale = (r, h, w0) => ({
  nu: 24, nv: 4,
  gitter: (i, j) => { const w = w0 + (Math.PI * i) / 24; return { p: [r * Math.cos(w), r * Math.sin(w), (h * j) / 4], n: [Math.cos(w), Math.sin(w), 0] }; },
});

describe('Als Halbschalen gespeicherte Flächen', () => {
  it('fasst zwei Halbschalen eines Zylinders zu einer Fläche zusammen', () => {
    const netz = netzAus([halbschale(3, 10, 0), halbschale(3, 10, Math.PI)]);
    expect(flaecheAnalysieren(netz, 0).rundung).toBe(true); // vorher: halber Zylinder gilt als Rundung
    const gespart = geteilteFlaechenZusammenfassen([netz]);
    expect(gespart).toBe(1);
    expect(netz.flaechen).toHaveLength(1);
    const a = flaecheAnalysieren(netz, 0);
    expect(a.art).toBe('Zylinder');
    expect(a.rundung).toBe(false);
    expect(a.durchmesser).toBeCloseTo(6, 3);
    expect(a.dreiecke).toHaveLength(2 * 24 * 4 * 2);
  });

  it('zeichnet danach keine Naht längs über den Zylinder', () => {
    const netz = netzAus([halbschale(3, 10, 0), halbschale(3, 10, Math.PI)]);
    expect(cadKanten([netz]).filter((k) => k.art === 'Gerade')).toHaveLength(2);
    geteilteFlaechenZusammenfassen([netz]);
    const kanten = cadKanten([netz]);
    expect(kanten.filter((k) => k.art === 'Gerade')).toHaveLength(0);
    expect(kanten.filter((k) => k.art === 'Kreis')).toHaveLength(2);
  });

  it('lässt verschiedene Zylinder nebeneinander getrennt', () => {
    const netz = netzAus([halbschale(3, 10, 0), halbschale(3.2, 10, Math.PI)]);
    expect(geteilteFlaechenZusammenfassen([netz])).toBe(0);
    expect(netz.flaechen).toHaveLength(2);
  });

  it('fasst auch eine geteilte Rundung an der Drehachse zusammen', () => {
    // Rundung R1 um Z (Mitte z 0, r 5) als zwei Halbschalen, dazu ein ganzer Zylinder ⌀12 für die Drehachse
    const rund = (w0) => ({
      nu: 24, nv: 6,
      gitter: (i, j) => { const w = w0 + (Math.PI * i) / 24; const t = ((Math.PI / 2) * j) / 6; const r = 5 + Math.cos(t); return { p: [r * Math.cos(w), r * Math.sin(w), Math.sin(t)], n: [Math.cos(t) * Math.cos(w), Math.cos(t) * Math.sin(w), Math.sin(t)] }; },
    });
    const welle = { nu: 48, nv: 4, gitter: (i, j) => { const w = (2 * Math.PI * i) / 48; return { p: [6 * Math.cos(w), 6 * Math.sin(w), -10 + (8 * j) / 4], n: [Math.cos(w), Math.sin(w), 0] }; } };
    const netz = netzAus([welle, rund(0), rund(Math.PI)]);
    const achsen = drehachsen([netz]);
    expect(geteilteFlaechenZusammenfassen([netz], achsen)).toBe(1);
    expect(netz.flaechen).toHaveLength(2);
    const r = flaecheGenau(netz, 1, achsen);
    expect(r.art).toBe('Rundung');
    expect(r.radius).toBeCloseTo(1, 3);
  });
});

describe('Rundung entlang einer beliebigen Kante', () => {
  // Rundung R2 an der Oberkante einer Kontur, die einer Ellipse folgt (keine Kreiskante): Querschnitt Viertelkreis.
  // Die Normalen sind wie aus dem STEP-Leser einige Grad gekippt.
  function rohr({ R = 2, a = 40, b = 25, stoerung = 0.08 } = {}) {
    return netzAus([{
      nu: 40, nv: 6,
      gitter: (i, j) => {
        const s = 0.2 + (1.6 * i) / 40;
        const S = [a * Math.cos(s), b * Math.sin(s), 0];
        const tang = [-a * Math.sin(s), b * Math.cos(s), 0];
        const l = Math.hypot(tang[0], tang[1]);
        const m = [tang[1] / l, -tang[0] / l, 0]; // nach außen
        const t = ((Math.PI / 2) * j) / 6;
        const n = [Math.cos(t) * m[0], Math.cos(t) * m[1], Math.sin(t)];
        const p = [S[0] - R * m[0] + R * n[0], S[1] - R * m[1] + R * n[1], -R + R * n[2]];
        const g = [n[0] + stoerung * Math.sin(3 * i + 5 * j), n[1] + stoerung * Math.cos(7 * i + 2 * j), n[2] + stoerung * Math.sin(4 * i - j)];
        const lg = Math.hypot(...g);
        return { p, n: g.map((x) => x / lg) };
      },
    }]);
  }

  it('erkennt den Radius statt Freiformfläche', () => {
    const r = flaecheGenau(rohr(), 0);
    expect(r.art).toBe('Rundung');
    expect(r.radius).toBeGreaterThan(1.97);
    expect(r.radius).toBeLessThan(2.03);
    expect(r.aussen).toBe(true);
  });

  it('die Rundung entlang der Kante allein: Radius aus den Querschnitten', () => {
    const netz = rohr();
    const p = []; const n = [];
    for (let i = 0; i < netz.position.length / 3; i++) { p.push([...netz.position.subarray(3 * i, 3 * i + 3)]); n.push([...netz.normal.subarray(3 * i, 3 * i + 3)]); }
    const r = rohrRundung(p, n);
    expect(r?.entlangKante).toBe(true);
    expect(r.radius).toBeCloseTo(2, 2);
  });

  it('auch bei kleinem Radius', () => {
    const r = flaecheGenau(rohr({ R: 0.5 }), 0);
    expect(r.art).toBe('Rundung');
    expect(r.radius).toBeCloseTo(0.5, 2);
  });

  it('eine echte Freiformfläche bleibt Freiform', () => {
    const netz = netzAus([{
      nu: 20, nv: 20,
      gitter: (i, j) => {
        const x = i - 10; const y = j - 10;
        const z = 0.02 * x * x + 0.05 * y * y + 0.002 * x * y * y;
        const g = [-(0.04 * x + 0.002 * y * y), -(0.1 * y + 0.004 * x * y), 1];
        const l = Math.hypot(...g);
        return { p: [x, y, z], n: g.map((v) => v / l) };
      },
    }]);
    expect(flaecheGenau(netz, 0).art).toBe('Freiform');
  });
});
