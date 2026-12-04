<script setup>
// Prüfmittel anlegen oder ändern. Maß je nach Maßtyp der Art: Nennmaß als Zahl + Toleranz aus der Auswahl (Bohrung/Welle),
// Gewinde (Art, Nennmaß, Steigung, Toleranz), Messbereich (von–bis) oder frei. Lieferant aus den Stammdaten (oder neu).
// Neu: mehrere Exemplare als eigene Zeilen (je Lieferant, Kennzeichnung, Datum, Stück) – Art und Maß gelten für alle.
import { ref, computed, watch } from 'vue';
import { X, Save, Plus, Trash2, Copy } from '@lucide/vue';
import { useQs } from '../../stores/qs.js';
import DatumFeld from '../DatumFeld.vue';

const props = defineProps({ vorlage: { type: Object, default: null } });
const emit = defineEmits(['zu']);
const qs = useQs();
const heute = new Date().toISOString().slice(0, 10);
const leer = { id: '', art: qs.arten.find((a) => a.aktiv)?.id ?? '', mass: '', gewinde: 'M', nennmass: '', steigung: '', bis: '', toleranz: '', inventarnr: '', lieferant: '', datum: heute, naechstePruefung: '', status: 'Aktiv', info: '' };
const d = ref({ ...leer, ...(props.vorlage ? JSON.parse(JSON.stringify(props.vorlage)) : {}) });
const istNeu = computed(() => !d.value.id);
// „Gleiches noch einmal“: Vorlage ohne id → Exemplar-Zeile mit den Angaben der Vorlage
const zeile = (x = {}) => ({ lieferant: x.lieferant ?? '', inventarnr: '', datum: x.datum || heute, naechstePruefung: x.naechstePruefung ?? '', anzahl: 1 });
const exemplare = ref([zeile(d.value)]);
const neueArt = ref(false);

const art = computed(() => qs.artVon(d.value.art));
const typ = computed(() => art.value?.masstyp ?? 'Frei'); // neue Art: frei, später in der Gliederung einstellbar
const toleranzen = computed(() => art.value?.toleranzen ?? []);
const istGewinde = computed(() => typ.value.startsWith('Gewinde'));
// Toleranz, die (noch) nicht in der Auswahl steht (alte Daten), trotzdem anzeigen
const tolAuswahl = computed(() => (d.value.toleranz && !toleranzen.value.includes(d.value.toleranz) ? [d.value.toleranz, ...toleranzen.value] : toleranzen.value));
watch(() => d.value.art, (neu, alt) => { if (alt && neu !== alt && !toleranzen.value.includes(d.value.toleranz)) d.value.toleranz = ''; });

function zahl(t) { return String(t ?? '').trim().replace('.', ','); }
const zahlOk = (t) => !String(t ?? '').trim() || /^\d+(,\d+)?$|^\d+\/\d+$/.test(zahl(t));
const vorschau = computed(() => {
  const x = d.value;
  const n = zahl(x.nennmass);
  if (['Bohrung', 'Welle', 'Nennmaß'].includes(typ.value)) return [n ? `Ø${n}` : '', x.toleranz].filter(Boolean).join(' ');
  if (istGewinde.value) return [n ? `${x.gewinde || 'M'}${n}${x.steigung ? `x${zahl(x.steigung)}` : ''}` : '', x.toleranz].filter(Boolean).join(' ');
  if (typ.value === 'Messbereich') return x.bis ? `${n || 0}–${zahl(x.bis)} mm` : '';
  return x.mass;
});
const fehler = computed(() => {
  if (!String(d.value.art).trim()) return 'Bitte eine Art wählen';
  if (typ.value !== 'Frei') {
    if (!zahlOk(d.value.nennmass)) return 'Nennmaß bitte als Zahl, z. B. 10 oder 10,5';
    if (!zahlOk(d.value.steigung) || !zahlOk(d.value.bis)) return 'Bitte nur Zahlen eingeben';
    if (typ.value === 'Messbereich' && d.value.nennmass && !d.value.bis) return 'Bitte den Messbereich bis … angeben';
  }
  return '';
});
const gesamt = computed(() => (istNeu.value ? exemplare.value.reduce((s, e) => s + Math.max(1, Number(e.anzahl) || 1), 0) : 1));

// Lieferant neu anlegen (aus dem Auswahlfeld „+ neuer Lieferant …“)
const neuLief = ref({ fuer: null, name: '' });
function lieferantWahl(ziel, feld) {
  if (feld.value !== '__neu') { ziel.lieferant = feld.value; return; }
  feld.value = ziel.lieferant; // Auswahl bleibt beim bisherigen, bis der neue angelegt ist
  neuLief.value = { fuer: ziel, name: '' };
}
async function lieferantNeuSpeichern() {
  const id = await qs.lieferantAnlegen(neuLief.value.name);
  if (id) { neuLief.value.fuer.lieferant = id; neuLief.value = { fuer: null, name: '' }; }
}

const speichert = ref(false);
async function speichern() {
  if (fehler.value) return;
  speichert.value = true;
  const daten = { ...d.value, mass: typ.value === 'Frei' ? d.value.mass : vorschau.value };
  const r = istNeu.value
    ? await qs.speichern(daten, 1, exemplare.value.map((e) => ({ ...e, anzahl: Math.max(1, Number(e.anzahl) || 1) })))
    : await qs.speichern(daten);
  speichert.value = false;
  if (r) emit('zu');
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-[60] grid place-items-center bg-black/35 p-4" @click.self="emit('zu')">
      <form class="card flex max-h-[94vh] w-full max-w-3xl flex-col overflow-hidden shadow-2xl" role="dialog" aria-label="Prüfmittel" @submit.prevent="speichern">
        <div class="flex items-center border-b border-line px-5 py-3"><h2 class="flex-1 text-base font-semibold">{{ d.id ? `Prüfmittel ${d.id}` : 'Neues Prüfmittel' }}</h2>
          <button type="button" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen" @click="emit('zu')"><X :size="16" /></button></div>
        <div class="min-h-0 flex-1 space-y-4 overflow-auto p-5">
          <!-- Art und Maß -->
          <div class="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
            <label class="block"><span class="label mb-1 block">Art</span>
              <select v-if="!neueArt" v-model="d.art" class="field" @change="d.art === '__neu' && ((neueArt = true), (d.art = ''))">
                <option v-for="a in qs.arten.filter((x) => x.aktiv || x.id === d.art)" :key="a.id" :value="a.id">{{ a.bezeichnung }}</option>
                <option value="__neu">+ neue Art …</option>
              </select>
              <input v-else v-model="d.art" class="field" placeholder="z. B. Gewindelehrring" autofocus />
              <span class="mt-1 block text-[11px] text-mute">Maßtyp: {{ typ }}<template v-if="neueArt"> (in der Gliederung änderbar)</template></span></label>

            <div>
              <span class="label mb-1 block">Maß</span>
              <!-- Bohrung / Welle / Nennmaß -->
              <div v-if="['Bohrung', 'Welle', 'Nennmaß'].includes(typ)" class="flex gap-2">
                <div class="relative flex-1"><span class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute">Ø</span>
                  <input v-model="d.nennmass" class="field !pl-7 tnum" :class="zahlOk(d.nennmass) ? '' : '!border-accent'" inputmode="decimal" list="qs-nenn" placeholder="10" /></div>
                <select v-if="typ !== 'Nennmaß'" v-model="d.toleranz" class="field !w-28" title="Toleranz / Passung"><option value="">–</option><option v-for="t in tolAuswahl" :key="t" :value="t">{{ t }}</option></select>
                <span class="self-center text-sm text-mute">mm</span>
              </div>
              <!-- Gewinde -->
              <div v-else-if="istGewinde" class="flex gap-2">
                <select v-model="d.gewinde" class="field !w-24" title="Gewindeart"><option v-for="g in qs.gewindearten" :key="g" :value="g">{{ g }}</option></select>
                <input v-model="d.nennmass" class="field min-w-0 flex-1 tnum" :class="zahlOk(d.nennmass) ? '' : '!border-accent'" inputmode="decimal" list="qs-nenn" placeholder="8" title="Nenndurchmesser" />
                <span class="self-center text-mute">×</span>
                <input v-model="d.steigung" class="field !w-20 tnum" :class="zahlOk(d.steigung) ? '' : '!border-accent'" inputmode="decimal" placeholder="1,25" title="Steigung (leer = Regelgewinde)" />
                <select v-model="d.toleranz" class="field !w-24" title="Toleranzklasse"><option value="">–</option><option v-for="t in tolAuswahl" :key="t" :value="t">{{ t }}</option></select>
              </div>
              <!-- Messbereich -->
              <div v-else-if="typ === 'Messbereich'" class="flex items-center gap-2">
                <input v-model="d.nennmass" class="field min-w-0 flex-1 tnum" :class="zahlOk(d.nennmass) ? '' : '!border-accent'" inputmode="decimal" placeholder="0" title="von" />
                <span class="text-mute">bis</span>
                <input v-model="d.bis" class="field min-w-0 flex-1 tnum" :class="zahlOk(d.bis) ? '' : '!border-accent'" inputmode="decimal" placeholder="150" />
                <span class="text-sm text-mute">mm</span>
              </div>
              <input v-else v-model="d.mass" class="field" :placeholder="art?.massHinweis ? `z. B. ${art.massHinweis}` : 'z. B. Satz 1–100 mm'" />
              <datalist id="qs-nenn"><option v-for="m in qs.nennmasseVon(d.art)" :key="m" :value="m" /></datalist>
              <span v-if="typ !== 'Frei'" class="mt-1 block text-[11px] text-mute">Ergibt: <strong class="text-ink">{{ vorschau || '–' }}</strong><template v-if="toleranzen.length"> · Toleranzen der Auswahl unter QS → Gliederung</template></span>
            </div>
          </div>

          <!-- Bearbeiten: ein Exemplar -->
          <div v-if="!istNeu" class="grid gap-3 sm:grid-cols-2">
            <label class="block"><span class="label mb-1 block">Lieferant</span>
              <select :value="d.lieferant" class="field" @change="lieferantWahl(d, $event.target)">
                <option value="">– kein –</option><option v-for="l in qs.lieferanten" :key="l.id" :value="l.id">{{ l.name }}</option><option value="__neu">+ neuer Lieferant …</option>
              </select></label>
            <label class="block"><span class="label mb-1 block">Kennzeichnung / Inventar-Nr.</span><input v-model="d.inventarnr" class="field" placeholder="was am Prüfmittel steht" /></label>
            <label class="block"><span class="label mb-1 block">Datum</span><DatumFeld v-model="d.datum" /><span class="mt-1 block text-[11px] text-mute">leer = heute</span></label>
            <label class="block"><span class="label mb-1 block">Nächste Prüfung / Kalibrierung</span><DatumFeld v-model="d.naechstePruefung" /><span class="mt-1 block text-[11px] text-mute">optional; überfällige werden rot</span></label>
          </div>

          <!-- Neu: Exemplare je Lieferant -->
          <div v-else>
            <div class="mb-1.5 flex items-center gap-2">
              <span class="label flex-1">Exemplare – je Zeile ein Lieferant mit eigener Kennzeichnung</span>
              <span class="text-xs text-mute">{{ gesamt }} Stück</span>
            </div>
            <div class="space-y-2">
              <div v-for="(e, i) in exemplare" :key="i" class="grid gap-2 rounded-xl border border-line p-2.5 sm:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_9.5rem_9.5rem_4.5rem_auto]">
                <select :value="e.lieferant" class="field" title="Lieferant" @change="lieferantWahl(e, $event.target)">
                  <option value="">– Lieferant –</option><option v-for="l in qs.lieferanten" :key="l.id" :value="l.id">{{ l.name }}</option><option value="__neu">+ neuer Lieferant …</option>
                </select>
                <input v-model="e.inventarnr" class="field" placeholder="Kennzeichnung" title="Kennzeichnung / Inventar-Nr." />
                <DatumFeld v-model="e.datum" klein title="Datum (leer = heute)" />
                <DatumFeld v-model="e.naechstePruefung" klein placeholder="nächste Prüfung" title="Nächste Prüfung / Kalibrierung" />
                <input v-model.number="e.anzahl" type="number" min="1" max="100" class="field tnum" title="Stück mit diesen Angaben" />
                <div class="flex items-center">
                  <button type="button" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Zeile kopieren" @click="exemplare.splice(i + 1, 0, { ...e, inventarnr: '' })"><Copy :size="14" /></button>
                  <button v-if="exemplare.length > 1" type="button" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:text-accent" title="Zeile entfernen" @click="exemplare.splice(i, 1)"><Trash2 :size="14" /></button>
                </div>
              </div>
            </div>
            <button type="button" class="btn mt-2 !py-1 !text-xs" @click="exemplare.push(zeile({ datum: exemplare.at(-1)?.datum }))"><Plus :size="13" /> Exemplar von weiterem Lieferanten</button>
          </div>

          <div v-if="neuLief.fuer" class="flex flex-wrap items-center gap-2 rounded-xl border border-accent/40 bg-accent-soft/40 p-3 text-sm">
            <span>Neuer Lieferant:</span>
            <input v-model="neuLief.name" class="field min-w-[12rem] flex-1" placeholder="Name, z. B. Hoffmann Group" autofocus @keydown.enter.prevent="lieferantNeuSpeichern" />
            <button type="button" class="btn btn-primary !py-1.5" :disabled="!neuLief.name.trim()" @click="lieferantNeuSpeichern">Anlegen</button>
            <button type="button" class="btn !py-1.5" @click="neuLief = { fuer: null, name: '' }">Abbrechen</button>
            <span class="w-full text-[11px] text-mute">Kommt in die Stammdaten der Lieferanten; Adresse usw. dort später ergänzen.</span>
          </div>

          <div class="grid gap-3 sm:grid-cols-[12rem_minmax(0,1fr)]">
            <label class="block"><span class="label mb-1 block">Status</span><select v-model="d.status" class="field"><option>Aktiv</option><option>Gesperrt</option><option>Ausgemustert</option></select></label>
            <label class="block"><span class="label mb-1 block">Info</span><textarea v-model="d.info" rows="2" class="field resize-y" /></label>
          </div>
        </div>
        <div class="flex items-center justify-end gap-2 border-t border-line px-5 py-3">
          <span v-if="fehler" class="mr-auto text-xs text-accent">{{ fehler }}</span>
          <button type="button" class="btn" @click="emit('zu')">Abbrechen</button>
          <button type="submit" class="btn btn-primary" :disabled="speichert || !!fehler"><Save :size="15" /> {{ d.id ? 'Speichern' : gesamt > 1 ? `${gesamt} anlegen` : 'Anlegen' }}</button>
        </div>
      </form>
    </div>
  </Teleport>
</template>
