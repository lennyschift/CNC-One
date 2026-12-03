import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import { call } from '../data/api.js';
import { benutzer } from '../data/repo.js';
import { useUi } from './ui.js';
import { vorschlag, einfuegen, verschieben, versetzen, optSetzen, passend } from '../lib/homeLayout.js';

const PREIS_ROLLEN = ['CNC Admin', 'CNC Vertrieb', 'CNC Buchhaltung', 'System Manager'];

// Startseite: Anordnung der Fenster je Benutzer (am Server gespeichert) und ihre Daten (ein Aufruf für alle Fenster).
export const useHome = defineStore('home', () => {
  const ui = useUi();
  const rollen = () => benutzer()?.rollen ?? [];
  const preise = computed(() => rollen().some((r) => PREIS_ROLLEN.includes(r)));
  const layout = ref([]);
  const eigenes = ref(false); // false = Vorschlag für die Rolle
  const daten = ref({});
  const geladen = ref(false);
  const laedt = ref(false);
  const stand = ref(null);

  async function laden() {
    try {
      const l = await call('cnc_one.api.home.layout');
      eigenes.value = Array.isArray(l);
      layout.value = (eigenes.value ? l : vorschlag(rollen(), preise.value)).map(passend);
    } catch (e) {
      layout.value = vorschlag(rollen(), preise.value);
      ui.toast(e.message, 'warn');
    }
    geladen.value = true;
    await aktualisieren();
  }

  async function aktualisieren() {
    laedt.value = true;
    try {
      const typen = [...new Set(layout.value.map((f) => f.typ))];
      const tage = Math.max(1, ...layout.value.filter((f) => f.typ === 'liefertermine').map((f) => Number(f.opt?.tage) || 21));
      daten.value = await call('cnc_one.api.home.daten', { typen, tage });
      stand.value = new Date();
    } catch (e) {
      ui.toast(`Startseite: ${e.message}`, 'warn');
    } finally {
      laedt.value = false;
    }
  }

  let speichernTakt = null;
  function setzen(neu, { neuLaden = false } = {}) {
    layout.value = neu;
    eigenes.value = true;
    clearTimeout(speichernTakt);
    // kurz warten: beim Ziehen am Griff nicht jede Zwischengröße speichern
    speichernTakt = setTimeout(async () => {
      try { await call('cnc_one.api.home.layout_speichern', { layout: JSON.stringify(layout.value) }); } catch (e) { ui.toast(`Anordnung nicht gespeichert: ${e.message}`, 'warn'); }
    }, 600);
    if (neuLaden) aktualisieren();
  }

  const hinzufuegen = (typ, nachId = null) => setzen(einfuegen(layout.value, typ, nachId), { neuLaden: !daten.value[typ] });
  const entfernen = (id) => setzen(layout.value.filter((f) => f.id !== id));
  const ziehen = (id, zielId) => setzen(verschieben(layout.value, id, zielId));
  const versetzenUm = (id, schritt) => setzen(versetzen(layout.value, id, schritt));
  const groesse = (id, g) => setzen(layout.value.map((f) => (f.id === id ? passend({ ...f, ...g }) : f)));
  const opt = (id, o, neuLaden = false) => setzen(optSetzen(layout.value, id, o), { neuLaden });

  async function zuruecksetzen() {
    try {
      await call('cnc_one.api.home.layout_zuruecksetzen');
      eigenes.value = false;
      layout.value = vorschlag(rollen(), preise.value);
      await aktualisieren();
    } catch (e) {
      ui.toast(e.message, 'warn');
    }
  }

  return { layout, eigenes, daten, geladen, laedt, stand, preise, laden, aktualisieren, hinzufuegen, entfernen, ziehen, versetzenUm, groesse, opt, zuruecksetzen };
});
