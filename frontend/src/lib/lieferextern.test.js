import { describe, it, expect } from 'vitest';
import { vorauswahl, jeLieferant } from './lieferextern.js';

const z = (fertigungId, agId, lieferant, bereit, sendungId = '') => ({ fertigungId, agId, lieferant, bereit, sendungId });
const liste = [z('FB-1', 'a', 'Elox', 0), z('FB-2', 'a', 'Elox', 5), z('FB-3', 'b', 'Härte', 3), z('FB-4', 'c', '', 2)];
const aktiv = (r) => r.liste.filter((x) => x.aktiv).map((x) => x.fertigungId);

describe('Lieferschein an Lieferanten', () => {
  it('ohne Vorgabe: erster Lieferant mit versandbereiter Ware', () => {
    const r = vorauswahl(liste);
    expect([r.lieferant, aktiv(r)]).toEqual(['Elox', ['FB-2']]);
    expect(aktiv(vorauswahl(liste, { lieferant: 'Härte' }))).toEqual(['FB-3']);
    expect(vorauswahl([])).toEqual({ lieferant: '', liste: [] });
  });

  it('aus der Fertigung: genau dieser Arbeitsgang, auch wenn noch nichts bereit ist', () => {
    const r = vorauswahl(liste, { fertigungId: 'FB-1', agId: 'a' });
    expect([r.lieferant, aktiv(r)]).toEqual(['Elox', ['FB-1']]);
    // Arbeitsgang ohne Lieferant: nicht irgendeinen vorschlagen
    expect(vorauswahl(liste, { fertigungId: 'FB-4', agId: 'c' }).lieferant).toBe('');
  });

  it('eine bestimmte Sendung', () => {
    const s = [z('FB-1', 'a', 'Elox', 2, 's1'), z('FB-1', 'a', 'Elox', 0, 's2')];
    expect(vorauswahl(s, { fertigungId: 'FB-1', agId: 'a', sendungId: 's2' }).liste.map((x) => x.aktiv)).toEqual([false, true]);
  });

  it('gruppiert je Lieferant, versandbereite zuerst', () => {
    const g = jeLieferant([z('FB-9', 'x', 'Alpha', 0), ...liste]);
    expect(g.map((x) => [x.lieferant, x.positionen, x.bereit])).toEqual([['', 1, 2], ['Elox', 1, 5], ['Härte', 1, 3], ['Alpha', 0, 0]]);
  });
});
