<script setup>
// Liste mit Suche und Bearbeiten-Dialog für einfache Stammdaten (Lieferanten, Maschinen, Materialien).
// Welche Spalten und Felder es gibt, steht in der Beschreibung `felder`, die die Seite übergibt.
import { ref, computed, onMounted } from 'vue';
import { Plus, Search } from '@lucide/vue';
import StammNav from './StammNav.vue';
import StammDialog from './StammDialog.vue';
import MailFeld from './MailFeld.vue';
import NumField from './NumField.vue';
import Toggle from './Toggle.vue';
import FilterLeiste from './FilterLeiste.vue';
import ListenTabelle from './ListenTabelle.vue';
import { useStammdaten } from '../stores/stammdaten.js';
import { eur } from '../lib/format.js';

const props = defineProps({
  art: { type: String, required: true },
  einzahl: { type: String, required: true },
  icon: { type: Object, required: true },
  beschreibung: { type: String, default: '' },
  // [{ key, label, typ: 'text' | 'zahl' | 'euro' | 'kurz' | 'text-lang' | 'auswahl' | 'mehrfach', suffix, hinweis, zeile, optionen: [{ wert, label }], leer: (x) => Anzeige ohne Wert }]
  // 'mehrfach': Liste von Werten (z. B. Lieferanten einer Vorlage), zum Anklicken
  felder: { type: Array, required: true },
  // Spalten der Liste: Schlüssel der Felder
  spalten: { type: Array, required: true },
  nav: { type: Boolean, default: true }, // Reiter der Stammdaten oben (aus, wenn die Seite eigene Reiter hat)
  dialogBreite: { type: String, default: '640px' },
  // zusätzlicher Filter der Seite (x) => true/false, z. B. Pillen über der Liste (Slot „filter“)
  vorfilter: { type: Function, default: null },
  // Spaltenköpfe für Spalten ohne Feld (eigene Zellen über den Slot „zelle“)
  kopfnamen: { type: Object, default: () => ({}) },
});

const store = useStammdaten();
onMounted(() => store.laden(props.art));

const suche = ref('');
const inaktive = ref(false);
const liste = computed(() => store.listen[props.art] ?? []);
// Filter (anpassbar): Beschriftungen kommen aus der Feldbeschreibung der Seite
const zeilen = ref([]);
const beschriftungen = computed(() => ({ name: 'Name', aktiv: 'Aktiv', ...Object.fromEntries(props.felder.map((f) => [f.key, f.label])) }));
const vorgefiltert = computed(() => {
  const q = suche.value.trim().toLowerCase();
  return liste.value.filter((x) => (inaktive.value || x.aktiv) && (!props.vorfilter || props.vorfilter(x)) && (!q || Object.values(x).some((v) => typeof v === 'string' && v.toLowerCase().includes(q))));
});

const leer = () => ({ id: '', name: '', aktiv: true, ...Object.fromEntries(props.felder.map((f) => [f.key, f.typ === 'zahl' || f.typ === 'euro' ? 0 : f.typ === 'mehrfach' ? [] : ''])) });
function umschalten(liste, wert) { const i = liste.indexOf(wert); if (i >= 0) liste.splice(i, 1); else liste.push(wert); }
const bearbeitet = ref(null);
const speichert = ref(false);
const neu = computed(() => !bearbeitet.value?.id);
const darf = computed(() => store.darf(props.art));

function oeffnen(x) { bearbeitet.value = x ? JSON.parse(JSON.stringify(x)) : leer(); }
async function speichern() {
  speichert.value = true;
  const rec = await store.speichern(props.art, bearbeitet.value);
  speichert.value = false;
  if (rec) bearbeitet.value = null;
}
async function loeschen() {
  if (await store.loeschen(props.art, bearbeitet.value.id)) bearbeitet.value = null;
}
const anzeige = (x, key) => {
  const f = key === 'name' ? { typ: 'text' } : props.felder.find((g) => g.key === key);
  const v = x[key];
  if (f?.typ === 'euro') return eur(v);
  if (f?.typ === 'zahl') return v ? `${v}${f.suffix ? ' ' + f.suffix : ''}` : '–';
  if (f?.typ === 'auswahl') return v ? (f.optionen.find((o) => o.wert === v)?.label ?? v) : (f.leer?.(x) ?? '–');
  if (f?.typ === 'mehrfach') return v?.length ? v.join(', ') : '–';
  return v || '–';
};
const kopf = (key) => (props.kopfnamen[key] ?? (key === 'name' ? 'Name' : props.felder.find((g) => g.key === key)?.label ?? key));
// Tabelle: Name und die Spalten der Seite; eigene Zellen (Slot „zelle“) ohne Wert am Eintrag lassen sich nur verschieben
const tabelle = computed(() => [{ key: 'name', label: kopf('name'), minBreite: '200px' }, ...props.spalten.map((key) => {
  const f = props.felder.find((g) => g.key === key);
  const auswahl = f?.typ === 'auswahl';
  const eigene = !f && !liste.value.some((x) => key in x);
  return {
    key, label: kopf(key), sortierbar: !eigene, filterbar: !eigene, einzeilig: false,
    wert: (x) => (auswahl ? (x[key] ? anzeige(x, key) : '') : Array.isArray(x[key]) ? x[key].join(', ') : x[key]),
    filter: (x) => (auswahl ? (x[key] ? anzeige(x, key) : '') : x[key]),
  };
})]);
</script>

<template>
  <div :class="nav ? 'mx-auto max-w-[1800px]' : ''">
    <StammNav v-if="nav" />
    <div class="mb-4 flex flex-wrap items-center gap-3">
      <div class="mr-auto"><p class="text-sm text-mute">{{ beschreibung }}</p></div>
      <label class="relative">
        <Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
        <input v-model="suche" class="field !w-60 !pl-9" :placeholder="`${einzahl} suchen …`" />
      </label>
      <Toggle v-model="inaktive" klein label="Inaktive anzeigen" />
      <button v-if="darf" class="btn btn-primary" @click="oeffnen()"><Plus :size="16" /> Neu</button>
    </div>

    <slot name="filter" />
    <FilterLeiste v-model="zeilen" class="mb-4" :liste="vorgefiltert" :modul="`stamm-${art}`" :beschriftungen="beschriftungen" />
    <ListenTabelle :spalten="tabelle" :zeilen="zeilen" :modul="`stamm-${art}`" min-breite="760px" @oeffnen="oeffnen">
      <template #name="{ x }"><span class="flex items-center gap-2.5 py-1 font-medium"><slot name="name" :x="x"><component :is="icon" :size="16" class="shrink-0 text-mute" />{{ x.name }}</slot><span v-if="!x.aktiv" class="rounded-full bg-surface2 px-2 py-0.5 text-[10px] font-normal text-mute">inaktiv</span></span></template>
      <template v-for="s in spalten" :key="s" #[s]="{ x }"><span class="break-words text-mute tnum"><slot name="zelle" :x="x" :s="s">{{ anzeige(x, s) }}</slot></span></template>
      <template #leer><p class="px-6 py-12 text-center text-sm text-mute">{{ store.listen[art] === null ? 'Lädt …' : liste.length ? 'Keine Treffer.' : `Noch keine ${einzahl}-Einträge.` }}</p></template>
    </ListenTabelle>

    <StammDialog v-if="bearbeitet" :breite="dialogBreite" :titel="neu ? `Neu: ${einzahl}` : bearbeitet.name" :untertitel="neu ? '' : einzahl" :neu="neu" :schreibgeschuetzt="!darf" :speichert="speichert" :gueltig="!!bearbeitet.name.trim()" @schliessen="bearbeitet = null" @speichern="speichern" @loeschen="loeschen">
      <label class="block"><span class="label mb-1 block">Name</span>
        <input v-model="bearbeitet.name" class="field" :disabled="!neu || !darf" autofocus />
        <span v-if="!neu" class="mt-1 block text-[11px] text-mute">Der Name lässt sich nach dem Anlegen nicht mehr ändern, weil Angebote und Arbeitspläne ihn verwenden.</span>
      </label>
      <div class="grid gap-3 sm:grid-cols-2">
        <template v-for="f in felder" :key="f.key">
          <NumField v-if="f.typ === 'zahl' || f.typ === 'euro'" v-model="bearbeitet[f.key]" :label="f.label" :unit="f.suffix" :decimals="f.decimals ?? 2" />
          <label v-else-if="f.typ === 'auswahl'" class="block"><span class="label mb-1 block">{{ f.label }}</span>
            <select v-model="bearbeitet[f.key]" class="field" :disabled="!darf"><option v-for="o in f.optionen" :key="o.wert" :value="o.wert">{{ o.label }}</option></select>
          </label>
          <div v-else-if="f.typ === 'mehrfach'" class="sm:col-span-2"><span class="label mb-1 block">{{ f.label }}</span>
            <div class="flex flex-wrap gap-1.5">
              <button v-for="o in f.optionen" :key="o.wert" type="button" class="rounded-full border px-2.5 py-1 text-xs transition" :class="bearbeitet[f.key].includes(o.wert) ? 'border-accent bg-accent-soft text-accent' : 'border-line text-mute hover:text-ink'" :disabled="!darf" @click="umschalten(bearbeitet[f.key], o.wert)">{{ o.label }}</button>
              <span v-if="!f.optionen.length" class="text-xs text-mute">{{ f.hinweis }}</span>
            </div>
          </div>
          <label v-else-if="f.typ === 'text-lang'" class="block sm:col-span-2"><span class="label mb-1 block">{{ f.label }}</span><textarea v-model="bearbeitet[f.key]" rows="2" class="field resize-y" :disabled="!darf" /></label>
          <label v-else-if="f.typ === 'mail'" class="block"><span class="label mb-1 block">{{ f.label }}</span><MailFeld v-model="bearbeitet[f.key]" einzeln bevorzugt="Lieferant" :placeholder="f.hinweis" :disabled="!darf" /></label>
          <label v-else class="block"><span class="label mb-1 block">{{ f.label }}</span><input v-model="bearbeitet[f.key]" class="field" :placeholder="f.hinweis" :disabled="!darf" /></label>
        </template>
      </div>
      <!-- weitere Angaben der Seite, z. B. Ansprechpartner beim Lieferanten -->
      <slot name="mehr" :x="bearbeitet" :darf="darf" />
      <Toggle v-model="bearbeitet.aktiv" label="Aktiv (in Auswahllisten sichtbar)" />
    </StammDialog>
  </div>
</template>
