<script setup>
// Rahmen eines Fensters auf der Startseite: Kopf mit Titel, im Anpassen-Modus Griff zum Verschieben, Knöpfe und
// unten rechts ein Griff zum Ändern der Größe (rastet auf Spalten und Zeilen ein).
import { ref, computed } from 'vue';
import { GripVertical, X, Settings2, ArrowLeft, ArrowRight } from '@lucide/vue';
import { FENSTER } from '../../data/homeFenster.js';
import { groesseAusZug } from '../../lib/homeLayout.js';
import { useHome } from '../../stores/home.js';

const props = defineProps({
  fenster: { type: Object, required: true },
  anpassen: Boolean,
  rasterBreite: { type: Number, default: 1200 },
});
const emit = defineEmits(['ziehen-start', 'ziehen-ende']);
const home = useHome();
const def = computed(() => FENSTER[props.fenster.typ] ?? {});
const einstellungen = ref(false);
const hatEinstellungen = computed(() => ['kennzahlen', 'liefertermine', 'schnellzugriff', 'diagramm'].includes(props.fenster.typ));

// Größe ändern: Zeiger festhalten, Größe live einrasten, beim Loslassen speichern (der Store wartet kurz)
const zug = ref(null);
// achse: 'bh' = Ecke, 'b' = rechte Kante (nur Breite), 'h' = untere Kante (nur Höhe)
function griffStart(e, achse = 'bh') {
  e.preventDefault();
  zug.value = { x: e.clientX, y: e.clientY, b: props.fenster.b, h: props.fenster.h, achse };
  e.target.setPointerCapture(e.pointerId);
}
function griffBewegen(e) {
  if (!zug.value) return;
  const { achse } = zug.value;
  const g = groesseAusZug(props.fenster, zug.value, achse.includes('b') ? e.clientX - zug.value.x : 0, achse.includes('h') ? e.clientY - zug.value.y : 0, props.rasterBreite);
  if (g.b !== props.fenster.b || g.h !== props.fenster.h) home.groesse(props.fenster.id, { b: g.b, h: g.h });
}
function griffEnde() { zug.value = null; }
// mit der Tastatur: Pfeile am Griff
function griffTaste(e) {
  const d = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] }[e.key];
  if (!d) return;
  e.preventDefault();
  home.groesse(props.fenster.id, { b: props.fenster.b + d[0], h: props.fenster.h + d[1] });
}
</script>

<template>
  <section
    class="card relative flex min-h-0 flex-col overflow-hidden transition-shadow"
    :class="[anpassen ? 'ring-1 ring-dashed ring-line' : '', zug ? 'shadow-xl ring-2 ring-accent/40' : '']"
  >
    <header
      class="flex shrink-0 items-center gap-2 px-4 pb-2 pt-3"
      :draggable="anpassen"
      :class="anpassen ? 'cursor-grab active:cursor-grabbing' : ''"
      @dragstart="(e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', fenster.id); emit('ziehen-start', fenster.id); }"
      @dragend="emit('ziehen-ende')"
    >
      <GripVertical v-if="anpassen" :size="15" class="shrink-0 text-mute" />
      <component :is="def.icon" :size="15" class="shrink-0 text-mute" />
      <h3 class="min-w-0 flex-1 text-sm font-semibold">{{ fenster.opt?.titel || def.titel }}</h3>
      <slot name="kopf" />
      <template v-if="anpassen">
        <span class="shrink-0 text-[11px] text-mute tnum" title="Breite × Höhe im Raster">{{ fenster.b }} × {{ fenster.h }}</span>
        <button class="grid h-6 w-6 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" title="Nach vorn" @click="home.versetzenUm(fenster.id, -1)"><ArrowLeft :size="13" /></button>
        <button class="grid h-6 w-6 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" title="Nach hinten" @click="home.versetzenUm(fenster.id, 1)"><ArrowRight :size="13" /></button>
        <button v-if="hatEinstellungen" class="grid h-6 w-6 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" :class="einstellungen ? '!bg-accent-soft !text-accent' : ''" title="Einstellungen" @click="einstellungen = !einstellungen"><Settings2 :size="13" /></button>
        <button class="grid h-6 w-6 place-items-center rounded-md text-mute hover:bg-accent-soft hover:text-accent" title="Fenster entfernen" @click="home.entfernen(fenster.id)"><X :size="14" /></button>
      </template>
    </header>
    <div class="min-h-0 flex-1 overflow-auto px-4 pb-4">
      <slot :einstellungen="einstellungen && anpassen" :schliessen="() => (einstellungen = false)" />
    </div>
    <!-- Kanten zum Ändern nur der Breite bzw. nur der Höhe -->
    <template v-if="anpassen">
      <div class="absolute inset-y-8 right-0 z-10 w-2 cursor-ew-resize touch-none hover:bg-accent/20" title="Breite ändern" @pointerdown="(e) => griffStart(e, 'b')" @pointermove="griffBewegen" @pointerup="griffEnde" @pointercancel="griffEnde" />
      <div class="absolute inset-x-8 bottom-0 z-10 h-2 cursor-ns-resize touch-none hover:bg-accent/20" title="Höhe ändern" @pointerdown="(e) => griffStart(e, 'h')" @pointermove="griffBewegen" @pointerup="griffEnde" @pointercancel="griffEnde" />
    </template>
    <!-- Griff zum Ändern der Größe -->
    <button
      v-if="anpassen"
      type="button"
      class="absolute bottom-0 right-0 z-10 h-6 w-6 cursor-nwse-resize touch-none text-mute hover:text-accent focus-visible:text-accent"
      title="Größe ändern (ziehen oder Pfeiltasten)"
      aria-label="Größe ändern"
      @pointerdown="(e) => griffStart(e, 'bh')"
      @pointermove="griffBewegen"
      @pointerup="griffEnde"
      @pointercancel="griffEnde"
      @keydown="griffTaste"
    >
      <svg viewBox="0 0 16 16" class="absolute bottom-1 right-1 h-3.5 w-3.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M14 6 6 14M14 10l-4 4" /></svg>
    </button>
  </section>
</template>
