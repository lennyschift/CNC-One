<script setup>
// Fertigung: was gerade läuft und was als Nächstes dran ist (Eilig vor Hoch vor Normal, dann nach Termin).
import { computed } from 'vue';
import PartImage from '../PartImage.vue';
import { Flame } from '@lucide/vue';
import { tageBis } from '../../lib/frist.js';

const props = defineProps({daten: Array, fenster: Object, einstellungen: Boolean });
const liste = computed(() => props.daten ?? []);
const anteil = (x) => (x.menge ? Math.min(1, x.produziert / x.menge) : 0);
const termin = (iso) => {
  if (!iso) return '';
  const t = tageBis(iso);
  return t < 0 ? `${-t} T. überfällig` : `bis ${new Date(iso).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' })}`;
};
</script>

<template>
  <div v-if="!liste.length" class="py-6 text-center text-sm text-mute">Nichts in der Fertigung.</div>
  <ul class="divide-y divide-line">
    <li v-for="x in liste" :key="x.id">
      <RouterLink :to="`/fertigung/${x.id}`" class="-mx-2 block rounded-lg px-2 py-2 transition hover:bg-surface2">
        <div class="flex items-start gap-2">
          <PartImage iso :teil="{ name: x.name, teilenummer: x.teilenummer, material: x.material, vorschaubild: x.vorschaubild }" :groesse="40" class="shrink-0" />
          <span class="min-w-0 flex-1">
            <span class="block text-sm font-medium [overflow-wrap:anywhere]"><span class="mr-1.5 inline-block h-2 w-2 rounded-full align-middle" :class="x.status === 'In Fertigung' ? 'bg-warn' : 'bg-line'" :title="x.status" /><Flame v-if="x.prioritaet !== 'Normal'" :size="12" class="mr-1 inline align-[-1px] text-accent" :title="x.prioritaet" />{{ x.name || 'Ohne Bezeichnung' }}</span>
            <span class="block text-xs text-mute [overflow-wrap:anywhere]">{{ x.kundeName }} · {{ x.auftragId }}<template v-if="x.teilenummer"> · {{ x.teilenummer }}</template></span>
          </span>
          <span class="shrink-0 text-right text-xs tnum">
            <span class="block font-medium">{{ x.produziert }}/{{ x.menge }}</span>
            <span v-if="termin(x.fertigBis)" class="block" :class="tageBis(x.fertigBis) < 0 ? 'font-medium text-accent' : 'text-mute'">{{ termin(x.fertigBis) }}</span>
          </span>
        </div>
        <div class="ml-[50px] mt-1.5 h-1 overflow-hidden rounded-full bg-line/70"><div class="h-full rounded-full" :class="x.status === 'In Fertigung' ? 'bg-warn' : 'bg-mute/40'" :style="{ width: anteil(x) * 100 + '%' }" /></div>
      </RouterLink>
    </li>
  </ul>
</template>
