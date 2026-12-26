import { describe, expect, it } from 'vitest';
import { fehltAnAdresse, ohneERechnung, rechnungsadresse } from './rechnungsadresse.js';

const a = (typ, plz, ort, strasse = 'Weg 1', standard = false) => ({ typ, plz, ort, strasse, standard });

describe('Rechnungsadresse des Kunden', () => {
  it('nimmt die Standardadresse für Rechnungen, nicht die Lieferadresse', () => {
    const k = { adressen: [a('Lieferung', '1', 'L', 'x', true), a('Rechnung', '2', 'R'), a('Rechnung', '3', 'S', 'y', true)] };
    expect(rechnungsadresse(k).plz).toBe('3');
    expect(rechnungsadresse({ adressen: [a('Lieferung', '1', 'L')] }).plz).toBe('1');
    expect(rechnungsadresse({ adressen: [] })).toBeNull();
  });
  it('sagt, was fehlt', () => {
    expect(fehltAnAdresse({ adressen: [a('Rechnung', ' ', 'Ort')] })).toEqual(['PLZ']);
    expect(fehltAnAdresse({})).toEqual(['PLZ', 'Ort', 'Straße']);
    expect(ohneERechnung({ adressen: [a('Rechnung', '72461', 'Albstadt', '')] })).toBe(false);
    expect(ohneERechnung({ adressen: [a('Rechnung', '', 'Albstadt')] })).toBe(true);
  });
});
