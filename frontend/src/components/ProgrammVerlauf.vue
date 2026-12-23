<script setup>
// Alle Versionen der CNC-Programme eines Arbeitsgangs: wer, wann, für welche Revision und wo von wann bis wann im Einsatz
// (am Bauteil und in jeder Fertigung). Frühere Versionen lassen sich herunterladen und wieder verwenden.
import { ref, computed, onMounted } from 'vue';
import { FileCode, Eye, Download, RotateCcw, X } from '@lucide/vue';
import { ansehenUrl, downloadUrl, endungVon, groesseText, ortText, RUESTBLATT_ENDUNGEN, verlaufGruppen, zeitText } from '../lib/programme.js';
import { useUi } from '../stores/ui.js';

const props = defineProps({ ag: { type: Object, required: true }, programme: { type: Object, required: true }, darf: { type: Boolean, default: true } });
const emit = defineEmits(['schliessen']);
const ui = useUi();
const liste = ref(null);
const gruppen = computed(() => verlaufGruppen(liste.value));
async function laden() {
  try { liste.value = await props.programme.verlauf(props.ag.id); } catch (e) { ui.toast(e.message, 'warn'); emit('schliessen'); }
}
onMounted(laden);
async function wieder(v) { if (await props.programme.versionVerwenden(props.ag.id, v)) laden(); }
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-[60] grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" role="dialog" aria-label="Verlauf der CNC-Programme" @mousedown.self="emit('schliessen')" @keydown.esc.stop="emit('schliessen')">
      <div class="card flex max-h-[90vh] w-[min(820px,96vw)] flex-col overflow-hidden shadow-2xl">
        <header class="flex items-center justify-between border-b border-line px-6 py-4">
          <div><h2 class="text-base font-semibold">Verlauf der CNC-Programme und Rüstblätter</h2><p class="text-xs text-mute">{{ ag.name || 'Arbeitsgang' }}<template v-if="programme.stand?.fb"> · {{ programme.stand.fb }}</template></p></div>
          <button type="button" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" aria-label="Schließen" @click="emit('schliessen')"><X :size="18" /></button>
        </header>
        <div class="min-h-0 flex-1 space-y-5 overflow-auto px-6 py-5">
          <p v-if="liste === null" class="py-8 text-center text-sm text-mute">Lädt …</p>
          <p v-else-if="!liste.length" class="py-8 text-center text-sm text-mute">Noch keine Programme an diesem Arbeitsgang.</p>
          <section v-for="g in gruppen" :key="g.gruppe">
            <h3 class="mb-2 flex flex-wrap items-center gap-2 text-sm font-semibold"><FileCode :size="15" class="text-accent" /> <span class="[overflow-wrap:anywhere]">{{ g.name }}</span><span v-if="!g.aktiv" class="rounded-full bg-surface2 px-2 py-0.5 text-[11px] font-normal text-mute">hier entfernt</span></h3>
            <div class="divide-y divide-line rounded-xl border border-line">
              <div v-for="v in g.versionen" :key="v.programm" class="flex flex-wrap items-start gap-3 px-3 py-2.5 text-sm">
                <div class="min-w-[220px] flex-1">
                  <div class="flex flex-wrap items-center gap-2">
                    <span class="font-medium tnum">Version {{ v.version }}</span>
                    <span v-if="v.aktiv" class="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">gilt hier</span>
                    <span v-if="v.name !== g.name" class="text-xs text-mute [overflow-wrap:anywhere]">{{ v.name }}</span>
                  </div>
                  <div class="text-xs text-mute [overflow-wrap:anywhere]">{{ v.von }} · {{ zeitText(v.am) }} · {{ groesseText(v.groesse) }}<template v-if="v.revision"> · für Rev. {{ v.revision }}</template><template v-if="v.maschine"> · {{ v.maschine }}</template><template v-if="v.inFertigung"> · hochgeladen in {{ v.inFertigung }}</template></div>
                  <div v-if="v.bemerkung" class="text-xs [overflow-wrap:anywhere]">{{ v.bemerkung }}</div>
                  <ul class="mt-1 space-y-0.5 text-[11.5px]">
                    <li v-for="(o, i) in v.orte" :key="i" class="tnum [overflow-wrap:anywhere]" :class="o.bis ? 'text-mute' : 'text-ok'">{{ ortText(o) }}<template v-if="o.seitVon"> · {{ o.seitVon }}</template></li>
                  </ul>
                </div>
                <span class="flex shrink-0 items-center gap-1.5">
                  <a v-if="RUESTBLATT_ENDUNGEN.includes(endungVon(v.name))" :href="ansehenUrl(v.programm)" target="_blank" class="btn !py-1 !text-xs"><Eye :size="13" /> Ansehen</a>
                  <a :href="downloadUrl(v.programm)" class="btn !py-1 !text-xs"><Download :size="13" /> Herunterladen</a>
                  <button v-if="darf && !v.aktiv" type="button" class="btn !py-1 !text-xs" :disabled="!!programme.beschaeftigt" title="Diese Version gilt hier ab jetzt wieder" @click="wieder(v)"><RotateCcw :size="13" /> Wieder verwenden</button>
                </span>
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
  </Teleport>
</template>
