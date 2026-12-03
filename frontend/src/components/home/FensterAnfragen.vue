<script setup>
// Offene Anfragen: neu (noch kein Angebot) und Angebote in Arbeit (noch nicht verschickt), älteste zuerst.
import { computed } from 'vue';
import { Building2, UserPlus } from '@lucide/vue';
import { tageBis } from '../../lib/frist.js';

const props = defineProps({daten: Array, fenster: Object, einstellungen: Boolean });
const liste = computed(() => props.daten ?? []);
const alter = (iso) => Math.max(0, -tageBis(String(iso).slice(0, 10)));
const fristText = (x) => {
  if (!x.angebotsfrist) return '';
  const t = tageBis(x.angebotsfrist);
  return t < 0 ? 'Frist abgelaufen' : t === 0 ? 'Frist heute' : t === 1 ? 'Frist morgen' : `Frist in ${t} Tagen`;
};
</script>

<template>
  <div v-if="!liste.length" class="py-6 text-center text-sm text-mute">Keine offenen Anfragen.</div>
  <ul class="divide-y divide-line">
    <li v-for="x in liste" :key="x.id">
      <RouterLink :to="x.stufe === 'inArbeit' && x.angebotId ? `/angebote/${x.angebotId}` : `/posteingang/${x.id}`" class="-mx-2 block rounded-lg px-2 py-2 transition hover:bg-surface2">
        <div class="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span class="rounded-full px-2 py-0.5 font-semibold" :class="x.stufe === 'neu' ? 'bg-accent text-white' : 'bg-warn/15 text-warn'">{{ x.stufe === 'neu' ? 'Neu' : 'Angebot in Arbeit' }}</span>
          <span v-if="x.wichtig" class="rounded-full bg-accent-soft px-1.5 py-0.5 font-bold text-accent">!</span>
          <span class="tnum" :class="alter(x.datum) >= 4 ? 'font-medium text-warn' : 'text-mute'">{{ alter(x.datum) === 0 ? 'heute' : alter(x.datum) === 1 ? 'seit gestern' : `seit ${alter(x.datum)} Tagen` }}</span>
          <span v-if="fristText(x)" class="rounded-full px-1.5 py-0.5 font-medium" :class="tageBis(x.angebotsfrist) <= 1 ? 'bg-accent-soft text-accent' : 'bg-surface2 text-mute'">{{ fristText(x) }}</span>
          <span v-if="x.angebotId" class="ml-auto text-mute tnum">{{ x.angebotId }}</span>
        </div>
        <div class="mt-1 text-sm font-medium [overflow-wrap:anywhere]">{{ x.betreff || '(ohne Betreff)' }}</div>
        <div class="mt-0.5 flex items-center gap-1 text-xs text-mute [overflow-wrap:anywhere]">
          <template v-if="x.kundeName"><Building2 :size="12" class="shrink-0" /> {{ x.kundeName }}</template>
          <template v-else><UserPlus :size="12" class="shrink-0 text-warn" /> {{ x.vonName || x.vonEmail }}</template>
        </div>
      </RouterLink>
    </li>
  </ul>
</template>
