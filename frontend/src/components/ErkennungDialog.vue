<script setup>
// Zeichnungserkennung ansehen und anlernen – aufgebaut wie der Schwärz-Editor. Links die Zeichnung mit allen gefundenen
// Werten (farbig, mit Feldname). Rechts: was je Feld gefunden wurde und von welcher Regel; „Anlernen“: Feld wählen, den
// Wert in der Zeichnung anklicken oder einrahmen, einen der vorgeschlagenen Regeln wählen (jede zeigt, was sie hier findet)
// und für den Kunden speichern. Dazu die Regeln des Kunden und der Standard zum Bearbeiten, mit sofortiger Probe.
import { ref, computed, onMounted, onBeforeUnmount, nextTick, markRaw, watch } from 'vue';
import { useEventListener } from '@vueuse/core';
import { X, ScanText, GraduationCap, Loader, ZoomIn, ZoomOut, Maximize, Check, Save, RotateCcw, MousePointerClick, Info, AlertTriangle } from '@lucide/vue';
import FeldRegelnEditor from './FeldRegelnEditor.vue';
import { call } from '../data/api.js';
import { benutzer } from '../data/repo.js';
import { useUi } from '../stores/ui.js';
import { pdfjs } from '../lib/pdf.js';
import { FELD_ZIELE, feldLabel, RICHTUNG_TEXT, regelText } from '../lib/feldregeln/regeln';
import { felderErkennen, regelProbe } from '../lib/feldregeln/erkennen';
import { vorschlaege } from '../lib/feldregeln/anlernen';
import { seiteAusDokument, regelnHolen, regelnVergessen } from '../lib/feldregeln/laden';

const props = defineProps({
  url: { type: String, required: true },
  name: { type: String, default: '' },
  kundeId: { type: String, default: '' },
  kundeName: { type: String, default: '' },
  feld: { type: String, default: '' }, // gleich zum Anlernen dieses Feldes
});
const emit = defineEmits(['schliessen', 'geaendert']);
const ui = useUi();
const istAdmin = computed(() => (benutzer()?.rollen ?? []).some((x) => ['CNC Admin', 'System Manager'].includes(x)));

const laedt = ref(true);
const fehler = ref('');
const seite = ref(null);
const regelnKunde = ref([]);
const regelnStandard = ref([]);
const standardEigen = ref(false);
const kundeGeaendert = ref(false);
const standardGeaendert = ref(false);
const gespeichert = ref(false); // etwas wurde gespeichert: die Workbench erkennt neu
const tab = ref(props.feld ? 'anlernen' : 'ergebnis');
const aktivFeld = ref(props.feld || 'teilenummer');

// ---- Farben je Feld (Markierungen in der Zeichnung)
const FARBEN = ['#2563eb', '#16a34a', '#d97706', '#7c3aed', '#dc2626', '#0891b2', '#db2777', '#65a30d', '#ea580c', '#4f46e5', '#0d9488', '#a16207'];
const farbe = (feld) => FARBEN[FELD_ZIELE.findIndex((f) => f.id === feld) % FARBEN.length];

const saetze = computed(() => [{ quelle: 'Kunde', regeln: regelnKunde.value }, { quelle: 'Standard', regeln: regelnStandard.value }]);
const alleRegeln = computed(() => [...regelnKunde.value, ...regelnStandard.value]);
const ergebnis = computed(() => (seite.value ? felderErkennen(seite.value, saetze.value, props.name) : { felder: {} }));

// ---- Zeichnung zeichnen
const flaeche = ref(null);
const leinwand = ref(null);
const basis = ref(900);
const zoom = ref(1);
const breitePx = computed(() => Math.round(basis.value * zoom.value));
let doc = null;
let aufgabe = null;
let lauf = 0;
async function zeichnen() {
  if (!doc || !leinwand.value) return;
  const n = ++lauf;
  const page = await doc.getPage(1);
  const vp1 = page.getViewport({ scale: 1 });
  const dpr = window.devicePixelRatio || 1;
  const vp = page.getViewport({ scale: Math.min(breitePx.value * dpr, 9000) / vp1.width });
  const neu = document.createElement('canvas');
  neu.width = Math.ceil(vp.width);
  neu.height = Math.ceil(vp.height);
  await page.render({ canvas: neu, viewport: vp }).promise;
  if (n !== lauf || !leinwand.value) return;
  leinwand.value.width = neu.width;
  leinwand.value.height = neu.height;
  leinwand.value.getContext('2d').drawImage(neu, 0, 0);
}
let zeichnenTimer = null;
watch(breitePx, () => { clearTimeout(zeichnenTimer); zeichnenTimer = setTimeout(zeichnen, 150); });
const verhaeltnis = computed(() => (seite.value ? seite.value.hoehe / seite.value.breite : 0.7));
function zoomAuf(z) { zoom.value = Math.min(6, Math.max(0.5, z)); }
function wheel(e) {
  if (!e.ctrlKey) return;
  e.preventDefault();
  zoomAuf(zoom.value * (e.deltaY < 0 ? 1.15 : 1 / 1.15));
}

onMounted(async () => {
  try {
    if (flaeche.value) basis.value = Math.max(300, flaeche.value.clientWidth - 32);
    aufgabe = pdfjs.getDocument({ isEvalSupported: false, url: props.url, withCredentials: true });
    doc = await aufgabe.promise;
    const [s, r] = await Promise.all([seiteAusDokument(doc), regelnHolen(props.kundeId)]);
    seite.value = markRaw(s);
    regelnKunde.value = r.kunde;
    regelnStandard.value = r.standard;
    standardEigen.value = r.standardEigen;
    laedt.value = false;
    await nextTick();
    await zeichnen();
  } catch (e) {
    fehler.value = e.message || String(e);
    laedt.value = false;
  }
});
onBeforeUnmount(() => { aufgabe?.destroy(); clearTimeout(zeichnenTimer); });

// ---- Markierungen: gefundene Werte, gerade gezeigte Stelle, Auswahl
const markierungen = computed(() => Object.entries(ergebnis.value.felder).filter(([, f]) => f?.lage).map(([feld, f]) => ({ feld, lage: f.lage, wert: f.wert })));
const gezeigt = ref(null); // { x, y, b, h }
const stil = (l, rand = 0.002) => ({ left: `${(l.x - rand) * 100}%`, top: `${(l.y - rand) * 100}%`, width: `${(l.b + 2 * rand) * 100}%`, height: `${(l.h + 2 * rand) * 100}%` });
function zeigen(lage) {
  if (!lage) return;
  gezeigt.value = lage;
  const el = flaeche.value;
  if (el && leinwand.value) {
    const h = breitePx.value * verhaeltnis.value;
    el.scrollTo({ left: lage.x * breitePx.value - el.clientWidth / 2, top: lage.y * h - el.clientHeight / 2, behavior: 'smooth' });
  }
  clearTimeout(zeigenTimer);
  zeigenTimer = setTimeout(() => { gezeigt.value = null; }, 3000);
}
let zeigenTimer = null;

// ---- Auswahl in der Zeichnung (Klick oder Rahmen) → Vorschläge
const blatt = ref(null);
const zug = ref(null); // { x0, y0, x1, y1 } normiert, während des Ziehens
const auswahl = ref(null); // normiert
function punktAus(e) {
  const r = blatt.value.getBoundingClientRect();
  return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
}
function runter(e) {
  if (e.button !== 0 || !seite.value) return;
  const p = punktAus(e);
  zug.value = { x0: p.x, y0: p.y, x1: p.x, y1: p.y };
  e.currentTarget.setPointerCapture?.(e.pointerId);
}
function ziehen(e) {
  if (!zug.value) return;
  const p = punktAus(e);
  zug.value = { ...zug.value, x1: p.x, y1: p.y };
}
function hoch() {
  if (!zug.value) return;
  const z = zug.value;
  zug.value = null;
  auswahl.value = { x0: Math.min(z.x0, z.x1), y0: Math.min(z.y0, z.y1), x1: Math.max(z.x0, z.x1), y1: Math.max(z.y0, z.y1) };
  tab.value = 'anlernen';
}
const normBox = (z) => ({ left: `${Math.min(z.x0, z.x1) * 100}%`, top: `${Math.min(z.y0, z.y1) * 100}%`, width: `${Math.abs(z.x1 - z.x0) * 100}%`, height: `${Math.abs(z.y1 - z.y0) * 100}%` });

const anlern = computed(() => {
  if (!seite.value || !auswahl.value) return null;
  const s = seite.value;
  const a = auswahl.value;
  return vorschlaege(s, { x0: a.x0 * s.breite, y0: a.y0 * s.hoehe, x1: a.x1 * s.breite, y1: a.y1 * s.hoehe }, aktivFeld.value, alleRegeln.value);
});
const wahl = ref(0);
// gewählter Vorschlag, Stichwort und Richtung änderbar; die Probe läuft mit
const entwurf = ref(null);
watch(anlern, (a) => {
  wahl.value = 0;
  entwurf.value = a?.vorschlaege[0] ? JSON.parse(JSON.stringify(a.vorschlaege[0].regel)) : null;
});
function waehlen(i) {
  wahl.value = i;
  entwurf.value = JSON.parse(JSON.stringify(anlern.value.vorschlaege[i].regel));
}
const entwurfStichwort = computed({
  get: () => entwurf.value?.stichworte.join('; ') ?? '',
  set: (t) => { if (entwurf.value) entwurf.value.stichworte = t.split(/[;\n]/).map((x) => x.trim()).filter(Boolean); },
});
const entwurfProbe = computed(() => {
  if (!seite.value || !entwurf.value || (entwurf.value.art === 'stichwort' && !entwurf.value.stichworte.length)) return null;
  return regelProbe(seite.value, entwurf.value, alleRegeln.value);
});
const norm = (t) => String(t ?? '').toLowerCase().replace(/\s+/g, ' ').trim();
const entwurfPasst = computed(() => !!entwurfProbe.value && !!anlern.value && norm(entwurfProbe.value.wert) === norm(anlern.value.wert));
const speichert = ref(false);
async function lernen() {
  if (!props.kundeId) { ui.toast('Ohne Kunde lässt sich nichts anlernen. Bitte zuerst den Kunden im Angebot wählen.', 'warn'); return; }
  speichert.value = true;
  try {
    const r = await call('cnc_one.api.zeichnung.feldregel_lernen', { kunde: props.kundeId, regel: { ...entwurf.value, feld: aktivFeld.value } });
    regelnKunde.value = r.kunde;
    kundeGeaendert.value = false;
    gespeichert.value = true;
    regelnVergessen();
    ui.toast(`Regel für ${feldLabel(aktivFeld.value)} bei ${props.kundeName || props.kundeId} gespeichert`, 'ok');
    auswahl.value = null;
  } catch (e) { ui.toast(e.message, 'warn'); } finally { speichert.value = false; }
}
function anlernenFuer(feld) {
  aktivFeld.value = feld;
  tab.value = 'anlernen';
  auswahl.value = null;
}

// ---- Regelsätze speichern
async function kundeSpeichern() {
  if (!props.kundeId) return;
  speichert.value = true;
  try {
    const r = await call('cnc_one.api.zeichnung.feldregeln_speichern', { kunde: props.kundeId, regeln: regelnKunde.value });
    regelnKunde.value = r.kunde;
    kundeGeaendert.value = false;
    gespeichert.value = true;
    regelnVergessen();
    ui.toast('Regeln des Kunden gespeichert', 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); } finally { speichert.value = false; }
}
async function standardSpeichern(zuruecksetzen = false) {
  if (zuruecksetzen && !confirm('Standard-Regeln auf den eingebauten Stand zurücksetzen? Eigene Änderungen am Standard gehen verloren.')) return;
  speichert.value = true;
  try {
    await call('cnc_one.api.zeichnung.standard_speichern', zuruecksetzen ? { zuruecksetzen: 1 } : { regeln: regelnStandard.value });
    regelnVergessen();
    const r = await regelnHolen(props.kundeId);
    regelnStandard.value = r.standard;
    standardEigen.value = r.standardEigen;
    standardGeaendert.value = false;
    gespeichert.value = true;
    ui.toast(zuruecksetzen ? 'Standard zurückgesetzt' : 'Standard-Regeln gespeichert', 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); } finally { speichert.value = false; }
}

function schliessen() {
  if ((kundeGeaendert.value || standardGeaendert.value) && !confirm('Geänderte Regeln sind nicht gespeichert. Trotzdem schließen?')) return;
  if (gespeichert.value) emit('geaendert');
  emit('schliessen');
}
useEventListener(window, 'keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (auswahl.value) { auswahl.value = null; return; }
  schliessen();
});
const sicherheitFarbe = { hoch: 'bg-ok', mittel: 'bg-warn', niedrig: 'bg-mute/50' };
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-3 backdrop-blur-[2px]">
      <div class="card flex h-[96vh] w-[99vw] max-w-[2000px] flex-col overflow-hidden shadow-2xl">
        <header class="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3">
          <ScanText :size="18" class="text-accent" />
          <div class="min-w-0">
            <h2 class="text-base font-semibold">Zeichnungserkennung</h2>
            <p class="text-xs text-mute">{{ name }}<template v-if="kundeName"> · Regeln für {{ kundeName }}</template><template v-else> · ohne Kunde (nur Standard)</template></p>
          </div>
          <div class="ml-auto flex items-center gap-1">
            <button class="knopf" title="Kleiner" @click="zoomAuf(zoom / 1.25)"><ZoomOut :size="16" /></button>
            <span class="w-12 text-center text-xs tnum text-mute">{{ Math.round(zoom * 100) }} %</span>
            <button class="knopf" title="Größer (Strg + Mausrad)" @click="zoomAuf(zoom * 1.25)"><ZoomIn :size="16" /></button>
            <button class="knopf" title="Seitenbreite" @click="zoomAuf(1)"><Maximize :size="16" /></button>
            <button class="knopf ml-2" title="Schließen (Esc)" @click="schliessen"><X :size="18" /></button>
          </div>
        </header>

        <div class="flex min-h-0 flex-1">
          <!-- Zeichnung -->
          <div ref="flaeche" class="min-w-0 flex-1 overflow-auto bg-surface2 p-4" @wheel="wheel">
            <div v-if="laedt" class="flex h-full items-center justify-center gap-2 text-sm text-mute"><Loader :size="16" class="animate-spin" /> Zeichnung wird gelesen …</div>
            <div v-else-if="fehler" class="flex h-full items-center justify-center gap-2 text-sm text-warn"><AlertTriangle :size="16" /> {{ fehler }}</div>
            <div
              v-show="!laedt && !fehler" ref="blatt" class="relative mx-auto cursor-crosshair select-none bg-white shadow"
              :style="{ width: `${breitePx}px`, height: `${breitePx * verhaeltnis}px` }"
              @pointerdown="runter" @pointermove="ziehen" @pointerup="hoch"
            >
              <canvas ref="leinwand" class="pointer-events-none absolute inset-0 h-full w-full" />
              <div v-for="m in markierungen" :key="m.feld" class="pointer-events-none absolute rounded-sm border-2" :style="{ ...stil(m.lage), borderColor: farbe(m.feld), background: `${farbe(m.feld)}1f` }">
                <span class="absolute -top-4 left-0 whitespace-nowrap rounded px-1 text-[10px] font-semibold leading-4 text-white" :style="{ background: farbe(m.feld) }">{{ feldLabel(m.feld) }}</span>
              </div>
              <div v-if="gezeigt" class="markiert pointer-events-none absolute rounded-sm" :style="stil(gezeigt, 0.006)" />
              <div v-if="auswahl" class="pointer-events-none absolute border-2 border-dashed border-accent bg-accent/10" :style="normBox(auswahl)" />
              <div v-if="zug" class="pointer-events-none absolute border border-accent bg-accent/10" :style="normBox(zug)" />
              <div v-if="entwurfProbe?.lage && auswahl" class="pointer-events-none absolute rounded-sm border-2 border-ok" :style="stil(entwurfProbe.lage, 0.004)" />
            </div>
          </div>

          <!-- rechts -->
          <aside class="flex w-[460px] shrink-0 flex-col border-l border-line">
            <div class="flex gap-1 border-b border-line px-3 pt-2">
              <button v-for="[t, l] in [['ergebnis', 'Gefunden'], ['anlernen', 'Anlernen'], ['kunde', 'Regeln des Kunden'], ['standard', 'Standard']]" :key="t"
                class="rounded-t-lg px-3 py-1.5 text-sm" :class="tab === t ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="tab = t">{{ l }}</button>
            </div>
            <div class="min-h-0 flex-1 space-y-3 overflow-auto p-4">
              <!-- Gefunden -->
              <template v-if="tab === 'ergebnis'">
                <p class="flex items-start gap-1.5 text-xs text-mute"><Info :size="13" class="mt-0.5 shrink-0" /> Je Feld gilt die erste Regel, die etwas findet: zuerst die des Kunden, dann der Standard. Falsch oder leer? „Anlernen“ und den Wert in der Zeichnung anklicken.</p>
                <div v-for="f in FELD_ZIELE" :key="f.id" class="rounded-xl border border-line px-3 py-2">
                  <div class="flex items-center gap-2">
                    <span class="h-2.5 w-2.5 shrink-0 rounded-full" :style="{ background: farbe(f.id) }" />
                    <span class="text-sm font-medium">{{ f.label }}</span>
                    <button class="ml-auto inline-flex items-center gap-1 text-xs text-accent hover:underline" @click="anlernenFuer(f.id)"><GraduationCap :size="13" /> anlernen</button>
                  </div>
                  <template v-for="x in [ergebnis.felder[f.id]]" :key="'x'">
                    <button v-if="x" type="button" class="mt-1 block w-full text-left" @click="zeigen(x.lage)">
                      <span class="block break-words text-sm">{{ x.wert }}</span>
                      <span class="mt-0.5 flex items-center gap-1 text-[11px] text-mute"><span class="h-1.5 w-1.5 rounded-full" :class="sicherheitFarbe[x.sicherheit]" /> {{ x.quelle }}</span>
                    </button>
                    <p v-else class="mt-1 text-xs text-mute">nicht gefunden</p>
                  </template>
                </div>
              </template>

              <!-- Anlernen -->
              <template v-else-if="tab === 'anlernen'">
                <label class="block"><span class="label mb-1 block">Feld</span>
                  <select v-model="aktivFeld" class="field">
                    <option v-for="f in FELD_ZIELE" :key="f.id" :value="f.id">{{ f.label }} – {{ f.ziel }}</option>
                  </select>
                </label>
                <p v-if="!auswahl" class="flex items-start gap-1.5 rounded-xl bg-accent-soft/60 px-3 py-2 text-sm text-accent"><MousePointerClick :size="15" class="mt-0.5 shrink-0" /> Den Wert für <strong>&nbsp;{{ feldLabel(aktivFeld) }}&nbsp;</strong> in der Zeichnung anklicken oder einen Rahmen darum ziehen.</p>
                <template v-else-if="anlern">
                  <div class="rounded-xl bg-surface2 px-3 py-2 text-sm">
                    <span class="text-xs text-mute">Gewählter Wert</span>
                    <div class="break-words font-medium">{{ anlern.wert || '– kein Text an dieser Stelle –' }}</div>
                  </div>
                  <div v-if="anlern.vorschlaege.length" class="space-y-1.5">
                    <span class="label block">Regel, die den Wert künftig findet</span>
                    <button v-for="(v, i) in anlern.vorschlaege" :key="v.regel.id" type="button" class="block w-full rounded-xl border px-3 py-2 text-left text-sm" :class="wahl === i ? 'border-accent bg-accent-soft/50' : 'border-line hover:border-accent/50'" @click="waehlen(i)">
                      <span class="block">{{ v.text }}</span>
                      <span class="mt-0.5 flex items-center gap-1 text-xs" :class="v.passt ? 'text-ok' : 'text-warn'">
                        <component :is="v.passt ? Check : AlertTriangle" :size="12" /> {{ v.probe ? (v.passt ? 'findet genau diesen Wert' : `findet hier „${v.probe.wert}“`) : 'findet hier nichts' }}
                      </span>
                    </button>
                  </div>
                  <div v-if="entwurf" class="space-y-2 rounded-xl border border-line p-3">
                    <span class="label block">Feinschliff</span>
                    <template v-if="entwurf.art === 'stichwort'">
                      <label class="block"><span class="mb-0.5 block text-[11px] text-mute">Stichwörter (mit ; trennen; weitere Schreibweisen dazu)</span><input v-model="entwurfStichwort" class="field !py-1 text-sm" /></label>
                      <label class="block"><span class="mb-0.5 block text-[11px] text-mute">Wert steht</span>
                        <select v-model="entwurf.richtung" class="field !py-1 text-sm"><option v-for="(t, k) in RICHTUNG_TEXT" :key="k" :value="k">{{ t }}</option></select>
                      </label>
                    </template>
                    <p v-else class="text-xs text-mute">{{ regelText(entwurf) }}</p>
                    <p class="flex items-center gap-1 text-xs" :class="entwurfPasst ? 'text-ok' : 'text-warn'">
                      <component :is="entwurfPasst ? Check : AlertTriangle" :size="12" /> {{ entwurfProbe ? (entwurfPasst ? `findet „${entwurfProbe.wert}“` : `findet „${entwurfProbe.wert}“ statt des gewählten Werts`) : 'findet hier nichts' }}
                    </p>
                    <div class="flex items-center gap-2">
                      <button class="btn !py-1 text-xs" @click="auswahl = null"><RotateCcw :size="13" /> Neu wählen</button>
                      <button class="btn btn-primary ml-auto !py-1.5" :disabled="speichert || !entwurfProbe || !kundeId" @click="lernen"><Save :size="14" /> Für {{ kundeName || 'den Kunden' }} speichern</button>
                    </div>
                    <p v-if="!kundeId" class="text-xs text-warn">Ohne Kunde im Angebot lässt sich nichts anlernen.</p>
                  </div>
                </template>
                <div class="border-t border-line pt-3">
                  <span class="label mb-1.5 block">Regeln des Kunden für {{ feldLabel(aktivFeld) }}</span>
                  <FeldRegelnEditor :regeln="regelnKunde" :seite="seite" :andere="regelnStandard" :filter="aktivFeld" :darf="!!kundeId" @geaendert="kundeGeaendert = true" @zeigen="(f) => zeigen(f.lage)" />
                  <button v-if="kundeGeaendert" class="btn btn-primary mt-2 !py-1.5" :disabled="speichert" @click="kundeSpeichern"><Save :size="14" /> Regeln des Kunden speichern</button>
                </div>
              </template>

              <!-- Regeln des Kunden -->
              <template v-else-if="tab === 'kunde'">
                <p v-if="!kundeId" class="text-sm text-mute">Kein Kunde gewählt.</p>
                <template v-else>
                  <p class="text-xs text-mute">Gehen dem Standard vor. Reihenfolge = Vorrang. Jede Regel zeigt, was sie auf dieser Zeichnung findet.</p>
                  <FeldRegelnEditor :regeln="regelnKunde" :seite="seite" :andere="regelnStandard" @geaendert="kundeGeaendert = true" @zeigen="(f) => zeigen(f.lage)" />
                  <button class="btn btn-primary !py-1.5" :disabled="speichert || !kundeGeaendert" @click="kundeSpeichern"><Save :size="14" /> Regeln des Kunden speichern</button>
                </template>
              </template>

              <!-- Standard -->
              <template v-else>
                <p class="text-xs text-mute">Gilt für alle Kunden (nach deren eigenen Regeln). {{ standardEigen ? 'Geänderter Standard.' : 'Eingebauter Standard.' }}<template v-if="!istAdmin"> Ändern dürfen nur Administratoren.</template></p>
                <FeldRegelnEditor :regeln="regelnStandard" :seite="seite" :andere="regelnKunde" :darf="istAdmin" @geaendert="standardGeaendert = true" @zeigen="(f) => zeigen(f.lage)" />
                <div v-if="istAdmin" class="flex gap-2">
                  <button class="btn btn-primary !py-1.5" :disabled="speichert || !standardGeaendert" @click="standardSpeichern(false)"><Save :size="14" /> Standard speichern</button>
                  <button v-if="standardEigen" class="btn !py-1.5" :disabled="speichert" @click="standardSpeichern(true)"><RotateCcw :size="14" /> Eingebauten Standard</button>
                </div>
              </template>
            </div>
            <footer class="flex items-center gap-2 border-t border-line px-4 py-3">
              <span v-if="kundeGeaendert || standardGeaendert" class="text-xs text-warn">Nicht gespeichert</span>
              <button class="btn btn-primary ml-auto" @click="schliessen"><Check :size="15" /> Fertig</button>
            </footer>
          </aside>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.knopf { display: grid; height: 2rem; width: 2rem; place-items: center; border-radius: 0.5rem; color: var(--mute); }
.knopf:hover { background: var(--color-surface2); color: var(--ink); }
.markiert { outline: 3px solid var(--accent); animation: blinken 1s ease-out 3; }
@keyframes blinken { 0% { outline-offset: 6px; opacity: 0.3; } 100% { outline-offset: 0; opacity: 1; } }
</style>
