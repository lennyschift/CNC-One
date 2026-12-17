<script setup>
// CNC-Programme, die keinem Arbeitsgang sicher zuzuordnen sind: Der Arbeitsgang ist aus dem Plan verschwunden, oder am
// Bauteil gibt es z. B. „Fräsen“ zweimal und hier nur einmal. Es wird nicht geraten, der Benutzer wählt den Arbeitsgang.
import { computed } from 'vue';
import { AlertTriangle, Download } from '@lucide/vue';
import { downloadUrl } from '../lib/programme.js';

const props = defineProps({ programme: { type: Object, required: true }, arbeitsgaenge: { type: Array, required: true }, darf: { type: Boolean, default: true } });
const ohne = computed(() => props.programme.stand?.ohneArbeitsgang ?? []);
const amBauteil = computed(() => props.programme.stand?.amBauteil ?? []);
// nur gespeicherte interne Arbeitsgänge, mit Nummer, weil Namen doppelt vorkommen
const ziele = computed(() => props.arbeitsgaenge.map((a, i) => ({ id: a.id, text: `${i + 1}. ${a.name || 'Arbeitsgang'}`, ok: a.typ === 'intern' && !!props.programme.ag(a.id) })).filter((a) => a.ok));
function umhaengen(p, el) { if (el.value) props.programme.umhaengen(p, el.value); el.value = ''; }
function holen(b, el) {
  const ziel = el.value;
  el.value = '';
  if (!ziel) return;
  const da = props.programme.ag(ziel)?.programme ?? [];
  if (!da.length || window.confirm(`An diesem Arbeitsgang hängt schon: ${da.map((p) => p.name).join(', ')}. Durch die Programme vom Bauteil ersetzen? (bleibt im Verlauf)`)) props.programme.vomBauteil(ziel, b.agId);
}
</script>

<template>
  <div v-if="ohne.length || amBauteil.length" class="space-y-2 rounded-xl border border-warn/40 bg-warn/10 px-3.5 py-2.5 text-sm">
    <p class="flex items-center gap-2 font-medium"><AlertTriangle :size="15" class="shrink-0 text-warn" /> CNC-Programme ohne passenden Arbeitsgang</p>
    <div v-for="p in ohne" :key="p.id" class="flex flex-wrap items-center gap-2 text-xs">
      <span class="min-w-[180px] flex-1 [overflow-wrap:anywhere]"><a :href="downloadUrl(p.programm)" class="font-medium hover:underline">{{ p.name }}</a> Version {{ p.version }}, gehörte zu „{{ p.arbeitsgang || 'Arbeitsgang' }}“</span>
      <template v-if="darf">
        <select class="field !w-auto !py-1 !text-xs" :disabled="!!programme.beschaeftigt" aria-label="Arbeitsgang wählen" @change="umhaengen(p, $event.target)"><option value="">Zuordnen zu …</option><option v-for="z in ziele" :key="z.id" :value="z.id">{{ z.text }}</option></select>
        <button type="button" class="btn !py-1 !text-xs" :disabled="!!programme.beschaeftigt" @click="programme.entfernen(p)">Entfernen</button>
      </template>
    </div>
    <div v-for="b in amBauteil" :key="b.agId" class="flex flex-wrap items-center gap-2 text-xs">
      <span class="min-w-[180px] flex-1 [overflow-wrap:anywhere]">Am Bauteil, Arbeitsgang {{ b.nr }} „{{ b.arbeitsgang }}“:
        <template v-for="(p, i) in b.programme" :key="p.id"><template v-if="i">, </template><a :href="downloadUrl(p.programm)" class="inline-flex items-center gap-1 font-medium hover:underline">{{ p.name }} <Download :size="11" /></a> Version {{ p.version }}</template></span>
      <select v-if="darf" class="field !w-auto !py-1 !text-xs" :disabled="!!programme.beschaeftigt" aria-label="Arbeitsgang wählen" @change="holen(b, $event.target)"><option value="">Übernehmen für …</option><option v-for="z in ziele" :key="z.id" :value="z.id">{{ z.text }}</option></select>
    </div>
  </div>
</template>
