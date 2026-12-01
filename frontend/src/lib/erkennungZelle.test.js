import { describe, it, expect } from 'vitest';
import { erkennen, lernregel, regelnAus } from './erkennung.js';
import { wiederholStand } from '../stores/wiederholung.js';

// Erfundenes Schriftfeld in pt (Seite 842 × 842): Zeile „Gez. | Datum | Name“, darunter „Werkstoff“ über die ganze Breite,
// darunter der Wert. Elemente wie aus zeichnungLesen: Lage als Anteil der Seite.
const W = 842;
const el = (text, x, y, b, h = 7) => ({ text, x: x / W, y: y / W, b: b / W, h: h / W });
const SEITE = {
  breite: W,
  hoehe: W,
  linien: {
    h: [700, 715, 730, 760].map((y) => ({ y, x0: 400, x1: 600 })),
    v: [...[400, 600].map((x) => ({ x, y0: 700, y1: 760 })), ...[460, 520].map((x) => ({ x, y0: 700, y1: 715 }))],
  },
  elemente: [el('Gez.', 405, 704, 15), el('12.03.26', 470, 704, 35), el('Muster', 530, 704, 30), el('Werkstoff', 405, 717, 35, 6), el('1.4404 (X2CrNiMo17-12-2)', 410, 740, 120, 8)],
};

describe('Angaben aus dem Schriftfeld über Stichwort und Zelle', () => {
  it('Werkstoff steht in der Zelle darunter, der Konstrukteur rechts neben „Gez.“ (ohne Datum)', () => {
    const r = erkennen(SEITE);
    expect(r.felder.werkstoff).toMatchObject({ wert: '1.4404 (X2CrNiMo17-12-2)', sicherheit: 'hoch', quelle: 'Schriftfeld (Zelle)' });
    expect(r.felder.konstrukteur).toMatchObject({ wert: 'Muster', quelle: 'Schriftfeld (Zelle)' });
    expect(r.werkstoffNr).toBe('1.4404');
  });

  it('Anlernen merkt Stichwort und Richtung, keine Lage auf dem Blatt', () => {
    const regel = lernregel(SEITE, SEITE.elemente[4]);
    expect(regel).toMatchObject({ stichwort: 'werkstoff', zelle: 'unten' });
    expect(regelnAus(regel)).toEqual([{ stichwort: 'werkstoff', zelle: 'unten' }]);
  });

  it('eine angelernte Zellen-Regel findet den Wert auch an anderer Stelle (anderes Blatt)', () => {
    const verschoben = {
      ...SEITE,
      linien: { h: SEITE.linien.h.map((l) => ({ ...l, y: l.y - 300, x0: l.x0 - 300, x1: l.x1 - 300 })), v: SEITE.linien.v.map((l) => ({ ...l, x: l.x - 300, y0: l.y0 - 300, y1: l.y1 - 300 })) },
      elemente: SEITE.elemente.map((e) => ({ ...e, x: e.x - 300 / W, y: e.y - 300 / W })),
    };
    const r = erkennen(verschoben, '', { felder: { werkstoff: [{ stichwort: 'werkstoff', zelle: 'unten' }] } });
    expect(r.felder.werkstoff).toMatchObject({ wert: '1.4404 (X2CrNiMo17-12-2)', quelle: 'Kundenvorlage' });
  });

  it('ohne Linien gilt weiter die Nachbarsuche', () => {
    const r = erkennen({ ...SEITE, linien: undefined });
    expect(r.felder.werkstoff?.quelle).not.toBe('Schriftfeld (Zelle)');
  });
});

describe('Wiederholteil-Zeichen', () => {
  const d = {
    frueher: false,
    fertigungen: [{ id: 'FB-2', auftrag: 'AUF-2', status: 'In Fertigung', produziert: 0, datum: '2026-11-01' }, { id: 'FB-1', auftrag: 'AUF-1', status: 'Fertig', produziert: 10, datum: '2026-10-01' }],
    angebote: [{ id: 'ANG-2', status: 'Bestellt', datum: '2026-10-20' }, { id: 'ANG-1', status: 'Gesendet', datum: '2026-09-01' }],
  };
  it('grün, wenn schon gefertigt (ohne die eigene Fertigung)', () => {
    expect(wiederholStand(d, { fertigung: 'FB-2' }).art).toBe('gefertigt');
    expect(wiederholStand(d, { fertigung: 'FB-1', auftrag: 'AUF-1' }).art).toBe('kalkuliert');
  });
  it('orange, wenn nur kalkuliert; nichts, wenn nur das eigene Angebot', () => {
    const nurAngebot = { ...d, fertigungen: [] };
    expect(wiederholStand(nurAngebot, { angebot: 'ANG-2' }).art).toBe('kalkuliert');
    expect(wiederholStand({ ...nurAngebot, angebote: [d.angebote[0]] }, { angebot: 'ANG-2' }).art).toBe('');
  });
  it('von Hand „schon gefertigt (vor CNC One)“ zählt als gefertigt', () => {
    expect(wiederholStand({ frueher: true, fertigungen: [], angebote: [] }).art).toBe('gefertigt');
    expect(wiederholStand(null, { frueher: true }).art).toBe('gefertigt');
  });
});
