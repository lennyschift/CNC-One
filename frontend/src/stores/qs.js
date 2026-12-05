import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import { call } from '../data/api.js';
import { useUi } from './ui.js';

// QS-Modul: Prüfmittel mit Gliederung (Art → Maß → Exemplare), Import aus Excel/CSV, Prüfberichte je Fertigungsbauteil.
export const useQs = defineStore('qs', () => {
  const ui = useUi();
  const arten = ref([]);
  const pruefmittel = ref([]);
  const lieferanten = ref([]); // [{ id, name, leistung }] aus den Stammdaten
  const masstypen = ref([]);
  const gewindearten = ref([]);
  const berichte = ref([]);
  const geladen = ref(false);

  async function laden() {
    try {
      const r = await call('cnc_one.api.qs.liste');
      arten.value = r.arten;
      pruefmittel.value = r.pruefmittel;
      lieferanten.value = r.lieferanten;
      masstypen.value = r.masstypen;
      gewindearten.value = r.gewindearten;
      geladen.value = true;
    } catch (e) {
      ui.toast(e.message, 'warn');
    }
  }

  /** Gliederung für die Anzeige: [{ art, hinweis, masse: [{ mass, exemplare: [..] }] }] in der Reihenfolge der Arten. */
  const gliederung = computed(() => {
    const out = arten.value.map((a) => ({ art: a.id, hinweis: a.massHinweis, aktiv: a.aktiv, masse: [] }));
    const je = Object.fromEntries(out.map((g) => [g.art, g]));
    for (const p of pruefmittel.value) {
      const g = je[p.art] ?? (je[p.art] = out[out.push({ art: p.art, hinweis: '', aktiv: true, masse: [] }) - 1]);
      let m = g.masse.find((x) => x.mass === p.mass);
      if (!m) g.masse.push((m = { mass: p.mass, exemplare: [] }));
      m.exemplare.push(p);
    }
    for (const g of out) g.masse.sort((a, b) => a.mass.localeCompare(b.mass, 'de', { numeric: true }));
    return out;
  });
  const masseVon = (art) => [...new Set(pruefmittel.value.filter((p) => p.art === art && p.mass).map((p) => p.mass))].sort((a, b) => a.localeCompare(b, 'de', { numeric: true }));

  const artVon = (id) => arten.value.find((a) => a.id === id) ?? null;
  const lieferantName = (id) => lieferanten.value.find((l) => l.id === id)?.name ?? id ?? '';
  /** Nennmaße einer Art (für Vorschläge), numerisch sortiert */
  const nennmasseVon = (art) => [...new Set(pruefmittel.value.filter((p) => p.art === art && p.nennmass).map((p) => p.nennmass))].sort((a, b) => a.localeCompare(b, 'de', { numeric: true }));
  async function lieferantAnlegen(name) {
    try {
      const r = await call('cnc_one.api.qs.lieferant_anlegen', { name });
      if (!lieferanten.value.some((l) => l.id === r.id)) lieferanten.value = [...lieferanten.value, { id: r.id, name: r.name, leistung: '' }].sort((a, b) => a.name.localeCompare(b.name, 'de'));
      if (r.neu) ui.toast(`Lieferant ${r.name} angelegt`, 'ok');
      return r.id;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    }
  }

  async function speichern(daten, anzahl = 1, exemplare = null) {
    try {
      const r = await call('cnc_one.api.qs.speichern', { daten, anzahl, exemplare });
      for (const p of r) {
        const i = pruefmittel.value.findIndex((x) => x.id === p.id);
        if (i >= 0) pruefmittel.value.splice(i, 1, p); else pruefmittel.value.push(p);
      }
      if (!arten.value.some((a) => a.id === r[0]?.art)) await laden();
      ui.toast(daten.id ? 'Prüfmittel gespeichert' : `${r.length} Prüfmittel angelegt`, 'ok');
      return r;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    }
  }
  async function loeschen(id) {
    try {
      await call('cnc_one.api.qs.loeschen', { id });
      pruefmittel.value = pruefmittel.value.filter((x) => x.id !== id);
      ui.toast('Prüfmittel gelöscht', 'ok');
    } catch (e) {
      ui.toast(e.message, 'warn');
    }
  }
  async function artSpeichern(daten) {
    try {
      await call('cnc_one.api.qs.art_speichern', { daten });
      await laden();
      return true;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return false;
    }
  }
  async function artLoeschen(id) {
    try {
      await call('cnc_one.api.qs.art_loeschen', { id });
      await laden();
    } catch (e) {
      ui.toast(e.message, 'warn');
    }
  }
  const importLesen = (dateiname, inhalt) => call('cnc_one.api.qs.import_lesen', { dateiname, inhalt });
  async function importAnlegen(zeilen, zuordnung) {
    const r = await call('cnc_one.api.qs.import_anlegen', { zeilen, zuordnung });
    await laden();
    return r;
  }
  async function berichteLaden() {
    try { berichte.value = await call('cnc_one.api.qs.pruefberichte'); } catch (e) { ui.toast(e.message, 'warn'); }
  }
  const plaene = ref([]);
  async function plaeneLaden() {
    try { plaene.value = await call('cnc_one.api.pruefplan.plaene'); } catch (e) { ui.toast(e.message, 'warn'); }
  }
  async function pruefberichtSetzen(id, wert) {
    try {
      await call('cnc_one.api.qs.pruefbericht_setzen', { id, wert: wert ? 1 : 0 });
      return true;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return false;
    }
  }

  return { arten, pruefmittel, lieferanten, masstypen, gewindearten, artVon, lieferantName, nennmasseVon, lieferantAnlegen, berichte, geladen, gliederung, masseVon, laden, speichern, loeschen, artSpeichern, artLoeschen, importLesen, importAnlegen, berichteLaden, pruefberichtSetzen, plaene, plaeneLaden };
});
