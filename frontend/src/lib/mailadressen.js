// Vorschläge in Mail-Feldern: welcher Teil der Eingabe wird gerade getippt, welche Adressen passen dazu (mailadressen.test.js).

const VOLL = /^[^\s@,;<>"]+@[^\s@,;<>"]+\.[^\s@,;<>".]{2,}$/;
export const istAdresse = (t) => VOLL.test(String(t ?? '').trim());

// Der Eintrag, in dem der Cursor steht (Einträge mit Komma oder Strichpunkt getrennt)
export function teilAn(text, cursor = text.length) {
  const t = String(text ?? '');
  let von = cursor;
  while (von > 0 && !/[,;]/.test(t[von - 1])) von -= 1;
  let bis = cursor;
  while (bis < t.length && !/[,;]/.test(t[bis])) bis += 1;
  return { von, bis, text: t.slice(von, bis).trim() };
}

// Gewählte Adresse an die Stelle des getippten Teils setzen; danach geht es mit dem nächsten Empfänger weiter
export function einsetzen(text, cursor, adresse, mehrere = true) {
  if (!mehrere) return { text: adresse, cursor: adresse.length };
  const { von, bis } = teilAn(text, cursor);
  const davor = text.slice(0, von).trimEnd();
  const danach = text.slice(bis).replace(/^[,;\s]+/, '');
  const kopf = `${davor ? `${davor} ` : ''}${adresse}, `;
  return { text: kopf + danach, cursor: kopf.length };
}

// Beim Verlassen: Strichpunkte zu Kommas, leere Einträge weg
export const aufraeumen = (text) => String(text ?? '').split(/[,;]/).map((t) => t.trim()).filter(Boolean).join(', ');

const glatt = (t) => String(t ?? '').toLowerCase().replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue').replace(/ß/g, 'ss').normalize('NFD').replace(/[̀-ͯ]/g, '');
const adressenIn = (t) => (String(t ?? '').toLowerCase().match(/[^\s@,;<>"]+@[^\s@,;<>"]+/g) ?? []);

// Passende Adressen, beste zuerst. Alle getippten Wörter müssen vorkommen (Name, Firma, Adresse, Bereich).
// `vergeben` = Texte der Felder An/CC/BCC: diese Adressen fehlen im Vorschlag, ihre Firmen stehen weiter oben.
export function vorschlaege(alle, suche, { vergeben = [], bevorzugt = '', max = 8 } = {}) {
  const worte = glatt(suche).split(/\s+/).filter(Boolean);
  const weg = new Set(vergeben.flatMap(adressenIn));
  const firmen = new Set(alle.filter((a) => a.firma && weg.has(a.email)).map((a) => a.firma));
  if (!worte.length && !firmen.size) return [];
  const treffer = [];
  for (const a of alle) {
    if (weg.has(a.email)) continue;
    const mail = glatt(a.email);
    const anfaenge = [mail, mail.split('@')[1] ?? '', ...glatt(`${a.name} ${a.firma}`).split(/[\s.\-&/]+/), ...mail.split(/[@.\-_]/)].filter(Boolean);
    const alles = `${mail} ${glatt(`${a.name} ${a.firma} ${a.zusatz}`)}`;
    if (!worte.every((w) => alles.includes(w))) continue;
    if (!worte.length && !firmen.has(a.firma)) continue;
    let punkte = worte.filter((w) => anfaenge.some((x) => x.startsWith(w))).length * 20;
    if (firmen.has(a.firma)) punkte += 15;
    if (bevorzugt && a.art === bevorzugt) punkte += 10;
    if (a.art) punkte += 4;
    punkte += Math.min(8, Math.log2(1 + (a.anzahl || 0)) * 2);
    treffer.push({ a, punkte });
  }
  treffer.sort((x, y) => y.punkte - x.punkte || (y.a.zuletzt || '').localeCompare(x.a.zuletzt || '') || x.a.email.localeCompare(y.a.email));
  return treffer.slice(0, max).map((t) => t.a);
}
