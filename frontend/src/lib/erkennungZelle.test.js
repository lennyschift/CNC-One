import { describe, it, expect } from 'vitest';
import { wiederholStand } from '../stores/wiederholung.js';

// (Die Zellen-Erkennung wird in feldregeln/erkennen.test.ts geprüft.)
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
