<script setup>
// Hinweise vor dem Festschreiben oder Stornieren (api/erechnung.py: pruefung). Punkte mit `stopp` sind rot und halten an, bis der
// Benutzer ausdrücklich zustimmt; die übrigen sind gelb und nur zur Kenntnis.
import { computed } from 'vue';
import { OctagonAlert, TriangleAlert } from '@lucide/vue';

const props = defineProps({ punkte: { type: Array, default: () => [] }, kundeId: { type: String, default: '' } });
const sortiert = computed(() => [...props.punkte].sort((a, b) => Number(b.stopp) - Number(a.stopp)));
const amKunden = (p) => p.art === 'fehlt' && /(des|Beim) Kunden/.test(p.text);
const anFirma = (p) => p.art === 'fehlt' && /der Firma/.test(p.text);
</script>

<template>
  <div v-if="sortiert.length" class="space-y-2" role="alert">
    <div v-for="p in sortiert" :key="p.text" class="flex items-start gap-2 rounded-xl px-3 py-2 text-xs" :class="p.stopp ? 'border border-accent/50 bg-accent-soft text-accent' : 'bg-warn/10 text-warn'">
      <OctagonAlert v-if="p.stopp" :size="15" class="mt-0.5 shrink-0" /><TriangleAlert v-else :size="15" class="mt-0.5 shrink-0" />
      <span class="min-w-0 [overflow-wrap:anywhere]">{{ p.text }}
        <RouterLink v-if="amKunden(p) && kundeId" :to="`/stammdaten/kunden?kunde=${encodeURIComponent(kundeId)}&reiter=adressen`" class="ml-1 font-medium underline">Adresse beim Kunden ergänzen</RouterLink>
        <RouterLink v-if="anFirma(p)" to="/stammdaten/firma" class="ml-1 font-medium underline">Firmendaten öffnen</RouterLink>
      </span>
    </div>
  </div>
</template>
