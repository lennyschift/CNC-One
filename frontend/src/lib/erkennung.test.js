import { describe, it, expect } from 'vitest';
import { werkstoffNummer, materialFinden, ausDateiname, kundeFinden, rohmaterialName, dichteSchaetzen, spezifikationFinden, spezifikationKennung, zustandAusText } from './erkennung.js';

// Die Erkennung selbst (Regeln je Feld) wird in feldregeln/erkennen.test.ts geprüft; hier die Hilfen drumherum.
describe('Hilfen zur Zeichnung', () => {
  it('Werkstoffnummern und Abgleich mit den Rohmaterial-Stammdaten', () => {
    expect(werkstoffNummer('V2A gebürstet')).toBe('1.4301');
    expect(werkstoffNummer('42CrMo4 vergütet')).toBe('1.7225');
    expect(werkstoffNummer('Holz')).toBe('');
    const materialien = [{ name: '1.4404 Edelstahl' }, { name: 'EN AW-7075 Aluminium' }, { name: 'Alu 6082' }];
    expect(materialFinden('X2CrNiMo17-12-2', materialien)?.name).toBe('1.4404 Edelstahl');
    expect(materialFinden('AlZnMgCu1,5', materialien)?.name).toBe('EN AW-7075 Aluminium');
    expect(materialFinden('EN AW-6082 T651', materialien)?.name).toBe('Alu 6082');
    expect(materialFinden('1.4301', materialien)).toBeNull();
  });
  it('Kunde zum Namen auf der Zeichnung', () => {
    const kunden = [{ id: 'K-1', name: 'ZZ Testkunde GmbH' }, { id: 'K-2', name: 'Muster AG' }];
    expect(kundeFinden('ZZ Testkunde', kunden)?.id).toBe('K-1');
    expect(kundeFinden('MUSTER AG, Werk 2', kunden)?.id).toBe('K-2');
    expect(kundeFinden('Fremd', kunden)).toBeNull();
  });
  it('Rückfall aus dem Dateinamen', () => {
    expect(ausDateiname('zeichnung_4711.pdf')).toEqual({ teilenummer: '4711', bezeichnung: '', revision: '' });
  });
});

describe('Werkstoff und Rohmaterial', () => {
  it('Werkstoffnummern auch ohne Eintrag in der Liste', () => {
    expect(werkstoffNummer('Werkstoff 1.2343 vergütet')).toBe('1.2343');
    expect(werkstoffNummer('en aw 5019')).toBe('EN AW-5019');
    expect(werkstoffNummer('CW713R')).toBe('CW713R');
    expect(werkstoffNummer('16MnCr5 einsatzgehärtet')).toBe('1.7131');
    expect(werkstoffNummer('AlMg3 H111')).toBe('EN AW-5754');
    // im ganzen Zeichnungstext nur bekannte Werkstoffe, ein Maß wie 2.5000 oder ein Jahr ist kein Werkstoff
    expect(werkstoffNummer('2.5000', { allgemein: false })).toBe('');
  });

  it('gemerkte Schreibweisen gehen vor, dann die Werkstoffnummer', () => {
    const materialien = [{ name: '1.4301 Edelstahl', schreibweisen: ['V2A gebürstet'] }, { name: 'AlMg3 / EN AW-5754', schreibweisen: [] }, { name: 'Sonderlegierung Kunde', schreibweisen: ['SL-77'] }];
    expect(materialFinden('V2A gebürstet', materialien)?.name).toBe('1.4301 Edelstahl');
    expect(materialFinden('Werkstoff SL-77 nach Norm', materialien)?.name).toBe('Sonderlegierung Kunde');
    expect(materialFinden('EN AW-5754 H22', materialien)?.name).toBe('AlMg3 / EN AW-5754');
    expect(materialFinden('X5CrNi18-10', materialien)?.name).toBe('1.4301 Edelstahl');
  });

  it('Name für ein neues Rohmaterial', () => {
    expect(rohmaterialName('16MnCr5')).toBe('1.7131 16MnCr5');
    expect(rohmaterialName('1.2343  vergütet')).toBe('1.2343 vergütet');
    expect(rohmaterialName('Sonderlegierung')).toBe('Sonderlegierung');
  });
});

describe('Dichte schätzen', () => {
  it('aus Werkstoffnummer oder Bezeichnung', () => {
    expect(dichteSchaetzen('1.4404 Edelstahl')).toBe(7.9);
    expect(dichteSchaetzen('1.0037 Baustahl S235')).toBe(7.85);
    expect(dichteSchaetzen('EN AW-7075 Aluminium')).toBe(2.7);
    expect(dichteSchaetzen('CuZn39Pb3 Messing')).toBe(8.5);
    expect(dichteSchaetzen('POM-C Kunststoff')).toBe(1.41);
    expect(dichteSchaetzen('Ti6Al4V')).toBe(4.43);
    expect(dichteSchaetzen('Holz')).toBe(0);
  });
});


describe('Werkstoffspezifikation aus der Zeichnung', () => {
  const spez = [
    { name: 'AFR-MS-AL-09', material: 'EN AW-7075', kundeId: 'K1', schreibweisen: ['AFR-MS-AL-09-7075T6EXTRUDEDBARS'] },
    { name: 'AMS 4045', material: 'EN AW-7075', kundeId: '', schreibweisen: [] },
  ];
  it('findet Kennung oder Schreibweise, beim richtigen Kunden', () => {
    expect(spezifikationFinden('AFR-MS-AL-09-7075T6EXTRUDEDBARS', spez, 'K1')?.name).toBe('AFR-MS-AL-09');
    expect(spezifikationFinden('AFR MS AL 09 7075 T6', spez, 'K1')?.name).toBe('AFR-MS-AL-09');
    expect(spezifikationFinden('AFR-MS-AL-09-7075T6EXTRUDEDBARS', spez, 'K2')).toBeNull();
    expect(spezifikationFinden('Al 7075 T7351 AMS4045', spez, 'K2')?.name).toBe('AMS 4045');
    expect(spezifikationFinden('EN AW-7075', spez, 'K1')).toBeNull();
  });
  it('schlägt Kennung und Zustand für eine neue Spezifikation vor', () => {
    expect(spezifikationKennung('AFR-MS-AL-09-7075T6EXTRUDEDBARS', 'EN AW-7075')).toBe('AFR-MS-AL-09');
    expect(spezifikationKennung('Sondernorm XY', 'EN AW-7075')).toBe('Sondernorm XY');
    expect(zustandAusText('AFR-MS-AL-09-7075T6EXTRUDEDBARS', ['T6', 'T651', 'T7351'])).toBe('T6');
    expect(zustandAusText('7075 T651', ['T6', 'T651', 'T7351'])).toBe('T651');
    expect(zustandAusText('7075', ['T6'])).toBe('');
  });
});
