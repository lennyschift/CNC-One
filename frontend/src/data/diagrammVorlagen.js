// Vorlagen für selbst gebaute Diagramme: ein Klick, danach frei änderbar. defn wird so an den Server geschickt
// (api/home.diagramme → logic/auswertung.py). preise: braucht Recht auf Beträge.
export const DARSTELLUNGEN = {
  saeulen: { label: 'Säulen' },
  balken: { label: 'Balken (quer)' },
  linie: { label: 'Linie' },
  flaeche: { label: 'Fläche' },
  ring: { label: 'Ring' },
  zahl: { label: 'Große Zahl' },
  tabelle: { label: 'Tabelle' },
};

export const ZEITEINHEITEN = { tag: 'Tag', kw: 'Kalenderwoche', monat: 'Monat', quartal: 'Quartal', jahr: 'Jahr' };

export const LEER = {
  titel: '',
  quelle: 'angebot',
  wert: 'anzahl',
  agg: 'summe',
  datum: '',
  zeitraum: { art: 'letzte', n: 12, einheit: 'monat' },
  x: { art: 'zeit', einheit: 'monat' },
  reihe: '',
  filter: [],
  top: 10,
  darstellung: 'saeulen',
  gestapelt: true,
};

export const VORLAGEN = [
  { id: 'umsatzMonat', preise: true, defn: { titel: 'Umsatz je Monat', quelle: 'rechnung', wert: 'netto', datum: 'rechnungsdatum', zeitraum: { art: 'letzte', n: 12, einheit: 'monat' }, x: { art: 'zeit', einheit: 'monat' }, darstellung: 'saeulen' } },
  { id: 'umsatzKunde', preise: true, defn: { titel: 'Umsatz je Kunde (dieses Jahr)', quelle: 'rechnung', wert: 'netto', datum: 'rechnungsdatum', zeitraum: { art: 'jahr' }, x: { art: 'gruppe', feld: 'kunde' }, top: 10, darstellung: 'balken' } },
  { id: 'auftragseingang', preise: true, defn: { titel: 'Auftragseingang je Monat', quelle: 'auftrag', wert: 'netto', datum: 'bestelldatum', zeitraum: { art: 'letzte', n: 12, einheit: 'monat' }, x: { art: 'zeit', einheit: 'monat' }, darstellung: 'flaeche' } },
  { id: 'bestandKunde', preise: true, defn: { titel: 'Auftragsbestand nach Kunde', quelle: 'auftrag', wert: 'netto', zeitraum: { art: 'alle' }, x: { art: 'gruppe', feld: 'kunde' }, filter: [{ feld: 'status', werte: ['Offen', 'In Fertigung'] }], top: 7, darstellung: 'ring' } },
  { id: 'angeboteStatus', defn: { titel: 'Angebote je Monat nach Status', quelle: 'angebot', datum: 'erstellt', zeitraum: { art: 'letzte', n: 12, einheit: 'monat' }, x: { art: 'zeit', einheit: 'monat' }, reihe: 'status', darstellung: 'saeulen', gestapelt: true } },
  { id: 'absageGrund', defn: { titel: 'Kein Auftrag nach Grund (12 Monate)', quelle: 'angebot', datum: 'abgesagt', zeitraum: { art: 'letzte', n: 12, einheit: 'monat' }, x: { art: 'gruppe', feld: 'absagegrund' }, filter: [{ feld: 'status', werte: ['Abgelehnt'] }], darstellung: 'ring' } },
  { id: 'absageWert', preise: true, defn: { titel: 'Verlorener Angebotswert je Grund (12 Monate)', quelle: 'absage', wert: 'netto', datum: 'abgesagt', zeitraum: { art: 'letzte', n: 12, einheit: 'monat' }, x: { art: 'gruppe', feld: 'grund' }, top: 8, darstellung: 'balken' } },
  { id: 'absageMonat', preise: true, defn: { titel: 'Verlorener Wert je Monat nach Grund', quelle: 'absage', wert: 'netto', datum: 'abgesagt', zeitraum: { art: 'letzte', n: 12, einheit: 'monat' }, x: { art: 'zeit', einheit: 'monat' }, reihe: 'grund', darstellung: 'saeulen', gestapelt: true } },
  { id: 'anfragenKw', defn: { titel: 'Anfragen je KW', quelle: 'anfrage', datum: 'datum', zeitraum: { art: 'letzte', n: 12, einheit: 'kw' }, x: { art: 'zeit', einheit: 'kw' }, filter: [{ feld: 'kategorie', werte: ['Anfrage'] }], darstellung: 'linie' } },
  { id: 'liefermenge', defn: { titel: 'Liefermenge der nächsten Wochen', quelle: 'auftragsposition', wert: 'menge', datum: 'liefertermin', zeitraum: { art: 'naechste', n: 8, einheit: 'kw' }, x: { art: 'zeit', einheit: 'kw' }, reihe: 'kunde', darstellung: 'saeulen', gestapelt: true } },
  { id: 'maschinenstunden', defn: { titel: 'Ist-Stunden je Maschine und KW', quelle: 'arbeitsgang', wert: 'ist_h', datum: 'ist_am', zeitraum: { art: 'letzte', n: 8, einheit: 'kw' }, x: { art: 'zeit', einheit: 'kw' }, reihe: 'maschine', darstellung: 'saeulen', gestapelt: true } },
  { id: 'fertigungStatus', defn: { titel: 'Fertigung nach Status', quelle: 'fertigung', zeitraum: { art: 'alle' }, x: { art: 'gruppe', feld: 'status' }, darstellung: 'ring' } },
  { id: 'gefertigtKw', defn: { titel: 'Gefertigte Stück je KW', quelle: 'buchung', wert: 'menge', datum: 'zeit', zeitraum: { art: 'letzte', n: 12, einheit: 'kw' }, x: { art: 'zeit', einheit: 'kw' }, darstellung: 'saeulen' } },
];

/** Tiefe Kopie, die auch reaktive Vue-Objekte (Proxy aus dem Store) verträgt — structuredClone wirft dort einen Fehler. */
export const kopie = (o) => JSON.parse(JSON.stringify(o ?? {}));

/** Vollständige Diagramm-Beschreibung: fehlende Felder aus LEER (z. B. bei älteren gespeicherten Diagrammen). */
export const vollstaendig = (defn) => ({ ...kopie(LEER), ...kopie(defn) });

/** Vorlage mit allen Feldern (Rest aus LEER). */
export const ausVorlage = (v) => vollstaendig(v.defn);
