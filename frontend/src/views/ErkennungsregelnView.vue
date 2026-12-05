<script setup>
// Stammdaten → Zeichnungserkennung: der Standard für alle Kunden. Je Regel das Ziel-Feld (Teilenummer, Rohmaterial,
// Oberfläche …), die Art (Stichwort, feste Stelle, Muster) und wo der Wert steht. Die Regeln je Kunde stehen in der
// Kundenmaske (Reiter „Zeichnungen“) und gehen dem Standard vor. Zum Ausprobieren eine Zeichnung (PDF) hineinziehen.
import { ref, computed, onMounted, markRaw } from 'vue';
import { Save, RotateCcw, Info, FileUp, Loader } from '@lucide/vue';
import StammNav from '../components/StammNav.vue';
import FeldRegelnEditor from '../components/FeldRegelnEditor.vue';
import { call } from '../data/api.js';
import { benutzer } from '../data/repo.js';
import { useUi } from '../stores/ui.js';
import { regelnHolen, regelnVergessen, seiteLaden } from '../lib/feldregeln/laden';
import { felderErkennen } from '../lib/feldregeln/erkennen';
import { FELD_ZIELE } from '../lib/feldregeln/regeln';

const ui = useUi();
const istAdmin = computed(() => (benutzer()?.rollen ?? []).some((x) => ['CNC Admin', 'System Manager'].includes(x)));
const regeln = ref(null);
const eigen = ref(false);
const geaendert = ref(false);
const speichert = ref(false);

async function laden() {
  regelnVergessen();
  const r = await regelnHolen(null);
  regeln.value = r.standard;
  eigen.value = r.standardEigen;
  geaendert.value = false;
}
onMounted(() => laden().catch((e) => ui.toast(e.message, 'warn')));

async function speichern(zuruecksetzen = false) {
  if (zuruecksetzen && !confirm('Auf den eingebauten Standard zurücksetzen? Eigene Änderungen am Standard gehen verloren.')) return;
  speichert.value = true;
  try {
    await call('cnc_one.api.zeichnung.standard_speichern', zuruecksetzen ? { zuruecksetzen: 1 } : { regeln: regeln.value });
    await laden();
    ui.toast(zuruecksetzen ? 'Standard zurückgesetzt' : 'Standard gespeichert', 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); } finally { speichert.value = false; }
}

// ---- Probe an einer Zeichnung (nur im Browser, wird nicht gespeichert)
const seite = ref(null);
const probeName = ref('');
const liest = ref(false);
async function probeDatei(file) {
  if (!file || !/\.pdf$/i.test(file.name)) { ui.toast('Bitte eine PDF-Zeichnung', 'warn'); return; }
  liest.value = true;
  const url = URL.createObjectURL(file);
  try {
    seite.value = markRaw(await seiteLaden(url));
    probeName.value = file.name;
  } catch (e) { ui.toast(e.message, 'warn'); } finally { URL.revokeObjectURL(url); liest.value = false; }
}
const ergebnis = computed(() => (seite.value && regeln.value ? felderErkennen(seite.value, [{ quelle: 'Standard', regeln: regeln.value }], probeName.value) : null));
</script>

<template>
  <div class="mx-auto max-w-[1200px]">
    <StammNav />
    <p class="mb-4 flex max-w-[860px] items-start gap-1.5 text-sm text-mute"><Info :size="15" class="mt-0.5 shrink-0" />
      Welche Angabe einer Zeichnung in welches Feld kommt, für alle Kunden. Eigene Regeln eines Kunden (Kundenmaske → Zeichnungen, oder in der Workbench „Anlernen“) gehen vor. Je Feld gilt die erste Regel, die etwas findet.</p>
    <div class="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <section class="card p-4">
        <div class="mb-3 flex flex-wrap items-center gap-2">
          <h2 class="text-sm font-semibold">Standard-Regeln</h2>
          <span class="text-xs text-mute">{{ eigen ? 'geändert' : 'eingebaut' }}</span>
          <template v-if="istAdmin">
            <button v-if="eigen" class="btn ml-auto !py-1 text-xs" :disabled="speichert" @click="speichern(true)"><RotateCcw :size="13" /> Eingebauter Standard</button>
            <button class="btn btn-primary !py-1.5" :class="eigen ? '' : 'ml-auto'" :disabled="speichert || !geaendert" @click="speichern()"><Save :size="14" /> Speichern</button>
          </template>
          <span v-else class="ml-auto text-xs text-mute">Ändern dürfen nur Administratoren.</span>
        </div>
        <div v-if="!regeln" class="flex items-center gap-2 text-sm text-mute"><Loader :size="14" class="animate-spin" /> Lädt …</div>
        <FeldRegelnEditor v-else :regeln="regeln" :seite="seite" :darf="istAdmin" @geaendert="geaendert = true" />
      </section>
      <aside class="card h-fit p-4" @dragover.prevent @drop.prevent="probeDatei($event.dataTransfer.files[0])">
        <h2 class="mb-2 text-sm font-semibold">Ausprobieren</h2>
        <label class="flex cursor-pointer flex-col items-center gap-1 rounded-xl border border-dashed border-line px-3 py-5 text-center text-xs text-mute hover:border-accent">
          <Loader v-if="liest" :size="20" class="animate-spin" /><FileUp v-else :size="20" />
          <span>{{ probeName || 'Zeichnung (PDF) hierher ziehen oder wählen' }}</span>
          <input type="file" accept=".pdf,application/pdf" class="hidden" @change="probeDatei($event.target.files[0]); $event.target.value = ''" />
        </label>
        <div v-if="ergebnis" class="mt-3 space-y-1.5 text-sm">
          <div v-for="f in FELD_ZIELE" :key="f.id" class="border-t border-line pt-1.5 first:border-0">
            <span class="text-xs text-mute">{{ f.label }}</span>
            <span class="block break-words">{{ ergebnis.felder[f.id]?.wert ?? '–' }}</span>
          </div>
          <p class="pt-1 text-[11px] text-mute">Jede Regel links zeigt jetzt, was sie in dieser Zeichnung findet. Die Datei wird nicht gespeichert.</p>
        </div>
      </aside>
    </div>
  </div>
</template>
