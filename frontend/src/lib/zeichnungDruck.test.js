import { describe, it, expect } from 'vitest';
import { PDFDocument, degrees } from 'pdf-lib';
import { druckText, inPdf, mitNotizen } from './zeichnungDruck.js';

const K = { x: 10, y: 20, w: 300, h: 200 };
const ALLE = [
  { typ: 'marker', seite: 1, farbe: 'gelb', x: 0.1, y: 0.1, b: 0.2, h: 0.1 }, { typ: 'rahmen', seite: 1, farbe: 'rot', x: 0.5, y: 0.5, b: 0.2, h: 0.1 },
  { typ: 'pfeil', seite: 1, farbe: 'blau', x1: 0.1, y1: 0.8, x2: 0.4, y2: 0.6 }, { typ: 'freihand', seite: 2, farbe: 'gruen', punkte: [[0.1, 0.1], [0.2, 0.3], [0.4, 0.2]] },
  { typ: 'notiz', seite: 1, farbe: 'rot', x: 0.6, y: 0.1, text: 'ZZ Maß ⌀12 prüfen\nzweite Zeile 漢' },
];
async function pdf(dreh = 0) {
  const d = await PDFDocument.create();
  d.addPage([300, 200]).setRotation(degrees(dreh));
  d.addPage([200, 300]);
  return d.save();
}

describe('Zeichnung mit Notizen', () => {
  it('Ecke oben links der Anzeige bei jeder Seitendrehung', () => {
    expect(inPdf(K, 0, 0, 0)).toEqual([10, 220]);
    expect(inPdf(K, 90, 0, 0)).toEqual([10, 20]);
    expect(inPdf(K, 180, 0, 0)).toEqual([310, 20]);
    expect(inPdf(K, 270, 0, 0)).toEqual([310, 220]);
  });
  it('Ecke unten rechts der Anzeige bei jeder Seitendrehung', () => {
    expect(inPdf(K, 0, 300, 200)).toEqual([310, 20]);
    expect(inPdf(K, 90, 200, 300)).toEqual([310, 220]);
    expect(inPdf(K, 180, 300, 200)).toEqual([10, 220]);
    expect(inPdf(K, 270, 200, 300)).toEqual([10, 20]);
  });
  it('ersetzt Zeichen, die die Schrift nicht kennt', () => expect(druckText('⌀12 漢', new Set([...'Ø12 ?'].map((c) => c.codePointAt(0))))).toBe('Ø12 ?'));
  it('legt alle Arten auf eine lesbare PDF und übernimmt die Drehung', async () => {
    for (const r of [0, 90, 180, 270]) {
      const vorher = await pdf(r);
      const d = await PDFDocument.load(await mitNotizen(vorher, { markierungen: ALLE, drehung: 90 }));
      expect(d.getPageCount()).toBe(2);
      expect(d.getPage(0).getRotation().angle).toBe((r + 90) % 360);
      expect(d.getPage(1).getRotation().angle).toBe(90);
      expect(d.getPage(0).node.Contents().size()).toBeGreaterThan(0);
    }
  });
  it('meldet eine kaputte Datei verständlich', async () => { await expect(mitNotizen(new Uint8Array([1, 2, 3]))).rejects.toThrow('Notizen'); });
});
