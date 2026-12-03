<script setup>
// Offene Ausgangsrechnungen, überfällige zuerst (nur mit Preisrecht).
import { computed } from 'vue';
import { eur } from '../../lib/format.js';
import { tageBis } from '../../lib/frist.js';

const props = defineProps({daten: Array, fenster: Object, einstellungen: Boolean });
const liste = computed(() => (props.daten ?? []).filter((x) => x.offen > 0));
const summe = computed(() => liste.value.reduce((s, x) => s + x.offen, 0));
const faellig = (iso) => { if (!iso) return ''; const t = tageBis(iso); return t < 0 ? `${-t} Tage überfällig` : t === 0 ? 'heute fällig' : `fällig in ${t} Tagen`; };
</script>

<template>
  <div v-if="daten === null" class="py-6 text-center text-sm text-mute">Nur mit Recht auf Preise sichtbar.</div>
  <template v-else>
    <div v-if="!liste.length" class="py-6 text-center text-sm text-mute">Keine offenen Rechnungen.</div>
    <div v-else class="mb-2 text-xs text-mute">Offen gesamt <span class="font-semibold text-ink tnum">{{ eur(summe) }}</span></div>
    <ul class="divide-y divide-line">
      <li v-for="x in liste" :key="x.id">
        <RouterLink :to="`/rechnungen/${x.id}`" class="-mx-2 flex items-start gap-2 rounded-lg px-2 py-2 transition hover:bg-surface2">
          <span class="min-w-0 flex-1">
            <span class="block text-sm font-medium [overflow-wrap:anywhere]">{{ x.kundeName }}</span>
            <span class="block text-xs text-mute tnum">{{ x.nummer }} · <span :class="tageBis(x.faellig) < 0 ? 'font-medium text-accent' : ''">{{ faellig(x.faellig) }}</span></span>
          </span>
          <span class="shrink-0 text-sm font-semibold tnum">{{ eur(x.offen) }}</span>
        </RouterLink>
      </li>
    </ul>
  </template>
</template>
