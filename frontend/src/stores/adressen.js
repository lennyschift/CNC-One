// Adressliste für die Mail-Felder: einmal laden, nach fünf Minuten beim nächsten Feld im Hintergrund erneuern.
import { defineStore } from 'pinia';
import { ref } from 'vue';
import { call } from '../data/api.js';

const ALTER = 5 * 60 * 1000;

export const useAdressen = defineStore('adressen', () => {
  const liste = ref([]);
  let stand = 0;
  let laeuft = null;
  function laden() {
    if (laeuft || Date.now() - stand < ALTER) return laeuft;
    laeuft = call('cnc_one.api.adressen.liste')
      .then((r) => { liste.value = r ?? []; stand = Date.now(); })
      .catch(() => { /* ohne Vorschläge bleibt es ein normales Feld */ })
      .finally(() => { laeuft = null; });
    return laeuft;
  }
  return { liste, laden };
});
