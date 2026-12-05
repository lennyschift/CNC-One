<script setup>
// Zeichnung eines Prüfplans mit Balloons: scharf gerendert (pdf.js), zoomen (Knöpfe, Strg + Rad), verschieben (mittlere
// oder rechte Maustaste, Strg + Ziehen). Modus „balloon“: Klick setzt einen Balloon; Modus „rahmen“: Rahmen über ein Maß
// ziehen, der Text darunter wird gelesen. Balloons lassen sich anklicken (auswählen) und ziehen (verschieben).
// Lage der Balloons in PDF-Punkten der Seite (Ursprung unten links), unabhängig vom Zoom.
import { ref, shallowRef, computed, watch, onMounted, onBeforeUnmount, nextTick } from 'vue';
import { ZoomIn, ZoomOut, Maximize, ChevronLeft, ChevronRight, Loader, AlertTriangle } from '@lucide/vue';
import { pdfjs } from '../../lib/pdf.js';
import { normalizeRect } from '../../lib/pruefplan/coordinates';
import { freieStelle } from '../../lib/pruefplan/platzierung';

const props = defineProps({
  url: { type: String, required: true },
  merkmale: { type: Array, default: () => [] }, // [{ key, nr, seite, x, y }]
  stil: { type: Object, default: () => ({ radiusMm: 4, schrift: 10, farbe: '#dc2626' }) },
  auswahl: { type: String, default: '' },
  modus: { type: String, default: 'ansicht' }, // 'balloon' | 'rahmen' | 'ansicht'
  farben: { type: Object, default: () => ({}) }, // { key: 'ok' | 'nok' } für den Prüflauf
  verschiebbar: { type: Boolean, default: false },
});
const emit = defineEmits(['setzen', 'rahmen', 'waehlen', 'verschieben', 'verschoben', 'textlage']);

const PT_JE_MM = 72 / 25.4;
const flaeche = ref(null);
const leinwand = ref(null);
const dokument = shallowRef(null);
const seiteProxy = shallowRef(null);
const viewport = shallowRef(null);
const seite = ref(0);
const seiten = ref(0);
const zoom = ref(1); // 1 = ganze Seite sichtbar
const stand = ref('laedt');
const fehler = ref('');
let aufgabe = null;
let renderAufgabe = null;
let lauf = 0;

const radiusPx = computed(() => (props.stil?.radiusMm || 4) * PT_JE_MM * (viewport.value?.scale || 1));
const hier = computed(() => props.merkmale.filter((m) => (m.seite || 0) === seite.value));
function punkt(m) {
  if (!viewport.value) return { x: 0, y: 0 };
  const [x, y] = viewport.value.convertToViewportPoint(m.x, m.y);
  return { x, y };
}
const FARBE = { ok: '#1f9d63', nok: '#d4242a' };
const farbe = (m) => FARBE[props.farben[m.key]] || props.stil?.farbe || '#dc2626';

async function laden() {
  stand.value = 'laedt';
  fehler.value = '';
  try {
    aufgabe?.destroy();
    aufgabe = pdfjs.getDocument({ url: props.url, withCredentials: true, isEvalSupported: false });
    dokument.value = await aufgabe.promise;
    seiten.value = dokument.value.numPages;
    seite.value = Math.min(seite.value, seiten.value - 1);
    await rendern();
    stand.value = 'ok';
  } catch (e) {
    fehler.value = e?.message || 'Die Zeichnung ließ sich nicht öffnen.';
    stand.value = 'fehler';
  }
}

async function rendern(anker) {
  const doc = dokument.value;
  const el = flaeche.value;
  if (!doc || !el) return;
  const mein = ++lauf;
  const page = await doc.getPage(seite.value + 1);
  if (mein !== lauf) return;
  const basis = page.getViewport({ scale: 1 });
  const passend = Math.min((el.clientWidth - 24) / basis.width, (el.clientHeight - 24) / basis.height);
  const scale = Math.max(0.2, passend * zoom.value);
  const vp = page.getViewport({ scale });
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const c = leinwand.value;
  renderAufgabe?.cancel();
  c.width = Math.ceil(vp.width * dpr);
  c.height = Math.ceil(vp.height * dpr);
  c.style.width = `${vp.width}px`;
  c.style.height = `${vp.height}px`;
  renderAufgabe = page.render({ canvas: c, viewport: page.getViewport({ scale: scale * dpr }) });
  try {
    await renderAufgabe.promise;
  } catch (e) {
    if (e?.name === 'RenderingCancelledException') return;
    throw e;
  }
  if (mein !== lauf) return;
  seiteProxy.value = page;
  viewport.value = vp;
  if (anker) {
    await nextTick();
    const [px, py] = vp.convertToViewportPoint(anker.pdf.x, anker.pdf.y);
    el.scrollLeft = px + 12 - anker.maus.x;
    el.scrollTop = py + 12 - anker.maus.y;
  }
}

function zoomen(faktor, e) {
  if (!viewport.value) return;
  const el = flaeche.value;
  const r = el.getBoundingClientRect();
  const maus = e ? { x: e.clientX - r.left, y: e.clientY - r.top } : { x: el.clientWidth / 2, y: el.clientHeight / 2 };
  const [x, y] = viewport.value.convertToPdfPoint(el.scrollLeft + maus.x - 12, el.scrollTop + maus.y - 12);
  zoom.value = Math.min(12, Math.max(0.5, zoom.value * faktor));
  rendern({ pdf: { x, y }, maus });
}
function rad(e) {
  if (!e.ctrlKey && !e.metaKey) return;
  e.preventDefault();
  zoomen(e.deltaY < 0 ? 1.15 : 1 / 1.15, e);
}
function blaettern(d) {
  const neu = seite.value + d;
  if (neu < 0 || neu >= seiten.value) return;
  seite.value = neu;
  rendern();
}
/** Zur Seite eines Balloons springen und ihn in die Mitte holen. */
async function zeigen(m) {
  if (!m) return;
  if ((m.seite || 0) !== seite.value) {
    seite.value = m.seite || 0;
    await rendern();
  }
  const el = flaeche.value;
  const p = punkt(m);
  el.scrollTo({ left: p.x - el.clientWidth / 2, top: p.y - el.clientHeight / 2, behavior: 'smooth' });
}
defineExpose({ zeigen, seite: () => seite.value, page: () => seiteProxy.value });

// ---- Maus: verschieben der Ansicht, Balloon ziehen, Rahmen, Klick
let ziehen = null; // { art: 'pan'|'balloon'|'rahmen', ... }
const rahmen = ref(null); // { a, b } in Leinwand-Pixeln
function lage(e) {
  const r = leinwand.value.getBoundingClientRect();
  return { x: e.clientX - r.left, y: e.clientY - r.top };
}
function balloonBei(p) {
  let best = null;
  let abstand = radiusPx.value + 4;
  for (const m of hier.value) {
    const q = punkt(m);
    const d = Math.hypot(q.x - p.x, q.y - p.y);
    if (d <= abstand) { best = m; abstand = d; }
  }
  return best;
}
function runter(e) {
  if (!viewport.value) return;
  if (e.button === 1 || e.button === 2 || (e.button === 0 && (e.ctrlKey || e.metaKey))) {
    e.preventDefault();
    ziehen = { art: 'pan', x: e.clientX, y: e.clientY };
  } else if (e.button === 0) {
    const p = lage(e);
    const b = balloonBei(p);
    if (b) ziehen = { art: 'balloon', key: b.key, start: p, bewegt: false };
    else if (props.modus === 'rahmen') { ziehen = { art: 'rahmen' }; rahmen.value = { a: p, b: p }; }
    else ziehen = { art: 'klick', start: p };
  } else return;
  e.currentTarget.setPointerCapture?.(e.pointerId);
}
function bewegen(e) {
  if (!ziehen) return;
  if (ziehen.art === 'pan') {
    flaeche.value.scrollLeft -= e.clientX - ziehen.x;
    flaeche.value.scrollTop -= e.clientY - ziehen.y;
    ziehen.x = e.clientX;
    ziehen.y = e.clientY;
  } else if (ziehen.art === 'balloon' && props.verschiebbar) {
    const p = lage(e);
    if (!ziehen.bewegt && Math.hypot(p.x - ziehen.start.x, p.y - ziehen.start.y) < 4) return;
    ziehen.bewegt = true;
    const [x, y] = viewport.value.convertToPdfPoint(p.x, p.y);
    emit('verschieben', ziehen.key, x, y);
  } else if (ziehen.art === 'rahmen') rahmen.value = { ...rahmen.value, b: lage(e) };
}
function hoch(e) {
  const z = ziehen;
  ziehen = null;
  if (!z || !viewport.value) return;
  if (z.art === 'balloon') {
    if (z.bewegt) emit('verschoben', z.key);
    else emit('waehlen', z.key);
  } else if (z.art === 'rahmen') {
    const r = normalizeRect(rahmen.value.a, rahmen.value.b);
    rahmen.value = null;
    if (r.x1 - r.x0 < 6 && r.y1 - r.y0 < 6) return;
    const p0 = viewport.value.convertToPdfPoint(r.x0, r.y0);
    const p1 = viewport.value.convertToPdfPoint(r.x1, r.y1);
    const rect = normalizeRect({ x: p0[0], y: p0[1] }, { x: p1[0], y: p1[1] });
    // Balloon auf eine freie Stelle neben, über oder schräg über dem Maß (nicht auf Linien der Zeichnung)
    emit('rahmen', { seite: seite.value, rect, anker: stelleFuer(rect), page: seiteProxy.value });
  } else if (z.art === 'klick' && props.modus === 'balloon') {
    const p = lage(e);
    const [x, y] = viewport.value.convertToPdfPoint(p.x, p.y);
    emit('setzen', { seite: seite.value, x, y });
  } else if (z.art === 'klick') emit('waehlen', '');
}
/** Anteil dunkler Pixel im Kreis um p (PDF-Punkte) auf der gerenderten Seite; null außerhalb der Seite. */
function tinte(p, r) {
  const vp = viewport.value;
  const c = leinwand.value;
  const k = c.width / vp.width;
  const [mx, my] = vp.convertToViewportPoint(p.x, p.y);
  const rp = r * vp.scale * k;
  const x0 = Math.round(mx * k - rp);
  const y0 = Math.round(my * k - rp);
  const d = Math.max(2, Math.round(2 * rp));
  if (x0 < 0 || y0 < 0 || x0 + d > c.width || y0 + d > c.height) return null;
  const daten = c.getContext('2d', { willReadFrequently: true }).getImageData(x0, y0, d, d).data;
  const schritt = Math.max(1, Math.floor(d / 24));
  let alle = 0;
  let dunkel = 0;
  for (let y = 0; y < d; y += schritt) {
    for (let x = 0; x < d; x += schritt) {
      if ((x - d / 2) ** 2 + (y - d / 2) ** 2 > (d / 2) ** 2) continue;
      const i = (y * d + x) * 4;
      alle++;
      if (daten[i] + daten[i + 1] + daten[i + 2] < 600) dunkel++;
    }
  }
  return alle ? dunkel / alle : 0;
}
function stelleFuer(rect) {
  const r = (props.stil?.radiusMm || 4) * PT_JE_MM;
  try {
    return freieStelle(rect, r, hier.value.map((m) => ({ x: m.x, y: m.y })), tinte);
  } catch {
    return { x: rect.x1 + r * 1.4, y: (rect.y0 + rect.y1) / 2 };
  }
}

const rahmenStil = computed(() => {
  if (!rahmen.value) return null;
  const r = normalizeRect(rahmen.value.a, rahmen.value.b);
  return { left: `${r.x0}px`, top: `${r.y0}px`, width: `${r.x1 - r.x0}px`, height: `${r.y1 - r.y0}px` };
});
const cursor = computed(() => (props.modus === 'balloon' ? 'cursor-crosshair' : props.modus === 'rahmen' ? 'cursor-cell' : 'cursor-default'));

let beobachter = null;
let groesseTimer = 0;
onMounted(() => {
  laden();
  beobachter = new ResizeObserver(() => { clearTimeout(groesseTimer); groesseTimer = setTimeout(() => rendern(), 150); });
  beobachter.observe(flaeche.value);
});
onBeforeUnmount(() => { beobachter?.disconnect(); renderAufgabe?.cancel(); aufgabe?.destroy(); });
watch(() => props.url, () => { seite.value = 0; zoom.value = 1; laden(); });
</script>

<template>
  <div class="relative flex h-full min-h-0 flex-col bg-surface2">
    <div class="flex flex-wrap items-center gap-1 border-b border-line bg-surface px-2 py-1.5 text-xs">
      <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" title="Verkleinern" @click="zoomen(1 / 1.2)"><ZoomOut :size="15" /></button>
      <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" title="Vergrößern" @click="zoomen(1.2)"><ZoomIn :size="15" /></button>
      <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" title="Ganze Seite" @click="zoom = 1; rendern()"><Maximize :size="15" /></button>
      <span class="ml-1 w-10 tabular-nums text-mute">{{ Math.round(zoom * 100) }} %</span>
      <template v-if="seiten > 1">
        <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 disabled:opacity-30" :disabled="seite === 0" title="Vorige Seite" @click="blaettern(-1)"><ChevronLeft :size="15" /></button>
        <span class="tabular-nums">Seite {{ seite + 1 }} / {{ seiten }}</span>
        <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 disabled:opacity-30" :disabled="seite >= seiten - 1" title="Nächste Seite" @click="blaettern(1)"><ChevronRight :size="15" /></button>
      </template>
      <span class="ml-auto text-mute">{{ modus === 'balloon' ? 'Klicken setzt einen Balloon' : modus === 'rahmen' ? 'Rahmen über ein Maß ziehen' : 'Balloon anklicken zeigt das Merkmal' }} · Strg + Rad zoomt · rechte Maustaste verschiebt</span>
    </div>
    <div ref="flaeche" class="relative min-h-0 flex-1 overflow-auto" @wheel="rad" @contextmenu.prevent>
      <div v-if="stand === 'laedt'" class="absolute inset-0 grid place-items-center text-sm text-mute"><span class="flex items-center gap-2"><Loader :size="16" class="animate-spin" /> Zeichnung wird geladen …</span></div>
      <div v-else-if="stand === 'fehler'" class="absolute inset-0 grid place-items-center p-6 text-center text-sm text-accent"><span class="flex items-center gap-2"><AlertTriangle :size="16" /> {{ fehler }}</span></div>
      <div class="relative m-3 inline-block select-none" :class="cursor" @pointerdown="runter" @pointermove="bewegen" @pointerup="hoch" @pointercancel="hoch">
        <canvas ref="leinwand" class="block bg-white shadow-sm" />
        <svg v-if="viewport" class="pointer-events-none absolute inset-0" :width="viewport.width" :height="viewport.height">
          <g v-for="m in hier" :key="m.key">
            <circle :cx="punkt(m).x" :cy="punkt(m).y" :r="radiusPx" :fill="auswahl === m.key ? 'rgba(212,36,42,0.12)' : 'rgba(255,255,255,0.75)'" :stroke="farbe(m)" :stroke-width="auswahl === m.key ? 2.5 : 1.5" />
            <circle v-if="auswahl === m.key" :cx="punkt(m).x" :cy="punkt(m).y" :r="radiusPx + 4" fill="none" stroke="#2563eb" stroke-width="1.5" />
            <text :x="punkt(m).x" :y="punkt(m).y" text-anchor="middle" dominant-baseline="central" :fill="farbe(m)" :font-size="Math.max(9, radiusPx * 1.05)" font-weight="700">{{ m.nr }}</text>
          </g>
        </svg>
        <div v-if="rahmenStil" class="pointer-events-none absolute border-2 border-dashed border-blue-600 bg-blue-500/10" :style="rahmenStil" />
      </div>
    </div>
  </div>
</template>
