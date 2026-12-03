// Rechenhilfen für die Diagramme der Startseite (ohne Vue, testbar): runde Achsenschritte, Stapel, Ringsegmente, Zahlen.

/** Schöne Achsenteilung von 0 (bzw. Minimum < 0) bis max: { min, max, schritte: [..] }. */
export function achse(minWert, maxWert, ziel = 5) {
  let lo = Math.min(0, minWert || 0);
  let hi = Math.max(0, maxWert || 0);
  if (hi === lo) hi = lo + 1;
  const roh = (hi - lo) / ziel;
  const p = 10 ** Math.floor(Math.log10(roh));
  const schritt = [1, 2, 2.5, 5, 10].map((f) => f * p).find((s) => s >= roh) ?? 10 * p;
  lo = Math.floor(lo / schritt) * schritt;
  hi = Math.ceil(hi / schritt) * schritt;
  const schritte = [];
  for (let v = lo; v <= hi + schritt / 2; v += schritt) schritte.push(Math.round(v * 1e6) / 1e6);
  return { min: lo, max: hi, schritte };
}

/** Gestapelt: je x-Index die Segmente [{ reihe, von, bis, wert }]; negative Werte stapeln nach unten. */
export function stapeln(reihen) {
  const n = reihen[0]?.werte.length ?? 0;
  return Array.from({ length: n }, (_, i) => {
    let plus = 0;
    let minus = 0;
    return reihen.map((r, k) => {
      const w = Number(r.werte[i]) || 0;
      if (w >= 0) { const s = { reihe: k, von: plus, bis: plus + w, wert: w }; plus += w; return s; }
      const s = { reihe: k, von: minus + w, bis: minus, wert: w }; minus += w; return s;
    });
  });
}

/** Grenzen der y-Achse für die Darstellung (gestapelt: Summen je x). */
export function wertebereich(reihen, gestapelt) {
  if (!reihen.length) return [0, 0];
  if (gestapelt) {
    const st = stapeln(reihen);
    return [Math.min(0, ...st.flat().map((s) => s.von)), Math.max(0, ...st.flat().map((s) => s.bis))];
  }
  const alle = reihen.flatMap((r) => r.werte.map(Number));
  return [Math.min(0, ...alle), Math.max(0, ...alle)];
}

/** Ringsegmente: [{ index, anteil, start, ende }] in Bogenmaß ab 12 Uhr; negative/Null-Werte zählen nicht. */
export function ring(werte) {
  const pos = werte.map((w) => Math.max(0, Number(w) || 0));
  const summe = pos.reduce((a, b) => a + b, 0);
  if (!summe) return [];
  let a = -Math.PI / 2;
  return pos.map((w, index) => {
    const anteil = w / summe;
    const s = { index, anteil, start: a, ende: a + anteil * 2 * Math.PI };
    a = s.ende;
    return s;
  }).filter((s) => s.anteil > 0);
}

/** SVG-Pfad eines Ringsegments (außen r, innen ri). */
export function ringPfad(cx, cy, r, ri, start, ende) {
  const gross = ende - start > Math.PI ? 1 : 0;
  if (ende - start >= 2 * Math.PI - 1e-6) ende = start + 2 * Math.PI - 1e-4;
  const p = (rad, w) => `${(cx + rad * Math.cos(w)).toFixed(2)} ${(cy + rad * Math.sin(w)).toFixed(2)}`;
  return `M${p(r, start)} A${r} ${r} 0 ${gross} 1 ${p(r, ende)} L${p(ri, ende)} A${ri} ${ri} 0 ${gross} 0 ${p(ri, start)} Z`;
}

/** Säule mit 4 px Rundung am Datenende (oben bei positiv, unten bei negativ), Grundlinie eckig. */
export function saeulenPfad(x, y0, y1, breite, rund = 4) {
  const oben = Math.min(y0, y1);
  const unten = Math.max(y0, y1);
  const h = unten - oben;
  if (h <= 0.5) return '';
  const r = Math.min(rund, breite / 2, h);
  if (y1 <= y0) return `M${x} ${unten} V${oben + r} Q${x} ${oben} ${x + r} ${oben} H${x + breite - r} Q${x + breite} ${oben} ${x + breite} ${oben + r} V${unten} Z`;
  return `M${x} ${oben} V${unten - r} Q${x} ${unten} ${x + r} ${unten} H${x + breite - r} Q${x + breite} ${unten} ${x + breite} ${unten - r} V${oben} Z`;
}

/** Balken quer mit Rundung am rechten Datenende. */
export function balkenPfad(x0, x1, y, hoehe, rund = 4) {
  const l = Math.min(x0, x1);
  const rgt = Math.max(x0, x1);
  const w = rgt - l;
  if (w <= 0.5) return '';
  const r = Math.min(rund, hoehe / 2, w);
  if (x1 >= x0) return `M${l} ${y} H${rgt - r} Q${rgt} ${y} ${rgt} ${y + r} V${y + hoehe - r} Q${rgt} ${y + hoehe} ${rgt - r} ${y + hoehe} H${l} Z`;
  return `M${rgt} ${y} H${l + r} Q${l} ${y} ${l} ${y + r} V${y + hoehe - r} Q${l} ${y + hoehe} ${l + r} ${y + hoehe} H${rgt} Z`;
}

const kompaktFmt = new Intl.NumberFormat('de-DE', { notation: 'compact', maximumFractionDigits: 1 });
const zahlFmt = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 2 });
const eurFmt = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR' });

/** Wert als Text: kurz (Achse) oder voll (Hinweis, Tabelle); geld → €, sonst Einheit. */
export function wertText(v, { geld = false, einheit = '', kurz = false } = {}) {
  const n = Number(v) || 0;
  if (geld) return kurz ? `${kompaktFmt.format(n)} €` : eurFmt.format(n);
  const t = kurz && Math.abs(n) >= 10000 ? kompaktFmt.format(n) : zahlFmt.format(n);
  return einheit ? `${t} ${einheit}` : t;
}

/** Jede wievielte x-Beschriftung passt (Platz je Beschriftung in px). */
export function beschriftungsSchritt(anzahl, breite, platz = 56) {
  if (!anzahl) return 1;
  return Math.max(1, Math.ceil(anzahl / Math.max(1, Math.floor(breite / platz))));
}
