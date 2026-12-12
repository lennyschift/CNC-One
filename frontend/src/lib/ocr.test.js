import { describe, it, expect } from 'vitest';
import { elementeAusOcr, istScan } from './ocr.js';
import { zeilenAus, bestellungLesen } from './bestellung.js';

// Wort in tesseract-Form
const wort = (text, x0, x1, confidence = 90) => ({ text, confidence, bbox: { x0, x1, y0: 0, y1: 0 } });
const zeile = (y0, y1, words) => ({ bbox: { x0: 0, x1: 0, y0, y1 }, words });
const blocks = (...lines) => [{ paragraphs: [{ lines }] }];

describe('istScan', () => {
  it('erkennt Seiten ohne Text', () => {
    expect(istScan([{ elemente: [] }, { elemente: [] }])).toBe(true);
    expect(istScan([{ elemente: [{ text: 'x' }] }])).toBe(true);
    expect(istScan([{ elemente: Array.from({ length: 20 }, () => ({ text: 'a' })) }])).toBe(false);
    expect(istScan([])).toBe(false);
  });
});

describe('elementeAusOcr', () => {
  it('rechnet Pixel auf die Seite um, alle Wörter einer Zeile auf gleicher Höhe', () => {
    const el = elementeAusOcr(blocks(zeile(100, 140, [wort('Menge', 200, 300), wort('Ag', 400, 450)])), 1000, 2000);
    expect(el).toEqual([
      { text: 'Menge', x: 0.2, y: 0.05, b: 0.1, h: 0.015 },
      { text: 'Ag', x: 0.4, y: 0.05, b: 0.05, h: 0.015 },
    ]);
  });

  it('lässt unsichere Wörter und reine Striche weg', () => {
    const el = elementeAusOcr(blocks(zeile(0, 40, [wort('—', 0, 50), wort('Preis', 100, 200, 12), wort('10', 300, 340)])), 1000, 1000);
    expect(el.map((e) => e.text)).toEqual(['10']);
  });

  it('ohne Bildgröße nichts', () => {
    expect(elementeAusOcr(blocks(zeile(0, 40, [wort('a1', 0, 50)])), 0, 100)).toEqual([]);
  });

  it('eine gescannte Positionstabelle wird wie eine PDF mit Text gelesen', () => {
    // A4 bei 300 dpi: 2480 × 3508 Pixel, Schrift ca. 40 Pixel hoch
    const W = 2480, H = 3508;
    const seite = {
      breite: 595, hoehe: 842,
      elemente: elementeAusOcr(blocks(
        zeile(1000, 1050, [wort('Pos.', 200, 290), wort('Material', 400, 560), wort('Menge', 1300, 1430), wort('Preis', 1700, 1810), wort('Gesamt', 2050, 2200)]),
        zeile(1100, 1150, [wort('10', 200, 250), wort('123-456-789', 400, 700), wort('25', 1300, 1350), wort('ST', 1365, 1410), wort('12,50', 1700, 1820), wort('312,50', 2050, 2200)]),
        zeile(1200, 1250, [wort('20', 200, 250), wort('987-654-321', 400, 700), wort('4', 1300, 1330), wort('ST', 1345, 1390), wort('80,00', 1700, 1820), wort('320,00', 2050, 2200)]),
      ), W, H),
    };
    expect(zeilenAus([seite])).toHaveLength(3);
    const r = bestellungLesen([seite]);
    expect(r.positionen).toHaveLength(2);
    expect(r.positionen[0]).toMatchObject({ menge: 25, preis: 12.5 });
    expect(r.positionen[1]).toMatchObject({ menge: 4, preis: 80 });
  });
});
