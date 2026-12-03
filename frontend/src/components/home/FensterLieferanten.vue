<script setup>
// Lieferantenanfragen: neue Antworten zuerst, dann die, die noch auf ein Angebot warten.
import { computed } from 'vue';
import { tageBis } from '../../lib/frist.js';

const props = defineProps({daten: Array, fenster: Object, einstellungen: Boolean });
const liste = computed(() => props.daten ?? []);
const seit = (iso) => { if (!iso) return ''; const t = -tageBis(iso); return t <= 0 ? 'heute gesendet' : `seit ${t} Tagen`; };
</script>

<template>
  <div v-if="!liste.length" class="py-6 text-center text-sm text-mute">Keine offenen Lieferantenanfragen.</div>
  <ul class="divide-y divide-line">
    <li v-for="x in liste" :key="x.id">
      <RouterLink :to="`/anfragen/${x.id}`" class="-mx-2 block rounded-lg px-2 py-2 transition hover:bg-surface2">
        <div class="flex items-center gap-1.5 text-[11px]">
          <span v-if="x.neueAntwort" class="rounded-full bg-accent px-2 py-0.5 font-semibold text-white">Neue Antwort</span>
          <span v-else class="rounded-full bg-surface2 px-2 py-0.5 text-mute">wartet auf Angebot</span>
          <span class="text-mute">{{ x.art }}</span>
          <span class="ml-auto text-mute tnum">{{ seit(x.versendetAm) }}</span>
        </div>
        <div class="mt-1 text-sm font-medium [overflow-wrap:anywhere]">{{ x.lieferant }}</div>
        <div class="text-xs text-mute tnum [overflow-wrap:anywhere]">{{ x.id }}<template v-if="x.kundeName"> · für {{ x.kundeName }}</template></div>
      </RouterLink>
    </li>
  </ul>
</template>
