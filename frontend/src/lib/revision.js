// Revision einer Zeichnung oder eines Modells aus dem Dateinamen, je Kunde angelernt. Allgemein ist ein einzelnes „B“ am
// Ende nicht sicher eine Revision (bei anderen Kunden gehört es zur Nummer); darum gilt hier nur, was beim Kunden einmal
// gezeigt wurde: „216039_10241758_dra_B.pdf“ → Stück 4 von 4 (von hinten 1), getrennt durch „_“.
// Eine Regel { trenner, anzahl, vonHinten, muster } passt nur auf Namen mit gleich vielen Stücken; so greift sie nicht
// bei anders aufgebauten Dateinamen desselben Kunden. Reine Funktionen, getestet in revision.test.js.

const ENDUNG = /\.(pdf|stp|step|stl|igs|iges|dxf|dwg|x_t|sldprt|tif|tiff|zip)$/i;
const MUSTER = '^[A-Z0-9]{1,2}$'; // „B“, „AA“, „0“, „12“; drei Zeichen wie „dra“ sind keine Revision

const basis = (name) => String(name ?? '').trim().replace(ENDUNG, '');

// Stücke eines Dateinamens: getrennt an „_“, Leerzeichen und „-“ (Punkte gehören oft zur Nummer)
export function stuecke(name, trenner = '_ -') {
  const zeichen = [...trenner].map((z) => (z === ' ' ? '\\s' : z.replace(/[-\\^\]]/g, '\\$&'))).join('');
  return basis(name).split(new RegExp(`[${zeichen}]+`)).filter(Boolean);
}

// Regel aus einem Beispiel: der Benutzer zeigt auf das Stück mit der Revision (Index in stuecke(name))
export function regelAnlernen(name, index, trenner = '_ -') {
  const s = stuecke(name, trenner);
  if (index < 0 || index >= s.length) return null;
  if (!new RegExp(MUSTER, 'i').test(s[index])) return null;
  return { trenner, anzahl: s.length, vonHinten: s.length - index, muster: MUSTER, beispiel: basis(name) };
}

// Revision laut Regel des Kunden oder '' (Regel passt nicht auf diesen Namen)
export function revisionAusName(name, regel) {
  if (!regel?.vonHinten) return '';
  const s = stuecke(name, regel.trenner ?? '_ -');
  if (regel.anzahl && s.length !== regel.anzahl) return '';
  const t = s[s.length - regel.vonHinten];
  if (!t || !new RegExp(regel.muster || MUSTER, 'i').test(t)) return '';
  return t.toUpperCase();
}

// Reihenfolge zweier Revisionen: < 0 älter, 0 gleich, > 0 neuer, null unklar. Ziffern vor Buchstaben (0, 1 … A, B … Z, AA, AB);
// „-“ oder leer gilt als Anfangsstand.
export function revisionVergleichen(a, b) {
  const n = (x) => String(x ?? '').trim().toUpperCase().replace(/^(REV|IDX|INDEX)[\s._-]*/, '');
  const x = n(a);
  const y = n(b);
  if (x === y) return 0;
  if (!x || x === '-') return -1;
  if (!y || y === '-') return 1;
  const art = (s) => (/^\d+$/.test(s) ? 0 : /^[A-Z]+$/.test(s) ? 1 : 2);
  if (art(x) === 2 || art(y) === 2) return null;
  if (art(x) !== art(y)) return art(x) - art(y);
  if (art(x) === 0) return Number(x) - Number(y);
  return x.length - y.length || (x < y ? -1 : 1);
}

// Hinweis zur neuen Revision gegenüber den bekannten des Bauteils: { stufe: 'ok'|'warn', text } oder null
export function revisionPruefen(neu, bekannte = [], aktuell = '') {
  const r = String(neu ?? '').trim();
  if (!r) return null;
  const liste = [...new Set([aktuell, ...bekannte].map((x) => String(x ?? '').trim()).filter(Boolean))];
  if (!liste.length) return null;
  if (liste.some((x) => revisionVergleichen(x, r) === 0)) return { stufe: 'gleich', text: `Revision ${r} ist am Bauteil schon bekannt.` };
  const neueste = liste.reduce((m, x) => (revisionVergleichen(x, m) > 0 ? x : m), liste[0]);
  const v = revisionVergleichen(r, neueste);
  if (v === null) return { stufe: 'warn', text: `Revision ${r} lässt sich nicht mit ${neueste} vergleichen.` };
  if (v < 0) return { stufe: 'warn', text: `Revision ${r} ist älter als die zuletzt bekannte ${neueste}.` };
  return { stufe: 'ok', text: `Neue Revision ${r} (bisher ${neueste}).` };
}

// Alten Stand (von Hand eingefügt) gegen den jetzigen stellen: { alt, neu, gleich, text } – `alt`/`neu` für den
// Revisionsvergleich oder null, wenn es nichts zu vergleichen gibt (nur Zeichnung gegen nur Modell oder dieselben Dateien).
export function altGegenNeu(alt, jetzt) {
  const paar = (feld) => (alt?.[feld] && jetzt?.[feld] ? (alt[feld] === jetzt[feld] ? 'gleich' : 'anders') : '');
  const z = paar('zeichnung');
  const m = paar('stepDatei');
  if (z !== 'anders' && m !== 'anders') {
    const was = [z && 'Zeichnung', m && '3D-Modell'].filter(Boolean).join(' und ');
    return { alt: null, neu: null, gleich: !!was, text: was ? `${was}: dieselbe Datei wie im jetzigen Stand, nichts geändert.` : 'Zum Vergleichen fehlt auf einer Seite die Zeichnung oder das 3D-Modell.' };
  }
  const seite = (x) => ({ revision: x.revision ?? '', zeichnung: z === 'anders' ? x.zeichnung : '', stepDatei: m === 'anders' ? x.stepDatei : '' });
  return { alt: seite(alt), neu: seite(jetzt), gleich: false, text: '' };
}
