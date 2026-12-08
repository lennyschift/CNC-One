import { describe, it, expect } from 'vitest';
import { laufendeTeile, anderswo, mehrfach } from './parallel.js';

const pos = (key, bauteilId, menge, extra = {}) => ({ key, menge, geliefert: 0, gefertigt: 0, termin: '', teil: { bauteilId }, ...extra });
const auftraege = [
  { id: 'AU-1', status: 'Offen', kundenbestellnr: '4500', kundeName: 'ZZ', positionen: [pos('a', 'BT-1', 10, { termin: '2027-02-01' }), pos('b', 'BT-2', 5)] },
  { id: 'AU-2', status: 'In Fertigung', kundenbestellnr: '4501', kundeName: 'ZZ', positionen: [pos('c', 'BT-1', 4, { termin: '2027-01-15' })] },
  { id: 'AU-3', status: 'Fertig', positionen: [pos('d', 'BT-1', 3)] },
  { id: 'AU-4', status: 'Offen', positionen: [pos('e', 'BT-2', 5, { geliefert: 5 }), pos('f', 'BT-2', 2, { entfallen: true })] },
];

describe('laufendeTeile', () => {
  it('sammelt offene Positionen je Bauteil, früheste zuerst', () => {
    const m = laufendeTeile(auftraege);
    expect(m.get('BT-1').map((x) => x.auftragId)).toEqual(['AU-2', 'AU-1']);
    expect(m.get('BT-2').map((x) => x.key)).toEqual(['b']); // geliefert und entfallen zählen nicht
  });
  it('anderswo lässt die Position selbst weg', () => {
    const m = laufendeTeile(auftraege);
    expect(anderswo(m, 'BT-1', 'AU-1', 'a').map((x) => x.auftragId)).toEqual(['AU-2']);
    expect(anderswo(m, 'BT-2', 'AU-1', 'b')).toEqual([]);
    expect(anderswo(m, '', 'AU-1')).toEqual([]);
  });
  it('mehrfach nur Bauteile mit mehr als einer Position', () => {
    expect([...mehrfach(laufendeTeile(auftraege)).keys()]).toEqual(['BT-1']);
  });
  it('Fertigungsbauteile ergänzen, auch ohne sichtbaren Auftrag', () => {
    const fbs = [
      { id: 'FB-1', auftragId: 'AU-1', auftragPosKey: 'a', status: 'In Fertigung', menge: 10, teil: { bauteilId: 'BT-1' } },
      { id: 'FB-9', auftragId: 'AU-9', auftragPosKey: 'z', status: 'Offen', menge: 7, teil: { bauteilId: 'BT-1' } },
      { id: 'FB-8', auftragId: 'AU-8', auftragPosKey: 'y', status: 'Fertig', menge: 7, teil: { bauteilId: 'BT-1' } },
    ];
    const m = laufendeTeile(auftraege, fbs);
    expect(m.get('BT-1').find((x) => x.auftragId === 'AU-1').fbId).toBe('FB-1');
    expect(m.get('BT-1').map((x) => x.auftragId).sort()).toEqual(['AU-1', 'AU-2', 'AU-9']);
    // nur Fertigung sichtbar
    expect(laufendeTeile([], fbs).get('BT-1').map((x) => x.fbId)).toEqual(['FB-1', 'FB-9']);
  });
});
