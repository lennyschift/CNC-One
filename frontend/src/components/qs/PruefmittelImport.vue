<script setup>
// Prüfmittel aus einer Excel- (.xlsx) oder CSV-Tabelle übernehmen: Spalten werden an der Überschrift erkannt und lassen
// sich hier umstellen; Vorschau der ersten Zeilen; fehlende Arten werden angelegt, leeres Datum = heute.
import { ref, computed } from 'vue';
import { X, FileSpreadsheet, Upload, AlertTriangle, CheckCircle2 } from '@lucide/vue';
import { useQs } from '../../stores/qs.js';

const emit = defineEmits(['zu']);
const qs = useQs();
const FELDER = [
  ['art', 'Art *'], ['mass', 'Maß'], ['lieferant', 'Lieferant'], ['inventarnr', 'Inventar-Nr.'], ['datum', 'Datum'],
  ['naechste_pruefung', 'Nächste Prüfung'], ['status', 'Status'], ['info', 'Info'], ['anzahl', 'Anzahl'],
];
const datei = ref(null);
const tabelle = ref(null);
const zuordnung = ref({});
const fehler = ref('');
const laedt = ref(false);
const ergebnis = ref(null);

async function gewaehlt(e) {
  const f = e.target.files?.[0];
  if (!f) return;
  datei.value = f;
  fehler.value = '';
  ergebnis.value = null;
  laedt.value = true;
  try {
    const bytes = new Uint8Array(await f.arrayBuffer());
    let s = '';
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    tabelle.value = await qs.importLesen(f.name, btoa(s));
    zuordnung.value = { ...tabelle.value.zuordnung };
  } catch (x) {
    fehler.value = x.message;
    tabelle.value = null;
  } finally {
    laedt.value = false;
  }
}
const spalteVon = (feld) => (zuordnung.value[feld] ?? -1);
function setzen(feld, i) {
  const n = { ...zuordnung.value };
  for (const k of Object.keys(n)) if (n[k] === i) delete n[k]; // jede Spalte nur einmal
  if (i >= 0) n[feld] = i; else delete n[feld];
  zuordnung.value = n;
}
const zelle = (z, feld) => (spalteVon(feld) >= 0 ? z[spalteVon(feld)] ?? '' : '');
const ohneArt = computed(() => (tabelle.value?.zeilen ?? []).filter((z) => z.some((v) => String(v).trim()) && !String(zelle(z, 'art')).trim()).length);
const gesamt = computed(() => (tabelle.value?.zeilen ?? []).filter((z) => z.some((v) => String(v).trim())).length);

async function anlegen() {
  laedt.value = true;
  fehler.value = '';
  try {
    ergebnis.value = await qs.importAnlegen(tabelle.value.zeilen, zuordnung.value);
  } catch (x) {
    fehler.value = x.message;
  } finally {
    laedt.value = false;
  }
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-[60] grid place-items-center bg-black/35 p-3 sm:p-6" @click.self="emit('zu')">
      <div class="card flex max-h-full w-full max-w-5xl flex-col overflow-hidden shadow-2xl" role="dialog" aria-label="Prüfmittel importieren">
        <header class="flex items-center gap-3 border-b border-line px-5 py-3">
          <FileSpreadsheet :size="18" class="text-accent" />
          <h2 class="flex-1 text-base font-semibold">Prüfmittel aus Excel importieren</h2>
          <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen" @click="emit('zu')"><X :size="16" /></button>
        </header>
        <div class="min-h-0 flex-1 space-y-4 overflow-auto p-5">
          <div v-if="ergebnis" class="rounded-xl border border-ok/40 bg-ok/10 p-4 text-sm">
            <div class="flex items-center gap-2 font-semibold text-ok"><CheckCircle2 :size="16" /> {{ ergebnis.angelegt }} Prüfmittel angelegt</div>
            <div v-if="ergebnis.neueArten.length" class="mt-1">Neue Arten in der Gliederung: {{ ergebnis.neueArten.join(', ') }}</div>
            <div v-if="ergebnis.fehler.length" class="mt-1 text-warn">Nicht übernommen: {{ ergebnis.fehler.map((f) => `Zeile ${f.zeile} (${f.text})`).join(', ') }}</div>
            <div v-if="ergebnis.hinweise?.length" class="mt-1 text-mute">Hinweise: {{ ergebnis.hinweise.map((f) => `Zeile ${f.zeile}: ${f.text}`).join(' · ') }}</div>
            <button class="btn btn-primary mt-3" @click="emit('zu')">Fertig</button>
          </div>
          <template v-else>
            <label class="flex cursor-pointer items-center gap-3 rounded-xl border border-dashed border-line p-4 text-sm hover:border-accent/50">
              <Upload :size="18" class="text-mute" />
              <span class="flex-1"><span class="font-medium">{{ datei ? datei.name : 'Tabelle wählen' }}</span><span class="block text-xs text-mute">Excel (.xlsx) oder CSV. Erste Zeile mit Überschriften wie „Art“, „Maß“, „Lieferant“, „Datum“, „Anzahl“ – die Zuordnung lässt sich unten anpassen.</span></span>
              <input type="file" accept=".xlsx,.xlsm,.csv" class="hidden" @change="gewaehlt" />
            </label>
            <div v-if="fehler" class="flex items-center gap-2 rounded-xl bg-accent-soft p-3 text-sm text-accent"><AlertTriangle :size="15" /> {{ fehler }}</div>
            <div v-if="laedt" class="text-sm text-mute">Wird gelesen …</div>
            <template v-if="tabelle">
              <div>
                <div class="label mb-1.5">Welche Spalte ist was?</div>
                <div class="grid gap-2 sm:grid-cols-3 lg:grid-cols-5">
                  <label v-for="[f, t] in FELDER" :key="f" class="block"><span class="mb-0.5 block text-[11px] text-mute">{{ t }}</span>
                    <select class="field !py-1 text-sm" :value="spalteVon(f)" @change="setzen(f, Number($event.target.value))">
                      <option :value="-1">– keine –</option>
                      <option v-for="(s, i) in tabelle.spalten" :key="i" :value="i">{{ s }}</option>
                    </select></label>
                </div>
              </div>
              <div class="overflow-auto rounded-xl border border-line">
                <table class="w-full text-xs">
                  <thead class="bg-surface2 text-mute"><tr><th v-for="[f, t] in FELDER" v-show="spalteVon(f) >= 0" :key="f" class="px-2 py-1.5 text-left font-medium">{{ t }}</th></tr></thead>
                  <tbody class="divide-y divide-line">
                    <tr v-for="(z, i) in tabelle.zeilen.slice(0, 15)" :key="i" :class="!String(zelle(z, 'art')).trim() ? 'text-warn' : ''">
                      <td v-for="[f] in FELDER" v-show="spalteVon(f) >= 0" :key="f" class="px-2 py-1 [overflow-wrap:anywhere]">{{ zelle(z, f) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <p class="text-xs text-mute">{{ gesamt }} Zeilen<template v-if="gesamt > 15">, die ersten 15 als Vorschau</template>.<template v-if="ohneArt"> <span class="text-warn">{{ ohneArt }} ohne Art werden übersprungen.</span></template> Leeres Datum wird heute, fehlende Arten kommen neu in die Gliederung. Maße wie „Ø10 H7“ oder „M8x1,25 6H“ werden in Nennmaß und Toleranz zerlegt; Lieferanten werden über den Namen in den Stammdaten gesucht.</p>
            </template>
          </template>
        </div>
        <footer v-if="tabelle && !ergebnis" class="flex justify-end gap-2 border-t border-line px-5 py-3">
          <button class="btn" @click="emit('zu')">Abbrechen</button>
          <button class="btn btn-primary" :disabled="laedt || spalteVon('art') < 0 || gesamt - ohneArt <= 0" @click="anlegen">{{ gesamt - ohneArt }} Zeilen übernehmen</button>
        </footer>
      </div>
    </div>
  </Teleport>
</template>
