<script setup>
// Baukasten für ein Diagramm: Datenquelle, Kennzahl, Einteilung (Zeit oder Merkmal), Aufteilung in Reihen, Filter,
// Zeitraum und Darstellung frei wählbar; rechts die Vorschau mit echten Daten. Vorlagen als Startpunkt.
import { ref, computed, watch, onMounted } from 'vue';
import { X, Plus, Trash2, Check } from '@lucide/vue';
import { useHome } from '../../stores/home.js';
import { DARSTELLUNGEN, ZEITEINHEITEN, VORLAGEN, ausVorlage, vollstaendig } from '../../data/diagrammVorlagen.js';
import DiagrammSvg from './DiagrammSvg.vue';
import DatumFeld from '../DatumFeld.vue';

const props = defineProps({ defn: { type: Object, default: null } });
const emit = defineEmits(['speichern', 'abbrechen']);
const home = useHome();
const d = ref(vollstaendig(props.defn)); // Kopie: das gespeicherte Diagramm ist ein reaktives Objekt aus dem Store
const schema = ref(null);
const fehlerSchema = ref('');
onMounted(async () => {
  try { schema.value = await home.schemaLaden(); } catch (e) { fehlerSchema.value = e.message; }
  if (schema.value && !schema.value[d.value.quelle]) d.value.quelle = Object.keys(schema.value)[0];
  anpassen();
});

const q = computed(() => schema.value?.[d.value.quelle] ?? null);
const vorlagen = computed(() => VORLAGEN.filter((v) => (home.preise || !v.preise) && schema.value?.[v.defn.quelle]));
// nach einem Wechsel der Quelle: nur gültige Felder behalten
function anpassen() {
  if (!q.value) return;
  const x = d.value;
  if (x.wert !== 'anzahl' && !q.value.werte[x.wert]) x.wert = 'anzahl';
  if (!q.value.datum[x.datum]) x.datum = Object.keys(q.value.datum)[0];
  if (x.x.art === 'gruppe' && !q.value.gruppen[x.x.feld]) x.x = { art: 'zeit', einheit: 'monat' };
  if (x.reihe && !q.value.gruppen[x.reihe]) x.reihe = '';
  x.filter = x.filter.filter((f) => q.value.gruppen[f.feld]);
}
watch(() => d.value.quelle, anpassen);
function vorlage(v) { d.value = ausVorlage(v); anpassen(); }

// Einteilung als ein Auswahlfeld: „zeit:monat“ oder „gruppe:kunde“
const einteilung = computed({
  get: () => (d.value.x.art === 'zeit' ? `zeit:${d.value.x.einheit}` : `gruppe:${d.value.x.feld}`),
  set: (v) => { const [art, w] = v.split(':'); d.value.x = art === 'zeit' ? { art, einheit: w } : { art, feld: w }; },
});
const zeitAchse = computed(() => d.value.x.art === 'zeit');

// Filter: Werte je Merkmal vom Server (häufigste zuerst)
const werteJe = ref({});
async function werteLaden(feld) {
  const k = `${d.value.quelle}:${feld}`;
  if (!feld || werteJe.value[k]) return;
  try { werteJe.value = { ...werteJe.value, [k]: await home.merkmalWerte(d.value.quelle, feld) }; } catch { werteJe.value = { ...werteJe.value, [k]: [] }; }
}
const werteVon = (feld) => werteJe.value[`${d.value.quelle}:${feld}`] ?? [];
function filterNeu() {
  const frei = Object.keys(q.value.gruppen).find((g) => !d.value.filter.some((f) => f.feld === g));
  if (!frei) return;
  d.value.filter.push({ feld: frei, werte: [] });
  werteLaden(frei);
}
watch(() => d.value.filter.map((f) => f.feld).join(), () => d.value.filter.forEach((f) => werteLaden(f.feld)), { immediate: true });
function wertUm(f, w) { f.werte = f.werte.includes(w) ? f.werte.filter((x) => x !== w) : [...f.werte, w]; }

// Vorschau (verzögert)
const ergebnis = ref(null);
const laedt = ref(false);
let takt = null;
let lauf = 0;
watch(d, () => {
  clearTimeout(takt);
  takt = setTimeout(async () => {
    if (!q.value) return;
    const n = ++lauf;
    laedt.value = true;
    try { const r = await home.vorschau(d.value); if (n === lauf) ergebnis.value = r; } catch (e) { if (n === lauf) ergebnis.value = { fehler: e.message }; } finally { if (n === lauf) laedt.value = false; }
  }, 350);
}, { deep: true, immediate: true });

const titelVorschlag = computed(() => {
  if (!q.value) return '';
  const w = d.value.wert === 'anzahl' ? `Anzahl ${q.value.label}` : `${d.value.agg === 'mittel' ? 'Ø ' : ''}${q.value.werte[d.value.wert]?.label ?? ''}`;
  const e = zeitAchse.value ? `je ${ZEITEINHEITEN[d.value.x.einheit]}` : `je ${q.value.gruppen[d.value.x.feld] ?? ''}`;
  return `${w} ${e}${d.value.reihe ? ` nach ${q.value.gruppen[d.value.reihe]}` : ''}`;
});
function speichern() { emit('speichern', { ...d.value, titel: d.value.titel.trim() || titelVorschlag.value }); }
const zeitraumArt = computed({ get: () => d.value.zeitraum.art, set: (a) => { d.value.zeitraum = a === 'letzte' ? { art: a, n: 12, einheit: 'monat' } : a === 'naechste' ? { art: a, n: 8, einheit: 'kw' } : a === 'frei' ? { art: a, von: '', bis: '' } : { art: a }; } });
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-[60] grid place-items-center bg-black/35 p-3 sm:p-6" @click.self="emit('abbrechen')">
      <div class="card flex max-h-full w-full max-w-6xl flex-col overflow-hidden shadow-2xl" role="dialog" aria-label="Diagramm bauen">
        <header class="flex items-center gap-3 border-b border-line px-5 py-3">
          <h2 class="flex-1 text-base font-semibold">Diagramm bauen</h2>
          <button class="btn" @click="emit('abbrechen')">Abbrechen</button>
          <button class="btn btn-primary" :disabled="!q || ergebnis?.fehler" @click="speichern"><Check :size="15" /> Übernehmen</button>
          <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen" @click="emit('abbrechen')"><X :size="16" /></button>
        </header>
        <div v-if="fehlerSchema" class="p-5 text-sm text-accent">{{ fehlerSchema }}</div>
        <div v-else-if="!q" class="p-5 text-sm text-mute">Wird geladen …</div>
        <div v-else class="grid min-h-0 flex-1 overflow-auto lg:grid-cols-[minmax(320px,420px)_1fr]">
          <!-- Einstellungen -->
          <div class="space-y-4 border-line p-5 lg:overflow-auto lg:border-r">
            <div>
              <span class="label mb-1.5 block">Vorlage als Start</span>
              <div class="flex flex-wrap gap-1.5">
                <button v-for="v in vorlagen" :key="v.id" type="button" class="rounded-full border border-line bg-surface px-2.5 py-1 text-xs text-mute transition hover:border-accent/50 hover:text-ink" @click="vorlage(v)">{{ v.defn.titel }}</button>
              </div>
            </div>
            <label class="block"><span class="label mb-1 block">Titel</span><input v-model="d.titel" class="field" :placeholder="titelVorschlag" /></label>
            <div class="grid gap-3 sm:grid-cols-2">
              <label class="block"><span class="label mb-1 block">Datenquelle</span>
                <select v-model="d.quelle" class="field"><option v-for="(x, k) in schema" :key="k" :value="k">{{ x.label }}</option></select></label>
              <label class="block"><span class="label mb-1 block">Kennzahl</span>
                <select v-model="d.wert" class="field"><option value="anzahl">Anzahl</option><option v-for="(w, k) in q.werte" :key="k" :value="k">{{ w.label }}</option></select></label>
            </div>
            <div v-if="d.wert !== 'anzahl'" class="flex gap-1 rounded-xl border border-line bg-surface p-1 text-sm">
              <button v-for="a in [['summe', 'Summe'], ['mittel', 'Durchschnitt']]" :key="a[0]" type="button" class="flex-1 rounded-lg px-3 py-1 transition" :class="d.agg === a[0] ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="d.agg = a[0]">{{ a[1] }}</button>
            </div>
            <div class="grid gap-3 sm:grid-cols-2">
              <label class="block"><span class="label mb-1 block">Einteilen nach</span>
                <select v-model="einteilung" class="field">
                  <optgroup label="Zeit"><option v-for="(t, k) in ZEITEINHEITEN" :key="k" :value="`zeit:${k}`">{{ t }}</option></optgroup>
                  <optgroup label="Merkmal"><option v-for="(g, k) in q.gruppen" :key="k" :value="`gruppe:${k}`">{{ g }}</option></optgroup>
                </select></label>
              <label class="block"><span class="label mb-1 block">{{ zeitAchse ? 'Datum' : 'Datum (für den Zeitraum)' }}</span>
                <select v-model="d.datum" class="field"><option v-for="(t, k) in q.datum" :key="k" :value="k">{{ t }}</option></select></label>
            </div>
            <div class="grid gap-3 sm:grid-cols-2">
              <label class="block"><span class="label mb-1 block">Aufteilen in Reihen</span>
                <select v-model="d.reihe" class="field"><option value="">nicht aufteilen</option><option v-for="(g, k) in q.gruppen" v-show="zeitAchse || k !== d.x.feld" :key="k" :value="k">{{ g }}</option></select></label>
              <label v-if="!zeitAchse" class="block"><span class="label mb-1 block">Höchstens (Rest = Sonstige)</span>
                <input v-model.number="d.top" type="number" min="1" max="50" class="field tnum" /></label>
            </div>
            <!-- Zeitraum -->
            <div>
              <span class="label mb-1 block">Zeitraum</span>
              <div class="grid gap-2 sm:grid-cols-[1fr_auto_auto]">
                <select v-model="zeitraumArt" class="field">
                  <option value="letzte">die letzten …</option><option value="naechste">die nächsten …</option><option value="jahr">dieses Jahr</option>
                  <option value="vorjahr">letztes Jahr</option><option value="alle">alles</option><option value="frei">von … bis …</option>
                </select>
                <template v-if="['letzte', 'naechste'].includes(d.zeitraum.art)">
                  <input v-model.number="d.zeitraum.n" type="number" min="1" max="520" class="field !w-20 tnum" />
                  <select v-model="d.zeitraum.einheit" class="field"><option value="tag">Tage</option><option value="kw">Wochen</option><option value="monat">Monate</option><option v-if="d.zeitraum.art === 'letzte'" value="jahr">Jahre</option></select>
                </template>
              </div>
              <div v-if="d.zeitraum.art === 'frei'" class="mt-2 grid gap-2 sm:grid-cols-2">
                <DatumFeld v-model="d.zeitraum.von" placeholder="von" /><DatumFeld v-model="d.zeitraum.bis" placeholder="bis" />
              </div>
            </div>
            <!-- Filter -->
            <div>
              <div class="mb-1 flex items-center"><span class="label flex-1">Filter</span>
                <button type="button" class="inline-flex items-center gap-1 text-xs text-accent hover:underline disabled:opacity-40" :disabled="d.filter.length >= Object.keys(q.gruppen).length" @click="filterNeu"><Plus :size="13" /> Filter</button></div>
              <div v-if="!d.filter.length" class="text-xs text-mute">Ohne Filter: alles aus der Quelle.</div>
              <div v-for="(f, i) in d.filter" :key="i" class="mb-2 rounded-xl border border-line p-2">
                <div class="mb-1.5 flex items-center gap-2">
                  <select v-model="f.feld" class="field !py-1 text-sm" @change="f.werte = []"><option v-for="(g, k) in q.gruppen" :key="k" :value="k">{{ g }}</option></select>
                  <button type="button" class="grid h-7 w-7 shrink-0 place-items-center rounded-md text-mute hover:bg-accent-soft hover:text-accent" title="Filter entfernen" @click="d.filter.splice(i, 1)"><Trash2 :size="13" /></button>
                </div>
                <div class="flex max-h-32 flex-wrap gap-1 overflow-auto">
                  <button v-for="w in werteVon(f.feld)" :key="w.wert" type="button" class="rounded-full border px-2 py-0.5 text-[11px] transition" :class="f.werte.includes(w.wert) ? 'border-accent/50 bg-accent-soft text-accent' : 'border-line text-mute hover:text-ink'" @click="wertUm(f, w.wert)">{{ w.wert || '(ohne)' }} <span class="opacity-60 tnum">{{ w.anzahl }}</span></button>
                </div>
                <div v-if="!f.werte.length" class="mt-1 text-[11px] text-mute">Nichts gewählt = Filter aus.</div>
              </div>
            </div>
            <!-- Darstellung -->
            <div>
              <span class="label mb-1 block">Darstellung</span>
              <div class="flex flex-wrap gap-1.5">
                <button v-for="(x, k) in DARSTELLUNGEN" :key="k" type="button" class="rounded-lg border px-2.5 py-1 text-xs transition" :class="d.darstellung === k ? 'border-accent/50 bg-accent-soft font-medium text-accent' : 'border-line text-mute hover:text-ink'" @click="d.darstellung = k">{{ x.label }}</button>
              </div>
              <label v-if="d.reihe && ['saeulen', 'balken', 'flaeche'].includes(d.darstellung)" class="mt-2 inline-flex items-center gap-2 text-xs"><input v-model="d.gestapelt" type="checkbox" class="accent-[var(--accent)]" /> Reihen stapeln</label>
            </div>
          </div>
          <!-- Vorschau -->
          <div class="flex min-h-[360px] flex-col p-5">
            <div class="mb-2 flex items-baseline gap-2"><h3 class="flex-1 text-sm font-semibold">{{ d.titel || titelVorschlag }}</h3><span v-if="laedt" class="text-xs text-mute">rechnet …</span></div>
            <div v-if="ergebnis?.fehler" class="rounded-xl bg-accent-soft p-3 text-sm text-accent">{{ ergebnis.fehler }}</div>
            <div v-else-if="ergebnis" class="min-h-[300px] flex-1"><DiagrammSvg :daten="ergebnis" :darstellung="d.darstellung" :gestapelt="d.gestapelt" /></div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>
