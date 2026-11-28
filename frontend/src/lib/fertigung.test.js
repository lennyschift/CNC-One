import { describe, it, expect } from 'vitest';
import { agText, agDetail, verfahrenDerArt, planAus, felderVon, leererArbeitsgang, produziert, fortschritt, ueberproduktion, nachzuholen, fremdGebucht, nochNichtGesendet, arbeitsgangStatus, autoStatus, restMinuten, lasten, tageBis, checkOffen, checkStand, startPruefen, materialFehlt, wirdFertig, entnahmeRechnen, entnahmeVorschlag } from './fertigung.js';

const ag = (extra = {}) => ({ id: 'a', name: 'Fertigen', typ: 'intern', maschine: 'CTX400', ruestMin: 30, stueckMin: 2, status: 'Offen', gebucht: 0, lieferant: '', fremdStatus: '', ...extra });
const fb = (extra = {}) => ({ id: 'f', menge: 10, status: 'Offen', termin: '', arbeitsgaenge: [ag()], ...extra });

describe('Arbeitsplan und Arbeitsgänge', () => {
  const plan = [
    { id: 'p1', name: 'Drehen', typ: 'intern', maschine: 'CTX400', satz: 88, ruestMin: 45, stueckMin: 2.5 },
    { id: 'p2', name: 'Oberflächenbehandlung', typ: 'fremd', lieferant: 'Eloxal GmbH', fremdProStk: 1.2 },
  ];
  it('Plan wird ohne Buchungsstand zurückgespeichert', () => {
    const ags = plan.map((p) => ({ ...p, id: 'neu', planId: p.id, gebucht: 7 }));
    const p = planAus(ags, () => 'q');
    expect(p[0]).toEqual({ id: 'p1', name: 'Drehen', typ: 'intern', maschine: 'CTX400', satz: 88, ruestMin: 45, stueckMin: 2.5, lieferant: '', fremdProStk: 0, fremdEinmal: 0, anfrageId: '', serie: false, verfahren: '', farbe: '', schicht: '' });
    expect(p[0]).not.toHaveProperty('gebucht');
  });
  it('Verfahren, Farbe und Schichtdicke als Text', () => {
    const ag = { name: 'Oberfläche', verfahren: 'Eloxieren', farbe: 'schwarz', schicht: '20 µm' };
    expect(agDetail(ag)).toBe('Eloxieren schwarz 20 µm');
    expect(agText(ag)).toBe('Oberfläche: Eloxieren schwarz 20 µm');
    expect(agText({ name: 'Fräsen' })).toBe('Fräsen');
    expect(agText({ name: 'Oberfläche', verfahren: 'Brünieren', farbe: '', schicht: ' ' })).toBe('Oberfläche: Brünieren');
    const arten = [{ name: 'Oberfläche', verfahren: [{ name: 'Eloxieren', farben: ['schwarz'], schichten: [] }] }, { name: 'Fräsen' }];
    expect(verfahrenDerArt(arten, 'Oberfläche')).toHaveLength(1);
    expect(verfahrenDerArt(arten, 'Fräsen')).toEqual([]);
    expect(verfahrenDerArt(arten, 'Gibt es nicht')).toEqual([]);
  });
  it('neuer Arbeitsgang ist leer und hat einen Typ', () => {
    expect(leererArbeitsgang('fremd', () => 'n')).toMatchObject({ id: 'n', typ: 'fremd', name: '' });
  });
});

describe('Fortschritt', () => {
  it('produziert ist das Minimum über alle Arbeitsgänge', () => {
    const f = fb({ arbeitsgaenge: [ag({ gebucht: 8 }), ag({ gebucht: 5 })] });
    expect(produziert(f)).toBe(5);
    expect(fortschritt(f)).toBe(0.5);
  });
  it('wird bei Überproduktion auf 100 % begrenzt', () => {
    expect(fortschritt(fb({ arbeitsgaenge: [ag({ gebucht: 22 })] }))).toBe(1);
  });
  it('ohne Arbeitsgänge ist nichts produziert', () => {
    expect(produziert(fb({ arbeitsgaenge: [] }))).toBe(0);
  });
});

describe('Überproduktion', () => {
  it('ist der Anteil über der Sollmenge', () => {
    expect(ueberproduktion(fb({ arbeitsgaenge: [ag({ gebucht: 12 })] }))).toBe(2);
  });
  it('zählt nur Teile, die alle Arbeitsgänge durchlaufen haben', () => {
    expect(ueberproduktion(fb({ arbeitsgaenge: [ag({ gebucht: 15 }), ag({ gebucht: 11 })] }))).toBe(1);
  });
  it('ist 0 unter oder genau auf der Sollmenge', () => {
    expect(ueberproduktion(fb({ arbeitsgaenge: [ag({ gebucht: 10 })] }))).toBe(0);
    expect(ueberproduktion(fb({ arbeitsgaenge: [ag({ gebucht: 4 })] }))).toBe(0);
  });
  it('bleibt Fertig, wenn zusätzlich gebucht wird', () => {
    expect(autoStatus(fb({ arbeitsgaenge: [ag({ gebucht: 13 })] }))).toBe('Fertig');
  });
});

describe('Rückwirkend abhaken', () => {
  const dreiAg = () => fb({ menge: 10, arbeitsgaenge: [ag({ id: 'a1', gebucht: 2 }), ag({ id: 'a2', gebucht: 0 }), ag({ id: 'a3', gebucht: 0 })] });
  it('Buchung im letzten Arbeitsgang holt alle vorherigen nach', () => {
    expect(nachzuholen(dreiAg(), 'a3', 10)).toEqual([{ agId: 'a1', delta: 8 }, { agId: 'a2', delta: 10 }]);
  });
  it('Buchung im ersten Arbeitsgang holt nichts nach', () => {
    expect(nachzuholen(dreiAg(), 'a1', 5)).toEqual([]);
  });
  it('bereits weitere Arbeitsgänge werden nicht überschrieben', () => {
    const f = fb({ arbeitsgaenge: [ag({ id: 'a1', gebucht: 10 }), ag({ id: 'a2', gebucht: 0 })] });
    expect(nachzuholen(f, 'a2', 4)).toEqual([]);
  });
});

describe('Fremdvergabe in Sendungen', () => {
  const f = fb({ menge: 50 });
  const fremd = ag({ typ: 'fremd', sendungen: [
    { id: 's1', menge: 10, datumWeg: '2026-10-01', datumZurueck: '2026-10-05' },
    { id: 's2', menge: 15, datumWeg: '2026-10-06', datumZurueck: '' },
  ] });
  it('gebucht ist nur, was zurück ist', () => expect(fremdGebucht(fremd)).toBe(10));
  it('noch nicht gesendet ist der Rest der Menge', () => expect(nochNichtGesendet(f, fremd)).toBe(25));
  it('Status Läuft, solange etwas beim Lieferanten ist', () => expect(arbeitsgangStatus({ ...fremd, gebucht: 0 }, 50)).toBe('Läuft'));
  it('Status Offen ohne Sendung', () => expect(arbeitsgangStatus(ag({ typ: 'fremd', sendungen: [] }), 50)).toBe('Offen'));
  it('Status Fertig, wenn alles zurück ist', () => expect(arbeitsgangStatus({ ...fremd, gebucht: 50 }, 50)).toBe('Fertig'));
});

describe('bearbeitbare Felder', () => {
  it('enthalten keinen Buchungsstand', () => {
    const f = felderVon(fb({ prioritaet: 'Hoch', termin: '2026-12-01', rohmaterial: { charge: 'A' }, notizen: { pruefmasse: 'ok' }, arbeitsgaenge: [ag({ gebucht: 7, status: 'Läuft' })] }));
    expect(f).toMatchObject({ prioritaet: 'Hoch', termin: '2026-12-01', rohmaterial: { charge: 'A' }, notizen: { pruefmasse: 'ok' } });
    expect(f.arbeitsgaenge[0]).toEqual({ id: 'a', name: 'Fertigen', typ: 'intern', geplantAm: '', maschine: 'CTX400', ruestMin: 30, stueckMin: 2, lieferant: '', bestellung: '', hinweis: '', verfahren: '', farbe: '', schicht: '' });
  });
  it('sind gleich, solange nichts geändert wird', () => {
    const x = fb({ rohmaterial: {}, notizen: {} });
    expect(JSON.stringify(felderVon(x))).toBe(JSON.stringify(felderVon(x)));
  });
});

describe('Checkliste vor dem Start', () => {
  const fb = (status, liste) => ({ status, checkliste: liste });
  const L = [
    { id: 'material', text: 'Material', pflicht: true, erledigt: true },
    { id: 'werkzeug', text: 'Werkzeug', pflicht: true, erledigt: false },
    { id: 'programm', text: 'NC-Programm', pflicht: false, erledigt: false },
  ];
  it('offene Pflichtpunkte und Stand', () => {
    expect(checkOffen(fb('Offen', L)).map((p) => p.id)).toEqual(['werkzeug']);
    expect(checkStand(fb('Offen', L))).toEqual({ erledigt: 1, alle: 3 });
    expect(checkOffen({})).toEqual([]);
  });
  it('geprüft wird nur beim Start aus „Offen“', () => {
    expect(startPruefen(fb('Offen', L))).toBe(true);
    expect(startPruefen(fb('Offen', L), 'Fertig')).toBe(true);
    expect(startPruefen(fb('Offen', L), 'Offen')).toBe(false);
    expect(startPruefen(fb('In Fertigung', L))).toBe(false);
    expect(startPruefen(fb('Offen', L.map((p) => ({ ...p, erledigt: true }))))).toBe(false);
  });
});

describe('Rohmaterial in der Fertigung', () => {
  const spez = { werkstoff: 'ZZ 7075', abmessungId: 'a1', laenge: 82, saege: 3 };
  it('Material fehlt beim Fertigmelden nur mit vollständigem Rohteil und ohne Entnahme', () => {
    expect(materialFehlt({ roh: { spez, entnahmen: [] } })).toBe(true);
    expect(materialFehlt({ roh: { spez, entnahmen: [{ id: 'e' }] } })).toBe(false);
    expect(materialFehlt({ roh: { spez, entnahmen: [], ohneLager: 'Beistellung' } })).toBe(false);
    expect(materialFehlt({ roh: { spez: { werkstoff: 'X' }, entnahmen: [] } })).toBe(false);
  });
  it('fertig wird es mit der Buchung des letzten Arbeitsgangs bis zur Sollmenge', () => {
    const fb = { menge: 10, arbeitsgaenge: [{ id: 'a', gebucht: 10 }, { id: 'b', gebucht: 6 }] };
    expect(wirdFertig(fb, 'b', 4)).toBe(true);
    expect(wirdFertig(fb, 'b', 3)).toBe(false);
    expect(wirdFertig(fb, 'a', 5)).toBe(false);
  });
  it('Verbrauch und Vorschlag einer Entnahme', () => {
    const stange = { form: 'Rund', laenge: 3000, stueck: 2, jeEinheit: 35 };
    expect(entnahmeRechnen(stange, 1, 2100, 0, 10)).toEqual({ verbraucht: 900, einheit: 'mm', jeStueck: 90 });
    expect(entnahmeVorschlag(stange, spez, 10)).toEqual({ stueck: 1, restLaenge: 2150 });
    expect(entnahmeVorschlag(stange, spez, 50).stueck).toBe(2);
    const platte = { form: 'Platte', laenge: 1000, breite: 500, stueck: 1 };
    expect(entnahmeRechnen(platte, 1, 400, 500, 4).verbraucht).toBe(300000);
  });
});
