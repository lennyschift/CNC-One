import { describe, it, expect } from 'vitest';
import { kostenArt, aenderung, aenderungFuerServer } from './aenderungsbestellung.js';

const alt = (x = {}) => ({ menge: 10, einzelpreis: 100, termin: '2027-02-01', kosten: [], kostenAbgerechnet: {}, bestellpreis: 0, geliefert: 0, berechnet: 0, ...x });
const mitKosten = (x = {}) => alt({ kosten: [{ label: 'Rüsten', betrag: 50 }], ...x });

describe('Änderungsbestellung', () => {
  it('nur der Preis ist anders, auch um wenige Cent', () => {
    const a = aenderung({ menge: 10, preis: 99.8, termin: '2027-02-01' }, alt());
    expect([a.menge.anders, a.preis.anders, a.termin.anders]).toEqual([false, true, false]);
    expect([a.betragAlt, a.betragNeu]).toEqual([1000, 998]);
    expect(aenderungFuerServer(a)).toEqual({ einzelpreis: 99.8, kostenEnthalten: false });
  });

  it('was in der Bestellung fehlt, bleibt', () => {
    const a = aenderung({ menge: null, preis: 0, termin: '' }, alt());
    expect(a.anders).toBe(false);
    expect(aenderungFuerServer(a)).toEqual({ kostenEnthalten: false });
  });

  it('einzelne Werte lassen sich abwählen', () => {
    const a = aenderung({ menge: 20, preis: 90, termin: '2027-03-01' }, alt(), { menge: false });
    expect(a.betragNeu).toBe(900);
    expect(aenderungFuerServer(a)).toEqual({ einzelpreis: 90, termin: '2027-03-01', kostenEnthalten: false });
  });

  it('Menge 0 heißt: Position entfällt', () => {
    expect(aenderung({ menge: 0, preis: 0 }, mitKosten()).betragNeu).toBe(0);
  });

  it('Kosten: so wie der Kunde die Position zuletzt bestellt hat', () => {
    expect(kostenArt(alt())).toBe('');
    expect(kostenArt(mitKosten())).toBe('');
    expect(kostenArt(mitKosten({ bestellpreis: 100 }))).toBe('extra');
    expect(kostenArt(mitKosten({ bestellpreis: 105 }))).toBe('enthalten');
    expect(kostenArt(mitKosten({ bestellpreis: 105, kostenAbgerechnet: { Rüsten: 'RE-1' } }))).toBe('extra');
  });

  it('Kosten im neuen Stückpreis enthalten oder extra', () => {
    const e = aenderung({ menge: 10, preis: 98 }, mitKosten({ bestellpreis: 105 }));
    expect([e.betragAlt, e.betragNeu, e.kosten.enthalten]).toEqual([1050, 980, true]);
    const x = aenderung({ menge: 10, preis: 98 }, mitKosten({ bestellpreis: 100 }));
    expect([x.betragNeu, x.kosten.enthalten, x.problem]).toEqual([1030, false, '']);
    const u = aenderung({ menge: 10, preis: 98 }, mitKosten());
    expect(u.problem).toContain('enthalten');
    expect(aenderung({ menge: 10, preis: 98 }, mitKosten(), { kosten: 'extra' }).problem).toBe('');
  });

  it('umgelegter Preis mit gleichem Betrag ist keine Änderung, auch gerundet', () => {
    expect(aenderung({ menge: 10, preis: 105 }, mitKosten()).anders).toBe(false);
    expect(aenderung({ menge: 7, preis: 107.14 }, mitKosten({ menge: 7 })).anders).toBe(false);
  });

  it('gleicher Stückpreis, aber die Kosten sind jetzt darin enthalten', () => {
    const a = aenderung({ menge: 10, preis: 100 }, mitKosten(), { kosten: 'enthalten' });
    expect([a.preis.anders, a.betragNeu]).toEqual([true, 1000]);
  });

  it('Grenzen: geliefert und berechnet', () => {
    expect(aenderung({ menge: 5, preis: 100 }, alt({ geliefert: 6 })).problem).toContain('6 Stück');
    const b = aenderung({ menge: 10, preis: 90 }, alt({ berechnet: 4 }));
    expect([b.preis.gesperrt !== '', b.preis.nehmen, b.betragNeu]).toEqual([true, false, 1000]);
  });
});
