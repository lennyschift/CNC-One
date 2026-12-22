import { describe, it, expect } from 'vitest';
import { auswertung, positionsGrund, abweichend, zeitraum, OHNE_GRUND } from './absage.js';

const pos = (key, gesamt) => ({ key, ergebnis: { gesamt } });
const ang = (id, absage, positionen, status = 'Abgelehnt') => ({ id, status, absage, positionen, netto: positionen.reduce((s, p) => s + p.ergebnis.gesamt, 0) });

describe('Absagegrund', () => {
  const a = ang('A', { text: 'Projekt gestoppt', am: '2026-11-10T09:00:00', positionen: { t2: { grund: 'zu-teuer', text: 'Zu teuer' } } }, [pos('t1', 100), pos('t2', 50.5)]);
  const b = ang('B', { text: 'Zu teuer', am: '2026-12-01T09:00:00', positionen: {} }, [pos('t1', 200)]);
  const c = ang('C', { text: '', am: '2025-05-01T09:00:00', positionen: {} }, [pos('t1', 10)]);
  const offen = ang('D', null, [pos('t1', 999)], 'Gesendet');

  it('Grund je Position: abweichend, sonst vom Angebot', () => {
    expect(positionsGrund(a, 't1')).toBe('Projekt gestoppt');
    expect(positionsGrund(a, 't2')).toBe('Zu teuer');
    expect(positionsGrund(c, 't1')).toBe(OHNE_GRUND);
    expect(positionsGrund(offen, 't1')).toBe('');
    expect(abweichend(a)).toBe(true);
    expect(abweichend(b)).toBe(false);
  });

  it('zählt Angebote und Werte je Grund, nach Wert sortiert', () => {
    const r = auswertung([a, b, c, offen]);
    expect(r.anzahl).toBe(3);
    expect(r.wert).toBe(360.5);
    expect(r.zeilen.map((z) => [z.grund, z.angebote, z.positionen, z.wert])).toEqual([
      ['Zu teuer', 2, 2, 250.5],
      ['Projekt gestoppt', 1, 1, 100],
      [OHNE_GRUND, 1, 1, 10],
    ]);
    expect(r.zeilen[0].anteil).toBeCloseTo(250.5 / 360.5);
  });

  it('Zeitraum nach Absagedatum', () => {
    const heute = new Date(2026, 11, 17);
    expect(zeitraum('jahr', heute)).toEqual({ von: '2026-01-01', bis: '' });
    expect(zeitraum('vorjahr', heute)).toEqual({ von: '2025-01-01', bis: '2025-12-31' });
    expect(zeitraum('90t', heute)).toEqual({ von: '2026-09-19', bis: '' });
    expect(zeitraum('alle', heute)).toEqual({ von: '', bis: '' });
    const r = auswertung([a, b, c], zeitraum('vorjahr', heute));
    expect(r.zeilen.map((z) => z.grund)).toEqual([OHNE_GRUND]);
    expect(auswertung([a, b, c], { von: '2026-11-15', bis: '' }).anzahl).toBe(1);
  });
});
