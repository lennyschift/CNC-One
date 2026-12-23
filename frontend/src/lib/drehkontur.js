// Drehkontur eines Drehteils, bezogen auf die Drehachse, ohne Three.js:
// - Schnitt: das Modell entlang einer Ebene durch die Achse aufgeschnitten (oben die eine, unten die andere Hälfte), wie
//   ein Halbschnitt in der Zeichnung. Koordinaten { z: entlang der Achse, x: Abstand zur Achse, unten negativ }.
// - Hülle: der größte Radius je Stelle der Achse über alle Winkel (das, was die Drehmaschine „sieht“).
// - Hinterschnitt: Schnittkanten, die ein Werkzeug von außen radial nicht erreicht. Eine nach außen gewandte Fläche ist
//   verdeckt, wenn weiter außen noch Material kommt; eine zur Achse gewandte Fläche (Dach eines Einstichs), wenn darunter
//   noch Material kommt. Bohrungen (zur Achse hin frei) zählen nicht.
import { quer, drehflaeche, achseVerfeinern } from './messen.js';
import { cadAchse, cadProfil } from './stepGeometrie.js';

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
// 1. Genaue Achse: aus dem CAD (STEP-Text), sonst aus allen Zylindern des Netzes ausgeglichen.
// 2. Jede Drehfläche des Modells ist ein Element (Linie oder Kreis) mit Anfang und Ende. Behalten wird, was auf dem Rand
//    des Drehumrisses liegt: auf einer Seite Material, auf der anderen unter keinem Winkel. Geprüft wird das an exakten
//    Schnitten, nicht in einem Raster; auch kleinste Fasen und Einstiche bleiben so erhalten.
// 3. Die Stücke werden an gemeinsamen Enden verkettet, Ecken sind die Schnittpunkte der Elemente bzw. die Kreiskanten des CAD.
// 4. Nur wo keine Drehfläche liegt (Fräsung, Sechskant), füllt der Umriss aus dem Netz die Lücke (angenähert, gekennzeichnet).
// 5. Gegenprobe: kein Netzpunkt des Modells darf außerhalb der fertigen Kontur liegen.
// Liefert { zuege: [{ punkte: [[z, r], …], verdeckt: [bool je Strecke], genau: [bool je Strecke] }], ecken: [[z, r]],
//   elemente, pruefung, achse, punkt, zMin, zMax, rMax }.
// elemente: je Abschnitt { art: 'Linie'|'Bogen', punkte, von, bis, radius, mitte, genau, cad, verdeckt, zug, aussen }, der
//   Reihe nach; aussen: Seite, auf der kein Material ist, als Richtung [z, r].
export function achseGenau(netze, g) {
  const fein = { ...g, ...(g.flaechen ? achseVerfeinern(netze, g) : {}) };
  const cad = netze.find((n) => n.cad)?.cad ?? null;
  const l = Math.hypot(...fein.achse) || 1;
  const basis = { achse: fein.achse.map((x) => x / l), punkt: [...fein.punkt] };
  const c = cad ? cadAchse(cad, basis.achse, basis.punkt) : null;
  if (!c) return { ...basis, elemente: [], kanten: [], cad: false };
  return { achse: c.achse, punkt: c.punkt, ...cadProfil(cad, c.achse, c.punkt, c.mass), cad: true };
}

const strecke = (p, q) => Math.hypot(q[0] - p[0], q[1] - p[1]);

export function drehprofil(netze, achse0, punkt0, { winkelSchritte = 36, aufloesung = 1400, flaechen = null, weitere = [], runde = 0 } = {}) {
  const { achse, punkt: nullpunkt, elemente: cadElemente, kanten: cadKanten, cad } = achseGenau(netze, { achse: achse0, punkt: punkt0, flaechen });
  const leer = { zuege: [], ecken: [], elemente: [], achse, punkt: nullpunkt, zMin: 0, zMax: 0, rMax: 0, pruefung: {} };

  // Drehflächen und Schnittwinkel. Winkel leicht versetzt: eine Ebene genau durch Eckpunkte des Netzes liefert doppelte
  // oder fehlende Schnittpunkte. Dazu die Stellen, an denen gefräste Flächen am weitesten zur Achse oder nach außen reichen.
  const flaechenListe = []; const plan = new Map();
  const winkel = Array.from({ length: winkelSchritte }, (_, w) => (180 * w) / winkelSchritte + 0.3719);
  const [u, v] = quer(achse);
  const zusatz = new Set();
  const punkteAnzahl = netze.reduce((s, n) => s + n.index.length / 3, 0);
  netze.forEach((n, ni) => (n.flaechen ?? []).forEach((bereich, fi) => {
    let d = null;
    try { d = drehflaeche(n, fi, [{ achse, punkt: nullpunkt }], cadElemente); } catch { d = null; }
    if (d) { flaechenListe.push(d); if (d.profil === 'linie' && Math.abs(d.dz) < 1e-6) plan.set(`${ni}:${fi}`, d); return; }
    let weit = null; let nah = null; const mn = [0, 0, 0];
    for (let t = 3 * bereich[0]; t < 3 * bereich[1] + 3; t++) {
      const i = n.index[t]; const q = sub(punkt(n.position, i), nullpunkt); const x = dot(q, u); const y = dot(q, v); const r = Math.hypot(x, y);
      if (!weit || r > weit.r) weit = { r, x, y };
      if (!nah || r < nah.r) nah = { r, x, y };
      if (n.normal) for (let k = 0; k < 3; k++) mn[k] += n.normal[3 * i + k];
    }
    for (const q of [weit, nah, { r: 1, x: dot(mn, u), y: dot(mn, v) }]) if (q && Math.hypot(q.x, q.y) > 1e-6) zusatz.add(Math.round(((((Math.atan2(q.y, q.x) * 180) / Math.PI) + 360) % 180) * 20) / 20);
  }));
  const platz = punkteAnzahl > 150000 ? 12 : 72;
  const extra = [...zusatz]; const jedes = Math.max(1, Math.ceil(extra.length / platz));
  winkel.push(...extra.filter((_x, i) => i % jedes === 0).map((w) => w + 0.0113), ...weitere);
  const schneiden = (w) => drehkontur(netze, achse, nullpunkt, { winkel: w, nurSchnitt: true, profil: true });
  const schnitte = winkel.map(schneiden);
  const { zMin, zMax, rMax } = schnitte[0];
  if (!(zMax > zMin) || !(rMax > 0)) return leer;
  const groesse = Math.max(zMax - zMin, rMax);

  // Planflächen: Netzpunkte liegen nur auf ihrem Rand (eine volle Stirnseite hat keinen auf der Achse, ein Sechskant keinen an
  // der Schlüsselweite). Wie weit sie reichen, sagen die Schnitte.
  for (const k of schnitte) for (const s of k.schnitt) {
    const d = plan.get(s.flaeche);
    if (d) d.pts.push([d.zc, Math.abs(s.x0)], [d.zc, Math.abs(s.x1)], ...(s.x0 * s.x1 < 0 ? [[d.zc, 0]] : []));
  }

  const material = materialPruefer(schnitte, zMin, zMax);
  const stuecke = randStuecke(flaechenListe, material, groesse);
  // Enden näher als 0,001 mm sind derselbe Punkt; weit weg vom Ursprung ist das Netz (einfache Genauigkeit) gröber
  const weit = Math.hypot(...nullpunkt) + groesse;
  const TOL = Math.max(1e-3, 1e-6 * weit);
  const { ketten, knoten } = verketten(stuecke, material, TOL);

  let zuegeListe = ketten.filter((k) => k.zu).map((k) => k.stuecke);
  let offen = ketten.filter((k) => !k.zu);
  if (offen.length || !zuegeListe.length) {
    // Lücken mit dem Umriss aus dem Netz füllen
    const { roh, h } = rohKontur(schnitte, zMin, zMax, rMax, aufloesung);
    const gefuellt = lueckenFuellen(offen, zuegeListe, roh, h, TOL);
    zuegeListe = gefuellt.zuege; offen = gefuellt.uebrig;
  }

  const ergebnis = {
    ...leer, zMin, zMax, rMax,
    pruefung: { genau: 0, angenaehert: 0, cad: 0, abweichung: 0, ecken: 0, eckenCad: 0, uebrig: offen.length, aussen: 0, cadDatei: cad },
  };
  const pr = ergebnis.pruefung;
  zuegeListe.forEach((liste, zug) => {
    // Nachbarn auf demselben Element sind ein Stück
    let l = [];
    for (const s of liste) {
      const vor = l[l.length - 1];
      if (vor && s.el && vor.el === s.el && s.el.art === 'linie' && !(s.achse || vor.achse)) vor.bis = s.bis;
      else if (vor && s.el && vor.el === s.el && s.el.art === 'kreis') { vor.mitte = vor.bis; vor.bis = s.bis; } else l.push({ ...s });
    }
    if (l.length > 2 && l[0].el && l[0].el === l[l.length - 1].el && !l[0].achse && l[0].el.art === 'linie') { l[0].von = l.pop().von; }
    l = l.filter((s) => s.pfad || strecke(s.von, s.bis) > 1e-6 || s.el?.art === 'kreis');
    const n = l.length;
    if (n < 2) return;
    const ecken = l.map((s, i) => ecke(s, l[(i + 1) % n], cadKanten));
    const punkte = []; const genauListe = []; const verdeckt = [];
    l.forEach((s, i) => {
      const von = ecken[(i - 1 + n) % n]; const bis = ecken[i];
      ergebnis.ecken.push(bis.p);
      if (!s.achse && !l[(i + 1) % n].achse && s.el && l[(i + 1) % n].el) { pr.ecken++; if (bis.cad) pr.eckenCad++; }
      const teile = s.pfad ? [von.p, ...s.pfad.slice(1, -1), bis.p] : null;
      const geo = teile ?? (s.el.art === 'kreis' ? bogenPunkte(s.el, von.p, bis.p, s.mitte) : [von.p, bis.p]);
      const hinter = s.achse ? false : hinterschnitt(geo, material, groesse, s);
      if (!s.achse) {
        // Angenähertes als einzelne Strecken, damit Ecken einer Fräskontur einzeln messbar sind
        const abschnitte = teile ? teile.slice(1).map((q, k) => [teile[k], q]) : [geo];
        for (const g of abschnitte) {
          ergebnis.elemente.push({
            art: !teile && s.el.art === 'kreis' ? 'Bogen' : 'Linie', punkte: g, von: g[0], bis: g[g.length - 1], genau: !teile, cad: !teile && !!s.el.cad, abw: teile ? null : s.el.abw,
            ...(!teile && s.el.art === 'kreis' ? { radius: s.el.radius, mitte: [s.el.zc, s.el.rc] } : {}), verdeckt: hinter, zug,
            cadEcke: teile ? false : bis.cad,
          });
        }
        if (teile) { pr.angenaehert++; for (const q of teile.slice(1, -1)) ergebnis.ecken.push(q); } else { pr.genau++; if (s.el.cad) pr.cad++; pr.abweichung = Math.max(pr.abweichung, s.el.abw ?? 0); }
      }
      for (let k = punkte.length ? 1 : 0; k < geo.length; k++) punkte.push(geo[k]);
      for (let k = 1; k < geo.length; k++) { genauListe.push(!teile); verdeckt.push(hinter); }
    });
    punkte[punkte.length - 1] = punkte[0];
    ergebnis.zuege.push({ punkte, verdeckt, genau: genauListe });
  });
  pr.knoten = knoten;
  if (ergebnis.zuege.length) {
    const g = groessterUeberstand(netze, achse, nullpunkt, ergebnis.zuege, groesse);
    // Bögen sind hier Sehnenzüge (1° je Stück): deren Pfeilhöhe abziehen
    const pfeil = 4e-5 * Math.max(0, ...ergebnis.elemente.map((e) => e.radius ?? 0));
    pr.aussen = Math.max(0, g.max - pfeil);
    // Etwas ragt zwischen den Schnitten heraus (schmale Rippe, Ecke): genau dort noch einmal schneiden
    if (pr.aussen > 1e-3 && runde < 3) {
      const w = [...new Set(g.punkte.sort((p, q) => q.ueber - p.ueber).slice(0, 400).map(({ d }) => Math.round(((((Math.atan2(dot(d, v), dot(d, u)) * 180) / Math.PI) + 360) % 180) * 10) / 10))].slice(0, 40).map((x) => x + 0.0071);
      const neu = drehprofil(netze, achse, nullpunkt, { winkelSchritte, aufloesung, weitere: [...weitere, ...w], runde: runde + 1 });
      if (neu.zuege.length && neu.pruefung.aussen < pr.aussen) return neu;
    }
  }
  // Verlässlich: alles verkettet, nichts vom Modell liegt außerhalb
  pr.ok = ergebnis.zuege.length > 0 && !pr.uebrig && pr.aussen <= Math.max(0.01, 2e-5 * groesse);
  return ergebnis;
}

// Material an der Stelle (z, r) unter irgendeinem Winkel? Gezählt werden die Schnittkanten oberhalb (ungerade = innen).
function materialPruefer(schnitte, zMin, zMax) {
  const F = 400; const b = (zMax - zMin) / F || 1;
  const fach = (z) => Math.max(0, Math.min(F - 1, Math.floor((z - zMin) / b)));
  const ebenen = schnitte.map((k) => {
    const f = Array.from({ length: F }, () => []);
    for (const s of k.schnitt) {
      if (s.z0 === s.z1) continue;
      s.lo = Math.min(s.z0, s.z1); s.hi = Math.max(s.z0, s.z1);
      for (let i = fach(Math.min(s.z0, s.z1)); i <= fach(Math.max(s.z0, s.z1)); i++) f[i].push(s);
    }
    return f;
  });
  // Durchgänge an der Stelle z je Ebene der Reihe nach prüfen; unsaubere Ebenen (ungerade Zahl) zählen nicht
  const eine = (z, pruefen) => {
    if (z < zMin || z > zMax) return false;
    const i = fach(z);
    for (const f of ebenen) {
      const xs = [];
      for (const s of f[i]) if (z >= s.lo && z < s.hi) xs.push(s.x0 + ((z - s.z0) / (s.z1 - s.z0)) * (s.x1 - s.x0));
      if (xs.length && xs.length % 2 === 0 && pruefen(xs)) return true;
    }
    return false;
  };
  const drin = (xs, x) => { let n = 0; for (const q of xs) if (q > x) n++; return n % 2 === 1; };
  return {
    innen: (z, r) => r >= 0 && eine(z, (xs) => drin(xs, r) || drin(xs, -r)),
    // liegt an derselben Stelle z weiter außen (richtung 1) bzw. näher an der Achse (-1) noch Material?
    weiter: (z, r, richtung) => eine(z, (xs) => (richtung > 0 ? xs.some((x) => Math.abs(x) > r) : drin(xs, 0) || xs.some((x) => Math.abs(x) < r))),
  };
}

// Drehflächen als Stücke ihrer Elemente, gekürzt auf das, was auf dem Rand des Drehumrisses liegt
function randStuecke(flaechen, material, groesse) {
  const el = []; // Elemente mit ihren Bereichen
  const tolE = Math.max(1e-3, 1e-5 * groesse);
  const punktAuf = (e, t) => (e.art === 'kreis' ? [e.zc + e.radius * Math.cos(t), e.rc + e.radius * Math.sin(t)] : [e.zc + t * e.dz, e.rc + t * e.dr]);
  const abst = (e, [z, r]) => (e.art === 'kreis' ? Math.abs(Math.hypot(z - e.zc, r - e.rc) - e.radius) : Math.abs(-(z - e.zc) * e.dr + (r - e.rc) * e.dz));
  const param = (e, [z, r]) => (e.art === 'kreis' ? Math.atan2(r - e.rc, z - e.zc) : (z - e.zc) * e.dz + (r - e.rc) * e.dr);
  for (const d of flaechen) {
    const roh = d.profil === 'kreis' ? { art: 'kreis', zc: d.zc, rc: d.rc, radius: d.radius } : { art: 'linie', zc: d.zc, rc: d.rc, dz: d.dz, dr: d.dr };
    let e = el.find((q) => q.art === roh.art && (q.art === 'kreis' ? strecke([q.zc, q.rc], [roh.zc, roh.rc]) < tolE && Math.abs(q.radius - roh.radius) < tolE : Math.abs(q.dz * roh.dr - q.dr * roh.dz) < 1e-6 && abst(q, [roh.zc, roh.rc]) < tolE));
    if (!e) { e = { ...roh, cad: d.cad, abw: d.abw ?? 0, bereiche: [], enden: [] }; el.push(e); } else e.abw = Math.max(e.abw, d.abw ?? 0);
    const ts = d.pts.map((q) => param(e, q)).sort((p, q) => p - q);
    let a = ts[0]; let b = ts[ts.length - 1];
    if (e.art === 'kreis') {
      // Bogen über ±180° hinweg: die größte Lücke liegt außerhalb der Fläche
      let luecke = 2 * Math.PI - (b - a); let bei = -1;
      for (let i = 1; i < ts.length; i++) if (ts[i] - ts[i - 1] > luecke) { luecke = ts[i] - ts[i - 1]; bei = i; }
      if (bei > 0) { a = ts[bei]; b = ts[bei - 1] + 2 * Math.PI; }
    }
    const skala = e.art === 'kreis' ? e.radius : 1;
    if ((b - a) * skala > 1e-4) e.bereiche.push([a, b]);
  }
  const alleEnden = el.flatMap((e) => e.bereiche.flatMap(([a, b]) => [punktAuf(e, a), punktAuf(e, b)]));
  const stuecke = [];
  for (const e of el) {
    const skala = e.art === 'kreis' ? e.radius : 1;
    const nah = 1e-4 / skala;
    e.bereiche.sort((p, q) => p[0] - q[0]);
    const vereint = [];
    for (const [a, b] of e.bereiche) { const l = vereint[vereint.length - 1]; if (l && a <= l[1] + nah) l[1] = Math.max(l[1], b); else vereint.push([a, b]); }
    // Abstand der Prüfpunkte: bei Bögen weicht der Schnitt (Sehnen des Netzes, an kleinen Kehlen grob) um einige Prozent des
    // Radius ab; dort nacheinander weiter weg prüfen, bis eine Seite frei und die andere voll ist
    const deltas = e.art === 'kreis' ? [0.03, 0.08, 0.2].map((x) => Math.max(0.002, x * e.radius)) : [Math.max(0.002, 5e-6 * groesse)];
    const rand = (t) => {
      const [z, r] = punktAuf(e, t);
      const nz = e.art === 'kreis' ? Math.cos(t) : -e.dr; const nr = e.art === 'kreis' ? Math.sin(t) : e.dz;
      for (const delta of deltas) {
        const p = material.innen(z + delta * nz, r + delta * nr); const q = material.innen(z - delta * nz, r - delta * nr);
        if (p !== q) return p ? -1 : 1; // Seite ohne Material
      }
      return 0;
    };
    for (const [a, b] of vereint) {
      const grenzen = [a, b];
      for (const q of alleEnden) {
        if (abst(e, q) > 1e-3) continue;
        let t = param(e, q);
        if (e.art === 'kreis') while (t < a - nah) t += 2 * Math.PI;
        if (t > a + nah && t < b - nah) grenzen.push(t);
      }
      grenzen.sort((p, q) => p - q);
      const g = grenzen.filter((t, i) => i === 0 || t - grenzen[i - 1] > nah || i === grenzen.length - 1);
      for (let i = 1; i < g.length; i++) {
        const N = Math.max(5, Math.min(16, Math.ceil(((g[i] - g[i - 1]) * skala) / (0.01 * groesse))));
        const proben = Array.from({ length: N }, (_, k) => g[i - 1] + ((k + 0.5) / N) * (g[i] - g[i - 1])).map((t) => ({ t, s: rand(t) }));
        // Wechsel durch Halbieren genau suchen
        const wechsel = (p, q) => { let lo = p.t; let hi = q.t; for (let k = 0; k < 24; k++) { const m = (lo + hi) / 2; if (rand(m) === p.s) lo = m; else hi = m; } return (lo + hi) / 2; };
        let von = g[i - 1]; let s = proben[0].s;
        for (let k = 1; k <= N; k++) {
          if (k < N && proben[k].s === s) continue;
          const bis = k < N ? wechsel(proben[k - 1], proben[k]) : g[i];
          if (s && (bis - von) * skala > 1e-4) stuecke.push({ el: e, von: punktAuf(e, von), bis: punktAuf(e, bis), mitte: punktAuf(e, (von + bis) / 2), seite: s });
          von = bis; if (k < N) s = proben[k].s;
        }
      }
    }
  }
  return stuecke;
}

const umdrehen = (l) => [...l].reverse().map((s) => ({ ...s, von: s.bis, bis: s.von, ...(s.pfad ? { pfad: [...s.pfad].reverse() } : {}) }));

// Stücke an gemeinsamen Enden aneinanderhängen; Enden auf der Achse werden durch das Material verbunden (X0)
function verketten(stuecke, material, TOL) {
  const knoten = []; // { p, l: [Stück-Nr.] }
  const bei = (p) => { let k = knoten.findIndex((x) => strecke(x.p, p) <= TOL); if (k < 0) { k = knoten.length; knoten.push({ p, l: [] }); } return k; };
  const alle = [...stuecke];
  const enden = alle.map((s, i) => { const a = bei(s.von); const b = bei(s.bis); if (a !== b || s.el.art === 'kreis') { knoten[a].l.push(i); knoten[b].l.push(i); } return [a, b]; });
  const achsen = knoten.map((k, i) => ({ k, i })).filter(({ k }) => k.p[1] <= TOL && k.l.length % 2 === 1).sort((p, q) => p.k.p[0] - q.k.p[0]);
  for (let i = 0; i + 1 < achsen.length; i++) {
    const a = achsen[i]; const b = achsen[i + 1];
    if (!material.innen((a.k.p[0] + b.k.p[0]) / 2, 0.002)) continue;
    alle.push({ el: { art: 'linie', zc: 0, rc: 0, dz: 1, dr: 0 }, achse: true, von: [a.k.p[0], 0], bis: [b.k.p[0], 0] });
    enden.push([a.i, b.i]); a.k.l.push(alle.length - 1); b.k.l.push(alle.length - 1);
    i++;
  }
  const benutzt = new Uint8Array(alle.length);
  const ketten = [];
  const laufen = (start) => {
    const l = []; let jetzt = start;
    for (;;) {
      const i = knoten[jetzt].l.find((x) => !benutzt[x]);
      if (i === undefined) break;
      benutzt[i] = 1;
      const vor = enden[i][0] === jetzt;
      l.push(vor ? { ...alle[i] } : umdrehen([alle[i]])[0]);
      jetzt = enden[i][vor ? 1 : 0];
      if (jetzt === start) break;
    }
    if (l.length) ketten.push({ stuecke: l, zu: jetzt === start && l.length > 1 });
  };
  knoten.forEach((k, i) => { if (k.l.length % 2 === 1) laufen(i); });
  knoten.forEach((k, i) => { while (k.l.some((x) => !benutzt[x])) laufen(i); });
  return { ketten, knoten: knoten.length };
}

// Offene Ketten entlang des Netz-Umrisses einordnen und die Lücken dazwischen mit ihm füllen
function lueckenFuellen(offen, fertig, roh, h, TOL) {
  const zuege = [...fertig];
  const lage = (pk) => { const s = [0]; for (let i = 1; i < pk.length; i++) s.push(s[i - 1] + strecke(pk[i - 1], pk[i])); return s; };
  const naechster = (pk, s, p) => {
    let best = { d: Infinity, s: 0 };
    for (let i = 1; i < pk.length; i++) {
      const a = pk[i - 1]; const b = pk[i]; const l2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 || 1;
      const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / l2));
      const d = strecke([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])], p);
      if (d < best.d) best = { d, s: s[i - 1] + t * Math.sqrt(l2) };
    }
    return best;
  };
  let uebrig = [...offen];
  for (const { punkte: pk } of roh) {
    if (pk.length < 4) continue;
    const s = lage(pk); const L = s[s.length - 1];
    if (L < 15 * h && (zuege.length || offen.length)) continue; // Splitter
    // Umriss schon exakt vorhanden?
    const probe = pk.filter((_p, i) => i % Math.max(1, Math.floor(pk.length / 40)) === 0);
    const deckt = (z) => probe.every((p) => z.some((q) => Math.min(strecke(q.von, p) + strecke(q.bis, p) - strecke(q.von, q.bis), q.el?.art === 'kreis' ? Math.abs(Math.hypot(p[0] - q.el.zc, p[1] - q.el.rc) - q.el.radius) : Infinity) < 4 * h));
    if (fertig.some(deckt)) continue;
    const plaetze = [];
    for (const k of uebrig) {
      const a = naechster(pk, s, k.stuecke[0].von); const b = naechster(pk, s, k.stuecke[k.stuecke.length - 1].bis);
      const m = k.stuecke[Math.floor(k.stuecke.length / 2)];
      const mitte = naechster(pk, s, m.mitte ?? [(m.von[0] + m.bis[0]) / 2, (m.von[1] + m.bis[1]) / 2]);
      if (a.d > 6 * h || b.d > 6 * h || mitte.d > 6 * h) continue;
      const laenge = k.stuecke.reduce((x, q) => x + strecke(q.von, q.bis), 0);
      const vor = (b.s - a.s + L) % L; // Weg in Umlaufrichtung
      const richtig = laenge < 2 * h ? vor <= L / 2 : (mitte.s - a.s + L) % L <= vor && Math.abs(vor - laenge) <= Math.abs(L - vor - laenge) + 6 * h;
      plaetze.push(richtig ? { k, von: a.s, weg: vor, st: k.stuecke } : { k, von: b.s, weg: (L - vor) % L, st: umdrehen(k.stuecke) });
    }
    plaetze.sort((p, q) => q.weg - p.weg);
    const da = [];
    for (const p of plaetze) {
      // liegt schon ganz in einem längeren Stück: gehört nicht zum Umriss
      if (da.some((q) => { const x = (p.von - q.von + L) % L; return x > 2 * h && x + p.weg < q.weg - 2 * h; })) continue;
      da.push(p);
    }
    da.sort((p, q) => p.von - q.von);
    uebrig = uebrig.filter((k) => !da.some((p) => p.k === k));
    const zug = [];
    const pfadStueck = (p0, s0, p1, s1) => {
      const weg = (s1 - s0 + L) % L;
      const innen = [];
      if (weg < L - 6 * h && strecke(p0, p1) > TOL) {
        const n = pk.length - 1;
        for (let i = 0; i < n; i++) { const x = (s[i] - s0 + L) % L; if (x > 0.5 * h && x < weg - 0.5 * h) innen.push([x, pk[i]]); }
        innen.sort((p, q) => p[0] - q[0]);
      }
      return begradigen([p0, ...innen.map((x) => x[1]), p1], 0.4 * h);
    };
    if (!da.length) {
      const pf = begradigen(pk.slice(0, -1), 0.4 * h);
      const halb = Math.floor(pf.length / 2);
      zuege.push([{ von: pf[0], bis: pf[halb], pfad: pf.slice(0, halb + 1) }, { von: pf[halb], bis: pf[0], pfad: [...pf.slice(halb), pf[0]] }]);
      continue;
    }
    da.forEach((p, i) => {
      zug.push(...p.st);
      const q = da[(i + 1) % da.length];
      const p0 = p.st[p.st.length - 1].bis; const p1 = q.st[0].von;
      if (strecke(p0, p1) <= TOL) return;
      const pf = pfadStueck(p0, (p.von + p.weg) % L, p1, q.von);
      const achse = pf.every((x) => x[1] <= 0.6 * h);
      zug.push(achse ? { el: { art: 'linie', zc: 0, rc: 0, dz: 1, dr: 0 }, achse: true, von: p0, bis: p1 } : { von: p0, bis: p1, pfad: pf });
    });
    zuege.push(zug);
  }
  return { zuege, uebrig };
}

// Unnötige Punkte weglassen (Douglas-Peucker); die übrigen bleiben echte Punkte des Netzes
function begradigen(pk, tol) {
  if (pk.length < 3) return pk;
  const a = pk[0]; const b = pk[pk.length - 1]; const l = strecke(a, b);
  let best = 0; let bei = 0;
  for (let i = 1; i < pk.length - 1; i++) {
    const d = l < 1e-9 ? strecke(a, pk[i]) : Math.abs((b[0] - a[0]) * (a[1] - pk[i][1]) - (a[0] - pk[i][0]) * (b[1] - a[1])) / l;
    if (d > best) { best = d; bei = i; }
  }
  if (best <= tol) return [a, b];
  return [...begradigen(pk.slice(0, bei + 1), tol).slice(0, -1), ...begradigen(pk.slice(bei), tol)];
}

// Hinterschnitt: radial von außen (an Innenkonturen von der Achse her) kommt ein Werkzeug nicht heran
function hinterschnitt(geo, material, groesse) {
  const d = Math.max(0.003, 1e-5 * groesse);
  let ja = 0; let zahl = 0;
  for (let i = 1; i < geo.length; i++) {
    const [za, ra] = geo[i - 1]; const [zb, rb] = geo[i]; const l = strecke(geo[i - 1], geo[i]);
    if (l < 1e-6 || Math.abs(zb - za) < 0.05 * l) continue; // Planfläche: stirnseitig erreichbar
    const z = (za + zb) / 2; const r = (ra + rb) / 2; const vers = Math.max(d, 0.015 * l);
    const oben = material.innen(z, r + vers); const unten = material.innen(z, r - vers);
    zahl++;
    if (unten && !oben ? material.weiter(z, r + vers, 1) : oben && !unten ? material.weiter(z, r - vers, -1) : false) ja++;
  }
  return ja * 2 > zahl;
}

// Gegenprobe: wie weit liegt ein Netzpunkt des Modells außerhalb der Kontur (0 = keiner)?
function groessterUeberstand(netze, achse, nullpunkt, zuege, groesse) {
  const F = 300; let lo = Infinity; let hi = -Infinity;
  for (const z of zuege) for (const p of z.punkte) { lo = Math.min(lo, p[0]); hi = Math.max(hi, p[0]); }
  const b = (hi - lo) / F || 1; const fach = (z) => Math.max(0, Math.min(F - 1, Math.floor((z - lo) / b)));
  const f = Array.from({ length: F }, () => []);
  const strecken = zuege.flatMap((z) => z.punkte.slice(1).map((q, i) => [z.punkte[i], q]));
  for (const s of strecken) for (let i = fach(Math.min(s[0][0], s[1][0])); i <= fach(Math.max(s[0][0], s[1][0])); i++) f[i].push(s);
  const summe = netze.reduce((x, n) => x + n.position.length / 3, 0); const schritt = Math.max(1, Math.floor(summe / 80000));
  let max = 0; const punkteAussen = [];
  for (const n of netze) for (let i = 0; i < n.position.length / 3; i += schritt) {
    const d = sub(punkt(n.position, i), nullpunkt); const z = dot(d, achse); const r = Math.sqrt(Math.max(0, dot(d, d) - z * z));
    let ueber = 0;
    for (const [p, q] of f[fach(z)]) if ((p[0] <= z) !== (q[0] <= z) && p[1] + ((z - p[0]) / (q[0] - p[0])) * (q[1] - p[1]) > r) ueber++;
    if (ueber % 2) continue;
    let dist = Infinity;
    const messen = (l) => { for (const [p, q] of l) { const l2 = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 || 1; const t = Math.max(0, Math.min(1, ((z - p[0]) * (q[0] - p[0]) + (r - p[1]) * (q[1] - p[1])) / l2)); dist = Math.min(dist, Math.hypot(p[0] + t * (q[0] - p[0]) - z, p[1] + t * (q[1] - p[1]) - r)); } };
    messen(f[fach(z)]);
    if (dist > 1e-3) { messen(strecken); if (dist > 1e-3) punkteAussen.push({ d, ueber: dist }); }
    if (dist > Math.min(1e-3, 1e-5 * groesse) && dist > max) max = dist;
  }
  return { max, punkte: punkteAussen };
}

// Umriss aus dem Netz: Schnitte unter vielen Winkeln in einem feinen Raster vereinigen (wo ist beim Drehen Material), dann die
// echten Schnittkanten nehmen, die auf dem Rand dieser Fläche liegen: bevorzugt alle aus einem Winkel, Lücken aus anderen.
function rohKontur(schnitte, zMin, zMax, rMax, aufloesung) {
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
  return { roh, h };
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
    const fuss = [P.zc - b * P.dz, P.rc - b * P.dr];
    if (Math.abs(disk) < (1e-3 * Q.radius) ** 2) return [fuss];
    if (disk < 0) return disk > -((0.03 * Q.radius) ** 2) ? [fuss] : [];
    const w = Math.sqrt(disk);
    return [-b - w, -b + w].map((t) => [P.zc + t * P.dz, P.rc + t * P.dr]);
  }
  const dz = Q.zc - P.zc; const dr = Q.rc - P.rc; const d = Math.hypot(dz, dr);
  if (d < 1e-12) return [];
  const a = (P.radius * P.radius - Q.radius * Q.radius + d * d) / (2 * d);
  const hh = P.radius * P.radius - a * a;
  const mz = P.zc + (a * dz) / d; const mr = P.rc + (a * dr) / d;
  const klein = Math.min(P.radius, Q.radius);
  if (Math.abs(hh) < (1e-3 * klein) ** 2) return [[mz, mr]]; // berühren sich
  if (hh < 0) return hh > -((0.03 * klein) ** 2) ? [[mz, mr]] : [];
  const w = Math.sqrt(hh);
  return [[mz + (w * -dr) / d, mr + (w * dz) / d], [mz - (w * -dr) / d, mr - (w * dz) / d]];
}

// Ecke zwischen zwei aufeinanderfolgenden Stücken: die Kreiskante aus dem CAD, sonst der Schnittpunkt der Elemente. Die
// Stelle aus dem Netz liegt auf wenige Hunderttausendstel genau; weiter als 0,005 mm entfernt sich die Ecke nie davon.
export function ecke(s, t, kanten = []) {
  const J = s.bis;
  let best = null;
  for (const k of kanten) { const d = strecke(k, J); if (d <= 2e-3 && (!best || d < best.d)) best = { p: k, d }; }
  if (best) return { p: [best.p[0], best.p[1]], cad: true };
  // Laufen beide fast tangential ineinander (Rundung in Linie), ist der Schnittpunkt schlecht bestimmt und die Stelle aus dem
  // Netz genauer
  const lauf = (e) => { if (e.art === 'linie') return [e.dz, e.dr]; const l = strecke(J, [e.zc, e.rc]) || 1; return [-(J[1] - e.rc) / l, (J[0] - e.zc) / l]; };
  if (s.el && t.el) { const a = lauf(s.el); const b = lauf(t.el); if (Math.abs(a[0] * b[1] - a[1] * b[0]) < 0.05) return { p: [J[0], J[1]], cad: false }; }
  if (s.el && t.el) for (const p of schnittpunkte(s.el, t.el)) { const d = strecke(p, J); if (d <= 5e-3 && (!best || d < best.d)) best = { p, d }; }
  return { p: best ? best.p : [J[0], J[1]], cad: false };
}

// Bogen von s nach e auf dem Kreis, in der Richtung, in der er durch den Punkt mitte (aus dem Netz) läuft; höchstens 1° je Stück
export function bogenPunkte(k, s, e, mitte) {
  const w = (q) => Math.atan2(q[1] - k.rc, q[0] - k.zc);
  const norm = (x) => { let y = x; while (y <= -Math.PI) y += 2 * Math.PI; while (y > Math.PI) y -= 2 * Math.PI; return y; };
  const a0 = w(s);
  let d = norm(w(e) - a0);
  const dm = norm(w(mitte) - a0);
  const drin = d >= 0 ? dm >= -1e-9 && dm <= d + 1e-9 : dm <= 1e-9 && dm >= d - 1e-9;
  if (!drin && Math.abs(dm) > 1e-6) d = d > 0 ? d - 2 * Math.PI : d + 2 * Math.PI;
  const n = Math.max(2, Math.ceil(Math.abs(d) / (Math.PI / 180)));
  const pts = [s];
  for (let i = 1; i < n; i++) { const t = a0 + (d * i) / n; pts.push([k.zc + k.radius * Math.cos(t), k.rc + k.radius * Math.sin(t)]); }
  pts.push(e);
  return pts;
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
