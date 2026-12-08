<script setup>
// Vergleich von Hand auslösen, auch wenn keine neue Revision erkannt wurde: zwei beliebige Fassungen wählen
// (Revisionen dieses Bauteils, Dateien aus dem Angebot, ein anderes Bauteil per Suche oder eine Datei vom PC)
// und dann im Revisionsvergleich öffnen (Zeichnung farbig, 3D geometrisch).
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue';
import { X, GitCompare, ArrowLeftRight, FileText, Box, Search, Upload, Loader } from '@lucide/vue';
import { call } from '../data/api.js';
import RevisionVergleichDialog from './RevisionVergleichDialog.vue';

const props = defineProps({
  kundeId: { type: String, default: '' },
  titel: { type: String, default: '' },
  bauteilId: { type: String, default: '' }, // dessen Revisionen stehen oben
  neu: { type: Object, default: null }, // vorbelegt: { titel, revision, zeichnung, stepDatei }
  alt: { type: Object, default: null },
  weitere: { type: Array, default: () => [] }, // weitere Quellen, z. B. Dateien der anderen Bauteile im Angebot
});
const emit = defineEmits(['schliessen']);

const seiten = ref({ alt: props.alt ? { ...props.alt } : null, neu: props.neu ? { ...props.neu } : null });
const aktiv = ref(props.neu && !props.alt ? 'alt' : 'neu');
if (!props.neu && !props.alt) aktiv.value = 'alt';

const quelleTitel = (b, r) => [b.teilenummer || b.name, `Rev. ${r.revision || '–'}`].filter(Boolean).join(' · ');
const eigene = ref([]);
const laedt = ref(false);
onMounted(async () => {
  if (!props.bauteilId) return;
  laedt.value = true;
  try {
    const [b] = await call('cnc_one.api.revision.quellen', { bauteil: props.bauteilId });
    eigene.value = (b?.revisionen ?? []).map((r) => ({ ...r, titel: quelleTitel(b, r), datum: r.datum }));
    // nichts vorbelegt: die aktuelle Revision ist „Nachher“, gewählt wird die Vergleichsfassung
    const akt = eigene.value.find((r) => r.aktuell) ?? eigene.value[0];
    if (akt && !seiten.value.neu && !seiten.value.alt) { seiten.value.neu = { titel: akt.titel, revision: akt.revision, zeichnung: akt.zeichnung, stepDatei: akt.stepDatei }; aktiv.value = 'alt'; }
  } catch { /* ohne Revisionen: andere Quellen bleiben */ } finally { laedt.value = false; }
});

// ---- anderes Bauteil suchen
const suche = ref('');
const treffer = ref([]);
const sucht = ref(false);
let uhr = null;
watch(suche, (q) => {
  clearTimeout(uhr);
  if (q.trim().length < 2) { treffer.value = []; return; }
  uhr = setTimeout(async () => {
    sucht.value = true;
    try { treffer.value = await call('cnc_one.api.revision.quellen', { suche: q.trim() }); } catch { treffer.value = []; } finally { sucht.value = false; }
  }, 250);
});

// ---- Datei vom PC (bleibt nur im Browser)
const blobs = [];
onBeforeUnmount(() => blobs.forEach((u) => URL.revokeObjectURL(u)));
const istStep = (n) => /\.(step|stp)$/i.test(n);
function vomPc(e) {
  const files = Array.from(e.target.files ?? []);
  e.target.value = '';
  const ziel = seiten.value[aktiv.value]?.pc ? { ...seiten.value[aktiv.value] } : { titel: '', revision: '', zeichnung: '', stepDatei: '', pc: true };
  for (const f of files) {
    if (!istStep(f.name) && !/\.pdf$/i.test(f.name)) continue;
    const url = URL.createObjectURL(f);
    blobs.push(url);
    if (istStep(f.name)) ziel.stepDatei = url; else ziel.zeichnung = url;
    ziel.titel = [ziel.titel, f.name].filter(Boolean).join(' + ');
  }
  if (ziel.zeichnung || ziel.stepDatei) waehlen(ziel);
}

function waehlen(q) {
  seiten.value[aktiv.value] = { titel: q.titel, revision: q.revision || '', zeichnung: q.zeichnung || '', stepDatei: q.stepDatei || '', pc: !!q.pc };
  if (!seiten.value[aktiv.value === 'alt' ? 'neu' : 'alt']) aktiv.value = aktiv.value === 'alt' ? 'neu' : 'alt';
}
function tauschen() { seiten.value = { alt: seiten.value.neu, neu: seiten.value.alt }; }
const gleich = (a, b) => a && b && a.zeichnung === b.zeichnung && a.stepDatei === b.stepDatei;
const istGewaehlt = (q) => gleich(seiten.value.alt, q) ? 'alt' : gleich(seiten.value.neu, q) ? 'neu' : '';

const paar = computed(() => {
  const { alt, neu } = seiten.value;
  if (!alt || !neu) return null;
  const z = !!(alt.zeichnung && neu.zeichnung && alt.zeichnung !== neu.zeichnung);
  const m = !!(alt.stepDatei && neu.stepDatei && alt.stepDatei !== neu.stepDatei);
  return { z, m };
});
const hinweis = computed(() => {
  const { alt, neu } = seiten.value;
  if (!alt || !neu) return 'Beide Seiten wählen.';
  if (gleich(alt, neu)) return 'Beide Seiten sind dieselben Dateien.';
  if (!paar.value.z && !paar.value.m) return 'Es braucht auf beiden Seiten eine Zeichnung oder auf beiden ein 3D-Modell (und sie müssen verschieden sein).';
  const nur = !paar.value.z ? 'nur 3D-Modell' : !paar.value.m ? 'nur Zeichnung' : 'Zeichnung und 3D-Modell';
  return `Verglichen wird: ${nur}.`;
});
const offen = ref(null);
function vergleichen() {
  const { alt, neu } = seiten.value;
  offen.value = {
    alt: { titel: alt.titel, revision: alt.revision, zeichnung: paar.value.z ? alt.zeichnung : '', stepDatei: paar.value.m ? alt.stepDatei : '' },
    neu: { titel: neu.titel, revision: neu.revision, zeichnung: paar.value.z ? neu.zeichnung : '', stepDatei: paar.value.m ? neu.stepDatei : '' },
  };
}
const datum = (d) => (d ? new Date(String(d).replace(' ', 'T')).toLocaleDateString('de-DE') : '');
const SEITE = { alt: { name: 'Vorher', farbe: 'text-[#dc2626]', rand: 'border-[#dc2626]' }, neu: { name: 'Nachher', farbe: 'text-[#16a34a]', rand: 'border-[#16a34a]' } };
</script>

<template>
  <Teleport to="body">
    <div v-if="!offen" class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-3 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <div class="card flex max-h-[92vh] w-[min(980px,96vw)] flex-col overflow-hidden shadow-2xl">
        <header class="flex items-center gap-3 border-b border-line px-5 py-3">
          <GitCompare :size="18" class="text-accent" />
          <div class="min-w-0 flex-1">
            <h2 class="text-base font-semibold">Vergleichen{{ titel ? ` · ${titel}` : '' }}</h2>
            <p class="text-xs text-mute">Zwei beliebige Fassungen wählen: Seite anklicken, dann unten eine Quelle.</p>
          </div>
          <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
        </header>

        <div class="grid grid-cols-[1fr_auto_1fr] items-stretch gap-2 border-b border-line px-5 py-3">
          <template v-for="(s, i) in ['alt', 'neu']" :key="s">
            <button class="rounded-xl border-2 px-3 py-2 text-left text-sm transition" :class="aktiv === s ? SEITE[s].rand + ' bg-surface2/60' : 'border-line hover:border-mute'" @click="aktiv = s">
              <div class="text-xs font-semibold" :class="SEITE[s].farbe">{{ SEITE[s].name }} ({{ s === 'alt' ? 'rot' : 'grün' }}){{ aktiv === s ? ' · wird gewählt' : '' }}</div>
              <template v-if="seiten[s]">
                <div class="mt-0.5 font-medium [overflow-wrap:anywhere]">{{ seiten[s].titel || `Rev. ${seiten[s].revision || '–'}` }}</div>
                <div class="mt-0.5 flex gap-3 text-xs text-mute">
                  <span v-if="seiten[s].zeichnung" class="inline-flex items-center gap-1"><FileText :size="12" /> Zeichnung</span>
                  <span v-if="seiten[s].stepDatei" class="inline-flex items-center gap-1"><Box :size="12" /> 3D-Modell</span>
                </div>
              </template>
              <div v-else class="mt-0.5 text-mute">noch nichts gewählt</div>
            </button>
            <button v-if="i === 0" class="self-center rounded-lg p-2 text-mute hover:bg-surface2 hover:text-ink" title="Seiten tauschen" @click="tauschen"><ArrowLeftRight :size="18" /></button>
          </template>
        </div>

        <div class="min-h-0 flex-1 space-y-4 overflow-auto px-5 py-4 text-sm">
          <section v-if="bauteilId">
            <div class="label mb-1.5">Revisionen dieses Bauteils</div>
            <p v-if="laedt" class="inline-flex items-center gap-2 text-xs text-mute"><Loader :size="13" class="animate-spin" /> wird geladen …</p>
            <p v-else-if="!eigene.length" class="text-xs text-mute">Am Bauteil sind noch keine Dateien gespeichert.</p>
            <div class="flex flex-wrap gap-2">
              <button v-for="(q, i) in eigene" :key="i" class="rounded-xl border px-3 py-1.5 text-left hover:border-accent" :class="istGewaehlt(q) ? SEITE[istGewaehlt(q)].rand : 'border-line'" @click="waehlen(q)">
                <div class="font-medium">Rev. {{ q.revision || '–' }}<span v-if="q.aktuell" class="ml-1 text-xs font-normal text-accent">aktuell</span><span v-else-if="q.aeltereFassung" class="ml-1 text-xs font-normal text-mute">ältere Fassung</span></div>
                <div class="flex gap-2 text-xs text-mute"><span v-if="q.datum">{{ datum(q.datum) }}</span><FileText v-if="q.zeichnung" :size="12" /><Box v-if="q.stepDatei" :size="12" /></div>
              </button>
            </div>
          </section>

          <section v-if="weitere.length">
            <div class="label mb-1.5">In diesem Angebot</div>
            <div class="flex flex-wrap gap-2">
              <button v-for="(q, i) in weitere" :key="i" class="max-w-[300px] rounded-xl border px-3 py-1.5 text-left hover:border-accent" :class="istGewaehlt(q) ? SEITE[istGewaehlt(q)].rand : 'border-line'" @click="waehlen(q)">
                <div class="font-medium [overflow-wrap:anywhere]">{{ q.titel }}</div>
                <div class="flex gap-2 text-xs text-mute"><span v-if="q.revision">Rev. {{ q.revision }}</span><FileText v-if="q.zeichnung" :size="12" /><Box v-if="q.stepDatei" :size="12" /></div>
              </button>
            </div>
          </section>

          <section>
            <div class="label mb-1.5">Anderes Bauteil</div>
            <label class="relative block max-w-md">
              <Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
              <input v-model="suche" class="field !pl-9" placeholder="Teilenummer, Bezeichnung oder Zeichnungsnummer …" />
              <Loader v-if="sucht" :size="14" class="absolute right-3 top-1/2 -translate-y-1/2 animate-spin text-mute" />
            </label>
            <div v-for="b in treffer" :key="b.id" class="mt-2 flex flex-wrap items-center gap-2">
              <span class="min-w-[200px] text-xs"><span class="font-medium">{{ b.teilenummer }}</span> <span class="text-mute">{{ b.name }}</span></span>
              <span v-if="!b.revisionen.length" class="text-xs text-mute">keine Dateien</span>
              <button v-for="(r, i) in b.revisionen" :key="i" class="rounded-lg border px-2 py-0.5 text-xs hover:border-accent" :class="istGewaehlt(r) ? SEITE[istGewaehlt(r)].rand : 'border-line'" @click="waehlen({ ...r, titel: quelleTitel(b, r) })">
                Rev. {{ r.revision || '–' }} <FileText v-if="r.zeichnung" :size="11" class="inline" /><Box v-if="r.stepDatei" :size="11" class="inline" />
              </button>
            </div>
            <p v-if="suche.trim().length >= 2 && !sucht && !treffer.length" class="mt-1 text-xs text-mute">Nichts gefunden.</p>
          </section>

          <section>
            <div class="label mb-1.5">Datei vom PC</div>
            <label class="btn inline-flex cursor-pointer items-center gap-1.5 !py-1 text-sm">
              <Upload :size="14" /> PDF oder STEP wählen …
              <input type="file" class="hidden" accept=".pdf,.step,.stp" multiple @change="vomPc" />
            </label>
            <span class="ml-2 text-xs text-mute">kommt auf die Seite „{{ SEITE[aktiv].name }}“, wird nicht gespeichert</span>
          </section>
        </div>

        <footer class="flex items-center gap-3 border-t border-line px-5 py-3">
          <span class="flex-1 text-xs" :class="paar && (paar.z || paar.m) && !gleich(seiten.alt, seiten.neu) ? 'text-mute' : 'text-warn'">{{ hinweis }}</span>
          <button class="btn" @click="emit('schliessen')">Abbrechen</button>
          <button class="btn btn-primary disabled:cursor-not-allowed disabled:opacity-40" :disabled="!paar || (!paar.z && !paar.m)" @click="vergleichen"><GitCompare :size="15" /> Vergleichen</button>
        </footer>
      </div>
    </div>
  </Teleport>
  <RevisionVergleichDialog v-if="offen" :kunde-id="kundeId" :titel="titel" :alt="offen.alt" :neu="offen.neu" @schliessen="offen = null" />
</template>
