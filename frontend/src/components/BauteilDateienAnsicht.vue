<script setup>
// Zeichnung und 3D-Modell eines Bauteils in der Revision eines Belegs (z. B. der bestellten), nur zum Ansehen und Messen.
// Ist am Bauteil inzwischen eine neuere Revision aktuell, steht ein Hinweis darüber.
import { computed, defineAsyncComponent, ref, watch } from 'vue';
import { Box, AlertTriangle, ShieldCheck, ShieldAlert } from '@lucide/vue';
import SchwaerzenDialog from './SchwaerzenDialog.vue';
import { useSchwaerzen } from '../stores/schwaerzen.js';
import { benutzer } from '../data/repo.js';

const ModelViewer = defineAsyncComponent(() => import('./ModelViewer.vue'));
const DrawingViewer = defineAsyncComponent(() => import('./DrawingViewer.vue'));

const props = defineProps({ teil: { type: Object, required: true }, kundeId: { type: String, default: '' } });
const dateiname = (url) => decodeURIComponent((url || '').split('/').pop() || '');
// Geschwärzte Fassung der Zeichnung (ohne Kundendaten), wenn freigegeben: in der Fertigung zuerst gezeigt. Wer nur
// die Rolle Fertigung hat, sieht ausschließlich sie.
const sw = useSchwaerzen();
watch(() => props.teil.zeichnung, (u) => { if (u) sw.statusLaden([u]); }, { immediate: true });
const geschwaerzt = computed(() => { const s = sw.stand[props.teil.zeichnung]; return s?.status === 'Freigegeben' ? s.ergebnisUrl : ''; });
const rollen = benutzer()?.rollen ?? [];
const nurFertigung = !rollen.some((r) => ['CNC Admin', 'CNC Vertrieb', 'System Manager'].includes(r));
const original = ref(false);
const zeichnungUrl = computed(() => (geschwaerzt.value && (!original.value || nurFertigung) ? geschwaerzt.value : props.teil.zeichnung));
// Entwurf (z. B. beim Auftrag automatisch erstellt) noch nicht geprüft: hier prüfen und freigeben
const swStand = computed(() => sw.stand[props.teil.zeichnung] ?? null);
const offen = computed(() => !nurFertigung && /\.pdf$/i.test(props.teil.zeichnung || '') && swStand.value?.status !== 'Freigegeben');
const pruefen = ref(null);
function pruefenOeffnen() {
  const t = props.teil;
  pruefen.value = { url: t.zeichnung, bauteil: t.bauteilId || '', kunde: props.kundeId, revision: t.revision || '', teilenummer: t.teilenummer || '', name: t.name || '', dateiname: dateiname(t.zeichnung) };
}
const andere = computed(() => {
  const t = props.teil;
  return t.revision && t.aktuelleRevision && t.revision.toLowerCase() !== t.aktuelleRevision.toLowerCase();
});
</script>

<template>
  <section class="card p-5">
    <h3 class="mb-3 flex flex-wrap items-center gap-2 text-sm font-semibold">
      <Box :size="16" class="text-accent" /> Zeichnung und 3D-Modell
      <span v-if="teil.revision" class="rounded-full bg-surface2 px-2 py-0.5 text-xs font-medium text-mute">Rev. {{ teil.revision }}</span>
      <button v-if="offen" type="button" class="ml-auto inline-flex items-center gap-1.5 rounded-full border border-warn/50 bg-warn/10 px-2.5 py-0.5 text-xs font-medium text-warn hover:bg-warn/20" @click="pruefenOeffnen">
        <ShieldAlert :size="13" /> {{ swStand ? 'Schwärzung prüfen' : 'Schwärzen' }}
      </button>
      <span v-if="geschwaerzt" class="ml-auto flex items-center gap-1.5 text-xs font-normal">
        <ShieldCheck :size="13" class="text-ok" /> {{ zeichnungUrl === geschwaerzt ? 'ohne Kundendaten' : 'Original' }}
        <button v-if="!nurFertigung" type="button" class="rounded-full border border-line px-2 py-0.5 text-mute hover:text-ink" @click="original = !original">{{ original ? 'ohne Kundendaten zeigen' : 'Original zeigen' }}</button>
      </span>
    </h3>
    <p v-if="andere" class="mb-3 flex items-start gap-1.5 rounded-xl bg-warn/10 px-3 py-2 text-xs text-warn">
      <AlertTriangle :size="14" class="mt-0.5 shrink-0" />
      <span>Bestellt ist Revision <strong>{{ teil.revision }}</strong>, gezeigt werden deren Dateien. Am Bauteil ist inzwischen Revision <strong>{{ teil.aktuelleRevision }}</strong> aktuell.</span>
    </p>
    <div v-if="teil.zeichnung || teil.stepDatei" class="grid gap-4 xl:grid-cols-2">
      <div class="h-[460px] min-w-0">
        <DrawingViewer v-if="teil.zeichnung" :key="zeichnungUrl" :url="zeichnungUrl" :name="dateiname(zeichnungUrl)" />
        <div v-else class="leer">Keine Zeichnung zu dieser Revision</div>
      </div>
      <div class="h-[460px] min-w-0">
        <ModelViewer v-if="teil.stepDatei" :key="teil.stepDatei" :url="teil.stepDatei" :name="dateiname(teil.stepDatei)" nur-ansehen />
        <div v-else class="leer">Kein 3D-Modell zu dieser Revision</div>
      </div>
    </div>
    <p v-else class="text-sm text-mute">Zu diesem Bauteil sind noch keine Zeichnung und kein 3D-Modell abgelegt.</p>
  </section>
  <SchwaerzenDialog v-if="pruefen" :eintrag="pruefen" @schliessen="pruefen = null" @freigegeben="pruefen = null" />
</template>

<style scoped>
.leer { display: flex; height: 100%; align-items: center; justify-content: center; border-radius: 1rem; border: 2px dashed var(--line); font-size: 0.875rem; color: var(--mute); }
</style>
