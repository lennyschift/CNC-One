import { describe, it, expect } from 'vitest';
import { cncVorschlag, standardStart, serienAbgleich } from './serienAbgleich.js';

const bauteil = { seriennummern: true, serienStellen: 4, letzteSeriennummer: 80 };
const bestellt = (von, bis, extra = {}) => ({ von, bis, anzahl: bis - von + 1, stellen: 4, nummern: [], luecken: false, ...extra });

describe('Seriennummern aus der Bestellung abgleichen', () => {
  it('CNC One vergibt ab der letzten Nummer und überspringt vergebene Bereiche', () => {
    expect(cncVorschlag({ bauteil, menge: 10 })).toEqual({ von: 81, bis: 90, quelle: 'bauteil' });
    // 0085–0095 steckt schon in einem anderen Auftrag: die ganze Menge muss frei sein
    expect(cncVorschlag({ bauteil, menge: 10, belegt: [{ von: 85, bis: 95, auftrag: 'A' }] })).toEqual({ von: 96, bis: 105, quelle: 'bauteil' });
    expect(cncVorschlag({ bauteil: { seriennummern: false }, menge: 5 })).toBeNull();
    expect(cncVorschlag({ koppeln: true, serienAuftrag: { von: 11, bis: 20 }, menge: 10 })).toEqual({ von: 11, bis: 20, quelle: 'auftrag' });
  });

  it('passt alles, gibt es nichts zu entscheiden', () => {
    const r = serienAbgleich({ bestellung: bestellt(81, 90), bauteil, menge: 10, start: '0081' });
    expect(r.entscheiden).toBe(false);
    expect(r.gewaehlt).toEqual({ von: 81, bis: 90 });
    expect(r.meldungen.some((m) => m.art === 'ok')).toBe(true);
  });

  it('weicht die Bestellung ab, muss jemand entscheiden', () => {
    const r = serienAbgleich({ bestellung: bestellt(101, 110), bauteil, menge: 10, start: '0101' });
    expect(r.entscheiden).toBe(true);
    expect(r.meldungen.find((m) => m.art === 'warn').text).toContain('0081–0090');
    expect(serienAbgleich({ bestellung: bestellt(101, 110), bauteil, menge: 10, start: '0081', entschieden: true }).entscheiden).toBe(false);
  });

  it('durcheinander bestellte Nummern werden lesbar angezeigt', () => {
    const r = serienAbgleich({ bestellung: bestellt(81, 92, { anzahl: 10, luecken: true, nummern: [81, 82, 83, 85, 86, 87, 88, 89, 90, 92] }), bauteil, menge: 10, start: '0081' });
    expect(r.entscheiden).toBe(true);
    expect(r.meldungen.some((m) => m.text.includes('0081–0083, 0085–0090, 0092'))).toBe(true);
  });

  it('gewählte Nummern dürfen nicht schon vergeben sein', () => {
    const belegt = [{ von: 1, bis: 85, auftrag: 'AUF-1' }];
    const r = serienAbgleich({ bauteil: { ...bauteil, letzteSeriennummer: 85 }, belegt, menge: 10, start: '0080' });
    expect(r.doppelt.auftrag).toBe('AUF-1');
    expect(r.meldungen.some((m) => m.art === 'fehler')).toBe(true);
    const zwei = serienAbgleich({ bauteil, menge: 5, start: '0081', andere: [{ von: 84, bis: 88 }] });
    expect(zwei.meldungen.some((m) => m.text.includes('anderen Position'))).toBe(true);
  });

  it('Eingabe nur Ziffern und in der Stellenzahl', () => {
    expect(serienAbgleich({ bauteil, menge: 10, start: '12a' }).meldungen.some((m) => m.art === 'fehler')).toBe(true);
    expect(serienAbgleich({ bauteil, menge: 10, start: '9995' }).meldungen.some((m) => m.art === 'fehler')).toBe(true);
  });

  it('Vorbelegung: Bestellung, außer sie trifft Vergebenes; beim Koppeln der Auftrag', () => {
    const cnc = { von: 81, bis: 90, quelle: 'bauteil' };
    expect(standardStart({ bestellung: bestellt(101, 110), cnc, menge: 10 })).toBe(101);
    expect(standardStart({ bestellung: bestellt(1, 10), cnc, menge: 10, belegt: [{ von: 1, bis: 80 }] })).toBe(81);
    expect(standardStart({ bestellung: null, cnc, menge: 10 })).toBe(81);
    expect(standardStart({ bestellung: bestellt(101, 110), cnc: { von: 11, bis: 20, quelle: 'auftrag' }, menge: 10, koppeln: true })).toBe(11);
  });
});
