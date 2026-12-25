// Spalten der Listen (ListenTabelle.vue): Reihenfolge, Filter je Spalte und Sortierung. Reine Funktionen (tabelle.test.js).
// Eine Spalte: { key, label, wert?: (x) => Sortierwert, filter?: (x) => Wert oder Liste von Werten, typ?: 'auswahl' | 'zahl' | 'datum' }
// Ein Spaltenfilter: { key, typ: 'auswahl', werte: [...], leer: true } | { key, typ: 'text', text } | { key, typ: 'zahl' | 'datum', von, bis, leer }

const DATUM = /^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}.*)?$/;
const vergleich = (a, b) => (typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'de', { numeric: true }));
const istLeer = (v) => v === null || v === undefined || v === '' || (typeof v === 'number' && Number.isNaN(v));

export const sortierWert = (sp, x) => (sp.wert ? sp.wert(x) : x[sp.key]);

// Werte einer Zeile, nach denen die Spalte filtert (ohne Leere, jeder nur einmal)
export function filterWerte(sp, x) {
  const v = sp.filter ? sp.filter(x) : sortierWert(sp, x);
  const l = (Array.isArray(v) ? v : [v]).filter((w) => !istLeer(w)).map((w) => (typeof w === 'boolean' ? (w ? 'ja' : 'nein') : typeof w === 'string' ? w.trim() : w)).filter((w) => w !== '');
  return [...new Set(l)];
}

export function spaltenTyp(sp, zeilen) {
  if (sp.typ) return sp.typ;
  const alle = zeilen.slice(0, 300).flatMap((x) => filterWerte(sp, x));
  if (alle.length && alle.every((v) => typeof v === 'number')) return 'zahl';
  if (alle.length && alle.every((v) => typeof v === 'string' && DATUM.test(v))) return 'datum';
  return 'auswahl';
}

// Auswahlliste einer Spalte: häufigste Werte zuerst, dann alphabetisch; `leer` = Zeilen ohne Wert
export function auswahlListe(sp, zeilen, gewaehlt = []) {
  const n = new Map(gewaehlt.map((w) => [w, 0]));
  let leer = 0;
  for (const x of zeilen) {
    const l = filterWerte(sp, x);
    if (!l.length) leer += 1;
    for (const w of l) n.set(w, (n.get(w) ?? 0) + 1);
  }
  return { leer, optionen: [...n].map(([wert, anzahl]) => ({ wert, anzahl })).sort((a, b) => b.anzahl - a.anzahl || vergleich(a.wert, b.wert)) };
}

const gesetzt = (v) => v !== null && v !== undefined && v !== '';
export function filterAktiv(f) {
  if (!f) return false;
  if (f.leer) return true;
  if (f.typ === 'auswahl') return f.werte?.length > 0;
  if (f.typ === 'text') return !!String(f.text ?? '').trim();
  return gesetzt(f.von) || gesetzt(f.bis);
}

export function passtSpalte(sp, x, f) {
  if (!filterAktiv(f)) return true;
  const w = filterWerte(sp, x);
  if (!w.length) return !!f.leer;
  if (f.typ === 'auswahl') return w.some((v) => (f.werte ?? []).includes(v));
  if (f.typ === 'text') { const q = String(f.text).trim().toLowerCase(); return w.some((v) => String(v).toLowerCase().includes(q)); }
  if (!gesetzt(f.von) && !gesetzt(f.bis)) return false; // nur „ohne Wert“ gewählt
  if (f.typ === 'datum') return w.some((v) => { const d = String(v).slice(0, 10); return (!f.von || d >= f.von) && (!f.bis || d <= f.bis); });
  return w.some((v) => (!gesetzt(f.von) || v >= Number(f.von)) && (!gesetzt(f.bis) || v <= Number(f.bis)));
}

// Zeilen nach allen Spaltenfiltern; `ausser`: Spalte, deren eigener Filter nicht zählt (für ihre Auswahlliste)
export function spaltenFiltern(spalten, zeilen, filter, ausser = '') {
  const l = (filter ?? []).filter((f) => f.key !== ausser && filterAktiv(f)).map((f) => [spalten.find((s) => s.key === f.key), f]).filter(([s]) => s);
  return l.length ? zeilen.filter((x) => l.every(([s, f]) => passtSpalte(s, x, f))) : zeilen;
}

// Sortieren: richtung 'auf' | 'ab', Zeilen ohne Wert immer ans Ende
export function spaltenSortieren(spalten, zeilen, s) {
  const sp = spalten.find((x) => x.key === s?.pfad);
  if (!sp) return zeilen;
  const r = s.richtung === 'ab' ? -1 : 1;
  return zeilen.map((x, i) => [sortierWert(sp, x), i, x])
    .sort(([a, i], [b, j]) => (istLeer(a) || istLeer(b) ? istLeer(a) - istLeer(b) : r * vergleich(a, b)) || i - j)
    .map(([, , x]) => x);
}

// Gespeicherte Reihenfolge anwenden. Spalten, die es dort noch nicht gibt (neue Version), kommen hinter ihren Vorgänger.
export function spaltenOrdnen(spalten, reihenfolge) {
  if (!reihenfolge?.length) return spalten;
  const keys = reihenfolge.filter((k, i) => spalten.some((s) => s.key === k) && reihenfolge.indexOf(k) === i);
  spalten.forEach((s, i) => {
    if (keys.includes(s.key)) return;
    keys.splice(i ? keys.indexOf(spalten[i - 1].key) + 1 : 0, 0, s.key);
  });
  return keys.map((k) => spalten.find((s) => s.key === k));
}

// Spalte `key` vor oder hinter `ziel` schieben
export function verschieben(keys, key, ziel, dahinter = false) {
  if (key === ziel || !keys.includes(key) || !keys.includes(ziel)) return keys;
  const l = keys.filter((k) => k !== key);
  l.splice(l.indexOf(ziel) + (dahinter ? 1 : 0), 0, key);
  return l;
}

const de = (d) => d.split('-').reverse().join('.');
export function filterText(sp, f) {
  const teile = [];
  if (f.typ === 'auswahl' && f.werte?.length) teile.push(f.werte.length > 3 ? `${f.werte.slice(0, 3).join(', ')} +${f.werte.length - 3}` : f.werte.join(', '));
  if (f.typ === 'text' && f.text) teile.push(`enthält „${f.text}“`);
  if (f.typ === 'datum' || f.typ === 'zahl') {
    const t = (v) => (f.typ === 'datum' ? de(v) : Number(v).toLocaleString('de-DE'));
    const von = gesetzt(f.von) ? `ab ${t(f.von)}` : '';
    const bis = gesetzt(f.bis) ? `bis ${t(f.bis)}` : '';
    if (von || bis) teile.push([von, bis].filter(Boolean).join(' '));
  }
  if (f.leer) teile.push('ohne Angabe');
  return `${sp.label}: ${teile.join(' oder ')}`;
}
