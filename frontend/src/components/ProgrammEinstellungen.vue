<script setup>
// Welche Dateien als CNC-Programm angenommen werden (Endungen, Größe). Ändern darf nur der Administrator.
import { ref, computed, onMounted } from 'vue';
import { FileCode, Check, RotateCcw } from '@lucide/vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';

const ui = useUi();
const e = ref(null);
const endungen = ref('');
const maxMb = ref(20);
const text = (l) => l.map((x) => `.${x}`).join(', ');
const geaendert = computed(() => !!e.value && (endungen.value !== text(e.value.endungen) || Number(maxMb.value) !== e.value.maxMb));
function setzen(r) { e.value = r; endungen.value = text(r.endungen); maxMb.value = r.maxMb; }
onMounted(async () => { try { setzen(await call('cnc_one.api.programm.einstellungen')); } catch { /* ohne Recht keine Karte */ } });
async function speichern() {
  try {
    setzen(await call('cnc_one.api.programm.einstellungen_speichern', { endungen: endungen.value, max_mb: maxMb.value }));
    ui.toast('Einstellungen für CNC-Programme gespeichert', 'ok');
  } catch (f) { ui.toast(f.message, 'warn'); }
}
</script>

<template>
  <section v-if="e" class="card flex flex-wrap items-center gap-3 px-4 py-3">
    <FileCode :size="16" class="shrink-0 text-accent" />
    <div class="min-w-[220px] flex-1">
      <p class="text-sm font-medium">CNC-Programme</p>
      <p class="text-xs text-mute">Erlaubte Dateiendungen und größte Datei (höchstens {{ e.grenzeMb }} MB). Zeichnungen, Bilder und Modelle sind hier nie erlaubt.<template v-if="!e.darf"> Ändern darf der Administrator.</template></p>
    </div>
    <input v-model="endungen" class="field !w-[26rem] max-w-full !py-1.5 text-sm" aria-label="Erlaubte Endungen" :disabled="!e.darf" />
    <input v-model.number="maxMb" type="number" min="1" :max="e.grenzeMb" class="field !w-20 !py-1.5 text-right text-sm tnum" aria-label="Größte Datei in MB" :disabled="!e.darf" />
    <span class="text-sm text-mute">MB</span>
    <template v-if="e.darf">
      <button type="button" class="btn !py-1.5 text-xs" title="Standard-Endungen einsetzen" @click="endungen = text(e.standard)"><RotateCcw :size="13" /> Standard</button>
      <button type="button" class="btn btn-primary !py-1.5 text-xs" :disabled="!geaendert" :class="geaendert ? '' : 'pointer-events-none opacity-40'" @click="speichern"><Check :size="13" /> Speichern</button>
    </template>
  </section>
</template>
