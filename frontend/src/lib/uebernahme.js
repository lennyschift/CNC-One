// Anfrage-Mail → Workbench: je Bauteil (Zeichnung/Modell-Paar der Mail) alle Angaben vorschlagen, bevor übernommen wird.
// Woher ein Wert kommt, steht dabei (Tabelle der Mail, Mailtext, Dateiname); die Maske im Posteingang zeigt alles zum
// Prüfen und Ändern, auch wenn die Mail keine Tabelle hat.
import { gruppieren, mengenAusText, terminAusText, dateiPfad } from './mailanfrage.js';
import { teilenummerTrennen } from './teilenummer.js';

// Felder der Workbench, die aus der Anfrage kommen können (Ziel = Feld am Bauteil der Workbench)
export const FELDER = [
  { id: 'teilenummer', label: 'Teilenummer' },
  { id: 'name', label: 'Bezeichnung' },
  { id: 'zeichnungsnr', label: 'Zeichnungsnummer' },
  { id: 'revision', label: 'Index / Revision' },
  { id: 'zeichnungsdatum', label: 'Zeichnungsdatum', datum: true },
  { id: 'menge', label: 'Menge / Staffel' },
  { id: 'liefertermin', label: 'Liefertermin', datum: true },
  { id: 'werkstoff', label: 'Werkstoff' },
  { id: 'hinweis', label: 'Bemerkung (intern)' },
];

// Spalte der Tabelle → Feld der Workbench
const AUS_SPALTE = { bezeichnung: 'name' };

// Zeichnungen und Modelle aus den eingegangenen Nachrichten, jede Datei einmal. Eine gescannte TIF-Zeichnung, zu der es
// noch kein PDF gibt (ältere Mails), steht schon unter dem Namen des PDFs, das beim Übernehmen daraus wird.
export function mailDateien(nachrichten) {
  const alle = (nachrichten ?? []).filter((n) => n.richtung === 'Eingang').flatMap((n) => n.anhaenge ?? []);
  const out = [];
  const urls = new Set();
  for (const a of alle) {
    if (urls.has(a.url)) continue;
    urls.add(a.url);
    if (a.art === 'Zeichnung' || a.art === 'STEP') out.push(a);
    else if (a.art === 'TIF') {
      const pdf = `${a.name.replace(/\.[^.]+$/, '')}.pdf`;
      const schonDa = alle.some((x) => x.tif === a.name || (x.name.toLowerCase() === pdf.toLowerCase() && (x.ordner ?? '') === (a.ordner ?? '')));
      if (!schonDa) out.push({ ...a, name: pdf, art: 'Zeichnung', tif: a.name });
    }
  }
  return out;
}

const leer = (v) => v === '' || v == null || (Array.isArray(v) && !v.length);

// Vorschläge je Bauteil. `tabellenZeilen`: bestätigte Zeilen der Tabelle [{ datei, werte }] (werte wie zeileWerte);
// `dateiRolle`: was der Dateiname beim Kunden ist ("teilenummer" oder "zeichnungsnr").
// Liefert [{ key, basis, dateien, pfade, werte, quelle }] – quelle je Feld: "Tabelle", "Mailtext" oder "Dateiname".
export function bauteileVorschlagen({ dateien = [], text = '', tabellenZeilen = [], dateiRolle = 'teilenummer' }) {
  const gruppen = gruppieren(dateien.map((d) => ({ ...d })));
  const allgemein = allgemeineMengen(text, gruppen.map((g) => g.basis));
  return gruppen.map((g) => {
    const pfade = g.dateien.map(dateiPfad);
    const werte = {};
    const quelle = {};
    const setzen = (f, v, q) => {
      if (leer(v) || !leer(werte[f])) return;
      werte[f] = v;
      quelle[f] = q;
    };
    const zeile = tabellenZeilen.find((z) => z.datei && pfade.includes(z.datei));
    if (zeile) for (const [f, v] of Object.entries(zeile.werte ?? {})) setzen(AUS_SPALTE[f] ?? f, v, 'Tabelle');
    const getrennt = teilenummerTrennen(g.basis);
    setzen(dateiRolle, getrennt.teilenummer, 'Dateiname');
    setzen('name', getrennt.name || (getrennt.teilenummer ? '' : g.basis), 'Dateiname');
    setzen('revision', getrennt.revision, 'Dateiname');
    setzen('menge', mengenAusText(text, g.basis, { einziges: gruppen.length === 1 }), 'Mailtext');
    setzen('menge', allgemein, 'Mailtext');
    setzen('liefertermin', terminAusText(text, g.basis), 'Mailtext');
    return { key: pfade.join('|'), basis: g.basis, dateien: g.dateien, pfade, werte, quelle };
  });
}

// Mengen, die für alle Bauteile gelten: genau eine Zeile der Mail nennt Mengen und dabei keines der Bauteile
// ("Mengen 5-8-10-12 Stück" bei zwei Zeichnungen)
function allgemeineMengen(text, namen) {
  const mitMengen = String(text ?? '').split(/\n/).filter((z) => mengenAusText(z, '', { einziges: true }).length);
  if (mitMengen.length !== 1 || namen.some((n) => mengenAusText(mitMengen[0], n).length)) return [];
  return mengenAusText(mitMengen[0], '', { einziges: true });
}

// Mengen aus der Eingabe in der Maske ("5/8/10/12", "5-8-10-12", "10, 25"): aufsteigend, ohne doppelte
export function mengenEingabe(text) {
  const werte = String(text ?? '').split(/[^\d.]+/).map((x) => Number(x.replace(/\./g, ''))).filter((n) => Number.isInteger(n) && n > 0 && n < 1e7);
  return [...new Set(werte)].sort((a, b) => a - b);
}
