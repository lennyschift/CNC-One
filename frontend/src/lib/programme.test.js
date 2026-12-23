import { describe, it, expect } from 'vitest';
import { dateiFehler, endungVon, endungenFilter, groesseText, bauteilText, wegfallText, zahlAus, ergebnisText, verlaufGruppen, ortText, downloadUrl, werkzeugTitel, werkzeugKopf, steuerungWarnungen, eingefuegtName, istRuestblatt } from './programme.js';

const regeln = { endungen: ['h', 'nc'], maxMb: 1 };

describe('Datei vorab prüfen', () => {
  it('nimmt erlaubte Endungen ohne Rücksicht auf Großschreibung', () => {
    expect(endungVon('4711.V2.H')).toBe('h');
    expect(dateiFehler({ name: '4711.H', size: 10 }, regeln)).toBe('');
  });
  it('weist falsche Endung, leere und zu große Dateien ab', () => {
    expect(dateiFehler({ name: 'teil.step', size: 10 }, regeln)).toContain('.step ist nicht erlaubt');
    expect(dateiFehler({ name: 'O0001', size: 10 }, regeln)).toContain('(ohne)');
    expect(dateiFehler({ name: 'a.h', size: 0 }, regeln)).toContain('leer');
    expect(dateiFehler({ name: 'a.h', size: 1024 * 1024 + 1 }, regeln)).toContain('höchstens 1 MB');
  });
  it('baut den Filter für die Dateiauswahl', () => expect(endungenFilter(['h', 'nc'])).toBe('.h,.nc'));
});

describe('Rüstblätter', () => {
  it('Bilder und PDF gehen immer, unabhängig von den Programm-Endungen', () => {
    for (const name of ['a.PNG', 'a.jpg', 'a.webp', 'a.pdf']) expect(dateiFehler({ name, size: 10 }, regeln)).toBe('');
    expect(dateiFehler({ name: 'a.svg', size: 10 }, regeln)).toContain('nicht erlaubt');
  });
  it('eingefügte Bilder ersetzen einander nicht', () => {
    expect(eingefuegtName([])).toBe('Rüstblatt.png');
    expect(eingefuegtName(['Rüstblatt.PNG', 'rüstblatt 2.jpg'])).toBe('Rüstblatt 3.png');
  });
  it('zählen auf der Karte nicht als Programm', () => {
    expect(zahlAus({ ags: { a: { programme: [{ art: 'Rüstblatt', pruefen: true }] } } })).toBeNull();
    expect(istRuestblatt({ art: 'Hauptprogramm' })).toBe(false);
  });
});

describe('Texte', () => {
  it('Größe', () => {
    expect([groesseText(0), groesseText(900), groesseText(1536), groesseText(20480), groesseText(5 * 1024 * 1024)]).toEqual(['0 Byte', '900 Byte', '1,5 KB', '20 KB', '5 MB']);
  });
  it('Vergleich mit dem Bauteil', () => {
    expect(bauteilText({ amBauteil: 'gleich' })).toBeNull();
    expect(bauteilText({})).toBeNull();
    expect(bauteilText({ amBauteil: 'anders', versionAmBauteil: 3 })).toEqual({ text: 'am Bauteil: Version 3', warn: true });
    expect(bauteilText({ amBauteil: 'fehlt' }).text).toBe('nicht am Bauteil');
  });
  it('nennt, was am Bauteil wegfällt', () => {
    expect(wegfallText({ nurAmBauteil: [] })).toBe('');
    expect(wegfallText({ nurAmBauteil: [{ name: 'up.h' }] })).toContain('fällt dann „up.h“ weg');
    expect(wegfallText({ nurAmBauteil: [{ name: 'a.h' }, { name: 'b.h' }] })).toContain('fallen dann „a.h“, „b.h“ weg');
  });
  it('Meldung nach dem Hochladen', () => {
    expect(ergebnisText([{ name: 'a.h', version: 2, ergebnis: 'version' }])).toBe('„a.h“ gespeichert als Version 2');
    expect(ergebnisText([{ name: 'a.h', version: 2, ergebnis: 'unveraendert' }])).toContain('unverändert');
    expect(ergebnisText([{ ergebnis: 'neu' }, { ergebnis: 'neu' }, { ergebnis: 'version' }])).toBe('2 angehängt, 1 als neue Version gespeichert');
  });
  it('Ort und Zeitraum einer Version', () => {
    expect(ortText({ fb: 'FB-1', seit: '2026-12-01T08:00:00', bis: '2026-12-02T09:30:00', grund: 'entfernt' })).toMatch(/^FB-1: 01\.12\.2026.* bis 02\.12\.2026.*, entfernt$/);
    expect(ortText({ fb: '', revision: 'B', seit: '2026-12-01T08:00:00', bis: '' })).toMatch(/^Bauteil \(Rev\. B\): seit 01\.12\.2026/);
  });
  it('Adresse zum Herunterladen', () => expect(downloadUrl('NC-000001')).toContain('herunterladen?id=NC-000001'));
});

describe('Werkzeuge', () => {
  it('Titel mit Nummer oder Name', () => expect([{ nr: '5021', name: '' }, { nr: '', name: 'FRAESER D10' }].map(werkzeugTitel)).toEqual(['T5021', '„FRAESER D10“']));
  it('unterscheidet leer, unbekannt und unvollständig', () => {
    expect(werkzeugKopf({ werkzeuge: [], vollstaendig: true })).toBe('Keine Werkzeugaufrufe');
    expect(werkzeugKopf({ werkzeuge: [], vollstaendig: false })).toBe('Werkzeuge unbekannt');
    expect(werkzeugKopf({ werkzeuge: [{}], vollstaendig: true })).toBe('1 Werkzeug');
    expect(werkzeugKopf({ werkzeuge: [{}, {}], vollstaendig: false })).toContain('2 Werkzeuge (Liste unvollständig');
  });
  it('warnt nur bei klarem Widerspruch zur Maschine', () => {
    const m = [{ name: 'C42', steuerung: 'Heidenhain' }, { name: 'NTX', steuerung: 'Fanuc' }, { name: 'Alt', steuerung: '' }, { name: 'X', steuerung: 'Andere' }];
    const p = (dialekt) => [{ name: 'a', dialekt }];
    const n = (d, name) => steuerungWarnungen(p(d), name, m).length;
    expect([n('Heidenhain', 'C42'), n('Heidenhain DIN/ISO', 'C42'), n('Fanuc', 'NTX'), n('ISO', 'NTX'), n('', 'C42')]).toEqual([0, 0, 0, 0, 0]);
    expect([n('Fanuc', 'C42'), n('ISO', 'C42'), n('Heidenhain', 'NTX'), n('Siemens', 'NTX')]).toEqual([1, 1, 1, 1]);
    expect([n('Fanuc', 'Alt'), n('Fanuc', 'X'), n('Fanuc', ''), n('Fanuc', 'weg')]).toEqual([0, 0, 0, 0]);
    expect(steuerungWarnungen(p('Fanuc'), 'C42', m)[0].text).toContain('C42 hat aber eine Heidenhain-Steuerung');
  });
});

describe('Stand auswerten', () => {
  it('Zahl für die Übersichtskarte', () => {
    expect(zahlAus(null)).toBeNull();
    expect(zahlAus({ ags: { a: { programme: [] } }, ohneArbeitsgang: [] })).toBeNull();
    expect(zahlAus({ ags: { a: { programme: [{ pruefen: true }, { pruefen: false }] } }, ohneArbeitsgang: [{}] })).toEqual({ anzahl: 3, pruefen: 1 });
  });
  it('bündelt den Verlauf je Programm, aktive zuerst, neueste Version oben', () => {
    const g = verlaufGruppen([
      { gruppe: 'x', name: 'alt.h', version: 1, aktiv: false },
      { gruppe: 'y', name: '4711.h', version: 1, aktiv: true },
      { gruppe: 'y', name: '4711_neu.h', version: 2, aktiv: false },
    ]);
    expect(g.map((x) => [x.name, x.versionen.map((v) => v.version)])).toEqual([['4711.h', [2, 1]], ['alt.h', [1]]]);
  });
});
