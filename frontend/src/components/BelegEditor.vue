<script setup>
// Beleg (Rechnungsentwurf, bereiter Lieferschein) direkt im Blatt beschriften: der Server liefert dieselbe Vorlage wie
// das PDF als HTML, die bearbeitbaren Stellen (Einleitung, Hinweis je Position, Bemerkung) tragen data-feld. Hier werden
// sie bearbeitbar; die Leiste oben formatiert (fett, kursiv, unterstrichen, Größe, Farbe). Gespeichert wird beim Tippen
// (kurz verzögert) und beim Verlassen des Feldes; der Server bereinigt das HTML.
import { ref, reactive, watch, onBeforeUnmount, nextTick } from 'vue';
import { useResizeObserver } from '@vueuse/core';
import { Bold, Italic, Underline, Baseline, Type, RemoveFormatting, Loader, Check, AlertTriangle, RotateCcw, MousePointerClick } from '@lucide/vue';
import { call } from '../data/api.js';

const props = defineProps({
  doctype: { type: String, required: true },
  belegId: { type: String, required: true },
  stand: { type: String, default: '' }, // ändert sich, wenn der Beleg anders gespeichert wurde: neu laden
});
const emit = defineEmits(['gespeichert']);

const BLATT = 794; // 210 mm bei 96 dpi
const huelle = ref(null);
const rahmen = ref(null);
const html = ref('');
const zustand = ref('laedt'); // laedt | fertig | fehler
const fehler = ref('');
const hoehe = ref(1123);
const faktor = ref(1);
const aktiv = ref(null); // zuletzt gewähltes Feld (Element im Blatt)
const speichern = reactive({ stand: '', text: '' }); // '' | laeuft | ok | fehler
const formate = reactive({ bold: false, italic: false, underline: false });
const menue = ref(''); // groesse | farbe
let lauf = 0;
let bereich = null; // gemerkte Auswahl im Blatt (geht beim Klick in die Leiste nicht verloren)
const zeitgeber = new Map();
const zuletzt = new Map(); // feld -> zuletzt gespeichertes HTML
let beobachter = null;

const GROESSEN = [
  { label: 'Klein', wert: '7pt', px: 11 },
  { label: 'Normal', wert: '', px: 12.5 },
  { label: 'Mittel', wert: '10pt', px: 14 },
  { label: 'Groß', wert: '12pt', px: 15.5 },
  { label: 'Sehr groß', wert: '14pt', px: 17 },
  { label: 'Überschrift', wert: '18pt', px: 19 },
];
const FARBEN = [
  { label: 'Schwarz', wert: '#111111' },
  { label: 'Grau', wert: '#6b6b6b' },
  { label: 'Rot', wert: '#d4242a' },
  { label: 'Blau', wert: '#1d4ed8' },
  { label: 'Grün', wert: '#15803d' },
  { label: 'Orange', wert: '#c2410c' },
];

const dok = () => rahmen.value?.contentDocument ?? null;

async function laden() {
  const meiner = ++lauf;
  if (zustand.value !== 'fertig') zustand.value = 'laedt';
  try {
    await alleSpeichern();
    const r = await call('cnc_one.api.belegdruck.vorschau_html', { doctype: props.doctype, id: props.belegId });
    if (meiner !== lauf) return;
    aktiv.value = null;
    bereich = null;
    zuletzt.clear();
    html.value = r.html;
    zustand.value = 'fertig';
  } catch (e) {
    if (meiner !== lauf) return;
    zustand.value = 'fehler';
    fehler.value = e?.message || '';
  }
}

// ---- Blatt einrichten, wenn das HTML geladen ist
function eingerichtet() {
  const d = dok();
  if (!d?.body) return;
  const scroll = window.scrollY;
  for (const el of d.querySelectorAll('[data-feld]')) {
    el.contentEditable = 'true';
    el.spellcheck = true;
    zuletzt.set(el.dataset.feld, el.innerHTML);
    el.addEventListener('focus', () => { aktiv.value = el; formateLesen(); });
    el.addEventListener('input', () => { leerAufraeumen(el); planen(el); });
    el.addEventListener('blur', () => sofort(el));
    el.addEventListener('paste', einfuegen);
    el.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') el.blur();
      if ((e.ctrlKey || e.metaKey) && ['b', 'i', 'u'].includes(e.key.toLowerCase())) setTimeout(() => { formateLesen(); planen(el); });
    });
  }
  d.addEventListener('selectionchange', auswahlMerken);
  d.addEventListener('mousedown', () => { menue.value = ''; });
  beobachter?.disconnect();
  beobachter = new ResizeObserver(groesseAnpassen);
  beobachter.observe(d.body);
  groesseAnpassen();
  nextTick(() => window.scrollTo({ top: scroll }));
}

function groesseAnpassen() {
  const d = dok();
  if (!d?.body || !huelle.value) return;
  faktor.value = Math.min(1, huelle.value.clientWidth / BLATT) || 1;
  // die Höhe des Blatts selbst (scrollHeight wüchse nur mit, schrumpfte aber nicht)
  hoehe.value = Math.ceil(d.body.getBoundingClientRect().height);
}
useResizeObserver(huelle, groesseAnpassen);

// Text aus der Zwischenablage ohne fremde Formatierung einfügen
function einfuegen(e) {
  e.preventDefault();
  const text = e.clipboardData?.getData('text/plain') ?? '';
  dok()?.execCommand('insertText', false, text);
}

// Ein geleertes Feld hinterlässt oft <br>: dann ist es leer, und der Platzhalter erscheint wieder
function leerAufraeumen(el) {
  if (!el.textContent.trim() && !el.querySelector('img') && el.innerHTML !== '') {
    if (/^(<br\s*\/?>|<div><br\s*\/?><\/div>|\s|&nbsp;)*$/i.test(el.innerHTML)) el.innerHTML = '';
  }
}

// ---- Speichern
function planen(el) {
  const feld = el.dataset.feld;
  clearTimeout(zeitgeber.get(feld));
  zeitgeber.set(feld, setTimeout(() => sofort(el), 800));
}

async function sofort(el) {
  const feld = el.dataset.feld;
  clearTimeout(zeitgeber.get(feld));
  zeitgeber.delete(feld);
  const inhalt = el.innerHTML;
  if (zuletzt.get(feld) === inhalt) return;
  zuletzt.set(feld, inhalt);
  speichern.stand = 'laeuft';
  try {
    await call('cnc_one.api.belegdruck.text_speichern', { doctype: props.doctype, id: props.belegId, feld, html: inhalt });
    speichern.stand = 'ok';
    emit('gespeichert', feld);
  } catch (e) {
    zuletzt.delete(feld);
    speichern.stand = 'fehler';
    speichern.text = e?.message || 'Nicht gespeichert.';
  }
}

// Vor Drucken, Festschreiben, Neu laden: was noch wartet, sofort speichern
async function alleSpeichern() {
  const d = dok();
  if (!d) return;
  const offen = [...d.querySelectorAll('[data-feld]')].filter((el) => zeitgeber.has(el.dataset.feld) || zuletzt.get(el.dataset.feld) !== el.innerHTML);
  await Promise.all(offen.map(sofort));
}
defineExpose({ alleSpeichern });

// ---- Formatieren
function auswahlMerken() {
  const d = dok();
  const s = d?.getSelection();
  if (!s?.rangeCount) return;
  const r = s.getRangeAt(0);
  const feld = (r.commonAncestorContainer.nodeType === 1 ? r.commonAncestorContainer : r.commonAncestorContainer.parentElement)?.closest?.('[data-feld]');
  if (feld && feld === aktiv.value) {
    bereich = r.cloneRange();
    formateLesen();
  }
}

function formateLesen() {
  const d = dok();
  if (!d) return;
  for (const k of Object.keys(formate)) {
    try { formate[k] = d.queryCommandState(k); } catch { formate[k] = false; }
  }
}

// Fokus und Auswahl im Blatt wiederherstellen (nach einem Klick in die Leiste)
function zurueck() {
  const d = dok();
  const el = aktiv.value;
  if (!d || !el || !el.isConnected) return null;
  el.focus({ preventScroll: true });
  if (bereich && el.contains(bereich.commonAncestorContainer)) {
    const s = d.getSelection();
    s.removeAllRanges();
    s.addRange(bereich);
  }
  return d;
}

function befehl(name, wert = null) {
  const d = zurueck();
  if (!d) return;
  d.execCommand('styleWithCSS', false, name === 'foreColor');
  d.execCommand(name, false, wert);
  menue.value = '';
  formateLesen();
  planen(aktiv.value);
}

// Schriftgröße in Punkt: execCommand kennt nur 1–7, also <font size=7> setzen und durch <span style> ersetzen
function groesse(wert) {
  const d = zurueck();
  if (!d) return;
  const el = aktiv.value;
  d.execCommand('styleWithCSS', false, false);
  d.execCommand('fontSize', false, '7');
  for (const f of el.querySelectorAll('font[size="7"]')) {
    const span = d.createElement('span');
    if (wert) span.style.fontSize = wert;
    if (f.getAttribute('color')) span.style.color = f.getAttribute('color');
    while (f.firstChild) span.appendChild(f.firstChild);
    span.querySelectorAll('[style]').forEach((x) => { x.style.fontSize = ''; });
    f.replaceWith(span);
  }
  menue.value = '';
  planen(el);
}

watch(() => [props.doctype, props.belegId, props.stand], laden, { immediate: true });
onBeforeUnmount(() => {
  lauf++;
  beobachter?.disconnect();
  alleSpeichern();
});
</script>

<template>
  <div ref="huelle" class="mx-auto w-full max-w-[820px]">
    <!-- Leiste zum Formatieren -->
    <div class="sticky top-0 z-10 mb-3 flex flex-wrap items-center gap-1 rounded-xl border border-line bg-surface/95 px-2 py-1.5 shadow-sm backdrop-blur">
      <template v-if="aktiv">
        <button type="button" class="werkzeug" :class="formate.bold && 'an'" title="Fett (Strg+B)" @mousedown.prevent="befehl('bold')"><Bold :size="15" /></button>
        <button type="button" class="werkzeug" :class="formate.italic && 'an'" title="Kursiv (Strg+I)" @mousedown.prevent="befehl('italic')"><Italic :size="15" /></button>
        <button type="button" class="werkzeug" :class="formate.underline && 'an'" title="Unterstrichen (Strg+U)" @mousedown.prevent="befehl('underline')"><Underline :size="15" /></button>
        <span class="mx-1 h-5 w-px bg-line" />
        <div class="relative">
          <button type="button" class="werkzeug gap-1 !w-auto px-2" title="Schriftgröße" @mousedown.prevent="menue = menue === 'groesse' ? '' : 'groesse'"><Type :size="15" /><span class="text-xs">Größe</span></button>
          <div v-if="menue === 'groesse'" class="absolute left-0 top-full z-20 mt-1 w-48 rounded-xl border border-line bg-surface p-1 shadow-lg">
            <button v-for="g in GROESSEN" :key="g.label" type="button" class="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left hover:bg-surface2" @mousedown.prevent="groesse(g.wert)">
              <span class="whitespace-nowrap" :style="{ fontSize: `${g.px}px` }">{{ g.label }}</span><span class="text-[11px] text-mute">{{ g.wert || '8,6pt' }}</span>
            </button>
          </div>
        </div>
        <div class="relative">
          <button type="button" class="werkzeug gap-1 !w-auto px-2" title="Schriftfarbe" @mousedown.prevent="menue = menue === 'farbe' ? '' : 'farbe'"><Baseline :size="15" /><span class="text-xs">Farbe</span></button>
          <div v-if="menue === 'farbe'" class="absolute left-0 top-full z-20 mt-1 grid w-44 grid-cols-3 gap-1 rounded-xl border border-line bg-surface p-2 shadow-lg">
            <button v-for="f in FARBEN" :key="f.wert" type="button" class="flex flex-col items-center gap-1 rounded-lg p-1.5 text-[11px] hover:bg-surface2" @mousedown.prevent="befehl('foreColor', f.wert)">
              <span class="h-5 w-5 rounded-full border border-black/10" :style="{ background: f.wert }" />{{ f.label }}
            </button>
          </div>
        </div>
        <button type="button" class="werkzeug" title="Formatierung entfernen" @mousedown.prevent="befehl('removeFormat')"><RemoveFormatting :size="15" /></button>
      </template>
      <span v-else class="flex items-center gap-1.5 px-1.5 py-1 text-xs text-mute"><MousePointerClick :size="14" /> In einen gestrichelten Text im Blatt klicken, um ihn zu schreiben oder zu formatieren.</span>
      <span class="ml-auto flex items-center gap-1 px-1.5 text-xs" :class="speichern.stand === 'fehler' ? 'text-accent' : 'text-mute'">
        <template v-if="speichern.stand === 'laeuft'"><Loader :size="13" class="animate-spin" /> speichert …</template>
        <template v-else-if="speichern.stand === 'ok'"><Check :size="13" class="text-ok" /> gespeichert</template>
        <template v-else-if="speichern.stand === 'fehler'"><AlertTriangle :size="13" /> {{ speichern.text }}</template>
      </span>
    </div>

    <div v-if="zustand === 'laedt' && !html" class="paper grid aspect-[210/297] w-full place-items-center">
      <span class="flex items-center gap-2 text-sm text-neutral-400"><Loader :size="16" class="animate-spin" /> Vorschau wird erstellt …</span>
    </div>
    <div v-else-if="zustand === 'fehler'" class="paper grid aspect-[210/297] w-full place-items-center p-10 text-center">
      <div class="max-w-sm">
        <AlertTriangle :size="24" class="mx-auto mb-2 text-accent" />
        <p class="text-sm font-semibold">Die Vorschau ließ sich nicht laden.</p>
        <p v-if="fehler" class="mt-1 text-xs text-neutral-500">{{ fehler }}</p>
        <button class="btn mt-4" @click="laden"><RotateCcw :size="14" /> Erneut versuchen</button>
      </div>
    </div>
    <div v-show="html && zustand !== 'fehler'" class="paper relative overflow-hidden" :style="{ height: `${hoehe * faktor}px` }">
      <iframe
        ref="rahmen"
        :srcdoc="html"
        title="Beleg bearbeiten"
        class="absolute left-0 top-0 origin-top-left border-0 bg-white"
        :style="{ width: `${BLATT}px`, height: `${hoehe}px`, transform: `scale(${faktor})` }"
        @load="eingerichtet"
      />
    </div>
  </div>
</template>

<style scoped>
.werkzeug { display: inline-flex; align-items: center; justify-content: center; height: 30px; width: 30px; border-radius: 8px; color: var(--ink, #1c1c1c); transition: background .15s, color .15s; }
.werkzeug:hover { background: var(--surface2, #f2f2ee); }
.werkzeug.an { background: color-mix(in srgb, var(--accent) 14%, transparent); color: var(--accent); }
</style>
