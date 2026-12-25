// Stand einer Liste je Benutzer: Reihenfolge der Spalten, Spaltenfilter und Sortierung. Liegt wie die Filter der
// FilterLeiste auf dem Server (an jedem PC gleich), der Browser hält eine Kopie für den schnellen Start.
import { effectScope, reactive, watch } from 'vue';
import { call } from '../data/api.js';

const staende = new Map();
const kopie = (x) => JSON.parse(JSON.stringify(x));
const alsDaten = (s) => ({ filter: s.filter, angeheftet: s.reihenfolge, ansichten: [], sortierung: s.sortierung });

export function tabellenStand(modul) {
  if (!modul) return reactive({ reihenfolge: [], filter: [], sortierung: null });
  if (staende.has(modul)) return staende.get(modul);
  const speicher = `cnc-one-tabelle:${modul}`;
  let lokal = null;
  try { lokal = JSON.parse(localStorage.getItem(speicher) || 'null'); } catch { /* privat */ }
  const s = reactive({ reihenfolge: lokal?.angeheftet ?? [], filter: lokal?.filter ?? [], sortierung: lokal?.sortierung ?? null });
  staende.set(modul, s);
  let vomServer = false;
  let geaendert = false;
  let warte = 0;
  // eigener Bereich: das Speichern läuft weiter, auch wenn die Seite gewechselt wird
  effectScope(true).run(() => watch(s, () => {
    const d = kopie(alsDaten(s));
    try { localStorage.setItem(speicher, JSON.stringify(d)); } catch { /* privat */ }
    if (vomServer) return;
    geaendert = true;
    clearTimeout(warte);
    warte = setTimeout(() => call('cnc_one.api.einstellung.filter_speichern', { modul: `tabelle:${modul}`, daten: d }).catch(() => {}), 700);
  }, { deep: true, flush: 'sync' }));
  call('cnc_one.api.einstellung.filter_holen', { modul: `tabelle:${modul}` }).then((d) => {
    if (!d || geaendert) return; // schon etwas geändert: das gilt
    vomServer = true;
    Object.assign(s, { reihenfolge: d.angeheftet ?? [], filter: d.filter ?? [], sortierung: d.sortierung ?? null });
    vomServer = false;
  }).catch(() => { /* offline: die Kopie aus dem Browser gilt */ });
  return s;
}

// Für gespeicherte Ansichten (FilterLeiste): Filter und Sortierung der Spalten, wenn es zu dieser Liste eine Tabelle gibt
export const spaltenAnsicht = (modul) => { const s = staende.get(modul); return s ? kopie({ filter: s.filter, sortierung: s.sortierung }) : null; };
export function spaltenAnsichtSetzen(modul, a) { const s = staende.get(modul); if (s) Object.assign(s, { filter: kopie(a?.filter ?? []), sortierung: a?.sortierung ?? null }); }
