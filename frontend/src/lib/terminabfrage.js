// Liefertermin-Abfrage des Kunden: Stand einer Bestellposition aus unserer Antwort (für Markierungen und Filter).

export const summe = (liste) => (liste ?? []).reduce((s, e) => s + (Number(e.menge) || 0), 0);

const norm = (liste) => JSON.stringify((liste ?? []).map((e) => [Number(e.menge) || 0, e.datum || '']));

// Unterscheiden sich zwei Antworten (Menge und Datum je Lieferung, in dieser Reihenfolge)?
export const abweichung = (a, b) => norm(a) !== norm(b);

// { summe, offen, mengeWarnung, geaendert, geaendertGegenVorschlag, teillieferung, ueberfaellig, terminNeu }
export function gruppeStand(g, antwort, heute = new Date().toISOString().slice(0, 10)) {
  const s = summe(antwort);
  const offen = g.auftrag ? Math.max(0, (g.auftrag.bestellt || 0) - (g.auftrag.geliefert || 0)) : null;
  let mengeWarnung = '';
  if (offen !== null) {
    if (offen > 0 && s !== offen) mengeWarnung = `Summe ${s} ≠ offen ${offen}`;
  }
  const mitMenge = (antwort ?? []).filter((e) => (Number(e.menge) || 0) > 0 && e.datum);
  return {
    summe: s,
    offen,
    mengeWarnung,
    geaendert: g.bisher?.length ? abweichung(antwort, g.bisher) : s > 0,
    geaendertGegenVorschlag: abweichung(antwort, g.vorschlag),
    teillieferung: (antwort ?? []).length > 1,
    ueberfaellig: !!(g.auftrag && offen > 0 && g.auftrag.termin && g.auftrag.termin < heute),
    terminNeu: mitMenge.length ? mitMenge.map((e) => e.datum).sort()[0] : '',
  };
}
