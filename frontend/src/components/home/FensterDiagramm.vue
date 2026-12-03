<script setup>
// Fenster „Diagramm“: zeigt ein selbst gebautes Diagramm. Neu: Vorlage wählen oder selbst bauen. Bearbeiten jederzeit über
// den Stift oben rechts (im Anpassen-Modus auch über das Zahnrad) — öffnet den Baukasten. Umschalter Diagramm/Tabelle (Werte immer auch als Zahlen lesbar).
import { ref, computed } from 'vue';
import { Table2, ChartColumn, Wrench, Pencil } from '@lucide/vue';
import { useHome } from '../../stores/home.js';
import { VORLAGEN, ausVorlage } from '../../data/diagrammVorlagen.js';
import DiagrammSvg from './DiagrammSvg.vue';
import DiagrammEditor from './DiagrammEditor.vue';

const props = defineProps({fenster: Object, einstellungen: Boolean, schliessen: Function, daten: null });
const home = useHome();
const defn = computed(() => props.fenster.opt?.defn ?? null);
const ergebnis = computed(() => home.diagramme[props.fenster.id]);
const tabelle = ref(false);
const selbst = ref(false);
const editorOffen = computed(() => selbst.value || props.einstellungen);
const vorlagen = computed(() => VORLAGEN.filter((v) => home.preise || !v.preise));

function uebernehmen(neu) {
  home.opt(props.fenster.id, { defn: neu, titel: neu.titel });
  home.diagrammLaden(props.fenster.id);
  zu();
}
function zu() { selbst.value = false; props.schliessen?.(); }
const vorlageNehmen = (v) => uebernehmen(ausVorlage(v));
</script>

<template>
  <div class="flex h-full min-h-0 flex-col">
    <!-- noch leer: Vorlage oder selbst bauen -->
    <div v-if="!defn" class="flex h-full flex-col gap-2">
      <p class="text-xs text-mute">Vorlage wählen oder ein eigenes Diagramm bauen:</p>
      <div class="flex flex-wrap gap-1.5">
        <button v-for="v in vorlagen" :key="v.id" type="button" class="rounded-full border border-line px-2.5 py-1 text-xs text-mute transition hover:border-accent/50 hover:text-ink" @click="vorlageNehmen(v)">{{ v.defn.titel }}</button>
      </div>
      <button type="button" class="btn btn-primary mt-1 self-start" @click="selbst = true"><Wrench :size="14" /> Selbst bauen</button>
    </div>
    <template v-else>
      <div class="-mt-1 mb-1 flex justify-end gap-0.5">
        <button type="button" class="mr-auto inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] text-mute hover:bg-surface2 hover:text-ink" title="Diagramm bearbeiten: Daten, Einteilung, Filter, Darstellung" @click="selbst = true"><Pencil :size="12" /> Bearbeiten</button>
        <button type="button" class="grid h-6 w-6 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" :class="!tabelle ? '!text-accent' : ''" title="Als Diagramm" @click="tabelle = false"><ChartColumn :size="13" /></button>
        <button type="button" class="grid h-6 w-6 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" :class="tabelle ? '!text-accent' : ''" title="Als Tabelle" @click="tabelle = true"><Table2 :size="13" /></button>
      </div>
      <div v-if="!ergebnis" class="grid flex-1 place-items-center text-sm text-mute">Wird berechnet …</div>
      <div v-else-if="ergebnis.fehler" class="rounded-xl bg-accent-soft p-3 text-sm text-accent">{{ ergebnis.fehler }}</div>
      <div v-else class="min-h-0 flex-1"><DiagrammSvg :daten="ergebnis" :darstellung="tabelle ? 'tabelle' : defn.darstellung" :gestapelt="defn.gestapelt" /></div>
    </template>
    <DiagrammEditor v-if="editorOffen" :defn="defn" @speichern="uebernehmen" @abbrechen="zu" />
  </div>
</template>
