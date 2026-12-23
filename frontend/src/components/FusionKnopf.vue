<script setup>
// „In Fusion öffnen“: schickt das STEP-Modell an die Fusion des angemeldeten Benutzers. Dort holt das Add-in „CNC One“ es
// innerhalb von zwei Sekunden ab und öffnet es als neue Konstruktion (Einrichtung: Meine Einstellungen → Fusion).
import { ref, computed, inject } from 'vue';
import { Loader } from '@lucide/vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';

// rohteil: sichtbares Rohteil des Viewers (lib/fusion.js); kommt in Fusion als eigene Komponente dazu
const props = defineProps({ url: { type: String, required: true }, name: { type: String, default: '' }, rohteil: { type: Object, default: null } });
// Wozu das Modell gehört ({ bauteil, fb, revision }), von der Seite bereitgestellt: Fusion schickt Programm und Rüstblatt
// später an genau diesen Arbeitsplan zurück
const ziel = inject('fusionZiel', null);
const ui = useUi();
const sendet = ref(false);
// nur gespeicherte Dateien des Servers (keine lokalen Vorschauen vor dem Hochladen)
const moeglich = computed(() => /^\/(private\/)?files\//.test(props.url) && /\.(step|stp)$/i.test(props.url));

async function oeffnen() {
  sendet.value = true;
  try {
    const s = await call('cnc_one.api.fusion.oeffnen', { url: props.url, name: props.name, rohteil: props.rohteil ? JSON.stringify(props.rohteil) : '', ...(ziel?.value ?? {}) });
    if (s.verbunden) ui.toast(props.rohteil ? 'An Fusion geschickt (mit Rohteil), öffnet gleich' : 'An Fusion geschickt, öffnet gleich', 'ok');
    else ui.toast('Fusion ist gerade nicht verbunden. Das Modell wartet 2 Minuten; sonst unter Meine Einstellungen → Fusion einrichten.', 'warn');
  } catch (e) {
    ui.toast(e.message, 'warn');
  } finally {
    sendet.value = false;
  }
}
</script>

<template>
  <button v-if="moeglich" type="button" class="knopf !w-auto gap-1.5 !px-2.5 text-xs font-semibold" :title="rohteil ? `Modell mit Rohteil (${rohteil.text}) direkt in Fusion öffnen` : 'Modell direkt in Fusion öffnen (Rohteil einblenden, um es mitzuschicken)'" :disabled="sendet" @click="oeffnen">
    <Loader v-if="sendet" :size="14" class="animate-spin" />
    <span v-else class="grid h-4 w-4 place-items-center rounded-[4px] bg-[#f47b20] text-[10px] font-bold leading-none text-white">F</span>
    In Fusion öffnen
  </button>
</template>
