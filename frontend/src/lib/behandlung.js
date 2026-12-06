// Behandlungen (Eloxieren, Hartcoatieren, Härten …) als Baum: Behandlung → Eigenschaften (Farbe, Schichtdicke, Härte …)
// → Werte. Jede Behandlung ist eine Fremdvergabe-Arbeitsgangart mit `eigenschaften` [{ name, werte }] und `schreibweisen`
// (wie sie auf Zeichnungen steht, z. B. „Eloxal“). Am Arbeitsgang stehen die gewählten Werte: eigenschaften { Farbe: … }.
// Lieferanten haben Leistungen: Behandlungen (mit Einschränkung je Eigenschaft) und Rohmaterial (ISO-Gruppen, Werkstoffe).

const klein = (s) => String(s ?? '').toLowerCase().replace(/\s+/g, ' ').trim();
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
// Begriff als eigenes Wort (Groß-/Kleinschreibung egal)
const enthaelt = (text, begriff) => {
  const b = klein(begriff);
  return b.length > 1 && new RegExp(`(^|[^\\p{L}\\p{N}])${esc(b)}(?=$|[^\\p{L}\\p{N}])`, 'u').test(klein(text));
};
// „natur (E6/EV1)“ → „natur“: Wert ohne Zusatz in Klammern
const kern = (w) => klein(w).replace(/\s*\(.*\)\s*$/, '');
// Zahl mit Einheit aus einem Wert, z. B. „20 µm“ → { zahl: 20, einheit: 'µm' }; Bereiche „58-62 HRC“ → erste Zahl
const EINHEIT = /(\d+(?:[.,]\d+)?)(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?\s*(µm|μm|um|my|hrc|hv|mm)\b/i;
const masz = (s) => {
  const m = String(s ?? '').match(EINHEIT);
  if (!m) return null;
  const e = m[2].toLowerCase();
  return { zahl: Number(m[1].replace(',', '.')), einheit: e === 'hrc' ? 'HRC' : e === 'hv' ? 'HV' : e === 'mm' ? 'mm' : 'µm' };
};

/** Behandlungen = Fremdvergabe-Arten (ohne Seriennummern-Art). */
export const behandlungen = (arten) => (arten ?? []).filter((a) => a.typ === 'fremd' && !a.serie);

/**
 * Behandlung im Text einer Zeichnung finden: „Eloxal schwarz 20µm“ → { art: 'Eloxieren', werte: { Farbe: 'schwarz',
 * Schichtdicke: '20 µm' } }. Gesucht wird nach Name und Schreibweisen (der längste Treffer gewinnt), dann je Eigenschaft
 * nach einem ihrer Werte im Text; Maße (µm, HRC, HV, mm) auch, wenn der genaue Wert nicht in der Liste steht.
 */
export function behandlungFinden(text, arten) {
  const t = String(text ?? '');
  if (!t.trim()) return null;
  let best = null;
  for (const a of behandlungen(arten)) {
    for (const begriff of [a.name, ...(a.schreibweisen ?? [])]) {
      if (enthaelt(t, begriff) && (!best || klein(begriff).length > best.laenge)) best = { a, laenge: klein(begriff).length };
    }
  }
  if (!best) return null;
  const werte = {};
  const imText = masz(t);
  for (const e of best.a.eigenschaften ?? []) {
    const treffer = (e.werte ?? []).filter((w) => !masz(w) && enthaelt(t, kern(w))).sort((x, y) => kern(y).length - kern(x).length)[0];
    if (treffer) { werte[e.name] = treffer; continue; }
    const mitMasz = (e.werte ?? []).filter((w) => masz(w));
    if (imText && mitMasz.length && mitMasz.some((w) => masz(w).einheit === imText.einheit)) {
      werte[e.name] = mitMasz.find((w) => masz(w).einheit === imText.einheit && masz(w).zahl === imText.zahl) ?? `${String(imText.zahl).replace('.', ',')} ${imText.einheit}`;
    }
  }
  return { art: best.a.name, werte };
}

export const behandlungText = (b) => (b ? [b.art, Object.values(b.werte ?? {}).join(', ')].filter(Boolean).join(': ') : '');

/**
 * Passt der Lieferant zu einem Bedarf? Bedarf: { art, werte: { Farbe: 'schwarz' } } (Behandlung) oder { werkstoff, iso }
 * (Rohmaterial). Eine Leistung schränkt je Eigenschaft ein (z. B. Farbe nur natur, schwarz); was sie nicht nennt, gilt
 * ganz. Ohne gepflegte Leistungen zählt das Freitextfeld „Leistung“, wenn es die Behandlung nennt. Liefert den Grund.
 */
export function lieferantPasst(l, bedarf) {
  const lst = l?.leistungen ?? {};
  if (bedarf?.werkstoff) {
    if ((lst.werkstoffe ?? []).includes(bedarf.werkstoff)) return bedarf.werkstoff;
    if (bedarf.iso && (lst.iso ?? []).includes(bedarf.iso)) return `ISO ${bedarf.iso}`;
    return '';
  }
  if (!bedarf?.art) return '';
  const gewaehlt = Object.entries(bedarf.werte ?? {}).filter(([, v]) => String(v ?? '').trim());
  const grund = [bedarf.art, gewaehlt.map(([, v]) => v).join(', ')].filter(Boolean).join(' ');
  for (const b of lst.behandlungen ?? []) {
    if (klein(b.art) !== klein(bedarf.art)) continue;
    const ok = gewaehlt.every(([k, v]) => !b.werte?.[k]?.length || b.werte[k].some((w) => kern(w) === kern(v)));
    if (ok) return grund;
  }
  const frei = l?.leistung ?? '';
  if (frei && enthaelt(frei, bedarf.art)) return `laut Leistung „${frei}“`;
  return '';
}

/** Je Lieferant die Gründe, warum er passt: { [id]: ['Eloxieren schwarz', …] } (nur passende, ohne Doppelte). */
export function lieferantenVorschlag(lieferanten, bedarfe) {
  const aus = {};
  for (const l of lieferanten ?? []) {
    const gruende = [...new Set((bedarfe ?? []).map((b) => lieferantPasst(l, b)).filter(Boolean))];
    if (gruende.length) aus[l.id] = gruende;
  }
  return aus;
}

/** Bedarf aus einem Arbeitsgang: Behandlung = Name des Arbeitsgangs, dazu die gewählten Eigenschaften. */
export const bedarfAusArbeitsgang = (ag) => ({ art: ag?.name ?? '', werte: { ...(ag?.eigenschaften ?? {}) } });
