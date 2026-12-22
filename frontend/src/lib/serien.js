// Seriennummern: fortlaufende Bereiche je Auftragsposition. Spiegel von cnc_one/logic/serien.py, getestet in serien.test.js.
// Seriennummern bestehen nur aus Ziffern und stehen immer mit führenden Nullen in der Stellenzahl des Bauteils da (0001, 0010).

export const STANDARD_STELLEN = 4;

// Größte Nummer, die in `stellen` Stellen passt (4 Stellen: 9999).
export const hoechste = (stellen = STANDARD_STELLEN) => 10 ** stellen - 1;

// 1 wird 0001, "10" wird 0010. Leere Eingaben bleiben leer.
export function formatNr(nr, stellen = STANDARD_STELLEN) {
  const ziffern = String(nr ?? '').replace(/\D/g, '');
  if (!ziffern) return '';
  return ziffern.replace(/^0+(?=\d)/, '').padStart(stellen, '0');
}

export function bereichText(von, bis, stellen = STANDARD_STELLEN) {
  if (!von || !bis) return '';
  return von === bis ? formatNr(von, stellen) : `${formatNr(von, stellen)}–${formatNr(bis, stellen)}`;
}

// Die ersten `gebucht` Nummern des Bereichs sind angebracht (Überproduktion bekommt keine Nummer).
export function erledigt(von, bis, gebucht) {
  if (!von || !bis) return null;
  const n = Math.min(Math.max(0, Math.floor(Number(gebucht) || 0)), bis - von + 1);
  return n > 0 ? { von, bis: von + n - 1 } : null;
}

// Der Rest des Bereichs, der noch fehlt.
export function offen(von, bis, gebucht) {
  if (!von || !bis) return null;
  const n = Math.min(Math.max(0, Math.floor(Number(gebucht) || 0)), bis - von + 1);
  return von + n <= bis ? { von: von + n, bis } : null;
}

// Bereich einer Position ab der Startnummer (nur Ziffern).
export const bereich = (start, menge) => {
  const ziffern = String(start ?? '').trim();
  const von = /^\d+$/.test(ziffern) ? Number(ziffern) : 0;
  const m = Math.max(0, Math.floor(Number(menge) || 0));
  return von > 0 && m > 0 ? { von, bis: von + m - 1 } : null;
};

// Erste Nummer ab `von` (höchstens `bis`), die in keinem der belegten Bereiche liegt, sonst null.
// Beispiel: im Auftrag 0081–0090, geliefert 0081–0083 und 0086 → nächste freie 0084.
export function naechsteFreie(von, bis, belegt = []) {
  if (!von || !bis) return null;
  let n = von;
  let weiter = true;
  while (weiter && n <= bis) {
    weiter = false;
    for (const b of belegt) if (b && b.von <= n && n <= b.bis) { n = b.bis + 1; weiter = true; }
  }
  return n <= bis ? n : null;
}

// Der erste belegte Bereich, mit dem sich `br` mindestens eine Nummer teilt, sonst null.
export const ueberschneidung = (br, belegt = []) => (br ? belegt.find((b) => b && b.von <= br.bis && br.von <= b.bis) ?? null : null);

// Nummernliste kompakt zum Lesen: [81, 82, 83, 85, 90] → „0081–0083, 0085, 0090“.
export function listeText(nummern = [], stellen = STANDARD_STELLEN) {
  const n = [...new Set(nummern.map(Number).filter((x) => x > 0))].sort((a, b) => a - b);
  const teile = [];
  for (let i = 0; i < n.length; i++) {
    let j = i;
    while (j + 1 < n.length && n[j + 1] === n[j] + 1) j++;
    teile.push(bereichText(n[i], n[j], stellen));
    i = j;
  }
  return teile.join(', ');
}
