// Stammdaten der Oberfläche. Kommen beim Start aus Frappe (cnc_one.api.stamm.bootstrap) und liegen dann im Speicher.
// Änderungen laufen über die Stores, die die API aufrufen.
import { call } from './api.js';

let daten = { benutzer: null, kunden: [], lieferanten: [], maschinen: [], materialien: [], arten: [], vorlagen: [], bauteile: [], angebote: [], auftraege: [], fertigung: [], anfragen: [], lieferscheine: [], lager: [], rechnungen: [], mahnungen: [], firma: null };

export async function ladeStammdaten() {
  daten = await call('cnc_one.api.stamm.bootstrap');
  return daten;
}

// Nach Änderungen an Stammdaten: Auswahllisten (Kunden, Maschinen, Materialien, Lieferanten, Arten, Vorlagen) und Bauteile neu holen.
export async function stammdatenAktualisieren() {
  const neu = await call('cnc_one.api.stammdaten.aktuell');
  daten = { ...daten, ...neu };
  return daten;
}

export const stammdatenRoh = () => daten;
export const benutzer = () => daten.benutzer;

// Gleiche Form wie bisher, damit die Bildschirme nichts davon merken.
export const repo = {
  kunden: { async liste() { return daten.kunden; } },
  maschinen: { async liste() { return daten.maschinen; } },
  materialien: {
    async liste() { return daten.materialien; },
    // Neues oder geändertes Rohmaterial (z. B. mit neuer Schreibweise) eintragen
    merken(m) {
      const i = daten.materialien.findIndex((x) => x.name === m.name);
      daten.materialien = i >= 0 ? daten.materialien.map((x, j) => (j === i ? { ...x, ...m } : x)) : [...daten.materialien, m].sort((a, b) => a.name.localeCompare(b.name));
    },
  },
  lieferanten: { async liste() { return daten.lieferanten; } },
  // Werkstoffspezifikationen (Normen des Kunden oder allgemein) zu einem Grundwerkstoff
  spezifikationen: {
    async liste() { return daten.spezifikationen ?? []; },
    merken(s) {
      const l = daten.spezifikationen ?? [];
      const i = l.findIndex((x) => x.name === s.name);
      daten.spezifikationen = i >= 0 ? l.map((x, j) => (j === i ? { ...x, ...s } : x)) : [...l, s].sort((a, b) => a.name.localeCompare(b.name));
    },
  },
};
