<script setup>
// Revisionsvergleich: alte gegen neue Zeichnung und altes gegen neues 3D-Modell.
// Zeichnung: beide Fassungen übereinander, Unverändertes blass, entfallen rot, neu grün; nummerierte Änderungsbereiche mit
// den Texten vorher/nachher (z. B. Toleranz „±0,1 → +0,04“ bei gleichem Nennmaß). Bereiche wie Schriftfeld und
// Revisionstabelle lassen sich für den Kunden dauerhaft ausblenden. Kreise mit dem neuen Revisionsbuchstaben werden markiert.
// 3D: geometrischer Vergleich auf 0,001 mm Vernetzung (lib/modellvergleich.js): identisch oder welche Flächen sich ändern.
import { ref, computed, onMounted, watch, nextTick, defineAsyncComponent } from 'vue';
import { X, Loader, AlertTriangle, CheckCircle2, FileText, Box, ZoomIn, ZoomOut, Maximize, EyeOff, Eye, Layers, Undo2, CircleDot } from '@lucide/vue';
import { call } from '../data/api.js';
import { repo } from '../data/repo.js';
import { useUi } from '../stores/ui.js';
import { ausgeblendet, alsZone } from '../lib/zeichnungsvergleich.js';
import { zahl } from '../lib/format.js';

const ModellVergleichAnsicht = defineAsyncComponent(() => import('./ModellVergleichAnsicht.vue'));
const props = defineProps({
  kundeId: { type: String, default: '' },
  alt: { type: Object, required: true }, // { revision, zeichnung, stepDatei, titel }
  neu: { type: Object, required: true },
  titel: { type: String, default: '' },
});
const emit = defineEmits(['schliessen']);
const ui = useUi();

const hatZeichnung = computed(() => !!(props.alt.zeichnung && props.neu.zeichnung));
const hatModell = computed(() => !!(props.alt.stepDatei && props.neu.stepDatei));
const reiter = ref(hatZeichnung.value ? 'zeichnung' : 'modell');
const revText = (x) => (x.revision ? `Rev. ${x.revision}` : 'ohne Revision');
// Kopfzeile: beim Vergleich von Hand steht die Herkunft dabei (anderes Bauteil, Datei vom PC)
const kopfText = (x) => x.titel || revText(x);

// ------------------------------------------------------------------ Kunde: ausgeblendete Bereiche
const kunde = ref(null);
const zonen = ref([]);
onMounted(async () => {
  try {
    kunde.value = (await repo.kunden.liste()).find((k) => k.id === props.kundeId) ?? null;
    zonen.value = [...(kunde.value?.vergleichAusblenden ?? [])];
  } catch { /* ohne Kunde: nichts ausgeblendet */ }
});
async function zonenSpeichern(neu) {
  if (!props.kundeId) { ui.toast('Ohne Kunden lässt sich nichts dauerhaft ausblenden.', 'warn'); return; }
  try {
    zonen.value = await call('cnc_one.api.revision.ausblenden_speichern', { kunde: props.kundeId, bereiche: neu });
    if (kunde.value) kunde.value.vergleichAusblenden = zonen.value;
  } catch (e) { ui.toast(e.message, 'warn'); }
}

// ------------------------------------------------------------------ Zeichnung
const seite = ref(1);
const z = ref(null);
const zLaedt = ref(false);
const zFehler = ref('');
const modus = ref('beide');
const zeigeAusgeblendete = ref(false);
const canvas = ref(null);
const huelle = ref(null);
const zoom = ref(1);
const gewaehlt = ref(0);
let rechnen = null;

async function zeichnungLaden() {
  if (!hatZeichnung.value) return;
  zLaedt.value = true;
  zFehler.value = '';
  try {
    rechnen ??= await import('../lib/zeichnungsvergleichPdf.js');
    await nextTick();
    await new Promise((r) => setTimeout(r, 30)); // Ladeanzeige zuerst zeichnen
    z.value = await rechnen.zeichnungenVergleichen(props.alt.zeichnung, props.neu.zeichnung, { seite: seite.value });
    await nextTick();
    zeichnen();
    einpassen();
  } catch (e) {
    zFehler.value = e.message || 'Der Vergleich ist fehlgeschlagen.';
  } finally {
    zLaedt.value = false;
  }
}
const bereicheAlle = computed(() => (z.value?.bereiche ?? []).map((k) => ({ ...k, aus: ausgeblendet(k, zonen.value, z.value.breite, z.value.hoehe) })));
const bereicheSichtbar = computed(() => bereicheAlle.value.filter((k) => zeigeAusgeblendete.value || !k.aus));
const anzahlAus = computed(() => bereicheAlle.value.filter((k) => k.aus).length);
const kennzeichen = computed(() => (z.value && rechnen ? rechnen.revisionsKennzeichen(z.value.texteNeu, props.neu.revision) : []));

function zeichnen() {
  if (!z.value || !canvas.value) return;
  const c = canvas.value;
  c.width = z.value.breite;
  c.height = z.value.hoehe;
  const ctx = c.getContext('2d');
  ctx.putImageData(rechnen.vergleichsbild(z.value, modus.value), 0, 0);
  if (modus.value !== 'beide') return;
  const s = z.value.skala;
  // ausgeblendete Zonen des Kunden schraffiert
  ctx.fillStyle = 'rgba(100,116,139,0.10)';
  for (const zo of zonen.value) ctx.fillRect(zo.x * c.width, zo.y * c.height, zo.b * c.width, zo.h * c.height);
  // Revisionskennzeichen blau umkreist
  ctx.strokeStyle = '#2563eb';
  ctx.lineWidth = Math.max(2, s * 0.6);
  for (const t of kennzeichen.value) {
    ctx.beginPath();
    ctx.arc(t.x + t.b / 2, t.y + t.h / 2, Math.max(t.b, t.h) * 1.4, 0, Math.PI * 2);
    ctx.stroke();
  }
  // Änderungsbereiche mit Nummer
  for (const k of bereicheSichtbar.value) {
    const aktiv = k.nr === gewaehlt.value;
    ctx.strokeStyle = k.aus ? 'rgba(100,116,139,0.6)' : aktiv ? '#d97706' : 'rgba(217,119,6,0.75)';
    ctx.lineWidth = Math.max(2, s * (aktiv ? 1.2 : 0.7));
    ctx.setLineDash(k.aus ? [s * 3, s * 2] : []);
    ctx.strokeRect(k.x, k.y, k.b, k.h);
    ctx.setLineDash([]);
    const fs = Math.max(14, s * 5);
    ctx.font = `600 ${fs}px Inter, system-ui, sans-serif`;
    const text = String(k.nr);
    const w = ctx.measureText(text).width + fs * 0.6;
    ctx.fillStyle = k.aus ? 'rgba(100,116,139,0.85)' : '#d97706';
    ctx.fillRect(k.x, k.y - fs * 1.25, w, fs * 1.25);
    ctx.fillStyle = '#fff';
    ctx.fillText(text, k.x + fs * 0.3, k.y - fs * 0.3);
  }
}
watch([modus, zonen, zeigeAusgeblendete, gewaehlt], () => zeichnen());
watch(seite, zeichnungLaden);

// Zoomen und verschieben (Rad = Zoom an der Mausposition, ziehen = verschieben)
function einpassen() {
  if (!z.value || !huelle.value) return;
  zoom.value = Math.min(huelle.value.clientWidth / z.value.breite, huelle.value.clientHeight / z.value.hoehe);
  nextTick(() => { huelle.value.scrollLeft = 0; huelle.value.scrollTop = 0; });
}
function zoomen(faktor, mx = null, my = null) {
  const h = huelle.value;
  if (!h || !z.value) return;
  const alt = zoom.value;
  const neu = Math.min(4, Math.max(0.05, alt * faktor));
  const px = mx ?? h.clientWidth / 2;
  const py = my ?? h.clientHeight / 2;
  const x = (h.scrollLeft + px) / alt;
  const y = (h.scrollTop + py) / alt;
  zoom.value = neu;
  nextTick(() => { h.scrollLeft = x * neu - px; h.scrollTop = y * neu - py; });
}
function rad(e) {
  e.preventDefault();
  const r = huelle.value.getBoundingClientRect();
  zoomen(e.deltaY < 0 ? 1.2 : 1 / 1.2, e.clientX - r.left, e.clientY - r.top);
}
let zug = null;
function ziehenStart(e) { zug = { x: e.clientX, y: e.clientY, l: huelle.value.scrollLeft, t: huelle.value.scrollTop }; }
function ziehen(e) { if (!zug) return; huelle.value.scrollLeft = zug.l - (e.clientX - zug.x); huelle.value.scrollTop = zug.t - (e.clientY - zug.y); }
function ziehenEnde() { zug = null; }

function hinZu(k) {
  gewaehlt.value = k.nr;
  const h = huelle.value;
  const ziel = Math.min(1.2, Math.max(zoom.value, Math.min(h.clientWidth / (k.b * 3), h.clientHeight / (k.h * 3))));
  zoom.value = ziel;
  nextTick(() => {
    h.scrollLeft = (k.x + k.b / 2) * ziel - h.clientWidth / 2;
    h.scrollTop = (k.y + k.h / 2) * ziel - h.clientHeight / 2;
  });
}
function ausblenden(k) { zonenSpeichern([...zonen.value, alsZone(k, z.value.breite, z.value.hoehe)]); }
function einblenden(k) {
  const mx = (k.x + k.b / 2) / z.value.breite;
  const my = (k.y + k.h / 2) / z.value.hoehe;
  zonenSpeichern(zonen.value.filter((zo) => !(mx >= zo.x && mx <= zo.x + zo.b && my >= zo.y && my <= zo.y + zo.h)));
}
const TEXTART = { geaendert: 'geändert', neu: 'neu', entfallen: 'entfallen' };

// ------------------------------------------------------------------ 3D-Modell
const m = ref(null);
const mStand = ref('');
const mFehler = ref('');
const altZeigen = ref(false);
const mFokus = ref(null);
async function modellLaden() {
  if (!hatModell.value || m.value || mStand.value) return;
  mFehler.value = '';
  try {
    const { modelleVergleichenIm } = await import('../lib/modellvergleichLaden.js');
    m.value = await modelleVergleichenIm(props.alt.stepDatei, props.neu.stepDatei, { stand: (s) => { mStand.value = s; } });
  } catch (e) {
    mFehler.value = e.message || 'Der 3D-Vergleich ist fehlgeschlagen.';
  } finally {
    mStand.value = '';
  }
}
const STAND = { laedt: 'Modelle werden geladen …', vernetzt: 'Modelle werden fein vernetzt (0,001 mm) …', vergleicht: 'Flächen werden verglichen …' };
const mm = (x) => `${zahl(x, 3)} mm`;
const mErg = computed(() => m.value?.ergebnis ?? null);
const mFlaechen = computed(() => (mErg.value ? [...mErg.value.geaendert.neu.filter((f) => !f.rand), ...mErg.value.geaendert.alt.filter((f) => !f.rand)] : []));

// beides gleich starten; der 3D-Vergleich läuft im Hintergrund weiter
onMounted(() => { zeichnungLaden(); modellLaden(); });

// Zusammenfassung oben: Toleranzänderung ohne Geometrieänderung fällt nur in der Zeichnung auf
const zusammenfassung = computed(() => {
  const teile = [];
  if (z.value) {
    const n = bereicheAlle.value.filter((k) => !k.aus).length;
    teile.push(n ? `Zeichnung: ${n} Änderung${n === 1 ? '' : 'en'}` : 'Zeichnung: keine Änderung');
  }
  if (mErg.value) teile.push(mErg.value.identisch ? '3D-Modell geometrisch identisch' : `3D-Modell geändert (bis ${mm(mErg.value.maxAbweichung)})`);
  return teile.join(' · ');
});
const nurZeichnung = computed(() => mErg.value?.identisch && z.value && bereicheAlle.value.some((k) => !k.aus));
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-3 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <div class="card flex h-[95vh] w-[min(1600px,98vw)] flex-col overflow-hidden shadow-2xl">
        <header class="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3">
          <div class="min-w-0 flex-1">
            <h2 class="text-base font-semibold">Revisionsvergleich{{ titel ? ` · ${titel}` : '' }}</h2>
            <p class="text-xs text-mute"><span class="font-medium text-accent">{{ kopfText(alt) }}</span> (rot, entfallen) → <span class="font-medium text-ok">{{ kopfText(neu) }}</span> (grün, neu)<template v-if="zusammenfassung"> · {{ zusammenfassung }}</template></p>
          </div>
          <div class="flex gap-1 rounded-xl border border-line bg-surface p-1 text-sm">
            <button v-if="hatZeichnung" class="inline-flex items-center gap-1.5 rounded-lg px-3 py-1" :class="reiter === 'zeichnung' ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="reiter = 'zeichnung'"><FileText :size="15" /> Zeichnung</button>
            <button v-if="hatModell" class="inline-flex items-center gap-1.5 rounded-lg px-3 py-1" :class="reiter === 'modell' ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="reiter = 'modell'">
              <Box :size="15" /> 3D-Modell
              <Loader v-if="mStand" :size="13" class="animate-spin" />
              <CheckCircle2 v-else-if="mErg?.identisch" :size="13" class="text-ok" />
              <AlertTriangle v-else-if="mErg" :size="13" class="text-warn" />
            </button>
          </div>
          <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
        </header>
        <p v-if="nurZeichnung" class="flex items-center gap-2 border-b border-line bg-warn/10 px-5 py-2 text-sm text-warn"><AlertTriangle :size="15" /> Das 3D-Modell ist geometrisch gleich, die Zeichnung aber geändert: wahrscheinlich Toleranz, Passung, Oberfläche oder ein Hinweis.</p>

        <!-- Zeichnung -->
        <div v-show="reiter === 'zeichnung'" class="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_380px]">
          <section class="flex min-h-0 flex-col border-r border-line">
            <div class="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2 text-xs">
              <div class="flex gap-1 rounded-lg border border-line p-0.5">
                <button v-for="[k, l] in [['beide', 'Überlagert'], ['neu', revText(neu)], ['alt', revText(alt)]]" :key="k" class="rounded-md px-2 py-0.5" :class="modus === k ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="modus = k">{{ l }}</button>
              </div>
              <button class="btn !px-2 !py-1 text-xs" title="Verkleinern" @click="zoomen(1 / 1.25)"><ZoomOut :size="14" /></button>
              <span class="w-12 text-center tnum text-mute">{{ Math.round(zoom * 100) }} %</span>
              <button class="btn !px-2 !py-1 text-xs" title="Vergrößern" @click="zoomen(1.25)"><ZoomIn :size="14" /></button>
              <button class="btn !px-2 !py-1 text-xs" title="Ganzes Blatt" @click="einpassen"><Maximize :size="14" /></button>
              <label v-if="z?.seiten > 1" class="ml-2 inline-flex items-center gap-1">Blatt <select v-model.number="seite" class="field !w-auto !py-0.5 text-xs"><option v-for="s in z.seiten" :key="s" :value="s">{{ s }}</option></select></label>
              <span class="ml-auto flex items-center gap-3 text-mute">
                <span class="inline-flex items-center gap-1"><span class="h-2.5 w-2.5 rounded-sm bg-[#dc2626]" /> entfallen</span>
                <span class="inline-flex items-center gap-1"><span class="h-2.5 w-2.5 rounded-sm bg-[#16a34a]" /> neu</span>
                <span class="inline-flex items-center gap-1"><span class="h-2.5 w-2.5 rounded-sm bg-[#afafaf]" /> gleich</span>
                <span v-if="kennzeichen.length" class="inline-flex items-center gap-1"><CircleDot :size="12" class="text-[#2563eb]" /> Rev. {{ neu.revision }}</span>
              </span>
            </div>
            <div ref="huelle" class="relative min-h-0 flex-1 cursor-grab overflow-auto bg-surface2/50 active:cursor-grabbing" @wheel="rad" @mousedown="ziehenStart" @mousemove="ziehen" @mouseup="ziehenEnde" @mouseleave="ziehenEnde">
              <div v-if="zLaedt" class="absolute inset-0 z-10 grid place-items-center bg-surface/60"><span class="inline-flex items-center gap-2 text-sm text-mute"><Loader :size="16" class="animate-spin" /> Zeichnungen werden ausgerichtet und verglichen …</span></div>
              <div v-if="zFehler" class="m-6 flex items-start gap-2 rounded-xl bg-warn/10 p-3 text-sm text-warn"><AlertTriangle :size="15" class="mt-0.5 shrink-0" /> {{ zFehler }}</div>
              <canvas v-show="z" ref="canvas" class="block max-w-none select-none bg-white" :style="z ? { width: `${z.breite * zoom}px`, height: `${z.hoehe * zoom}px` } : {}" />
            </div>
          </section>
          <aside class="flex min-h-0 flex-col">
            <div class="border-b border-line px-4 py-3">
              <div class="text-sm font-semibold">Änderungen</div>
              <p v-if="z && !bereicheSichtbar.length" class="mt-1 flex items-center gap-1.5 text-sm text-ok"><CheckCircle2 :size="15" /> Keine Änderung{{ anzahlAus ? ' außerhalb der ausgeblendeten Bereiche' : '' }}.</p>
              <p v-if="z" class="mt-1 text-xs text-mute">Ausgerichtet um {{ z.dx }}/{{ z.dy }} Pixel. Gelbe Kästen: Änderungen; „ausblenden“ merkt den Bereich für den Kunden (z. B. Schriftfeld, Revisionstabelle).</p>
              <button v-if="anzahlAus" class="mt-1 inline-flex items-center gap-1 text-xs text-accent hover:underline" @click="zeigeAusgeblendete = !zeigeAusgeblendete">
                <component :is="zeigeAusgeblendete ? EyeOff : Eye" :size="12" /> {{ anzahlAus }} ausgeblendete{{ zeigeAusgeblendete ? ' verbergen' : ' zeigen' }}
              </button>
            </div>
            <ol class="min-h-0 flex-1 space-y-2 overflow-auto p-3">
              <li v-for="k in bereicheSichtbar" :key="k.nr" class="cursor-pointer rounded-xl border px-3 py-2 text-sm transition" :class="[k.nr === gewaehlt ? 'border-[#d97706] bg-warn/5' : 'border-line hover:border-[#d97706]/50', k.aus ? 'opacity-60' : '']" @click="hinZu(k)">
                <div class="flex items-center gap-2">
                  <span class="grid h-5 min-w-5 place-items-center rounded bg-[#d97706] px-1 text-[11px] font-semibold text-white tnum">{{ k.nr }}</span>
                  <span class="text-xs text-mute tnum"><span v-if="k.rot" class="text-[#dc2626]">entfallen</span><span v-if="k.rot && k.gruen"> · </span><span v-if="k.gruen" class="text-[#16a34a]">neu</span><span v-if="!k.rot && !k.gruen">nur Text</span></span>
                  <button v-if="!k.aus" class="ml-auto inline-flex items-center gap-1 text-xs text-mute hover:text-ink" title="Diesen Bereich beim Kunden künftig nicht mehr als Änderung zeigen" @click.stop="ausblenden(k)"><EyeOff :size="12" /> ausblenden</button>
                  <button v-else class="ml-auto inline-flex items-center gap-1 text-xs text-mute hover:text-ink" @click.stop="einblenden(k)"><Undo2 :size="12" /> wieder zeigen</button>
                </div>
                <ul v-if="k.texte?.length" class="mt-1.5 space-y-0.5 text-xs">
                  <li v-for="(t, i) in k.texte" :key="i" class="[overflow-wrap:anywhere]">
                    <span class="text-mute">{{ TEXTART[t.art] }}:</span>
                    <template v-if="t.art === 'geaendert'"> <span class="text-[#dc2626] line-through">{{ t.alt }}</span> → <span class="font-medium text-[#16a34a]">{{ t.neu }}</span></template>
                    <span v-else-if="t.art === 'neu'" class="font-medium text-[#16a34a]"> {{ t.neu }}</span>
                    <span v-else class="text-[#dc2626] line-through"> {{ t.alt }}</span>
                  </li>
                </ul>
              </li>
            </ol>
          </aside>
        </div>

        <!-- 3D-Modell -->
        <div v-show="reiter === 'modell'" class="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_380px]">
          <section class="min-h-0 p-3">
            <div v-if="mStand" class="grid h-full place-items-center text-sm text-mute"><span class="inline-flex items-center gap-2"><Loader :size="16" class="animate-spin" /> {{ STAND[mStand] || 'Vergleich läuft …' }}</span></div>
            <div v-else-if="mFehler" class="m-3 flex items-start gap-2 rounded-xl bg-warn/10 p-3 text-sm text-warn"><AlertTriangle :size="15" class="mt-0.5 shrink-0" /> {{ mFehler }}</div>
            <ModellVergleichAnsicht v-else-if="m && reiter === 'modell'" :netze="m.netze" :ergebnis="m.ergebnis" :alt-zeigen="altZeigen" :fokus="mFokus" />
          </section>
          <aside v-if="mErg" class="min-h-0 space-y-3 overflow-auto border-l border-line p-4 text-sm">
            <div class="rounded-xl px-3 py-2" :class="mErg.identisch ? 'bg-ok/10 text-ok' : 'bg-warn/10 text-warn'">
              <div class="flex items-center gap-2 font-semibold"><component :is="mErg.identisch ? CheckCircle2 : AlertTriangle" :size="16" /> {{ mErg.identisch ? 'Geometrisch identisch' : 'Geometrie geändert' }}</div>
              <div class="mt-0.5 text-xs">größte Abweichung {{ mErg.ueberGrenze ? `über ${mm(mErg.maxAbweichung)}` : mm(mErg.maxAbweichung) }} · Messgenauigkeit ±{{ mm(mErg.genauigkeit) }}, ab {{ mm(mErg.toleranz) }} zählt es als Änderung</div>
            </div>
            <p v-if="mErg.verschoben" class="flex items-start gap-2 rounded-xl bg-surface2 px-3 py-2 text-xs"><Layers :size="14" class="mt-0.5 shrink-0 text-accent" /> Das neue Modell hat einen anderen Nullpunkt (versetzt um {{ mErg.verschoben.map((x) => zahl(x, 3)).join(' / ') }} mm); das ist herausgerechnet.</p>
            <dl class="grid grid-cols-[auto_1fr_1fr] gap-x-3 gap-y-1 text-xs tnum">
              <dt /><dd class="font-medium text-accent">{{ revText(alt) }}</dd><dd class="font-medium text-ok">{{ revText(neu) }}</dd>
              <dt class="text-mute">Außenmaße</dt><dd>{{ mErg.abmessungen.alt.map((x) => zahl(x, 3)).join(' × ') }}</dd><dd :class="mErg.abmessungen.alt.join() !== mErg.abmessungen.neu.join() ? 'font-semibold text-warn' : ''">{{ mErg.abmessungen.neu.map((x) => zahl(x, 3)).join(' × ') }}</dd>
              <dt class="text-mute">Volumen</dt><dd>{{ zahl(mErg.volumen.alt, 3) }} mm³</dd><dd :class="Math.abs(mErg.volumen.alt - mErg.volumen.neu) > 0.01 ? 'font-semibold text-warn' : ''">{{ zahl(mErg.volumen.neu, 3) }} mm³</dd>
              <dt class="text-mute">CAD-Flächen</dt><dd>{{ mErg.flaechen.alt }}</dd><dd :class="mErg.flaechen.alt !== mErg.flaechen.neu ? 'font-semibold text-warn' : ''">{{ mErg.flaechen.neu }}</dd>
            </dl>
            <label v-if="!mErg.identisch" class="flex items-center gap-2 text-xs"><input v-model="altZeigen" type="checkbox" /> altes Modell rot durchscheinend zeigen</label>
            <div v-if="mFlaechen.length">
              <div class="label mb-1">Geänderte Flächen ({{ mFlaechen.length }})</div>
              <ul class="space-y-1">
                <li v-for="(f, i) in mFlaechen.slice(0, 60)" :key="i">
                  <button class="flex w-full items-center gap-2 rounded-lg px-2 py-1 text-left text-xs hover:bg-surface2" @click="mFokus = { ...f }">
                    <span class="h-2.5 w-2.5 shrink-0 rounded-sm" :class="f.seite === 'neu' ? 'bg-[#16a34a]' : 'bg-[#dc2626]'" />
                    <span>{{ f.seite === 'neu' ? 'neu/verändert' : 'vorher' }} · Fläche {{ f.nr + 1 }}</span>
                    <span class="ml-auto tnum text-mute">bis {{ mm(f.max) }}</span>
                  </button>
                </li>
              </ul>
              <p class="mt-1 text-xs text-mute">Nachbarflächen, die nur an der Kante mitwandern, sind blass gezeigt und nicht gelistet.</p>
            </div>
            <p v-else-if="mErg.identisch" class="text-xs text-mute">Ändert sich nur die Zeichnung (Toleranz, Passung, Oberfläche), zeigt das der Reiter „Zeichnung“.</p>
          </aside>
        </div>
      </div>
    </div>
  </Teleport>
</template>
