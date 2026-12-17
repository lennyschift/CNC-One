<script setup>
// Werkzeuge, die die Programme eines Arbeitsgangs aufrufen (ausgelesen vom Server, logic/werkzeuge.py). Was sich nicht
// sicher lesen ließ, steht immer offen da: Eine unvollständige Liste darf nicht wie eine vollständige aussehen.
import { ref, computed } from 'vue';
import { Wrench, ChevronDown, AlertTriangle } from '@lucide/vue';
import { werkzeugKopf, werkzeugTitel } from '../lib/programme.js';

const props = defineProps({
  werkzeuge: { type: Object, required: true }, // { werkzeuge, hinweise, vollstaendig }
  warnungen: { type: Array, default: () => [] }, // Programm passt nicht zur Maschine
  mehrereProgramme: { type: Boolean, default: false },
});
const offen = ref(false);
const liste = computed(() => props.werkzeuge.werkzeuge);
const hinweise = computed(() => [...props.warnungen, ...props.werkzeuge.hinweise]);
</script>

<template>
  <div class="mt-2 border-t border-line pt-2 text-xs">
    <button type="button" class="flex w-full flex-wrap items-center gap-1.5 text-left" :disabled="!liste.length" :aria-expanded="offen" @click="offen = !offen">
      <Wrench :size="13" class="text-accent" />
      <span class="font-semibold">{{ werkzeugKopf(werkzeuge) }}</span>
      <span v-if="liste.length" class="text-mute [overflow-wrap:anywhere]">{{ liste.map(werkzeugTitel).join(' · ') }}</span>
      <ChevronDown v-if="liste.length" :size="14" class="ml-auto shrink-0 text-mute transition" :class="offen ? 'rotate-180' : ''" />
    </button>
    <p v-for="(h, i) in hinweise" :key="i" class="mt-1.5 flex items-start gap-1.5 rounded-lg border border-warn/40 bg-warn/10 px-2.5 py-1.5">
      <AlertTriangle :size="13" class="mt-0.5 shrink-0 text-warn" /><span class="min-w-0 [overflow-wrap:anywhere]"><b class="font-medium">{{ h.datei }}:</b> {{ h.text }}</span>
    </p>
    <ul v-if="offen && liste.length" class="mt-2 divide-y divide-line rounded-lg border border-line">
      <li v-for="w in liste" :key="w.key" class="flex flex-wrap gap-x-3 gap-y-0.5 px-2.5 py-1.5">
        <span class="min-w-[70px] font-medium tnum [overflow-wrap:anywhere]">{{ werkzeugTitel(w) }}</span>
        <span class="min-w-[180px] flex-1 [overflow-wrap:anywhere]">
          <span v-if="w.text" class="block">{{ w.text }}</span>
          <template v-if="w.schneiden.length > 1"><span v-for="s in w.schneiden" :key="s.nr" class="block"><span class="font-medium tnum">H{{ s.nr }}</span> {{ s.text }}</span></template>
          <span v-if="!w.text && !w.schneiden.some((s) => s.text)" class="text-mute">ohne Beschreibung im Programm</span>
          <span v-if="mehrereProgramme" class="block text-[11px] text-mute">in {{ w.in.join(', ') }}</span>
        </span>
      </li>
    </ul>
  </div>
</template>
