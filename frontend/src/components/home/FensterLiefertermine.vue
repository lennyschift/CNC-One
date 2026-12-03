<script setup>
// Liefertermine der offenen Auftragspositionen (noch nicht vollständig geliefert), Überfälliges zuerst, nach Tag gruppiert.
import { computed } from 'vue';
import PartImage from '../PartImage.vue';
import { useHome } from '../../stores/home.js';
import { tageBis } from '../../lib/frist.js';
import { kwText } from '../../lib/kw.js';

const props = defineProps({ fenster: Object, daten: Array, einstellungen: Boolean });
const home = useHome();
const tage = computed(() => Number(props.fenster.opt?.tage) || 21);
const liste = computed(() => (props.daten ?? []).filter((x) => tageBis(x.termin) <= tage.value));
function gruppe(iso) {
  const t = tageBis(iso);
  if (t < 0) return 'Überfällig';
  if (t === 0) return 'Heute';
  if (t <= 7) return 'Diese Woche';
  if (t <= 14) return 'Nächste Woche';
  return 'Später';
}
const gruppen = computed(() => {
  const g = [];
  for (const x of liste.value) {
    const n = gruppe(x.termin);
    if (g.at(-1)?.name !== n) g.push({ name: n, zeilen: [] });
    g.at(-1).zeilen.push(x);
  }
  return g;
});
const datum = (iso) => new Date(iso).toLocaleDateString('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit' });
const stand = (x) => (x.fertigungStatus === 'Fertig' ? 'gefertigt' : x.fertigungStatus ? `${x.fertigungStatus} · ${x.produziert}/${x.menge}` : 'Fertigung nicht gestartet');
</script>

<template>
  <div v-if="einstellungen" class="mb-3 flex items-center gap-2 rounded-xl bg-surface2 p-2 text-xs">
    <span class="text-mute">Zeitraum</span>
    <button v-for="t in [7, 14, 21, 42, 90]" :key="t" type="button" class="rounded-full border px-2.5 py-1 transition" :class="tage === t ? 'border-accent/50 bg-accent-soft text-accent' : 'border-line bg-surface text-mute hover:text-ink'" @click="home.opt(fenster.id, { tage: t }, true)">{{ t }} Tage</button>
  </div>
  <div v-if="!liste.length" class="py-6 text-center text-sm text-mute">Keine offenen Liefertermine in den nächsten {{ tage }} Tagen.</div>
  <div v-for="g in gruppen" :key="g.name" class="mb-2">
    <div class="mb-1 text-[11px] font-semibold uppercase tracking-wide" :class="g.name === 'Überfällig' ? 'text-accent' : 'text-mute'">{{ g.name }}</div>
    <ul class="divide-y divide-line">
      <li v-for="x in g.zeilen" :key="`${x.auftragId}-${x.name}-${x.termin}`">
        <RouterLink :to="x.fertigungId ? `/fertigung/${x.fertigungId}` : `/auftraege/${x.auftragId}`" class="-mx-2 flex items-start gap-3 rounded-lg px-2 py-1.5 transition hover:bg-surface2">
          <span class="w-20 shrink-0 text-xs font-medium tnum" :class="tageBis(x.termin) < 0 ? 'text-accent' : tageBis(x.termin) <= 2 ? 'text-warn' : 'text-mute'">{{ datum(x.termin) }}<span class="block text-[10px] font-normal text-mute">{{ kwText(x.termin) }}</span></span>
          <PartImage iso :teil="{ name: x.name, teilenummer: x.teilenummer, material: x.material, vorschaubild: x.vorschaubild }" :groesse="40" class="shrink-0" />
          <span class="min-w-0 flex-1">
            <span class="block text-sm font-medium [overflow-wrap:anywhere]">{{ x.name || 'Ohne Bezeichnung' }} <span class="font-normal text-mute tnum">· {{ x.menge - x.geliefert }} Stk<template v-if="x.geliefert"> (von {{ x.menge }})</template></span></span>
            <span class="block text-xs text-mute [overflow-wrap:anywhere]">{{ x.kundeName }} · {{ x.auftragId }}<template v-if="x.teilenummer"> · {{ x.teilenummer }}</template></span>
            <span class="block text-[11px]" :class="x.fertigungStatus === 'Fertig' ? 'text-ok' : x.fertigungStatus ? 'text-mute' : 'text-warn'">{{ stand(x) }}</span>
          </span>
        </RouterLink>
      </li>
    </ul>
  </div>
</template>
