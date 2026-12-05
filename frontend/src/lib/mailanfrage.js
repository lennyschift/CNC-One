// Aus einer Mail-Anfrage Bauteile bilden: welche Zeichnung zu welchem Modell gehört, entscheidet lib/zuordnung.js;
// die Menge steht oft im Mailtext ("ZZ-3D-001 Flansch, 10 Stück" oder "je 10/25/50 Stk").

export { gruppieren } from './zuordnung.js';
import { datumAus } from './mailtabelle.js';

const schluessel = (s) => s.toLowerCase().replace(/[\s_\-./]+/g, '');

// Name einer Datei mit ihrem Ordner aus der ZIP ("4711-A/Zeichnung.pdf"), eindeutig auch bei gleichen Dateinamen
export const dateiPfad = (d) => (d.ordner ? `${d.ordner}/${d.name}` : d.name);

const EINHEIT = String.raw`(?:stück|stueck|stk\.?|st\.|pcs\.?|pieces|pc\.?)`;
// Trenner einer Staffel: "10/25/50", "10, 25 und 50", "5-8-10-12", "5 – 10 – 20"
const ZAHLEN = new RegExp(String.raw`((?:\d[\d.]*\s*(?:,|/|;|\+|-|–|und|u\.|oder|bzw\.?)\s*)*\d[\d.]*)\s*${EINHEIT}(?![a-zäöü])`, 'gi');
const MENGE = /(?:menge|mengen|anzahl|stückzahl|qty|quantity|quantities|staffel)\s*[:=]?\s*((?:\d[\d.]*\s*(?:,|\/|;|-|–|und)\s*)*\d[\d.]*)/gi;

const zahlen = (s) => s.split(/[^\d.]+/).map((x) => Number(x.replace(/\./g, ''))).filter((n) => Number.isInteger(n) && n > 0 && n < 1e7);

// Erkennungsmerkmale eines Bauteils im Text: der ganze Dateiname und sein erster Teil (meist die Teilenummer)
function merkmale(name) {
  const teile = name.split(/[\s_]+/).filter(Boolean);
  return [...new Set([schluessel(name), schluessel(teile[0] ?? '')])].filter((k) => k.length >= 4);
}

// Mengen zu einem Bauteil aus dem Mailtext, aufsteigend (mehrere = Staffel). Gesucht wird in den Zeilen, die das
// Bauteil nennen; nennt keine Zeile ein Bauteil und gibt es nur eines, zählt der ganze Text.
export function mengenAusText(text, name, { einziges = false } = {}) {
  const zeilen = (text ?? '').split(/\n/);
  const m = merkmale(name);
  let treffer = zeilen.filter((z) => m.some((k) => schluessel(z).includes(k)));
  if (!treffer.length && einziges) treffer = zeilen;
  const gefunden = [];
  for (const z of treffer) {
    for (const r of z.matchAll(ZAHLEN)) gefunden.push(...zahlen(r[1]));
    for (const r of z.matchAll(MENGE)) gefunden.push(...zahlen(r[1]));
  }
  return [...new Set(gefunden)].sort((a, b) => a - b);
}

// Liefertermin zum Bauteil aus dem Mailtext ("Liefertermin: 20.03.2027", "benötigt bis 20.3.27", "delivery 2027-03-20"):
// zuerst in den Zeilen, die das Bauteil nennen; sonst gilt ein Termin, wenn die Mail genau einen nennt (für alle Bauteile).
const TERMIN = /(liefer\s*-?\s*(termin|datum)|wunsch\s*-?\s*termin|benötigt|bedarf|spätestens|bis\s+zum|bis\s+(?=\d)|delivery|due|required)/i;
export function terminAusText(text, name) {
  const zeilen = (text ?? '').split(/\n/);
  const m = merkmale(name);
  const termine = (liste) => [...new Set(liste.filter((z) => TERMIN.test(z)).map((z) => datumAus(z.slice(z.search(TERMIN)))).filter(Boolean))];
  const eigene = termine(zeilen.filter((z) => m.some((k) => schluessel(z).includes(k))));
  if (eigene.length === 1) return eigene[0];
  const alle = termine(zeilen);
  return alle.length === 1 ? alle[0] : '';
}
