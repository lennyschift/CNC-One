import { describe, it, expect } from 'vitest';
import { drehkontur, drehprofil, ecke, bogenPunkte } from './drehkontur.js';
import { stepGeometrie } from './stepGeometrie.js';
import { flaecheGenau, drehachsen } from './messen.js';

// Netz aus einem Gitter (Punkt und Normale je Parameterpaar), eine CAD-Fläche
function gitter(nu, nv, f) {
  const pos = []; const nor = []; const idx = [];
  for (let i = 0; i <= nu; i++) for (let j = 0; j <= nv; j++) { const { p, n } = f(i / nu, j / nv); pos.push(...p); nor.push(...n); }
  for (let i = 0; i < nu; i++) for (let j = 0; j < nv; j++) {
    const a = i * (nv + 1) + j; const b = a + nv + 1;
    idx.push(a, b, a + 1, a + 1, b, b + 1);
  }
  return { position: new Float32Array(pos), normal: new Float32Array(nor), index: new Uint32Array(idx), flaechen: [[0, idx.length / 3 - 1]] };
}

// Drehteil aus einer geschlossenen Kontur [z, r, fläche?] (gegen den Uhrzeigersinn: Normale nach außen = (-dr, dz)).
// Jede Strecke ist eine eigene CAD-Fläche, außer mehrere Strecken tragen dieselbe Kennung (z. B. ein Radius aus Stücken).
function drehteil(kontur, teile = 72) {
  const pos = []; const nor = []; const idx = []; const flaechen = [];
  let letzte = null;
  for (let k = 0; k < kontur.length; k++) {
    const [z0, r0, f] = kontur[k]; const [z1, r1] = kontur[(k + 1) % kontur.length];
    if (r0 === 0 && r1 === 0) continue;
    const l = Math.hypot(z1 - z0, r1 - r0); const nz = -(r1 - r0) / l; const nr = (z1 - z0) / l;
    const basis = pos.length / 3;
    const erstes = idx.length / 3;
    for (let j = 0; j <= teile; j++) {
      const w = (j / teile) * 2 * Math.PI; const c = Math.cos(w); const s = Math.sin(w);
      pos.push(r0 * c, r0 * s, z0, r1 * c, r1 * s, z1);
      nor.push(nr * c, nr * s, nz, nr * c, nr * s, nz);
    }
    for (let j = 0; j < teile; j++) { const a = basis + 2 * j; idx.push(a, a + 2, a + 1, a + 1, a + 2, a + 3); }
    const kennung = f ?? `s${k}`;
    if (kennung === letzte) flaechen[flaechen.length - 1][1] = idx.length / 3 - 1;
    else flaechen.push([erstes, idx.length / 3 - 1]);
    letzte = kennung;
  }
  return { position: new Float32Array(pos), normal: new Float32Array(nor), index: new Uint32Array(idx), flaechen };
}

describe('Rundung und Kegel erkennen', () => {
  it('kleine Rundung R0,2 an einem Wellenabsatz (Torus, außen)', () => {
    const r = 0.2; const R = 10;
    const n = gitter(4, 48, (a, b) => {
      const t = (a * Math.PI) / 2; const f = b * 2 * Math.PI;
      return { p: [(R + r * Math.cos(t)) * Math.cos(f), (R + r * Math.cos(t)) * Math.sin(f), r * Math.sin(t)], n: [Math.cos(t) * Math.cos(f), Math.cos(t) * Math.sin(f), Math.sin(t)] };
    });
    const a = flaecheGenau(n, 0);
    expect(a.art).toBe('Rundung');
    expect(a.radius).toBeCloseTo(0.2, 4);
    expect(a.aussen).toBe(true);
  });

  it('Hohlkehle R0,5 (innen)', () => {
    const r = 0.5; const R = 12;
    const n = gitter(5, 60, (a, b) => {
      const t = (a * Math.PI) / 2; const f = b * 2 * Math.PI;
      const d = [Math.cos(t) * Math.cos(f), Math.cos(t) * Math.sin(f), Math.sin(t)];
      return { p: [R * Math.cos(f) + r * d[0], R * Math.sin(f) + r * d[1], r * d[2]], n: d.map((x) => -x) };
    });
    const a = flaecheGenau(n, 0);
    expect(a.art).toBe('Rundung');
    expect(a.radius).toBeCloseTo(0.5, 4);
    expect(a.aussen).toBe(false);
  });

  it('Fase 45° als Kegel mit Durchmessern', () => {
    const n = gitter(3, 64, (a, b) => {
      const s = a * 2; const f = b * 2 * Math.PI; const rr = 10 + s;
      return { p: [rr * Math.cos(f), rr * Math.sin(f), s], n: [Math.cos(f) / Math.SQRT2, Math.sin(f) / Math.SQRT2, -1 / Math.SQRT2] };
    });
    const a = flaecheGenau(n, 0);
    expect(a.art).toBe('Kegel');
    expect(a.winkel).toBeCloseTo(45, 1);
    expect(a.durchmesserMin).toBeCloseTo(20, 2);
    expect(a.durchmesserMax).toBeCloseTo(24, 2);
  });

  it('R1,5 genau, auch wenn die Normalen nur gemittelt sind (wie aus dem STEP-Leser)', () => {
    const r = 1.5; const R = 5.75;
    let z = 7;
    const zufall = () => { z = (z * 16807) % 2147483647; return z / 2147483647 - 0.5; };
    const n = gitter(9, 64, (a, b) => {
      const t = (a * Math.PI) / 2; const f = b * 2 * Math.PI;
      const d = [Math.cos(t) * Math.cos(f), Math.cos(t) * Math.sin(f), Math.sin(t)];
      const nn = d.map((x) => -x + 0.07 * zufall()); const l = Math.hypot(...nn);
      return { p: [R * Math.cos(f) + r * d[0], R * Math.sin(f) + r * d[1], r * d[2]], n: nn.map((x) => x / l) };
    });
    const a = flaecheGenau(n, 0);
    expect(a.art).toBe('Rundung');
    expect(a.radius).toBeCloseTo(1.5, 4);
  });

  it('Fläche mit veränderlichem Radius ist keine Rundung', () => {
    // Ellipsoid-Ausschnitt: Krümmung ändert sich über die Fläche
    const n = gitter(8, 24, (a, b) => {
      const t = 0.2 + a * 1.2; const f = b * Math.PI;
      const p = [3 * Math.cos(t) * Math.cos(f), 3 * Math.cos(t) * Math.sin(f), 1 * Math.sin(t)];
      const nn = [p[0] / 9, p[1] / 9, p[2] / 1]; const l = Math.hypot(...nn);
      return { p, n: nn.map((x) => x / l) };
    });
    expect(flaecheGenau(n, 0).art).toBe('Freiform');
  });

  it('Zylinder bleibt Zylinder', () => {
    const n = gitter(2, 48, (a, b) => { const f = b * 2 * Math.PI; return { p: [5 * Math.cos(f), 5 * Math.sin(f), a * 10], n: [Math.cos(f), Math.sin(f), 0] }; });
    expect(flaecheGenau(n, 0).art).toBe('Zylinder');
  });
});

describe('drehkontur', () => {
  // Welle ⌀20, Absatz ⌀30 ab z = 20 mit einem Einstich, der unter den Absatz läuft (Dach bei r = 12)
  const welle = drehteil([[0, 0], [0, 10], [18, 10], [18, 9], [22, 9], [22, 12], [20, 12], [20, 15], [30, 15], [30, 0]]);
  const k = drehkontur([welle], [0, 0, 1], [0, 0, 0]);

  it('Ausdehnung und Hülle', () => {
    expect(k.zMin).toBeCloseTo(0, 4);
    expect(k.zMax).toBeCloseTo(30, 4);
    expect(k.rMax).toBeCloseTo(15, 3);
    const bei = (z) => k.huelle.reduce((b, h) => (Math.abs(h[0] - z) < Math.abs(b[0] - z) ? h : b))[1];
    expect(bei(5)).toBeCloseTo(10, 2);
    expect(bei(25)).toBeCloseTo(15, 2);
  });

  it('Schnitt oben und unten, Hinterschnitt unter dem Absatz', () => {
    const oben = k.schnitt.filter((s) => s.x0 > 0.01 || s.x1 > 0.01);
    const unten = k.schnitt.filter((s) => s.x0 < -0.01 || s.x1 < -0.01);
    expect(oben.length).toBeGreaterThan(5);
    expect(unten.length).toBeGreaterThan(5);
    const auf = (s, x, z0, z1) => Math.abs(Math.abs(s.x0) - x) < 0.05 && Math.abs(Math.abs(s.x1) - x) < 0.05 && Math.min(s.z0, s.z1) > z0 - 0.01 && Math.max(s.z0, s.z1) < z1 + 0.01;
    // Dach des Einstichs (r = 12, z 20..22) und Einstichgrund unter dem Dach: verdeckt
    expect(k.schnitt.filter((s) => auf(s, 12, 20, 22)).every((s) => s.verdeckt)).toBe(true);
    expect(k.schnitt.filter((s) => auf(s, 12, 20, 22)).length).toBe(2);
    // Welle außen und Absatz außen: frei
    expect(k.schnitt.filter((s) => auf(s, 10, 0, 18) || auf(s, 15, 20, 30)).some((s) => s.verdeckt)).toBe(false);
  });

  it('ohne Netze leer', () => {
    expect(drehkontur([], [0, 0, 1], [0, 0, 0]).schnitt).toEqual([]);
  });
});

describe('Schnittfläche schließen', () => {
  it('ein Rechteck aus vier Kanten in beliebiger Richtung', async () => {
    const { zuegeSchliessen } = await import('./drehkontur.js');
    const k = (z0, x0, z1, x1) => ({ z0, x0, z1, x1 });
    const u = zuegeSchliessen([k(0, 0, 10, 0), k(10, 5, 10, 0), k(10, 5, 0, 5), k(0, 0, 0, 5), k(20, 0, 21, 0)], 1e-4);
    expect(u.length).toBe(1);
    expect(u[0].length).toBe(5);
  });
});

describe('drehprofil (Drehkontur wie im CAM)', () => {
  const welle = drehteil([[0, 0], [0, 10], [18, 10], [18, 9], [22, 9], [22, 12], [20, 12], [20, 15], [30, 15], [30, 0]]);
  const hat = (p, z, r, t = 1e-4) => p.ecken.some(([a, b]) => Math.abs(a - z) < t && Math.abs(b - r) < t);

  it('Umriss mit Ecken und Hinterschnitt unter dem Absatz', async () => {
    const { drehprofil } = await import('./drehkontur.js');
    const p = drehprofil([welle], [0, 0, 1], [0, 0, 0], { winkelSchritte: 8, aufloesung: 600 });
    const tol = 1e-3;
    for (const [z, r] of [[0, 10], [18, 10], [18, 9], [22, 9], [22, 12], [20, 12], [20, 15], [30, 15]]) expect(hat(p, z, r), `${z}/${r}`).toBe(true);
    expect(p.zuege.length).toBe(1);
    // geschlossen, über die Achse (X0) von Stirnseite zu Stirnseite
    const pk = p.zuege[0].punkte;
    expect(pk[0]).toBe(pk[pk.length - 1]);
    expect(pk.some((q, i) => i > 0 && q[1] < 1e-6 && pk[i - 1][1] < 1e-6 && Math.abs(q[0] - pk[i - 1][0]) > 29)).toBe(true);
    for (const [z, r] of [[0, 0], [30, 0]]) expect(hat(p, z, r), `${z}/${r}`).toBe(true);
    const strecken = p.zuege[0].punkte.slice(1).map((b, i) => ({ a: p.zuege[0].punkte[i], b, v: p.zuege[0].verdeckt[i] }));
    const bei = (r, z0, z1) => strecken.filter((s) => Math.abs(s.a[1] - r) < tol && Math.abs(s.b[1] - r) < tol && Math.min(s.a[0], s.b[0]) > z0 - tol && Math.max(s.a[0], s.b[0]) < z1 + tol);
    expect(bei(12, 20, 22).length).toBeGreaterThan(0);
    expect(bei(12, 20, 22).every((s) => s.v)).toBe(true);
    expect(bei(10, 0, 18).some((s) => s.v)).toBe(false);
    expect(bei(15, 20, 30).some((s) => s.v)).toBe(false);
  });

  it('Radius und Fase exakt: Punkte nur an den Übergängen, Radius aus der Fläche', async () => {
    const { drehprofil } = await import('./drehkontur.js');
    // Fase 1×45° links, Welle ⌀20, außen R2 an der rechten Kante (als ein Bogen aus 9 Stücken, eine CAD-Fläche)
    const kontur = [[0, 0], [0, 9], [1, 10], [8, 10, 'R']];
    for (let i = 1; i < 9; i++) { const t = (i / 9) * (Math.PI / 2); kontur.push([8 + 2 * Math.sin(t), 8 + 2 * Math.cos(t), 'R']); }
    kontur.push([10, 8], [10, 0]);
    const p = drehprofil([drehteil(kontur)], [0, 0, 1], [0, 0, 0], { winkelSchritte: 12, aufloesung: 800 });
    for (const [z, r] of [[0, 9], [1, 10], [8, 10], [10, 8]]) expect(hat(p, z, r), `${z}/${r}`).toBe(true);
    // keine Punkte mitten im Radius oder auf der Fase
    expect(p.ecken.some(([z, r]) => z > 8.05 && z < 9.95 && r > 8.05)).toBe(false);
    expect(p.ecken.some(([z, r]) => z > 0.05 && z < 0.95 && r > 9.05)).toBe(false);
    const bogen = p.elemente.filter((e) => e.art === 'Bogen');
    expect(bogen.length).toBe(1);
    expect(bogen[0].radius).toBeCloseTo(2, 2);
    const fase = p.elemente.find((e) => e.art === 'Linie' && Math.abs(e.von[0] - e.bis[0]) > 0.9 && Math.abs(e.von[0] - e.bis[0]) < 1.1);
    expect(fase).toBeTruthy();
  });

  it('Durchmesser stimmt auch bei grobem Netz (Schnitt zwischen den Netzlinien)', async () => {
    const { drehprofil } = await import('./drehkontur.js');
    const p = drehprofil([drehteil([[0, 0], [0, 10], [20, 10], [20, 0]], 20)], [0, 0, 1], [0, 0, 0], { winkelSchritte: 8, aufloesung: 600 });
    expect(p.rMax).toBeCloseTo(10, 4);
    expect(hat(p, 0, 10)).toBe(true);
    expect(hat(p, 20, 10)).toBe(true);
  });

  it('Kreis durch Punkte', async () => {
    const { kreisDurch } = await import('./drehkontur.js');
    const k = kreisDurch([0, 0.3, 0.7, 1.2].map((t) => [3 + 0.2 * Math.cos(t), 5 + 0.2 * Math.sin(t)]));
    expect(k.radius).toBeCloseTo(0.2, 8);
    expect(k.mitte[0]).toBeCloseTo(3, 8);
  });
});

describe('Ecken der exakten Kontur', () => {
  it('Radius läuft tangential in die Linie: die Stelle aus dem Netz bleibt', () => {
    const linie = { art: 'linie', zc: 0, rc: 7, dz: 1, dr: 0 };
    const kreis = { art: 'kreis', zc: 2.6, rc: 6.8, radius: 0.19999 }; // knapp ohne Schnittpunkt
    const e = ecke({ el: linie, bis: [2.60001, 7] }, { el: kreis });
    expect(e.p[0]).toBeCloseTo(2.6, 4);
    expect(e.p[1]).toBeCloseTo(7, 6);
  });

  it('zwei Linien: Schnittpunkt; liegt dort eine Kreiskante des CAD, genau diese', () => {
    const plan = { art: 'linie', zc: 5, rc: 3, dz: 0, dr: 1 };
    const fase = { art: 'linie', zc: 4.5, rc: 10, dz: Math.SQRT1_2, dr: -Math.SQRT1_2 };
    const e = ecke({ el: plan, bis: [5.0004, 9.4997] }, { el: fase });
    expect(e.p[0]).toBeCloseTo(5, 9);
    expect(e.p[1]).toBeCloseTo(9.5, 9);
    expect(ecke({ el: plan, bis: [5.0004, 9.4997] }, { el: fase }, [[5, 9.5]])).toEqual({ p: [5, 9.5], cad: true });
    // nie weiter als 0,005 mm von der Stelle aus dem Netz weg
    expect(ecke({ el: plan, bis: [5, 9.4] }, { el: fase }).p).toEqual([5, 9.4]);
  });

  it('Bogen läuft in die Richtung, in der die Netzpunkte liegen', () => {
    const k = { zc: 0, rc: 0, radius: 1 };
    const kurz = bogenPunkte(k, [1, 0], [0, 1], [Math.SQRT1_2, Math.SQRT1_2]);
    const lang = bogenPunkte(k, [1, 0], [0, 1], [-Math.SQRT1_2, -Math.SQRT1_2]);
    expect(kurz.length).toBeLessThan(lang.length);
    expect(lang.some(([z, r]) => z < -0.9)).toBe(true);
    for (const [z, r] of lang) expect(Math.hypot(z, r)).toBeCloseTo(1, 9);
  });
});

// Teil wie eine echte Beanstandung: Bund, Hohlkehlen, Kegelende, Bohrung mit Radius im Grund
const kehle = (zc, rc, R, a0, a1, id) => [1, 2, 3, 4].map((i) => { const w = ((a0 + ((a1 - a0) * i) / 5) * Math.PI) / 180; return [zc + R * Math.cos(w), rc + R * Math.sin(w), id]; });
const BUND = [
  [0, 15], [0, 17], [1, 18], [12, 18, 'r1'], ...kehle(12, 19, 1, -90, 0, 'r1'), [13, 19], [13, 21], [28, 21], [28, 19, 'r2'], ...kehle(29, 19, 1, 180, 270, 'r2'),
  [29, 18], [34.8, 18], [35.8, 17], [35.8, 11.6, 'r3'], ...kehle(36.4, 11.6, 0.6, 180, 270, 'r3'), [36.4, 11], [39, 11], [41, 13], [50, 13], [52, 11], [57, 11], [62, 7.5], [62, 7],
  [34.5, 7, 'r4'], ...kehle(34.5, 11, 4, 270, 180, 'r4'), [30.5, 11], [30.5, 13], [30, 13], [30, 14], [1, 14],
];
const ECKEN = BUND.filter(([, , id], i) => !id || BUND[i - 1][2] !== id);
// gleiches Teil gedreht und verschoben; Normalen gestört wie aus dem STEP-Leser
function imRaum(n, stoerung) {
  const [ca, sa, cb, sb] = [Math.cos(0.7), Math.sin(0.7), Math.cos(1.1), Math.sin(1.1)];
  const R = [[ca, -sa * cb, sa * sb], [sa, ca * cb, -ca * sb], [0, sb, cb]];
  let z = 5; const zufall = () => { z = (z * 16807) % 2147483647; return stoerung * (z / 2147483647 - 0.5); };
  const um = (q, o) => R.map((m, k) => m[0] * q[0] + m[1] * q[1] + m[2] * q[2] + o[k]);
  for (let i = 0; i < n.position.length; i += 3) {
    n.position.set(um(n.position.slice(i, i + 3), [120, -340, 77]), i);
    n.normal.set(um(n.normal.slice(i, i + 3), [0, 0, 0]).map((x) => x + zufall()), i);
  }
  return { n, achse: [R[0][2], R[1][2], R[2][2]] };
}

describe('drehprofil ist verlässlich', () => {
  const pruefen = (p, umgekehrt) => {
    for (const [z, r] of ECKEN) {
      const d = Math.min(...p.ecken.map(([a, b]) => Math.hypot((umgekehrt ? p.zMax - a : a - p.zMin) - z, b - r)));
      expect(d, `Ecke ${z}/${r}`).toBeLessThan(2e-3);
    }
    expect(p.ecken.length).toBe(ECKEN.length);
    expect(p.elemente.every((e) => e.genau)).toBe(true);
    expect(p.elemente.filter((e) => e.art === 'Bogen').map((e) => Math.round(e.radius * 1000) / 1000).sort()).toEqual([0.6, 1, 1, 4]);
    expect(p.pruefung.ok).toBe(true);
  };

  it('alle Ecken, auch kleine Absätze', () => {
    pruefen(drehprofil([drehteil(BUND, 48)], [0, 0, 1], [0, 0, 0]));
  });

  it('schräg im Raum mit gestörten Normalen: Zylinder werden nie zu Halbkreisen', () => {
    const { n, achse } = imRaum(drehteil(BUND, 48), 0.03);
    const g = drehachsen([n])[0];
    expect(g.achsAbweichung).toBeLessThan(1e-3);
    pruefen(drehprofil([n], g.achse, g.punkt, { flaechen: g.flaechen }), g.achse[0] * achse[0] + g.achse[1] * achse[1] + g.achse[2] * achse[2] < 0);
  });

  it('ungenaue Achse wird nicht als exakt ausgegeben', () => {
    const p = drehprofil([drehteil(BUND, 48)], [0.001, 0, 1], [0.01, 0, 0]);
    expect(p.elemente.filter((e) => e.genau && e.art === 'Bogen').every((e) => [0.6, 1, 4].some((r) => Math.abs(e.radius - r) < 0.02))).toBe(true);
  });

  it('was übersteht, fällt in der Gegenprobe auf', () => {
    // schmaler Stift, 0,4° breit, steht 5 mm aus der Welle: die normalen Schnitte treffen ihn nicht
    const n = drehteil([[0, 0], [0, 10], [20, 10], [20, 0]], 72);
    const w = (g) => (g * Math.PI) / 180; const basis = n.position.length / 3;
    const p = [[9, 9.5], [9, 15], [11, 15], [11, 9.5]].flatMap(([z, r]) => [2.8, 3.2].map((g) => [r * Math.cos(w(g)), r * Math.sin(w(g)), z]));
    const v = (...i) => i.map((x) => basis + x);
    const idx = [...v(0, 1, 2, 2, 1, 3), ...v(2, 3, 4, 4, 3, 5), ...v(4, 5, 6, 6, 5, 7), ...v(6, 7, 0, 0, 7, 1), ...v(0, 2, 4, 0, 4, 6), ...v(1, 5, 3, 1, 7, 5)];
    const t0 = n.index.length / 3;
    const teil = { position: new Float32Array([...n.position, ...p.flat()]), normal: new Float32Array([...n.normal, ...p.flatMap(() => [0, 0, 1])]), index: new Uint32Array([...n.index, ...idx]), flaechen: [...n.flaechen, [t0, t0 + 11]] };
    const k = drehprofil([teil], [0, 0, 1], [0, 0, 0]);
    expect(k.rMax).toBeCloseTo(15, 3);
    expect(k.pruefung.ok ? Math.max(...k.ecken.map((e) => e[1])) : 15).toBeCloseTo(15, 2); // erfasst oder als ungeprüft gemeldet
  });
});

describe('exakte Geometrie aus der STEP-Datei', () => {
  // Bolzen ⌀20 × 30 mit R2 am rechten Ende, in Zoll geschrieben
  const zoll = (x) => (x / 25.4).toFixed(12);
  const text = `ISO-10303-21;DATA;
#1=(CONVERSION_BASED_UNIT('INCH',#2)LENGTH_UNIT()NAMED_UNIT(#3));#2=LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),#4);
#4=(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.));
#10=CARTESIAN_POINT('a;b',(0.,0.,0.));#11=DIRECTION('',(0.,0.,1.));#12=DIRECTION('',(1.,0.,0.));#13=AXIS2_PLACEMENT_3D('x, y',#10,#11,#12);
#14=CARTESIAN_POINT('',(0.,0.,${zoll(28)}));#15=AXIS2_PLACEMENT_3D('',#14,#11,#12);#16=CARTESIAN_POINT('',(0.,0.,${zoll(30)}));#17=AXIS2_PLACEMENT_3D('',#16,#11,#12);
#20=CYLINDRICAL_SURFACE('',#13,${zoll(10)});#21=TOROIDAL_SURFACE('',#15,${zoll(8)},${zoll(2)});#22=PLANE('',#13);#23=PLANE('',#17);
#30=CIRCLE('',#15,${zoll(10)});#31=CIRCLE('',#17,${zoll(8)});#32=CIRCLE('',#13,${zoll(10)});ENDSEC;`;

  it('liest Flächen, Kreiskanten und Einheiten', () => {
    const g = stepGeometrie(text);
    expect(g.flaechen.map((f) => f.art)).toEqual(['zylinder', 'torus', 'ebene', 'ebene']);
    expect(g.kreise.length).toBe(3);
    expect(g.masse.sort()).toEqual([1, 25.4]);
  });

  it('die Kontur hat genau die CAD-Maße, Ecken durch CAD-Kanten bestätigt', () => {
    const kontur = [[0, 0], [0, 10], [28, 10, 'R']];
    for (let i = 1; i < 8; i++) { const t = (i / 8) * (Math.PI / 2); kontur.push([28 + 2 * Math.sin(t), 8 + 2 * Math.cos(t), 'R']); }
    kontur.push([30, 8], [30, 0]);
    const n = drehteil(kontur);
    n.cad = stepGeometrie(text);
    const p = drehprofil([n], [0, 0, 1], [0.0004, 0, 0]);
    expect(p.elemente.map((e) => e.cad)).toEqual(p.elemente.map(() => true));
    expect(p.pruefung.eckenCad).toBe(p.pruefung.ecken);
    expect(p.elemente.find((e) => e.art === 'Bogen').radius).toBeCloseTo(2, 9);
    expect(p.pruefung.ok).toBe(true);
  });
});
