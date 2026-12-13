<script setup>
// Workbench als Excel-Tabelle exportieren: vorher wählen, was hinein soll (Preise, Zeiten, Kosten, Staffeln, Zielpreis,
// Angaben, Blatt Arbeitsgänge). Die Auswahl merkt sich CNC One je Benutzer. Die Tabelle stellt lib/workbenchExport.js
// zusammen, der Server schreibt nur die Datei (api/export.py).
import { ref, computed, onMounted } from 'vue';
import { X, FileSpreadsheet, Loader } from '@lucide/vue';
import { AUSWAHL, auswahlVorgabe, exportDaten } from '../lib/workbenchExport.js';
import { einstellung, einstellungSpeichern } from '../data/einstellungen.js';
import { call } from '../data/api.js';
import { repo } from '../data/repo.js';
import { herunterladen } from '../lib/pruefplan/datei.js';
import { useUi } from '../stores/ui.js';

const props = defineProps({
  teile: { type: Array, required: true },
  ergebnisse: { type: Object, required: true },
  info: { type: Object, default: () => ({}) },
});
const emit = defineEmits(['schliessen']);
const ui = useUi();

// gemerkte Auswahl: Kürzel mit Komma, ausgeschaltete mit „!“ davor; neue Punkte bekommen ihre Vorgabe
const gemerkt = (einstellung('workbenchExport') || '').split(',').filter(Boolean);
// (ältere Einstellung ohne „!“: nur die eingeschalteten standen drin, „intern“ gab es noch nicht)
const altesFormat = gemerkt.length > 0 && !gemerkt.some((x) => x.startsWith('!'));
const wahl = ref(Object.fromEntries(AUSWAHL.map((a) => [a.id,
  gemerkt.includes(a.id) || (!gemerkt.includes('!' + a.id) && (altesFormat && a.id !== 'intern' ? false : a.an))])));
const gesperrt = (o) => !!o.braucht && !wahl.value[o.braucht];
const mitStaffeln = computed(() => props.teile.some((t) => t.staffel?.aktiv));

const satzVorgabe = ref(0);
onMounted(async () => {
  const m = await repo.maschinen.liste().catch(() => []);
  satzVorgabe.value = Number(m.find((x) => Number(x.satz) > 0)?.satz) || 0;
});

const arbeitet = ref(false);
async function exportieren() {
  einstellungSpeichern('workbenchExport', AUSWAHL.map((a) => (wahl.value[a.id] ? a.id : '!' + a.id)).join(','));
  arbeitet.value = true;
  try {
    const stand = new Date().toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' });
    const daten = exportDaten(props.teile, props.ergebnisse, { ...props.info, stand, satzVorgabe: satzVorgabe.value }, wahl.value);
    herunterladen(await call('cnc_one.api.export.excel', { daten: JSON.stringify(daten) }));
    emit('schliessen');
  } catch (e) {
    ui.toast(e?.message || 'Der Export hat nicht geklappt.', 'warn');
  } finally { arbeitet.value = false; }
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-3 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <div class="card flex max-h-[92vh] w-[min(520px,98vw)] flex-col overflow-hidden shadow-2xl">
        <header class="flex items-center justify-between gap-3 border-b border-line px-6 py-4">
          <div>
            <h2 class="flex items-center gap-2 text-base font-semibold"><FileSpreadsheet :size="18" class="text-accent" /> Als Excel exportieren</h2>
            <p class="mt-0.5 text-xs text-mute">{{ teile.length }} Bauteil{{ teile.length === 1 ? '' : 'e' }} · aufgebaut wie die Kalkulation der Workbench</p>
          </div>
          <button class="text-mute hover:text-ink" title="Schließen" @click="emit('schliessen')"><X :size="18" /></button>
        </header>
        <div class="space-y-1.5 overflow-auto px-6 py-4">
          <label v-for="o in AUSWAHL" :key="o.id" class="flex items-start gap-3 rounded-xl border px-3.5 py-2.5 transition" :class="[gesperrt(o) ? 'cursor-not-allowed border-line opacity-50' : 'cursor-pointer', !gesperrt(o) && wahl[o.id] ? 'border-accent/50 bg-accent-soft/40' : 'border-line hover:border-accent/30']">
            <input v-model="wahl[o.id]" type="checkbox" class="mt-0.5 accent-[var(--accent)]" :disabled="gesperrt(o)" />
            <span class="min-w-0">
              <span class="block text-sm font-medium">{{ o.label }}<span v-if="o.id === 'staffeln' && !mitStaffeln" class="ml-1.5 text-xs font-normal text-mute">(kein Bauteil mit Staffeln)</span><span v-if="gesperrt(o)" class="ml-1.5 text-xs font-normal text-mute">(nur mit Stundensätzen und Zeiten)</span></span>
              <span class="block text-xs text-mute">{{ o.text }}</span>
            </span>
          </label>
        </div>
        <footer class="flex items-center gap-3 border-t border-line px-6 py-4">
          <span class="text-xs text-mute">Die Auswahl wird gemerkt.</span>
          <button class="btn btn-primary ml-auto" :disabled="arbeitet || !teile.length" @click="exportieren">
            <Loader v-if="arbeitet" :size="15" class="animate-spin" /><FileSpreadsheet v-else :size="15" /> Exportieren
          </button>
        </footer>
      </div>
    </div>
  </Teleport>
</template>
