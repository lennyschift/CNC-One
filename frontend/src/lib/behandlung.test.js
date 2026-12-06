import { describe, it, expect } from 'vitest';
import { behandlungFinden, behandlungText, lieferantPasst, lieferantenVorschlag, bedarfAusArbeitsgang } from './behandlung.js';

const ARTEN = [
  { name: 'Drehen', typ: 'intern', eigenschaften: [] },
  { name: 'Eloxieren', typ: 'fremd', schreibweisen: ['Eloxal', 'anodisiert', 'anodized'], eigenschaften: [
    { name: 'Farbe', werte: ['natur (E6/EV1)', 'schwarz', 'rot'] }, { name: 'Schichtdicke', werte: ['10 µm', '20 µm'] },
  ] },
  { name: 'Hartcoatieren', typ: 'fremd', schreibweisen: ['Hartanodisiert', 'hard anodized'], eigenschaften: [{ name: 'Farbe', werte: ['natur', 'schwarz'] }, { name: 'Schichtdicke', werte: ['50 µm'] }] },
  { name: 'Härten', typ: 'fremd', schreibweisen: ['gehärtet'], eigenschaften: [{ name: 'Verfahren', werte: ['Einsatzhärten', 'Vergüten'] }, { name: 'Härte', werte: ['58-62 HRC'] }] },
];

describe('Behandlung im Zeichnungstext', () => {
  it('Behandlung über Schreibweisen, Werte je Eigenschaft', () => {
    expect(behandlungFinden('Eloxal schwarz 20µm', ARTEN)).toEqual({ art: 'Eloxieren', werte: { Farbe: 'schwarz', Schichtdicke: '20 µm' } });
    expect(behandlungFinden('anodized natur, entgratet', ARTEN)).toEqual({ art: 'Eloxieren', werte: { Farbe: 'natur (E6/EV1)' } });
    // der längere Begriff gewinnt: „hard anodized“ ist Hartcoatieren, nicht Eloxieren
    expect(behandlungFinden('HARD ANODIZED BLACK 50 um', ARTEN)).toEqual({ art: 'Hartcoatieren', werte: { Schichtdicke: '50 µm' } });
    // Maß, das nicht in der Liste steht, wird so übernommen
    expect(behandlungFinden('Eloxieren rot 15 µm', ARTEN).werte).toEqual({ Farbe: 'rot', Schichtdicke: '15 µm' });
    expect(behandlungFinden('einsatzgehärtet 58-62 HRC', ARTEN)).toBeNull(); // „gehärtet“ nur als ganzes Wort
    expect(behandlungFinden('gehärtet, Einsatzhärten 58 HRC', ARTEN)).toEqual({ art: 'Härten', werte: { Verfahren: 'Einsatzhärten', Härte: '58-62 HRC' } });
    expect(behandlungFinden('ohne Oberfläche', ARTEN)).toBeNull();
    expect(behandlungText({ art: 'Eloxieren', werte: { Farbe: 'schwarz', Schichtdicke: '20 µm' } })).toBe('Eloxieren: schwarz, 20 µm');
  });
});

describe('Passende Lieferanten', () => {
  const L = [
    { id: 'a', name: 'Eloxal A', leistungen: { behandlungen: [{ art: 'Eloxieren', werte: { Farbe: ['natur (E6/EV1)', 'schwarz'] } }] } },
    { id: 'b', name: 'Bunt B', leistungen: { behandlungen: [{ art: 'Eloxieren', werte: {} }] } },
    { id: 'c', name: 'Alt C', leistung: 'Eloxieren, Härten' },
    { id: 'm', name: 'Metall M', leistungen: { iso: ['N'], werkstoffe: ['1.4301'] } },
  ];
  it('Behandlung mit Einschränkung je Eigenschaft, Freitext', () => {
    const rot = bedarfAusArbeitsgang({ name: 'Eloxieren', eigenschaften: { Farbe: 'rot', Schichtdicke: '20 µm' } });
    expect(lieferantenVorschlag(L, [rot])).toEqual({ b: ['Eloxieren rot, 20 µm'], c: ['laut Leistung „Eloxieren, Härten“'] });
    expect(lieferantPasst(L[0], { art: 'Eloxieren', werte: { Farbe: 'natur' } })).toBe('Eloxieren natur');
    expect(lieferantPasst(L[0], { art: 'Hartcoatieren', werte: {} })).toBe('');
  });
  it('Rohmaterial über ISO-Gruppe oder Werkstoff', () => {
    expect(lieferantPasst(L[3], { werkstoff: 'EN AW-7075', iso: 'N' })).toBe('ISO N');
    expect(lieferantPasst(L[3], { werkstoff: '1.4301', iso: 'M' })).toBe('1.4301');
    expect(lieferantPasst(L[3], { werkstoff: '1.0503', iso: 'P' })).toBe('');
    expect(lieferantPasst(L[0], { werkstoff: 'EN AW-7075', iso: 'N' })).toBe('');
  });
});
