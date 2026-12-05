<script setup>
// Zeichnungserkennung je Kunde, in der Kundenmaske: die Regeln des Kunden (gehen dem Standard vor), je Regel das Ziel-Feld.
// Am einfachsten angelernt wird in der Workbench an einer Zeichnung („Anlernen“); hier lassen sie sich ansehen und ändern.
import { ref, onMounted } from 'vue';
import { Save, Info } from '@lucide/vue';
import FeldRegelnEditor from './FeldRegelnEditor.vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import { regelnBereinigen } from '../lib/feldregeln/regeln';
import { regelnVergessen } from '../lib/feldregeln/laden';

const props = defineProps({ kundeId: { type: String, required: true }, darf: { type: Boolean, default: true } });
const ui = useUi();
const regeln = ref(null);
const geaendert = ref(false);
const speichert = ref(false);

onMounted(async () => {
  try { regeln.value = regelnBereinigen((await call('cnc_one.api.zeichnung.feldregeln', { kunde: props.kundeId })).kunde); } catch (e) { ui.toast(e.message, 'warn'); }
});
async function speichern(still = false) {
  speichert.value = true;
  try {
    regeln.value = regelnBereinigen((await call('cnc_one.api.zeichnung.feldregeln_speichern', { kunde: props.kundeId, regeln: regeln.value })).kunde);
    regelnVergessen();
    geaendert.value = false;
    if (!still) ui.toast('Erkennungsregeln des Kunden gespeichert', 'ok');
    return true;
  } catch (e) { ui.toast(e.message, 'warn'); return false; } finally { speichert.value = false; }
}
// Die Kundenmaske speichert mit, wenn etwas geändert wurde
defineExpose({ speichernWennGeaendert: async () => (geaendert.value ? speichern(true) : true) });
</script>

<template>
  <div v-if="regeln" class="space-y-3">
    <p class="flex items-start gap-1.5 rounded-xl bg-surface2 px-3 py-2 text-xs text-mute"><Info :size="13" class="mt-0.5 shrink-0" />
      Welche Angabe der Zeichnung in welches Feld kommt: z. B. Stichwort „Material-Nr.“ → Teilenummer, „Werkstoff“ → Rohmaterial. Diese Regeln gehen dem Standard (Stammdaten → Zeichnungserkennung) vor; die erste, die etwas findet, gilt. Am einfachsten in der Workbench an einer Zeichnung anlernen („Anlernen“ über der Zeichnung).</p>
    <FeldRegelnEditor :regeln="regeln" :darf="darf" @geaendert="geaendert = true" />
    <div v-if="darf" class="flex items-center gap-2">
      <span v-if="geaendert" class="text-xs text-warn">Nicht gespeichert</span>
      <button type="button" class="btn btn-primary ml-auto" :disabled="speichert || !geaendert" @click="speichern()"><Save :size="15" /> Erkennungsregeln speichern</button>
    </div>
  </div>
</template>
