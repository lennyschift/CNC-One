import { describe, it, expect } from 'vitest';
import { drehflaeche, normalenAusDrehachsen, flaecheGenau } from './messen.js';

// Rundung R0,2 an einer Welle ⌀14 (Achse Z): Viertelkreis um (z −1,4 | r 6,8), als Gitter um die Achse.
// Die Normalen sind wie aus dem STEP-Leser grob falsch (bis ~35° gekippt), die Punkte exakt.
function rundung({ R = 0.2, zc = -1.4, rc = 6.8, umfang = 48, profil = 8, stoerung = 0.7 } = {}) {
  const pos = []; const nor = []; const wahr = [];
  for (let i = 0; i <= umfang; i++) {
    const w = (2 * Math.PI * i) / umfang;
    for (let j = 0; j <= profil; j++) {
      const t = ((Math.PI / 2) * j) / profil; // 0 = Stirnseite, 90° = Mantel
      const z = zc + R * Math.sin(t); const r = rc + R * Math.cos(t);
      // nach außen gewölbt: Normale vom Kreismittelpunkt weg
      const n = [Math.cos(t) * Math.cos(w), Math.cos(t) * Math.sin(w), Math.sin(t)];
      pos.push(r * Math.cos(w), r * Math.sin(w), z);
      wahr.push(n);
      // Kippung vor allem im Profil (bis ~35°), wenig in Umfangsrichtung
      const kp = stoerung * Math.sin(5 * i + 2 * j); const ku = 0.1 * Math.sin(7 * i + 3 * j);
      const g = [n[0] - ku * Math.sin(w) - kp * Math.sin(t) * Math.cos(w), n[1] + ku * Math.cos(w) - kp * Math.sin(t) * Math.sin(w), n[2] + kp * Math.cos(t)];
      const l = Math.hypot(...g);
      nor.push(g[0] / l, g[1] / l, g[2] / l);
    }
  }
  const idx = [];
  const v = (i, j) => i * (profil + 1) + j;
  for (let i = 0; i < umfang; i++) for (let j = 0; j < profil; j++) idx.push(v(i, j), v(i + 1, j), v(i + 1, j + 1), v(i, j), v(i + 1, j + 1), v(i, j + 1));
  return { netz: { position: Float32Array.from(pos), normal: Float32Array.from(nor), index: Uint32Array.from(idx), flaechen: [[0, idx.length / 3 - 1]] }, wahr };
}

const ACHSE = [{ achse: [0, 0, 1], punkt: [0, 0, 0] }];

describe('Drehflächen um eine bekannte Achse', () => {
  it('erkennt eine kleine Rundung genau aus den Punkten, trotz falscher Normalen', () => {
    const { netz } = rundung();
    const d = drehflaeche(netz, 0, ACHSE);
    expect(d.profil).toBe('kreis');
    expect(d.radius).toBeCloseTo(0.2, 4);
    expect(d.zc).toBeCloseTo(-1.4, 4);
    expect(d.rc).toBeCloseTo(6.8, 4);
    expect(d.aussen).toBe(true);
  });

  it('setzt exakte Normalen', () => {
    const { netz, wahr } = rundung();
    expect(normalenAusDrehachsen([netz], ACHSE)).toBe(1);
    let max = 0;
    wahr.forEach((n, i) => { const c = n[0] * netz.normal[3 * i] + n[1] * netz.normal[3 * i + 1] + n[2] * netz.normal[3 * i + 2]; max = Math.max(max, Math.acos(Math.min(1, c))); });
    expect((max * 180) / Math.PI).toBeLessThan(0.5);
  });

  it('meldet die Rundung beim Anklicken mit Radius', () => {
    const { netz } = rundung();
    const f = flaecheGenau(netz, 0, ACHSE);
    expect(f.art).toBe('Rundung');
    expect(f.radius).toBeCloseTo(0.2, 4);
    expect(f.kugel).toBe(false);
  });

  it('nimmt eine Fräsfläche neben der Achse nicht als Drehfläche', () => {
    // Rechteck in der Ebene y = 3 mit Ecken bei x = ±4: alle Ecken haben r = 5 (Profil wie ein Zylinder),
    // die Normalen zeigen aber nicht von der Achse weg
    const netz = { position: Float32Array.from([-4, 3, 0, 4, 3, 0, 4, 3, 5, -4, 3, 5]), normal: Float32Array.from([0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, 0]), index: Uint32Array.from([0, 1, 2, 0, 2, 3]), flaechen: [[0, 1]] };
    expect(drehflaeche(netz, 0, ACHSE)).toBeNull();
  });
});
