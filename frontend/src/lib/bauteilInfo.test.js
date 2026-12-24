import { describe, it, expect } from 'vitest';
import { bauteilInfo, materialText, mengenText } from './bauteilInfo.js';

describe('Bauteil-Info in der großen Ansicht', () => {
  it('zeigt nur, was eingetragen ist', () => {
    const teil = { teilenummer: ' ZZ-1 ', zeichnungsnr: '', revision: 'B', name: 'Halter', menge: 1500, staffel: { aktiv: false, stufen: [{ menge: 5 }] }, material: '3.4365' };
    expect(bauteilInfo(teil).map((x) => `${x.label}: ${x.wert}`)).toEqual(['Teilenummer: ZZ-1', 'Rev.: B', 'Bezeichnung: Halter', 'Stückzahl: 1.500 Stk', 'Material: 3.4365']);
    expect(bauteilInfo(null)).toEqual([]);
  });
  it('nennt bei Staffeln alle Mengen', () => {
    expect(mengenText({ menge: 10, staffel: { aktiv: true, stufen: [{ menge: 5 }, { menge: '25' }, { menge: 0 }, { menge: 25 }] } })).toBe('5 / 25 Stk');
    expect(mengenText({ menge: 10, staffel: { aktiv: true, stufen: [] } })).toBe('10 Stk');
  });
  it('Material mit Zustand und Kundennorm, ohne Doppelung', () => {
    expect(materialText({ material: 'EN AW-7075', roh: { zustand: 'T651', anforderungen: { spezifikation: 'ZZ-NORM-1' } } })).toBe('EN AW-7075 · T651 · ZZ-NORM-1');
    expect(materialText({ material: 'EN AW-7075 T651', roh: { zustand: 'T651' } })).toBe('EN AW-7075 T651');
  });
});
