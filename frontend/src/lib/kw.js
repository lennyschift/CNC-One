// Kalenderwochen nach ISO 8601 (wie in Deutschland üblich): Die Woche beginnt am Montag, KW 1 ist die Woche mit dem
// ersten Donnerstag des Jahres. Datumswerte sind überall ISO-Texte „JJJJ-MM-TT“ (wie im Server), ohne Zeitzone.

const TAG = 864e5;
const WOCHENTAGE = ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa']; // fest, unabhängig von der Laufzeitumgebung
const zwei = (n) => String(n).padStart(2, '0');

/** ISO-Text → Date (lokal, 0 Uhr) oder null. */
export function alsDatum(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
  if (!m) return null;
  const d = new Date(+m[1], +m[2] - 1, +m[3]);
  return d.getMonth() === +m[2] - 1 ? d : null;
}

/** Date → ISO-Text. */
export const alsIso = (d) => `${d.getFullYear()}-${zwei(d.getMonth() + 1)}-${zwei(d.getDate())}`;

/** { jahr, kw } zu einem Datum (Date oder ISO-Text); das Jahr der KW kann vom Kalenderjahr abweichen (29.12. → KW 1). */
export function isoWoche(datum) {
  const d = typeof datum === 'string' ? alsDatum(datum) : datum;
  if (!d) return null;
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const wt = t.getUTCDay() || 7; // Mo = 1 … So = 7
  t.setUTCDate(t.getUTCDate() + 4 - wt); // Donnerstag derselben Woche
  const jahr = t.getUTCFullYear();
  const kw = Math.ceil(((t - Date.UTC(jahr, 0, 1)) / TAG + 1) / 7);
  return { jahr, kw };
}

/** Anzahl Kalenderwochen eines Jahres (52 oder 53). */
export const wochenImJahr = (jahr) => isoWoche(new Date(jahr, 11, 28)).kw;

/** Montag einer KW als ISO-Text (oder null bei ungültiger KW). */
export function montagDerKw(jahr, kw) {
  if (!jahr || kw < 1 || kw > wochenImJahr(jahr)) return null;
  const vierter = new Date(jahr, 0, 4); // liegt immer in KW 1
  const montag = new Date(jahr, 0, 4 - ((vierter.getDay() || 7) - 1) + (kw - 1) * 7);
  return alsIso(montag);
}

/** „KW 49“ (mit Jahr, wenn es vom Bezugsjahr abweicht: „KW 1/2027“). */
export function kwText(iso, bezugsjahr = new Date().getFullYear()) {
  const w = isoWoche(iso);
  if (!w) return '';
  return w.jahr === bezugsjahr ? `KW ${w.kw}` : `KW ${w.kw}/${w.jahr}`;
}

/** „30.11.2026“ */
export function datumText(iso) {
  const d = alsDatum(iso);
  return d ? `${zwei(d.getDate())}.${zwei(d.getMonth() + 1)}.${d.getFullYear()}` : '';
}

/** „Mo 30.11.2026 · KW 49“ für Anzeigen ohne Feld. */
export function datumMitKw(iso, { wochentag = false } = {}) {
  const d = alsDatum(iso);
  if (!d) return '';
  const wt = wochentag ? `${WOCHENTAGE[d.getDay()]} ` : '';
  return `${wt}${datumText(iso)} · ${kwText(iso, d.getFullYear())}`;
}

/**
 * Eingabe im Datumsfeld deuten → ISO-Text, '' (leer) oder null (nicht verstanden).
 * Versteht: 30.11.2026 · 30.11.26 · 30.11. · 30.11 · 3011 · 30112026 · 2026-11-30 · KW 49 · kw49/2027 · KW 49 2027 · heute · morgen
 * Eine KW ergibt den Montag dieser Woche; ohne Jahr die nächste solche KW ab heute (KW 2 im Dezember → nächstes Jahr).
 */
export function eingabeDeuten(text, heute = new Date()) {
  const t = String(text ?? '').trim().toLowerCase();
  if (!t) return '';
  if (t === 'heute') return alsIso(heute);
  if (t === 'morgen') return alsIso(new Date(heute.getFullYear(), heute.getMonth(), heute.getDate() + 1));
  let m = /^kw\s*(\d{1,2})(?:\s*[/.\s-]\s*(\d{2}|\d{4}))?$/.exec(t);
  if (m) {
    const kw = +m[1];
    if (m[2]) return montagDerKw(m[2].length === 2 ? 2000 + +m[2] : +m[2], kw);
    const jetzt = isoWoche(heute);
    const jahr = kw < jetzt.kw - 26 ? jetzt.jahr + 1 : jetzt.jahr; // weit zurück → gemeint ist das nächste Jahr
    return montagDerKw(jahr, kw);
  }
  m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(t);
  if (m) return gueltig(+m[1], +m[2], +m[3]);
  m = /^(\d{1,2})\.(\d{1,2})\.?(\d{2}|\d{4})?$/.exec(t);
  if (m) return gueltig(m[3] ? (m[3].length === 2 ? 2000 + +m[3] : +m[3]) : heute.getFullYear(), +m[2], +m[1]);
  m = /^(\d{2})(\d{2})(\d{2}|\d{4})?$/.exec(t);
  if (m) return gueltig(m[3] ? (m[3].length === 2 ? 2000 + +m[3] : +m[3]) : heute.getFullYear(), +m[2], +m[1]);
  return null;
}

function gueltig(j, mo, ta) {
  const d = new Date(j, mo - 1, ta);
  return d.getFullYear() === j && d.getMonth() === mo - 1 && d.getDate() === ta ? alsIso(d) : null;
}

/** Wochen eines Monats für den Kalender: [{ jahr, kw, tage: [{ iso, tag, imMonat }] × 7 }]. */
export function monatsWochen(jahr, monat) {
  const erster = new Date(jahr, monat, 1);
  const start = new Date(jahr, monat, 1 - ((erster.getDay() || 7) - 1));
  const wochen = [];
  for (let w = 0; w < 6; w++) {
    const tage = [];
    for (let i = 0; i < 7; i++) {
      const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + w * 7 + i);
      tage.push({ iso: alsIso(d), tag: d.getDate(), imMonat: d.getMonth() === monat });
    }
    if (w > 3 && !tage.some((x) => x.imMonat)) break;
    wochen.push({ ...isoWoche(tage[0].iso), tage });
  }
  return wochen;
}
