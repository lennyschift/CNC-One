<script setup>
// Eigener Merkzettel; wird mit der Anordnung gespeichert (nur für den Benutzer sichtbar).
import { ref, watch } from 'vue';
import { useHome } from '../../stores/home.js';

const props = defineProps({fenster: Object, daten: null, einstellungen: Boolean });
const home = useHome();
const text = ref(props.fenster.opt?.text ?? '');
watch(() => props.fenster.opt?.text, (t) => { if (t !== undefined && t !== text.value) text.value = t; });
let takt = null;
function eingabe() {
  clearTimeout(takt);
  takt = setTimeout(() => home.opt(props.fenster.id, { text: text.value.slice(0, 3000) }), 500);
}
</script>

<template>
  <textarea v-model="text" maxlength="3000" class="h-full min-h-[3rem] w-full resize-none rounded-lg border-0 bg-surface2/60 p-2.5 text-sm outline-none focus:ring-2 focus:ring-[var(--ring)]" placeholder="Notizen, Merker, Anrufe …" @input="eingabe" />
</template>
