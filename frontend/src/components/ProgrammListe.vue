<script setup>
// CNC-Programme eines Arbeitsgangs: anhängen (Klick oder Hineinziehen), herunterladen, neue Version, entfernen, Verlauf.
// In der Fertigung dazu der Vergleich mit dem Bauteil. `programme` kommt aus lib/programmeLaden.js.
import { ref, computed, onMounted } from 'vue';
import { useEventListener } from '@vueuse/core';
import { FileCode, Upload, Download, RefreshCw, Trash2, History, Loader, AlertTriangle, Check, Save, DownloadCloud, ImagePlus } from '@lucide/vue';
import ProgrammVerlauf from './ProgrammVerlauf.vue';
import ProgrammWerkzeuge from './ProgrammWerkzeuge.vue';
import Ruestblaetter from './Ruestblaetter.vue';
import { repo } from '../data/repo.js';
import { bauteilText, downloadUrl, eingefuegtName, endungenFilter, groesseText, istRuestblatt, RUESTBLATT_ENDUNGEN, revText, steuerungWarnungen, wegfallText, zeitText } from '../lib/programme.js';

const props = defineProps({
  ag: { type: Object, required: true },
  programme: { type: Object, required: true },
  darf: { type: Boolean, default: true },
});

const stand = computed(() => props.programme.ag(props.ag.id));
const alle = computed(() => stand.value?.programme ?? []);
const liste = computed(() => alle.value.filter((p) => !istRuestblatt(p)));
const blaetter = computed(() => alle.value.filter(istRuestblatt));
const laeuft = computed(() => props.programme.beschaeftigt === props.ag.id);
const gesperrt = computed(() => !!props.programme.beschaeftigt);
const inFertigung = computed(() => !!props.programme.stand?.fb);
const verlaufOffen = ref(false);
// Passt das Programm zur Steuerung der gewählten Maschine? Gilt sofort, auch wenn die Maschine noch nicht gespeichert ist.
const maschinen = ref([]);
onMounted(async () => { maschinen.value = await repo.maschinen.liste(); });
const warnungen = computed(() => steuerungWarnungen(liste.value, props.ag.maschine, maschinen.value));

const eingabe = ref(null);
const ersetzt = ref('');
function waehlen(p = null, blatt = false) {
  eingabe.value.accept = endungenFilter(blatt ? RUESTBLATT_ENDUNGEN : props.programme.stand.endungen);
  ersetzt.value = p?.id ?? '';
  eingabe.value.value = '';
  eingabe.value.multiple = !p;
  eingabe.value.click();
}
const gewaehlt = (e) => props.programme.hochladen(props.ag.id, e.target.files, { ersetzt: ersetzt.value });

// Hineinziehen: gehört nur zu diesem Arbeitsgang, nicht zusätzlich in die Workbench (DropOverlay)
const ueber = ref(false);
const hatDateien = (e) => Array.from(e.dataTransfer?.types ?? []).includes('Files');
function ziehen(e) {
  if (!hatDateien(e)) return;
  e.preventDefault();
  ueber.value = props.darf && !gesperrt.value;
}
function ablegen(e) {
  if (!hatDateien(e)) return;
  e.preventDefault();
  e.stopPropagation();
  ueber.value = false;
  if (props.darf && !gesperrt.value) props.programme.hochladen(props.ag.id, e.dataTransfer.files);
}
function verlassen(e) { if (!e.currentTarget.contains(e.relatedTarget)) ueber.value = false; }

// Bildschirmfoto mit Strg+V einfügen, solange die Maus auf diesem Arbeitsgang steht (nicht beim Tippen in ein Feld)
const maus = ref(false);
useEventListener(window, 'paste', (e) => {
  if (!maus.value || !props.darf || gesperrt.value || !stand.value || e.target.closest?.('input, textarea, [contenteditable="true"]')) return;
  const bild = Array.from(e.clipboardData?.files ?? []).find((f) => /^image\/(png|jpeg|webp)$/.test(f.type));
  if (!bild) return;
  e.preventDefault();
  const name = eingefuegtName(blaetter.value.map((b) => b.name), bild.type === 'image/jpeg' ? 'jpg' : bild.type.slice(6));
  props.programme.hochladen(props.ag.id, [new File([bild], name, { type: bild.type })]);
});

function ansBauteil() {
  const weg = wegfallText(stand.value);
  if (!weg || window.confirm(`Programme dieses Arbeitsgangs am Bauteil speichern?\n\n${weg}`)) props.programme.ansBauteil(props.ag.id);
}
function vomBauteil() {
  const weg = alle.value.filter((p) => p.amBauteil !== 'gleich').map((p) => `„${p.name}“ Version ${p.version}`);
  if (!weg.length || window.confirm(`Programme vom Bauteil holen?\n\nHier werden ersetzt: ${weg.join(', ')} (bleibt im Verlauf).`)) props.programme.vomBauteil(props.ag.id);
}
const gibtEsAmBauteil = computed(() => !!stand.value?.nurAmBauteil?.length || alle.value.some((p) => p.amBauteil === 'anders'));
</script>

<template>
  <div v-if="programme.stand" class="rounded-xl border bg-surface p-3 transition" :class="ueber ? 'border-accent bg-accent-soft' : 'border-line'" @mouseenter="maus = true" @mouseleave="maus = false" @dragover="ziehen" @dragleave="verlassen" @drop="ablegen">
    <input ref="eingabe" type="file" class="hidden" @change="gewaehlt" />
    <div class="flex flex-wrap items-center gap-2">
      <span class="inline-flex items-center gap-1.5 text-xs font-semibold"><FileCode :size="14" class="text-accent" /> CNC-Programme und Rüstblatt</span>
      <span v-if="!stand" class="text-xs text-mute">Neuer Arbeitsgang: erst speichern, dann lassen sich Programme und Rüstblätter anhängen.</span>
      <span v-else-if="!alle.length" class="text-xs text-mute">{{ darf ? 'noch nichts, Dateien hierher ziehen' : 'keins' }}</span>
      <Loader v-if="laeuft" :size="14" class="animate-spin text-mute" />
      <span v-if="stand" class="ml-auto flex flex-wrap items-center gap-1.5">
        <button v-if="stand.verlauf" type="button" class="btn !py-1 !text-xs" title="Alle Versionen: wer, wann, wo im Einsatz" @click="verlaufOffen = true"><History :size="13" /> Verlauf</button>
        <button v-if="darf" type="button" class="btn !py-1 !text-xs" :disabled="gesperrt" :title="`Erlaubt: ${endungenFilter(programme.stand.endungen)} bis ${programme.stand.maxMb} MB. Gleicher Dateiname = neue Version.`" @click="waehlen()"><Upload :size="13" /> Programm anhängen</button>
        <button v-if="darf" type="button" class="btn !py-1 !text-xs" :disabled="gesperrt" title="Bild oder PDF der Aufspannung. Auch per Strg+V: Bildschirmfoto machen, Maus hierher, einfügen." @click="waehlen(null, true)"><ImagePlus :size="13" /> Rüstblatt einfügen</button>
      </span>
    </div>

    <Ruestblaetter v-if="blaetter.length" class="mt-2.5" :ag="ag" :blaetter="blaetter" :programme="programme" :darf="darf" @ersetzen="(p) => waehlen(p, true)" />

    <ul v-if="liste.length" class="mt-2 divide-y divide-line">
      <li v-for="p in liste" :key="p.id" class="flex flex-wrap items-start gap-x-3 gap-y-1.5 py-2">
        <div class="min-w-[200px] flex-1">
          <div class="flex flex-wrap items-center gap-1.5 text-sm">
            <a :href="downloadUrl(p.programm)" class="font-medium hover:text-accent hover:underline [overflow-wrap:anywhere]" title="Herunterladen">{{ p.name }}</a>
            <span class="rounded-md bg-surface2 px-1.5 py-0.5 text-[11px] font-medium tnum">Version {{ p.version }}</span>
            <select v-if="darf" class="rounded-md border border-transparent bg-transparent text-[11px] text-mute hover:border-line" :value="p.art" :disabled="gesperrt" aria-label="Haupt- oder Unterprogramm" @change="programme.artSetzen(p, $event.target.value)"><option>Hauptprogramm</option><option>Unterprogramm</option></select>
            <span v-else class="text-[11px] text-mute">{{ p.art }}</span>
            <span v-if="bauteilText(p)" class="rounded-md bg-surface2 px-1.5 py-0.5 text-[11px]" :class="bauteilText(p).warn ? 'text-warn' : 'text-mute'">{{ bauteilText(p).text }}</span>
          </div>
          <div class="mt-0.5 text-[11px] text-mute [overflow-wrap:anywhere]">{{ p.von }} · {{ zeitText(p.am) }} · {{ groesseText(p.groesse) }}<template v-if="p.bemerkung"> · {{ p.bemerkung }}</template></div>
          <div v-if="p.pruefen" class="mt-1.5 flex flex-wrap items-center gap-2 rounded-lg border border-warn/40 bg-warn/10 px-2.5 py-1.5 text-xs">
            <AlertTriangle :size="13" class="shrink-0 text-warn" />
            <span class="min-w-0 flex-1">Stammt aus {{ revText(p.ausRevision) }}, für {{ programme.stand.revision ? `Rev. ${programme.stand.revision}` : 'den jetzigen Stand' }} noch nicht geprüft.</span>
            <button v-if="darf" type="button" class="btn !py-0.5 !text-xs" :disabled="gesperrt" @click="programme.geprueft(p)"><Check :size="12" /> Passt, geprüft</button>
          </div>
          <div v-else-if="p.geprueftVon" class="mt-0.5 text-[11px] text-ok">aus {{ revText(p.ausRevision) }}, geprüft von {{ p.geprueftVon }} am {{ zeitText(p.geprueftAm) }}</div>
        </div>
        <span class="flex shrink-0">
          <a :href="downloadUrl(p.programm)" class="knopf" title="Herunterladen"><Download :size="14" /></a>
          <button v-if="darf" type="button" class="knopf" :disabled="gesperrt" title="Neue Version hochladen (der Dateiname darf anders sein)" @click="waehlen(p)"><RefreshCw :size="14" /></button>
          <button v-if="darf" type="button" class="knopf" :disabled="gesperrt" title="Entfernen (bleibt im Verlauf)" @click="programme.entfernen(p)"><Trash2 :size="14" /></button>
        </span>
      </li>
    </ul>

    <ProgrammWerkzeuge v-if="liste.length && stand.werkzeuge" :werkzeuge="stand.werkzeuge" :warnungen="warnungen" :mehrere-programme="liste.length > 1" />

    <!-- Fertigung: weicht vom Bauteil ab -->
    <div v-if="inFertigung && stand?.abweichend && darf" class="mt-2 flex flex-wrap items-center gap-2 border-t border-line pt-2 text-xs">
      <span class="min-w-[200px] flex-1 text-mute">
        <template v-if="!stand.hatPlanAg">Dieser Arbeitsgang steht so nicht im Arbeitsplan des Bauteils. Zum Übernehmen der Programme zuerst oben „Am Bauteil speichern“.</template>
        <template v-else>Weicht vom Bauteil ab.<template v-if="stand.nurAmBauteil?.length"> Nur am Bauteil: {{ stand.nurAmBauteil.map((p) => `${p.name} (Version ${p.version})`).join(', ') }}.</template></template>
      </span>
      <button v-if="gibtEsAmBauteil" type="button" class="btn !py-1 !text-xs" :disabled="gesperrt" title="Den Stand des Bauteils für diesen Arbeitsgang hierher holen" @click="vomBauteil"><DownloadCloud :size="13" /> Vom Bauteil holen</button>
      <button v-if="stand.hatPlanAg && alle.length" type="button" class="btn !py-1 !text-xs" :disabled="gesperrt" title="Programme und Rüstblätter gelten dann auch für künftige Aufträge" @click="ansBauteil"><Save :size="13" /> Am Bauteil speichern</button>
    </div>

    <ProgrammVerlauf v-if="verlaufOffen" :ag="ag" :programme="programme" :darf="darf" @schliessen="verlaufOffen = false" />
  </div>
</template>

<style scoped>
.knopf { display: grid; height: 1.75rem; width: 1.75rem; place-items: center; border-radius: 0.5rem; color: var(--mute); }
.knopf:hover { background: var(--surface2); color: var(--ink); }
.knopf:disabled { opacity: 0.4; }
</style>
