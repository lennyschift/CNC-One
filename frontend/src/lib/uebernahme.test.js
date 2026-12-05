import { describe, it, expect } from 'vitest';
import { mailDateien, bauteileVorschlagen, mengenEingabe } from './uebernahme.js';
import { mengenAusText, terminAusText } from './mailanfrage.js';

describe('Anfrage ohne Tabelle: Angaben aus Mailtext und Dateiname', () => {
  const dateien = [{ name: 'ZZ-N001005608.pdf', art: 'Zeichnung', url: '/a' }, { name: 'ZZ-N001005608.stp', art: 'STEP', url: '/b' }];
  const text = 'Hallo,\nbitte Angebot für die Auswerferstange, Mengen 5-8-10-12 Stück.\nLiefertermin: 20.03.2027\nGruß';

  it('Staffel aus dem Text, Termin, Dateiname als Teilenummer', () => {
    const [b] = bauteileVorschlagen({ dateien, text });
    expect(b.pfade).toEqual(['ZZ-N001005608.pdf', 'ZZ-N001005608.stp']);
    expect(b.werte).toMatchObject({ teilenummer: 'ZZ-N001005608', menge: [5, 8, 10, 12], liefertermin: '2027-03-20' });
    expect(b.quelle).toMatchObject({ teilenummer: 'Dateiname', menge: 'Mailtext', liefertermin: 'Mailtext' });
  });

  it('Dateiname ist beim Kunden die Zeichnungsnummer: Teilenummer bleibt leer (kommt aus der Zeichnung)', () => {
    const [b] = bauteileVorschlagen({ dateien, text, dateiRolle: 'zeichnungsnr' });
    expect(b.werte.zeichnungsnr).toBe('ZZ-N001005608');
    expect(b.werte.teilenummer).toBeUndefined();
  });

  it('Zeile der Tabelle geht vor Text und Dateiname', () => {
    const [b] = bauteileVorschlagen({
      dateien, text,
      tabellenZeilen: [{ datei: 'ZZ-N001005608.pdf', werte: { teilenummer: '9308954', bezeichnung: 'Auswerferstange', zeichnungsnr: '1-N 001 005 608', revision: '', menge: [5, 10], liefertermin: '' } }],
    });
    expect(b.werte).toMatchObject({ teilenummer: '9308954', name: 'Auswerferstange', zeichnungsnr: '1-N 001 005 608', menge: [5, 10], liefertermin: '2027-03-20' });
    expect(b.quelle).toMatchObject({ teilenummer: 'Tabelle', menge: 'Tabelle', liefertermin: 'Mailtext' });
  });

  it('eine Mengenangabe ohne Bauteil gilt für alle, sonst nur die eigene Zeile', () => {
    const zwei = [...dateien, { name: 'ZZ-N001009999 Halter.pdf', art: 'Zeichnung', url: '/c' }];
    expect(bauteileVorschlagen({ dateien: zwei, text }).map((b) => b.werte.menge)).toEqual([[5, 8, 10, 12], [5, 8, 10, 12]]);
    const eigene = 'ZZ-N001005608: 10 Stück\nZZ-N001009999: 20 Stück';
    expect(bauteileVorschlagen({ dateien: zwei, text: eigene }).map((b) => b.werte.menge)).toEqual([[10], [20]]);
    expect(bauteileVorschlagen({ dateien: zwei, text: 'ZZ-N001005608: 10 Stück' }).map((b) => b.werte.menge ?? [])).toEqual([[10], []]);
  });

  it('Mengen und Termin im Text', () => {
    expect(mengenAusText('Quantity: 5-8-10-12', 'X', { einziges: true })).toEqual([5, 8, 10, 12]);
    expect(mengenAusText('ZZ-100 je 10/25/50 Stk\nZZ-200 4 Stück', 'ZZ-200')).toEqual([4]);
    expect(terminAusText('ZZ-100 benötigt bis 1.2.27\nZZ-200 Liefertermin 15.03.2027', 'ZZ-200')).toBe('2027-03-15');
    expect(terminAusText('Termin A 01.02.2027, Liefertermin B 03.03.2027\nLiefertermin: 04.04.2027', 'ZZ-300')).toBe('');
    expect(terminAusText('Angebot bis Freitag\nGruß', 'X')).toBe('');
    expect(mengenEingabe('5-8-10-12')).toEqual([5, 8, 10, 12]);
    expect(mengenEingabe('10, 5, 10')).toEqual([5, 10]);
  });
});

describe('Dateien der Mail', () => {
  it('TIF ohne PDF steht als künftiges PDF da, mit PDF nur einmal', () => {
    const nachrichten = [
      { richtung: 'Eingang', anhaenge: [{ name: 'Alt.tif', art: 'TIF', url: '/1' }, { name: 'Neu.tif', art: 'TIF', url: '/2' }, { name: 'Neu.pdf', art: 'Zeichnung', url: '/3', tif: 'Neu.tif' }, { name: 'Neu.stp', art: 'STEP', url: '/4' }] },
      { richtung: 'Ausgang', anhaenge: [{ name: 'Angebot.pdf', art: 'Zeichnung', url: '/5' }] },
      { richtung: 'Eingang', anhaenge: [{ name: 'Neu.stp', art: 'STEP', url: '/4' }] },
    ];
    expect(mailDateien(nachrichten).map((d) => [d.name, d.art, d.tif ?? ''])).toEqual([
      ['Alt.pdf', 'Zeichnung', 'Alt.tif'], ['Neu.pdf', 'Zeichnung', 'Neu.tif'], ['Neu.stp', 'STEP', ''],
    ]);
  });
});
