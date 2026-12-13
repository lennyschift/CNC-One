<script setup>
// Prüfplan eines Bauteils in einer Revision: Balloons auf der Zeichnung und die Merkmale dazu. Rahmen über ein Maß ziehen
// liest den Text der Zeichnung (nur im Browser, nichts geht nach außen) und schlägt Merkmal und Toleranz vor; nie still,
// immer erst nach „Übernehmen“. Speichert automatisch. Freigegeben wird mit Namen und Datum; jede Änderung danach setzt
// den Plan zurück auf Entwurf.
import { ref, reactive, computed, watch, onMounted, onBeforeUnmount } from 'vue';
import { useRoute, RouterLink } from 'vue-router';
import { ArrowLeft, ScanText, CircleDot, Undo2, ListOrdered, FileDown, ShieldCheck, Trash2, Loader, Check, X, AlertTriangle, Copy, RefreshCw, FileUp } from '@lucide/vue';
import PlanZeichnung from '../components/pruefplan/PlanZeichnung.vue';
import MerkmalFormular from '../components/pruefplan/MerkmalFormular.vue';
import { call, hochladen } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import { useQs } from '../stores/qs.js';
import { extractTextInRect, detectDominantRotationDeg } from '../lib/pruefplan/textExtraction';
import { captureSnippetDataUrl } from '../lib/pruefplan/snippet';
import { parseDimensionText } from '../lib/pruefplan/toleranceParser';
import { vorschlagAus } from '../lib/pruefplan/merkmal';
import { toleranzText, fehltText, KLASSEN, KLASSE_TEXT } from '../lib/pruefplan/toleranz';
import { herunterladen, neuerKey } from '../lib/pruefplan/datei.js';

const route = useRoute();
const ui = useUi();
const qs = useQs();
const bauteil = computed(() => route.params.bauteil);
const revision = computed(() => String(route.query.rev ?? ''));

const laedt = ref(true);
const plan = ref(null); // Kopf vom Server
const leer = ref(null); // { zeichnung, andere } wenn es noch keinen Plan gibt
const daten = reactive({ allgKlasse: 'm', stil: { radiusMm: 4, schrift: 10, farbe: '#dc2626' }, notiz: '', merkmale: [] });
const modus = ref('rahmen');
const auswahl = ref('');
const vorschlag = ref(null); // { m, liest }
const zeichnung = ref(null);
const listeEl = ref(null);
const editorEl = ref(null);
const speichern = ref(''); // '' | 'laeuft' | 'ok' | 'fehler'
const verlauf = [];
let bereit = false;
let timer = 0;

const gewaehlt = computed(() => daten.merkmale.find((m) => m.key === auswahl.value) || null);
const sortiert = computed(() => [...daten.merkmale].sort((a, b) => a.nr - b.nr));
const naechsteNr = () => daten.merkmale.reduce((n, m) => Math.max(n, m.nr), 0) + 1;
const offeneHinweise = computed(() => daten.merkmale.filter((m) => fehltText(m, daten.allgKlasse) && m.toleranz !== 'keine').length);

function uebernehmenVomServer(p) {
  bereit = false;
  plan.value = p;
  daten.allgKlasse = p.allgKlasse;
  daten.stil = { ...p.stil };
  daten.notiz = p.notiz;
  daten.merkmale = p.merkmale.map((m) => ({ ...m }));
  setTimeout(() => { bereit = true; }, 0);
}

async function laden() {
  laedt.value = true;
  try {
    const r = await call('cnc_one.api.pruefplan.plan_fuer', { bauteil: bauteil.value, revision: revision.value });
    if (r.plan) { leer.value = null; uebernehmenVomServer(r.plan); } else { plan.value = null; leer.value = r; }
  } catch (e) {
    ui.toast(e.message, 'warn');
  } finally {
    laedt.value = false;
  }
}

// Noch keine Zeichnung zu dieser Revision: PDF hier hochladen, ans Bauteil hängen, dann geht es mit dem Prüfplan weiter
const laedtHoch = ref(false);
async function zeichnungHochladen(e) {
  const datei = e.target.files?.[0];
  e.target.value = '';
  if (!datei) return;
  if (!/\.pdf$/i.test(datei.name)) { ui.toast('Bitte eine Zeichnung als PDF wählen.', 'warn'); return; }
  laedtHoch.value = true;
  try {
    const f = await hochladen(datei, { doctype: 'Bauteil', docname: bauteil.value });
    leer.value = await call('cnc_one.api.pruefplan.zeichnung_hinterlegen', { bauteil: bauteil.value, revision: revision.value, url: f.file_url });
    ui.toast('Zeichnung am Bauteil hinterlegt.');
  } catch (err) { ui.toast(err.message, 'warn'); } finally { laedtHoch.value = false; }
}

async function anlegen(von = null) {
  try {
    const r = await call('cnc_one.api.pruefplan.plan_anlegen', { bauteil: bauteil.value, revision: revision.value, uebernehmen_von: von });
    leer.value = null;
    uebernehmenVomServer(r.plan);
  } catch (e) { ui.toast(e.message, 'warn'); }
}

// ---- Speichern (automatisch, kurz nach der letzten Änderung)
function merken() {
  verlauf.push(JSON.stringify(daten.merkmale));
  if (verlauf.length > 40) verlauf.shift();
}
function rueckgaengig() {
  const s = verlauf.pop();
  if (s) daten.merkmale = JSON.parse(s);
}
watch(daten, () => {
  if (!bereit || !plan.value) return;
  clearTimeout(timer);
  speichern.value = 'laeuft';
  timer = setTimeout(sichern, 700);
}, { deep: true });
async function sichern() {
  if (!plan.value) return;
  try {
    const r = await call('cnc_one.api.pruefplan.plan_speichern', {
      id: plan.value.id,
      daten: { allgKlasse: daten.allgKlasse, stil: daten.stil, notiz: daten.notiz, merkmale: daten.merkmale.map(({ ausschnittDaten, ...m }) => m) },
    });
    plan.value = { ...r.plan, merkmale: undefined };
    speichern.value = 'ok';
  } catch (e) {
    speichern.value = 'fehler';
    ui.toast(`Nicht gespeichert: ${e.message}`, 'warn');
  }
}
onBeforeUnmount(() => { if (speichern.value === 'laeuft') { clearTimeout(timer); sichern(); } });

// ---- Zeichnung
function leeresMerkmal(seite, x, y) {
  return { key: neuerKey(), nr: naechsteNr(), seite, x, y, art: 'Länge', bezeichnung: '', nenn: null, nennText: '', toleranz: 'allgemein', oben: null, unten: null, passung: '', schenkel: null, einheit: 'mm', pruefung: 'messen', gewinde: '', anzahl: 0, gelesen: '', ausschnitt: '', imBericht: false, pruefmittelart: '', hinweis: '' };
}
function setzen({ seite, x, y }) {
  merken();
  const m = leeresMerkmal(seite, x, y);
  daten.merkmale.push(m);
  auswahl.value = m.key;
}
async function rahmen({ seite, rect, anker, page }) {
  vorschlag.value = { liest: true };
  try {
    const [text, drehung] = await Promise.all([extractTextInRect(page, rect), detectDominantRotationDeg(page, rect).catch(() => 0)]);
    const bild = await captureSnippetDataUrl(page, rect, drehung).catch(() => null);
    const v = vorschlagAus(text ? parseDimensionText(text) : null, text);
    const { hinweise, referenz, fasenwinkel, ...rest } = v;
    vorschlag.value = { hinweise, m: { ...leeresMerkmal(seite, anker.x, anker.y), ...rest, gelesen: text, ausschnittDaten: bild } };
  } catch (e) {
    vorschlag.value = null;
    ui.toast(`Konnte den Bereich nicht lesen: ${e.message}`, 'warn');
  }
}
async function uebernehmen() {
  const m = vorschlag.value?.m;
  if (!m) return;
  if (m.ausschnittDaten) {
    try {
      m.ausschnitt = (await call('cnc_one.api.pruefplan.ausschnitt_hochladen', { id: plan.value.id, inhalt: m.ausschnittDaten })).url;
    } catch (e) { ui.toast(`Ausschnitt nicht gespeichert: ${e.message}`, 'warn'); m.imBericht = false; }
  }
  merken();
  m.nr = naechsteNr();
  daten.merkmale.push(m);
  auswahl.value = m.key;
  vorschlag.value = null;
}
let gezogen = '';
function verschieben(key, x, y) {
  const m = daten.merkmale.find((z) => z.key === key);
  if (!m) return;
  if (gezogen !== key) { merken(); gezogen = key; }
  m.x = x;
  m.y = y;
}
function waehlen(key) {
  auswahl.value = key;
  gezogen = '';
}
function zeigen(m) {
  auswahl.value = m.key;
  zeichnung.value?.zeigen(m);
}
function loeschen(m) {
  merken();
  daten.merkmale = daten.merkmale.filter((z) => z.key !== m.key);
  if (auswahl.value === m.key) auswahl.value = '';
}
function nummernNeu() {
  merken();
  sortiert.value.forEach((m, i) => { m.nr = i + 1; });
}

// ---- Freigabe, Ausgabe
const freigebend = ref(false);
async function freigeben() {
  clearTimeout(timer);
  await sichern();
  freigebend.value = true;
  try {
    const r = await call('cnc_one.api.pruefplan.plan_freigeben', { id: plan.value.id });
    plan.value = { ...r.plan, merkmale: undefined };
    ui.toast('Prüfplan freigegeben', 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); } finally { freigebend.value = false; }
}
async function zeichnungLaden() {
  try { herunterladen(await call('cnc_one.api.pruefbericht.plan_zeichnung', { id: plan.value.id })); } catch (e) { ui.toast(e.message, 'warn'); }
}
async function neueZeichnung() {
  try { uebernehmenVomServer((await call('cnc_one.api.pruefplan.plan_zeichnung_aktualisieren', { id: plan.value.id })).plan); } catch (e) { ui.toast(e.message, 'warn'); }
}

function taste(e) {
  if (e.target.closest('input, textarea, select')) return;
  if ((e.ctrlKey || e.metaKey) && e.key === 'z') { e.preventDefault(); rueckgaengig(); }
  else if (e.key === 'Delete' && gewaehlt.value) loeschen(gewaehlt.value);
  else if (e.key === 'Escape') { vorschlag.value = null; auswahl.value = ''; }
  else if (e.key === 'r') modus.value = 'rahmen';
  else if (e.key === 'b') modus.value = 'balloon';
}
onMounted(() => { laden(); if (!qs.geladen) qs.laden(); window.addEventListener('keydown', taste); });
onBeforeUnmount(() => window.removeEventListener('keydown', taste));
watch(() => [route.params.bauteil, route.query.rev], laden);
// neuer Vorschlag oder anderes Merkmal: Bearbeiten wieder von oben zeigen (Übernehmen und Ausschnitt stehen oben)
watch(() => [vorschlag.value?.m, auswahl.value], () => { if (editorEl.value) editorEl.value.scrollTop = 0; });
watch(auswahl, (k) => { if (k) setTimeout(() => listeEl.value?.querySelector(`[data-key="${k}"]`)?.scrollIntoView({ block: 'nearest' }), 0); });
</script>

<template>
  <div class="flex h-[calc(100vh-7.5rem)] min-h-[520px] flex-col gap-3">
    <!-- Kopf -->
    <div class="flex flex-wrap items-center gap-2">
      <RouterLink to="/stammdaten/bauteile" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Zurück"><ArrowLeft :size="18" /></RouterLink>
      <div class="mr-auto min-w-0">
        <h1 class="text-lg font-semibold">Prüfplan {{ plan?.teilenummer || '' }}<span v-if="revision" class="font-normal text-mute"> · Revision {{ revision }}</span></h1>
        <p v-if="plan" class="text-xs text-mute">{{ plan.name }} · {{ plan.kundeName }} · {{ daten.merkmale.length }} Merkmale<template v-if="plan.laeufe"> · {{ plan.laeufe }} Prüfläufe</template></p>
      </div>
      <template v-if="plan">
        <span class="text-xs" :class="speichern === 'fehler' ? 'text-accent' : 'text-mute'">
          <Loader v-if="speichern === 'laeuft'" :size="12" class="mr-1 inline animate-spin" />{{ speichern === 'laeuft' ? 'speichert …' : speichern === 'ok' ? 'gespeichert' : speichern === 'fehler' ? 'nicht gespeichert' : '' }}
        </span>
        <div class="flex overflow-hidden rounded-lg border border-line text-sm">
          <button class="flex items-center gap-1.5 px-3 py-1.5" :class="modus === 'rahmen' ? 'bg-accent text-white' : 'hover:bg-surface2'" title="Rahmen über ein Maß ziehen (R)" @click="modus = 'rahmen'"><ScanText :size="15" /> Maß lesen</button>
          <button class="flex items-center gap-1.5 border-l border-line px-3 py-1.5" :class="modus === 'balloon' ? 'bg-accent text-white' : 'hover:bg-surface2'" title="Balloon von Hand setzen (B)" @click="modus = 'balloon'"><CircleDot :size="15" /> Balloon setzen</button>
        </div>
        <button class="btn !px-2.5" title="Rückgängig (Strg + Z)" @click="rueckgaengig"><Undo2 :size="15" /></button>
        <button class="btn !px-2.5" title="Lücken in der Nummerierung schließen" @click="nummernNeu"><ListOrdered :size="15" /></button>
        <label class="flex items-center gap-1.5 text-sm"><span class="text-mute">ISO 2768-</span>
          <select v-model="daten.allgKlasse" class="field !w-auto !py-1"><option v-for="k in KLASSEN" :key="k" :value="k">{{ k }} ({{ KLASSE_TEXT[k] }})</option></select>
        </label>
        <button class="btn" title="Zeichnung mit Balloons als PDF (zum Ausdrucken für die Messung)" @click="zeichnungLaden"><FileDown :size="15" /> Zeichnung</button>
        <span v-if="plan.status === 'Freigegeben'" class="inline-flex items-center gap-1.5 rounded-full bg-ok/15 px-3 py-1 text-sm font-medium text-ok" :title="`am ${plan.freigegebenAm.slice(0, 16)}`"><ShieldCheck :size="15" /> freigegeben von {{ plan.freigegebenVon }}</span>
        <button v-else class="btn btn-primary" :disabled="freigebend || !daten.merkmale.length" @click="freigeben"><ShieldCheck :size="15" /> Freigeben</button>
      </template>
    </div>

    <div v-if="laedt" class="card grid flex-1 place-items-center text-sm text-mute"><span class="flex items-center gap-2"><Loader :size="16" class="animate-spin" /> Lädt …</span></div>

    <!-- Noch kein Plan -->
    <div v-else-if="leer" class="card mx-auto w-full max-w-xl p-6">
      <h2 class="text-base font-semibold">Noch kein Prüfplan für diese Revision</h2>
      <template v-if="!leer.zeichnung">
        <p class="mt-2 flex items-center gap-2 text-sm text-warn"><AlertTriangle :size="15" /> Zu {{ revision ? `Revision ${revision}` : 'diesem Bauteil' }} gibt es noch keine Zeichnung.</p>
        <p class="mt-1 text-sm text-mute">Lade die Zeichnung (PDF) hier hoch. Sie wird am Bauteil hinterlegt, danach legst du den Prüfplan an und setzt die Balloons.</p>
        <label class="btn btn-primary mt-4 cursor-pointer" :class="laedtHoch ? 'pointer-events-none opacity-60' : ''">
          <Loader v-if="laedtHoch" :size="15" class="animate-spin" /><FileUp v-else :size="15" /> Zeichnung (PDF) hochladen
          <input type="file" accept=".pdf,application/pdf" class="hidden" @change="zeichnungHochladen" />
        </label>
      </template>
      <template v-else>
        <p class="mt-1 text-sm text-mute">Der Prüfplan hält die Balloons und Merkmale fest. Bei Wiederholteilen ist er dann schon da, es wird nur noch gemessen.</p>
        <button class="btn btn-primary mt-4" @click="anlegen()">Neuen Prüfplan anlegen</button>
        <div v-if="leer.andere.length" class="mt-5">
          <p class="label mb-2">Oder aus einer anderen Revision übernehmen (Lage der Balloons danach prüfen):</p>
          <button v-for="a in leer.andere" :key="a.id" class="btn mb-2 mr-2" @click="anlegen(a.id)"><Copy :size="14" /> Revision {{ a.revision || '–' }} · {{ a.merkmale }} Merkmale · {{ a.status }}</button>
        </div>
      </template>
    </div>

    <!-- Plan -->
    <div v-else-if="plan" class="grid min-h-0 flex-1 gap-3 lg:grid-cols-[minmax(0,1fr)_440px]">
      <div class="card min-h-[420px] overflow-hidden">
        <PlanZeichnung ref="zeichnung" :url="plan.zeichnung" :merkmale="daten.merkmale" :stil="daten.stil" :auswahl="auswahl" :modus="modus" verschiebbar
          @setzen="setzen" @rahmen="rahmen" @waehlen="waehlen" @verschieben="verschieben" />
      </div>

      <aside class="grid min-h-0 grid-rows-[minmax(0,1fr)_minmax(170px,35%)] gap-3">
        <!-- Bearbeiten -->
        <div ref="editorEl" class="flex min-h-0 flex-col gap-3 overflow-y-auto">
          <p v-if="plan.zeichnungNeu" class="flex flex-wrap items-center gap-2 rounded-xl bg-warn/15 px-3 py-2 text-sm text-warn">
            <AlertTriangle :size="15" /> Die Zeichnung dieser Revision wurde ersetzt.
            <button class="btn ml-auto !py-1 text-xs" @click="neueZeichnung"><RefreshCw :size="13" /> Neue Zeichnung nehmen</button>
          </p>

          <!-- Vorschlag nach dem Rahmen -->
          <section v-if="vorschlag" class="card border-accent/40 p-4 ring-2 ring-accent/20">
            <div class="mb-2 flex items-center gap-2"><ScanText :size="16" class="text-accent" /><h2 class="font-semibold">Maß übernehmen</h2>
              <span class="ml-auto flex gap-2">
                <button class="btn !py-1" title="Abbrechen (Esc)" @click="vorschlag = null"><X :size="14" /> Abbrechen</button>
                <button class="btn btn-primary !py-1" :disabled="vorschlag.liest" @click="uebernehmen"><Check :size="14" /> Übernehmen</button>
              </span>
            </div>
            <p v-if="vorschlag.liest" class="flex items-center gap-2 text-sm text-mute"><Loader :size="14" class="animate-spin" /> Liest die Zeichnung …</p>
            <template v-else>
              <ul v-if="vorschlag.hinweise.length" class="mb-2 space-y-1 text-xs text-warn"><li v-for="(h, i) in vorschlag.hinweise" :key="i" class="flex gap-1.5"><AlertTriangle :size="12" class="mt-0.5 shrink-0" />{{ h }}</li></ul>
              <MerkmalFormular :m="vorschlag.m" :klasse="daten.allgKlasse" :arten="qs.arten" kompakt />
              <p class="mt-2 text-xs text-mute">Vorschlag aus dem Text der Zeichnung – bitte prüfen, besonders Ø, Toleranz und Passung.</p>
            </template>
          </section>

          <!-- Gewähltes Merkmal -->
          <section v-else-if="gewaehlt" class="card p-4">
            <div class="mb-2 flex items-center gap-2">
              <span class="grid h-7 min-w-7 place-items-center rounded-full border-2 border-accent px-1 text-sm font-bold text-accent">{{ gewaehlt.nr }}</span>
              <h2 class="font-semibold">Merkmal</h2>
              <label class="ml-2 flex items-center gap-1 text-xs text-mute">Nr. <input v-model.number="gewaehlt.nr" type="number" min="1" class="field !w-16 !py-0.5" /></label>
              <button class="ml-auto grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-accent-soft hover:text-accent" title="Merkmal löschen (Entf)" @click="loeschen(gewaehlt)"><Trash2 :size="15" /></button>
            </div>
            <MerkmalFormular :key="gewaehlt.key" :m="gewaehlt" :klasse="daten.allgKlasse" :arten="qs.arten" kompakt />
          </section>
          <p v-else class="rounded-xl border border-dashed border-line px-4 py-3 text-sm text-mute">
            {{ modus === 'rahmen' ? 'Rahmen um ein Maß auf der Zeichnung ziehen – der Text wird gelesen und als Merkmal vorgeschlagen.' : 'In die Zeichnung klicken, um einen Balloon zu setzen.' }}
            Balloons lassen sich ziehen. Zum Verschieben der Ansicht die rechte Maustaste nehmen.
          </p>

          <label class="block"><span class="label mb-1 block">Notiz zum Prüfplan</span><textarea v-model="daten.notiz" rows="2" maxlength="2000" class="field resize-y" /></label>
        </div>

        <!-- Liste unten: immer sichtbar, rollt für sich; das Bearbeiten steht oben -->
        <section class="card flex min-h-0 flex-col overflow-hidden">
          <div class="flex items-center gap-2 border-b border-line px-4 py-2 text-sm"><span class="font-semibold">Merkmale</span><span class="text-xs text-mute">{{ sortiert.length }}</span>
            <span v-if="offeneHinweise" class="ml-auto flex items-center gap-1 text-xs text-warn"><AlertTriangle :size="12" /> {{ offeneHinweise }} ohne Grenzen</span>
          </div>
          <div ref="listeEl" class="min-h-0 flex-1 overflow-y-auto">
            <p v-if="!sortiert.length" class="px-4 py-6 text-center text-sm text-mute">Noch keine Merkmale – Rahmen über ein Maß ziehen.</p>
            <button v-for="m in sortiert" :key="m.key" :data-key="m.key" class="flex w-full items-start gap-2.5 border-b border-line px-3 py-1.5 text-left text-sm last:border-0 hover:bg-surface2" :class="auswahl === m.key ? 'bg-accent-soft/70' : ''" @click="zeigen(m)">
              <span class="mt-0.5 grid h-6 min-w-6 place-items-center rounded-full border-2 border-accent px-1 text-xs font-bold text-accent">{{ m.nr }}</span>
              <span class="min-w-0 flex-1">
                <span class="flex flex-wrap items-baseline gap-x-2"><span class="font-medium [overflow-wrap:anywhere]">{{ m.nennText || m.bezeichnung || '(ohne Maß)' }}</span><span class="text-xs text-mute">{{ m.art }}</span></span>
                <span class="block text-xs text-mute [overflow-wrap:anywhere]">{{ toleranzText(m, daten.allgKlasse) }}<template v-if="m.bezeichnung && m.bezeichnung !== m.nennText"> · {{ m.bezeichnung }}</template></span>
                <span v-if="fehltText(m, daten.allgKlasse) && m.toleranz !== 'keine'" class="block text-xs text-warn">{{ fehltText(m, daten.allgKlasse) }}</span>
              </span>
            </button>
          </div>
        </section>
      </aside>
    </div>
  </div>
</template>
