<script setup>
// Klappfenster an einem Spaltenkopf (ListenTabelle): sortieren und nach den Werten der Spalte filtern. Texte als Liste mit
// Suche (häufigste zuerst), Zahlen und Datum als Bereich. Klick auf einen Eintrag zeigt nur ihn, die Kästchen wählen mehrere.
import { ref, computed, onMounted, onBeforeUnmount, nextTick } from 'vue';
import { ArrowUp, ArrowDown, Search, X } from '@lucide/vue';
import DatumFeld from './DatumFeld.vue';
import { auswahlListe, filterAktiv, filterWerte } from '../lib/tabelle.js';
import { alsDatum, alsIso, montagDerKw, isoWoche } from '../lib/kw.js';

const props = defineProps({
  sp: { type: Object, required: true },
  typ: { type: String, required: true }, // 'auswahl' | 'zahl' | 'datum'
  zeilen: { type: Array, required: true }, // Zeilen nach allen anderen Filtern
  filter: { type: Object, default: null },
  sortierung: { type: Object, default: null },
  anker: { type: Object, required: true }, // Element des Spaltenkopfs
  umgeordnet: { type: Boolean, default: false },
});
const emit = defineEmits(['filter', 'sortieren', 'reihenfolge', 'schliessen']);

const MAX = 200;
const suche = ref('');
const liste = computed(() => auswahlListe(props.sp, props.zeilen, props.filter?.typ === 'auswahl' ? props.filter.werte : []));
const passend = computed(() => {
  const q = suche.value.trim().toLowerCase();
  return q ? liste.value.optionen.filter((o) => String(o.wert).toLowerCase().includes(q)) : liste.value.optionen;
});
const textTreffer = computed(() => {
  const q = suche.value.trim().toLowerCase();
  return q ? props.zeilen.filter((x) => filterWerte(props.sp, x).some((w) => String(w).toLowerCase().includes(q))).length : 0;
});
const gewaehlt = computed(() => (props.filter?.typ === 'auswahl' ? props.filter.werte ?? [] : []));
const aktiv = computed(() => filterAktiv(props.filter));
const leerAn = computed(() => !!props.filter?.leer);

function setzen(f) { emit('filter', filterAktiv(f) ? { ...f, key: props.sp.key } : null); }
function nur(w) { setzen(gewaehlt.value.length === 1 && gewaehlt.value[0] === w && !leerAn.value ? null : { typ: 'auswahl', werte: [w] }); emit('schliessen'); }
function dazu(w) { setzen({ typ: 'auswahl', werte: gewaehlt.value.includes(w) ? gewaehlt.value.filter((x) => x !== w) : [...gewaehlt.value, w], leer: leerAn.value }); }
function alsText() { setzen({ typ: 'text', text: suche.value.trim() }); emit('schliessen'); }
function eingabe() {
  if (!suche.value.trim()) return;
  if (passend.value.length === 1) nur(passend.value[0].wert);
  else if (textTreffer.value) alsText();
}
function leere() {
  if (props.typ === 'auswahl') setzen({ typ: 'auswahl', werte: gewaehlt.value, leer: !leerAn.value });
  else setzen({ typ: props.typ, von: '', bis: '', ...props.filter, leer: !leerAn.value });
}
function bereich(k, v) { setzen({ typ: props.typ, von: '', bis: '', leer: leerAn.value, ...(props.filter?.typ === props.typ ? props.filter : {}), [k]: v ?? '' }); }
function zeitraum(von, bis) { setzen({ typ: 'datum', von: alsIso(von), bis: alsIso(bis) }); emit('schliessen'); }

const SCHNELL = computed(() => {
  const h = new Date();
  const [j, m] = [h.getFullYear(), h.getMonth()];
  const w = isoWoche(h);
  const mo = alsDatum(montagDerKw(w.jahr, w.kw));
  const so = new Date(mo); so.setDate(mo.getDate() + 6);
  const vor30 = new Date(h); vor30.setDate(h.getDate() - 30);
  return [['Heute', h, h], ['Diese Woche', mo, so], ['Dieser Monat', new Date(j, m, 1), new Date(j, m + 1, 0)], ['Letzte 30 Tage', vor30, h], ['Dieses Jahr', new Date(j, 0, 1), new Date(j, 11, 31)], ['Letztes Jahr', new Date(j - 1, 0, 1), new Date(j - 1, 11, 31)]];
});
const SORT = { auswahl: ['A bis Z', 'Z bis A'], zahl: ['Kleinste zuerst', 'Größte zuerst'], datum: ['Älteste zuerst', 'Neueste zuerst'] };
const sortTyp = computed(() => props.sp.sortText ?? SORT[props.typ]);
const sortiert = (r) => props.sortierung?.pfad === props.sp.key && props.sortierung.richtung === r;

// ---- Lage: am Spaltenkopf, am body (die Tabelle scrollt seitlich und würde es sonst abschneiden)
const el = ref(null);
const eingabeFeld = ref(null);
const pos = ref({ top: 0, left: 0 });
function platzieren() {
  const r = props.anker.getBoundingClientRect();
  const h = el.value?.offsetHeight ?? 360;
  const b = el.value?.offsetWidth ?? 300;
  pos.value = { top: Math.max(8, Math.min(r.bottom + 4, window.innerHeight - h - 8)), left: Math.max(8, Math.min(r.left, window.innerWidth - b - 8)) };
}
function aussen(e) {
  if (el.value?.contains(e.target) || props.anker.contains(e.target) || e.target.closest?.('[aria-label="Kalender"]')) return;
  emit('schliessen');
}
function gescrollt(e) { if (!el.value?.contains(e.target)) platzieren(); }
onMounted(() => {
  platzieren();
  nextTick(() => { platzieren(); eingabeFeld.value?.focus({ preventScroll: true }); });
  document.addEventListener('pointerdown', aussen, true);
  window.addEventListener('resize', platzieren);
  window.addEventListener('scroll', gescrollt, true);
});
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', aussen, true);
  window.removeEventListener('resize', platzieren);
  window.removeEventListener('scroll', gescrollt, true);
});
</script>

<template>
  <Teleport to="body">
    <div ref="el" class="fixed z-[60] w-[300px] rounded-xl border border-line bg-surface p-2 text-sm text-ink shadow-xl" :style="{ top: `${pos.top}px`, left: `${pos.left}px` }" role="dialog" :aria-label="`${sp.label}: sortieren und filtern`" @keydown.esc.stop="emit('schliessen')">
      <div v-if="sp.sortierbar !== false" class="mb-2 flex gap-1">
        <button v-for="(r, i) in ['auf', 'ab']" :key="r" type="button" class="flex flex-1 items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-xs" :class="sortiert(r) ? 'bg-accent-soft font-medium text-accent' : 'bg-surface2 text-mute hover:text-ink'" :title="sortiert(r) ? 'Sortierung aufheben' : ''" @click="emit('sortieren', sortiert(r) ? null : r); emit('schliessen')">
          <component :is="r === 'auf' ? ArrowUp : ArrowDown" :size="13" /> {{ sortTyp[i] }}
        </button>
      </div>

      <template v-if="sp.filterbar !== false">
        <template v-if="typ === 'auswahl'">
          <label class="relative mb-1.5 block">
            <Search :size="14" class="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-mute" />
            <input ref="eingabeFeld" v-model="suche" class="field !py-1.5 !pl-8 !text-sm" :placeholder="`${sp.label} suchen …`" @keydown.enter.prevent="eingabe" />
          </label>
          <button v-if="filter?.typ === 'text'" type="button" class="mb-1 flex w-full items-center gap-2 rounded-lg bg-accent-soft px-2 py-1.5 text-left text-accent" title="Diesen Filter entfernen" @click="setzen(null)"><span class="min-w-0 flex-1 [overflow-wrap:anywhere]">enthält „{{ filter.text }}“</span><X :size="13" /></button>
          <div class="max-h-[min(320px,45vh)] overflow-auto">
            <button v-if="suche.trim() && textTreffer && passend.length !== 1" type="button" class="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-accent hover:bg-surface2" title="Enter" @click="alsText"><span class="min-w-0 flex-1 [overflow-wrap:anywhere]">Alle mit „{{ suche.trim() }}“</span><span class="text-xs tnum">{{ textTreffer }}</span></button>
            <div v-for="o in passend.slice(0, MAX)" :key="String(o.wert)" class="flex items-center gap-2 rounded-lg px-2 hover:bg-surface2" :class="gewaehlt.includes(o.wert) ? 'bg-accent-soft/60' : ''">
              <input type="checkbox" class="accent-[var(--accent)]" :checked="gewaehlt.includes(o.wert)" title="Dazunehmen (mehrere möglich)" :aria-label="`${o.wert} dazunehmen`" @change="dazu(o.wert)" />
              <button type="button" class="flex min-w-0 flex-1 items-center gap-2 py-1.5 text-left" :title="`Nur ${o.wert} zeigen`" @click="nur(o.wert)"><span class="min-w-0 flex-1 [overflow-wrap:anywhere]">{{ o.wert }}</span><span class="text-xs text-mute tnum">{{ o.anzahl }}</span></button>
            </div>
            <p v-if="passend.length > MAX" class="px-2 py-1.5 text-xs text-mute">{{ passend.length - MAX }} weitere, bitte suchen.</p>
            <p v-if="!passend.length && suche.trim()" class="px-2 py-1.5 text-xs text-mute">Kein Eintrag mit „{{ suche.trim() }}“.</p>
          </div>
        </template>

        <template v-else-if="typ === 'datum'">
          <div class="mb-2 grid grid-cols-2 gap-1"><button v-for="[t, v, b] in SCHNELL" :key="t" type="button" class="rounded-lg bg-surface2 px-2 py-1.5 text-xs text-mute hover:text-ink" @click="zeitraum(v, b)">{{ t }}</button></div>
          <div class="grid grid-cols-2 gap-2 px-1">
            <label class="block"><span class="label mb-1 block">von</span><DatumFeld :model-value="filter?.von || ''" feld-klasse="!py-1.5 !text-xs" @update:model-value="bereich('von', $event)" /></label>
            <label class="block"><span class="label mb-1 block">bis</span><DatumFeld :model-value="filter?.bis || ''" feld-klasse="!py-1.5 !text-xs" @update:model-value="bereich('bis', $event)" /></label>
          </div>
        </template>

        <div v-else class="grid grid-cols-2 gap-2 px-1">
          <label class="block"><span class="label mb-1 block">von</span><input ref="eingabeFeld" type="number" step="any" class="field !py-1.5" :value="filter?.von ?? ''" @input="bereich('von', $event.target.value)" @keydown.enter="emit('schliessen')" /></label>
          <label class="block"><span class="label mb-1 block">bis</span><input type="number" step="any" class="field !py-1.5" :value="filter?.bis ?? ''" @input="bereich('bis', $event.target.value)" @keydown.enter="emit('schliessen')" /></label>
        </div>

        <label v-if="liste.leer || leerAn" class="mt-1 flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-mute hover:bg-surface2"><input type="checkbox" class="accent-[var(--accent)]" :checked="leerAn" @change="leere" /><span class="flex-1">ohne Angabe</span><span class="text-xs tnum">{{ liste.leer }}</span></label>
      </template>

      <div v-if="aktiv || umgeordnet" class="mt-1.5 flex flex-wrap justify-between gap-2 border-t border-line px-2 pt-2 text-xs">
        <button v-if="aktiv" type="button" class="text-accent hover:underline" @click="emit('filter', null); emit('schliessen')">Filter löschen</button>
        <button v-if="umgeordnet" type="button" class="ml-auto text-mute hover:text-ink" @click="emit('reihenfolge'); emit('schliessen')">Spalten wie am Anfang</button>
      </div>
    </div>
  </Teleport>
</template>
