import { describe, it, expect } from 'vitest';
import { gruppeStand, summe, abweichung } from './terminabfrage.js';

const g = (mehr = {}) => ({
  auftrag: { bestellt: 100, geliefert: 40, termin: '2026-12-10' },
  bisher: [{ menge: 32, datum: '2026-11-27' }],
  vorschlag: [{ menge: 60, datum: '2026-12-10' }],
  ...mehr,
});

describe('Liefertermin-Abfrage', () => {
  it('Summe und Abweichung', () => {
    expect(summe([{ menge: 10 }, { menge: '5' }, {}])).toBe(15);
    expect(abweichung([{ menge: 5, datum: '2026-12-01' }], [{ menge: '5', datum: '2026-12-01' }])).toBe(false);
    expect(abweichung([{ menge: 5, datum: '2026-12-01' }], [{ menge: 5, datum: '2026-12-02' }])).toBe(true);
  });

  it('Teillieferung mit passender Summe und frühestem Termin', () => {
    const s = gruppeStand(g(), [{ menge: 20, datum: '2026-12-18' }, { menge: 40, datum: '2026-12-04' }], '2026-11-30');
    expect(s).toMatchObject({ summe: 60, offen: 60, mengeWarnung: '', teillieferung: true, geaendert: true, ueberfaellig: false, terminNeu: '2026-12-04' });
  });

  it('Menge passt nicht, Termin überschritten, nichts geändert', () => {
    expect(gruppeStand(g(), [{ menge: 50, datum: '2026-12-10' }]).mengeWarnung).toBe('Summe 50 ≠ offen 60');
    expect(gruppeStand(g({ auftrag: { bestellt: 10, geliefert: 10 } }), [{ menge: 10, datum: '' }]).mengeWarnung).toBe('');
    expect(gruppeStand(g(), [{ menge: 60, datum: '2026-12-10' }], '2026-12-11').ueberfaellig).toBe(true);
    expect(gruppeStand(g(), [{ menge: 32, datum: '2026-11-27' }]).geaendert).toBe(false);
    expect(gruppeStand(g({ auftrag: null }), [{ menge: 5, datum: '' }]).mengeWarnung).toBe('');
  });
});
