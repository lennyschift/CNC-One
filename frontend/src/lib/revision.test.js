import { describe, it, expect } from 'vitest';
import { altGegenNeu, stuecke, regelAnlernen, revisionAusName, revisionVergleichen, revisionPruefen } from './revision.js';

describe('Revision aus dem Dateinamen', () => {
  const regel = regelAnlernen('216039_10241758_dra_B.pdf', 3);
  it('zerlegt und lernt', () => {
    expect(stuecke('216039_10241758_dra_B.pdf')).toEqual(['216039', '10241758', 'dra', 'B']);
    expect(regel).toMatchObject({ anzahl: 4, vonHinten: 1 });
    expect(regelAnlernen('216039_10241758_dra_B.pdf', 2)).toBeNull(); // „dra“ ist keine Revision
  });
  it('liest gleich aufgebaute Namen', () => {
    expect(revisionAusName('215491_10231473_DRA_0.pdf', regel)).toBe('0');
    expect(revisionAusName('215491_10231463_IPT_a.step', regel)).toBe('A');
  });
  it('greift nicht bei anders aufgebauten Namen', () => {
    expect(revisionAusName('P28 939 215 AA THREAD PLATE.pdf', regel)).toBe('');
    expect(revisionAusName('4711_B.pdf', regel)).toBe('');
    expect(revisionAusName('216039_10241758_dra_Entwurf.pdf', regel)).toBe('');
    expect(revisionAusName('216039_10241758_dra_B.pdf', null)).toBe('');
  });
});

describe('Revisionen vergleichen', () => {
  it('ordnet Ziffern, Buchstaben, Doppelbuchstaben', () => {
    expect(revisionVergleichen('A', 'B')).toBeLessThan(0);
    expect(revisionVergleichen('Z', 'AA')).toBeLessThan(0);
    expect(revisionVergleichen('0', 'A')).toBeLessThan(0);
    expect(revisionVergleichen('2', '10')).toBeLessThan(0);
    expect(revisionVergleichen('Rev B', 'b')).toBe(0);
    expect(revisionVergleichen('', 'A')).toBeLessThan(0);
    expect(revisionVergleichen('A1', 'B')).toBeNull();
  });
  it('prüft gegen die bekannten Revisionen', () => {
    expect(revisionPruefen('B', ['A'], 'A').stufe).toBe('ok');
    expect(revisionPruefen('A', ['A', 'B'], 'B').stufe).toBe('gleich');
    expect(revisionPruefen('A', ['C'], 'C').stufe).toBe('warn');
    expect(revisionPruefen('B', [], '')).toBeNull();
  });
});

describe('altGegenNeu', () => {
  const neu = { revision: 'C', zeichnung: '/c.pdf', stepDatei: '/c.step' };
  it('vergleicht nur, was es auf beiden Seiten gibt', () => {
    const r = altGegenNeu({ revision: 'B', zeichnung: '/b.pdf', stepDatei: '' }, neu);
    expect(r.alt).toEqual({ revision: 'B', zeichnung: '/b.pdf', stepDatei: '' });
    expect(r.neu).toEqual({ revision: 'C', zeichnung: '/c.pdf', stepDatei: '' });
  });
  it('erkennt dieselbe Datei und fehlende Gegenstücke', () => {
    expect(altGegenNeu({ zeichnung: '/c.pdf' }, neu)).toMatchObject({ alt: null, gleich: true });
    expect(altGegenNeu({ stepDatei: '/b.step' }, { zeichnung: '/c.pdf' })).toMatchObject({ alt: null, gleich: false });
    expect(altGegenNeu({ zeichnung: '/b.pdf', stepDatei: '/c.step' }, neu).alt).toEqual({ revision: '', zeichnung: '/b.pdf', stepDatei: '' });
  });
});
