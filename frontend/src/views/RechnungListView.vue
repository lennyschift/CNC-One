<script setup>
import FilterLeiste from '../components/FilterLeiste.vue';
import ListenTabelle from '../components/ListenTabelle.vue';
import { ref, computed, onMounted } from 'vue';
import { Search, Receipt, PackageCheck, ChevronDown, Send, TriangleAlert } from '@lucide/vue';
import RechnungNav from '../components/RechnungNav.vue';
import StatusBadge from '../components/StatusBadge.vue';
import ProjektMarke from '../components/ProjektMarke.vue';
import { useBelege } from '../stores/belege.js';
import { useRechnung } from '../stores/rechnung.js';
import { eur } from '../lib/format.js';

const store = useRechnung();
const belege = useBelege();
const projektVon = (r) => belege.auftrag(r.auftragId)?.projekt ?? '';
onMounted(() => { store.neuLaden().catch(() => {}); store.nichtBerechnetLaden().catch(() => {}); });
// Aufträge komplett geliefert, aber ohne (vollständige) festgeschriebene Rechnung
const vergessenOffen = ref(true);
const summeVergessen = computed(() => store.nichtBerechnet.reduce((n, x) => n + x.betrag, 0));

const filter = ref('Alle');
const suche = ref('');
const filterListe = ['Alle', 'Entwurf', 'Offen', 'Überfällig', 'Bezahlt', 'Storniert'];

const offene = computed(() => store.rechnungen.filter((r) => r.status === 'Offen' || r.status === 'Teilbezahlt'));
const ueberfaellige = computed(() => offene.value.filter((r) => r.tageUeberfaellig > 0));
const summe = (l) => l.reduce((n, r) => n + r.offen, 0);

const passt = (r) => {
  switch (filter.value) {
    case 'Entwurf': return r.status === 'Entwurf';
    case 'Offen': return r.status === 'Offen' || r.status === 'Teilbezahlt';
    case 'Überfällig': return r.tageUeberfaellig > 0;
    case 'Bezahlt': return r.status === 'Bezahlt';
    case 'Storniert': return r.status === 'Storniert' || r.status === 'Gutschrift';
    default: return true;
  }
};
// Filter (anpassbar, siehe FilterLeiste): erst die Schnellfilter oben, dann die gespeicherten/angehefteten Filter
const zeilen = ref([]);
const anzahl = ref(0); // nach den Spaltenfiltern
const beschriftungen = {'status': 'Status', 'kundeName': 'Kunde', 'nummer': 'Rechnungsnummer', 'projekt': 'Projekt', 'netto': 'Netto', 'brutto': 'Brutto', 'datum': 'Rechnungsdatum', 'faelligAm': 'Fällig am', 'tageUeberfaellig': 'Tage überfällig', 'auftragId': 'Auftrag'};
const vorgefiltert = computed(() => {
  const q = suche.value.trim().toLowerCase();
  return store.rechnungen.filter((r) => passt(r) && (!q || `${r.nummer} ${r.id} ${r.kundeName} ${r.auftragId} ${r.kundenbestellnr} ${projektVon(r)}`.toLowerCase().includes(q)));
});
const de = (iso) => (iso ? new Date(iso).toLocaleDateString('de-DE') : '–');
const offenStatus = (r) => r.status === 'Offen' || r.status === 'Teilbezahlt';
const SPALTEN = [
  { key: 'nummer', label: 'Nummer', breite: '140px' },
  { key: 'kundeName', label: 'Kunde' },
  { key: 'projekt', label: 'Projekt', wert: projektVon },
  { key: 'auftragId', label: 'Auftrag' },
  { key: 'art', label: 'Art', wert: (r) => r.art || 'Rechnung' },
  { key: 'rechnungsdatum', label: 'Datum', typ: 'datum' },
  { key: 'faelligAm', label: 'Fällig', typ: 'datum' },
  { key: 'brutto', label: 'Brutto', rechts: true },
  { key: 'offen', label: 'Offen', rechts: true, wert: (r) => (offenStatus(r) ? r.offen : 0) },
  { key: 'status', label: 'Status' },
];
</script>

<template>
  <div class="mx-auto max-w-[1800px]">
    <RechnungNav />
    <div class="mb-4 flex flex-wrap items-center gap-3">
      <div class="rounded-2xl bg-surface2 px-4 py-2.5"><div class="label">Offene Posten</div><div class="text-xl font-semibold tnum">{{ eur(summe(offene)) }}</div><div class="text-[11px] text-mute">{{ offene.length }} Rechnung{{ offene.length === 1 ? '' : 'en' }}</div></div>
      <div v-if="ueberfaellige.length" class="rounded-2xl bg-accent-soft px-4 py-2.5 text-accent"><div class="label !text-accent">Überfällig</div><div class="text-xl font-semibold tnum">{{ eur(summe(ueberfaellige)) }}</div><div class="text-[11px]">{{ ueberfaellige.length }} Rechnung{{ ueberfaellige.length === 1 ? '' : 'en' }}</div></div>
      <button v-if="store.nichtBerechnet.length" type="button" class="rounded-2xl bg-warn/10 px-4 py-2.5 text-left text-warn transition hover:bg-warn/15" @click="vergessenOffen = !vergessenOffen"><div class="label !text-warn">Geliefert, nicht berechnet</div><div class="text-xl font-semibold tnum">{{ eur(summeVergessen) }}</div><div class="text-[11px]">netto · {{ store.nichtBerechnet.length }} Auftr{{ store.nichtBerechnet.length === 1 ? 'ag' : 'äge' }}</div></button>
      <span class="ml-auto text-sm text-mute tnum">{{ anzahl }} von {{ store.rechnungen.length }}</span>
    </div>
    <!-- Komplett ausgelieferte Aufträge ohne (vollständige) Rechnung -->
    <section v-if="store.nichtBerechnet.length && vergessenOffen" class="card mb-5 overflow-hidden border-warn/40">
      <header class="flex items-center gap-2 border-b border-line px-5 py-3">
        <PackageCheck :size="16" class="text-warn" />
        <h2 class="text-sm font-semibold">Komplett ausgeliefert, aber noch nicht berechnet</h2>
        <span class="text-xs text-mute">alle Mengen auf Lieferscheinen, aber keine festgeschriebene Rechnung über die ganze Menge</span>
        <button type="button" class="ml-auto grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2" title="Einklappen" @click="vergessenOffen = false"><ChevronDown :size="16" class="rotate-180" /></button>
      </header>
      <div class="divide-y divide-line">
        <RouterLink v-for="x in store.nichtBerechnet" :key="x.auftragId" :to="x.entwurf ? `/rechnungen/${x.entwurf}` : `/auftraege/${x.auftragId}?rechnung=1`" class="grid grid-cols-[140px_minmax(0,1fr)_150px_130px_170px] items-center gap-4 px-5 py-2.5 text-sm hover:bg-surface2/60">
          <span class="font-semibold tnum">{{ x.auftragId }}</span>
          <span class="min-w-0"><span class="block truncate">{{ x.kundeName }}</span><span v-if="x.kundenbestellnr" class="block truncate text-xs text-mute">Bestellung {{ x.kundenbestellnr }}</span></span>
          <span class="text-xs"><span class="block tnum">geliefert {{ de(x.letzteLieferung) }}</span><span class="block" :class="x.tage > 14 ? 'font-medium text-accent' : 'text-mute'">vor {{ x.tage }} Tag{{ x.tage === 1 ? '' : 'en' }}</span></span>
          <span class="text-right"><span class="block font-semibold tnum">{{ eur(x.betrag) }}</span><span class="block text-[11px] text-mute tnum">{{ x.offen }} von {{ x.bestellt }} Stk offen</span></span>
          <span class="justify-self-end"><span v-if="x.entwurf" class="btn !py-1 text-xs">Entwurf öffnen</span><span v-else class="btn btn-primary !py-1 text-xs"><Receipt :size="14" /> Rechnung erstellen</span></span>
        </RouterLink>
      </div>
    </section>
    <div class="mb-5 flex flex-wrap items-center gap-3">
      <div class="flex flex-wrap gap-1 rounded-xl border border-line bg-surface p-1">
        <button v-for="f in filterListe" :key="f" class="rounded-lg px-3 py-1.5 text-sm transition" :class="filter === f ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="filter = f">{{ f }}</button>
      </div>
      <label class="relative">
        <Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
        <input v-model="suche" class="field !w-64 !pl-9" placeholder="Nummer, Projekt, Kunde, Auftrag …" />
      </label>
    </div>

    <FilterLeiste v-model="zeilen" class="mb-4" :liste="vorgefiltert" modul="rechnungen" :beschriftungen="beschriftungen" :standard-angeheftet="[]" />
    <ListenTabelle :spalten="SPALTEN" :zeilen="zeilen" v-model:anzahl="anzahl" modul="rechnungen" :link="(r) => `/rechnungen/${r.id}`" min-breite="1100px">
      <template #nummer="{ x }"><span class="font-semibold tnum" :class="x.status === 'Storniert' ? 'text-mute line-through' : ''">{{ x.nummer || 'Entwurf' }}</span></template>
      <template #kundeName="{ x }"><div class="[overflow-wrap:anywhere]">{{ x.kundeName }}</div><div v-if="x.kundenbestellnr" class="[overflow-wrap:anywhere] text-xs text-mute">Bestellung {{ x.kundenbestellnr }}</div></template>
      <template #projekt="{ x }"><ProjektMarke v-if="projektVon(x)" :projekt="projektVon(x)" /><span v-else class="text-mute">–</span></template>
      <template #auftragId="{ x }"><span class="tnum">{{ x.auftragId || '–' }}</span></template>
      <template #art="{ x }"><span class="text-xs">{{ x.art || 'Rechnung' }}</span></template>
      <template #rechnungsdatum="{ x }"><span class="tnum">{{ de(x.rechnungsdatum) }}</span></template>
      <template #faelligAm="{ x }"><span class="tnum" :class="x.tageUeberfaellig > 0 && offenStatus(x) ? 'font-semibold text-accent' : ''">{{ de(x.faelligAm) }}</span><div v-if="x.tageUeberfaellig > 0 && offenStatus(x)" class="text-[11px] text-accent">{{ x.tageUeberfaellig }} Tage überfällig</div></template>
      <template #brutto="{ x }"><span class="font-semibold" :class="x.brutto < 0 ? 'text-accent' : ''">{{ eur(x.brutto) }}</span></template>
      <template #offen="{ x }"><span :class="offenStatus(x) ? 'text-warn' : 'text-mute'">{{ offenStatus(x) ? eur(x.offen) : '–' }}</span></template>
      <template #status="{ x }"><div class="flex flex-col items-start gap-1"><StatusBadge :status="x.status" /><span v-if="x.nummer && x.status !== 'Entwurf' && x.status !== 'Storniert' && !x.gesendetAm" class="inline-flex items-center gap-1 text-[11px] text-warn" title="Die Rechnung ist noch nicht per Mail verschickt"><Send :size="11" /> nicht versendet</span><span v-if="x.nummer && !['Entwurf', 'Storniert'].includes(x.status) && !x.eRechnung?.zugferd" class="inline-flex items-center gap-1 text-[11px] text-accent" :title="x.eRechnung?.hinweis || 'Es wurde keine E-Rechnung erzeugt'"><TriangleAlert :size="11" /> keine E-Rechnung</span></div></template>
      <template #leer>
        <div class="grid place-items-center px-6 py-16 text-center">
          <Receipt :size="36" class="text-mute" :stroke-width="1.4" />
          <p class="mt-3 text-sm font-medium">{{ store.rechnungen.length ? 'Keine Rechnungen in diesem Filter' : 'Noch keine Rechnungen' }}</p>
          <p class="mt-1 max-w-sm text-xs text-mute">Rechnungen entstehen immer im Auftrag über „Rechnung erstellen“, als Gesamtrechnung oder Teilrechnung aus Lieferscheinen.</p>
          <RouterLink to="/auftraege" class="btn mt-4">Zu den Aufträgen</RouterLink>
        </div>
      </template>
    </ListenTabelle>
  </div>
</template>
