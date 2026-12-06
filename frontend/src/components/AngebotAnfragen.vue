<script setup>
// Lieferantenanfragen zu einem Angebot (auch ein Entwurf ist ein Angebot). Als Leiste in der Workbench und als Karte im Angebot.
// Eine Anfrage hat eine Nummer und geht an mehrere Lieferanten: angezeigt wird je Nummer, mit den Lieferanten darin;
// ein Klick öffnet den Vergleich der Angebote.
import { computed } from 'vue';
import { Send, ArrowRight } from '@lucide/vue';
import StatusBadge from './StatusBadge.vue';
import PartImage from './PartImage.vue';
import { useAnfragen } from '../stores/anfragen.js';
import { zusammenfassung, zusammenfassungText } from '../lib/anfrage.js';
import { vorgaenge } from '../lib/vergleich.js';

const props = defineProps({
  ziel: { type: Object, required: true },
  // 'leiste': eine Zeile mit Chips, 'karte': Liste mit Positionen
  variante: { type: String, default: 'karte' },
});
const store = useAnfragen();
const liste = computed(() => store.fuerAngebot(props.ziel));
const gruppen = computed(() => vorgaenge(liste.value.filter((a) => a.status !== 'Ersetzt')));
const text = computed(() => `${gruppen.value.length} Anfrage${gruppen.value.length === 1 ? '' : 'n'} · ${zusammenfassungText(zusammenfassung(liste.value.filter((a) => a.status !== 'Ersetzt')))}`);
const antworten = (g) => g.anfragen.filter((a) => a.antwort).length;
const leistung = (g) => [...new Set(g.anfragen[0].positionen.map((p) => p.agName || p.teil?.name).filter(Boolean))].join(', ');
const alleLink = computed(() => `/anfragen?angebot=${props.ziel.angebotId}`);
const de = (iso) => new Date(iso).toLocaleDateString('de-DE');
</script>

<template>
  <!-- Leiste -->
  <section v-if="variante === 'leiste' && liste.length" class="card flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3">
    <div class="flex items-center gap-2 text-sm font-semibold"><Send :size="15" class="text-accent" /> Lieferantenanfragen</div>
    <span class="text-xs text-mute">{{ text }}</span>
    <div class="flex flex-wrap gap-2">
      <RouterLink v-for="g in gruppen" :key="g.vorgang" :to="`/anfragen/vergleich/${g.vorgang}`" class="inline-flex items-center gap-2 rounded-full border border-line bg-surface2 px-3 py-1 text-xs transition hover:border-accent/50" :title="g.anfragen.map((a) => `${a.lieferantName}: ${a.status}`).join(' · ')">
        <span class="font-semibold tnum">{{ g.vorgang }}</span><span class="text-mute">{{ leistung(g) }}</span><span class="text-mute">{{ g.anfragen.length }} Lieferant{{ g.anfragen.length === 1 ? '' : 'en' }}</span><span :class="antworten(g) ? 'text-ok' : 'text-warn'">{{ antworten(g) }} Angebot{{ antworten(g) === 1 ? '' : 'e' }}</span>
      </RouterLink>
    </div>
    <RouterLink :to="alleLink" class="ml-auto inline-flex items-center gap-1 text-xs text-accent hover:underline">Alle anzeigen <ArrowRight :size="12" /></RouterLink>
  </section>

  <!-- Karte -->
  <section v-else-if="variante === 'karte'" class="card p-5">
    <div class="mb-3 flex items-center justify-between">
      <h3 class="flex items-center gap-2 text-sm font-semibold"><Send :size="15" class="text-accent" /> Lieferantenanfragen</h3>
      <RouterLink v-if="liste.length" :to="alleLink" class="inline-flex items-center gap-1 text-xs text-accent hover:underline">Alle anzeigen <ArrowRight :size="12" /></RouterLink>
    </div>
    <ul v-if="liste.length" class="space-y-2.5">
      <li v-for="g in gruppen" :key="g.vorgang">
        <RouterLink :to="`/anfragen/vergleich/${g.vorgang}`" class="block rounded-xl border border-line p-3 transition hover:border-accent/50">
          <div class="flex items-center justify-between gap-2"><span class="text-sm font-semibold tnum">{{ g.vorgang }}</span><span class="text-xs" :class="antworten(g) ? 'text-ok' : 'text-warn'">{{ antworten(g) }} von {{ g.anfragen.length }} Angeboten</span></div>
          <div class="mt-1 flex flex-wrap gap-1">
            <span v-for="a in g.anfragen" :key="a.id" class="inline-flex items-center gap-1 rounded-md bg-surface2 px-1.5 py-0.5 text-[11px]">{{ a.lieferantName }} <StatusBadge :status="a.status" /></span>
          </div>
          <div class="mt-2 flex items-center gap-2">
            <div class="flex -space-x-2"><PartImage v-for="p in g.anfragen[0].positionen.slice(0, 4)" :key="p.key" :teil="p.teil" :groesse="26" class="ring-2 ring-surface" /></div>
            <span class="min-w-0 break-words text-xs text-mute">{{ leistung(g) }} · {{ de(g.anfragen[0].erstellt) }}</span>
          </div>
        </RouterLink>
      </li>
    </ul>
    <p v-else class="text-xs text-mute">Zu diesem Angebot wurde noch nichts an Lieferanten geschickt.</p>
    <p v-if="liste.length" class="mt-3 text-xs text-mute">{{ text }}</p>
  </section>
</template>
