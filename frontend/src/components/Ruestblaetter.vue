<script setup>
// Rüstblätter eines Arbeitsgangs: das Bild ist sofort zu sehen, ein Klick zeigt es groß (blättern mit Pfeiltasten, ein
// weiterer Klick zoomt). Bilder aus Fusion bringen die Werkzeuge der Aufspannung mit Auskragung mit.
import { ref, computed, defineAsyncComponent } from 'vue';
import { useEventListener } from '@vueuse/core';
import { AlertTriangle, Check, ChevronLeft, ChevronRight, Download, RefreshCw, Trash2, X } from '@lucide/vue';
import { ansehenUrl, bauteilText, downloadUrl, istPdf, revText, zeitText } from '../lib/programme.js';

const PdfSeite = defineAsyncComponent(() => import('./PdfSeite.vue'));
const DrawingViewer = defineAsyncComponent(() => import('./DrawingViewer.vue'));

const props = defineProps({
  ag: { type: Object, required: true },
  blaetter: { type: Array, required: true },
  programme: { type: Object, required: true },
  darf: { type: Boolean, default: true },
});
const emit = defineEmits(['ersetzen']);

const gross = ref(-1);
const blatt = computed(() => props.blaetter[gross.value] ?? null);
const nah = ref(false);
function zeigen(i) { gross.value = (i + props.blaetter.length) % props.blaetter.length; nah.value = false; }
useEventListener(window, 'keydown', (e) => {
  if (!blatt.value) return;
  if (e.key === 'Escape') gross.value = -1;
  else if (e.key === 'ArrowRight') zeigen(gross.value + 1);
  else if (e.key === 'ArrowLeft') zeigen(gross.value - 1);
  else return;
  e.preventDefault();
  e.stopImmediatePropagation();
}, { capture: true });
const gesperrt = computed(() => !!props.programme.beschaeftigt);
</script>

<template>
  <div class="flex flex-wrap gap-3">
    <figure v-for="(b, i) in blaetter" :key="b.id" class="w-full max-w-[340px] overflow-hidden rounded-xl border border-line bg-surface">
      <button type="button" class="block w-full cursor-zoom-in bg-white" :title="`${b.name} groß zeigen`" @click="zeigen(i)">
        <img v-if="!istPdf(b)" :src="ansehenUrl(b.programm)" :alt="`Rüstblatt ${b.name}`" loading="lazy" class="h-[220px] w-full object-contain" />
        <PdfSeite v-else :key="b.programm" :url="ansehenUrl(b.programm)" class="h-[220px]" />
      </button>
      <figcaption class="border-t border-line px-2.5 py-2 text-xs">
        <div class="flex items-start gap-1">
          <span class="min-w-0 flex-1"><span class="font-medium [overflow-wrap:anywhere]">{{ b.name.replace(/\.[^.]+$/, '') }}</span> <span class="text-mute tnum">Version {{ b.version }}</span>
            <span v-if="bauteilText(b)" class="ml-1 rounded-md bg-surface2 px-1.5 py-0.5 text-[11px]" :class="bauteilText(b).warn ? 'text-warn' : 'text-mute'">{{ bauteilText(b).text }}</span>
            <span class="block text-[11px] text-mute">{{ b.von }} · {{ zeitText(b.am) }}</span></span>
          <template v-if="darf">
            <button type="button" class="knopf" :disabled="gesperrt" title="Durch ein neues Bild ersetzen" @click="emit('ersetzen', b)"><RefreshCw :size="13" /></button>
            <button type="button" class="knopf" :disabled="gesperrt" title="Entfernen (bleibt im Verlauf)" @click="programme.entfernen(b)"><Trash2 :size="13" /></button>
          </template>
        </div>
        <div v-if="b.pruefen" class="mt-1.5 flex flex-wrap items-center gap-2 rounded-lg border border-warn/40 bg-warn/10 px-2 py-1">
          <AlertTriangle :size="13" class="shrink-0 text-warn" /><span class="min-w-0 flex-1">Aus {{ revText(b.ausRevision) }}, noch nicht geprüft.</span>
          <button v-if="darf" type="button" class="btn !py-0.5 !text-xs" :disabled="gesperrt" @click="programme.geprueft(b)"><Check :size="12" /> Passt</button>
        </div>
      </figcaption>
    </figure>

    <Teleport to="body">
      <div v-if="blatt" class="fixed inset-0 z-[70] flex flex-col bg-black/80" role="dialog" aria-label="Rüstblatt" @mousedown.self="gross = -1">
        <header class="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm text-white">
          <span class="min-w-0 flex-1 [overflow-wrap:anywhere]"><strong>{{ ag.name }}</strong> · {{ blatt.name }} · Version {{ blatt.version }}<span v-if="blatt.pruefen" class="ml-2 rounded-md bg-amber-500 px-2 py-0.5 text-xs font-medium text-black">aus {{ revText(blatt.ausRevision) }}, noch nicht geprüft</span></span>
          <template v-if="blaetter.length > 1">
            <button type="button" class="hell" title="Voriges" @click="zeigen(gross - 1)"><ChevronLeft :size="18" /></button>
            <span class="tnum">{{ gross + 1 }} / {{ blaetter.length }}</span>
            <button type="button" class="hell" title="Nächstes" @click="zeigen(gross + 1)"><ChevronRight :size="18" /></button>
          </template>
          <a :href="downloadUrl(blatt.programm)" class="hell" title="Herunterladen"><Download :size="17" /></a>
          <button type="button" class="hell" aria-label="Schließen" @click="gross = -1"><X :size="19" /></button>
        </header>
        <div class="flex min-h-0 flex-1 flex-col gap-3 px-4 pb-4 lg:flex-row">
          <div class="min-h-0 min-w-0 flex-1 overflow-auto rounded-xl bg-white" @mousedown.self="gross = -1">
            <DrawingViewer v-if="istPdf(blatt)" :key="blatt.programm" :url="ansehenUrl(blatt.programm)" :name="blatt.name" class="h-full" />
            <img v-else :src="ansehenUrl(blatt.programm)" :alt="blatt.name" :class="nah ? 'max-w-none cursor-zoom-out' : 'h-full w-full cursor-zoom-in object-contain'" @click="nah = !nah" />
          </div>
          <aside v-if="blatt.angaben?.werkzeuge?.length" class="max-h-[40vh] shrink-0 overflow-auto rounded-xl bg-surface p-3 text-sm lg:max-h-none lg:w-[380px]">
            <h3 class="mb-2 font-semibold">Werkzeuge {{ blatt.angaben.setup }}</h3>
            <table class="w-full text-xs">
              <thead class="text-left text-mute"><tr><th class="py-1 pr-2 font-medium">T</th><th class="pr-2 font-medium">Werkzeug</th><th class="pr-2 text-right font-medium">⌀</th><th class="text-right font-medium" title="Auskragung aus dem Halter, wie in Fusion eingetragen">Auskragung</th></tr></thead>
              <tbody><tr v-for="(w, n) in blatt.angaben.werkzeuge" :key="n" class="border-t border-line align-top"><td class="py-1.5 pr-2 font-semibold tnum">{{ w.nr }}</td><td class="py-1.5 pr-2 [overflow-wrap:anywhere]">{{ w.text }}</td><td class="whitespace-nowrap py-1.5 pr-2 text-right tnum">{{ w.durchmesser || '–' }}</td><td class="whitespace-nowrap py-1.5 text-right font-medium tnum">{{ w.auskragung || '–' }}</td></tr></tbody>
            </table>
            <p class="mt-2 text-[11px] text-mute">Stand beim Senden aus Fusion.</p>
          </aside>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.knopf { display: grid; height: 1.6rem; width: 1.6rem; flex-shrink: 0; place-items: center; border-radius: 0.5rem; color: var(--mute); }
.knopf:hover { background: var(--surface2); color: var(--ink); }
.knopf:disabled { opacity: 0.4; }
.hell { display: grid; height: 2.1rem; width: 2.1rem; place-items: center; border-radius: 0.6rem; background: rgb(255 255 255 / 0.12); }
.hell:hover { background: rgb(255 255 255 / 0.25); }
</style>
