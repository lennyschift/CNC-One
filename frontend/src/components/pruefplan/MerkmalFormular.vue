<script setup>
// Ein Prüfmerkmal bearbeiten: Art, Bezeichnung, Nennmaß (Zahl streng), Toleranz (allgemein nach ISO 2768-1, ±, oben/unten,
// Passung nach ISO 286, keine), Prüfung (messen oder Lehre), Prüfmittelart, Ausschnitt. Zeigt die Grenzen und warum
// ein Merkmal nicht bewertet werden kann. Ändert das übergebene Objekt direkt und meldet 'aendern'.
import { computed, watch } from 'vue';
import { AlertTriangle } from '@lucide/vue';
import ZahlEingabe from './ZahlEingabe.vue';
import Toggle from '../Toggle.vue';
import { ARTEN, toleranzText, grenzenText, fehltText, passungMm, de } from '../../lib/pruefplan/toleranz';
import { nennTextVon } from '../../lib/pruefplan/merkmal';

const props = defineProps({
  m: { type: Object, required: true },
  klasse: { type: String, default: 'm' },
  arten: { type: Array, default: () => [] }, // Prüfmittelarten [{ id }]
  kompakt: { type: Boolean, default: false },
  nurLesen: { type: Boolean, default: false },
});
const emit = defineEmits(['aendern']);
const PASSUNGEN = ['H6', 'H7', 'H8', 'H9', 'H11', 'F7', 'F8', 'G6', 'G7', 'JS7', 'K7', 'M7', 'N7', 'P7', 'h5', 'h6', 'h7', 'h8', 'h9', 'h11', 'f7', 'g6', 'js6', 'k6', 'm6', 'n6', 'p6', 'r6', 's6', 'e8', 'd9'];
const TOLERANZEN = [
  ['allgemein', 'Allgemeintoleranz (ISO 2768-1)'], ['symmetrisch', '± symmetrisch'], ['asymmetrisch', 'oben / unten'],
  ['passung', 'Passung (ISO 286)'], ['keine', 'keine (Hilfsmaß, wird nicht bewertet)'],
];

// Nennmaß-Text folgt den Angaben, solange er nicht von Hand geändert wurde
let auto = nennTextVon(props.m);
watch(() => [props.m.art, props.m.nenn, props.m.passung, props.m.gewinde], () => {
  const neu = nennTextVon(props.m);
  if (!props.m.nennText || props.m.nennText === auto) props.m.nennText = neu;
  auto = neu;
});
watch(() => props.m.art, (a) => {
  if (a === 'Gewinde' && props.m.toleranz === 'allgemein') { props.m.pruefung = 'lehre'; props.m.toleranz = 'keine'; }
  if (a === 'Winkel') props.m.einheit = '°';
  else if (props.m.einheit === '°') props.m.einheit = 'mm';
});
watch(() => props.m, () => emit('aendern'), { deep: true });

const tol = computed(() => toleranzText(props.m, props.klasse));
const grenzen = computed(() => grenzenText(props.m, props.klasse));
const fehlt = computed(() => fehltText(props.m, props.klasse));
const passungWerte = computed(() => {
  const p = props.m.toleranz === 'passung' ? passungMm(props.m.nenn, props.m.passung) : null;
  return p ? `oben ${p[0] > 0 ? '+' : ''}${de(p[0])}, unten ${p[1] > 0 ? '+' : ''}${de(p[1])}` : '';
});
</script>

<template>
  <fieldset :disabled="nurLesen" class="grid gap-2.5" :class="kompakt ? 'grid-cols-2' : 'grid-cols-2 sm:grid-cols-4'">
    <!-- Ausschnitt und gelesener Text oben, damit man sie beim Prüfen ohne Scrollen sieht -->
    <div v-if="m.ausschnitt || m.ausschnittDaten" class="flex items-center gap-3" :class="kompakt ? 'col-span-2' : 'col-span-2 sm:col-span-4'">
      <img :src="m.ausschnittDaten || m.ausschnitt" alt="Ausschnitt aus der Zeichnung" class="h-20 max-w-[260px] rounded border border-line bg-white object-contain" />
      <Toggle v-model="m.imBericht" klein label="Ausschnitt im Prüfbericht zeigen (z. B. Form- und Lagetoleranz)" />
    </div>
    <p v-if="m.gelesen" class="text-xs text-mute [overflow-wrap:anywhere]" :class="kompakt ? 'col-span-2' : 'col-span-2 sm:col-span-4'">Aus der Zeichnung gelesen: „{{ m.gelesen }}“</p>
    <label class="block"><span class="label mb-1 block">Art</span>
      <select v-model="m.art" class="field"><option v-for="a in ARTEN" :key="a">{{ a }}</option></select>
    </label>
    <label class="block" :class="kompakt ? '' : 'sm:col-span-3'"><span class="label mb-1 block">Merkmal / Bezeichnung</span>
      <input v-model="m.bezeichnung" class="field" maxlength="140" placeholder="z. B. Bohrung Lagersitz" />
    </label>

    <label class="block"><span class="label mb-1 block">Nennmaß (Zahl{{ m.art === 'Winkel' ? ', Grad' : ', mm' }})</span>
      <ZahlEingabe v-model="m.nenn" placeholder="z. B. 20" />
    </label>
    <label class="block"><span class="label mb-1 block">wie auf der Zeichnung</span>
      <input v-model="m.nennText" class="field" maxlength="140" placeholder="z. B. Ø20 H7" />
    </label>
    <label class="block"><span class="label mb-1 block">Prüfung</span>
      <select v-model="m.pruefung" class="field"><option value="messen">Messen (Ist-Maß)</option><option value="lehre">Lehre (gut / Ausschuss)</option></select>
    </label>
    <label v-if="m.art === 'Gewinde'" class="block"><span class="label mb-1 block">Gewinde</span>
      <input v-model="m.gewinde" class="field" maxlength="40" placeholder="z. B. M8x1 6H" />
    </label>
    <label v-else class="block"><span class="label mb-1 block">Einheit</span>
      <input v-model="m.einheit" class="field" maxlength="10" />
    </label>

    <template v-if="m.pruefung !== 'lehre'">
      <label class="block" :class="kompakt ? 'col-span-2' : 'sm:col-span-2'"><span class="label mb-1 block">Toleranz</span>
        <select v-model="m.toleranz" class="field"><option v-for="[id, t] in TOLERANZEN" :key="id" :value="id">{{ t }}</option></select>
      </label>
      <label v-if="m.toleranz === 'symmetrisch'" class="block"><span class="label mb-1 block">± Abmaß</span><ZahlEingabe v-model="m.oben" placeholder="z. B. 0,1" /></label>
      <template v-if="m.toleranz === 'asymmetrisch'">
        <label class="block"><span class="label mb-1 block">oberes Abmaß</span><ZahlEingabe v-model="m.oben" placeholder="+0,05" /></label>
        <label class="block"><span class="label mb-1 block">unteres Abmaß</span><ZahlEingabe v-model="m.unten" placeholder="-0,02" /></label>
      </template>
      <label v-if="m.toleranz === 'passung'" class="block"><span class="label mb-1 block">Passung</span>
        <input v-model.trim="m.passung" class="field" maxlength="6" list="pp-passungen" placeholder="H7, g6 …" />
        <datalist id="pp-passungen"><option v-for="p in PASSUNGEN" :key="p" :value="p" /></datalist>
      </label>
      <label v-if="m.toleranz === 'allgemein' && m.art === 'Winkel'" class="block"><span class="label mb-1 block">kürzerer Schenkel (mm)</span><ZahlEingabe v-model="m.schenkel" placeholder="z. B. 30" /></label>
    </template>

    <div class="rounded-xl bg-surface2 px-3 py-2 text-xs" :class="kompakt ? 'col-span-2' : 'col-span-2 sm:col-span-4'">
      <div class="flex flex-wrap gap-x-4 gap-y-1">
        <span><span class="text-mute">Toleranz:</span> <strong>{{ tol }}</strong></span>
        <span v-if="passungWerte" class="text-mute">{{ passungWerte }}</span>
        <span v-if="grenzen"><span class="text-mute">Grenzen:</span> <strong class="tabular-nums">{{ grenzen }}</strong> {{ m.einheit }}</span>
      </div>
      <p v-if="fehlt" class="mt-1 flex items-center gap-1.5 text-warn"><AlertTriangle :size="13" class="shrink-0" /> {{ fehlt }}</p>
    </div>

    <label class="block" :class="kompakt ? 'col-span-2' : 'sm:col-span-2'"><span class="label mb-1 block">Prüfmittelart (Vorschlag beim Messen)</span>
      <select v-model="m.pruefmittelart" class="field"><option value="">– egal –</option><option v-for="a in arten" :key="a.id" :value="a.id">{{ a.id }}</option></select>
    </label>
    <label class="block" :class="kompakt ? 'col-span-2' : 'sm:col-span-2'"><span class="label mb-1 block">Hinweis für den Prüfer</span>
      <input v-model="m.hinweis" class="field" maxlength="500" placeholder="z. B. nach dem Härten messen" />
    </label>
  </fieldset>
</template>
