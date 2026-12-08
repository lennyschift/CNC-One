<script setup>
// Hinweis „läuft auch in …“: dasselbe Bauteil ist noch in anderen offenen Aufträgen (lib/parallel.js). Klein als Marke
// (Karten, Listen), groß als Kasten mit allen Stellen und Links (Auftrag, Fertigung, Bestell-Import).
import { computed } from 'vue';
import { Layers } from '@lucide/vue';
import { datumMitKw } from '../lib/kw.js';

const props = defineProps({
  stellen: { type: Array, default: () => [] }, // aus anderswo()
  klein: { type: Boolean, default: false },
  fertigung: { type: Boolean, default: false }, // Links in die Fertigung statt zum Auftrag (ohne Bestellnummern)
  text: { type: String, default: 'Läuft auch in' },
});
const stueck = computed(() => props.stellen.reduce((s, x) => s + (x.offen || 0), 0));
const auftraege = computed(() => [...new Set(props.stellen.map((x) => x.auftragId))]);
const zeile = (x) => [
  x.auftragId,
  !props.fertigung && x.bestellnr ? `Bestellung ${x.bestellnr}${x.bestellposition ? ` Pos. ${x.bestellposition}` : ''}` : '',
  `${x.offen} Stk offen`,
  x.termin ? `Termin ${datumMitKw(x.termin)}` : '',
  x.fbStatus ? `Fertigung: ${x.fbStatus}` : '',
].filter(Boolean).join(' · ');
const titel = computed(() => `Dasselbe Bauteil läuft noch in:\n${props.stellen.map(zeile).join('\n')}\n\nZusammen rüsten und fertigen spart Rüstzeit.`);
const ziel = (x) => (props.fertigung && x.fbId ? `/fertigung/${x.fbId}` : `/auftraege/${x.auftragId}`);
</script>

<template>
  <span v-if="stellen.length && klein" class="inline-flex items-center gap-1 rounded-md bg-accent-soft px-1.5 py-0.5 text-[11px] font-medium text-accent tnum" :title="titel">
    <Layers :size="11" class="shrink-0" /> <span>auch in <span class="whitespace-nowrap">{{ auftraege.length === 1 ? auftraege[0] : `${auftraege.length} Aufträgen` }}</span></span>
  </span>
  <div v-else-if="stellen.length" class="rounded-xl border border-accent/35 bg-accent-soft/40 px-3 py-2 text-xs">
    <div class="flex flex-wrap items-center gap-1.5 font-medium text-accent">
      <Layers :size="14" /> {{ text }} {{ auftraege.length === 1 ? '1 weiteren Auftrag' : `${auftraege.length} weiteren Aufträgen` }} · {{ stueck }} Stk offen
      <span class="font-normal text-mute">– zusammen rüsten und fertigen</span>
    </div>
    <ul class="mt-1 space-y-0.5">
      <li v-for="x in stellen" :key="`${x.auftragId}-${x.key}`" class="[overflow-wrap:anywhere] tnum">
        <RouterLink :to="ziel(x)" class="font-medium text-ink hover:text-accent hover:underline">{{ x.auftragId }}</RouterLink>
        <span class="text-mute"> · {{ zeile(x).split(' · ').slice(1).join(' · ') }}</span>
      </li>
    </ul>
  </div>
</template>
