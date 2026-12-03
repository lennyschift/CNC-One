import { describe, it, expect } from 'vitest';
import { vorschlag, einfuegen, verschieben, versetzen, groesseAusZug, passend, optSetzen, SPALTEN, ABSTAND_PX, ZEILE_PX } from './homeLayout.js';
import { FENSTER, KENNZAHLEN } from '../data/homeFenster.js';

const L = [{ id: 'a', typ: 'anfragen', b: 12, h: 10, opt: {} }, { id: 'b', typ: 'notiz', b: 4, h: 3, opt: {} }, { id: 'c', typ: 'fertigung', b: 6, h: 4, opt: {} }];

describe('Startseite: Anordnung', () => {
  it('Vorschlag je Rolle, ohne Preisrecht ohne Fenster mit Beträgen', () => {
    expect(vorschlag(['CNC Admin'])[0].typ).toBe('kennzahlen');
    expect(vorschlag(['CNC Fertigung']).map((f) => f.typ)).toEqual(['kennzahlen', 'fertigung', 'checkliste', 'liefertermine']);
    expect(vorschlag(['CNC Buchhaltung'], false).some((f) => f.typ === 'rechnungen')).toBe(false);
    const ids = vorschlag(['CNC Admin']).map((f) => f.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('Einfügen mit Standardgröße, am Ende oder nach einem Fenster', () => {
    const neu = einfuegen(L, 'kennzahlen', 'a');
    expect(neu.map((f) => f.typ)).toEqual(['anfragen', 'kennzahlen', 'notiz', 'fertigung']);
    expect(neu[1]).toMatchObject({ b: FENSTER.kennzahlen.b, h: FENSTER.kennzahlen.h });
    expect(neu[1].opt.kpis).toEqual(FENSTER.kennzahlen.opt.kpis);
    neu[1].opt.kpis.push('x');
    expect(FENSTER.kennzahlen.opt.kpis).not.toContain('x'); // Kopie, keine geteilte Liste
    expect(einfuegen(L, 'notiz').at(-1).typ).toBe('notiz');
  });

  it('Verschieben per Ziehen und per Knopf', () => {
    expect(verschieben(L, 'c', 'a').map((f) => f.id)).toEqual(['c', 'a', 'b']);
    expect(verschieben(L, 'a', 'c').map((f) => f.id)).toEqual(['b', 'c', 'a']);
    expect(verschieben(L, 'a', 'x')).toBe(L);
    expect(versetzen(L, 'b', -1).map((f) => f.id)).toEqual(['b', 'a', 'c']);
    expect(versetzen(L, 'a', -1)).toBe(L);
  });

  it('Größe aus dem Zug am Griff, eingerastet und begrenzt', () => {
    const breite = 1200;
    const spalte = (breite - (SPALTEN - 1) * ABSTAND_PX) / SPALTEN;
    const f = L[0];
    expect(groesseAusZug(f, f, 2 * (spalte + ABSTAND_PX), ZEILE_PX + ABSTAND_PX, breite)).toMatchObject({ b: 14, h: 11 });
    expect(groesseAusZug(f, f, 0.4 * spalte, 0, breite)).toMatchObject({ b: 12, h: 10 }); // unter halber Spalte: bleibt
    expect(groesseAusZug(f, f, -5000, -5000, breite)).toMatchObject({ b: FENSTER.anfragen.minB, h: FENSTER.anfragen.minH });
    expect(groesseAusZug(f, f, 5000, 5000, breite)).toMatchObject({ b: 24, h: 40 });
    expect(passend({ typ: 'notiz', b: 0, h: 0 })).toMatchObject({ b: FENSTER.notiz.b, h: FENSTER.notiz.h });
  });

  it('Einstellungen je Fenster', () => {
    expect(optSetzen(L, 'b', { text: 'Hallo' })[1].opt).toEqual({ text: 'Hallo' });
    expect(L[1].opt).toEqual({});
  });

  it('jede vorgeschlagene Kennzahl ist bekannt', () => {
    for (const k of FENSTER.kennzahlen.opt.kpis) expect(KENNZAHLEN[k]).toBeTruthy();
  });
});
