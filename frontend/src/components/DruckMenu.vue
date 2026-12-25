<script setup>
// Zeichnung drucken oder herunterladen: Original, mit Notizen, ohne Kundendaten (nur die geprüfte geschwärzte Fassung).
// Gedruckt wird aus dem PDF-Betrachter des Browsers in einem neuen Tab.
import { ref, computed, onBeforeUnmount, nextTick } from 'vue';
import { Printer, Download, FileText, StickyNote, ShieldCheck, ShieldAlert } from '@lucide/vue';
import { pdfLaden, pdfDrucken, pdfHerunterladen, dateiName } from '../lib/belegpdf.js';
import { call } from '../data/api.js';
import { useSchwaerzen } from '../stores/schwaerzen.js';
import { useUi } from '../stores/ui.js';

const props = defineProps({
  url: { type: String, required: true },
  name: { type: String, default: '' },
  // Stand aus der offenen Ansicht { markierungen, drehung }; ohne Angabe kommt er beim Öffnen vom Server
  notizen: { type: Object, default: null },
  klein: { type: Boolean, default: false }, // nur das Symbol
});
const sw = useSchwaerzen();
const ui = useUi();
const offen = ref(false);
const knopf = ref(null);
const blatt = ref(null);
const pos = ref({ top: 0, left: 0 });
const vomServer = ref(null);
const eigeneDatei = computed(() => /^\/(private\/)?files\//.test(props.url));
const stand = computed(() => props.notizen ?? vomServer.value ?? { markierungen: [], drehung: 0 });
const anzahl = computed(() => stand.value.markierungen?.length ?? 0);
const fassung = computed(() => (eigeneDatei.value ? sw.stand[props.url] ?? null : null));
const geprueft = computed(() => (fassung.value?.status === 'Freigegeben' && fassung.value.ergebnisUrl ? fassung.value : null));

const wahl = computed(() => {
  const l = [{ id: 'original', titel: 'Original', icon: FileText, url: props.url, name: dateiName(props.name) }];
  const mit = (n) => n.replace(/\.pdf$/i, ' mit Notizen.pdf');
  const n = anzahl.value === 1 ? '1 Eintrag' : `${anzahl.value} Einträge`;
  if (anzahl.value) l.push({ id: 'notizen', titel: 'Mit Notizen und Markierungen', text: n, icon: StickyNote, url: props.url, name: mit(dateiName(props.name)), notizen: true });
  if (geprueft.value) {
    const g = { icon: ShieldCheck, url: geprueft.value.ergebnisUrl, name: dateiName(geprueft.value.ergebnisName) };
    l.push({ id: 'schwarz', titel: 'Geschwärzt (ohne Kundendaten)', ...g });
    if (anzahl.value) l.push({ id: 'schwarz-notizen', titel: 'Geschwärzt mit Notizen', text: 'Notizen vorher auf Kundendaten prüfen', ...g, name: mit(g.name), notizen: true });
  } else if (fassung.value) l.push({ id: 'offen', titel: 'Geschwärzt (ohne Kundendaten)', text: 'erst nach Prüfung und Freigabe', icon: ShieldAlert, aus: true });
  return l;
});

async function erzeugen(w) {
  const bytes = await pdfLaden(w.url);
  const { mitNotizen } = await import('../lib/zeichnungDruck.js');
  return mitNotizen(bytes, JSON.parse(JSON.stringify(stand.value)));
}
async function los(w, holen) {
  offen.value = false;
  try { await holen(w.notizen ? () => erzeugen(w) : w.url, w.name); } catch (e) { ui.toast(e.message, 'warn'); }
}

function platzieren() {
  const r = knopf.value?.getBoundingClientRect();
  if (!r) return;
  const h = blatt.value?.offsetHeight ?? 200;
  const b = blatt.value?.offsetWidth ?? 320;
  pos.value = { top: r.bottom + 4 + h <= window.innerHeight ? r.bottom + 4 : Math.max(8, r.top - 4 - h), left: Math.max(8, Math.min(r.left, window.innerWidth - b - 8)) };
}
function schliessen() { offen.value = false; }
function aussen(e) { if (!knopf.value?.contains(e.target) && !blatt.value?.contains(e.target)) schliessen(); }
function taste(e) { if (e.key === 'Escape' && offen.value) { e.stopPropagation(); schliessen(); } }
function horchen(an) {
  const f = an ? 'addEventListener' : 'removeEventListener';
  document[f]('pointerdown', aussen, true);
  window[f]('keydown', taste, true);
  window[f]('resize', schliessen);
  window[f]('scroll', schliessen, true);
}
async function umschalten() {
  offen.value = !offen.value;
  horchen(offen.value);
  if (!offen.value) return;
  await nextTick();
  platzieren();
  if (!eigeneDatei.value) return;
  await Promise.all([
    sw.statusLaden([props.url]),
    props.notizen ? null : call('cnc_one.api.zeichnung.markierungen', { datei: props.url }).then((d) => { vomServer.value = d; }).catch(() => {}),
  ]);
  await nextTick();
  if (offen.value) platzieren();
}
onBeforeUnmount(() => horchen(false));
</script>

<template>
  <!-- Klassen der Seite liegen am Rahmen; der Knopf füllt ihn ganz aus -->
  <span class="relative">
  <button ref="knopf" type="button" class="inline-flex items-center after:absolute after:inset-0" title="Drucken: Original, mit Notizen oder geschwärzt" aria-haspopup="menu" :aria-expanded="offen" @click.stop="umschalten"><span class="inline-flex items-center gap-1"><Printer :size="klein ? 14 : 15" /><template v-if="!klein"> Drucken</template></span></button>
  <Teleport to="body">
    <div v-if="offen" ref="blatt" class="fixed z-[80] w-[320px] rounded-xl border border-line bg-surface p-1.5 text-sm text-ink shadow-xl" :style="{ top: `${pos.top}px`, left: `${pos.left}px` }" role="menu" aria-label="Zeichnung drucken">
      <div v-for="w in wahl" :key="w.id" class="flex items-center rounded-lg" :class="w.aus ? 'opacity-60' : 'hover:bg-surface2'">
        <button type="button" role="menuitem" class="flex min-w-0 flex-1 items-center gap-2.5 px-2.5 py-2 text-left" :disabled="w.aus" title="Öffnet die PDF in einem neuen Tab, dort auf das Druckersymbol" @click="los(w, pdfDrucken)">
          <component :is="w.icon" :size="15" class="shrink-0 text-mute" /><span>{{ w.titel }}<span v-if="w.text" class="block text-xs text-mute">{{ w.text }}</span></span>
        </button>
        <button v-if="!w.aus" type="button" class="p-2.5 text-mute hover:text-accent" :title="`${w.titel}: herunterladen`" @click="los(w, pdfHerunterladen)"><Download :size="14" /></button>
      </div>
    </div>
  </Teleport>
  </span>
</template>
