<script setup>
// Verfahren, Farbe und Schichtdicke eines Arbeitsgangs, wenn seine Arbeitsgangart Verfahren hat (z. B. Oberfläche:
// Eloxieren schwarz 20 µm). Erscheint nur dann; `klein` für die enge Kalkulationstabelle der Workbench.
import { computed } from 'vue';
import { verfahrenDerArt } from '../lib/fertigung.js';
import { useStamm } from '../stores/stamm.js';
import AuswahlFeld from './AuswahlFeld.vue';

const props = defineProps({
  ag: { type: Object, required: true },
  klein: { type: Boolean, default: false },
  deaktiviert: { type: Boolean, default: false },
});
const stamm = useStamm();
const liste = computed(() => verfahrenDerArt(stamm.arten, props.ag.name));
const gewaehlt = computed(() => liste.value.find((v) => v.name === props.ag.verfahren));
const sichtbar = computed(() => liste.value.length > 0 || !!props.ag.verfahren);
</script>

<template>
  <fieldset v-if="sichtbar" :disabled="deaktiviert" class="m-0 grid min-w-0 border-0 p-0" :class="klein ? 'verfahren-klein grid-cols-3 gap-1.5' : 'gap-2 sm:grid-cols-3'">
    <label class="block min-w-0"><span v-if="!klein" class="label mb-1 block">Verfahren</span>
      <select v-model="ag.verfahren" class="field" :class="!ag.verfahren ? '!border-warn' : ''" title="Verfahren">
        <option value="">{{ klein ? 'Verfahren …' : '– wählen –' }}</option>
        <option v-if="ag.verfahren && !gewaehlt" :value="ag.verfahren">{{ ag.verfahren }}</option>
        <option v-for="v in liste" :key="v.name" :value="v.name">{{ v.name }}</option>
      </select>
    </label>
    <label class="block min-w-0" title="Farbe"><span v-if="!klein" class="label mb-1 block">Farbe</span>
      <AuswahlFeld v-model="ag.farbe" :optionen="gewaehlt?.farben ?? []" :platzhalter="klein ? 'Farbe' : 'z. B. schwarz'" />
    </label>
    <label class="block min-w-0" title="Schichtdicke"><span v-if="!klein" class="label mb-1 block">Schichtdicke</span>
      <AuswahlFeld v-model="ag.schicht" :optionen="gewaehlt?.schichten ?? []" :platzhalter="klein ? 'Schicht' : 'z. B. 20 µm'" />
    </label>
  </fieldset>
</template>

<style scoped>
.verfahren-klein :deep(.field) { padding-top: 0.25rem; padding-bottom: 0.25rem; font-size: 0.75rem; }
</style>
