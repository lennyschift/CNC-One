<script setup>
// Listenansicht als Tabelle, ganze Zeile anklickbar. Klick auf einen Spaltenkopf öffnet Sortierung und Filter der Spalte
// (SpaltenMenu), Ziehen am Kopf ändert die Reihenfolge der Spalten. Beides merkt sich `modul` je Benutzer (tabellenStand.js).
// Zellen über Slots `#<key>="{ x }"`, sonst der Wert `wert(x)` bzw. x[key].
// spalten: [{ key, label, titel?, rechts?, breite?, minBreite?, einzeilig?, wert?: (x) => sortier-/anzeigewert,
//   filter?: (x) => Wert oder Liste (sonst wert), typ?: 'auswahl' | 'zahl' | 'datum', sortierbar?: false, filterbar?: false, klasse? }]
import { ref, shallowRef, computed, watch } from 'vue';
import { useRouter } from 'vue-router';
import { ChevronUp, ChevronDown, ListFilter, X } from '@lucide/vue';
import SpaltenMenu from './SpaltenMenu.vue';
import { tabellenStand } from '../lib/tabellenStand.js';
import { filterAktiv, filterText, sortierWert, spaltenFiltern, spaltenOrdnen, spaltenSortieren, spaltenTyp, verschieben } from '../lib/tabelle.js';

const props = defineProps({
  spalten: { type: Array, required: true },
  zeilen: { type: Array, required: true },
  modul: { type: String, default: '' }, // Schlüssel zum Merken, derselbe wie an der FilterLeiste der Seite
  link: { type: Function, default: null }, // (x) => Pfad der Detailseite
  zeilenKey: { type: String, default: 'id' },
  minBreite: { type: String, default: '900px' },
  leerText: { type: String, default: 'Keine Einträge für diesen Filter.' },
  standardSortierung: { type: Object, default: null }, // { pfad: key, richtung: 'auf' | 'ab' }, solange nichts anderes gewählt ist
  filterAus: { type: Boolean, default: false }, // gemerkte Spaltenfilter gerade nicht anwenden
});
const emit = defineEmits(['oeffnen']); // ohne `link`: Klick auf die Zeile (z. B. Dialog öffnen)
const anzahl = defineModel('anzahl', { type: Number, default: 0 }); // gezeigte Zeilen
const router = useRouter();

const stand = tabellenStand(props.modul);
const geordnet = computed(() => spaltenOrdnen(props.spalten, stand.reihenfolge));
const umgeordnet = computed(() => geordnet.value.some((s, i) => s.key !== props.spalten[i].key));
const sortierung = computed(() => (props.spalten.some((s) => s.key === stand.sortierung?.pfad) ? stand.sortierung : props.standardSortierung));
const filter = computed(() => (props.filterAus ? [] : stand.filter));
const aktive = computed(() => filter.value.filter(filterAktiv).map((f) => ({ f, sp: props.spalten.find((s) => s.key === f.key) })).filter((x) => x.sp));
const gefiltert = computed(() => spaltenFiltern(props.spalten, props.zeilen, filter.value));
const sortiert = computed(() => spaltenSortieren(props.spalten, gefiltert.value, sortierung.value));
watch(() => gefiltert.value.length, (n) => { anzahl.value = n; }, { immediate: true });
const typen = computed(() => Object.fromEntries(props.spalten.map((s) => [s.key, spaltenTyp(s, props.zeilen)])));
const einzeilig = (sp) => sp.einzeilig ?? (sp.key === 'status' || !!sp.rechts || !!sp.breite || typen.value[sp.key] !== 'auswahl');

function filterSetzen(key, f) { stand.filter = [...stand.filter.filter((x) => x.key !== key), ...(f ? [f] : [])]; }

// ---- Menü am Spaltenkopf
const menu = shallowRef(null); // { key, anker }
const menuSp = computed(() => props.spalten.find((s) => s.key === menu.value?.key) ?? null);
const menuZeilen = computed(() => (menu.value ? spaltenFiltern(props.spalten, props.zeilen, filter.value, menu.value.key) : []));
const menuFilter = computed(() => filter.value.find((f) => f.key === menu.value?.key) ?? null);
const bedienbar = (sp) => !!sp.label && (sp.sortierbar !== false || sp.filterbar !== false);
function menuUmschalten(sp, e) {
  if (!bedienbar(sp)) return;
  menu.value = menu.value?.key === sp.key ? null : { key: sp.key, anker: e.currentTarget };
}

// ---- Spalten verschieben (Ziehen am Kopf)
const gezogen = ref('');
const ziel = ref(null); // { key, dahinter }
function ziehen(sp, e) {
  menu.value = null;
  gezogen.value = sp.key;
  e.dataTransfer.effectAllowed = 'move';
  e.dataTransfer.setData('text/plain', sp.label ?? sp.key);
}
function ueber(sp, e) {
  if (!gezogen.value) return;
  e.preventDefault();
  const r = e.currentTarget.getBoundingClientRect();
  const dahinter = e.clientX > r.left + r.width / 2;
  if (ziel.value?.key !== sp.key || ziel.value.dahinter !== dahinter) ziel.value = { key: sp.key, dahinter };
}
function ablegen(e) {
  if (!gezogen.value) return;
  e.preventDefault();
  const alt = geordnet.value.map((s) => s.key);
  if (ziel.value) {
    const neu = verschieben(alt, gezogen.value, ziel.value.key, ziel.value.dahinter);
    if (neu.join('|') !== alt.join('|')) stand.reihenfolge = neu;
  }
  ziehenEnde();
}
function ziehenEnde() { gezogen.value = ''; ziel.value = null; }
const zielKlasse = (sp) => (ziel.value?.key === sp.key && gezogen.value !== sp.key ? (ziel.value.dahinter ? 'ziel-rechts' : 'ziel-links') : '');

const anzeige = (sp, x) => { const v = sortierWert(sp, x); return v === null || v === undefined || v === '' ? '–' : v; };
const rand = (i) => (i === 0 ? 'pl-4 pr-2' : i === geordnet.value.length - 1 ? 'pl-2 pr-4' : 'px-2');
function oeffnen(x, e) {
  if (e.target.closest('a, button, input, select, label')) return;
  if (!props.link) { emit('oeffnen', x); return; }
  const pfad = props.link(x);
  if (e.ctrlKey || e.metaKey) window.open(router.resolve(pfad).href, '_blank');
  else router.push(pfad);
}
</script>

<template>
  <div>
    <div v-if="aktive.length" class="mb-2.5 flex flex-wrap items-center gap-1.5 text-xs">
      <span class="mr-1 text-mute tnum">{{ gefiltert.length }} von {{ zeilen.length }}</span>
      <button v-for="{ f, sp } in aktive" :key="f.key" type="button" class="inline-flex max-w-full items-center gap-1.5 rounded-full border border-accent bg-accent-soft px-3 py-1 text-left text-accent" title="Filter entfernen" @click="filterSetzen(f.key, null)"><span class="[overflow-wrap:anywhere]">{{ filterText(sp, f) }}</span><X :size="12" class="shrink-0" /></button>
      <button v-if="aktive.length > 1" type="button" class="text-mute hover:text-ink" @click="stand.filter = []">alle entfernen</button>
    </div>
    <section class="card overflow-x-auto">
      <table class="w-full text-sm" :style="{ minWidth: minBreite }">
        <thead>
          <tr class="text-left text-[11px] uppercase tracking-wide text-mute">
            <th
              v-for="(sp, i) in geordnet" :key="sp.key" draggable="true" class="cursor-grab whitespace-nowrap font-semibold active:cursor-grabbing" :class="[rand(i), sp.rechts ? 'text-right' : '', gezogen === sp.key ? 'opacity-40' : '', zielKlasse(sp)]" :style="{ width: sp.breite, minWidth: sp.minBreite }"
              :aria-sort="sortierung?.pfad === sp.key ? (sortierung.richtung === 'ab' ? 'descending' : 'ascending') : undefined"
              @dragstart="ziehen(sp, $event)" @dragover="ueber(sp, $event)" @drop="ablegen" @dragend="ziehenEnde"
            >
              <span
                :role="bedienbar(sp) ? 'button' : undefined" :tabindex="bedienbar(sp) ? 0 : undefined" class="inline-flex items-center gap-1 rounded py-2.5" :class="[bedienbar(sp) ? 'cursor-pointer hover:text-ink' : '', sortierung?.pfad === sp.key || filter.some((f) => f.key === sp.key) || menu?.key === sp.key ? 'text-accent' : '']"
                :title="[sp.titel, bedienbar(sp) ? 'Klicken: sortieren und filtern' : '', 'Ziehen: Spalte verschieben'].filter(Boolean).join('\n')" :aria-expanded="bedienbar(sp) ? menu?.key === sp.key : undefined"
                @click="menuUmschalten(sp, $event)" @keydown.enter.prevent="menuUmschalten(sp, $event)" @keydown.space.prevent="menuUmschalten(sp, $event)"
              >
                {{ sp.label }}
                <ListFilter v-if="filter.some((f) => f.key === sp.key)" :size="12" />
                <template v-if="sortierung?.pfad === sp.key"><ChevronDown v-if="sortierung.richtung === 'ab'" :size="12" /><ChevronUp v-else :size="12" /></template>
              </span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in sortiert" :key="x[zeilenKey]" class="cursor-pointer border-t border-line transition hover:bg-surface2" @click="oeffnen(x, $event)">
            <td v-for="(sp, i) in geordnet" :key="sp.key" class="py-2" :class="[rand(i), einzeilig(sp) ? 'whitespace-nowrap' : '', sp.rechts ? 'text-right tnum' : '', sp.klasse ?? '']">
              <slot :name="sp.key" :x="x">{{ anzeige(sp, x) }}</slot>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-if="zeilen.length && !sortiert.length" class="px-6 py-12 text-center text-sm text-mute">Kein Eintrag passt zu den Spaltenfiltern. <button type="button" class="text-accent hover:underline" @click="stand.filter = []">Filter entfernen</button></p>
      <slot v-else-if="!zeilen.length" name="leer"><p class="px-6 py-12 text-center text-sm text-mute">{{ leerText }}</p></slot>
    </section>
    <SpaltenMenu
      v-if="menuSp" :key="menuSp.key" :sp="menuSp" :typ="typen[menuSp.key]" :zeilen="menuZeilen" :filter="menuFilter" :sortierung="sortierung" :anker="menu.anker" :umgeordnet="umgeordnet"
      @filter="filterSetzen(menuSp.key, $event)" @sortieren="stand.sortierung = $event ? { pfad: menuSp.key, richtung: $event } : null" @reihenfolge="stand.reihenfolge = []" @schliessen="menu = null"
    />
  </div>
</template>

<style scoped>
.ziel-links { box-shadow: inset 3px 0 0 var(--accent); }
.ziel-rechts { box-shadow: inset -3px 0 0 var(--accent); }
</style>
