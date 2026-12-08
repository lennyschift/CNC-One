<script setup>
// Versandprotokoll: jede Mail, die CNC One verschickt hat – angenommen, abgelehnt, nicht zugestellt (Rückläufer),
// Kopie im Gesendet-Ordner. Rückläufer erkennt der Mail-Abruf alle 5 Minuten.
import { ref, computed, watch, onMounted } from 'vue';
import { useRoute } from 'vue-router';
import { Send, Search, X, RefreshCw, Inbox } from '@lucide/vue';
import { call } from '../data/api.js';
import VersandStatus from '../components/VersandStatus.vue';
import { datumMitKw } from '../lib/kw.js';

const route = useRoute();
const daten = ref(null);
const filter = ref(route.query.id ? 'alle' : 'probleme');
const suche = ref('');
const laedt = ref(false);

async function laden() {
  laedt.value = true;
  try {
    daten.value = await call('cnc_one.api.versand.liste', { status: filter.value === 'alle' ? '' : filter.value, suche: suche.value });
  } finally {
    laedt.value = false;
  }
}
let warte;
watch(suche, () => { clearTimeout(warte); warte = setTimeout(laden, 300); });
watch(filter, laden);
onMounted(laden);

const z = computed(() => daten.value?.zaehler ?? {});
const probleme = computed(() => (z.value['Teilweise abgelehnt'] ?? 0) + (z.value['Verzögert'] ?? 0) + (z.value['Nicht zugestellt'] ?? 0) + (z.value.kopieFehlt ?? 0));
const filterListe = computed(() => [
  { id: 'probleme', label: 'Probleme', n: probleme.value },
  { id: 'alle', label: 'Alle' },
  ...(daten.value?.status ?? []).map((s) => ({ id: s, label: s, n: z.value[s] ?? 0 })),
]);
const zeit = (iso) => (iso ? `${datumMitKw(iso.slice(0, 10))} ${iso.slice(11, 16)}` : '');
</script>

<template>
  <div class="mx-auto max-w-[1200px]">
    <div class="mb-4 flex flex-wrap items-end gap-3">
      <div class="mr-auto">
        <h1 class="flex items-center gap-2 text-lg font-semibold"><Send :size="18" class="text-accent" /> Versandprotokoll</h1>
        <p class="mt-0.5 max-w-[720px] text-sm text-mute">Jede Mail, die CNC One verschickt hat. „Vom Server angenommen“ heißt: Sie ist raus. Kommt ein Rückläufer („Unzustellbar“), erkennt ihn der Mail-Abruf und die Mail steht hier als „nicht zugestellt“ (und in der Klingel).</p>
      </div>
      <RouterLink to="/posteingang" class="btn"><Inbox :size="15" /> Posteingang</RouterLink>
      <button class="btn" :disabled="laedt" @click="laden"><RefreshCw :size="15" :class="laedt ? 'animate-spin' : ''" /> Aktualisieren</button>
    </div>

    <div class="mb-4 flex flex-wrap items-center gap-3">
      <div class="flex flex-wrap gap-1 rounded-xl border border-line bg-surface p-1">
        <button v-for="f in filterListe" :key="f.id" class="rounded-lg px-3 py-1.5 text-sm transition" :class="filter === f.id ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="filter = f.id">
          {{ f.label }}<span v-if="f.n !== undefined" class="ml-1 tnum text-xs opacity-70">{{ f.n }}</span>
        </button>
      </div>
      <label class="relative min-w-[260px] flex-1">
        <Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
        <input v-model="suche" class="field !pl-9 !pr-8" placeholder="Betreff, Empfänger, Beleg suchen" />
        <button v-if="suche" class="absolute right-2 top-1/2 -translate-y-1/2 text-mute hover:text-ink" @click="suche = ''"><X :size="14" /></button>
      </label>
    </div>

    <p v-if="daten === null" class="px-2 text-sm text-mute">Lädt …</p>
    <div v-else-if="!daten.zeilen.length" class="card grid place-items-center px-6 py-10 text-center">
      <Send :size="28" class="text-mute" :stroke-width="1.5" />
      <p class="mt-2 text-sm font-medium">{{ filter === 'probleme' ? 'Keine Probleme – alle Mails sind raus.' : 'Keine Mails in diesem Filter.' }}</p>
    </div>
    <div v-else class="space-y-2">
      <div v-for="v in daten.zeilen" :key="v.id" class="card flex flex-wrap items-start gap-x-4 gap-y-2 p-4" :class="route.query.id === v.id ? 'ring-2 ring-accent/40' : ''">
        <div class="w-36 shrink-0 text-xs text-mute tnum">{{ zeit(v.datum) }}</div>
        <div class="min-w-[260px] flex-1">
          <div class="break-words text-sm font-medium">{{ v.betreff || '(ohne Betreff)' }}</div>
          <div class="break-words text-xs text-mute">an {{ v.empfaenger }}</div>
          <div class="mt-1.5"><VersandStatus :v="v" :offen="route.query.id === v.id" /></div>
        </div>
        <div class="w-48 shrink-0 text-right text-xs">
          <RouterLink v-if="v.bezugLink" :to="v.bezugLink" class="font-medium text-accent hover:underline">{{ v.bezugTitel }} {{ v.bezugName }}</RouterLink>
          <span v-else-if="v.bezugName" class="text-mute">{{ v.bezugTitel }} {{ v.bezugName }}</span>
        </div>
      </div>
    </div>
  </div>
</template>
