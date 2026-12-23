// Messen am 3D-Modell, ohne Three.js: rechnet direkt auf den Dreiecksnetzen aus dem STEP-Leser
// ({ position, normal, index, flaechen: [[erstesDreieck, letztesDreieck], …] }, Längen in mm, CAD-Achsen X/Y/Z).
// Volumen und Gewicht, Rohteil als Quader oder Rundmaterial (mit Aufmaß je Seite), Art und Maß einer angeklickten
// CAD-Fläche (Ebene, Zylinder: Bohrung oder Welle mit Durchmesser) und Abstände.

import { quaderZugaben, rundZugaben } from './aufmass.js';

export const ACHSEN = { X: [1, 0, 0], Y: [0, 1, 0], Z: [0, 0, 1] };

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const mul = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const laenge = (a) => Math.hypot(a[0], a[1], a[2]);
const einheit = (a) => { const l = laenge(a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const punkt = (pos, i) => [pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]];

// Volumen (mm³) und Oberfläche (mm²) eines geschlossenen Netzes: Summe der Tetraeder vom Ursprung zu jedem Dreieck
export function volumenUndFlaeche(netze) {
  let volumen = 0;
  let flaeche = 0;
  for (const n of netze) {
    for (let t = 0; t < n.index.length; t += 3) {
      const a = punkt(n.position, n.index[t]);
      const b = punkt(n.position, n.index[t + 1]);
      const c = punkt(n.position, n.index[t + 2]);
      volumen += dot(a, cross(b, c)) / 6;
      flaeche += laenge(cross(sub(b, a), sub(c, a))) / 2;
    }
  }
  return { volumen: Math.abs(volumen), flaeche };
}

// Gewicht in kg aus Volumen (mm³) und Dichte (kg/dm³ = g/cm³)
export const gewichtKg = (volumenMm3, dichte) => (volumenMm3 / 1e6) * (dichte || 0);

// Was nicht vom Aufmaß abhängt (Punkte, Hüllquader, Umkreis je Achse), wird je Modell gemerkt: so rechnet das Rohteil
// beim Tippen oder Ziehen am Pfeil live mit, ohne jedes Mal alle Punkte neu zu durchlaufen.
const geometrieCache = new WeakMap();
function gemerkt(netze, schluessel, rechnen) {
  let c = geometrieCache.get(netze);
  if (!c) { c = new Map(); geometrieCache.set(netze, c); }
  if (!c.has(schluessel)) c.set(schluessel, rechnen());
  return c.get(schluessel);
}

function allePunkte(netze) {
  return gemerkt(netze, 'punkte', () => {
    const p = [];
    for (const n of netze) for (let i = 0; i < n.position.length; i += 3) p.push([n.position[i], n.position[i + 1], n.position[i + 2]]);
    return p;
  });
}

// Basis senkrecht zu einer Achse (für Projektionen in die Ebene quer zur Achse)
export function quer(achse) {
  const a = einheit(achse);
  const hilf = Math.abs(a[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
  const u = einheit(cross(a, hilf));
  return [u, cross(a, u)];
}

// Kleinster umschließender Kreis von 2D-Punkten (Welzl, iterativ mit zufälliger Reihenfolge)
export function umkreis(punkte) {
  const p = punkte.slice();
  for (let i = p.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [p[i], p[j]] = [p[j], p[i]]; }
  const drin = (k, q) => Math.hypot(q[0] - k.x, q[1] - k.y) <= k.r + 1e-7;
  const aus2 = (a, b) => ({ x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, r: Math.hypot(a[0] - b[0], a[1] - b[1]) / 2 });
  const aus3 = (a, b, c) => {
    const d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]));
    if (Math.abs(d) < 1e-12) return null;
    const a2 = a[0] ** 2 + a[1] ** 2; const b2 = b[0] ** 2 + b[1] ** 2; const c2 = c[0] ** 2 + c[1] ** 2;
    const x = (a2 * (b[1] - c[1]) + b2 * (c[1] - a[1]) + c2 * (a[1] - b[1])) / d;
    const y = (a2 * (c[0] - b[0]) + b2 * (a[0] - c[0]) + c2 * (b[0] - a[0])) / d;
    return { x, y, r: Math.hypot(a[0] - x, a[1] - y) };
  };
  let k = { x: p[0]?.[0] ?? 0, y: p[0]?.[1] ?? 0, r: 0 };
  for (let i = 1; i < p.length; i++) {
    if (drin(k, p[i])) continue;
    k = { x: p[i][0], y: p[i][1], r: 0 };
    for (let j = 0; j < i; j++) {
      if (drin(k, p[j])) continue;
      k = aus2(p[i], p[j]);
      for (let m = 0; m < j; m++) if (!drin(k, p[m])) k = aus3(p[i], p[j], p[m]) ?? k;
    }
  }
  return k;
}

// Rundmaterial um eine Achse: Durchmesser (kleinster umschließender Kreis quer zur Achse) und Länge entlang der Achse
// aufmass: Zahl (je Seite) oder Aufmaß-Objekt (siehe aufmass.js: radial, Stirnseiten, feste Größe)
export function rundmaterial(netze, achse, aufmass = 0) {
  const z = rundZugaben(aufmass);
  const a = einheit(achse);
  const [u, v] = quer(a);
  const { k, min, max } = gemerkt(netze, `rund|${a.join(',')}`, () => {
    let lo = Infinity; let hi = -Infinity;
    const flach = allePunkte(netze).map((q) => { const s = dot(q, a); if (s < lo) lo = s; if (s > hi) hi = s; return [dot(q, u), dot(q, v)]; });
    return { k: umkreis(flach), min: lo, max: hi };
  });
  const lage = rundLage(2 * k.r, min, max, z);
  const mitte = add(add(mul(u, k.x), mul(v, k.y)), mul(a, lage.s));
  return { art: 'Rund', achse: a, durchmesser: lage.d, laenge: lage.l, mitte, kleiner: lage.kleiner, volumen: Math.PI * (lage.d / 2) ** 2 * lage.l };
}

// Durchmesser, Länge und Lage der Mitte auf der Achse (s) aus Bauteil-Durchmesser und -Ausdehnung [min, max] mit Zugaben;
// bei fester Größe mittig, `kleiner` = das Bauteil passt nicht hinein
function rundLage(dBauteil, min, max, z) {
  if (z.fest) return { d: z.fest.d, l: z.fest.l, s: (min + max) / 2, kleiner: z.fest.d < dBauteil - 1e-6 || z.fest.l < max - min - 1e-6 };
  return { d: dBauteil + 2 * z.radial, l: max - min + z.l1 + z.l2, s: (min - z.l1 + max + z.l2) / 2, kleiner: false };
}

// Quader entlang der CAD-Achsen oder einer eigenen Ausrichtung (basis = [X, Y, Z] als Einheitsvektoren, z. B. aus einer
// angeklickten Fläche und Kante); aufmass als Zahl oder Aufmaß-Objekt (je Richtung, Seiten/Oben/Unten, feste Größe).
// min/max sind Koordinaten in dieser Ausrichtung (ohne basis = CAD-Koordinaten); mit basis liefert das Ergebnis `achsen`.
export function quader(netze, aufmass = 0, basis = null) {
  const z = quaderZugaben(aufmass);
  const B = basis ?? [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  const schluessel = basis ? `box|${B.flat().map((v) => v.toFixed(6)).join(',')}` : 'box';
  const { min, max } = gemerkt(netze, schluessel, () => {
    const lo = [Infinity, Infinity, Infinity];
    const hi = [-Infinity, -Infinity, -Infinity];
    for (const q of allePunkte(netze)) for (let i = 0; i < 3; i++) { const w = dot(q, B[i]); if (w < lo[i]) lo[i] = w; if (w > hi[i]) hi[i] = w; }
    return { min: lo, max: hi };
  });
  let lo = min.map((m, i) => m - z.minus[i]);
  let hi = max.map((m, i) => m + z.plus[i]);
  let kleiner = false;
  if (z.fest) {
    lo = min.map((m, i) => (m + max[i]) / 2 - z.fest[i] / 2);
    hi = min.map((m, i) => (m + max[i]) / 2 + z.fest[i] / 2);
    kleiner = z.fest.some((w, i) => w < max[i] - min[i] - 1e-6);
  }
  const masse = [0, 1, 2].map((i) => hi[i] - lo[i]);
  return { art: 'Quader', x: masse[0], y: masse[1], z: masse[2], min: lo, max: hi, kleiner, volumen: masse[0] * masse[1] * masse[2], ...(basis ? { achsen: B } : {}) };
}

// Punkt aus Quader-Koordinaten (min/max) in CAD-Koordinaten
export function quaderPunkt(r, lokal) {
  const B = r.achsen ?? [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  return [0, 1, 2].map((k) => lokal[0] * B[0][k] + lokal[1] * B[1][k] + lokal[2] * B[2][k]);
}

// Konvexe Hülle von 2D-Punkten (monotone Kette)
function huelle2d(punkte) {
  const p = punkte.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (p.length < 3) return p;
  const kreuz = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const unten = [];
  for (const q of p) { while (unten.length >= 2 && kreuz(unten[unten.length - 2], unten[unten.length - 1], q) <= 0) unten.pop(); unten.push(q); }
  const oben = [];
  for (let i = p.length - 1; i >= 0; i--) { const q = p[i]; while (oben.length >= 2 && kreuz(oben[oben.length - 2], oben[oben.length - 1], q) <= 0) oben.pop(); oben.push(q); }
  return unten.slice(0, -1).concat(oben.slice(0, -1));
}

// Ausrichtung des Quaders aus einer Z-Richtung (Normale einer angeklickten Fläche) und optional einer X-Richtung (Kante
// oder Fläche). Ohne X: die Drehung um Z mit der kleinsten Grundfläche (wie „kleinstes Rohteil“ in CAM-Programmen).
// Liefert [X, Y, Z] als Einheitsvektoren (rechtshändig) oder null, wenn X und Z (fast) parallel sind.
export function quaderBasis(netze, zRichtung, xRichtung = null) {
  const ez = einheit(zRichtung);
  if (xRichtung) {
    const xp = sub(xRichtung, mul(ez, dot(xRichtung, ez)));
    if (laenge(xp) < 0.05 * laenge(xRichtung)) return null;
    const ex = einheit(xp);
    return [ex, cross(ez, ex), ez];
  }
  const [u, v] = quer(ez);
  const h = gemerkt(netze, `huelle|${ez.map((w) => w.toFixed(6)).join(',')}`, () => huelle2d(allePunkte(netze).map((q) => [dot(q, u), dot(q, v)])));
  const flaeche = (w) => {
    const c = Math.cos(w); const s = Math.sin(w);
    let x0 = Infinity; let x1 = -Infinity; let y0 = Infinity; let y1 = -Infinity;
    for (const [a, b] of h) { const x = a * c + b * s; const y = -a * s + b * c; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    return (x1 - x0) * (y1 - y0);
  };
  // Kanten der Hülle als Kandidaten (das kleinste Rechteck liegt an einer Hüllkante an), dazu 0°
  let best = 0; let bestF = flaeche(0);
  for (let i = 0; i < h.length; i++) {
    const a = h[i]; const b = h[(i + 1) % h.length];
    const w = Math.atan2(b[1] - a[1], b[0] - a[0]);
    const f = flaeche(w);
    if (f < bestF - 1e-9) { bestF = f; best = w; }
  }
  const ex = einheit(add(mul(u, Math.cos(best)), mul(v, Math.sin(best))));
  return [ex, cross(ez, ex), ez];
}

// Mögliche Rohteile (Quader und Rundmaterial je Achse) mit dem kleinsten Volumen als Vorschlag
export function rohteile(netze, aufmass = 0) {
  const liste = [quader(netze, aufmass), ...Object.entries(ACHSEN).map(([name, a]) => ({ ...rundmaterial(netze, a, aufmass), achsName: name }))];
  const vorschlag = liste.reduce((best, r) => (r.volumen < best.volumen ? r : best));
  return { liste, vorschlag };
}

// ---- Fläche analysieren
// Kleinster Eigenvektor einer symmetrischen 3x3-Matrix: Potenzverfahren auf (Spur·E − M), dessen größter Eigenvektor
// der kleinste von M ist
export function kleinsterEigenvektor(m) {
  const spur = m[0][0] + m[1][1] + m[2][2] + 1e-9;
  const b = m.map((z, r) => z.map((w, c) => (r === c ? spur : 0) - w));
  const spalten = [0, 1, 2].map((c) => [b[0][c], b[1][c], b[2][c]]);
  let v = einheit(spalten.reduce((x, y) => (laenge(y) > laenge(x) ? y : x)));
  for (let i = 0; i < 200; i++) v = einheit([dot(b[0], v), dot(b[1], v), dot(b[2], v)]);
  return v;
}

// Kreis durch 2D-Punkte (algebraische Ausgleichsrechnung nach Kåsa): Mittelpunkt und Radius
export function kreisAusgleich(p) {
  let sx = 0; let sy = 0; let sxx = 0; let syy = 0; let sxy = 0; let sz = 0; let sxz = 0; let syz = 0;
  for (const [x, y] of p) { const z = x * x + y * y; sx += x; sy += y; sxx += x * x; syy += y * y; sxy += x * y; sz += z; sxz += x * z; syz += y * z; }
  const n = p.length;
  // löse [sxx sxy sx; sxy syy sy; sx sy n] * [A B C] = [sxz syz sz]
  const M = [[sxx, sxy, sx, sxz], [sxy, syy, sy, syz], [sx, sy, n, sz]];
  for (let i = 0; i < 3; i++) {
    const piv = [i, i + 1, i + 2].filter((r) => r < 3).reduce((b, r) => (Math.abs(M[r][i]) > Math.abs(M[b][i]) ? r : b), i);
    [M[i], M[piv]] = [M[piv], M[i]];
    if (Math.abs(M[i][i]) < 1e-12) return null;
    for (let r = 0; r < 3; r++) if (r !== i) { const f = M[r][i] / M[i][i]; for (let c = i; c < 4; c++) M[r][c] -= f * M[i][c]; }
  }
  const A = M[0][3] / M[0][0]; const B = M[1][3] / M[1][1]; const C = M[2][3] / M[2][2];
  const x = A / 2; const y = B / 2;
  return { x, y, r: Math.sqrt(C + x * x + y * y) };
}

// Zu welcher CAD-Fläche gehört ein Dreieck? Liefert den Index in netz.flaechen oder -1.
export function flaecheZuDreieck(netz, dreieck) {
  return (netz.flaechen ?? []).findIndex(([a, b]) => dreieck >= a && dreieck <= b);
}

// Art und Maß einer CAD-Fläche: Ebene (Normale, Fläche), Zylinder (Durchmesser, Achse, Länge, Bohrung oder Welle) oder Freiform
export function flaecheAnalysieren(netz, flaechenIndex) {
  const [erstes, letztes] = netz.flaechen[flaechenIndex];
  const ecken = new Set();
  let flaeche = 0;
  for (let t = erstes; t <= letztes; t++) {
    const i = [netz.index[3 * t], netz.index[3 * t + 1], netz.index[3 * t + 2]];
    i.forEach((x) => ecken.add(x));
    const [a, b, c] = i.map((x) => punkt(netz.position, x));
    flaeche += laenge(cross(sub(b, a), sub(c, a))) / 2;
  }
  const idx = [...ecken];
  const p = idx.map((i) => punkt(netz.position, i));
  const n = idx.map((i) => einheit(punkt(netz.normal, i)));
  const dreiecke = [];
  for (let t = erstes; t <= letztes; t++) dreiecke.push(t);

  const mittelN = einheit(n.reduce((s, x) => add(s, x), [0, 0, 0]));
  if (n.every((x) => dot(x, mittelN) > 0.9995)) return { art: 'Ebene', normale: mittelN, flaeche, dreiecke };

  // Zylinder: alle Normalen stehen senkrecht auf der Achse
  const cov = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  for (const x of n) for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) cov[r][c] += x[r] * x[c];
  const achse = kleinsterEigenvektor(cov);
  if (n.every((x) => Math.abs(dot(x, achse)) < 0.03)) {
    const [u, v] = quer(achse);
    const k = kreisAusgleich(p.map((q) => [dot(q, u), dot(q, v)]));
    if (k) {
      let min = Infinity; let max = -Infinity;
      for (const q of p) { const s = dot(q, achse); if (s < min) min = s; if (s > max) max = s; }
      const mitte = add(add(mul(u, k.x), mul(v, k.y)), mul(achse, (min + max) / 2));
      // Bohrung: Normalen zeigen zur Achse hin
      const nachInnen = p.reduce((s, q, i) => s + dot(n[i], sub(q, mitte)) - dot(n[i], achse) * dot(sub(q, mitte), achse), 0) < 0;
      // Wie weit läuft die Fläche um die Achse? Unter 300° ist es eine Rundung (Radius), sonst ein ganzer Durchmesser
      const w = p.map((q) => Math.atan2(dot(q, v) - k.y, dot(q, u) - k.x)).sort((x, y) => x - y);
      let luecke = w.length ? 2 * Math.PI - (w[w.length - 1] - w[0]) : 2 * Math.PI;
      for (let i = 1; i < w.length; i++) luecke = Math.max(luecke, w[i] - w[i - 1]);
      const umlauf = ((2 * Math.PI - luecke) * 180) / Math.PI;
      return { art: 'Zylinder', durchmesser: 2 * k.r, radius: k.r, umlauf, rundung: umlauf < 300, achse, mitte, laenge: max - min, bohrung: nachInnen, flaeche, dreiecke };
    }
  }
  return { art: 'Freiform', flaeche, dreiecke };
}

// Messpunkt zu einem Klick: auf einem Zylinder der nächste Punkt auf seiner Achse (Mitte von Bohrung oder Welle),
// sonst der angeklickte Punkt selbst
export function messpunkt(klick, analyse) {
  if (analyse?.art !== 'Zylinder') return { punkt: klick, art: 'Fläche' };
  const s = dot(sub(klick, analyse.mitte), analyse.achse);
  return { punkt: add(analyse.mitte, mul(analyse.achse, s)), art: analyse.bohrung ? 'Bohrungsmitte' : 'Wellenmitte' };
}

export function abstand(a, b) {
  const d = sub(b, a);
  return { gesamt: laenge(d), dx: Math.abs(d[0]), dy: Math.abs(d[1]), dz: Math.abs(d[2]) };
}

// ---- Drehfrästeile
// Alle Zylinderflächen des Modells (mit Netz- und Flächennummer), Grundlage für die Drehachsen
export function zylinderFlaechen(netze) {
  const liste = [];
  netze.forEach((n, ni) => (n.flaechen ?? []).forEach((_f, fi) => {
    const a = flaecheAnalysieren(n, fi);
    if (a.art === 'Zylinder') liste.push({ ...a, netzIndex: ni, flaechenIndex: fi });
  }));
  return liste;
}

// Abstand eines Punkts von einer Achse (Gerade durch p mit Richtung a, a als Einheitsvektor)
function achsAbstand(q, p, a) {
  const d = sub(q, p);
  return laenge(sub(d, mul(a, dot(d, a))));
}

// Gleichachsige Zylinder zu Drehachsen zusammenfassen. Am wichtigsten ist die Achse mit der meisten gedrehten Außenfläche
// (Wellen, Absätze), Bohrungen zählen halb. Je Achse: größter Außendurchmesser (= Drehdurchmesser) und alle Durchmesser.
export function drehachsen(netze, zylinder = zylinderFlaechen(netze)) {
  const box = quader(netze);
  const toleranz = Math.max(0.05, 1e-3 * Math.max(box.x, box.y, box.z));
  const gruppen = [];
  // Erst ganze Durchmesser, dann Teilstücke: Ein Stück unter 180° (z. B. eine gerundete Ecke an einer Fräsplatte) gehört nur
  // zu einer schon bekannten Achse, eine eigene Drehachse macht es nicht.
  const reihe = [...zylinder].sort((a, b) => (b.umlauf ?? 360) - (a.umlauf ?? 360));
  for (const z of reihe) {
    let g = gruppen.find((x) => Math.abs(dot(x.achse, z.achse)) > 0.9995 && achsAbstand(z.mitte, x.punkt, x.achse) < toleranz);
    if (!g && (z.umlauf ?? 360) < 180) continue;
    if (!g) { g = { achse: z.achse, punkt: z.mitte, flaeche: 0, aussenFlaeche: 0, aussenDurchmesser: 0, durchmesser: [], flaechen: [] }; gruppen.push(g); }
    g.flaeche += z.flaeche;
    if (!z.bohrung) { g.aussenFlaeche += z.flaeche; g.aussenDurchmesser = Math.max(g.aussenDurchmesser, z.durchmesser); }
    g.durchmesser.push({ wert: z.durchmesser, bohrung: z.bohrung });
    g.flaechen.push([z.netzIndex, z.flaechenIndex]);
  }
  for (const g of gruppen) {
    g.gewicht = g.aussenFlaeche + g.flaeche / 2;
  }
  gruppen.sort((a, b) => b.gewicht - a.gewicht);
  for (const g of gruppen.slice(0, 6)) Object.assign(g, achseVerfeinern(netze, g));
  return gruppen;
}

// Achse aus den Netzpunkten aller ihrer Zylinder zugleich ausgleichen. Die Achse eines einzelnen Zylinders kommt aus seinen
// Normalen, und die sind im Netz nur gemittelt: schon 0,002 mm Versatz oder 0,01° Kippung machen aus einem Durchmesser im
// Profil ein breites Band, und die Drehkontur daraus wird falsch. Die Punkte selbst liegen genau auf der Fläche.
// g: { achse, punkt, flaechen: [[Netz, Fläche]] }, liefert { achse, punkt, achsAbweichung } (größter Rest in mm).
export function achseVerfeinern(netze, g) {
  const saetze = [];
  for (const [ni, fi] of g.flaechen ?? []) {
    const n = netze[ni]; const [t0, t1] = n.flaechen[fi];
    const ids = [...new Set(n.index.slice(3 * t0, 3 * t1 + 3))];
    if (ids.length < 6) continue;
    const schritt = Math.max(1, Math.floor(ids.length / 400));
    saetze.push(ids.filter((_x, i) => i % schritt === 0).map((i) => punkt(n.position, i)));
  }
  if (!saetze.length) return {};
  const mitteZ = (() => { const a = einheit(g.achse); let s = 0; let k = 0; for (const P of saetze) for (const q of P) { s += dot(sub(q, g.punkt), a); k++; } return s / k; })();
  const start = { achse: einheit(g.achse), punkt: add(g.punkt, mul(einheit(g.achse), mitteZ)) };
  const rest = (l, P) => { const r = P.map((q) => achsAbstand(q, l.punkt, l.achse)); return (Math.max(...r) - Math.min(...r)) / 2; };
  const ausgleich = (teile) => {
    let l = start;
    for (let runde = 0; runde < 12; runde++) {
      const [u, v] = quer(l.achse);
      const M = Array.from({ length: 4 }, () => new Array(4).fill(0)); const R = new Array(4).fill(0);
      let laengeZ = 1e-9;
      for (const P of teile) for (const q of P) laengeZ = Math.max(laengeZ, Math.abs(dot(sub(q, l.punkt), l.achse)));
      for (const P of teile) {
        const J = []; const r = [];
        for (const q of P) {
          const d = sub(q, l.punkt); const pu = dot(d, u); const pv = dot(d, v); const rr = Math.hypot(pu, pv) || 1; const z = dot(d, l.achse) / laengeZ;
          J.push([-pu / rr, -pv / rr, (-z * pu) / rr, (-z * pv) / rr]); r.push(rr);
        }
        // Der Radius jedes Zylinders ist frei: alles auf den Mittelwert dieses Zylinders beziehen
        const mj = [0, 1, 2, 3].map((k) => J.reduce((s, x) => s + x[k], 0) / J.length); const mr = r.reduce((s, x) => s + x, 0) / r.length;
        J.forEach((x, i) => { for (let a = 0; a < 4; a++) { R[a] -= (x[a] - mj[a]) * (r[i] - mr); for (let b = 0; b < 4; b++) M[a][b] += (x[a] - mj[a]) * (x[b] - mj[b]); } });
      }
      const spur = M[0][0] + M[1][1] + M[2][2] + M[3][3];
      for (let k = 0; k < 4; k++) M[k][k] += 1e-10 * spur;
      const x = gauss(M, R);
      if (!x || !x.every(Number.isFinite)) return null;
      l = { achse: einheit(add(l.achse, add(mul(u, x[2] / laengeZ), mul(v, x[3] / laengeZ)))), punkt: add(l.punkt, add(mul(u, x[0]), mul(v, x[1]))) };
      if (Math.hypot(...x) < 1e-10) break;
    }
    return l;
  };
  const grenze = 2e-3;
  let l = ausgleich(saetze);
  if (!l || Math.max(...saetze.map((P) => rest(l, P))) > grenze) {
    // Ein Zylinder sitzt nicht auf derselben Achse (außermittig): die Achse nehmen, auf der die meisten Punkte passen
    let best = null;
    for (const P of [...saetze].sort((a, b) => b.length - a.length).slice(0, 12)) {
      const e = ausgleich([P]);
      if (!e) continue;
      const dazu = saetze.filter((Q) => rest(e, Q) <= grenze);
      const summe = dazu.reduce((s, Q) => s + Q.length, 0);
      if (dazu.length && (!best || summe > best.summe)) best = { summe, dazu };
    }
    l = best ? ausgleich(best.dazu) : l;
    if (!l) return {};
  }
  // Liegt die Achse praktisch auf einer CAD-Achse, genau diese nehmen
  for (const e of Object.values(ACHSEN)) {
    const c = dot(l.achse, e);
    if (Math.abs(c) > 0.99 && laenge(cross(l.achse, e)) < 2e-5) l.achse = mul(e, Math.sign(c));
  }
  // Bezugspunkt an derselben Stelle entlang der Achse wie vorher
  const z = dot(sub(g.punkt, l.punkt), l.achse);
  const passend = saetze.map((P) => rest(l, P)).filter((x) => x <= grenze);
  return { achse: l.achse, punkt: add(l.punkt, mul(l.achse, z)), achsAbweichung: passend.length ? Math.max(...passend) : Infinity };
}

// Ist das ein Dreh(fräs)teil? Ja, wenn die wichtigste Drehachse gedrehte Außenflächen hat und ihre Zylinder einen
// nennenswerten Teil der Oberfläche ausmachen (Schwelle als Anteil, Standard 30 %).
export function drehteilErkennen(netze, { schwelle = 0.3, zylinder } = {}) {
  const achsen = drehachsen(netze, zylinder);
  const haupt = achsen[0] ?? null;
  const gesamt = volumenUndFlaeche(netze).flaeche || 1;
  const anteil = haupt ? haupt.flaeche / gesamt : 0;
  return { istDrehteil: !!haupt && haupt.aussenFlaeche > 0 && anteil >= schwelle, anteil, haupt, achsen };
}

// Die Drehachse zu einer angeklickten Zylinderfläche (Referenz): die passende Gruppe oder eine neue aus der Fläche
export function achseZuFlaeche(achsen, analyse) {
  const g = achsen.find((x) => Math.abs(dot(x.achse, analyse.achse)) > 0.9995 && achsAbstand(analyse.mitte, x.punkt, x.achse) < 0.05 + 1e-3 * analyse.durchmesser);
  return g ?? { achse: analyse.achse, punkt: analyse.mitte, aussenDurchmesser: analyse.bohrung ? 0 : analyse.durchmesser, durchmesser: [{ wert: analyse.durchmesser, bohrung: analyse.bohrung }] };
}

// Rundmaterial zum Drehen: mittig auf der Drehachse. Hülle = alles, was absteht (auch Fräskonturen), muss ins Rohteil;
// mit durchmesser (z. B. dem größten Drehdurchmesser) wird stattdessen dieser Wert genommen.
export function drehrohteil(netze, achse, punktAufAchse, { aufmass = 0, durchmesser = null } = {}) {
  const z = rundZugaben(aufmass);
  const a = einheit(achse);
  const { rMax, min, max } = gemerkt(netze, `dreh|${a.join(',')}|${punktAufAchse.join(',')}`, () => {
    let rm = 0; let lo = Infinity; let hi = -Infinity;
    for (const n of netze) {
      for (let i = 0; i < n.position.length; i += 3) {
        const d = [n.position[i] - punktAufAchse[0], n.position[i + 1] - punktAufAchse[1], n.position[i + 2] - punktAufAchse[2]];
        const s = dot(d, a);
        if (s < lo) lo = s;
        if (s > hi) hi = s;
        const r = laenge(sub(d, mul(a, s)));
        if (r > rm) rm = r;
      }
    }
    return { rMax: rm, min: lo, max: hi };
  });
  const huelle = 2 * rMax;
  const lage = rundLage(durchmesser || huelle, min, max, z);
  return { art: 'Rund', drehteil: true, achse: a, punkt: punktAufAchse, durchmesser: lage.d, huelle: huelle + 2 * z.radial, huelleBauteil: huelle, laenge: lage.l, kleiner: lage.kleiner, mitte: add(punktAufAchse, mul(a, lage.s)), volumen: Math.PI * (lage.d / 2) ** 2 * lage.l };
}

// ---- Genaue Flächenart (nur auf Wunsch: Klick oder Überfahren, nicht für alle Flächen beim Laden)
// Zusätzlich zu Ebene und Zylinder: Kegel (Fase an Drehteilen) und Rundung mit festem Radius (Torus wie die Rundung an
// einem Wellenabsatz, Kugel, Rundung entlang einer Kante). Grundlage sind die Eckpunkte mit ihren Normalen.
// bezugsachsen: bekannte Drehachsen [{ achse, punkt }]; ein Kegel fast gleichachsig dazu wird genau darauf bezogen.
export function flaecheGenau(netz, flaechenIndex, bezugsachsen = []) {
  const a = flaecheAnalysieren(netz, flaechenIndex);
  if (a.art !== 'Freiform') return a;
  // Rundung um eine Drehachse: Radius genau aus dem Profil der Punkte (die Netznormalen sind dort oft grob falsch)
  if (bezugsachsen.length) {
    const d = drehflaeche(netz, flaechenIndex, bezugsachsen);
    if (d?.profil === 'kreis') {
      const kugel = d.rc < 0.02 * d.radius;
      return { ...a, art: 'Rundung', radius: d.radius, aussen: d.aussen, kugel, achse: d.achse, punkt: add(d.punkt, mul(d.achse, d.zc)) };
    }
  }
  const ecken = new Set();
  for (const t of a.dreiecke) for (let k = 0; k < 3; k++) ecken.add(netz.index[3 * t + k]);
  const idx = [...ecken];
  const p = idx.map((i) => punkt(netz.position, i));
  const n = idx.map((i) => einheit(punkt(netz.normal, i)));
  return kegelErkennen(p, n, a, bezugsachsen) ?? rundungErkennen(p, n, a) ?? rohrRundung(p, n, a) ?? a;
}

// 3x3-Gleichungssystem (Cramer), null wenn singulär
function loese3(A, b) {
  const det = (m) => m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
  const d = det(A);
  if (Math.abs(d) < 1e-12) return null;
  return [0, 1, 2].map((k) => det(A.map((z, r) => z.map((w, c) => (c === k ? b[r] : w)))) / d);
}

// Kegel: alle Normalen schließen mit der Achse denselben Winkel ein (liegen auf einem Kreis der Einheitskugel)
export function kegelErkennen(p, n, basis = {}, bezugsachsen = []) {
  if (n.length < 4) return null;
  const m = mul(n.reduce((s, x) => add(s, x), [0, 0, 0]), 1 / n.length);
  const cov = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  for (const x of n) { const d = sub(x, m); for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) cov[r][c] += d[r] * d[c]; }
  let achse = kleinsterEigenvektor(cov);
  const c = n.reduce((s, x) => s + dot(x, achse), 0) / n.length;
  if (Math.abs(c) < 0.03 || Math.abs(c) > 0.995) return null; // Zylinder oder Ebene
  // die gemittelten Normalen an Rändern und Spitze weichen ab: 90 % müssen passen, die Punkte prüfen den Rest
  const passt = n.map((x) => Math.abs(dot(x, achse) - c) < 0.02);
  if (passt.filter(Boolean).length < 0.9 * n.length) return null;
  // die Normalen müssen wirklich um die Achse laufen (nicht nur eine leicht gewölbte Fläche)
  if (Math.max(...n.map((x) => laenge(sub(x, m)))) < 0.1) return null;
  // Punkt auf der Achse: alle Normalengeraden schneiden die Achse
  const A = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  const b = [0, 0, 0];
  const ps = mul(p.reduce((s, x) => add(s, x), [0, 0, 0]), 1 / p.length);
  const zuschlag = (v, q, w) => { for (let r = 0; r < 3; r++) { for (let k = 0; k < 3; k++) A[r][k] += w * ((r === k ? 1 : 0) - v[r] * v[k]); b[r] += w * (q[r] - v[r] * dot(v, q)); } };
  p.forEach((q, i) => { if (passt[i]) zuschlag(n[i], q, 1); });
  for (let r = 0; r < 3; r++) { for (let k = 0; k < 3; k++) A[r][k] += 1e-3 * n.length * achse[r] * achse[k]; b[r] += 1e-3 * n.length * achse[r] * dot(achse, ps); }
  let o = loese3(A, b);
  if (!o) return null;
  // fast gleichachsig zu einer bekannten Drehachse (Fase, Kegel am Drehteil): genau diese Achse nehmen
  for (const ba of bezugsachsen) {
    const l = laenge(ba.achse);
    const e = mul(ba.achse, 1 / l);
    if (Math.abs(dot(e, achse)) > 0.995 && achsAbstand(o, ba.punkt, e) < 0.05 * Math.max(...p.map((q) => achsAbstand(q, ba.punkt, e))) + 0.05) {
      achse = dot(e, achse) < 0 ? mul(e, -1) : e;
      o = ba.punkt;
      break;
    }
  }
  const radien = p.map((q) => achsAbstand(q, o, achse));
  const s = p.map((q) => dot(sub(q, o), achse));
  // Abweichung prüfen: Punkte müssen auf einem Kegel um diese Achse liegen (Radius linear in s)
  const sMin = Math.min(...s); const sMax = Math.max(...s);
  if (sMax - sMin < 1e-6) return null;
  // Winkel aus den Punkten (die Normalen sind nur gemittelt): Ausgleichsgerade Radius über Lage entlang der Achse
  const sm = s.reduce((x, y) => x + y, 0) / s.length;
  const rm = radien.reduce((x, y) => x + y, 0) / radien.length;
  let sxy = 0; let sxx = 0;
  s.forEach((x, i) => { sxy += (x - sm) * (radien[i] - rm); sxx += (x - sm) ** 2; });
  const steigung = sxx ? sxy / sxx : 0;
  // Punkte müssen auf diesem Kegel liegen
  const abw = Math.max(...s.map((x, i) => Math.abs(rm + steigung * (x - sm) - radien[i])));
  if (abw > Math.max(0.01 * rm, 2e-3)) return null;
  if (c < 0) achse = mul(achse, -1);
  const winkel = (Math.atan(Math.abs(steigung)) * 180) / Math.PI; // Mantellinie zur Achse
  return { ...basis, art: 'Kegel', achse, punkt: o, winkel, durchmesserMin: 2 * Math.min(...radien), durchmesserMax: 2 * Math.max(...radien), laenge: sMax - sMin };
}

// Lineares Gleichungssystem (Gauß mit Spaltenpivot), null wenn singulär
function gauss(A, b) {
  const n = b.length;
  const M = A.map((z, i) => [...z, b[i]]);
  for (let i = 0; i < n; i++) {
    let piv = i;
    for (let r = i + 1; r < n; r++) if (Math.abs(M[r][i]) > Math.abs(M[piv][i])) piv = r;
    if (Math.abs(M[piv][i]) < 1e-14) return null;
    [M[i], M[piv]] = [M[piv], M[i]];
    for (let r = 0; r < n; r++) if (r !== i) { const f = M[r][i] / M[i][i]; for (let c = i; c <= n; c++) M[r][c] -= f * M[i][c]; }
  }
  return M.map((z, i) => z[n] / z[i]);
}

// Kugel durch Punkte (algebraisch): Mittelpunkt und Radius
function kugelAusgleich(p) {
  const A = [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]];
  const b = [0, 0, 0, 0];
  for (const q of p) {
    const z = [2 * q[0], 2 * q[1], 2 * q[2], 1];
    const w = dot(q, q);
    for (let r = 0; r < 4; r++) { for (let c = 0; c < 4; c++) A[r][c] += z[r] * z[c]; b[r] += z[r] * w; }
  }
  const x = gauss(A, b);
  if (!x) return null;
  const m = [x[0], x[1], x[2]];
  return { m, r: Math.sqrt(Math.max(0, x[3] + dot(m, m))) };
}

// Rundung mit festem Radius (Torus wie am Wellenabsatz, Kugel an einer Ecke): Die Normalen aus dem STEP-Leser sind nur
// gemittelt (einige Grad ungenau), die Punkte liegen dagegen genau auf der Fläche. Deshalb:
// 1. grob mit den Normalen: Mitte = Punkt − r·Normale; beim richtigen r liegen die Mitten auf der Mittellinie der Rundung
//    (Kreis) bzw. in einem Punkt (Kugel),
// 2. genau mit den Punkten: Kugel bzw. Kreisquerschnitt um diese Mittellinie ausgleichen und die Abweichung prüfen.
// Liefert radius und aussen (außen gewölbt) oder innen (Hohlkehle).
export function rundungErkennen(p, n, basis = {}) {
  const t = radiusGrob(p, n);
  if (t === null) return null;
  const aussen = t > 0;
  const groesse = Math.max(...[0, 1, 2].map((k) => Math.max(...p.map((q) => q[k])) - Math.min(...p.map((q) => q[k]))));
  const genug = (radien, r) => {
    const mittel = radien.reduce((x, y) => x + y, 0) / radien.length;
    return Math.max(...radien.map((x) => Math.abs(x - r))) <= Math.max(0.01 * r, 2e-4 * groesse, 1e-4) && Math.abs(mittel - r) <= 0.005 * r + 1e-4;
  };
  // Mitten der Rundung (grob)
  const mitten = p.map((q, i) => sub(q, mul(n[i], t)));
  const schwer = mul(mitten.reduce((s, x) => add(s, x), [0, 0, 0]), 1 / mitten.length);
  const streuung = Math.max(...mitten.map((x) => laenge(sub(x, schwer))));
  if (streuung < 0.25 * Math.abs(t)) {
    // Kugel
    const k = kugelAusgleich(p);
    if (!k || !genug(p.map((q) => laenge(sub(q, k.m))), k.r)) return null;
    return { ...basis, art: 'Rundung', radius: k.r, aussen, kugel: true };
  }
  // Mittellinie als Kreis: Ebene und Kreis durch die Mitten
  const cov = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  for (const x of mitten) { const d = sub(x, schwer); for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) cov[r][c] += d[r] * d[c]; }
  const w = kleinsterEigenvektor(cov);
  const [u, v] = quer(w);
  const kreis = kreisAusgleich(mitten.map((x) => [dot(sub(x, schwer), u), dot(sub(x, schwer), v)]));
  if (!kreis || !Number.isFinite(kreis.r)) return null;
  const c = add(schwer, add(mul(u, kreis.x), mul(v, kreis.y)));
  // Querschnitt: jeder Punkt als (Abstand von der Achse durch c mit Richtung w, Höhe entlang w), Kreis ausgleichen
  const quer2d = p.map((q) => { const d = sub(q, c); const h = dot(d, w); return [Math.sqrt(Math.max(0, dot(d, d) - h * h)), h]; });
  const qk = kreisAusgleich(quer2d);
  if (!qk || qk.r > 0.6 * groesse + Math.abs(t)) return null;
  if (!genug(quer2d.map(([a, b]) => Math.hypot(a - qk.x, b - qk.y)), qk.r)) return null;
  return { ...basis, art: 'Rundung', radius: qk.r, aussen, achse: w, punkt: c };
}

// Grober Radius aus den Normalen: Wo sich Lage und Normale in dieselbe Richtung ändern (quer über die Rundung), ist
// Abstand / Normalenänderung = r. Positiv = außen gewölbt. null, wenn sich die Normalen kaum ändern.
function radiusGrob(p, n) {
  if (p.length < 6) return null;
  const schritt = Math.max(1, Math.ceil(p.length / 600));
  const werte = [];
  for (let i = 0; i < p.length; i += schritt) {
    for (let j = i + schritt; j < p.length; j += schritt) {
      const dn = sub(n[j], n[i]);
      const ln = laenge(dn);
      if (ln < 0.1) continue;
      const dp = sub(p[j], p[i]);
      const lp = laenge(dp);
      if (lp < 1e-9) continue;
      const cos = dot(dp, dn) / (lp * ln);
      if (Math.abs(cos) < 0.98) continue;
      werte.push(cos > 0 ? lp / ln : -lp / ln);
    }
  }
  if (werte.length < 2) return null;
  werte.sort((a, b) => Math.abs(a) - Math.abs(b));
  return werte[Math.floor(werte.length * 0.05)];
}

// Rundung mit festem Radius entlang einer beliebigen Kante (Kante als Kurve, nicht nur Kreis oder Gerade), z. B. an einer
// gefrästen Außenkontur. Jeder Querschnitt ist ein Kreisbogen mit Radius r. Die Normalen sind ungenau, deshalb nur grob:
// Mitte ≈ Punkt − r·Normale; Punkte mit nahen Mitten liegen auf einem Querschnitt. Je Querschnitt wird der Kreis genau
// aus den Punkten ausgeglichen (in der Ebene quer zur Kante); alle Querschnitte müssen denselben Radius ergeben.
export function rohrRundung(p, n, basis = {}) {
  const t = radiusGrob(p, n);
  if (t === null || p.length < 8) return null;
  const r0 = Math.abs(t);
  // höchstens 1500 Punkte betrachten
  const schritt = Math.max(1, Math.ceil(p.length / 1500));
  const P = []; const C = [];
  for (let i = 0; i < p.length; i += schritt) { P.push(p[i]); C.push(sub(p[i], mul(n[i], t))); }
  const anker = Math.min(48, P.length);
  const radien = [];
  let versucht = 0;
  for (let k = 0; k < anker; k++) {
    const i = Math.floor((k * (P.length - 1)) / Math.max(anker - 1, 1));
    const nah = [];
    for (let j = 0; j < P.length; j++) if (laenge(sub(C[j], C[i])) < 0.6 * r0) nah.push(j);
    if (nah.length < 4) continue;
    versucht++;
    // Richtung der Kante: aus den Mitten (liegen entlang der Kante), wenn sie deutlich streuen; sonst ist es ein einzelner
    // Querschnitt, dessen Punkte in einer Ebene quer zur Kante liegen
    const hauptachsen = (liste) => {
      const m = mul(liste.reduce((s, x) => add(s, x), [0, 0, 0]), 1 / liste.length);
      const cov = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
      for (const x of liste) { const d = sub(x, m); for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) cov[r][c] += d[r] * d[c]; }
      return { m, cov };
    };
    const { cov: cc } = hauptachsen(nah.map((j) => C[j]));
    const spur = cc[0][0] + cc[1][1] + cc[2][2];
    const klein = kleinsterEigenvektor(cc);
    // größte Streurichtung: Potenzverfahren auf cc
    let gross = einheit([cc[0][0] + 1e-12, cc[1][0], cc[2][0]]);
    for (let s = 0; s < 60; s++) gross = einheit([dot(cc[0], gross), dot(cc[1], gross), dot(cc[2], gross)]);
    const l1 = dot(gross, [dot(cc[0], gross), dot(cc[1], gross), dot(cc[2], gross)]);
    const l3 = dot(klein, [dot(cc[0], klein), dot(cc[1], klein), dot(cc[2], klein)]);
    const l2 = Math.max(spur - l1 - l3, 0);
    let richtung;
    let auswahl = nah;
    if (Math.sqrt(l1 / nah.length) > 0.12 * r0 && l1 > 6 * l2) {
      richtung = gross;
      auswahl = nah.filter((j) => Math.abs(dot(sub(C[j], C[i]), richtung)) < 0.25 * r0);
    } else {
      richtung = kleinsterEigenvektor(hauptachsen(nah.map((j) => P[j])).cov);
    }
    if (auswahl.length < 4) continue;
    const [u, v] = quer(richtung);
    const pts = auswahl.map((j) => [dot(P[j], u), dot(P[j], v)]);
    const kr = kreisAusgleich(pts);
    if (!kr || !Number.isFinite(kr.r)) continue;
    // der Bogen muss lang genug sein, sonst ist der Kreis unbestimmt
    const w = pts.map(([x, y]) => Math.atan2(y - kr.y, x - kr.x)).sort((a, b) => a - b);
    let luecke = 2 * Math.PI - (w[w.length - 1] - w[0]);
    for (let q = 1; q < w.length; q++) luecke = Math.max(luecke, w[q] - w[q - 1]);
    if (2 * Math.PI - luecke < 0.25) continue;
    const abw = Math.max(...pts.map(([x, y]) => Math.abs(Math.hypot(x - kr.x, y - kr.y) - kr.r)));
    if (abw > Math.max(0.01 * kr.r, 2e-3)) continue;
    radien.push(kr.r);
  }
  if (radien.length < 5 || radien.length < 0.6 * versucht) return null;
  radien.sort((a, b) => a - b);
  const r = radien[Math.floor(radien.length / 2)];
  if (radien.filter((x) => Math.abs(x - r) <= 0.02 * r + 1e-4).length < 0.8 * radien.length) return null;
  if (r < 0.6 * r0 || r > 1.6 * r0) return null;
  return { ...basis, art: 'Rundung', radius: r, aussen: t > 0, entlangKante: true };
}

// ---- Drehflächen um eine bekannte Achse (Rundung, Fase, Durchmesser am Drehteil)
// Das Netz aus dem STEP-Leser hat an kleinen Rundungen (R0,2) schmale, schräg liegende Dreiecke: die Normalen weichen bis
// über 40° ab (Streifen in der Darstellung, Rundung nicht erkannt), die Punkte liegen aber genau auf der Fläche. Läuft die
// Fläche um eine Drehachse, ist ihr Profil (z entlang der Achse, r Abstand) eine Linie (Zylinder, Kegel, Planfläche) oder
// ein Kreis (Rundung, Kugel). Daraus folgen Maß und exakte Normalen.
// achsen: [{ achse, punkt }]; elemente: exakte Profile aus dem CAD (lib/stepGeometrie.js), gehen vor. Liefert { profil: 'linie'|'kreis', achse, punkt, zc, rc, radius, aussen, ecken, normalen } oder null.
export function drehflaeche(netz, flaechenIndex, achsen, elemente = null) {
  const [erstes, letztes] = netz.flaechen[flaechenIndex];
  const ecken = new Set();
  for (let t = erstes; t <= letztes; t++) for (let k = 0; k < 3; k++) ecken.add(netz.index[3 * t + k]);
  const idx = [...ecken];
  if (idx.length < 4) return null;
  const P = idx.map((i) => punkt(netz.position, i));
  // Ebene Flächen sind nur quer zur Achse Drehflächen (Planfläche); eine schmale Fräsfläche hätte sonst fast festen Abstand
  let nMittel = null;
  if (netz.normal) {
    const N = idx.map((i) => einheit(punkt(netz.normal, i)));
    const m = einheit(N.reduce((x, y) => add(x, y), [0, 0, 0]));
    if (N.every((x) => dot(x, m) > 0.9995)) nMittel = m;
  }
  for (const g of achsen) {
    if (nMittel && Math.abs(dot(nMittel, einheit(g.achse))) < 0.9995) continue;
    const a = einheit(g.achse);
    const o = g.punkt;
    const zr = (q) => { const d = sub(q, o); const z = dot(d, a); return [z, laenge(sub(d, mul(a, z)))]; };
    // erst grob an wenigen Punkten, dann alle
    const stich = idx.length > 24 ? Array.from({ length: 24 }, (_, k) => P[Math.floor((k * (P.length - 1)) / 23)]) : P;
    const st = stich.map(zr);
    const alle = P.map(zr);
    const pr = cadTreffer(st, alle, elemente) ?? (profilAusgleich(st) && profilAusgleich(alle));
    if (!pr) continue;
    // Die Fläche muss um die Achse laufen: Normalen ohne Anteil in Umfangsrichtung (auch eine Ebene durch die Achse hat
    // ein lineares Profil, aber Normalen quer dazu). Die Netznormalen sind grob, deshalb der Median.
    const tang = []; const radial = [];
    P.forEach((q, i) => {
      const d = sub(q, o);
      const rv = sub(d, mul(a, dot(d, a)));
      const lr = laenge(rv);
      radial.push(lr > 1e-9 ? mul(rv, 1 / lr) : [0, 0, 0]);
      if (lr > 1e-9 && netz.normal) tang.push(Math.abs(dot(einheit(punkt(netz.normal, idx[i])), einheit(cross(a, rv)))));
    });
    tang.sort((x, y) => x - y);
    if (tang.length && tang[Math.floor(tang.length / 2)] > 0.2) continue;
    // exakte Normalen aus dem Profil, Richtung wie die Netznormalen (nach außen aus dem Material)
    const n2 = pr.pts.map(([z, r]) => (pr.art === 'kreis' ? [(z - pr.zc) / pr.radius, (r - pr.rc) / pr.radius] : [-pr.dr, pr.dz]));
    const normalen = n2.map(([nz, nr], i) => add(mul(a, nz), mul(radial[i], nr)));
    let s = 0;
    if (netz.normal) normalen.forEach((x, i) => { s += dot(x, punkt(netz.normal, idx[i])); });
    const vz = s < 0 ? -1 : 1;
    return {
      profil: pr.art, achse: a, punkt: o, zc: pr.zc, rc: pr.rc, dz: pr.dz, dr: pr.dr, radius: pr.radius, abw: pr.abw, cad: !!pr.cad, pts: pr.pts, aussen: vz > 0,
      zMin: pr.zMin, zMax: pr.zMax, rMin: pr.rMin, rMax: pr.rMax, ecken: idx, normalen: normalen.map((x) => mul(x, vz)),
    };
  }
  return null;
}

// Das CAD-Element, auf dem alle Punkte liegen (das nächste, höchstens 0,002 mm daneben), sonst null
function cadTreffer(stich, pts, elemente) {
  if (!elemente?.length) return null;
  const weg = (e, l) => { let m = 0; for (const [z, r] of l) { m = Math.max(m, e.art === 'kreis' ? Math.abs(Math.hypot(z - e.zc, r - e.rc) - e.radius) : Math.abs(-(z - e.zc) * e.dr + (r - e.rc) * e.dz)); if (m > 2e-3) break; } return m; };
  let best = null;
  for (const e of elemente) {
    if (weg(e, stich) > 2e-3) continue;
    const abw = weg(e, pts);
    if (abw <= 2e-3 && (!best || abw < best.abw)) best = { e, abw };
  }
  if (!best) return null;
  const zs = pts.map((p) => p[0]); const rs = pts.map((p) => p[1]);
  const mm = (l, f) => l.reduce((x, y) => f(x, y));
  return { ...best.e, pts, abw: best.abw, cad: true, zMin: mm(zs, Math.min), zMax: mm(zs, Math.max), rMin: mm(rs, Math.min), rMax: mm(rs, Math.max) };
}

// Profilpunkte (z, r) als Linie oder Kreis ausgleichen; null, wenn beides nicht genau genug passt
function profilAusgleich(pts) {
  let zMin = Infinity; let zMax = -Infinity; let rMin = Infinity; let rMax = -Infinity;
  for (const [z, r] of pts) { zMin = Math.min(zMin, z); zMax = Math.max(zMax, z); rMin = Math.min(rMin, r); rMax = Math.max(rMax, r); }
  const groesse = Math.max(zMax - zMin, rMax - rMin);
  const tol = Math.max(5e-4, 3e-4 * groesse);
  const zm = pts.reduce((s, p) => s + p[0], 0) / pts.length;
  const rm = pts.reduce((s, p) => s + p[1], 0) / pts.length;
  const basis = { pts, zMin, zMax, rMin, rMax };
  // Linie (Hauptrichtung der Punkte)
  let szz = 0; let srr = 0; let szr = 0;
  for (const [z, r] of pts) { szz += (z - zm) ** 2; srr += (r - rm) ** 2; szr += (z - zm) * (r - rm); }
  const w = 0.5 * Math.atan2(2 * szr, szz - srr);
  const dz = Math.cos(w); const dr = Math.sin(w);
  const abwL = Math.max(...pts.map(([z, r]) => Math.abs(-(z - zm) * dr + (r - rm) * dz)));
  if (abwL <= tol) return { ...basis, art: 'linie', dz, dr, zc: zm, rc: rm, abw: abwL };
  if (groesse < 1e-6) return null;
  // Kreis (zentriert rechnen, sonst wird es bei kleinen Radien weit von der Achse ungenau)
  // Ein Kreis braucht mindestens drei verschiedene Stellen im Profil. Durch die zwei Ringe eines Zylinders ginge sonst immer
  // ein Halbkreis: steht die Achse minimal schief, passt er sogar besser als die Linie.
  const stellen = [];
  for (const [z, r] of pts) { if (!stellen.some((s) => Math.hypot(s[0] - z, s[1] - r) < 0.04 * groesse)) stellen.push([z, r]); if (stellen.length > 2) break; }
  if (stellen.length < 3) return null;
  const k = kreisAusgleich(pts.map(([z, r]) => [z - zm, r - rm]));
  if (!k || !Number.isFinite(k.r) || k.r > 20 * groesse) return null;
  const abwK = Math.max(...pts.map(([z, r]) => Math.abs(Math.hypot(z - zm - k.x, r - rm - k.y) - k.r)));
  if (abwK > Math.max(tol, 1e-3 * k.r)) return null;
  return { ...basis, art: 'kreis', zc: zm + k.x, rc: rm + k.y, radius: k.r, abw: abwK };
}

// Normalen aller Drehflächen auf die exakten Werte setzen (beim Laden, im Worker). achsen wie aus drehachsen().
export function normalenAusDrehachsen(netze, achsen = drehachsen(netze)) {
  if (!achsen.length) return 0;
  let anzahl = 0;
  for (const n of netze) {
    if (!n.normal || !n.flaechen?.length) continue;
    n.flaechen.forEach((_f, fi) => {
      const d = drehflaeche(n, fi, achsen);
      if (!d) return;
      d.ecken.forEach((v, i) => { n.normal[3 * v] = d.normalen[i][0]; n.normal[3 * v + 1] = d.normalen[i][1]; n.normal[3 * v + 2] = d.normalen[i][2]; });
      anzahl++;
    });
  }
  return anzahl;
}

// ---- Geteilte Flächen zusammenfassen
// Viele CAD-Programme speichern einen ganzen Zylinder (auch Rundung, Fase, Kegel am Drehteil) als zwei Halbschalen oder mit
// einer Naht. In Fusion ist das eine Fläche; hier sonst zwei: Strich längs über den Durchmesser, beim Anklicken nur die
// halbe Fläche und eine Halbschale gilt als „Rundung“. Benachbarte Flächen auf derselben Zylinder- oder Drehfläche werden
// deshalb zu einer CAD-Fläche (die Dreiecke liegen danach je Fläche hintereinander, netz.flaechen neu).
// Liefert die Zahl der eingesparten Flächen.
export function geteilteFlaechenZusammenfassen(netze, achsen = drehachsen(netze)) {
  let gespart = 0;
  for (const n of netze) {
    const anzahlF = n.flaechen?.length ?? 0;
    if (anzahlF < 2) continue;
    const paare = nachbarFlaechen(n);
    if (!paare.length) continue;
    const art = new Array(anzahlF).fill(undefined);
    const beschreibung = (fi) => {
      if (art[fi] === undefined) art[fi] = flaechenForm(n, fi, achsen);
      return art[fi];
    };
    const eltern = Array.from({ length: anzahlF }, (_, i) => i);
    const wurzel = (i) => { while (eltern[i] !== i) { eltern[i] = eltern[eltern[i]]; i = eltern[i]; } return i; };
    for (const [a, b] of paare) {
      if (wurzel(a) === wurzel(b)) continue;
      if (gleicheForm(beschreibung(a), beschreibung(b))) { eltern[Math.max(wurzel(a), wurzel(b))] = Math.min(wurzel(a), wurzel(b)); gespart++; }
    }
    if (!eltern.some((x, i) => wurzel(i) !== i)) continue;
    // Dreiecke je Gruppe hintereinander legen (Reihenfolge der ersten Fläche bleibt)
    const glieder = new Map();
    for (let fi = 0; fi < anzahlF; fi++) { const w = wurzel(fi); if (!glieder.has(w)) glieder.set(w, []); glieder.get(w).push(fi); }
    const neuIndex = new Uint32Array(n.index.length);
    const neuFlaechen = [];
    const belegt = new Uint8Array(n.index.length / 3);
    let pos = 0;
    for (const liste of glieder.values()) {
      const start = pos;
      for (const fi of liste) {
        const [a, b] = n.flaechen[fi];
        for (let t = a; t <= b; t++) { neuIndex.set(n.index.subarray(3 * t, 3 * t + 3), 3 * pos); belegt[t] = 1; pos++; }
      }
      if (pos > start) neuFlaechen.push([start, pos - 1]);
    }
    for (let t = 0; t < belegt.length; t++) if (!belegt[t]) { neuIndex.set(n.index.subarray(3 * t, 3 * t + 3), 3 * pos); pos++; }
    n.index = neuIndex;
    n.flaechen = neuFlaechen;
  }
  return gespart;
}

// Paare benachbarter CAD-Flächen (gemeinsame Kante; jede Fläche hat eigene Eckpunkte, deshalb über die Lage zusammenführen)
function nachbarFlaechen(n) {
  const flaecheVon = new Int32Array(n.index.length / 3).fill(-1);
  n.flaechen.forEach(([a, b], fi) => { for (let t = a; t <= b; t++) flaecheVon[t] = fi; });
  const min = [Infinity, Infinity, Infinity]; const max = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < n.position.length; i += 3) for (let k = 0; k < 3; k++) { min[k] = Math.min(min[k], n.position[i + k]); max[k] = Math.max(max[k], n.position[i + k]); }
  const q = Math.max(laenge(sub(max, min)) * 2e-5, 5e-4);
  const ids = new Map();
  const vid = new Int32Array(n.position.length / 3);
  for (let i = 0; i < vid.length; i++) {
    const s = `${Math.round(n.position[3 * i] / q)},${Math.round(n.position[3 * i + 1] / q)},${Math.round(n.position[3 * i + 2] / q)}`;
    let id = ids.get(s);
    if (id === undefined) { id = ids.size; ids.set(s, id); }
    vid[i] = id;
  }
  const kanten = new Map();
  const paare = new Set();
  for (let t = 0; t < flaecheVon.length; t++) {
    const f = flaecheVon[t];
    if (f < 0) continue;
    for (let e = 0; e < 3; e++) {
      const a = vid[n.index[3 * t + e]]; const b = vid[n.index[3 * t + ((e + 1) % 3)]];
      if (a === b) continue;
      const s = a < b ? a * 4294967296 + b : b * 4294967296 + a;
      const g = kanten.get(s);
      if (g === undefined) kanten.set(s, f);
      else if (g !== f) paare.add(g < f ? `${g}|${f}` : `${f}|${g}`);
    }
  }
  return [...paare].map((s) => s.split('|').map(Number));
}

// Form einer Fläche zum Vergleichen: Zylinder (Achse, Radius) oder Drehfläche um eine bekannte Achse (Profil); sonst null
function flaechenForm(n, fi, achsen) {
  const a = flaecheAnalysieren(n, fi);
  if (a.art === 'Ebene') return null;
  if (a.art === 'Zylinder') return { art: 'Zylinder', achse: a.achse, punkt: a.mitte, radius: a.radius };
  if (!achsen.length) return null;
  const d = drehflaeche(n, fi, achsen);
  if (!d) return null;
  return { art: d.profil, achse: d.achse, punkt: d.punkt, zc: d.zc, rc: d.rc, dz: d.dz, dr: d.dr, radius: d.radius };
}

function gleicheForm(a, b) {
  if (!a || !b) return false;
  const parallel = Math.abs(dot(a.achse, b.achse)) > 0.9995;
  if (!parallel) return false;
  const groesse = Math.max(a.radius ?? 0, b.radius ?? 0, a.rc ?? 0, b.rc ?? 0, 1);
  const tol = Math.max(3e-3, 1e-3 * groesse);
  if (a.art === 'Zylinder' && b.art === 'Zylinder') return Math.abs(a.radius - b.radius) <= tol && achsAbstand(b.punkt, a.punkt, a.achse) <= tol;
  // Drehflächen: gleiche Achse, im Profil (z entlang der Achse, r Abstand) dieselbe Linie bzw. derselbe Kreis
  if (a.art !== b.art || achsAbstand(b.punkt, a.punkt, a.achse) > tol) return false;
  const zVersatz = dot(sub(b.punkt, a.punkt), a.achse);
  const bzc = b.zc * Math.sign(dot(a.achse, b.achse)) + zVersatz;
  if (a.art === 'kreis') return Math.abs(a.radius - b.radius) <= tol && Math.abs(a.zc - bzc) <= tol && Math.abs(a.rc - b.rc) <= tol;
  // Linie: Richtungen parallel und der Punkt von b liegt auf der Linie von a
  const s = Math.sign(dot(a.achse, b.achse));
  const bdz = b.dz * s;
  if (Math.abs(a.dz * b.dr - a.dr * bdz) > 1e-3) return false;
  return Math.abs(-(bzc - a.zc) * a.dr + (b.rc - a.rc) * a.dz) <= tol;
}
