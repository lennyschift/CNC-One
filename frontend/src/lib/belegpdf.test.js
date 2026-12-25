import { describe, it, expect } from 'vitest';
import { dateiName } from './belegpdf.js';

describe('Dateiname zum Herunterladen', () => {
  it('Endung bleibt oder kommt dazu', () => {
    expect(dateiName('ZZ-100.pdf')).toBe('ZZ-100.pdf');
    expect(dateiName('ZZ-100.PDF')).toBe('ZZ-100.PDF');
    expect(dateiName('ZZ-100 Rev. B')).toBe('ZZ-100 Rev. B.pdf');
  });
  it('ohne verbotene Zeichen, nie leer', () => {
    expect(dateiName('a/b:c.pdf')).toBe('a-b-c.pdf');
    expect(dateiName('')).toBe('Zeichnung.pdf');
  });
});
