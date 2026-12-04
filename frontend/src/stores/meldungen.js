import { defineStore } from 'pinia';
import { ref } from 'vue';
import { call } from '../data/api.js';
import { useUi } from './ui.js';

// Klingel oben rechts: Meldungen werden auf dem Server aus den Daten berechnet; abhaken/später/Arten je Benutzer.
export const useMeldungen = defineStore('meldungen', () => {
  const ui = useUi();
  const leer = { offen: [], spaeter: [], erledigt: [], wichtig: 0, arten: [], erinnerungen: [] };
  const stand = ref({ ...leer });
  const laedt = ref(false);

  async function laden(bilder = false) {
    laedt.value = true;
    try {
      stand.value = await call('cnc_one.api.meldungen.liste', { bilder: bilder ? 1 : 0 });
    } catch { /* Klingel ist nicht wichtig genug für eine Fehlermeldung */ } finally {
      laedt.value = false;
    }
  }
  // Antworten der Änderungen enthalten keine Bilder: vorhandene übernehmen, damit nichts flackert
  function setzen(r) {
    const bilder = Object.fromEntries([...stand.value.offen, ...stand.value.spaeter, ...stand.value.erledigt].filter((m) => m.vorschaubild).map((m) => [m.key, m.vorschaubild]));
    for (const teil of ['offen', 'spaeter', 'erledigt']) for (const m of r[teil]) if (!m.vorschaubild && bilder[m.key]) m.vorschaubild = bilder[m.key];
    stand.value = r;
  }
  async function aendern(methode, args, text) {
    try {
      setzen(await call(`cnc_one.api.meldungen.${methode}`, args));
      if (text) ui.toast(text, 'ok');
      return true;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return false;
    }
  }
  const erledigen = (keys) => aendern('erledigen', { keys: Array.isArray(keys) ? keys : [keys] });
  const zurueckholen = (key) => aendern('zurueckholen', { key });
  const spaeter = (key, bis) => aendern('spaeter', { key, bis });
  const artenSetzen = (aus) => aendern('arten_setzen', { aus });
  const erinnerungSpeichern = (daten) => aendern('erinnerung_speichern', { daten }, 'Erinnerung gespeichert');

  return { stand, laedt, laden, erledigen, zurueckholen, spaeter, artenSetzen, erinnerungSpeichern };
});
