// Drehkontur zum Programmieren: Punkte mit X (immer Durchmesser) und Z ab wählbarem Nullpunkt, Maßbild, Ausgabe als DXF
// (für TURN PLUS) und als Konturbeschreibung in DIN PLUS (HEIDENHAIN CNC PILOT). Grundlage ist drehprofil() aus
// lib/drehkontur.js. Ohne Vue und ohne DOM.
const weg = (p, q) => Math.hypot(q[0] - p[0], q[1] - p[1]);
const rund = (x, n = 4) => { const y = Math.round(x * 10 ** n) / 10 ** n; return y === 0 ? 0 : y; };

// profil: aus drehprofil(). gedreht: zweite Aufspannung (Teil umgedreht, linke Seite liegt rechts). nullZ: Lage des
// Nullpunkts vom rechten Ende aus (0 = rechte Planfläche, negativ = weiter links).
// Liefert { punkte: [{ nr, x, z, cad, angenaehert }], elemente: [{ von, bis: Punkt-Nr., art, … }], laenge, dMax }.
// Reihenfolge: rechte Stirnseite an der Achse bzw. Bohrung beginnend, außen herum nach links, innen zurück.
export function programmKontur(profil, { gedreht = false, nullZ = 0 } = {}) {
  const leer = { punkte: [], elemente: [], laenge: 0, dMax: 0 };
  if (!profil?.zuege?.length) return leer;
  // Der äußere Umriss; geschlossene Hohlräume innen sind nicht drehbar
  const umfang = (z) => z.punkte.slice(1).reduce((s, q, i) => s + weg(z.punkte[i], q), 0);
  const zug = profil.zuege.reduce((b, z, i) => (umfang(z) > umfang(profil.zuege[b]) ? i : b), 0);
  let el = profil.elemente.filter((e) => e.zug === zug).map((e) => ({ ...e }));
  if (el.length < 2) return leer;
  // Stück auf der Achse ergänzen, damit der Umriss geschlossen ist
  const ganz = [];
  el.forEach((e, i) => { ganz.push(e); const n = el[(i + 1) % el.length]; if (weg(e.bis, n.von) > 1e-6) ganz.push({ art: 'Linie', von: e.bis, bis: n.von, genau: true, achse: true }); });
  // Enden aus der Kontur, nicht aus dem Netz (dort fehlen Bruchteile von Tausendsteln)
  const enden = ganz.flatMap((e) => [e.von[0], e.bis[0]]);
  const ende = gedreht ? Math.min(...enden) : Math.max(...enden);
  const lage = ([z, r]) => [gedreht ? ende - z : z - ende, r]; // Z ab rechtem Ende
  el = ganz.map((e) => ({ ...e, von: lage(e.von), bis: lage(e.bis), mitte: e.mitte ? lage(e.mitte) : undefined, bahn: e.punkte?.map(lage) }));
  // gegen den Uhrzeigersinn (Z nach rechts, X nach oben): rechts hoch, außen nach links
  const flaeche = el.reduce((s, e) => { const b = e.bahn ?? [e.von, e.bis]; for (let i = 1; i < b.length; i++) s += b[i - 1][0] * b[i][1] - b[i][0] * b[i - 1][1]; return s; }, 0);
  if (flaeche < 0) {
    // cadEcke gehört zum Ende eines Elements; beim Umdrehen wird daraus das Ende des vorherigen
    const ecken = el.map((e) => e.cadEcke);
    el = el.map((e, i) => ({ ...e, von: e.bis, bis: e.von, bahn: e.bahn ? [...e.bahn].reverse() : undefined, cadEcke: ecken[(i - 1 + el.length) % el.length] })).reverse();
  }
  // Start: am rechten Ende die Stelle, die der Achse am nächsten ist
  const rechts = Math.max(...el.map((e) => e.von[0]));
  let start = 0;
  el.forEach((e, i) => { if (e.von[0] >= rechts - 1e-3 && (el[start].von[0] < rechts - 1e-3 || e.von[1] < el[start].von[1] - 1e-9)) start = i; });
  el = [...el.slice(start), ...el.slice(0, start)];
  // Innenkontur beginnt nach der linken Planfläche
  const links = Math.min(...el.map((e) => e.von[0]));
  let letzteLinks = 0;
  el.forEach((e, i) => { if (e.bis[0] <= links + 1e-3) letzteLinks = i; });
  const punkte = el.map((e, i) => ({ nr: i + 1, z: rund(e.von[0] - nullZ), r: e.von[1], x: rund(2 * e.von[1]), cad: !!el[(i - 1 + el.length) % el.length].cadEcke, angenaehert: false, innen: i > letzteLinks || (i === 0 && letzteLinks < el.length - 1 && !el[el.length - 1].achse) }));
  const elemente = el.map((e, i) => {
    const a = punkte[i]; const b = punkte[(i + 1) % punkte.length];
    if (e.genau === false) { a.angenaehert = true; b.angenaehert = true; }
    const dz = b.z - a.z; const dr = b.r - a.r;
    const x = { nr: i + 1, von: a.nr, bis: b.nr, art: e.art, genau: e.genau !== false, cad: !!e.cad, achse: !!e.achse, verdeckt: !!e.verdeckt, innen: i > letzteLinks, laenge: Math.hypot(dz, dr), dz, dr, bahn: (e.bahn ?? [e.von, e.bis]).map(([z, r]) => [z - nullZ, r]) };
    if (e.art === 'Bogen') {
      const mz = e.mitte[0] - nullZ; const mr = e.mitte[1];
      // Drehsinn aus der Bahn (nicht nur aus den Enden): links herum = gegen den Uhrzeigersinn
      const m = x.bahn[Math.floor(x.bahn.length / 2)];
      const kreuz = (a.z - mz) * (m[1] - mr) - (a.r - mr) * (m[0] - mz);
      return { ...x, radius: e.radius, mz, mr, links: kreuz > 0, i: mr - a.r, k: mz - a.z };
    }
    return { ...x, form: Math.abs(dr) < 5e-4 ? 'laengs' : Math.abs(dz) < 5e-4 ? 'plan' : 'schraeg', winkel: (Math.atan2(Math.abs(dr), Math.abs(dz)) * 180) / Math.PI };
  });
  return { punkte, elemente, laenge: profil.zMax - profil.zMin, dMax: 2 * profil.rMax };
}

// Auswahl für die Ausgabe: 'alles' (geschlossen), 'aussen' oder 'innen' (jeweils ohne die Achse)
export function auswahl(kontur, teil = 'alles') {
  if (teil === 'alles') return kontur.elemente;
  return kontur.elemente.filter((e) => !e.achse && e.innen === (teil === 'innen'));
}

const nr = (x) => String(rund(x, 4)); // Punkt als Dezimalzeichen, keine überflüssigen Nullen

// DXF (R12, nur LINE und ARC auf einer Ebene): waagerecht Z, senkrecht der Radius, Kontur über der Drehmitte, Maßstab 1:1
export function alsDxf(kontur, teil = 'alles', ebene = 'KONTUR') {
  const p = (z, r) => [rund(z, 6), rund(r, 6)];
  const z = ['0', 'SECTION', '2', 'HEADER', '9', '$ACADVER', '1', 'AC1009', '0', 'ENDSEC', '0', 'SECTION', '2', 'TABLES', '0', 'TABLE', '2', 'LAYER', '70', '1', '0', 'LAYER', '2', ebene, '70', '0', '62', '7', '6', 'CONTINUOUS', '0', 'ENDTAB', '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES'];
  const pt = (n) => kontur.punkte[n - 1];
  for (const e of auswahl(kontur, teil)) {
    const a = pt(e.von); const b = pt(e.bis);
    if (e.art === 'Bogen') {
      // DXF-Bögen laufen immer gegen den Uhrzeigersinn
      const w = (q) => { const g = (Math.atan2(q.r - e.mr, q.z - e.mz) * 180) / Math.PI; return rund(g < 0 ? g + 360 : g, 7); };
      const [von, bis] = e.links ? [w(a), w(b)] : [w(b), w(a)];
      const [mz, mr] = p(e.mz, e.mr);
      z.push('0', 'ARC', '8', ebene, '10', `${mz}`, '20', `${mr}`, '30', '0', '40', `${rund(e.radius, 6)}`, '50', `${von}`, '51', `${bis}`);
    } else {
      const [az, ar] = p(a.z, a.r); const [bz, br] = p(b.z, b.r);
      z.push('0', 'LINE', '8', ebene, '10', `${az}`, '20', `${ar}`, '30', '0', '11', `${bz}`, '21', `${br}`, '31', '0');
    }
  }
  z.push('0', 'ENDSEC', '0', 'EOF');
  return `${z.join('\r\n')}\r\n`;
}

// Konturbeschreibung in DIN PLUS: G0 Startpunkt, G1 Strecke, G2/G3 Bogen (G2 im Uhrzeigersinn). X als Durchmesser,
// I und K vom Startpunkt des Bogens zur Mitte, I als Radiusmaß.
export function alsDinPlus(kontur, teil = 'alles') {
  const el = auswahl(kontur, teil);
  if (!el.length) return '';
  const pt = (n) => kontur.punkte[n - 1];
  const s = pt(el[0].von);
  const zeilen = [`G0 X${nr(s.x)} Z${nr(s.z)}`];
  for (const e of el) {
    const a = pt(e.von); const b = pt(e.bis);
    if (e.art === 'Bogen') zeilen.push(`${e.links ? 'G3' : 'G2'} X${nr(b.x)} Z${nr(b.z)} I${nr(e.i)} K${nr(e.k)}`);
    else zeilen.push(`G1${nr(b.x) !== nr(a.x) ? ` X${nr(b.x)}` : ''}${nr(b.z) !== nr(a.z) ? ` Z${nr(b.z)}` : ''}`);
  }
  return zeilen.filter((x) => x !== 'G1').map((x, i) => `N${i + 1} ${x}`).join('\r\n');
}

// Beschriftungen an einer Seite so verschieben, dass sie sich nicht überdecken: werte aufsteigend, Mindestabstand
export function verteilen(werte, abstand) {
  const gruppen = [];
  for (const w of werte) {
    gruppen.push({ n: 1, summe: w });
    for (;;) {
      const g = gruppen[gruppen.length - 1]; const v = gruppen[gruppen.length - 2];
      if (!v || v.summe / v.n + ((v.n + g.n) / 2) * abstand <= g.summe / g.n) break;
      gruppen.pop(); v.n += g.n; v.summe += g.summe;
    }
  }
  return gruppen.flatMap((g) => Array.from({ length: g.n }, (_, i) => g.summe / g.n + (i - (g.n - 1) / 2) * abstand));
}

// Text eines Abschnitts für Tabelle und Maßbild
export function elementText(e, zahl) {
  if (e.achse) return 'Drehmitte';
  if (!e.genau) return 'angenähert (keine Drehfläche)';
  if (e.art === 'Bogen') return `R${zahl(e.radius, 3)}`;
  if (e.form === 'laengs') return `längs ${zahl(Math.abs(e.dz), 3)}`;
  if (e.form === 'plan') return `plan ${zahl(Math.abs(e.dr), 3)}`;
  return `${zahl(e.winkel, 3)}° · ${zahl(Math.abs(e.dz), 3)} lang`;
}

// Maßbild als einfache Zeichenbefehle in Bildpunkten (gleich für Bildschirm und Druck):
// { linien: [{ pfad, art }], texte: [{ x, y, t, art, dreh, anker, punkt }], punkte: [{ x, y, nr }], elemente: [{ nr, pfad }] }
// lage: { k: Bildpunkte je mm, z: Bildpunkt von Z0, y: Bildpunkt der Drehmitte }
export function massbild(kontur, lage, { masse = 'alle', gewaehlt = [], nummern = true, formen = true, zahl }) {
  const X = (z) => lage.z + z * lage.k; const Y = (r) => lage.y - r * lage.k;
  const pfad = (b, spiegel) => b.map(([z, r], i) => `${i ? 'L' : 'M'}${X(z).toFixed(2)} ${Y(spiegel ? -r : r).toFixed(2)}`).join('');
  const aus = { linien: [], texte: [], punkte: [], elemente: [], schnitt: '' };
  if (!kontur.punkte.length) return aus;
  const zs = kontur.punkte.map((p) => p.z); const zl = Math.min(...zs); const zr = Math.max(...zs); const rMax = kontur.dMax / 2;
  const umriss = kontur.elemente.flatMap((e, i) => (i ? e.bahn.slice(1) : e.bahn));
  aus.schnitt = `${pfad(umriss)}Z`;
  aus.schnittUnten = `${pfad(umriss, true)}Z`;
  aus.elemente = kontur.elemente.map((e) => ({ nr: e.nr, pfad: pfad(e.bahn), art: e.achse ? 'achse' : !e.genau ? 'angenaehert' : e.verdeckt ? 'hinterschnitt' : 'exakt' }));
  aus.linien.push({ art: 'mitte', pfad: `M${X(zl) - 22} ${Y(0)}L${X(zr) + 22} ${Y(0)}` });

  const zeigen = masse === 'keine' ? [] : masse === 'gewaehlt' ? kontur.punkte.filter((p) => gewaehlt.includes(p.nr)) : kontur.punkte;
  const gleiche = (liste, wert) => { const m = new Map(); for (const p of liste) { const s = wert(p).toFixed(3); const d = m.get(s); if (!d || (Math.abs(p.r) > Math.abs(d.r))) m.set(s, p); } return [...m.values()]; };
  // Z: steigende Bemaßung über dem Teil, Hilfslinie vom höchsten Punkt nach oben
  const oben = Y(rMax) - 26;
  const zp = gleiche(zeigen, (p) => p.z).sort((a, b) => a.z - b.z);
  verteilen(zp.map((p) => X(p.z)), 15).forEach((x, i) => {
    const p = zp[i];
    aus.linien.push({ art: 'hilf', pfad: `M${X(p.z)} ${Y(p.r) - 3}L${X(p.z)} ${oben + 10}L${x} ${oben - 6}L${x} ${oben - 12}` });
    aus.texte.push({ art: 'mass', x: x + 4, y: oben - 15, t: `Z${zahl(p.z, 3)}`, dreh: -90, anker: 'start', punkt: p.nr });
  });
  // X als Durchmesser: außen rechts, innen links
  for (const innen of [false, true]) {
    const xp = gleiche(zeigen.filter((p) => p.innen === innen && p.r > 1e-6), (p) => p.x).sort((a, b) => b.r - a.r);
    const kante = innen ? X(zl) - 26 : X(zr) + 26; const s = innen ? -1 : 1;
    verteilen(xp.map((p) => Y(p.r)), 14).forEach((y, i) => {
      const p = xp[i];
      aus.linien.push({ art: 'hilf', pfad: `M${X(p.z) + 3 * s} ${Y(p.r)}L${kante - 10 * s} ${Y(p.r)}L${kante + 6 * s} ${y}L${kante + 12 * s} ${y}` });
      aus.texte.push({ art: 'mass', x: kante + 15 * s, y: y + 4, t: `⌀${zahl(p.x, 3)}`, anker: innen ? 'end' : 'start', punkt: p.nr });
    });
  }
  // Radien und Schrägen am Element, auf der Materialseite
  if (formen) {
    for (const e of kontur.elemente) {
      if (!e.genau || e.achse || (e.art !== 'Bogen' && e.form !== 'schraeg')) continue;
      const m = e.art === 'Bogen' ? e.bahn[Math.floor(e.bahn.length / 2)] : [(e.bahn[0][0] + e.bahn[1][0]) / 2, (e.bahn[0][1] + e.bahn[1][1]) / 2];
      const l = Math.hypot(e.dz, e.dr) || 1; // Umlauf gegen den Uhrzeigersinn: Material liegt links
      const n = [-e.dr / l, e.dz / l];
      aus.texte.push({ art: 'form', x: X(m[0]) + 15 * n[0], y: Y(m[1]) - 13 * n[1] + 3, t: e.art === 'Bogen' ? `R${zahl(e.radius, 2)}` : `${zahl(e.winkel, 1)}°`, anker: 'middle', element: e.nr });
    }
  }
  kontur.punkte.forEach((p) => {
    aus.punkte.push({ x: X(p.z), y: Y(p.r), nr: p.nr, angenaehert: p.angenaehert });
    if (!nummern) return;
    // Nummer außerhalb des Materials: von den beiden Nachbarn weg
    const e1 = kontur.elemente[(p.nr - 2 + kontur.punkte.length) % kontur.punkte.length]; const e2 = kontur.elemente[p.nr - 1];
    const n = [e1, e2].map((e) => { const l = Math.hypot(e.dz, e.dr) || 1; return [e.dr / l, -e.dz / l]; });
    let v = [n[0][0] + n[1][0], n[0][1] + n[1][1]]; const l = Math.hypot(...v) || 1; v = v.map((q) => q / l);
    aus.texte.push({ art: 'nr', x: X(p.z) + 10 * v[0], y: Y(p.r) - 10 * v[1] + 3, t: String(p.nr), anker: 'middle', punkt: p.nr });
  });
  // Nullpunkt
  aus.null = { x: X(0), y: Y(0) };
  return aus;
}

// Passende Lage für eine Fläche von b × h Bildpunkten; Platz für die Maße rundherum
export function einpassen(kontur, b, h) {
  const zs = kontur.punkte.map((p) => p.z); const zl = Math.min(...zs); const zr = Math.max(...zs);
  const rand = { links: 95, rechts: 105, oben: 105, unten: 24 };
  const k = Math.max(0.01, Math.min((b - rand.links - rand.rechts) / Math.max(zr - zl, 1e-6), (h - rand.oben - rand.unten) / Math.max(kontur.dMax, 1e-6)));
  const breite = (zr - zl) * k; const hoehe = kontur.dMax * k;
  return { k, z: rand.links + (b - rand.links - rand.rechts - breite) / 2 - zl * k, y: rand.oben + (h - rand.oben - rand.unten - hoehe) / 2 + hoehe / 2 };
}
