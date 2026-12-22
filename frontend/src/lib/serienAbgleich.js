// Seriennummern beim Einlesen einer Bestellung: was der Kunde bestellt hat, gegen das, was CNC One vergeben würde.
// Kundennummern sind manchmal falsch oder durcheinander. Darum zeigt die Maske beides, die Startnummer bleibt frei
// wählbar, und weichen beide ab, muss sich jemand entscheiden, bevor der Auftrag entsteht.
import { bereich, bereichText, hoechste, naechsteFreie, ueberschneidung, listeText, STANDARD_STELLEN } from './serien.js';

// Was CNC One vergeben würde: beim Koppeln die Nummern im Auftrag, sonst ab der letzten Nummer am Bauteil die erste,
// die noch in keinem Auftrag steht (Bereich in voller Menge frei).
export function cncVorschlag({ serienAuftrag, bauteil, belegt = [], menge, koppeln }) {
  if (koppeln && serienAuftrag?.von) return { von: serienAuftrag.von, bis: serienAuftrag.bis, quelle: 'auftrag' };
  if (!bauteil?.seriennummern && !koppeln) return null;
  const stellen = bauteil?.serienStellen || STANDARD_STELLEN;
  const m = Math.max(1, Math.floor(Number(menge) || 0));
  let von = naechsteFreie((bauteil?.letzteSeriennummer || 0) + 1, hoechste(stellen), belegt);
  // so weit schieben, bis die ganze Menge frei ist
  for (let i = 0; von && i < 50; i++) {
    const treffer = ueberschneidung({ von, bis: von + m - 1 }, belegt);
    if (!treffer) break;
    von = naechsteFreie(treffer.bis + 1, hoechste(stellen), belegt);
  }
  return von ? { von, bis: von + m - 1, quelle: 'bauteil' } : null;
}

// Startnummer, mit der die Maske vorbelegt: die Bestellung, wenn sie nichts Vergebenes trifft, sonst CNC One.
// Beim Koppeln bleibt, was schon im Auftrag steht.
export function standardStart({ bestellung, cnc, belegt = [], menge, koppeln }) {
  if (koppeln && cnc?.quelle === 'auftrag') return cnc.von;
  if (bestellung?.von) {
    const br = bereich(bestellung.von, menge);
    if (br && !ueberschneidung(br, belegt)) return bestellung.von;
  }
  return cnc?.von ?? bestellung?.von ?? null;
}

// Prüfung einer Position. `start`: gewählte erste Nummer (Text), `andere`: in dieser Bestellung schon gewählte Bereiche
// desselben Bauteils. → { stellen, cnc, gewaehlt, doppelt, meldungen: [{ art: 'ok'|'warn'|'info'|'fehler', text }], entscheiden }
export function serienAbgleich({ bestellung = null, serienAuftrag = null, bauteil = null, belegt = [], andere = [], menge, start, koppeln = false, entschieden = false }) {
  const stellen = bauteil?.serienStellen || serienAuftrag?.stellen || bestellung?.stellen || STANDARD_STELLEN;
  const m = Math.max(0, Math.floor(Number(menge) || 0));
  const cnc = cncVorschlag({ serienAuftrag, bauteil, belegt, menge: m, koppeln });
  const t = (von, bis) => bereichText(von, bis, stellen);
  const meldungen = [];
  let entscheiden = false;

  if (bestellung) {
    if (bestellung.anzahl !== m) meldungen.push({ art: 'warn', text: `Die Bestellung nennt ${bestellung.anzahl} Seriennummern für ${m} Stück.` });
    if (bestellung.luecken) meldungen.push({ art: 'warn', text: `Die Nummern der Bestellung sind nicht fortlaufend: ${listeText(bestellung.nummern ?? [], stellen)}.` });
    const brB = bereich(bestellung.von, m);
    const trifft = brB ? ueberschneidung(brB, belegt) : null;
    if (trifft) meldungen.push({ art: 'warn', text: `Die Nummern der Bestellung stehen schon in ${trifft.auftrag} (${t(trifft.von, trifft.bis)}).` });
    const abweichend = cnc && cnc.von !== bestellung.von;
    if (abweichend) {
      meldungen.push({ art: 'warn', text: cnc.quelle === 'auftrag'
        ? `Im Auftrag stehen ${t(cnc.von, cnc.bis)}, die Bestellung nennt ${t(bestellung.von, bestellung.bis)}.`
        : `CNC One würde ${t(cnc.von, cnc.bis)} vergeben (zuletzt ${bereichText(bauteil?.letzteSeriennummer || 0, bauteil?.letzteSeriennummer || 0, stellen) || 'keine'}), die Bestellung nennt ${t(bestellung.von, bestellung.bis)}.` });
    }
    if (!abweichend && cnc && !bestellung.luecken && bestellung.anzahl === m && !trifft) meldungen.push({ art: 'ok', text: cnc.quelle === 'auftrag' ? 'Passt zum Auftrag.' : 'Passt zur nächsten Nummer am Bauteil.' });
    // stimmt etwas nicht, soll jemand bewusst wählen (Bestellung, CNC One oder eine eigene Nummer)
    entscheiden = !entschieden && (abweichend || bestellung.luecken || bestellung.anzahl !== m || !!trifft);
  }
  if (bauteil && !bauteil.seriennummern) meldungen.push({ art: 'info', text: `Am Bauteil sind noch keine Seriennummern eingeschaltet: wird beim ${koppeln ? 'Koppeln' : 'Anlegen'} eingeschaltet.` });
  if (!bauteil && !koppeln) meldungen.push({ art: 'info', text: 'Neues Bauteil: es wird mit Seriennummern angelegt.' });

  const text = String(start ?? '').trim();
  const gewaehlt = text ? bereich(text, m) : null;
  let doppelt = null;
  if (text && !gewaehlt) meldungen.push({ art: 'fehler', text: 'Die erste Seriennummer besteht nur aus Ziffern und ist größer als null.' });
  else if (gewaehlt && gewaehlt.bis > hoechste(stellen)) meldungen.push({ art: 'fehler', text: `${t(gewaehlt.von, gewaehlt.bis)} passt nicht in ${stellen} Stellen.` });
  else if (gewaehlt) {
    doppelt = ueberschneidung(gewaehlt, [...belegt, ...andere]);
    if (doppelt) meldungen.push({ art: 'fehler', text: doppelt.auftrag ? `${t(gewaehlt.von, gewaehlt.bis)} überschneidet sich mit ${doppelt.auftrag} (${t(doppelt.von, doppelt.bis)}).` : `${t(gewaehlt.von, gewaehlt.bis)} ist schon bei einer anderen Position dieser Bestellung gewählt.` });
  }
  return { stellen, cnc, gewaehlt, doppelt, meldungen, entscheiden };
}
