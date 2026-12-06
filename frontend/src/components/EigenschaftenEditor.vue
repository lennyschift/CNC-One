<script setup>
// Eine Behandlung pflegen: ihre Eigenschaften (Farbe, Schichtdicke, Härte …) mit den Werten zur Auswahl und die
// Schreibweisen für die Zeichnungserkennung. Jede Änderung meldet `aendern`, gespeichert wird außen.
import { ref, computed } from 'vue';
import { Plus, X, ScanText, Trash2 } from '@lucide/vue';

const props = defineProps({ art: { type: Object, required: true } });
const emit = defineEmits(['aendern']);

const a = props.art;
a.eigenschaften ??= [];
a.schreibweisen ??= [];

const VORSCHLAEGE = ['Farbe', 'Schichtdicke', 'Toleranz', 'Härte', 'Härtetiefe', 'Verfahren', 'Norm'];
const vorschlaege = computed(() => VORSCHLAEGE.filter((v) => !a.eigenschaften.some((e) => e.name.toLowerCase() === v.toLowerCase())));
const neu = ref('');
const hinzuOffen = ref(false);
const eingabe = ref({});

function eigenschaftHinzu(name) {
  const n = String(name ?? neu.value).trim();
  if (!n || a.eigenschaften.some((e) => e.name.toLowerCase() === n.toLowerCase())) return;
  a.eigenschaften.push({ name: n, werte: [] });
  neu.value = '';
  hinzuOffen.value = false;
  emit('aendern');
}
function eigenschaftWeg(i) { a.eigenschaften.splice(i, 1); emit('aendern'); }
// Werte eintippen, mehrere mit Komma oder Semikolon
function werteHinzu(liste, key) {
  const werte = String(eingabe.value[key] ?? '').split(/[;,]/).map((x) => x.trim()).filter(Boolean);
  let neuDa = false;
  for (const w of werte) if (!liste.some((x) => x.toLowerCase() === w.toLowerCase())) { liste.push(w); neuDa = true; }
  eingabe.value[key] = '';
  if (neuDa) emit('aendern');
}
function wertWeg(liste, i) { liste.splice(i, 1); emit('aendern'); }
</script>

<template>
  <div class="space-y-2.5">
    <div v-for="(e, i) in a.eigenschaften" :key="e.name" class="group">
      <div class="mb-1 flex items-center gap-2">
        <input v-model="e.name" class="min-w-0 bg-transparent text-xs font-semibold outline-none" @change="emit('aendern')" />
        <button class="text-mute opacity-0 transition hover:text-accent group-hover:opacity-100" :title="`Eigenschaft „${e.name}“ entfernen`" @click="eigenschaftWeg(i)"><Trash2 :size="12" /></button>
      </div>
      <div class="flex flex-wrap items-center gap-1">
        <span v-for="(w, j) in e.werte" :key="w" class="inline-flex items-center gap-0.5 rounded-md bg-surface2 px-1.5 py-0.5 text-xs">{{ w }}<button class="text-mute hover:text-accent" :title="`${w} entfernen`" @click="wertWeg(e.werte, j)"><X :size="11" /></button></span>
        <span class="inline-flex min-w-[170px] flex-1 items-center gap-1">
          <input v-model="eingabe[e.name]" class="field !py-0.5 text-xs" :placeholder="e.werte.length ? 'Wert hinzufügen' : 'Werte, z. B. 20 µm, 20 µm ±5'" @keydown.enter.prevent="werteHinzu(e.werte, e.name)" @blur="werteHinzu(e.werte, e.name)" />
          <button type="button" class="grid h-6 w-6 shrink-0 place-items-center rounded-md border border-line text-mute hover:border-accent hover:text-accent" title="Wert hinzufügen (mehrere mit Komma trennen)" @click="werteHinzu(e.werte, e.name)"><Plus :size="12" /></button>
        </span>
      </div>
    </div>
    <button v-if="!hinzuOffen" type="button" class="inline-flex items-center gap-1 text-xs text-mute hover:text-accent" @click="hinzuOffen = true"><Plus :size="12" /> Eigenschaft</button>
    <div v-else class="flex flex-wrap items-center gap-1.5">
      <button v-for="v in vorschlaege" :key="v" type="button" class="rounded-full border border-dashed border-line px-2 py-0.5 text-[11px] text-mute hover:border-accent hover:text-accent" @click="eigenschaftHinzu(v)"><Plus :size="10" class="inline" /> {{ v }}</button>
      <form class="flex gap-1" @submit.prevent="eigenschaftHinzu()">
        <input v-model="neu" class="field !w-44 !py-0.5 text-xs" placeholder="andere, z. B. Toleranz" />
        <button type="submit" class="grid h-6 w-6 shrink-0 place-items-center rounded-md border border-line text-mute hover:border-accent hover:text-accent" title="Eigenschaft anlegen"><Plus :size="12" /></button>
      </form>
      <button type="button" class="text-mute hover:text-ink" title="Schließen" @click="hinzuOffen = false"><X :size="13" /></button>
    </div>
    <div class="border-t border-line pt-2">
      <div class="mb-1 flex items-center gap-1 text-[11px] text-mute"><ScanText :size="12" /> Schreibweisen auf Zeichnungen (für die Erkennung)</div>
      <div class="flex flex-wrap items-center gap-1">
        <span v-for="(w, j) in a.schreibweisen" :key="w" class="inline-flex items-center gap-0.5 rounded-md bg-surface2 px-1.5 py-0.5 text-xs">{{ w }}<button class="text-mute hover:text-accent" :title="`${w} entfernen`" @click="wertWeg(a.schreibweisen, j)"><X :size="11" /></button></span>
        <span class="inline-flex min-w-[170px] flex-1 items-center gap-1">
          <input v-model="eingabe.__schreib" class="field !py-0.5 text-xs" :placeholder="a.schreibweisen.length ? 'Schreibweise hinzufügen' : 'z. B. Eloxal, anodisiert'" @keydown.enter.prevent="werteHinzu(a.schreibweisen, '__schreib')" @blur="werteHinzu(a.schreibweisen, '__schreib')" />
          <button type="button" class="grid h-6 w-6 shrink-0 place-items-center rounded-md border border-line text-mute hover:border-accent hover:text-accent" title="Schreibweise hinzufügen" @click="werteHinzu(a.schreibweisen, '__schreib')"><Plus :size="12" /></button>
        </span>
      </div>
    </div>
  </div>
</template>
