<script setup>
import FilterLeiste from '../components/FilterLeiste.vue';
import ListenTabelle from '../components/ListenTabelle.vue';
import { ref, computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { Plus, Search, Truck, Factory, ChevronDown } from '@lucide/vue';
import PartImage from '../components/PartImage.vue';
import StatusBadge from '../components/StatusBadge.vue';
import ProjektMarke from '../components/ProjektMarke.vue';
import LieferscheinDialog from '../components/LieferscheinDialog.vue';
import ExternLieferscheinDialog from '../components/ExternLieferscheinDialog.vue';
import { jeLieferant } from '../lib/lieferextern.js';
import { useLieferung } from '../stores/lieferung.js';
import { useBelege } from '../stores/belege.js';

const l = useLieferung();
const belege = useBelege();
const router = useRouter();
onMounted(() => { belege.auftraegeNeuLaden(); vorschlaegeLaden(); });
// Vorschläge: offene Fremd-Arbeitsgänge der Fertigung, für die noch kein Lieferschein da ist
const vorschlaege = ref([]);
const vorschlaegeOffen = ref(false); // auch zeigen, was noch in Arbeit ist
async function vorschlaegeLaden() { vorschlaege.value = jeLieferant((await l.externVorschlaege())?.zeilen ?? []); }
const versandbereit = computed(() => vorschlaege.value.filter((g) => g.bereit > 0));
const nochInArbeit = computed(() => vorschlaege.value.filter((g) => !g.bereit));
const externDialog = ref(null);

const filter = ref('Alle');
const suche = ref('');
const dialog = ref(false);
const filterListe = ['Alle', 'Bereit', 'Geliefert', 'Storniert'];
const an = ref(''); // '' | 'Kunde' | 'Lieferant'

// Filter (anpassbar, siehe FilterLeiste): erst die Schnellfilter oben, dann die gespeicherten/angehefteten Filter
const zeilen = ref([]);
const anzahl = ref(0); // nach den Spaltenfiltern
const beschriftungen = {'status': 'Status', 'art': 'An', 'empfaenger': 'Empfänger', 'kundeName': 'Kunde', 'projekt': 'Projekt', 'lieferdatum': 'Lieferdatum', 'positionen.teil.name': 'Bauteil', 'positionen.teil.teilenummer': 'Teilenummer', 'positionen.auftragId': 'Auftrag'};
const vorgefiltert = computed(() => {
  const q = suche.value.trim().toLowerCase();
  return l.lieferscheine.filter((x) => (filter.value === 'Alle' || x.status === filter.value) && (!an.value || x.art === an.value)
    && (!q || `${x.id} ${x.empfaenger} ${x.kundenbestellnr} ${projekteVon(x).join(' ')} ${x.positionen.map((p) => `${p.teil.name} ${p.teil.teilenummer} ${p.auftragId || p.bezugAuftrag} ${p.arbeitsgang}`).join(' ')}`.toLowerCase().includes(q)));
});
const de = (iso) => (iso ? new Date(iso).toLocaleDateString('de-DE') : '');
const auftraegeVon = (x) => [...new Set(x.positionen.map((p) => p.auftragId || p.bezugAuftrag).filter(Boolean))];
const projekteVon = (x) => [...new Set(auftraegeVon(x).map((id) => belege.auftrag(id)?.projekt).filter(Boolean))];
const stueck = (x) => x.positionen.reduce((n, p) => n + p.menge, 0);
const SPALTEN = [
  { key: 'id', label: 'Nummer', breite: '130px' },
  { key: 'bauteile', label: 'Bauteile', wert: (x) => x.positionen.length, filter: (x) => x.positionen.flatMap((p) => [p.teil.name, p.teil.teilenummer]), sortText: ['Wenige zuerst', 'Viele zuerst'] },
  { key: 'empfaenger', label: 'Empfänger' },
  { key: 'projekt', label: 'Projekt', wert: (x) => projekteVon(x).join(', '), filter: projekteVon },
  { key: 'auftraege', label: 'Aufträge', wert: (x) => auftraegeVon(x).join(', '), filter: auftraegeVon },
  { key: 'menge', label: 'Menge', rechts: true, wert: stueck },
  { key: 'datum', label: 'Datum', typ: 'datum', wert: (x) => x.gelieferAm || x.lieferdatum || x.erstellt },
  { key: 'status', label: 'Status' },
];
// Ohne geplanten Lieferanten: den ersten Arbeitsgang vorwählen, der Lieferant wird im Dialog gewählt
function externOeffnen(g) { externDialog.value = g.lieferant ? { lieferant: g.lieferant } : { fertigungId: g.zeilen[0].fertigungId, agId: g.zeilen[0].agId }; }
function angelegt(rec) { externDialog.value = null;  dialog.value = false; router.push(`/lieferscheine/${rec.id}`); }
</script>

<template>
  <div class="mx-auto max-w-[1800px]">
    <div class="mb-5 flex flex-wrap items-center gap-3">
      <div class="flex gap-1 rounded-xl border border-line bg-surface p-1">
        <button v-for="f in filterListe" :key="f" class="rounded-lg px-3 py-1.5 text-sm transition" :class="filter === f ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="filter = f">{{ f }}</button>
      </div>
      <label class="relative">
        <Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
        <input v-model="suche" class="field !w-64 !pl-9" placeholder="Nummer, Projekt, Kunde, Bauteil …" />
      </label>
      <select v-model="an" class="field !w-auto" title="Empfänger"><option value="">an alle</option><option value="Kunde">an Kunden</option><option value="Lieferant">an Lieferanten</option></select>
      <span class="ml-auto text-sm text-mute tnum">{{ anzahl }} von {{ l.lieferscheine.length }}</span>
      <button class="btn btn-primary" @click="dialog = true"><Plus :size="16" /> Neuer Lieferschein</button>
      <button class="btn" title="Warenausgang zur Fremdvergabe oder andere Ware, die nicht zum Kunden geht" @click="externDialog = {}"><Factory :size="16" /> An Lieferanten</button>
    </div>

    <!-- Vorschläge aus der Fertigung: was zu Lieferanten muss -->
    <section v-if="vorschlaege.length" class="card mb-5 p-4">
      <h2 class="flex flex-wrap items-center gap-2 text-sm font-semibold"><Factory :size="15" class="text-accent" /> Ware zu Lieferanten <span class="font-normal text-mute">{{ versandbereit.length ? 'versandbereit aus der Fertigung, noch ohne Lieferschein' : 'noch nichts versandbereit' }}</span></h2>
      <div class="mt-3 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        <div v-for="g in vorschlaegeOffen ? vorschlaege : versandbereit" :key="g.lieferant" class="flex flex-col gap-2 rounded-xl border border-line p-3">
          <div class="flex flex-wrap items-center gap-2"><span class="font-medium" :class="g.lieferant ? '' : 'text-warn'">{{ g.lieferant || 'Lieferant noch offen' }}</span><span class="ml-auto text-xs tnum" :class="g.bereit ? 'text-ok' : 'text-mute'">{{ g.bereit ? `${g.bereit} Stk bereit` : 'noch in Arbeit' }}</span></div>
          <div v-for="z in g.zeilen.filter((x) => vorschlaegeOffen || x.bereit)" :key="`${z.fertigungId}|${z.agId}|${z.sendungId}`" class="flex items-start gap-2.5 text-xs">
            <PartImage :teil="z.teil" :groesse="34" />
            <div class="min-w-0 flex-1"><div class="break-words"><RouterLink :to="`/fertigung/${z.fertigungId}`" class="font-medium hover:underline">{{ z.teil.name || z.teil.teilenummer }}</RouterLink> <span class="text-mute">{{ z.teil.teilenummer }}</span></div>
              <div class="break-words text-mute">{{ z.arbeitsgang }} · <span class="tnum">{{ z.bereit }} von {{ z.offen }} Stk bereit</span><template v-if="z.bereit < z.offen && z.offenDavor"> · davor: {{ z.offenDavor }}</template></div></div>
          </div>
          <button class="btn mt-auto justify-center !py-1.5 text-sm" :class="g.bereit ? 'btn-primary' : ''" @click="externOeffnen(g)"><Truck :size="15" /> Lieferschein anlegen</button>
        </div>
      </div>
      <button v-if="nochInArbeit.length || versandbereit.some((g) => g.zeilen.length > g.positionen)" type="button" class="mt-3 inline-flex items-center gap-1 text-xs text-accent hover:underline" @click="vorschlaegeOffen = !vorschlaegeOffen"><ChevronDown :size="13" :class="vorschlaegeOffen ? 'rotate-180' : ''" /> {{ vorschlaegeOffen ? 'Nur Versandbereites zeigen' : 'Auch zeigen, was noch in Arbeit ist' }}</button>
    </section>

    <FilterLeiste v-model="zeilen" class="mb-4" :liste="vorgefiltert" modul="lieferscheine" :beschriftungen="beschriftungen" :standard-angeheftet="[]" />
    <ListenTabelle :spalten="SPALTEN" :zeilen="zeilen" v-model:anzahl="anzahl" modul="lieferscheine" :link="(x) => `/lieferscheine/${x.id}`" min-breite="1000px">
      <template #id="{ x }"><span class="font-semibold tnum" :class="x.status === 'Storniert' ? 'text-mute line-through' : ''">{{ x.id }}</span></template>
      <template #bauteile="{ x }"><div class="flex max-w-[330px] flex-wrap gap-1.5">
              <span v-for="(p, i) in x.positionen.slice(0, 12)" :key="i" :title="[p.teil.name, p.teil.teilenummer].filter(Boolean).join(' · ') || 'Bauteil'"><PartImage :teil="p.teil" :groesse="40" /></span>
              <span v-if="x.positionen.length > 12" class="grid h-10 w-10 place-items-center rounded-lg border border-line bg-surface2 text-[11px] font-medium text-mute">+{{ x.positionen.length - 12 }}</span>
              <span v-if="!x.positionen.length" class="text-mute">–</span>
            </div></template>
      <template #empfaenger="{ x }"><span class="break-words">{{ x.empfaenger || '–' }}</span><span v-if="x.art === 'Lieferant'" class="ml-2 whitespace-nowrap rounded-full bg-surface2 px-2 py-0.5 text-[11px] text-mute">Lieferant</span></template>
      <template #projekt="{ x }"><div class="flex flex-wrap gap-1"><ProjektMarke v-for="pr in projekteVon(x)" :key="pr" :projekt="pr" /><span v-if="!projekteVon(x).length" class="text-mute">–</span></div></template>
      <template #auftraege="{ x }"><span class="text-xs tnum">{{ auftraegeVon(x).join(', ') || 'ohne Auftrag' }}</span></template>
      <template #menge="{ x }">{{ stueck(x) }} Stk</template>
      <template #datum="{ x }"><span class="tnum">{{ de(x.gelieferAm || x.lieferdatum || x.erstellt) || '–' }}</span></template>
      <template #status="{ x }"><StatusBadge :status="x.status" /></template>
      <template #leer>
        <div class="grid place-items-center px-6 py-16 text-center">
          <Truck :size="36" class="text-mute" :stroke-width="1.4" />
          <p class="mt-3 text-sm font-medium">{{ l.lieferscheine.length ? 'Keine Lieferscheine in diesem Filter' : 'Noch keine Lieferscheine' }}</p>
          <p class="mt-1 max-w-sm text-xs text-mute">Lieferscheine entstehen im Auftrag über „Lieferschein erstellen“ oder hier frei aus den Bauteilen eines Kunden. Sie dürfen auch schon vor der Fertigung angelegt werden.</p>
        </div>
      </template>
    </ListenTabelle>

    <LieferscheinDialog v-if="dialog" @schliessen="dialog = false" @angelegt="angelegt" />
    <ExternLieferscheinDialog v-if="externDialog" v-bind="externDialog" @schliessen="externDialog = null" @angelegt="angelegt" />
  </div>
</template>
