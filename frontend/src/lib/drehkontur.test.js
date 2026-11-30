import { describe, it, expect } from 'vitest';
import { drehkontur, eckpunkt, bogenPunkte } from './drehkontur.js';
import { flaecheGenau } from './messen.js';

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
    const tol = 2.5 * p.zelle;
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
  it('Radius tangential an Linie: Ecke ist der Berührpunkt', () => {
    const linie = { art: 'linie', zc: 0, rc: 7, dz: 1, dr: 0 };
    const kreis = { art: 'kreis', zc: 2.6, rc: 6.8, radius: 0.19999 }; // knapp ohne Schnittpunkt
    const e = eckpunkt(linie, kreis, [2.7, 6.99], 0.3);
    expect(e[0]).toBeCloseTo(2.6, 6);
    expect(e[1]).toBeCloseTo(7, 6);
  });

  it('zwei Linien: Schnittpunkt (Fase auf Planfläche)', () => {
    const plan = { art: 'linie', zc: 5, rc: 3, dz: 0, dr: 1 };
    const fase = { art: 'linie', zc: 4.5, rc: 10, dz: Math.SQRT1_2, dr: -Math.SQRT1_2 };
    const e = eckpunkt(plan, fase, [5.01, 9.48], 0.1);
    expect(e[0]).toBeCloseTo(5, 9);
    expect(e[1]).toBeCloseTo(9.5, 9);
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
