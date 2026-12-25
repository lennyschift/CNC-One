import { describe, it, expect } from 'vitest';
import { auswahlListe, filterText, filterWerte, passtSpalte, spaltenFiltern, spaltenOrdnen, spaltenSortieren, spaltenTyp, verschieben } from './tabelle.js';

const S = [
  { key: 'name', label: 'Name' }, { key: 'kunde', label: 'Kunde' }, { key: 'netto', label: 'Netto' }, { key: 'datum', label: 'Datum' },
  { key: 'teile', label: 'Bauteile', wert: (x) => x.teile.length, filter: (x) => x.teile },
];
const [NAME, KUNDE, NETTO, DATUM, TEILE] = S;
const Z = [
  { name: 'A', kunde: 'ZZ Beta', netto: 100, datum: '2026-12-01T10:00:00', teile: ['Welle', 'Welle', 'Deckel'] },
  { name: 'B', kunde: 'ZZ Alpha', netto: 50, datum: '2026-12-10', teile: ['Welle'] },
  { name: 'C', kunde: 'ZZ Beta', netto: 0, datum: '', teile: [] },
  { name: 'D', kunde: '', netto: 200, datum: '2026-11-05', teile: ['Flansch'] },
];
const namen = (l) => l.map((x) => x.name).join('');

describe('Spaltenfilter', () => {
  it('erkennt die Art der Spalte', () => {
    expect(S.map((s) => spaltenTyp(s, Z))).toEqual(['auswahl', 'auswahl', 'zahl', 'datum', 'auswahl']);
    expect(spaltenTyp(NAME, [])).toBe('auswahl');
  });
  it('häufigste Werte zuerst, Leere extra', () => {
    expect(auswahlListe(KUNDE, Z)).toEqual({ leer: 1, optionen: [{ wert: 'ZZ Beta', anzahl: 2 }, { wert: 'ZZ Alpha', anzahl: 1 }] });
    expect(auswahlListe(TEILE, Z).optionen).toEqual([{ wert: 'Welle', anzahl: 2 }, { wert: 'Deckel', anzahl: 1 }, { wert: 'Flansch', anzahl: 1 }]);
    expect(auswahlListe(KUNDE, [Z[1]], ['ZZ Weg']).optionen.map((o) => o.anzahl)).toEqual([1, 0]);
  });
  it('Auswahl, Leere, Text', () => {
    expect(namen(Z.filter((x) => passtSpalte(KUNDE, x, { typ: 'auswahl', werte: ['ZZ Beta'] })))).toBe('AC');
    expect(namen(Z.filter((x) => passtSpalte(KUNDE, x, { typ: 'auswahl', werte: ['ZZ Alpha'], leer: true })))).toBe('BD');
    expect(namen(Z.filter((x) => passtSpalte(TEILE, x, { typ: 'text', text: 'LL' })))).toBe('AB');
    expect(namen(Z.filter((x) => passtSpalte(KUNDE, x, { typ: 'auswahl', werte: [] })))).toBe('ABCD');
  });
  it('Zahl und Datum von/bis, 0 ist ein Wert', () => {
    expect(namen(Z.filter((x) => passtSpalte(NETTO, x, { typ: 'zahl', von: 0, bis: 100 })))).toBe('ABC');
    expect(namen(Z.filter((x) => passtSpalte(DATUM, x, { typ: 'datum', von: '2026-12-01', bis: '2026-12-01' })))).toBe('A');
    expect(namen(Z.filter((x) => passtSpalte(DATUM, x, { typ: 'datum', leer: true })))).toBe('C');
  });
  it('mehrere Spalten zusammen, die eigene für ihre Liste ausgenommen', () => {
    const f = [{ key: 'kunde', typ: 'auswahl', werte: ['ZZ Beta'] }, { key: 'netto', typ: 'zahl', von: 10 }, { key: 'gibtsnicht', typ: 'text', text: 'x' }];
    expect(namen(spaltenFiltern(S, Z, f))).toBe('A');
    expect(namen(spaltenFiltern(S, Z, f, 'kunde'))).toBe('ABD');
  });
  it('Ja/Nein als Text', () => expect(filterWerte({ key: 'an' }, { an: false })).toEqual(['nein']));
  it('Beschreibung', () => {
    expect(filterText(KUNDE, { typ: 'auswahl', werte: ['a', 'b', 'c', 'd'] })).toBe('Kunde: a, b, c +1');
    expect(filterText(DATUM, { typ: 'datum', von: '2026-12-01', bis: '', leer: true })).toBe('Datum: ab 01.12.2026 oder ohne Angabe');
  });
});

describe('Sortierung und Reihenfolge', () => {
  it('Leere bleiben am Ende', () => {
    expect(namen(spaltenSortieren(S, Z, { pfad: 'datum', richtung: 'auf' }))).toBe('DABC');
    expect(namen(spaltenSortieren(S, Z, { pfad: 'datum', richtung: 'ab' }))).toBe('BADC');
    expect(spaltenSortieren(S, Z, null)).toBe(Z);
  });
  it('gespeicherte Reihenfolge, neue und entfallene Spalten', () => {
    const k = (l) => l.map((s) => s.key).join(' ');
    expect(k(spaltenOrdnen(S, ['kunde', 'weg', 'name', 'netto', 'teile']))).toBe('kunde name netto datum teile');
    expect(k(spaltenOrdnen(S, ['teile', 'kunde']))).toBe('name teile kunde netto datum');
    expect(spaltenOrdnen(S, [])).toBe(S);
  });
  it('verschieben', () => {
    expect(verschieben(['a', 'b', 'c'], 'a', 'c')).toEqual(['b', 'a', 'c']);
    expect(verschieben(['a', 'b', 'c'], 'a', 'c', true)).toEqual(['b', 'c', 'a']);
    expect(verschieben(['a', 'b'], 'x', 'a')).toEqual(['a', 'b']);
  });
});
