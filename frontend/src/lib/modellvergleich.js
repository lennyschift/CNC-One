// Zwei 3D-Modelle (Revision A gegen B) geometrisch vergleichen. Die Netze kommen aus occt-import-js mit feiner, absoluter
// Vernetzung (siehe vergleichWorker.js). Jeder Netzpunkt liegt exakt auf der CAD-Fläche; gemessen wird sein Abstand zur
// Oberfläche des anderen Modells (in beide Richtungen). Die Sehnenabweichung der Vernetzung (Standard 0,001 mm) ist die
// Messunsicherheit; eine Änderung um 0,01 mm wird damit sicher erkannt. Ergebnis je CAD-Fläche: größte Abweichung.
// Ist das ganze Modell nur verschoben (anderer Nullpunkt), wird das erkannt und herausgerechnet. Reine Funktionen,
// getestet in modellvergleich.test.js.

// Dreiecke und Punkte aller Netze, mit der CAD-Fläche (global nummeriert) je Dreieck
export function aufbereiten(netze) {
  let anzahlDreiecke = 0;
  for (const n of netze) anzahlDreiecke += n.index.length / 3;
  const dreiecke = new Float64Array(anzahlDreiecke * 9);
  const flaecheVon = new Int32Array(anzahlDreiecke);
  const punkte = [];
  const punktFlaeche = [];
  let t = 0;
  let flaechenBasis = 0;
  const flaechen = [];
  for (const n of netze) {
    const ft = new Int32Array(n.index.length / 3).fill(-1);
    (n.flaechen ?? []).forEach(([a, b], f) => { for (let i = a; i <= b; i++) ft[i] = flaechenBasis + f; });
    const anzahl = Math.max(n.flaechen?.length ?? 0, 0);
    for (let f = 0; f < anzahl; f++) flaechen.push({ netz: netze.indexOf(n), nr: f });
    // Dreiecke ohne CAD-Fläche bekommen eine eigene „Fläche“ je Netz
    let rest = -1;
    for (let i = 0; i < n.index.length / 3; i++) {
      if (ft[i] < 0) {
        if (rest < 0) { rest = flaechen.length; flaechen.push({ netz: netze.indexOf(n), nr: -1 }); }
        ft[i] = rest;
      }
      for (let k = 0; k < 3; k++) {
        const v = n.index[3 * i + k];
        dreiecke[9 * t + 3 * k] = n.position[3 * v];
        dreiecke[9 * t + 3 * k + 1] = n.position[3 * v + 1];
        dreiecke[9 * t + 3 * k + 2] = n.position[3 * v + 2];
      }
      flaecheVon[t] = ft[i];
      t++;
    }
    // Punkte je Fläche (jeder Netzpunkt einmal je Fläche)
    const gesehen = new Map();
    for (let i = 0; i < n.index.length / 3; i++) {
      for (let k = 0; k < 3; k++) {
        const v = n.index[3 * i + k];
        const key = `${v}|${ft[i]}`;
        if (gesehen.has(key)) continue;
        gesehen.set(key, 1);
        punkte.push(n.position[3 * v], n.position[3 * v + 1], n.position[3 * v + 2]);
        punktFlaeche.push(ft[i]);
      }
    }
    flaechenBasis = flaechen.length;
  }
  return { dreiecke, flaecheVon, punkte: Float64Array.from(punkte), punktFlaeche: Int32Array.from(punktFlaeche), flaechen };
}

export function umriss(punkte) {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < punkte.length; i += 3) {
    for (let k = 0; k < 3; k++) {
      if (punkte[i + k] < min[k]) min[k] = punkte[i + k];
      if (punkte[i + k] > max[k]) max[k] = punkte[i + k];
    }
  }
  return { min, max, groesse: [0, 1, 2].map((k) => max[k] - min[k]) };
}

// Volumen eines geschlossenen Netzes (Summe der Tetraeder zum Ursprung)
export function volumen(dreiecke) {
  let v = 0;
  for (let i = 0; i < dreiecke.length; i += 9) {
    const [ax, ay, az, bx, by, bz, cx, cy, cz] = dreiecke.subarray(i, i + 9);
    v += ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx);
  }
  return Math.abs(v) / 6;
}

// Quadrat des Abstands Punkt–Dreieck (Ericson, Real-Time Collision Detection 5.1.5)
function abstand2(px, py, pz, d, i) {
  const ax = d[i], ay = d[i + 1], az = d[i + 2];
  const abx = d[i + 3] - ax, aby = d[i + 4] - ay, abz = d[i + 5] - az;
  const acx = d[i + 6] - ax, acy = d[i + 7] - ay, acz = d[i + 8] - az;
  const apx = px - ax, apy = py - ay, apz = pz - az;
  const d1 = abx * apx + aby * apy + abz * apz;
  const d2 = acx * apx + acy * apy + acz * apz;
  const q = (x, y, z) => (px - x) ** 2 + (py - y) ** 2 + (pz - z) ** 2;
  if (d1 <= 0 && d2 <= 0) return q(ax, ay, az);
  const bpx = px - d[i + 3], bpy = py - d[i + 4], bpz = pz - d[i + 5];
  const d3 = abx * bpx + aby * bpy + abz * bpz;
  const d4 = acx * bpx + acy * bpy + acz * bpz;
  if (d3 >= 0 && d4 <= d3) return q(d[i + 3], d[i + 4], d[i + 5]);
  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) { const v = d1 / (d1 - d3); return q(ax + v * abx, ay + v * aby, az + v * abz); }
  const cpx = px - d[i + 6], cpy = py - d[i + 7], cpz = pz - d[i + 8];
  const d5 = abx * cpx + aby * cpy + abz * cpz;
  const d6 = acx * cpx + acy * cpy + acz * cpz;
  if (d6 >= 0 && d5 <= d6) return q(d[i + 6], d[i + 7], d[i + 8]);
  const vb = d5 * d2 - d1 * d6;
  if (vb <= 0 && d2 >= 0 && d6 <= 0) { const w = d2 / (d2 - d6); return q(ax + w * acx, ay + w * acy, az + w * acz); }
  const va = d3 * d6 - d5 * d4;
  if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) {
    const w = (d4 - d3) / (d4 - d3 + (d5 - d6));
    return q(d[i + 3] + w * (d[i + 6] - d[i + 3]), d[i + 4] + w * (d[i + 7] - d[i + 4]), d[i + 5] + w * (d[i + 8] - d[i + 5]));
  }
  const nenner = 1 / (va + vb + vc);
  const v = vb * nenner;
  const w = vc * nenner;
  return q(ax + abx * v + acx * w, ay + aby * v + acy * w, az + abz * v + acz * w);
}

// Raster über die Dreiecke für schnelle Abstandsabfragen
function raster(dreiecke, zelle) {
  const zellen = new Map();
  const schluessel = (x, y, z) => `${x},${y},${z}`;
  for (let t = 0; t < dreiecke.length / 9; t++) {
    const i = 9 * t;
    let x0 = Infinity, y0 = Infinity, z0 = Infinity, x1 = -Infinity, y1 = -Infinity, z1 = -Infinity;
    for (let k = 0; k < 9; k += 3) {
      x0 = Math.min(x0, dreiecke[i + k]); x1 = Math.max(x1, dreiecke[i + k]);
      y0 = Math.min(y0, dreiecke[i + k + 1]); y1 = Math.max(y1, dreiecke[i + k + 1]);
      z0 = Math.min(z0, dreiecke[i + k + 2]); z1 = Math.max(z1, dreiecke[i + k + 2]);
    }
    for (let x = Math.floor(x0 / zelle); x <= Math.floor(x1 / zelle); x++) {
      for (let y = Math.floor(y0 / zelle); y <= Math.floor(y1 / zelle); y++) {
        for (let z = Math.floor(z0 / zelle); z <= Math.floor(z1 / zelle); z++) {
          const s = schluessel(x, y, z);
          const l = zellen.get(s);
          if (l) l.push(t); else zellen.set(s, [t]);
        }
      }
    }
  }
  return { zellen, zelle, schluessel };
}

// Abstand eines Punktes zur Oberfläche (höchstens grenze; weiter weg zählt als grenze)
function naechster(r, dreiecke, px, py, pz, grenze, besucht) {
  const { zellen, zelle, schluessel } = r;
  const cx = Math.floor(px / zelle), cy = Math.floor(py / zelle), cz = Math.floor(pz / zelle);
  let best = grenze * grenze;
  const ringe = Math.ceil(grenze / zelle) + 1;
  besucht.clear();
  for (let ring = 0; ring <= ringe; ring++) {
    for (let x = cx - ring; x <= cx + ring; x++) {
      for (let y = cy - ring; y <= cy + ring; y++) {
        for (let z = cz - ring; z <= cz + ring; z++) {
          if (Math.max(Math.abs(x - cx), Math.abs(y - cy), Math.abs(z - cz)) !== ring) continue;
          const l = zellen.get(schluessel(x, y, z));
          if (!l) continue;
          for (const t of l) {
            if (besucht.has(t)) continue;
            besucht.add(t);
            const d2 = abstand2(px, py, pz, dreiecke, 9 * t);
            if (d2 < best) best = d2;
          }
        }
      }
    }
    // weiter außen kann nichts Näheres liegen
    if (Math.sqrt(best) <= ring * zelle) break;
  }
  return Math.sqrt(best);
}

// Größte Abweichung je Fläche der Quelle zur Oberfläche des Ziels (Punkte der Quelle um verschiebung versetzt)
export function abweichungen(quelle, ziel, { grenze = 5, verschiebung = [0, 0, 0], toleranz = 0.003 } = {}) {
  const u = umriss(ziel.punkte);
  const diag = Math.hypot(...u.groesse) || 1;
  const zelle = Math.max(diag / 120, Math.cbrt((u.groesse[0] * u.groesse[1] * u.groesse[2] || diag ** 3) / Math.max(1, ziel.dreiecke.length / 9 / 4)), 1e-3);
  const r = raster(ziel.dreiecke, zelle);
  const jeFlaeche = new Float64Array(quelle.flaechen.length);
  const stelle = new Array(quelle.flaechen.length).fill(null);
  const punkteJe = new Uint32Array(quelle.flaechen.length);
  const darueberJe = new Uint32Array(quelle.flaechen.length);
  const besucht = new Set();
  let max = 0;
  for (let i = 0, p = 0; i < quelle.punkte.length; i += 3, p++) {
    const x = quelle.punkte[i] + verschiebung[0];
    const y = quelle.punkte[i + 1] + verschiebung[1];
    const z = quelle.punkte[i + 2] + verschiebung[2];
    const d = naechster(r, ziel.dreiecke, x, y, z, grenze, besucht);
    const f = quelle.punktFlaeche[p];
    punkteJe[f]++;
    if (d > toleranz) darueberJe[f]++;
    if (d > jeFlaeche[f]) { jeFlaeche[f] = d; stelle[f] = [x, y, z]; }
    if (d > max) max = d;
  }
  // Anteil der Punkte über der Toleranz: 1 = ganze Fläche verschoben/verändert; darunter wandert nur ein Rand mit (Nachbar
  // einer geänderten Fläche, z. B. Seitenfläche bei geänderter Höhe; ebene Flächen haben oft nur ihre Eckpunkte im Netz)
  const anteil = [...punkteJe].map((n, f) => (n ? darueberJe[f] / n : 0));
  return { jeFlaeche, stelle, anteil, max };
}

// Vergleich zweier aufbereiteter Modelle. toleranz: ab welcher Abweichung eine Fläche als geändert gilt.
export function modelleVergleichen(alt, neu, { toleranz = 0.003, grenze = 5, genauigkeit = 0.001 } = {}) {
  const ua = umriss(alt.punkte);
  const un = umriss(neu.punkte);
  const lauf = (v) => {
    const vorwaerts = abweichungen(neu, alt, { grenze, toleranz, verschiebung: v.map((x) => -x) });
    const rueckwaerts = abweichungen(alt, neu, { grenze, toleranz, verschiebung: v });
    return { v, vorwaerts, rueckwaerts, max: Math.max(vorwaerts.max, rueckwaerts.max) };
  };
  let r = lauf([0, 0, 0]);
  // anderer Nullpunkt? Gleich große Modelle an der unteren Ecke aufeinanderlegen und schauen, ob es dann passt
  const versatz = [0, 1, 2].map((k) => un.min[k] - ua.min[k]);
  if (r.max > toleranz && Math.hypot(...versatz) > toleranz) {
    const r2 = lauf(versatz);
    if (r2.max < r.max) r = r2;
  }
  const geaendert = (seite, erg, modell) => [...erg.jeFlaeche]
    .map((d, f) => ({ seite, flaeche: f, netz: modell.flaechen[f].netz, nr: modell.flaechen[f].nr, max: d, stelle: erg.stelle[f], anteil: erg.anteil[f], rand: erg.anteil[f] < 0.75 }))
    .filter((x) => x.max > toleranz)
    .sort((a, b) => a.rand - b.rand || b.max - a.max);
  const flaechenNeu = geaendert('neu', r.vorwaerts, neu);
  const flaechenAlt = geaendert('alt', r.rueckwaerts, alt);
  const rund = (x) => Math.round(x * 10000) / 10000;
  return {
    identisch: r.max <= toleranz,
    maxAbweichung: rund(Math.min(r.max, grenze)),
    ueberGrenze: r.max >= grenze,
    verschoben: Math.hypot(...r.v) > toleranz ? r.v.map(rund) : null,
    toleranz,
    genauigkeit,
    abmessungen: { alt: ua.groesse.map(rund), neu: un.groesse.map(rund) },
    volumen: { alt: rund(volumen(alt.dreiecke)), neu: rund(volumen(neu.dreiecke)) },
    flaechen: { alt: alt.flaechen.length, neu: neu.flaechen.length },
    geaendert: { neu: flaechenNeu, alt: flaechenAlt },
  };
}
