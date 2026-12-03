<script setup>
// Startseite (Home): die eigene Kommandozentrale. Jeder Benutzer legt sich Fenster auf ein feines Raster (24 Spalten,
// 40-px-Zeilen), verschiebt sie (Kopf ziehen oder Pfeile) und ändert die Größe (Ecke, rechte oder untere Kante).
// Diagramme baut sich jeder selbst (Datenquelle, Kennzahl, Einteilung, Filter, Darstellung). Die Anordnung wird je Benutzer am
// Server gespeichert; ohne eigene Anordnung gibt es einen Vorschlag passend zur Rolle.
import { ref, computed, onMounted, onBeforeUnmount } from 'vue';
import { LayoutGrid, Plus, Check, RefreshCw, RotateCcw, X } from '@lucide/vue';
import { useHome } from '../stores/home.js';
import { useMail } from '../stores/mail.js';
import { benutzer } from '../data/repo.js';
import { FENSTER } from '../data/homeFenster.js';
import { ZEILE_PX, ABSTAND_PX } from '../lib/homeLayout.js';
import HomeFenster from '../components/home/HomeFenster.vue';
import FensterKennzahlen from '../components/home/FensterKennzahlen.vue';
import FensterAnfragen from '../components/home/FensterAnfragen.vue';
import FensterCheckliste from '../components/home/FensterCheckliste.vue';
import FensterLiefertermine from '../components/home/FensterLiefertermine.vue';
import FensterFertigung from '../components/home/FensterFertigung.vue';
import FensterLieferanten from '../components/home/FensterLieferanten.vue';
import FensterRechnungen from '../components/home/FensterRechnungen.vue';
import FensterSchnellzugriff from '../components/home/FensterSchnellzugriff.vue';
import FensterNotiz from '../components/home/FensterNotiz.vue';
import FensterDiagramm from '../components/home/FensterDiagramm.vue';

const INHALT = {
  kennzahlen: FensterKennzahlen, anfragen: FensterAnfragen, checkliste: FensterCheckliste, liefertermine: FensterLiefertermine,
  fertigung: FensterFertigung, lieferanten: FensterLieferanten, rechnungen: FensterRechnungen, schnellzugriff: FensterSchnellzugriff, notiz: FensterNotiz,
  diagramm: FensterDiagramm,
};
const home = useHome();
const mail = useMail();
const anpassen = ref(false);
const katalog = ref(false);

const name = (benutzer()?.name || '').split(' ')[0];
const gruss = computed(() => { const h = new Date().getHours(); return h < 11 ? 'Guten Morgen' : h < 18 ? 'Hallo' : 'Guten Abend'; });
const heute = new Date().toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });

// Breite des Rasters für das Einrasten beim Ändern der Größe
const raster = ref(null);
const rasterBreite = ref(1200);
let beobachter = null;
let takt = null;
onMounted(() => {
  if (!home.geladen) home.laden(); else home.aktualisieren();
  beobachter = new ResizeObserver(([e]) => { rasterBreite.value = e.contentRect.width; });
  if (raster.value) beobachter.observe(raster.value);
  takt = setInterval(() => { if (!anpassen.value) home.aktualisieren(); }, 120000);
});
onBeforeUnmount(() => { beobachter?.disconnect(); clearInterval(takt); });

// Daten je Fenster; Kennzahlen bekommen den Stand der Anfragen aus der Navigation (immer aktuell)
const datenFuer = (f) => {
  if (f.typ === 'kennzahlen') return { ...home.daten.kennzahlen, anfragenNeu: mail.stand.neu ?? home.daten.kennzahlen?.anfragenNeu, anfragenInArbeit: mail.stand.inArbeit ?? home.daten.kennzahlen?.anfragenInArbeit };
  return home.daten[f.typ];
};

// Ziehen und Ablegen: beim Überfahren eines anderen Fensters rückt das gezogene an dessen Stelle
const gezogen = ref(null);
function ueber(f) { if (gezogen.value && gezogen.value !== f.id) home.ziehen(gezogen.value, f.id); }

const verfuegbar = computed(() => Object.entries(FENSTER).filter(([, x]) => home.preise || !x.preise));
const anzahlTyp = (t) => home.layout.filter((f) => f.typ === t).length;
function hinzu(t) { home.hinzufuegen(t); katalog.value = false; }
const stil = (f) => ({ '--b': f.b, '--h': f.h, '--zeile': `${ZEILE_PX}px` });
const zeit = computed(() => (home.stand ? home.stand.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' }) : ''));
</script>

<template>
  <div class="mx-auto max-w-[1600px]">
    <!-- Kopf -->
    <div class="mb-5 flex flex-wrap items-end gap-3">
      <div class="min-w-0 flex-1">
        <h1 class="text-xl font-semibold">{{ gruss }}<template v-if="name">, {{ name }}</template></h1>
        <p class="text-sm text-mute">{{ heute }}<template v-if="zeit"> · Stand {{ zeit }}</template></p>
      </div>
      <button v-if="!anpassen" class="btn" :disabled="home.laedt" title="Daten neu laden" @click="home.aktualisieren()"><RefreshCw :size="15" :class="home.laedt ? 'animate-spin' : ''" /></button>
      <template v-if="anpassen">
        <button v-if="home.eigenes" class="btn" title="Eigene Anordnung verwerfen und den Vorschlag für deine Rolle nehmen" @click="home.zuruecksetzen()"><RotateCcw :size="15" /> Vorschlag</button>
        <button class="btn" @click="katalog = true"><Plus :size="15" /> Fenster hinzufügen</button>
        <button class="btn btn-primary" @click="anpassen = false; katalog = false"><Check :size="15" /> Fertig</button>
      </template>
      <button v-else class="btn" @click="anpassen = true"><LayoutGrid :size="15" /> Anpassen</button>
    </div>
    <p v-if="anpassen" class="mb-4 rounded-xl border border-dashed border-line bg-surface2 px-4 py-2.5 text-xs text-mute">
      Fenster am Kopf ziehen zum Verschieben. Größe: an der Ecke unten rechts, an der rechten Kante (nur Breite) oder an der unteren Kante (nur Höhe) ziehen. Über das Zahnrad wählst du, was ein Fenster zeigt – bei Diagrammen öffnet es den Baukasten. Alles wird automatisch für dich gespeichert.
    </p>

    <div v-if="!home.geladen" class="card p-6 text-sm text-mute">Wird geladen …</div>
    <div v-else-if="!home.layout.length" class="card grid place-items-center px-6 py-16 text-center">
      <LayoutGrid :size="34" :stroke-width="1.4" class="text-mute" />
      <p class="mt-3 text-sm font-medium">Noch keine Fenster</p>
      <p class="mt-1 text-xs text-mute">Stell dir deine Startseite zusammen: Kennzahlen, Anfragen, Checklisten, Liefertermine …</p>
      <button class="btn btn-primary mt-4" @click="anpassen = true; katalog = true"><Plus :size="15" /> Fenster hinzufügen</button>
    </div>

    <!-- Raster: 24 Spalten, Zeilen fester Höhe; auf schmalen Bildschirmen alles untereinander -->
    <div ref="raster" class="home-raster grid grid-cols-24 [grid-auto-flow:row_dense]" :style="{ gap: `${ABSTAND_PX}px`, gridAutoRows: `${ZEILE_PX}px` }">
      <div
        v-for="f in home.layout"
        :key="f.id"
        class="home-zelle flex min-h-0 transition-opacity"
        :class="gezogen === f.id ? 'opacity-40' : ''"
        :style="stil(f)"
        @dragover.prevent="ueber(f)"
        @drop.prevent="gezogen = null"
      >
        <HomeFenster class="flex-1" :fenster="f" :anpassen="anpassen" :raster-breite="rasterBreite" @ziehen-start="(id) => (gezogen = id)" @ziehen-ende="gezogen = null">
          <template #default="{ einstellungen, schliessen }">
            <component :is="INHALT[f.typ]" :fenster="f" :daten="datenFuer(f)" :einstellungen="einstellungen" v-bind="f.typ === 'diagramm' ? { schliessen } : {}" />
          </template>
        </HomeFenster>
      </div>
    </div>

    <!-- Katalog der Fenster -->
    <Transition name="pop">
      <div v-if="katalog" class="fixed inset-0 z-40 grid place-items-center bg-black/30 p-4" @click.self="katalog = false">
        <div class="card max-h-[85vh] w-full max-w-3xl overflow-auto p-5 shadow-2xl" role="dialog" aria-label="Fenster hinzufügen">
          <div class="mb-4 flex items-center">
            <h2 class="flex-1 text-base font-semibold">Fenster hinzufügen</h2>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen" @click="katalog = false"><X :size="16" /></button>
          </div>
          <div class="grid gap-3 sm:grid-cols-2">
            <button v-for="[t, x] in verfuegbar" :key="t" type="button" class="flex items-start gap-3 rounded-xl border border-line p-3.5 text-left transition hover:border-accent/50 hover:bg-accent-soft/40" @click="hinzu(t)">
              <span class="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-surface2 text-mute"><component :is="x.icon" :size="18" /></span>
              <span class="min-w-0 flex-1">
                <span class="flex items-center gap-2 text-sm font-medium">{{ x.titel }}<span v-if="anzahlTyp(t)" class="rounded-full bg-surface2 px-1.5 text-[10px] text-mute tnum">{{ anzahlTyp(t) }}× da</span></span>
                <span class="mt-0.5 block text-xs text-mute">{{ x.text }}</span>
              </span>
              <Plus :size="16" class="mt-1 shrink-0 text-accent" />
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
/* Breite/Höhe aus dem Raster; schmale Bildschirme: volle Breite, Höhe bleibt */
.home-zelle { grid-column: span 24 / span 24; grid-row: span var(--h) / span var(--h); }
@media (min-width: 900px) {
  .home-zelle { grid-column: span var(--b) / span var(--b); }
}
</style>
