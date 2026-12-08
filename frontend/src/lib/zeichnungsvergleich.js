// Zwei Fassungen einer Zeichnung vergleichen (Revision A gegen B). Beide Seiten werden gleich groß gerastert (siehe
// zeichnungsvergleichPdf.js); hier liegen nur reine Rechenschritte auf Masken (1 = Strich), getestet in
// zeichnungsvergleich.test.js:
//   1. verschiebung(): die alte Seite auf die neue legen (Blatt beim Export leicht versetzt)
//   2. unterschied(): was nur in der alten (entfallen, rot) und nur in der neuen (neu, grün) steht, mit ein paar Pixeln
//      Spielraum gegen Kantenglättung
//   3. bereiche(): die Unterschiede zu Kästen zusammenfassen (eine Änderung = ein Kasten)
//   4. textAbgleich(): Texte (Maße, Toleranzen, Hinweise) beider Fassungen gegenüberstellen: „±0,1 → +0,04“
// Ein gleiches Nennmaß mit neuer Toleranz ist im 3D-Modell oft nicht zu sehen, in der Zeichnung aber schon.

// Maske aus RGBA-Pixeln: dunkel (auch farbige Linien) = Strich
export function tinte(rgba, breite, hoehe, schwelle = 180) {
  const m = new Uint8Array(breite * hoehe);
  for (let i = 0, p = 0; i < m.length; i++, p += 4) {
    if (rgba[p + 3] < 40) continue;
    const l = 0.299 * rgba[p] + 0.587 * rgba[p + 1] + 0.114 * rgba[p + 2];
    if (l < schwelle) m[i] = 1;
  }
  return m;
}

// Verkleinern um f (ein Strich im Block zählt)
function verkleinern(m, breite, hoehe, f) {
  const b = Math.ceil(breite / f);
  const h = Math.ceil(hoehe / f);
  const k = new Uint8Array(b * h);
  for (let y = 0; y < hoehe; y++) {
    const ky = ((y / f) | 0) * b;
    const zeile = y * breite;
    for (let x = 0; x < breite; x++) if (m[zeile + x]) k[ky + ((x / f) | 0)] = 1;
  }
  return { m: k, breite: b, hoehe: h };
}

// Strichpunkte einer Maske als Liste [x0, y0, x1, y1, …] (jeder schritt-te), damit das Ausrichten nur über Striche läuft
function punkteVon(m, breite, hoehe, schritt = 1) {
  const p = [];
  let k = 0;
  for (let y = 0; y < hoehe; y++) for (let x = 0; x < breite; x++) if (m[y * breite + x] && k++ % schritt === 0) p.push(x, y);
  return Int32Array.from(p);
}

// Übereinstimmung: wie viele Strichpunkte der alten Seite (um dx, dy verschoben) auf Strichen der neuen landen
function treffer(punkte, neu, breite, hoehe, dx, dy) {
  let n = 0;
  for (let i = 0; i < punkte.length; i += 2) {
    const nx = punkte[i] + dx;
    const ny = punkte[i + 1] + dy;
    if (nx >= 0 && ny >= 0 && nx < breite && ny < hoehe && neu[ny * breite + nx]) n++;
  }
  return n;
}

// Verschiebung { dx, dy } (in Pixeln), um die alte Seite auf die neue zu legen. Grob auf der verkleinerten Seite, dann fein.
export function verschiebung(alt, neu, breite, hoehe, { max = 60, f = 4 } = {}) {
  const a = verkleinern(alt, breite, hoehe, f);
  const n = verkleinern(neu, breite, hoehe, f);
  const g = Math.ceil(max / f);
  const grob = punkteVon(a.m, a.breite, a.hoehe, Math.max(1, Math.round(a.m.reduce((s, x) => s + x, 0) / 60000)));
  let best = { dx: 0, dy: 0, n: -1 };
  for (let dy = -g; dy <= g; dy++) {
    for (let dx = -g; dx <= g; dx++) {
      const t = treffer(grob, n.m, a.breite, a.hoehe, dx, dy);
      if (t > best.n || (t === best.n && Math.abs(dx) + Math.abs(dy) < Math.abs(best.dx) + Math.abs(best.dy))) best = { dx, dy, n: t };
    }
  }
  let fein = { dx: best.dx * f, dy: best.dy * f, n: -1 };
  const anzahl = alt.reduce((s, x) => s + x, 0);
  const fein1 = punkteVon(alt, breite, hoehe, Math.max(1, Math.round(anzahl / 150000)));
  for (let dy = best.dy * f - f; dy <= best.dy * f + f; dy++) {
    for (let dx = best.dx * f - f; dx <= best.dx * f + f; dx++) {
      const t = treffer(fein1, neu, breite, hoehe, dx, dy);
      if (t > fein.n || (t === fein.n && Math.abs(dx) + Math.abs(dy) < Math.abs(fein.dx) + Math.abs(fein.dy))) fein = { dx, dy, n: t };
    }
  }
  return { dx: fein.dx, dy: fein.dy };
}

// Maske um dx, dy verschieben (was hinausfällt, entfällt)
export function verschieben(m, breite, hoehe, dx, dy) {
  const z = new Uint8Array(breite * hoehe);
  for (let y = 0; y < hoehe; y++) {
    const ny = y + dy;
    if (ny < 0 || ny >= hoehe) continue;
    for (let x = 0; x < breite; x++) {
      const nx = x + dx;
      if (nx >= 0 && nx < breite && m[y * breite + x]) z[ny * breite + nx] = 1;
    }
  }
  return z;
}

// Maske um r Pixel verbreitern (Quadrat), getrennt nach Zeilen und Spalten
export function verbreitern(m, breite, hoehe, r) {
  if (r <= 0) return m;
  const zw = new Uint8Array(m.length);
  for (let y = 0; y < hoehe; y++) {
    const o = y * breite;
    let zaehl = 0;
    for (let x = -r; x < breite; x++) {
      if (x + r < breite && m[o + x + r]) zaehl++;
      if (x - r - 1 >= 0 && m[o + x - r - 1]) zaehl--;
      if (x >= 0 && zaehl > 0) zw[o + x] = 1;
    }
  }
  const z = new Uint8Array(m.length);
  for (let x = 0; x < breite; x++) {
    let zaehl = 0;
    for (let y = -r; y < hoehe; y++) {
      if (y + r < hoehe && zw[(y + r) * breite + x]) zaehl++;
      if (y - r - 1 >= 0 && zw[(y - r - 1) * breite + x]) zaehl--;
      if (y >= 0 && zaehl > 0) z[y * breite + x] = 1;
    }
  }
  return z;
}

// Unterschied der (schon verschobenen) alten und der neuen Maske: { entfallen, hinzu } (je eine Maske)
export function unterschied(alt, neu, breite, hoehe, toleranz = 2) {
  const altBreit = verbreitern(alt, breite, hoehe, toleranz);
  const neuBreit = verbreitern(neu, breite, hoehe, toleranz);
  const entfallen = new Uint8Array(alt.length);
  const hinzu = new Uint8Array(alt.length);
  for (let i = 0; i < alt.length; i++) {
    if (alt[i] && !neuBreit[i]) entfallen[i] = 1;
    if (neu[i] && !altBreit[i]) hinzu[i] = 1;
  }
  return { entfallen, hinzu };
}

// Unterschiede zu Kästen zusammenfassen: Raster aus Zellen, benachbarte Zellen (mit Abstand) gehören zusammen.
// Kästen mit weniger als minPixel Unterschied-Pixeln sind Rauschen. Ergebnis in Pixeln, von oben links nach unten rechts.
export function bereiche(masken, breite, hoehe, { zelle = 12, abstand = 2, minPixel = 8, rand = 6 } = {}) {
  const zb = Math.ceil(breite / zelle);
  const zh = Math.ceil(hoehe / zelle);
  const zahl = new Uint32Array(zb * zh);
  for (const m of masken) {
    for (let y = 0; y < hoehe; y++) {
      const zy = ((y / zelle) | 0) * zb;
      for (let x = 0; x < breite; x++) if (m[y * breite + x]) zahl[zy + ((x / zelle) | 0)]++;
    }
  }
  const marke = new Int32Array(zb * zh).fill(-1);
  const kaesten = [];
  for (let i = 0; i < zahl.length; i++) {
    if (!zahl[i] || marke[i] >= 0) continue;
    const k = { x0: zb, y0: zh, x1: 0, y1: 0, pixel: 0 };
    const stapel = [i];
    marke[i] = kaesten.length;
    while (stapel.length) {
      const j = stapel.pop();
      const cx = j % zb;
      const cy = (j / zb) | 0;
      k.x0 = Math.min(k.x0, cx); k.y0 = Math.min(k.y0, cy); k.x1 = Math.max(k.x1, cx); k.y1 = Math.max(k.y1, cy);
      k.pixel += zahl[j];
      for (let yy = Math.max(0, cy - abstand); yy <= Math.min(zh - 1, cy + abstand); yy++) {
        for (let xx = Math.max(0, cx - abstand); xx <= Math.min(zb - 1, cx + abstand); xx++) {
          const n = yy * zb + xx;
          if (zahl[n] && marke[n] < 0) { marke[n] = kaesten.length; stapel.push(n); }
        }
      }
    }
    kaesten.push(k);
  }
  return kaesten
    .filter((k) => k.pixel >= minPixel)
    .map((k) => {
      const x = Math.max(0, k.x0 * zelle - rand);
      const y = Math.max(0, k.y0 * zelle - rand);
      return { x, y, b: Math.min(breite, (k.x1 + 1) * zelle + rand) - x, h: Math.min(hoehe, (k.y1 + 1) * zelle + rand) - y, pixel: k.pixel };
    })
    .sort((a, b) => a.y - b.y || a.x - b.x);
}

// Pixel je Maske in einem Kasten (rot/grün-Anteil eines Bereichs)
export function pixelIn(m, breite, k) {
  let n = 0;
  for (let y = k.y; y < k.y + k.h; y++) for (let x = k.x; x < k.x + k.b; x++) if (m[y * breite + x]) n++;
  return n;
}

const norm = (t) => String(t ?? '').replace(/\s+/g, ' ').replace(/,/g, '.').trim();

// Texte beider Fassungen gegenüberstellen. Texte in Pixeln { text, x, y, b, h } (alt schon verschoben).
// Ergebnis: [{ art: 'geaendert' | 'neu' | 'entfallen', alt, neu, x, y, b, h }] (Lage in der neuen Seite)
export function textAbgleich(alt, neu, { naehe = 12 } = {}) {
  const mitte = (t) => [t.x + t.b / 2, t.y + t.h / 2];
  const abstand = (a, b) => {
    const [ax, ay] = mitte(a);
    const [bx, by] = mitte(b);
    return Math.hypot(ax - bx, ay - by);
  };
  const altFrei = alt.map((t) => ({ ...t, frei: true }));
  const neuFrei = neu.map((t) => ({ ...t, frei: true }));
  // gleich: gleicher Text an (fast) gleicher Stelle
  for (const n of neuFrei) {
    const a = altFrei.find((x) => x.frei && norm(x.text) === norm(n.text) && abstand(x, n) <= naehe);
    if (a) { a.frei = false; n.frei = false; }
  }
  const out = [];
  // geändert: anderer Text an derselben Stelle (Anfang oder Mitte nah beieinander)
  for (const n of neuFrei.filter((x) => x.frei)) {
    const kandidaten = altFrei.filter((x) => x.frei && (abstand(x, n) <= naehe * 2.5 || (Math.abs(x.x - n.x) <= naehe && Math.abs(x.y - n.y) <= naehe)));
    const a = kandidaten.sort((p, q) => abstand(p, n) - abstand(q, n))[0];
    if (a) {
      a.frei = false;
      n.frei = false;
      const x = Math.min(a.x, n.x);
      const y = Math.min(a.y, n.y);
      out.push({ art: 'geaendert', alt: a.text, neu: n.text, x, y, b: Math.max(a.x + a.b, n.x + n.b) - x, h: Math.max(a.y + a.h, n.y + n.h) - y });
    }
  }
  for (const n of neuFrei.filter((x) => x.frei)) out.push({ art: 'neu', alt: '', neu: n.text, x: n.x, y: n.y, b: n.b, h: n.h });
  for (const a of altFrei.filter((x) => x.frei)) out.push({ art: 'entfallen', alt: a.text, neu: '', x: a.x, y: a.y, b: a.b, h: a.h });
  return out;
}

const ueberlappt = (a, b, r = 0) => a.x - r < b.x + b.b && b.x - r < a.x + a.b && a.y - r < b.y + b.h && b.y - r < a.y + a.h;

// Textänderungen den Kästen zuordnen; Textänderungen ohne Kasten (reiner Textwechsel gleicher Breite) bekommen einen eigenen
export function zusammenfuehren(kaesten, texte, { rand = 8 } = {}) {
  const liste = kaesten.map((k) => ({ ...k, texte: [] }));
  for (const t of texte) {
    const k = liste.find((x) => ueberlappt(x, t, rand));
    if (k) k.texte.push(t);
    else liste.push({ x: t.x - rand, y: t.y - rand, b: t.b + 2 * rand, h: t.h + 2 * rand, pixel: 0, texte: [t] });
  }
  return liste.sort((a, b) => a.y - b.y || a.x - b.x);
}

// Liegt der Kasten (Mitte) in einem ausgeblendeten Bereich des Kunden? Zonen in Seitenanteilen { x, y, b, h } (0 bis 1)
export function ausgeblendet(k, zonen, breite, hoehe) {
  const mx = (k.x + k.b / 2) / breite;
  const my = (k.y + k.h / 2) / hoehe;
  return (zonen ?? []).some((z) => mx >= z.x && mx <= z.x + z.b && my >= z.y && my <= z.y + z.h);
}

// Kasten → Zone (Seitenanteile, etwas größer), zum Merken beim Kunden
export function alsZone(k, breite, hoehe, rand = 0.01) {
  const r = (v) => Math.round(v * 10000) / 10000;
  const x = Math.max(0, k.x / breite - rand);
  const y = Math.max(0, k.y / hoehe - rand);
  return { x: r(x), y: r(y), b: r(Math.min(1, (k.x + k.b) / breite + rand) - x), h: r(Math.min(1, (k.y + k.h) / hoehe + rand) - y) };
}
