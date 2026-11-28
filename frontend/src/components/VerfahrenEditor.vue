<script setup>
// Verfahren einer Arbeitsgangart (z. B. bei Oberfläche: Eloxieren, Hartcoatieren) mit den üblichen Farben und
// Schichtdicken. Im Arbeitsplan stehen sie dann als Auswahl. Jede Änderung meldet `aendern`, gespeichert wird außen.
import { ref } from 'vue';
import { Plus, Trash2, X, Palette, Layers } from '@lucide/vue';

const props = defineProps({ verfahren: { type: Array, required: true } });
const emit = defineEmits(['aendern']);

const neu = ref('');
const eingabe = ref({}); // je Verfahren und Liste der Text im Eingabefeld

function hinzu() {
  const n = neu.value.trim();
  if (!n || props.verfahren.some((v) => v.name.toLowerCase() === n.toLowerCase())) return;
  props.verfahren.push({ name: n, farben: [], schichten: [] });
  neu.value = '';
  emit('aendern');
}
function weg(i) { props.verfahren.splice(i, 1); emit('aendern'); }
function wertHinzu(v, liste) {
  const k = `${v.name}|${liste}`;
  const werte = String(eingabe.value[k] ?? '').split(/[;,]/).map((x) => x.trim()).filter(Boolean);
  let neuDa = false;
  for (const w of werte) if (!v[liste].some((x) => x.toLowerCase() === w.toLowerCase())) { v[liste].push(w); neuDa = true; }
  eingabe.value[k] = '';
  if (neuDa) emit('aendern');
}
function wertWeg(v, liste, i) { v[liste].splice(i, 1); emit('aendern'); }
const LISTEN = [
  { key: 'farben', label: 'Farben', icon: Palette, platzhalter: 'z. B. schwarz' },
  { key: 'schichten', label: 'Schichtdicken', icon: Layers, platzhalter: 'z. B. 20 µm' },
];
</script>

<template>
  <div class="space-y-2">
    <div v-for="(v, i) in verfahren" :key="v.name" class="group rounded-lg border border-line bg-surface px-2.5 py-2">
      <div class="flex items-center gap-2">
        <input v-model="v.name" class="min-w-0 flex-1 bg-transparent text-sm font-medium outline-none" @change="emit('aendern')" />
        <button class="grid h-6 w-6 place-items-center rounded-md text-mute opacity-0 transition hover:text-accent group-hover:opacity-100" title="Verfahren entfernen" @click="weg(i)"><Trash2 :size="12" /></button>
      </div>
      <div v-for="l in LISTEN" :key="l.key" class="mt-1.5 flex flex-wrap items-center gap-1">
        <component :is="l.icon" :size="11" class="mr-0.5 text-mute" :title="l.label" />
        <span v-for="(w, j) in v[l.key]" :key="w" class="inline-flex items-center gap-0.5 rounded-md bg-surface2 px-1.5 py-px text-[11px]">{{ w }}<button class="text-mute hover:text-accent" :title="`${w} entfernen`" @click="wertWeg(v, l.key, j)"><X :size="10" /></button></span>
        <input v-model="eingabe[`${v.name}|${l.key}`]" class="w-24 min-w-0 flex-1 bg-transparent text-[11px] outline-none placeholder:text-mute/70" :placeholder="v[l.key].length ? '+' : l.platzhalter" @keydown.enter.prevent="wertHinzu(v, l.key)" @blur="wertHinzu(v, l.key)" />
      </div>
    </div>
    <form class="flex gap-1.5" @submit.prevent="hinzu">
      <input v-model="neu" class="field !py-1 text-xs" placeholder="Neues Verfahren, z. B. Hartcoatieren" />
      <button class="btn !px-2 !py-1" type="submit" title="Verfahren hinzufügen"><Plus :size="13" /></button>
    </form>
  </div>
</template>
