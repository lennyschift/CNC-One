import { describe, it, expect } from 'vitest';
import { teilAn, einsetzen, aufraeumen, vorschlaege, istAdresse } from './mailadressen.js';

const A = [
  { email: 'max.muster@zz-kunde.de', name: 'Max Muster', firma: 'ZZ Kunde GmbH', art: 'Kunde', zusatz: 'Einkauf', anzahl: 0 },
  { email: 'qs@zz-kunde.de', name: 'Jörg Müller', firma: 'ZZ Kunde GmbH', art: 'Kunde', zusatz: 'Qualität', anzahl: 0 },
  { email: 'verkauf@zz-elox.de', name: 'Maxi Elox', firma: 'ZZ Eloxal', art: 'Lieferant', zusatz: '', anzahl: 0 },
  { email: 'max@zz-frei.de', name: '', firma: '', art: '', zusatz: '', anzahl: 1 },
];
const mails = (...x) => vorschlaege(A, ...x).map((a) => a.email);

describe('Vorschläge in Mail-Feldern', () => {
  it('nimmt den Teil, in dem der Cursor steht', () => {
    expect(teilAn('a@b.de, ma').text).toBe('ma');
    expect(teilAn('a@b.de; ma, c@d.de', 10).text).toBe('ma');
  });
  it('setzt die Adresse ein und lässt den Rest stehen', () => {
    expect(einsetzen('ma', 2, 'max@x.de')).toEqual({ text: 'max@x.de, ', cursor: 10 });
    expect(einsetzen('a@b.de, ma, c@d.de', 10, 'max@x.de').text).toBe('a@b.de, max@x.de, c@d.de');
    expect(einsetzen('alt@x.de', 3, 'neu@x.de', false).text).toBe('neu@x.de');
  });
  it('räumt beim Verlassen auf', () => {
    expect(aufraeumen('a@b.de; c@d.de, ')).toBe('a@b.de, c@d.de');
    expect(aufraeumen('')).toBe('');
  });
  it('findet über Name, Firma, Adresse und Umlaute', () => {
    expect(mails('mueller')).toEqual(['qs@zz-kunde.de']);
    expect(mails('müller zz')).toEqual(['qs@zz-kunde.de']);
    expect(mails('eloxal')).toEqual(['verkauf@zz-elox.de']);
    expect(mails('gibtsnicht')).toEqual([]);
  });
  it('bevorzugt je nach Feld Kunden oder Lieferanten', () => {
    expect(mails('max', { bevorzugt: 'Kunde' })[0]).toBe('max.muster@zz-kunde.de');
    expect(mails('max', { bevorzugt: 'Lieferant' })[0]).toBe('verkauf@zz-elox.de');
  });
  it('lässt eingetragene Adressen weg und zeigt ohne Eingabe die Kollegen derselben Firma', () => {
    expect(mails('max', { vergeben: ['Max.Muster@zz-kunde.de'] })).not.toContain('max.muster@zz-kunde.de');
    expect(mails('', { vergeben: ['max.muster@zz-kunde.de'] })).toEqual(['qs@zz-kunde.de']);
    expect(mails('')).toEqual([]);
  });
  it('erkennt vollständige Adressen', () => {
    expect(istAdresse('info@firma.de')).toBe(true);
    expect(istAdresse('info@firma')).toBe(false);
  });
});
