<script setup>
// Eigenschaften einer Behandlung am Arbeitsgang wählen (z. B. Eloxieren: Farbe schwarz, Schichtdicke 20 µm). Je
// Eigenschaft der Behandlung ein Feld mit den Werten aus den Stammdaten; eigene Eingaben gehen auch. Erscheint nur, wenn
// die Arbeitsgangart Eigenschaften hat oder schon welche gewählt sind. `klein` für die enge Kalkulationstabelle.
import { computed } from 'vue';
import { eigenschaftenDerArt } from '../lib/fertigung.js';
import { useStamm } from '../stores/stamm.js';
import AuswahlFeld from './AuswahlFeld.vue';

const props = defineProps({
  ag: { type: Object, required: true },
  klein: { type: Boolean, default: false },
  deaktiviert: { type: Boolean, default: false },
});
const stamm = useStamm();
const definiert = computed(() => eigenschaftenDerArt(stamm.arten, props.ag.name));
// definierte Eigenschaften und schon gewählte, die (nicht mehr) definiert sind
const felder = computed(() => {
  const namen = definiert.value.map((e) => e.name);
  const extra = Object.keys(props.ag.eigenschaften ?? {}).filter((k) => !namen.includes(k)).map((k) => ({ name: k, werte: [] }));
  return [...definiert.value, ...extra];
});
function wert(name) { return props.ag.eigenschaften?.[name] ?? ''; }
function setzen(name, v) {
  const e = { ...(props.ag.eigenschaften ?? {}) };
  if (String(v ?? '').trim()) e[name] = v; else delete e[name];
  props.ag.eigenschaften = e;
}
</script>

<template>
  <fieldset v-if="felder.length" :disabled="deaktiviert" class="m-0 grid min-w-0 border-0 p-0" :class="klein ? 'eig-klein gap-1.5' : 'gap-2'" :style="{ gridTemplateColumns: `repeat(auto-fill, minmax(${klein ? 120 : 160}px, 1fr))` }">
    <label v-for="e in felder" :key="e.name" class="block min-w-0" :title="e.name">
      <span v-if="!klein" class="label mb-1 block">{{ e.name }}</span>
      <span v-else class="mb-0.5 block text-[10px] text-mute">{{ e.name }}</span>
      <AuswahlFeld :model-value="wert(e.name)" :optionen="e.werte" :platzhalter="klein ? e.name : `${e.name} wählen …`" @update:model-value="setzen(e.name, $event)" />
    </label>
  </fieldset>
</template>

<style scoped>
.eig-klein :deep(.field) { padding-top: 0.25rem; padding-bottom: 0.25rem; font-size: 0.75rem; }
</style>
