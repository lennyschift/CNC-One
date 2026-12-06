// Gesetzliche Feiertage in Baden-Württemberg (Sitz der Firma) und Arbeitstage-Rechnung (Mo–Fr ohne Feiertage).

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

// Ostersonntag (Gauß/Meeus)
function ostern(j) {
  const a = j % 19, b = Math.floor(j / 100), c = j % 100, d = Math.floor(b / 4), e = b % 4;
  const f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  const monat = Math.floor((h + l - 7 * m + 114) / 31), tag = ((h + l - 7 * m + 114) % 31) + 1;
  return new Date(j, monat - 1, tag, 12);
}

const cache = {};
export function feiertage(j) {
  if (cache[j]) return cache[j];
  const o = ostern(j);
  const plus = (n) => { const d = new Date(o); d.setDate(d.getDate() + n); return iso(d); };
  const fest = ['01-01', '01-06', '05-01', '10-03', '11-01', '12-25', '12-26'].map((md) => `${j}-${md}`);
  return (cache[j] = new Set([...fest, plus(-2), plus(1), plus(39), plus(50), plus(60)]));
}

export function istArbeitstag(d) {
  const t = d.getDay();
  return t !== 0 && t !== 6 && !feiertage(d.getFullYear()).has(iso(d));
}

// `tage` Arbeitstage vor dem Datum (ISO); '' ohne gültiges Datum
export function arbeitstageVorher(isoDatum, tage) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(isoDatum ?? ''))) return '';
  const d = new Date(`${isoDatum}T12:00:00`);
  let n = 0;
  while (n < tage) { d.setDate(d.getDate() - 1); if (istArbeitstag(d)) n += 1; }
  return iso(d);
}
