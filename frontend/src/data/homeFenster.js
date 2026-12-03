// Fenster, die man sich auf die Startseite (Home) legen kann. Der Server kennt dieselben Typen (api/home.py, TYPEN).
// b/h = Standardgröße in Rasterspalten (von 24) und Zeilen (40 px); minB/minH = kleinste sinnvolle Größe.
// preise: nur für Rollen mit Preisrecht (Admin, Vertrieb, Buchhaltung).
import { Gauge, Inbox, ListChecks, CalendarClock, Factory, Truck, Receipt, Zap, StickyNote, ChartColumn } from '@lucide/vue';

export const FENSTER = {
  kennzahlen: {
    titel: 'Kennzahlen', icon: Gauge, b: 24, h: 5, minB: 6, minH: 5,
    text: 'Die wichtigsten Zahlen auf einen Blick, frei wählbar: Anfragen, Fertigung, Aufträge, Umsatz …',
    opt: { kpis: ['anfragenNeu', 'anfragenInArbeit', 'fertigungLaeuft', 'fertigungUeberfaellig', 'auftragsbestand', 'umsatzMonat'] },
  },
  anfragen: { titel: 'Offene Anfragen', icon: Inbox, b: 12, h: 10, minB: 6, minH: 5, text: 'Neue Anfragen und Angebote, die noch nicht verschickt sind, älteste zuerst.' },
  checkliste: { titel: 'To-dos Fertigungscheckliste', icon: ListChecks, b: 12, h: 10, minB: 6, minH: 5, text: 'Offene Punkte der Checklisten (Pflichtpunkte zuerst), direkt abhakbar.' },
  liefertermine: { titel: 'Liefertermine', icon: CalendarClock, b: 12, h: 10, minB: 6, minH: 5, text: 'Was in den nächsten Wochen raus muss, Überfälliges zuerst.', opt: { tage: 21 } },
  fertigung: { titel: 'Fertigung', icon: Factory, b: 12, h: 10, minB: 6, minH: 5, text: 'Was gerade läuft und was als Nächstes dran ist, mit Fortschritt.' },
  lieferanten: { titel: 'Lieferantenanfragen', icon: Truck, b: 8, h: 8, minB: 6, minH: 5, text: 'Neue Antworten der Lieferanten und Anfragen, die noch auf ein Angebot warten.' },
  rechnungen: { titel: 'Offene Rechnungen', icon: Receipt, b: 8, h: 8, minB: 6, minH: 5, preise: true, text: 'Offene Ausgangsrechnungen, überfällige zuerst.' },
  schnellzugriff: { titel: 'Schnellzugriff', icon: Zap, b: 8, h: 5, minB: 4, minH: 2, text: 'Knöpfe zu den Bereichen, die du oft brauchst.', opt: { ziele: ['workbench', 'posteingang', 'fertigung', 'auftraege'] } },
  diagramm: {
    titel: 'Diagramm', icon: ChartColumn, b: 12, h: 8, minB: 4, minH: 4,
    text: 'Selbst gebaut: Datenquelle, Kennzahl, Einteilung (Tag, KW, Monat … oder Kunde, Status …), Filter und Darstellung frei wählbar.',
  },
  notiz: { titel: 'Notiz', icon: StickyNote, b: 8, h: 8, minB: 4, minH: 2, text: 'Eigener Merkzettel, nur für dich sichtbar.', opt: { text: '' } },
};

// Kennzahlen zur Auswahl; geld = Betrag (nur mit Preisrecht), ziel = wohin ein Klick führt, ton = Farbe wenn > 0
export const KENNZAHLEN = {
  anfragenNeu: { label: 'Neue Anfragen', hinweis: 'noch kein Angebot', ziel: '/posteingang', ton: 'accent' },
  anfragenInArbeit: { label: 'Angebote in Arbeit', hinweis: 'noch nicht verschickt', ziel: '/posteingang', ton: 'warn' },
  angeboteOffen: { label: 'Angebote beim Kunden', hinweis: 'gesendet, ohne Bestellung', ziel: '/angebote' },
  angeboteOffenWert: { label: 'Angebotswert offen', hinweis: 'gesendete Angebote, netto', ziel: '/angebote', geld: true },
  auftraegeOffen: { label: 'Offene Aufträge', ziel: '/auftraege' },
  auftragsbestand: { label: 'Auftragsbestand', hinweis: 'offene Aufträge, netto', ziel: '/auftraege', geld: true },
  fertigungLaeuft: { label: 'In Fertigung', ziel: '/fertigung' },
  fertigungOffen: { label: 'Wartet auf Fertigung', ziel: '/fertigung' },
  fertigungUeberfaellig: { label: 'Fertigung überfällig', hinweis: '„Fertig bis“ überschritten', ziel: '/fertigung', ton: 'accent' },
  lieferantenAntworten: { label: 'Neue Lieferanten-Antworten', ziel: '/anfragen', ton: 'accent' },
  rechnungenOffen: { label: 'Offene Rechnungen', hinweis: 'brutto', ziel: '/rechnungen', geld: true },
  rechnungenUeberfaellig: { label: 'Davon überfällig', ziel: '/mahnwesen', geld: true, ton: 'accent' },
  umsatzMonat: { label: 'Umsatz diesen Monat', hinweis: 'Rechnungen, netto', ziel: '/rechnungen', geld: true },
};

// Ziele für den Schnellzugriff
export const ZIELE = {
  workbench: { label: 'Neues Angebot', to: '/workbench' },
  posteingang: { label: 'Posteingang', to: '/posteingang' },
  angebote: { label: 'Angebote', to: '/angebote' },
  auftraege: { label: 'Aufträge', to: '/auftraege' },
  fertigung: { label: 'Fertigung', to: '/fertigung' },
  anfragen: { label: 'Lieferantenanfragen', to: '/anfragen' },
  lieferscheine: { label: 'Lieferscheine', to: '/lieferscheine' },
  lager: { label: 'Lager', to: '/lager' },
  rechnungen: { label: 'Rechnungen', to: '/rechnungen' },
  mahnwesen: { label: 'Mahnwesen', to: '/mahnwesen' },
  dokumente: { label: 'Dokumente', to: '/dokumente' },
  stammdaten: { label: 'Stammdaten', to: '/stammdaten' },
};

// Vorschlag je Rolle, solange der Benutzer nichts angepasst hat
export const VORSCHLAG = {
  admin: [
    { typ: 'kennzahlen', b: 24, h: 5 },
    { typ: 'anfragen', b: 12, h: 10 },
    { typ: 'liefertermine', b: 12, h: 10 },
    { typ: 'checkliste', b: 12, h: 10 },
    { typ: 'fertigung', b: 12, h: 10 },
  ],
  vertrieb: [
    { typ: 'kennzahlen', b: 24, h: 5, opt: { kpis: ['anfragenNeu', 'anfragenInArbeit', 'angeboteOffen', 'angeboteOffenWert', 'auftragsbestand'] } },
    { typ: 'anfragen', b: 14, h: 12 },
    { typ: 'lieferanten', b: 10, h: 12 },
    { typ: 'liefertermine', b: 24, h: 10 },
  ],
  buchhaltung: [
    { typ: 'kennzahlen', b: 24, h: 5, opt: { kpis: ['rechnungenOffen', 'rechnungenUeberfaellig', 'umsatzMonat', 'auftragsbestand'] } },
    { typ: 'rechnungen', b: 14, h: 12 },
    { typ: 'liefertermine', b: 10, h: 12 },
  ],
  fertigung: [
    { typ: 'kennzahlen', b: 24, h: 5, opt: { kpis: ['fertigungLaeuft', 'fertigungOffen', 'fertigungUeberfaellig', 'auftraegeOffen'] } },
    { typ: 'fertigung', b: 12, h: 12 },
    { typ: 'checkliste', b: 12, h: 12 },
    { typ: 'liefertermine', b: 24, h: 10 },
  ],
};
