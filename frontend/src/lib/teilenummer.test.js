import { describe, it, expect } from 'vitest';
import { teilenummerTrennen, nummerSchluessel } from './teilenummer.js';

const t = (s) => { const r = teilenummerTrennen(s); return [r.teilenummer, r.name, r.revision]; };

describe('Teilenummer und Name aus dem Dateinamen', () => {
  it('VW-Schema mit Index, Rest ist der Name', () => {
    expect(t('P28 939 215 AA THREAD PLATE.pdf')).toEqual(['P28 939 215 AA', 'THREAD PLATE', '']);
    expect(t('P28 939 215 THREAD PLATE.pdf')).toEqual(['P28 939 215', 'THREAD PLATE', '']);
    expect(t('P27.135.322_Distanzhuelse_Rev3.pdf')).toEqual(['P27.135.322', 'Distanzhuelse', '3']);
    expect(t('8W0.121.251.B Halter.stp')).toEqual(['8W0.121.251.B', 'Halter', '']);
  });

  it('Nummern mit Bindestrichen, mit oder ohne Name', () => {
    expect(t('BMW-00011-90-3-001.pdf')).toEqual(['BMW-00011-90-3-001', '', '']);
    expect(t('BMW-00011-90-1-001 Distanzblech.pdf')).toEqual(['BMW-00011-90-1-001', 'Distanzblech', '']);
    expect(t('ZZ8115283G_SLEEVE_D9,9 L14,2.pdf')).toEqual(['ZZ8115283G', 'SLEEVE D9,9 L14,2', '']);
  });

  it('Name vorne, Nummer hinten; Maße sind keine Nummer', () => {
    expect(t('Distanzhuelse 4711.pdf')).toEqual(['4711', 'Distanzhuelse', '']);
    expect(t('Dorn Ø8,5 12345-01.pdf')).toEqual(['12345-01', 'Dorn Ø8,5', '']);
    expect(t('Platte 20x30.pdf')).toEqual(['', 'Platte 20x30', '']);
  });

  it('Index-Kürzel nur direkt hinter der Nummer, Füllwörter und Revision fallen weg', () => {
    expect(t('4711 A Welle.pdf')).toEqual(['4711 A', 'Welle', '']);
    expect(t('Zeichnung_4711.pdf')).toEqual(['4711', '', '']);
    expect(t('F31.683.122 Index C Lagerbock.pdf')).toEqual(['F31.683.122', 'Lagerbock', 'C']);
    expect(t('12-345 Flansch Rev B.pdf')).toEqual(['12-345', 'Flansch', 'B']);
  });

  it('ohne Nummer bleibt nur der Name', () => {
    expect(t('Neues Bauteil')).toEqual(['', 'Neues Bauteil', '']);
    expect(t('')).toEqual(['', '', '']);
  });

  it('Vergleichsschlüssel ohne Trennzeichen', () => {
    expect(nummerSchluessel('P28 939 215 AA')).toBe(nummerSchluessel('p28939215-aa'));
  });
});
