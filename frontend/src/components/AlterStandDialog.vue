<script setup>
// Alten Stand eines Bauteils von Hand einfügen: Zeichnung und/oder 3D-Modell aus der Zeit vor CNC One (eigene Ordner,
// übernommene Firma). Der Stand wird vor der aktuellen Revision eingeordnet (api/revision.py) und danach gleich mit dem
// jetzigen Stand verglichen. `jetzt`: { revision, zeichnung, stepDatei } des Bauteils bzw. der Position in der Workbench.
import { ref, computed, onMounted } from 'vue';
import { X, History, FileText, Box, UploadCloud, Loader, GitCompare, CheckCircle2, Info } from '@lucide/vue';
import { call, hochladen } from '../data/api.js';
import { repo } from '../data/repo.js';
import { useUi } from '../stores/ui.js';
import { useWiederholung } from '../stores/wiederholung.js';
import { mitZip } from '../lib/zipUi.js';
import { revisionAusName, revisionVergleichen, altGegenNeu } from '../lib/revision.js';
import RevisionVergleichDialog from './RevisionVergleichDialog.vue';

const props = defineProps({
  bauteilId: { type: String, required: true },
  kundeId: { type: String, default: '' },
  titel: { type: String, default: '' },
  jetzt: { type: Object, default: null },
});
const emit = defineEmits(['schliessen', 'gespeichert']);
const ui = useUi();

const regel = ref(null);
onMounted(async () => { try { regel.value = (await repo.kunden.liste()).find((k) => k.id === props.kundeId)?.revisionRegel ?? null; } catch { /* ohne Regel */ } });

const zeichnung = ref(null); // File
const modell = ref(null);
const revision = ref('');
const gefertigt = ref(true);
const notiz = ref('');
const speichert = ref('');
const ueber = ref(false);
const istZeichnung = (n) => /\.(pdf|tiff?)$/i.test(n);
const istModell = (n) => /\.(step|stp)$/i.test(n);

async function nehmen(liste) {
  const files = await mitZip(liste, ['pdf', 'step', 'stp', 'tif', 'tiff']);
  const z = files.filter((f) => istZeichnung(f.name));
  const m = files.filter((f) => istModell(f.name));
  if (!z.length && !m.length) { if (files.length) ui.toast('Nur PDF, TIF oder STEP', 'warn'); return; }
  if (z.length > 1 || m.length > 1) { ui.toast('Bitte je alten Stand nur eine Zeichnung und ein 3D-Modell. Weitere Stände danach einzeln einfügen.', 'warn'); return; }
  if (z.length) zeichnung.value = z[0];
  if (m.length) modell.value = m[0];
  if (!revision.value) revision.value = revisionAusName((z[0] ?? m[0]).name, regel.value);
}
function gewaehlt(e) { const l = Array.from(e.target.files ?? []); e.target.value = ''; nehmen(l); }
function ablegen(e) { ueber.value = false; nehmen(Array.from(e.dataTransfer?.files ?? [])); }

// Hinweis zur Einordnung: gleicher oder neuerer Index als der jetzige
const hinweis = computed(() => {
  const j = props.jetzt?.revision;
  if (!revision.value.trim() || !j) return '';
  const v = revisionVergleichen(revision.value, j);
  if (v === 0) return `Gleicher Index wie jetzt (Rev. ${j}): wird als ältere Fassung davon abgelegt. So fallen Änderungen ohne neuen Index auf.`;
  if (v === null) return `Rev. ${revision.value} lässt sich nicht mit ${j} vergleichen, der Stand wird direkt vor Rev. ${j} eingeordnet.`;
  if (v > 0) return `Rev. ${revision.value} klingt neuer als die jetzige Rev. ${j}. Bitte prüfen; eingeordnet wird der Stand trotzdem als alter.`;
  return '';
});

const ergebnis = ref(null); // { text, gleich }
const vergleich = ref(null);
const hochgeladen = new Map(); // Datei → Adresse: nach einem Fehler nicht noch einmal hochladen
async function hoch(f) {
  if (!f) return '';
  if (hochgeladen.has(f)) return hochgeladen.get(f);
  const r = await hochladen(f, { doctype: 'Bauteil', docname: props.bauteilId });
  let url = r.file_url;
  if (/\.tiff?$/i.test(f.name)) url = (await call('cnc_one.api.mail.tif_als_pdf', { file_url: url, doctype: 'Bauteil', docname: props.bauteilId })).url;
  hochgeladen.set(f, url);
  return url;
}
async function speichern() {
  if (speichert.value || (!zeichnung.value && !modell.value)) return;
  try {
    speichert.value = 'wird hochgeladen …';
    const z = await hoch(zeichnung.value); // nacheinander, sonst kollidieren die Einträge im Archiv-Protokoll
    const m = await hoch(modell.value);
    speichert.value = 'wird eingeordnet …';
    const r = await call('cnc_one.api.revision.alter_stand_speichern', { bauteil: props.bauteilId, revision: revision.value, zeichnung: z, step_datei: m, gefertigt: gefertigt.value ? 1 : 0, notiz: notiz.value });
    const w = useWiederholung();
    w.vergessen(props.bauteilId);
    w.anfordern(props.bauteilId);
    const stand = r.revisionen.find((x) => x.id === r.zeile);
    // ohne vorgegebenen Vergleichsstand (Stammdaten): die aktuelle Revision des Bauteils
    const v = altGegenNeu({ revision: stand.revision, zeichnung: z ? stand.zeichnung : '', stepDatei: m ? stand.stepDatei : '' }, props.jetzt?.zeichnung || props.jetzt?.stepDatei ? props.jetzt : null);
    emit('gespeichert', r);
    ui.toast(`Alter Stand Rev. ${stand.revision || '–'} am Bauteil abgelegt`, 'ok');
    if (v.alt) vergleich.value = v;
    else ergebnis.value = r.unveraendert ? { gleich: true, text: 'Dieselbe Datei wie der jetzige Stand: seit der letzten Fertigung nichts geändert.' } : v;
  } catch (e) { ui.toast(e.message, 'warn'); } finally { speichert.value = ''; }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="!vergleich" class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-3 backdrop-blur-[2px]" role="dialog" aria-label="Alten Stand einfügen">
      <div class="card flex max-h-[92vh] w-[min(640px,96vw)] flex-col overflow-hidden shadow-2xl">
        <header class="flex items-center gap-3 border-b border-line px-5 py-3">
          <History :size="18" class="shrink-0 text-accent" />
          <div class="min-w-0 flex-1">
            <h2 class="text-base font-semibold">Alten Stand einfügen</h2>
            <p class="text-xs text-mute [overflow-wrap:anywhere]">{{ titel }}<template v-if="jetzt?.revision"> · jetzt Rev. {{ jetzt.revision }}</template></p>
          </div>
          <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen" @click="emit('schliessen')"><X :size="18" /></button>
        </header>

        <div v-if="ergebnis" class="flex items-start gap-3 px-5 py-6 text-sm">
          <CheckCircle2 v-if="ergebnis.gleich" :size="20" class="shrink-0 text-ok" /><Info v-else :size="20" class="shrink-0 text-mute" />
          <div><p class="font-medium">Der alte Stand ist gespeichert.</p><p class="mt-1 text-mute">{{ ergebnis.text }}</p></div>
        </div>
        <div v-else class="min-h-0 flex-1 space-y-4 overflow-auto px-5 py-4 text-sm">
          <label class="block cursor-pointer rounded-xl border-2 border-dashed p-4 text-center transition" :class="ueber ? 'border-accent bg-accent-soft/40' : 'border-line hover:border-mute'"
            @dragover.prevent="ueber = true" @dragleave="ueber = false" @drop.prevent="ablegen">
            <UploadCloud :size="24" class="mx-auto text-mute" />
            <span class="mt-1 block font-medium">Alte Zeichnung und altes 3D-Modell hierher ziehen</span>
            <span class="block text-xs text-mute">PDF, TIF, STEP oder ZIP, eins von beiden genügt</span>
            <input type="file" class="hidden" accept=".pdf,.tif,.tiff,.step,.stp,.zip" multiple @change="gewaehlt" />
          </label>
          <div v-if="zeichnung || modell" class="space-y-1.5">
            <div v-if="zeichnung" class="flex items-center gap-2 rounded-lg bg-surface2 px-3 py-1.5"><FileText :size="15" class="shrink-0 text-accent" /><span class="min-w-0 flex-1 [overflow-wrap:anywhere]">{{ zeichnung.name }}</span><button class="text-mute hover:text-ink" title="Entfernen" @click="zeichnung = null"><X :size="14" /></button></div>
            <div v-if="modell" class="flex items-center gap-2 rounded-lg bg-surface2 px-3 py-1.5"><Box :size="15" class="shrink-0 text-accent" /><span class="min-w-0 flex-1 [overflow-wrap:anywhere]">{{ modell.name }}</span><button class="text-mute hover:text-ink" title="Entfernen" @click="modell = null"><X :size="14" /></button></div>
          </div>
          <div class="grid gap-3 sm:grid-cols-[150px_1fr]">
            <label class="block"><span class="label mb-1 block">Alte Revision</span><input v-model="revision" class="field" placeholder="leer = ohne Index" maxlength="20" /></label>
            <label class="block"><span class="label mb-1 block">Notiz</span><input v-model="notiz" class="field" placeholder="z. B. 2022, 20 Stk, alter Auftrag 4711" maxlength="140" /></label>
          </div>
          <label class="inline-flex cursor-pointer items-center gap-2"><input v-model="gefertigt" type="checkbox" class="h-4 w-4 accent-[var(--accent)]" /> Nach diesem Stand wurde schon gefertigt (Wiederholteil)</label>
          <p v-if="hinweis" class="flex items-start gap-1.5 rounded-xl bg-warn/10 px-3 py-2 text-xs text-warn"><Info :size="14" class="mt-0.5 shrink-0" /> {{ hinweis }}</p>
        </div>

        <footer class="flex items-center gap-3 border-t border-line px-5 py-3">
          <span class="flex-1 text-xs text-mute"><template v-if="speichert"><Loader :size="13" class="mr-1 inline animate-spin" />{{ speichert }}</template><template v-else-if="!ergebnis">Die aktuelle Revision bleibt die aktuelle.</template></span>
          <button class="btn" @click="emit('schliessen')">{{ ergebnis ? 'Schließen' : 'Abbrechen' }}</button>
          <button v-if="!ergebnis" class="btn btn-primary disabled:cursor-not-allowed disabled:opacity-40" :disabled="!!speichert || (!zeichnung && !modell)" @click="speichern"><GitCompare :size="15" /> Speichern und vergleichen</button>
        </footer>
      </div>
    </div>
  </Teleport>
  <RevisionVergleichDialog v-if="vergleich" :kunde-id="kundeId" :titel="titel" :alt="vergleich.alt" :neu="vergleich.neu" @schliessen="emit('schliessen')" />
</template>
