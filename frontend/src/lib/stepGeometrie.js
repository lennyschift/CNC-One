// Exakte Geometrie aus dem Text einer STEP-Datei: Flächen (Zylinder, Kegel, Rundung, Kugel, Ebene) und Kreiskanten mit genau
// den Zahlen, die im CAD stehen. Der STEP-Leser für die Anzeige liefert nur ein Dreiecksnetz; die Drehkontur nimmt ihre Maße
// von hier und prüft damit ihre Ecken (lib/drehkontur.js).
// Baugruppen mit verschobenen Teilen: die Flächen stehen dann in eigenen Koordinaten und passen nicht zum Netz. Sie treffen
// einfach nicht und die Kontur nimmt das Netz.
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];

// Anweisungen „#12 = NAME(…)“; Strichpunkte in Texten zählen nicht
function* anweisungen(text) {
  let start = 0; let inText = false;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    if (c === 39) inText = !inText;
    else if (c === 59 && !inText) { yield text.slice(start, i); start = i + 1; }
  }
}

const ARTEN = { CYLINDRICAL_SURFACE: 'zylinder', CONICAL_SURFACE: 'kegel', TOROIDAL_SURFACE: 'torus', DEGENERATE_TOROIDAL_SURFACE: 'torus', SPHERICAL_SURFACE: 'kugel', PLANE: 'ebene', CIRCLE: 'kreis' };

// { flaechen: [{ art, punkt, achse, werte }], kreise: [{ punkt, achse, radius }], masse: [Faktoren nach mm], grad: bool }
export function stepGeometrie(text) {
  const punkte = new Map(); const richtungen = new Map(); const lagen = new Map(); const roh = [];
  const masse = new Set(); let grad = false;
  for (const a of anweisungen(text)) {
    const m = /^\s*(?:\/\*[\s\S]*?\*\/\s*)?#(\d+)\s*=\s*([A-Z_0-9]*)\s*\(([\s\S]*)\)\s*$/.exec(a);
    if (!m) continue;
    const [, id, name, inhalt] = m;
    if (name === 'CARTESIAN_POINT' || name === 'DIRECTION') {
      const z = /\(([^()]*)\)\s*$/.exec(inhalt)?.[1].split(',').map(Number);
      if (z?.length === 3 && z.every(Number.isFinite)) (name === 'DIRECTION' ? richtungen : punkte).set(id, z);
    } else if (name === 'AXIS2_PLACEMENT_3D') {
      lagen.set(id, inhalt.replace(/'(?:[^']|'')*'/, '').split(',').map((x) => x.trim().replace('#', '')).slice(1));
    } else if (ARTEN[name]) {
      const teile = inhalt.replace(/'(?:[^']|'')*'/, '').split(',').map((x) => x.trim()).slice(1);
      roh.push({ art: ARTEN[name], lage: teile[0].replace('#', ''), werte: teile.slice(1).map(Number).filter(Number.isFinite) });
    } else if (!name || name === 'CONVERSION_BASED_UNIT') {
      // Einheiten: SI (mm, cm, m) oder umgerechnet (Zoll, Grad)
      if (/LENGTH_UNIT/.test(a)) {
        const si = /SI_UNIT\s*\(\s*(\$|\.\w+\.)\s*,\s*\.METRE\.\s*\)/.exec(a);
        if (si) masse.add({ '.MILLI.': 1, '.CENTI.': 10, '.MICRO.': 1e-3, $: 1000 }[si[1]] ?? 1);
        else if (/'\s*INCH/i.test(a)) masse.add(25.4);
      }
      if (/PLANE_ANGLE_UNIT/.test(a) && /'\s*DEG/i.test(a)) grad = true;
    }
  }
  const flaechen = []; const kreise = [];
  for (const x of roh) {
    const l = lagen.get(x.lage);
    const punkt = l && punkte.get(l[0]);
    if (!punkt) continue;
    const r = (l[1] && richtungen.get(l[1])) || [0, 0, 1];
    const n = Math.hypot(...r) || 1;
    const achse = r.map((q) => q / n);
    if (x.art === 'kreis') kreise.push({ punkt, achse, radius: x.werte[0] });
    else flaechen.push({ art: x.art, punkt, achse, werte: x.werte });
  }
  return { flaechen, kreise, masse: masse.size ? [...masse] : [1], grad };
}

// Alles, was um die Achse läuft, als Profil in der Ebene (z entlang der Achse ab punkt, r Abstand):
// { elemente: Linien { zc, rc, dz, dr } und Kreise { zc, rc, radius }, kanten: [[z, r]] der Kreiskanten }
export function cadProfil(cad, achse, punkt, mass = 1) {
  const leer = { elemente: [], kanten: [] };
  if (!cad) return leer;
  const lage = (q) => { const d = sub(q.map((x) => x * mass), punkt); const z = dot(d, achse); return [z, Math.sqrt(Math.max(0, dot(d, d) - z * z))]; };
  const mittig = (r, z) => r <= 2e-3 + 1e-6 * Math.abs(z);
  const elemente = []; const kanten = [];
  for (const f of cad.flaechen) {
    const c = dot(f.achse, achse);
    const [z, r] = lage(f.punkt);
    if (f.art === 'kugel') { if (mittig(r, z)) elemente.push({ art: 'kreis', zc: z, rc: 0, radius: f.werte[0] * mass }); continue; }
    if (Math.abs(c) < 1 - 1e-9) continue;
    if (f.art === 'ebene') { elemente.push({ art: 'linie', zc: z, rc: 0, dz: 0, dr: 1 }); continue; }
    if (!mittig(r, z)) continue;
    if (f.art === 'zylinder') elemente.push({ art: 'linie', zc: 0, rc: f.werte[0] * mass, dz: 1, dr: 0 });
    else if (f.art === 'kegel') {
      const w = cad.grad ? (f.werte[1] * Math.PI) / 180 : f.werte[1];
      elemente.push({ art: 'linie', zc: z, rc: f.werte[0] * mass, dz: Math.cos(w), dr: Math.sign(c) * Math.sin(w) });
    } else elemente.push({ art: 'kreis', zc: z, rc: f.werte[0] * mass, radius: f.werte[1] * mass });
  }
  for (const k of cad.kreise) {
    if (Math.abs(dot(k.achse, achse)) < 1 - 1e-9) continue;
    const [z, r] = lage(k.punkt);
    if (mittig(r, z)) kanten.push([z, k.radius * mass]);
  }
  return { elemente, kanten };
}

// Genaue Achse aus dem CAD zu einer aus dem Netz ermittelten: { achse, punkt, mass } oder null. Gewählt wird die Lage, auf
// der die meisten Drehflächen sitzen.
export function cadAchse(cad, achse, punkt) {
  let best = null;
  for (const mass of cad?.masse ?? []) {
    const gruppen = [];
    for (const f of cad.flaechen) {
      if (f.art === 'ebene' || f.art === 'kugel') continue;
      const c = dot(f.achse, achse);
      if (Math.abs(c) < 1 - 2e-6) continue; // mehr als etwa 0,1° gekippt
      const p = f.punkt.map((x) => x * mass);
      const a = f.achse.map((x) => x * Math.sign(c));
      const quer = (q, p0, a0) => { const d = sub(q, p0); const z = dot(d, a0); return Math.sqrt(Math.max(0, dot(d, d) - z * z)); };
      if (quer(punkt, p, a) > 0.02) continue;
      const g = gruppen.find((x) => dot(x.achse, a) > 1 - 1e-12 && quer(p, x.punkt, x.achse) < 1e-4);
      if (g) g.n++; else gruppen.push({ achse: a, punkt: p, n: 1, mass });
    }
    for (const g of gruppen) if (!best || g.n > best.n) best = g;
  }
  if (!best) return null;
  // Bezugspunkt an derselben Stelle entlang der Achse lassen
  const z = dot(sub(punkt, best.punkt), best.achse);
  return { achse: best.achse, punkt: best.punkt.map((x, k) => x + z * best.achse[k]), mass: best.mass };
}
