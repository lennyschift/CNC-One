// Teilenummer und Name aus einem Text trennen, z. B. aus dem Dateinamen der Zeichnung, wenn die Anfrage keine Tabelle hat:
//   "P28 939 215 AA THREAD PLATE.pdf"      → Teilenummer "P28 939 215 AA", Name "THREAD PLATE"
//   "P27.135.322_Distanzhuelse_Rev3.pdf"   → Teilenummer "P27.135.322", Name "Distanzhuelse", Revision "3"
//   "Distanzhuelse 4711.pdf"               → Teilenummer "4711", Name "Distanzhuelse"
// Regeln: Stücke mit Ziffern bilden die Nummer, ein kurzes Kürzel aus 1–2 Großbuchstaben direkt dahinter (Index wie „AA“)
// gehört dazu, ab dem ersten richtigen Wort beginnt der Name. Maße („Ø8,5“, „20x30“) und Füllwörter („Zeichnung“) sind
// keine Nummer. Das Ergebnis ist ein Vorschlag mit Sicherheit; in der Workbench wird es markiert, bis es bestätigt ist.

const FUELLWORT = /^(zeichnung|zeichnungen|drawing|dwg|pdf|step|stp|stl|3d|2d|modell|model|cad|neu|new|kopie|copy)$/i;
const REVISION = /^(?:rev|idx)[._-]?([a-z0-9]{1,3})$/i;
const REVISION_WORT = /^(rev|revision|index|idx|ind)\.?$/i;
const MASS = /^[Øø⌀]|^\d+([.,]\d+)?(x\d+([.,]\d+)?)+$|^\d+,\d+$|^[RMDL]\d+([.,]\d+)?$|^\d+(mm|°)$/i;
// Bekannte Nummernformate (VW/Audi-Schema 3 + 3 + 3 + Index, z. B. „P28 939 215 AA“ oder „8W0.121.251.B“)
const VW = /^([A-Z0-9]{3}[\s._-]?\d{3}[\s._-]?\d{3,4}(?:[\s._-]?[A-Z]{1,2}(?=$|[\s_]))?)(?=$|[\s_])/;

const hatZiffer = (t) => /\d/.test(t);
const istNummer = (t) => hatZiffer(t) && !MASS.test(t) && t.replace(/[^\p{L}\d]/gu, '').length >= 1;
const istIndex = (t) => /^[A-Z]{1,2}$/.test(t);
const istWort = (t) => /\p{L}{3,}/u.test(t) && !hatZiffer(t);
const ohneEndung = (s) => String(s ?? '').replace(/\.(pdf|stp|step|stl|igs|iges|dxf|dwg|x_t|sldprt|zip)$/i, '');
const sauber = (s) => s.replace(/\s+/g, ' ').replace(/^[\s\-_.,;:/]+|[\s\-_.,;:/]+$/g, '');

export function teilenummerTrennen(text) {
  const basis = sauber(ohneEndung(text).replace(/_/g, ' '));
  if (!basis) return { teilenummer: '', name: '', revision: '', regel: '' };
  // Revision herauslösen: "Rev3", "Rev_B", "Index C", "Rev. A"
  let revision = '';
  const stuecke = [];
  const roh = basis.split(' ');
  for (let i = 0; i < roh.length; i++) {
    const t = roh[i];
    if (REVISION_WORT.test(t) && roh[i + 1] && /^[a-z0-9]{1,3}$/i.test(roh[i + 1]) && !revision && i > 0) { revision = roh[i + 1].toUpperCase(); i++; continue; }
    const r = REVISION.exec(t);
    if (r && !revision && i > 0) { revision = r[1].toUpperCase(); continue; }
    if (FUELLWORT.test(t)) continue;
    stuecke.push(t);
  }
  const rest = stuecke.join(' ');
  const vw = VW.exec(rest);
  if (vw) return { teilenummer: vw[1], name: sauber(rest.slice(vw[1].length)), revision, regel: 'Format' };

  // Erst die längste Folge von Nummer-Stücken (mit Index dahinter), am liebsten am Anfang
  let beste = null;
  for (let i = 0; i < stuecke.length; i++) {
    if (!istNummer(stuecke[i])) continue;
    let j = i;
    while (j + 1 < stuecke.length && istNummer(stuecke[j + 1])) j++;
    if (j + 1 < stuecke.length && istIndex(stuecke[j + 1]) && (j + 2 >= stuecke.length || istWort(stuecke[j + 2]))) j++;
    const nr = stuecke.slice(i, j + 1).join(' ');
    const wert = (i === 0 ? 1000 : 0) + nr.replace(/\W/g, '').length;
    if (nr.replace(/[^\p{L}\d]/gu, '').length >= 3 && (!beste || wert > beste.wert)) beste = { i, j, nr, wert };
    i = j;
  }
  if (!beste) return { teilenummer: '', name: rest, revision, regel: '' };
  const name = sauber([...stuecke.slice(0, beste.i), ...stuecke.slice(beste.j + 1)].join(' '));
  return { teilenummer: beste.nr, name: /\p{L}{2,}/u.test(name) ? name : '', revision, regel: 'Dateiname' };
}

// Vergleichsschlüssel einer Teilenummer: ohne Leer- und Trennzeichen, groß
export const nummerSchluessel = (s) => String(s ?? '').replace(/[\s\-_/.]/g, '').toUpperCase();
