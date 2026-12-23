// Änderungsbestellung des Kunden: eine Zeile der Bestellung gegen die Position des Auftrags. Der Kunde schickt nach einer
// Nachverhandlung oft nur die geänderten Positionen; was nicht drinsteht, bleibt. Verglichen wird auf den Cent (nicht mit der
// Toleranz des Bestell-Abgleichs), denn auch eine kleine Preisänderung ist hier gewollt.
const cent = (x) => Math.round((Number(x) || 0) * 100);
export const kostenSumme = (kosten) => (kosten ?? []).reduce((s, k) => s + (Number(k.betrag) || 0), 0);

// Ein auf die Stücke umgelegter Preis ist je Stück auf den Cent gerundet
const umgelegt = (preis, menge, einzel, kosten) => menge > 0 && Math.abs(preis * menge - (einzel * menge + kosten)) <= 0.005 * menge + 0.01;

// Einmalige Kosten der Position: '' = keine oder unklar, 'extra' = eigene Zeile, 'enthalten' = der Kunde bestellt sie im Stückpreis.
// Maßstab ist, wie er dieselbe Position zuletzt bestellt hat. Schon berechnete Kosten bleiben immer eigene Zeilen.
export function kostenArt(alt) {
  const kosten = kostenSumme(alt.kosten);
  if (!kosten) return '';
  if (Object.values(alt.kostenAbgerechnet ?? {}).some(Boolean)) return 'extra';
  if (!(alt.bestellpreis > 0)) return '';
  if (cent(alt.bestellpreis) === cent(alt.einzelpreis)) return 'extra';
  return umgelegt(alt.bestellpreis, alt.menge, alt.einzelpreis, kosten) ? 'enthalten' : '';
}

// p: Zeile der Bestellung { menge, preis, termin }, alt: Position des Auftrags (auftrag_ui), wahl: { menge, preis, termin (false =
// nicht übernehmen), kosten: 'extra' | 'enthalten' }.
// → { menge, preis, termin: { alt, neu, anders, nehmen, gesperrt }, kosten: { summe, art, fragen, fest }, betragAlt, betragNeu, anders, problem }
export function aenderung(p, alt, wahl = {}) {
  const kosten = kostenSumme(alt.kosten);
  const untergrenze = Math.max(alt.geliefert || 0, alt.berechnet || 0);
  const feld = (altWert, neuWert, anders, name) => ({ alt: altWert, neu: neuWert, anders, gesperrt: '', nehmen: anders && wahl[name] !== false });

  const mengeDa = p.menge !== null && p.menge !== undefined && p.menge !== '';
  const menge = feld(alt.menge, mengeDa ? Number(p.menge) : alt.menge, mengeDa && Number(p.menge) !== alt.menge, 'menge');
  const mengeNeu = menge.nehmen ? menge.neu : alt.menge;
  const termin = feld(alt.termin || '', p.termin || alt.termin || '', !!p.termin && p.termin !== (alt.termin || ''), 'termin');

  const kostenFest = Object.values(alt.kostenAbgerechnet ?? {}).some(Boolean);
  const art = kostenFest ? 'extra' : wahl.kosten || kostenArt(alt);
  const neuPreis = Number(p.preis) || 0;
  // gleicher Preis: wie im Auftrag oder derselbe Betrag mit umgelegten Kosten
  const gleich = cent(neuPreis) === cent(alt.einzelpreis) ? art !== 'enthalten' || !kosten : !!kosten && art !== 'extra' && umgelegt(neuPreis, mengeNeu, alt.einzelpreis, kosten);
  const preis = feld(alt.einzelpreis, neuPreis || alt.einzelpreis, neuPreis > 0 && !gleich, 'preis');
  if (preis.anders && alt.berechnet > 0) Object.assign(preis, { gesperrt: 'schon berechnet, der Stückpreis bleibt', nehmen: false });

  const enthalten = preis.nehmen && kosten > 0 && art === 'enthalten';
  const fragen = preis.nehmen && kosten > 0 && !kostenFest;
  let problem = '';
  if (menge.nehmen && menge.neu < untergrenze) problem = `${untergrenze} Stück sind schon geliefert oder berechnet, weniger geht nicht.`;
  else if (fragen && !art) problem = 'Bitte wählen, ob die einmaligen Kosten im neuen Stückpreis enthalten sind.';
  const preisNeu = preis.nehmen ? preis.neu : alt.einzelpreis;
  return {
    menge, preis, termin,
    kosten: { summe: kosten, art, fragen, fest: kostenFest, enthalten },
    betragAlt: alt.menge * alt.einzelpreis + (alt.menge ? kosten : 0),
    betragNeu: mengeNeu ? mengeNeu * preisNeu + (enthalten ? 0 : kosten) : 0,
    anders: menge.nehmen || preis.nehmen || termin.nehmen,
    problem,
  };
}

// Was an den Server geht (bestellung.aenderung_uebernehmen): nur die übernommenen Werte
export function aenderungFuerServer(a) {
  return {
    ...(a.menge.nehmen ? { menge: a.menge.neu } : {}),
    ...(a.preis.nehmen ? { einzelpreis: a.preis.neu } : {}),
    ...(a.termin.nehmen ? { termin: a.termin.neu } : {}),
    kostenEnthalten: a.kosten.enthalten,
  };
}
