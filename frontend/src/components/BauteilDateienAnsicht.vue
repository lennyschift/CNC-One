<script setup>
// Zeichnung und 3D-Modell eines Bauteils in der Revision eines Belegs (z. B. der bestellten), nur zum Ansehen und Messen.
// Ist am Bauteil inzwischen eine neuere Revision aktuell, steht ein Hinweis darüber.
// `nurGeschwaerzt` (Fertigung): nur die freigegebene Fassung ohne Kundendaten, kein Umschalten aufs Original.
// `aufklappbar`: eingeklappt mit Kopfzeile, offen/zu merkt sich der Browser.
import { computed, defineAsyncComponent, onBeforeUnmount, provide, ref, watch } from 'vue';
import { Box, AlertTriangle, ShieldCheck, ShieldAlert, ChevronDown } from '@lucide/vue';
import { oeffnen, senden } from '../lib/fenster.js';
import { useUi } from '../stores/ui.js';
import SchwaerzenDialog from './SchwaerzenDialog.vue';
import { useSchwaerzen } from '../stores/schwaerzen.js';
import { benutzer } from '../data/repo.js';

const ModelViewer = defineAsyncComponent(() => import('./ModelViewer.vue'));
const DrawingViewer = defineAsyncComponent(() => import('./DrawingViewer.vue'));

const props = defineProps({
  teil: { type: Object, required: true },
  kundeId: { type: String, default: '' },
  nurGeschwaerzt: { type: Boolean, default: false },
  aufklappbar: { type: Boolean, default: false },
  fb: { type: String, default: '' }, // Fertigungsbauteil: dorthin schickt Fusion Programm und Rüstblatt
});
const fusionZiel = computed(() => (props.fb || props.teil.bauteilId ? { bauteil: props.teil.bauteilId || '', fb: props.fb, revision: props.teil.revision || '' } : null));
provide('fusionZiel', fusionZiel);
const SPEICHER = 'fertigung:dateienOffen';
const auf = ref(!props.aufklappbar || (() => { try { return localStorage.getItem(SPEICHER) === '1'; } catch { return false; } })());
function umschalten() {
  auf.value = !auf.value;
  try { localStorage.setItem(SPEICHER, auf.value ? '1' : '0'); } catch { /* privat */ }
}
const dateiname = (url) => decodeURIComponent((url || '').split('/').pop() || '');
// Geschwärzte Fassung der Zeichnung (ohne Kundendaten), wenn freigegeben: in der Fertigung zuerst gezeigt. Wer nur
// die Rolle Fertigung hat, sieht ausschließlich sie.
// Für Benutzer ohne Büro-Rolle liefert der Server in `teil.zeichnung` schon nur die freigegebene Fassung (oder nichts,
// `hatZeichnung` sagt dann, ob es eine gibt); das Original lässt sich für sie auch nicht herunterladen.
const sw = useSchwaerzen();
const rollen = benutzer()?.rollen ?? [];
const nurFertigung = !rollen.some((r) => ['CNC Admin', 'CNC Vertrieb', 'CNC Buchhaltung', 'System Manager'].includes(r));
watch(() => props.teil.zeichnung, (u) => { if (u && !nurFertigung) sw.statusLaden([u]); }, { immediate: true });
const geschwaerzt = computed(() => {
  if (nurFertigung) return props.teil.zeichnung || '';
  const s = sw.stand[props.teil.zeichnung]; return s?.status === 'Freigegeben' ? s.ergebnisUrl : '';
});
const hatZeichnung = computed(() => props.teil.hatZeichnung ?? !!props.teil.zeichnung);
const original = ref(false);
const zeichnungUrl = computed(() => {
  if (props.nurGeschwaerzt) return geschwaerzt.value;
  return geschwaerzt.value && (!original.value || nurFertigung) ? geschwaerzt.value : props.teil.zeichnung;
});
const geladen = computed(() => nurFertigung || !props.teil.zeichnung || props.teil.zeichnung in sw.stand);
// Entwurf (z. B. beim Auftrag automatisch erstellt) noch nicht geprüft: hier prüfen und freigeben
const swStand = computed(() => sw.stand[props.teil.zeichnung] ?? null);
const offen = computed(() => !nurFertigung && /\.pdf$/i.test(props.teil.zeichnung || '') && swStand.value?.status !== 'Freigegeben');
const pruefen = ref(null);
function pruefenOeffnen() {
  const t = props.teil;
  pruefen.value = { url: t.zeichnung, bauteil: t.bauteilId || '', kunde: props.kundeId, revision: t.revision || '', teilenummer: t.teilenummer || '', name: t.name || '', dateiname: dateiname(t.zeichnung) };
}
// 3D-Modell im eigenen Fenster (zweiter Bildschirm), nur zum Ansehen; folgt dem gezeigten Bauteil
const titel = computed(() => [props.teil.teilenummer, props.teil.name].filter(Boolean).join(' · '));
const inhaltM = computed(() => ({ teilId: props.teil.bauteilId, titel: titel.value, url: props.teil.stepDatei || '', name: dateiname(props.teil.stepDatei), nurAnsicht: true, fusionZiel: fusionZiel.value }));
const ui = useUi();
let fensterAuf = false;
function modellFenster() {
  fensterAuf = true;
  if (!oeffnen('modell', inhaltM.value)) ui.toast('Der Browser hat das Fenster blockiert: Pop-ups für CNC One erlauben', 'warn');
}
watch(inhaltM, (v) => { if (fensterAuf) senden('modell', v); });
onBeforeUnmount(() => { fensterAuf = false; });
const andere = computed(() => {
  const t = props.teil;
  return t.revision && t.aktuelleRevision && t.revision.toLowerCase() !== t.aktuelleRevision.toLowerCase();
});
</script>

<template>
  <section class="card" :class="aufklappbar && !auf ? 'px-5 py-3' : 'p-5'">
    <h3 class="flex flex-wrap items-center gap-2 text-sm font-semibold" :class="auf ? 'mb-3' : ''">
      <button v-if="aufklappbar" type="button" class="-ml-1 inline-flex items-center gap-2 rounded-lg px-1 py-0.5 hover:text-accent" :aria-expanded="auf" @click="umschalten">
        <ChevronDown :size="16" class="text-mute transition-transform" :class="auf ? '' : '-rotate-90'" /><Box :size="16" class="text-accent" /> Zeichnung und 3D-Modell
      </button>
      <template v-else><Box :size="16" class="text-accent" /> Zeichnung und 3D-Modell</template>
      <span v-if="teil.revision" class="rounded-full bg-surface2 px-2 py-0.5 text-xs font-medium text-mute">Rev. {{ teil.revision }}</span>
      <span v-if="aufklappbar && !auf" class="text-xs font-normal text-mute">{{ [hatZeichnung ? (geschwaerzt ? 'Zeichnung ohne Kundendaten' : 'Zeichnung noch nicht geschwärzt') : 'keine Zeichnung', teil.stepDatei ? '3D-Modell' : 'kein 3D-Modell'].join(' · ') }}</span>
      <button v-if="offen" type="button" class="ml-auto inline-flex items-center gap-1.5 rounded-full border border-warn/50 bg-warn/10 px-2.5 py-0.5 text-xs font-medium text-warn hover:bg-warn/20" @click="pruefenOeffnen">
        <ShieldAlert :size="13" /> {{ swStand ? 'Schwärzung prüfen' : 'Schwärzen' }}
      </button>
      <span v-if="geschwaerzt && nurGeschwaerzt && auf" class="ml-auto flex items-center gap-1.5 text-xs font-normal"><ShieldCheck :size="13" class="text-ok" /> ohne Kundendaten</span>
      <span v-else-if="geschwaerzt && !nurGeschwaerzt" class="ml-auto flex items-center gap-1.5 text-xs font-normal">
        <ShieldCheck :size="13" class="text-ok" /> {{ zeichnungUrl === geschwaerzt ? 'ohne Kundendaten' : 'Original' }}
        <button v-if="!nurFertigung" type="button" class="rounded-full border border-line px-2 py-0.5 text-mute hover:text-ink" @click="original = !original">{{ original ? 'ohne Kundendaten zeigen' : 'Original zeigen' }}</button>
      </span>
    </h3>
    <template v-if="auf">
    <p v-if="andere" class="mb-3 flex items-start gap-1.5 rounded-xl bg-warn/10 px-3 py-2 text-xs text-warn">
      <AlertTriangle :size="14" class="mt-0.5 shrink-0" />
      <span>Bestellt ist Revision <strong>{{ teil.revision }}</strong>, gezeigt werden deren Dateien. Am Bauteil ist inzwischen Revision <strong>{{ teil.aktuelleRevision }}</strong> aktuell.</span>
    </p>
    <div v-if="hatZeichnung || teil.stepDatei" class="grid gap-4 xl:grid-cols-2">
      <div class="h-[460px] min-w-0">
        <DrawingViewer v-if="hatZeichnung && zeichnungUrl" :key="zeichnungUrl" :url="zeichnungUrl" :name="dateiname(zeichnungUrl)" />
        <div v-else-if="hatZeichnung && !geladen" class="leer">Zeichnung wird geladen …</div>
        <div v-else-if="hatZeichnung" class="leer flex-col gap-1 px-6 text-center">
          <ShieldAlert :size="20" class="text-warn" />
          <span>Die Zeichnung ist noch nicht geschwärzt und geprüft.</span>
          <span class="text-xs">In der Fertigung wird nur die Fassung ohne Kundendaten gezeigt{{ offen ? ': oben „Schwärzen“ bzw. „Schwärzung prüfen“.' : '. Bitte im Büro schwärzen lassen.' }}</span>
        </div>
        <div v-else class="leer">Keine Zeichnung zu dieser Revision</div>
      </div>
      <div class="h-[460px] min-w-0">
        <ModelViewer v-if="teil.stepDatei" :key="teil.stepDatei" :url="teil.stepDatei" :name="dateiname(teil.stepDatei)" nur-ansehen fenster-knopf @fenster="modellFenster" />
        <div v-else class="leer">Kein 3D-Modell zu dieser Revision</div>
      </div>
    </div>
    <p v-else class="text-sm text-mute">Zu diesem Bauteil sind noch keine Zeichnung und kein 3D-Modell abgelegt.</p>
    </template>
  </section>
  <SchwaerzenDialog v-if="pruefen" :eintrag="pruefen" @schliessen="pruefen = null" @freigegeben="pruefen = null" />
</template>

<style scoped>
.leer { display: flex; height: 100%; align-items: center; justify-content: center; border-radius: 1rem; border: 2px dashed var(--line); font-size: 0.875rem; color: var(--mute); }
</style>
