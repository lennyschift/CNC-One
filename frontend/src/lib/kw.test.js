import { describe, it, expect } from 'vitest';
import { isoWoche, montagDerKw, wochenImJahr, kwText, datumText, datumMitKw, eingabeDeuten, monatsWochen, alsDatum } from './kw.js';

describe('Kalenderwoche (ISO 8601)', () => {
  it('KW zu einem Datum, auch über den Jahreswechsel', () => {
    expect(isoWoche('2026-11-30')).toEqual({ jahr: 2026, kw: 49 });
    expect(isoWoche('2026-12-03')).toEqual({ jahr: 2026, kw: 49 });
    expect(isoWoche('2026-01-01')).toEqual({ jahr: 2026, kw: 1 }); // Donnerstag
    expect(isoWoche('2027-01-01')).toEqual({ jahr: 2026, kw: 53 }); // Freitag gehört noch zur letzten KW 2026
    expect(isoWoche('2024-12-30')).toEqual({ jahr: 2025, kw: 1 });
    expect(isoWoche('2021-01-03')).toEqual({ jahr: 2020, kw: 53 });
    expect(isoWoche('')).toBeNull();
  });

  it('Montag einer KW und Wochen je Jahr', () => {
    expect(montagDerKw(2026, 49)).toBe('2026-11-30');
    expect(montagDerKw(2026, 1)).toBe('2025-12-29');
    expect(montagDerKw(2025, 1)).toBe('2024-12-30');
    expect(montagDerKw(2026, 53)).toBe('2026-12-28');
    expect(montagDerKw(2027, 53)).toBeNull();
    expect([wochenImJahr(2026), wochenImJahr(2027), wochenImJahr(2020)]).toEqual([53, 52, 53]);
  });

  it('Texte', () => {
    expect(kwText('2026-12-03', 2026)).toBe('KW 49');
    expect(kwText('2027-01-05', 2026)).toBe('KW 1/2027');
    expect(datumText('2026-12-03')).toBe('03.12.2026');
    expect(datumMitKw('2026-11-30', { wochentag: true })).toBe('Mo 30.11.2026 · KW 49');
    expect(alsDatum('2026-02-30')).toBeNull();
  });

  it('Eingaben deuten: Tag oder KW', () => {
    const heute = new Date(2026, 11, 3); // 03.12.2026, KW 49
    expect(eingabeDeuten('30.11.2026', heute)).toBe('2026-11-30');
    expect(eingabeDeuten('5.1.27', heute)).toBe('2027-01-05');
    expect(eingabeDeuten('24.12.', heute)).toBe('2026-12-24');
    expect(eingabeDeuten('2412', heute)).toBe('2026-12-24');
    expect(eingabeDeuten('24122027', heute)).toBe('2027-12-24');
    expect(eingabeDeuten('2026-11-30', heute)).toBe('2026-11-30');
    expect(eingabeDeuten('KW 51', heute)).toBe('2026-12-14');
    expect(eingabeDeuten('kw2', heute)).toBe('2027-01-11'); // KW 2 im Dezember = nächstes Jahr
    expect(eingabeDeuten('KW 40', heute)).toBe('2026-09-28'); // kurz zurück bleibt im Jahr
    expect(eingabeDeuten('kw 3/2028', heute)).toBe('2028-01-17');
    expect(eingabeDeuten('KW 10 27', heute)).toBe('2027-03-08');
    expect(eingabeDeuten('heute', heute)).toBe('2026-12-03');
    expect(eingabeDeuten('morgen', heute)).toBe('2026-12-04');
    expect(eingabeDeuten('', heute)).toBe('');
    expect(eingabeDeuten('31.02.2026', heute)).toBeNull();
    expect(eingabeDeuten('KW 60', heute)).toBeNull();
    expect(eingabeDeuten('irgendwas', heute)).toBeNull();
  });

  it('Kalenderblatt beginnt am Montag mit KW je Zeile', () => {
    const w = monatsWochen(2026, 11); // Dezember 2026
    expect(w[0]).toMatchObject({ kw: 49, jahr: 2026 });
    expect(w[0].tage[0]).toMatchObject({ iso: '2026-11-30', imMonat: false });
    expect(w.at(-1).kw).toBe(53);
    expect(w.at(-1).tage.at(-1).iso).toBe('2027-01-03');
    expect(monatsWochen(2026, 1).length).toBe(4 + 1); // Februar 2026: 5 Zeilen
  });
});
