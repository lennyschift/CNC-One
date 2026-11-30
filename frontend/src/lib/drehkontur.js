// Drehkontur eines Drehteils, bezogen auf die Drehachse, ohne Three.js:
// - Schnitt: das Modell entlang einer Ebene durch die Achse aufgeschnitten (oben die eine, unten die andere Hälfte), wie
//   ein Halbschnitt in der Zeichnung. Koordinaten { z: entlang der Achse, x: Abstand zur Achse, unten negativ }.
// - Hülle: der größte Radius je Stelle der Achse über alle Winkel (das, was die Drehmaschine „sieht“).
// - Hinterschnitt: Schnittkanten, die ein Werkzeug von außen radial nicht erreicht. Eine nach außen gewandte Fläche ist
//   verdeckt, wenn weiter außen noch Material kommt; eine zur Achse gewandte Fläche (Dach eines Einstichs), wenn darunter
//   noch Material kommt. Bohrungen (zur Achse hin frei) zählen nicht.
import { quer, drehflaeche } from './messen.js';

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const punkt = (pos, i) => [pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]];

// CAD-Fläche je Dreieck (Index in netz.flaechen oder -1), einmal je Netz
const flaechenCache = new WeakMap();
function dreieckFlaechen(n) {
  if (!n.flaechen?.length) return null;
  let f = flaechenCache.get(n);
  if (f) return f;
  f = new Int32Array(n.index.length / 3).fill(-1);
  n.flaechen.forEach(([a, b], i) => { for (let t = a; t <= b && t < f.length; t++) f[t] = i; });
  flaechenCache.set(n, f);
  return f;
}

export function drehkontur(netze, achse, nullpunkt, { winkel = 0, schritte = 500, nurSchnitt = false, profil = false } = {}) {
  const l = Math.hypot(...achse) || 1;
  const a = achse.map((x) => x / l);
  const [u, v] = quer(a);
  const w = (winkel * Math.PI) / 180;
  const richtung = [0, 1, 2].map((k) => Math.cos(w) * u[k] + Math.sin(w) * v[k]); // „oben“ in der Schnittebene
  const normale = [0, 1, 2].map((k) => -Math.sin(w) * u[k] + Math.cos(w) * v[k]); // Normale der Schnittebene
  const zx = (q) => { const d = sub(q, nullpunkt); return [dot(d, a), dot(d, richtung)]; };

  // Ausdehnung entlang der Achse und größter Radius
  let zMin = Infinity; let zMax = -Infinity; let rMax = 0;
  for (const n of netze) {
    for (let i = 0; i < n.position.length / 3; i++) {
      const d = sub(punkt(n.position, i), nullpunkt);
      const z = dot(d, a);
      const r = Math.sqrt(Math.max(0, dot(d, d) - z * z));
      if (z < zMin) zMin = z; if (z > zMax) zMax = z; if (r > rMax) rMax = r;
    }
  }
  if (!Number.isFinite(zMin)) return { schnitt: [], huelle: [], zMin: 0, zMax: 0, rMax: 0 };
  const eps = Math.max(zMax - zMin, rMax) * 1e-6;

  // Schnitt: Dreiecke mit der Ebene schneiden
  const schnitt = [];
  // Hülle: größter Radius je Abschnitt
  const breite = (zMax - zMin) / schritte || 1;
  const huelleR = new Float64Array(schritte + 1).fill(-1);
  const merke = (z, r) => { const b = Math.round((z - zMin) / breite); if (b >= 0 && b <= schritte && r > huelleR[b]) huelleR[b] = r; };

  netze.forEach((n, ni) => {
    const fl = dreieckFlaechen(n);
    for (let t = 0; t < n.index.length; t += 3) {
      const ids = [n.index[t], n.index[t + 1], n.index[t + 2]];
      const q = ids.map((i) => punkt(n.position, i));
      const dq = q.map((x) => sub(x, nullpunkt));
      const zs = dq.map((d) => dot(d, a));
      const rs = dq.map((d, k) => Math.sqrt(Math.max(0, dot(d, d) - zs[k] * zs[k])));
      // Hülle: Ecken und die Schnitte mit den Ebenen z = konstant (Radius ist entlang einer Strecke am Ende am größten)
      if (!nurSchnitt) for (let k = 0; k < 3; k++) merke(zs[k], rs[k]);
      const z0 = Math.min(...zs); const z1 = Math.max(...zs);
      for (let b = Math.ceil((z0 - zMin) / breite); !nurSchnitt && b * breite + zMin <= z1 && b <= schritte; b++) {
        const zc = zMin + b * breite;
        for (let k = 0; k < 3; k++) {
          const k2 = (k + 1) % 3;
          if ((zs[k] - zc) * (zs[k2] - zc) > 0 || zs[k] === zs[k2]) continue;
          const s = (zc - zs[k]) / (zs[k2] - zs[k]);
          const d = dq[k].map((x, c) => x + s * (dq[k2][c] - x));
          const r = Math.sqrt(Math.max(0, dot(d, d) - zc * zc));
          if (r > huelleR[b]) huelleR[b] = r;
        }
      }
      // Schnitt mit der Ebene durch die Achse
      const sd = dq.map((d) => dot(d, normale));
      if (sd.every((x) => Math.abs(x) <= eps)) continue;
      const pkt = [];
      for (let k = 0; k < 3; k++) {
        const k2 = (k + 1) % 3;
        const a0 = sd[k] >= 0; const a1 = sd[k2] >= 0;
        if (a0 === a1) continue;
        const s = sd[k] / (sd[k] - sd[k2]);
        const p3 = q[k].map((x, c) => x + s * (q[k2][c] - x));
        if (!profil) { pkt.push(zx(p3)); continue; }
        // profil: z und Abstand zur Achse aus den beiden Netzpunkten mitteln statt den Punkt auf der Sehne zu nehmen. Die
        // Netzpunkte liegen exakt auf der Drehfläche, die Sehne dazwischen innen: so stimmen Durchmesser auch zwischen
        // den Netzlinien.
        // Weicht das stark ab (z. B. eine Fräsfläche über einen großen Winkel), gilt der Punkt auf der Sehne.
        const [zp, xs] = zx(p3);
        const rl = rs[k] + s * (rs[k2] - rs[k]);
        if (rl - Math.abs(xs) > 0.02 * rl) { pkt.push([zp, xs]); continue; }
        pkt.push([zs[k] + s * (zs[k2] - zs[k]), xs >= 0 ? rl : -rl]);
      }
      if (pkt.length !== 2) continue;
      const [p0, p1] = pkt;
      if (Math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < eps) continue;
      let nr = [0, 0, 0];
      if (n.normal) for (const i of ids) nr = nr.map((x, c) => x + n.normal[3 * i + c]);
      const fi = fl ? fl[t / 3] : -1;
      schnitt.push({ z0: p0[0], x0: p0[1], z1: p1[0], x1: p1[1], nRadial: dot(nr, richtung), verdeckt: false, flaeche: fi >= 0 ? `${ni}:${fi}` : null });
    }
  });

  // Hinterschnitte: je Kante einen Strahl von ihrer Mitte radial nach außen bzw. zur Achse
  const nachZ = [...schnitt].sort((p, q) => Math.min(p.z0, p.z1) - Math.min(q.z0, q.z1));
  for (const k of nurSchnitt ? [] : schnitt) {
    if (Math.abs(k.z1 - k.z0) < eps * 10) continue; // Planflächen erreicht das Werkzeug stirnseitig
    const zm = (k.z0 + k.z1) / 2;
    const xm = (k.x0 + k.x1) / 2;
    const seite = xm >= 0 ? 1 : -1;
    const nachAussen = k.nRadial * seite >= 0;
    let gefunden = false;
    for (const o of nachZ) {
      const za = Math.min(o.z0, o.z1);
      if (za > zm) break;
      if (o === k || Math.max(o.z0, o.z1) <= zm || o.z0 === o.z1) continue;
      const x = o.x0 + ((zm - o.z0) / (o.z1 - o.z0)) * (o.x1 - o.x0);
      if (x * seite < 0) continue;
      const abst = (x - xm) * seite;
      if (nachAussen ? abst > eps * 100 : abst < -eps * 100) { gefunden = true; break; }
    }
    k.verdeckt = gefunden;
  }

  const huelle = [];
  for (let b = 0; b <= schritte; b++) if (huelleR[b] >= 0) huelle.push([zMin + b * breite, huelleR[b]]);
  if (nurSchnitt) return { schnitt, zMin, zMax, rMax };
  return { schnitt, huelle, flaechen: zuegeSchliessen(schnitt, Math.max(zMax - zMin, rMax) * 1e-5), zMin, zMax, rMax };
}

// Schnittkanten zu geschlossenen Umrissen verketten (für die Schraffur der Schnittfläche). Nicht geschlossene Züge
// (Lücken im Netz) bleiben weg; die Kanten selbst werden trotzdem gezeichnet.
export function zuegeSchliessen(schnitt, toleranz) {
  const schl = (z, x) => `${Math.round(z / toleranz)},${Math.round(x / toleranz)}`;
  const nachbarn = new Map();
  const dazu = (k, ziel, s) => { if (!nachbarn.has(k)) nachbarn.set(k, []); nachbarn.get(k).push({ ziel, s }); };
  schnitt.forEach((s, i) => {
    const a = schl(s.z0, s.x0); const b = schl(s.z1, s.x1);
    if (a === b) return;
    dazu(a, b, i); dazu(b, a, i);
  });
  const benutzt = new Uint8Array(schnitt.length);
  const umrisse = [];
  for (let i = 0; i < schnitt.length; i++) {
    if (benutzt[i]) continue;
    const s0 = schnitt[i];
    const start = schl(s0.z0, s0.x0);
    let jetzt = schl(s0.z1, s0.x1);
    if (start === jetzt) continue;
    benutzt[i] = 1;
    const zug = [[s0.z0, s0.x0], [s0.z1, s0.x1]];
    let geschlossen = false;
    for (let n = 0; n < schnitt.length; n++) {
      if (jetzt === start) { geschlossen = true; break; }
      const weiter = (nachbarn.get(jetzt) ?? []).find((x) => !benutzt[x.s]);
      if (!weiter) break;
      benutzt[weiter.s] = 1;
      const s = schnitt[weiter.s];
      zug.push(schl(s.z0, s.x0) === jetzt ? [s.z1, s.x1] : [s.z0, s.x0]);
      jetzt = weiter.ziel;
    }
    if (geschlossen && zug.length > 3) umrisse.push(zug);
  }
  return umrisse;
}

// ---- Drehkontur wie im CAM (Drehprofil): der Umriss, den das Teil beim Drehen um die Achse überstreicht, in der Ebene
// (z entlang der Achse, r Abstand zur Achse ≥ 0).
// 1. Schnitte unter vielen Winkeln werden in einem feinen Raster vereinigt: so ist bekannt, wo beim Drehen Material ist
//    (abgeflachte Stellen und Querbohrungen fallen heraus).
// 2. Die Kontur selbst sind die echten Schnittkanten des Modells, die auf dem Rand dieser Fläche liegen: bevorzugt alle aus
//    einem Winkel, Lücken (z. B. an einer Fräsfläche) aus anderen Winkeln. Radien und Schrägen bleiben so exakt.
// 3. Eckpunkte nur dort, wo eine CAD-Fläche in die nächste übergeht (Anfang und Ende eines Radius, einer Fase …).
// Liefert { zuege: [{ punkte: [[z, r], …], verdeckt: [bool je Strecke] }], ecken: [[z, r]], elemente, zMin, zMax, rMax, zelle }.
// elemente: je Abschnitt der Kontur { art: 'Linie', punkte, von, bis } oder { art: 'Bogen', punkte, radius, mitte }.
// verdeckt: Strecke, an die ein Werkzeug radial von außen nicht herankommt (Hinterschnitt).
export function drehprofil(netze, achse, nullpunkt, { winkelSchritte = 36, aufloesung = 1400 } = {}) {
  const leer = { zuege: [], ecken: [], elemente: [], zMin: 0, zMax: 0, rMax: 0, zelle: 1 };
  // Winkel leicht versetzt: eine Ebene genau durch Eckpunkte des Netzes liefert doppelte oder fehlende Schnittpunkte
  const winkelBei = (w) => (180 * w) / winkelSchritte + 0.3719;
  const schnitte = [];
  for (let w = 0; w < winkelSchritte; w++) schnitte.push(drehkontur(netze, achse, nullpunkt, { winkel: winkelBei(w), nurSchnitt: true, profil: true }));
  const { zMin, zMax, rMax } = schnitte[0];
  if (!(zMax > zMin) || !(rMax > 0)) return leer;
  const groesse = Math.max(zMax - zMin, rMax);
  const h = groesse / aufloesung;
  const W = Math.ceil((zMax - zMin) / h) + 2;
  const H = Math.ceil(rMax / h) + 2;
  const z0 = zMin - h;

  // 1. Raster: Spalte * H + Zeile; Zeile j deckt r von j·h bis (j+1)·h
  const belegt = new Uint8Array(W * H);
  for (const k of schnitte) {
    const spalten = Array.from({ length: W }, () => []);
    for (const s of k.schnitt) {
      if (s.z0 === s.z1) continue;
      const lo = Math.min(s.z0, s.z1); const hi = Math.max(s.z0, s.z1);
      for (let c = Math.max(0, Math.ceil((lo - z0) / h - 0.5)); c < W; c++) {
        const zc = z0 + (c + 0.5) * h;
        if (zc >= hi) break;
        if (zc < lo) continue;
        spalten[c].push(s.x0 + ((zc - s.z0) / (s.z1 - s.z0)) * (s.x1 - s.x0));
      }
    }
    for (let c = 0; c < W; c++) {
      const xs = spalten[c].sort((a, b) => a - b);
      if (xs.length % 2) continue; // Netz hier nicht sauber geschnitten: diese Spalte füllen die anderen Winkel
      for (let i = 0; i + 1 < xs.length; i += 2) {
        const a = xs[i]; const b = xs[i + 1];
        const von = a < 0 && b > 0 ? 0 : Math.min(Math.abs(a), Math.abs(b));
        const bis = Math.max(Math.abs(a), Math.abs(b));
        for (let j = Math.max(0, Math.ceil(von / h - 0.5)); j < H && (j + 0.5) * h <= bis; j++) belegt[c * H + j] = 1;
      }
    }
  }
  const voll = (c, j) => c >= 0 && c < W && j >= 0 && j < H && belegt[c * H + j] === 1;
  const innen = (z, r) => r >= 0 && voll(Math.floor((z - z0) / h), Math.floor(r / h));

  // 2. Halbebenen: oben (x ≥ 0) unter dem Winkel w, unten unter w + 180°; Strecken als { a: [z, r], b: [z, r], fl }
  const halb = [];
  for (const k of schnitte) {
    const o = []; const u = [];
    for (const s of k.schnitt) {
      const teil = (za, xa, zb, xb, ziel, vz) => ziel.push({ a: [za, Math.abs(xa * vz)], b: [zb, Math.abs(xb * vz)], fl: s.flaeche });
      if (s.x0 >= 0 && s.x1 >= 0) teil(s.z0, s.x0, s.z1, s.x1, o, 1);
      else if (s.x0 <= 0 && s.x1 <= 0) teil(s.z0, s.x0, s.z1, s.x1, u, -1);
      else {
        const t = s.x0 / (s.x0 - s.x1); const zc = s.z0 + t * (s.z1 - s.z0);
        if (s.x0 > 0) { teil(s.z0, s.x0, zc, 0, o, 1); teil(zc, 0, s.z1, s.x1, u, -1); } else { teil(s.z0, s.x0, zc, 0, u, -1); teil(zc, 0, s.z1, s.x1, o, 1); }
      }
    }
    halb.push(o, u);
  }
  const laenge = (s) => Math.hypot(s.b[0] - s.a[0], s.b[1] - s.a[1]);
  const bei = (s, t) => [s.a[0] + t * (s.b[0] - s.a[0]), s.a[1] + t * (s.b[1] - s.a[1])];
  // Liegt die Strecke auf dem Rand? Quer dazu ist auf der einen Seite Material, auf der anderen nicht.
  const versatz = 1.6 * h;
  const amRand = (s) => {
    const l = laenge(s);
    if (l < 1e-9 * groesse) return false;
    const nz = -(s.b[1] - s.a[1]) / l; const nr = (s.b[0] - s.a[0]) / l;
    const ts = l > 6 * h ? [0.25, 0.5, 0.75] : [0.5];
    let ja = 0;
    for (const t of ts) {
      const [z, r] = bei(s, t);
      if (innen(z + versatz * nz, r + versatz * nr) !== innen(z - versatz * nz, r - versatz * nr)) ja++;
    }
    return ja * 2 > ts.length;
  };
  // Halbebene mit dem meisten Rand zuerst; weitere nur dort, wo noch nichts liegt
  const reihen = halb.map((l) => l.filter(amRand)).map((l) => ({ l, summe: l.reduce((x, s) => x + laenge(s), 0) })).sort((p, q) => q.summe - p.summe);
  const gedeckt = new Uint8Array(W * H);
  const istGedeckt = ([z, r]) => { const c = Math.floor((z - z0) / h); const j = Math.floor(r / h); return c >= 0 && c < W && j >= 0 && j < H && gedeckt[c * H + j] === 1; };
  const decken = (s) => {
    const n = Math.max(1, Math.ceil(laenge(s) / (0.5 * h)));
    for (let i = 0; i <= n; i++) {
      const [z, r] = bei(s, i / n);
      const c = Math.floor((z - z0) / h); const j = Math.floor(r / h);
      for (let dc = -2; dc <= 2; dc++) for (let dj = -2; dj <= 2; dj++) { const cc = c + dc; const jj = j + dj; if (cc >= 0 && cc < W && jj >= 0 && jj < H) gedeckt[cc * H + jj] = 1; }
    }
  };
  const gewaehlt = [];
  for (const { l } of reihen) {
    const neu = [];
    for (const s of l) {
      const lg = laenge(s);
      if (lg < 2 * h) { if (!istGedeckt(bei(s, 0.5))) neu.push(s); continue; }
      // lange Strecke: nur die freien Stücke nehmen
      const n = Math.ceil(lg / (0.5 * h));
      let start = -1;
      for (let i = 0; i <= n + 1; i++) {
        const frei = i <= n && !istGedeckt(bei(s, i / n));
        if (frei && start < 0) start = i;
        if (!frei && start >= 0) {
          const t0 = start / n; const t1 = (i - 1) / n;
          if (t1 > t0) neu.push({ a: t0 === 0 ? s.a : bei(s, t0), b: t1 === 1 ? s.b : bei(s, t1), fl: s.fl });
          start = -1;
        }
      }
    }
    neu.forEach(decken);
    gewaehlt.push(...neu);
  }

  // Endpunkte zusammenführen (gleicher Punkt aus zwei Dreiecken), doppelte Kanten weg
  const tol = groesse * 1e-6;
  const knotenPunkte = []; const fach = new Map();
  const knoten = ([z, r]) => {
    const cz = Math.round(z / tol); const cr = Math.round(r / tol);
    for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) {
      for (const id of fach.get(`${cz + i},${cr + j}`) ?? []) if (Math.abs(knotenPunkte[id][0] - z) <= tol && Math.abs(knotenPunkte[id][1] - r) <= tol) return id;
    }
    const id = knotenPunkte.length;
    knotenPunkte.push([z, r]);
    const key = `${cz},${cr}`;
    if (!fach.has(key)) fach.set(key, []);
    fach.get(key).push(id);
    return id;
  };
  const kanten = []; const gesehen = new Set();
  for (const s of gewaehlt) {
    const a = knoten(s.a); const b = knoten(s.b);
    const key = a < b ? `${a},${b}` : `${b},${a}`;
    if (a === b || gesehen.has(key)) continue;
    gesehen.add(key);
    kanten.push({ a, b, fl: s.fl });
  }
  const nb = new Map();
  const verbinden = (k, i) => { for (const p of [k.a, k.b]) { if (!nb.has(p)) nb.set(p, []); nb.get(p).push(i); } };
  kanten.forEach(verbinden);
  // Lücken schließen: offene Enden (nicht auf der Achse) mit dem nächsten offenen Ende in der Nähe verbinden
  const offen = [...nb].filter(([p, l]) => l.length === 1 && knotenPunkte[p][1] > 0.5 * h).map(([p]) => p);
  const paare = [];
  for (let i = 0; i < offen.length; i++) for (let j = i + 1; j < offen.length; j++) {
    const p = knotenPunkte[offen[i]]; const q = knotenPunkte[offen[j]];
    const d = Math.hypot(p[0] - q[0], p[1] - q[1]);
    if (d < 6 * h) paare.push([d, offen[i], offen[j]]);
  }
  paare.sort((p, q) => p[0] - q[0]);
  const vergeben = new Set();
  for (const [, a, b] of paare) {
    if (vergeben.has(a) || vergeben.has(b)) continue;
    vergeben.add(a); vergeben.add(b);
    const k = { a, b, fl: null };
    kanten.push(k);
    verbinden(k, kanten.length - 1);
  }

  // Züge ablaufen: erst offene (Enden an der Achse), dann geschlossene
  const benutzt = new Uint8Array(kanten.length);
  const laufen = (start) => {
    const ids = [start]; const fls = [];
    let jetzt = start;
    for (;;) {
      const k = (nb.get(jetzt) ?? []).find((i) => !benutzt[i]);
      if (k === undefined) break;
      benutzt[k] = 1;
      const e = kanten[k];
      jetzt = e.a === jetzt ? e.b : e.a;
      ids.push(jetzt); fls.push(e.fl);
      if (jetzt === start) break;
    }
    return { punkte: ids.map((i) => knotenPunkte[i]), fls };
  };
  const roh = [];
  for (const [p, l] of nb) if (l.length % 2 === 1 && l.some((i) => !benutzt[i])) roh.push(laufen(p));
  for (const [p, l] of nb) if (l.some((i) => !benutzt[i])) roh.push(laufen(p));
  const zugLaenge = (pk) => { let x = 0; for (let i = 1; i < pk.length; i++) x += Math.hypot(pk[i][0] - pk[i - 1][0], pk[i][1] - pk[i - 1][1]); return x; };
  const aufAchse = (q) => q[1] <= 0.5 * h;

  // Die Kontur ist immer geschlossen: offene Züge aneinanderhängen und zuletzt schließen; zwei Enden auf der Achse werden
  // entlang der Achse (X0) verbunden. Kurze offene Splitter, die nirgends an der Achse enden, sind Fehltreffer (z. B. eine
  // Planfläche an einer Fräsung) und fallen weg.
  const geschlossen = roh.filter((z) => z.punkte.length > 3 && z.punkte[0] === z.punkte[z.punkte.length - 1]);
  let offenZ = roh.filter((z) => !geschlossen.includes(z) && z.punkte.length >= 2)
    .filter((z) => aufAchse(z.punkte[0]) || aufAchse(z.punkte[z.punkte.length - 1]) || zugLaenge(z.punkte) >= 15 * h);
  const verbindung = (p, q) => (aufAchse(p) && aufAchse(q) ? 'achse' : null);
  while (offenZ.length) {
    const z = offenZ.shift();
    for (;;) {
      const ende = z.punkte[z.punkte.length - 1];
      const abst = (q) => Math.hypot(q[0] - ende[0], q[1] - ende[1]);
      let best = null;
      offenZ.forEach((o, i) => {
        for (const umgedreht of [false, true]) {
          const q = umgedreht ? o.punkte[o.punkte.length - 1] : o.punkte[0];
          if (!best || abst(q) < best.d) best = { i, umgedreht, d: abst(q) };
        }
      });
      const zumAnfang = abst(z.punkte[0]);
      if (!best || zumAnfang <= best.d) {
        // schließen
        if (zumAnfang > 1e-9) z.fls.push(verbindung(ende, z.punkte[0]));
        else z.punkte.pop();
        z.punkte.push(z.punkte[0]);
        break;
      }
      const [o] = offenZ.splice(best.i, 1);
      const pk = best.umgedreht ? [...o.punkte].reverse() : o.punkte;
      const fl = best.umgedreht ? [...o.fls].reverse() : o.fls;
      if (best.d > 1e-9) { z.fls.push(verbindung(ende, pk[0])); z.punkte.push(...pk); } else z.punkte.push(...pk.slice(1));
      z.fls.push(...fl);
    }
    geschlossen.push(z);
  }
  roh.length = 0;
  roh.push(...geschlossen);

  // 3. Exakte Kontur wie im CAM: Jede Drehfläche des Modells ist ein Element (Linie oder Kreis), genau aus dem Profil ihrer
  //    Netzpunkte. Der Zug aus den Schnitten bestimmt nur, welche Elemente in welcher Reihenfolge außen liegen; die Ecken
  //    sind die Schnittpunkte benachbarter Elemente. Nur wo keine Drehfläche liegt (Hülle einer Fräsung), bleibt der Zug
  //    selbst stehen (angenähert, so gekennzeichnet).
  const mitFlaechen = netze.some((n) => n.flaechen?.length);
  const ergebnis = { zuege: [], ecken: [], elemente: [], zMin, zMax, rMax, zelle: h, voll: innen, pruefung: { genau: 0, angenaehert: 0, randGeprueft: 0, randOk: 0, abweichung: 0 } };
  const liste = []; // Elemente { art: 'linie'|'kreis', zc, rc, dz, dr, radius, abw }
  const elementVon = new Map(); // Flächenschlüssel -> Element-Nr. oder -1
  const tolE = Math.max(2e-3, 2e-5 * groesse);
  const gleich = (p, q) => {
    if (p.art !== q.art) return false;
    if (p.art === 'kreis') return Math.hypot(p.zc - q.zc, p.rc - q.rc) < tolE && Math.abs(p.radius - q.radius) < tolE;
    return Math.abs(p.dz * q.dr - p.dr * q.dz) < 1e-4 && Math.abs(-(q.zc - p.zc) * p.dr + (q.rc - p.rc) * p.dz) < tolE;
  };
  const elementId = (fl) => {
    if (fl === 'achse') return 'achse';
    if (!fl || !mitFlaechen) return null;
    if (!elementVon.has(fl)) {
      const [ni, fi] = fl.split(':').map(Number);
      let d = null;
      try { d = drehflaeche(netze[ni], fi, [{ achse, punkt: nullpunkt }]); } catch { d = null; }
      let id = -1;
      if (d) {
        const e = d.profil === 'kreis' ? { art: 'kreis', zc: d.zc, rc: d.rc, radius: d.radius, abw: d.abw ?? 0 } : { art: 'linie', zc: d.zc, rc: d.rc, dz: d.dz, dr: d.dr, abw: d.abw ?? 0 };
        id = liste.findIndex((q) => gleich(e, q));
        if (id < 0) { id = liste.length; liste.push(e); }
      }
      elementVon.set(fl, id);
    }
    const id = elementVon.get(fl);
    return id >= 0 ? id : null;
  };
  const ACHSLINIE = { art: 'linie', zc: 0, rc: 0, dz: 1, dr: 0, abw: 0 };
  const prim = (id) => (id === 'achse' ? ACHSLINIE : id === null ? null : liste[id]);
  const abstandZu = (e, [z, r]) => (e.art === 'kreis' ? Math.abs(Math.hypot(z - e.zc, r - e.rc) - e.radius) : Math.abs(-(z - e.zc) * e.dr + (r - e.rc) * e.dz));
  const naheAn = 3 * h; // Schnittpunkte des Netzes liegen so nah an ihrem Element
  const lg = (pk) => zugLaenge(pk);

  for (const { punkte: roh0, fls: fls0 } of roh) {
    if (roh0.length < 4 || zugLaenge(roh0) < 3 * h) continue;
    // Segmente mit Element; Haken (hin und sofort zurück) vorher entfernen
    let seg = [];
    for (let i = 0; i + 1 < roh0.length; i++) seg.push({ a: roh0[i], b: roh0[i + 1], id: elementId(fls0[i]) });
    for (let runde = 0; runde < 20 && seg.length > 3; runde++) {
      let weg = -1;
      for (let i = 0; i < seg.length; i++) {
        const s1 = seg[i]; const s2 = seg[(i + 1) % seg.length];
        const u = [s1.b[0] - s1.a[0], s1.b[1] - s1.a[1]]; const v = [s2.b[0] - s2.a[0], s2.b[1] - s2.a[1]];
        const lu = Math.hypot(...u); const lv = Math.hypot(...v);
        if (!lu || !lv) { weg = i; break; }
        if ((u[0] * v[0] + u[1] * v[1]) / (lu * lv) < -0.985) { weg = i; break; }
      }
      if (weg < 0) break;
      const s1 = seg[weg]; const j = (weg + 1) % seg.length; const s2 = seg[j];
      const neuS = { a: s1.a, b: s2.b, id: s1.id === s2.id ? s1.id : null };
      if (j === 0) { seg.splice(weg, 1); seg[0] = neuS; } else seg.splice(weg, 2, neuS);
      seg = seg.filter((x) => x.a !== x.b);
    }
    if (seg.length < 2) continue;

    // Läufe: aufeinanderfolgende Segmente desselben Elements (zyklisch)
    const bilden = (sg) => {
      let k = sg.findIndex((x, i) => x.id !== sg[(i - 1 + sg.length) % sg.length].id);
      if (k < 0) k = 0;
      const r = sg.slice(k).concat(sg.slice(0, k));
      const laeufe = [];
      for (const x of r) {
        const v = laeufe[laeufe.length - 1];
        if (v && v.id === x.id) v.punkte.push(x.b); else laeufe.push({ id: x.id, punkte: [x.a, x.b] });
      }
      if (laeufe.length > 1 && laeufe[0].id === laeufe[laeufe.length - 1].id) { const l = laeufe.pop(); laeufe[0].punkte = [...l.punkte, ...laeufe[0].punkte.slice(1)]; }
      return laeufe;
    };
    const flach = (laeufe) => laeufe.flatMap((x) => x.punkte.slice(1).map((q, i) => ({ a: x.punkte[i], b: q, id: x.id })));
    let laeufe = bilden(seg);
    // Splitter und Umwege zuordnen: Ein Lauf, dessen Punkte alle auf dem Element davor oder danach liegen (der Schnitt traf
    // kurz eine Nachbarfläche), gehört zu diesem; ein Stück ohne Element zwischen zwei Läufen desselben Elements auch.
    for (let runde = 0; runde < 8 && laeufe.length > 1; runde++) {
      let geaendert = false;
      const n = laeufe.length;
      for (let i = 0; i < n; i++) {
        const x = laeufe[i]; const vor = laeufe[(i - 1 + n) % n]; const nach = laeufe[(i + 1) % n];
        if (x.id === 'achse') continue;
        const pv = vor.id !== x.id ? prim(vor.id) : null; const pn = nach.id !== x.id ? prim(nach.id) : null;
        const kurz = lg(x.punkte) < 6 * h;
        let ziel;
        if (vor.id !== null && vor.id === nach.id && vor.id !== x.id && (x.id === null || kurz)) ziel = vor.id;
        else if ((x.id === null || kurz) && pv && x.punkte.every((q) => abstandZu(pv, q) <= naheAn)) ziel = vor.id;
        else if ((x.id === null || kurz) && pn && x.punkte.every((q) => abstandZu(pn, q) <= naheAn)) ziel = nach.id;
        if (ziel !== undefined && ziel !== x.id) { x.id = ziel; geaendert = true; }
      }
      if (!geaendert) break;
      laeufe = bilden(flach(laeufe));
    }

    // Ecken: Schnittpunkt der beiden Elemente nahe der Stelle, an der der Zug wechselt
    const n = laeufe.length;
    const ecken = laeufe.map((x, i) => {
      const J = x.punkte[x.punkte.length - 1];
      const P = prim(x.id); const Q = prim(laeufe[(i + 1) % n].id);
      if (n === 1) return J;
      return eckpunkt(P, Q, J, 8 * h);
    });
    const punkte = [];
    const verdeckt = [];
    const genauListe = [];
    laeufe.forEach((x, i) => {
      const von = ecken[(i - 1 + n) % n]; const bis = ecken[i];
      const e = prim(x.id);
      let geo;
      if (n === 1) geo = x.punkte;
      else if (!e) geo = [von, ...x.punkte.slice(1, -1), bis];
      else if (e.art === 'kreis') geo = bogenPunkte(e, von, bis, x.punkte[Math.floor(x.punkte.length / 2)]);
      else geo = [von, bis];
      // Selbstprüfung: liegt das Element auf dem Rand des Drehumrisses (innen Material, außen keins)?
      if (e && x.id !== 'achse') {
        ergebnis.pruefung.abweichung = Math.max(ergebnis.pruefung.abweichung, e.abw);
        for (let k = 1; k < geo.length; k++) {
          const s = { a: geo[k - 1], b: geo[k] };
          if (laenge(s) < 2 * h) continue;
          ergebnis.pruefung.randGeprueft++;
          if (amRand(s)) ergebnis.pruefung.randOk++;
        }
      }
      if (x.id !== 'achse') {
        let el;
        if (e?.art === 'kreis') el = { art: 'Bogen', punkte: geo, radius: e.radius, mitte: [e.zc, e.rc] };
        else if (e) el = { art: 'Linie', punkte: geo };
        else el = { ...abschnittArt(geo, null, groesse), punkte: geo };
        el.von = geo[0]; el.bis = geo[geo.length - 1]; el.genau = !!e;
        ergebnis.elemente.push(el);
        if (e) ergebnis.pruefung.genau++; else ergebnis.pruefung.angenaehert++;
      }
      for (let k = punkte.length ? 1 : 0; k < geo.length; k++) punkte.push(geo[k]);
      for (let k = 1; k < geo.length; k++) genauListe.push(!!e);
      ergebnis.ecken.push(bis);
    });
    // Hinterschnitt je Strecke: Material ober- und unterhalb der Mitte prüfen
    for (let i = 1; i < punkte.length; i++) {
      const [za, ra] = punkte[i - 1]; const [zb, rb] = punkte[i];
      const l = Math.hypot(zb - za, rb - ra);
      if (Math.abs(zb - za) < 0.05 * l) { verdeckt.push(false); continue; } // Planfläche: stirnseitig erreichbar
      const zm = (za + zb) / 2; const rm = (ra + rb) / 2;
      const c = Math.floor((zm - z0) / h);
      const jo = Math.floor((rm + versatz) / h); const ju = Math.floor((rm - versatz) / h);
      const oben = voll(c, jo); const unten = voll(c, ju);
      let v = false;
      if (unten && !oben) { for (let j = jo; j < H; j++) if (voll(c, j)) { v = true; break; } } else if (oben && !unten) { for (let j = ju; j >= 0; j--) if (voll(c, j)) { v = true; break; } }
      verdeckt.push(v);
    }
    ergebnis.zuege.push({ punkte, verdeckt, genau: genauListe });
  }
  return ergebnis;
}

// ---- Elemente der Kontur in der Ebene (z, r): Linie { zc, rc, dz, dr } (Punkt und Richtung), Kreis { zc, rc, radius }
function schnittpunkte(P, Q) {
  if (P.art === 'linie' && Q.art === 'linie') {
    const det = P.dz * -Q.dr - P.dr * -Q.dz;
    if (Math.abs(det) < 1e-9) return [];
    const bz = Q.zc - P.zc; const br = Q.rc - P.rc;
    const t = (bz * -Q.dr - br * -Q.dz) / det;
    return [[P.zc + t * P.dz, P.rc + t * P.dr]];
  }
  if (P.art === 'kreis' && Q.art === 'linie') return schnittpunkte(Q, P);
  if (P.art === 'linie') {
    // |L(t) − M|² = R²
    const fz = P.zc - Q.zc; const fr = P.rc - Q.rc;
    const b = fz * P.dz + fr * P.dr; const c = fz * fz + fr * fr - Q.radius * Q.radius;
    const disk = b * b - c;
    // fast tangential (Rundung läuft in die Linie): der Berührpunkt; die Wurzel würde kleinste Fehler stark vergrößern
    if (Math.abs(disk) < (0.03 * Q.radius) ** 2) return [[P.zc - b * P.dz, P.rc - b * P.dr]];
    if (disk < 0) return [];
    const w = Math.sqrt(disk);
    return [-b - w, -b + w].map((t) => [P.zc + t * P.dz, P.rc + t * P.dr]);
  }
  const dz = Q.zc - P.zc; const dr = Q.rc - P.rc; const d = Math.hypot(dz, dr);
  if (d < 1e-12) return [];
  const a = (P.radius * P.radius - Q.radius * Q.radius + d * d) / (2 * d);
  const hh = P.radius * P.radius - a * a;
  const mz = P.zc + (a * dz) / d; const mr = P.rc + (a * dr) / d;
  if (Math.abs(hh) < (0.03 * Math.min(P.radius, Q.radius)) ** 2) return [[mz, mr]]; // berühren sich
  if (hh < 0) return [];
  const w = Math.sqrt(hh);
  return [[mz + (w * -dr) / d, mr + (w * dz) / d], [mz - (w * -dr) / d, mr - (w * dz) / d]];
}

function aufElement(e, [z, r]) {
  if (e.art === 'kreis') { const l = Math.hypot(z - e.zc, r - e.rc) || 1; return [e.zc + ((z - e.zc) * e.radius) / l, e.rc + ((r - e.rc) * e.radius) / l]; }
  const t = (z - e.zc) * e.dz + (r - e.rc) * e.dr;
  return [e.zc + t * e.dz, e.rc + t * e.dr];
}

// Ecke zwischen zwei Elementen nahe der Stelle J: ihr Schnittpunkt; berühren sie sich nur (Radius tangential an Linie),
// der Berührpunkt; ohne Element der Punkt J selbst bzw. auf das eine Element gelegt.
export function eckpunkt(P, Q, J, reichweite) {
  if (P && Q) {
    let best = null;
    for (const x of schnittpunkte(P, Q)) { const d = Math.hypot(x[0] - J[0], x[1] - J[1]); if (!best || d < best.d) best = { x, d }; }
    if (best && best.d <= reichweite) return best.x;
    // knapp vorbei (Rundung tangential an Linie oder Kreis): der Berührpunkt
    if (P.art === 'kreis' && Q.art === 'linie') return aufElement(Q, [P.zc, P.rc]);
    if (P.art === 'linie' && Q.art === 'kreis') return aufElement(P, [Q.zc, Q.rc]);
    if (P.art === 'kreis' && Q.art === 'kreis') {
      const dz = Q.zc - P.zc; const dr = Q.rc - P.rc; const d = Math.hypot(dz, dr) || 1;
      const a = [P.zc + (dz / d) * P.radius, P.rc + (dr / d) * P.radius]; const b = [P.zc + (dz / d) * (d > P.radius ? P.radius : -P.radius), P.rc + (dr / d) * (d > P.radius ? P.radius : -P.radius)];
      const q = Math.hypot(a[0] - J[0], a[1] - J[1]) < Math.hypot(b[0] - J[0], b[1] - J[1]) ? a : b;
      return aufElement(Q, q);
    }
    return aufElement(Q, aufElement(P, J));
  }
  if (P) return aufElement(P, J);
  if (Q) return aufElement(Q, J);
  return J;
}

// Bogen von s nach e auf dem Kreis, in der Richtung, in der er durch den Punkt mitte (aus dem Netz) läuft; höchstens 3° je Stück
export function bogenPunkte(k, s, e, mitte) {
  const w = (q) => Math.atan2(q[1] - k.rc, q[0] - k.zc);
  const norm = (x) => { let y = x; while (y <= -Math.PI) y += 2 * Math.PI; while (y > Math.PI) y -= 2 * Math.PI; return y; };
  const a0 = w(s);
  let d = norm(w(e) - a0);
  const dm = norm(w(mitte) - a0);
  const drin = d >= 0 ? dm >= -1e-9 && dm <= d + 1e-9 : dm <= 1e-9 && dm >= d - 1e-9;
  if (!drin && Math.abs(dm) > 1e-6) d = d > 0 ? d - 2 * Math.PI : d + 2 * Math.PI;
  const n = Math.max(2, Math.ceil(Math.abs(d) / ((3 * Math.PI) / 180)));
  const pts = [s];
  for (let i = 1; i < n; i++) { const t = a0 + (d * i) / n; pts.push([k.zc + k.radius * Math.cos(t), k.rc + k.radius * Math.sin(t)]); }
  pts.push(e);
  return pts;
}

// Abschnitt der Kontur: Gerade oder Bogen (Kreis durch die Punkte, Ausgleich nach Kåsa)
function abschnittArt(punkte, fl, groesse) {
  const a = punkte[0]; const b = punkte[punkte.length - 1];
  const l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  let abw = 0;
  for (const p of punkte) abw = Math.max(abw, Math.abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1])) / l);
  if (punkte.length < 3 || abw < Math.max(1e-5 * groesse, 2e-3 * l)) return { art: 'Linie', punkte: [a, b], alle: punkte, fl };
  const k = kreisDurch(punkte);
  return k ? { art: 'Bogen', punkte, fl, radius: k.radius, mitte: k.mitte } : { art: 'Linie', punkte: [a, b], fl };
}

export function kreisDurch(punkte) {
  // Kreis x² + y² + D x + E y + F = 0 nach kleinsten Quadraten
  let sx = 0; let sy = 0; let sxx = 0; let syy = 0; let sxy = 0; let sxz = 0; let syz = 0; let sz = 0;
  const n = punkte.length;
  const [mx, my] = [punkte.reduce((s, p) => s + p[0], 0) / n, punkte.reduce((s, p) => s + p[1], 0) / n];
  for (const [px, py] of punkte) {
    const x = px - mx; const y = py - my; const z = x * x + y * y;
    sx += x; sy += y; sxx += x * x; syy += y * y; sxy += x * y; sxz += x * z; syz += y * z; sz += z;
  }
  const m = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, n]];
  const r = [-sxz, -syz, -sz];
  const det = (q) => q[0][0] * (q[1][1] * q[2][2] - q[1][2] * q[2][1]) - q[0][1] * (q[1][0] * q[2][2] - q[1][2] * q[2][0]) + q[0][2] * (q[1][0] * q[2][1] - q[1][1] * q[2][0]);
  const d = det(m);
  if (Math.abs(d) < 1e-18) return null;
  const sp = (k) => m.map((zeile, i) => zeile.map((x, j) => (j === k ? r[i] : x)));
  const [D, E, F] = [0, 1, 2].map((k) => det(sp(k)) / d);
  const cx = -D / 2; const cy = -E / 2;
  const rr = cx * cx + cy * cy - F;
  if (!(rr > 0)) return null;
  return { radius: Math.sqrt(rr), mitte: [cx + mx, cy + my] };
}
