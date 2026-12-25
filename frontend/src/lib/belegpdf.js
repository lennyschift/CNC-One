// Belege (Angebot, Rechnung, Lieferschein, Mahnung) als PDF vom Server: dieselbe Datei zum Ansehen, Drucken und Verschicken.
import { textAus } from '../data/api.js';

// `stand` ändert die Adresse, wenn sich der Beleg ändert (Status, Nummer), damit nichts Altes aus dem Zwischenspeicher kommt
export const belegPdfUrl = (doctype, id, stand = '') =>
  `/api/method/cnc_one.api.belegdruck.ansehen?doctype=${encodeURIComponent(doctype)}&id=${encodeURIComponent(id)}&v=${encodeURIComponent(stand)}`;

let adresse = null;

// Lädt das PDF (ArrayBuffer). Bei einem Fehler steht die Meldung des Servers im Fehler (z. B. „Bitte zuerst einen Kunden wählen.“).
export async function pdfLaden(url) {
  let r;
  try {
    r = await fetch(url, { credentials: 'same-origin' });
  } catch {
    throw new Error('Der Server ist nicht erreichbar.');
  }
  if (r.ok && (r.headers.get('content-type') ?? '').includes('pdf')) return r.arrayBuffer();
  if (r.status === 401) throw new Error('Die Sitzung ist abgelaufen. Bitte neu anmelden.');
  let text = '';
  try { text = textAus(await r.json()); } catch { /* keine JSON-Antwort */ }
  throw new Error(text || `Der Server hat das PDF nicht erzeugt (Fehler ${r.status}).`);
}

// Öffnet das PDF in einem neuen Tab im PDF-Betrachter des Browsers: dort Drucken, Herunterladen oder Weiterleiten.
// (Früher: Drucken über einen unsichtbaren Rahmen – Chrome lieferte dabei oft leere, weiße Seiten, auch bei „Als PDF speichern“.)
// Der Tab wird sofort beim Klick geöffnet, sonst blockiert der Browser ihn als Popup; das PDF kommt nach dem Laden hinein.
// `quelle`: Adresse oder Funktion, die die Bytes liefert (z. B. Zeichnung mit Notizen).
const pdfHolen = (quelle) => (typeof quelle === 'function' ? quelle() : pdfLaden(quelle));
export async function pdfDrucken(quelle) {
  const fenster = window.open('', '_blank');
  if (fenster) {
    try { fenster.document.title = 'PDF wird geladen …'; fenster.document.body.textContent = 'PDF wird geladen …'; } catch { /* egal */ }
  }
  let daten;
  try {
    daten = await pdfHolen(quelle);
  } catch (e) {
    fenster?.close();
    throw e;
  }
  if (adresse) setTimeout((alt) => URL.revokeObjectURL(alt), 600_000, adresse);
  adresse = URL.createObjectURL(new Blob([daten], { type: 'application/pdf' }));
  if (fenster) fenster.location.href = adresse;
  else throw new Error('Der Browser hat den neuen Tab blockiert. Bitte Popups für CNC One erlauben oder „PDF herunterladen“ nutzen.');
}

// Name für den Download-Ordner: ohne verbotene Zeichen und immer mit der passenden Endung
export function dateiName(name, endung = 'pdf') {
  const n = String(name || '').replace(/[\\/:*?"<>|]+/g, '-').trim() || 'Zeichnung';
  return n.toLowerCase().endsWith(`.${endung}`) ? n : `${n}.${endung}`;
}

// Speichert das PDF unter einem sprechenden Namen im Download-Ordner (zum Weiterschicken oder Zeigen)
export async function pdfHerunterladen(quelle, name = 'Beleg.pdf') {
  const daten = await pdfHolen(quelle);
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([daten], { type: 'application/pdf' }));
  link.download = name.replace(/[\\/:*?"<>|]+/g, '-');
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}
