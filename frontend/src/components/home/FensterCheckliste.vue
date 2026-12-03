<script setup>
// To-dos aus den Checklisten der Fertigung: je Fertigungsbauteil die offenen Punkte, Pflichtpunkte zuerst; direkt abhakbar.
import { ref, computed } from 'vue';
import PartImage from '../PartImage.vue';
import { Flame, Check } from '@lucide/vue';
import { call } from '../../data/api.js';
import { useUi } from '../../stores/ui.js';
import { tageBis } from '../../lib/frist.js';

const props = defineProps({daten: Array, fenster: Object, einstellungen: Boolean });
const ui = useUi();
const erledigt = ref(new Set()); // gerade abgehakt (bis zum nächsten Laden)
const liste = computed(() => (props.daten ?? [])
  .map((x) => ({ ...x, offen: x.offen.filter((p) => !erledigt.value.has(`${x.id}:${p.id}`)) }))
  .filter((x) => x.offen.length));
const anzahl = computed(() => liste.value.reduce((s, x) => s + x.offen.length, 0));

async function abhaken(x, p) {
  const k = `${x.id}:${p.id}`;
  erledigt.value = new Set([...erledigt.value, k]);
  try {
    await call('cnc_one.api.fertigung.check_setzen', { id: x.id, punkt: p.id, erledigt: 1 });
  } catch (e) {
    erledigt.value = new Set([...erledigt.value].filter((y) => y !== k));
    ui.toast(e.message, 'warn');
  }
}
const termin = (iso) => {
  if (!iso) return '';
  const t = tageBis(iso);
  return t < 0 ? `${-t} Tage überfällig` : t === 0 ? 'fertig bis heute' : `fertig bis ${new Date(iso).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' })}`;
};
</script>

<template>
  <div v-if="!liste.length" class="py-6 text-center text-sm text-mute">Alle Checklisten sind abgehakt.</div>
  <div v-else class="mb-2 text-xs text-mute tnum">{{ anzahl }} offene Punkte an {{ liste.length }} Bauteilen</div>
  <div class="space-y-3">
    <div v-for="x in liste" :key="x.id" class="rounded-xl border border-line p-2.5">
      <RouterLink :to="`/fertigung/${x.id}`" class="flex items-start gap-2.5 hover:underline">
        <PartImage iso :teil="{ name: x.name, teilenummer: x.teilenummer, material: x.material, vorschaubild: x.vorschaubild }" :groesse="40" class="shrink-0" />
        <div class="min-w-0 flex-1">
        <div class="text-sm font-medium [overflow-wrap:anywhere]"><Flame v-if="x.prioritaet !== 'Normal'" :size="12" class="mr-1 inline align-[-1px] text-accent" :title="x.prioritaet" />{{ x.name || 'Ohne Bezeichnung' }}</div>
        <div class="text-xs text-mute [overflow-wrap:anywhere]">{{ x.teilenummer }}<template v-if="x.teilenummer"> · </template>{{ x.auftragId }} · {{ x.kundeName }}<template v-if="termin(x.fertigBis)"> · <span :class="tageBis(x.fertigBis) < 0 ? 'font-medium text-accent' : ''">{{ termin(x.fertigBis) }}</span></template></div>
        </div>
      </RouterLink>
      <ul class="mt-1.5 space-y-1 pl-[50px]">
        <li v-for="p in x.offen" :key="p.id" class="flex items-start gap-2 text-sm">
          <button type="button" class="mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded border border-line text-transparent transition hover:border-ok hover:text-ok" title="Abhaken" @click="abhaken(x, p)"><Check :size="11" :stroke-width="3" /></button>
          <span class="[overflow-wrap:anywhere]">{{ p.text }}<span v-if="p.pflicht" class="ml-1.5 rounded-full bg-accent-soft px-1.5 py-px align-middle text-[10px] font-semibold text-accent">Pflicht</span></span>
        </li>
      </ul>
    </div>
  </div>
</template>
