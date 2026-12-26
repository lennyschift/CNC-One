<script setup>
// Verbindung zu Fusion: je CAM-PC ein eigener Schlüssel. Er gilt für die Modelle, die du an Fusion schickst, und zum
// Zurückschicken von CNC-Programm und Rüstblatt, nicht für den Rest von CNC One, und lässt sich je PC sperren. Der Schlüssel steht nur im Einrichtungsbefehl (einmal
// sichtbar); CNC One speichert nur seinen Fingerabdruck.
import { ref, onMounted, onBeforeUnmount } from 'vue';
import { Copy, Plus, PlugZap, CheckCircle2, Circle, Monitor, Ban, ShieldCheck, RefreshCw } from '@lucide/vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';

const ui = useUi();
const stand = ref(null);
const neuName = ref('');
const neuOffen = ref(false);
const befehl = ref(null); // { pc, text }
const sperrFrage = ref('');
const aktualOffen = ref(false);
let uhr = null;

async function laden() {
  try { stand.value = await call('cnc_one.api.fusion.zugaenge'); } catch { /* ohne Status weiter */ }
}
onMounted(() => { laden(); uhr = setInterval(laden, 5000); });
onBeforeUnmount(() => clearInterval(uhr));

async function einrichten() {
  try {
    const r = await call('cnc_one.api.fusion.einrichten', { bezeichnung: neuName.value });
    befehl.value = { pc: r.zugang.bezeichnung, text: r.befehl };
    neuName.value = '';
    neuOffen.value = false;
    await laden();
  } catch (e) { ui.toast(e.message, 'warn'); }
}
async function sperren(z) {
  if (sperrFrage.value !== z.id) { sperrFrage.value = z.id; return; }
  sperrFrage.value = '';
  try { stand.value = await call('cnc_one.api.fusion.sperren', { id: z.id }); ui.toast(`${z.bezeichnung} gesperrt`, 'ok'); } catch (e) { ui.toast(e.message, 'warn'); }
}
async function kopieren(text = befehl.value.text) {
  try { await navigator.clipboard.writeText(text); ui.toast('Befehl kopiert', 'ok'); } catch { ui.toast('Bitte den Befehl markieren und kopieren', 'warn'); }
}
const zeit = (t) => (t ? new Date(t * 1000).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' }) : 'noch nie');
</script>

<template>
  <section class="card p-5">
    <h2 class="mb-1 flex items-center gap-2 text-sm font-semibold">
      <span class="grid h-4 w-4 place-items-center rounded-[4px] bg-[#f47b20] text-[10px] font-bold leading-none text-white">F</span> Fusion
      <span v-if="stand?.verbunden" class="ml-auto inline-flex items-center gap-1 text-xs font-normal text-ok"><CheckCircle2 :size="14" /> verbunden</span>
      <span v-else class="ml-auto inline-flex items-center gap-1 text-xs font-normal text-mute"><Circle :size="14" /> {{ stand?.zugaenge?.length ? 'gerade nicht verbunden' : 'nicht eingerichtet' }}</span>
    </h2>
    <p class="mb-3 text-xs text-mute">Mit dem Add-in „CNC One“ öffnet der Knopf <strong>In Fusion öffnen</strong> im 3D-Viewer das STEP-Modell direkt in deinem Fusion, ohne Herunterladen. Nach dem Postprozess schickt Fusion das CNC-Programm und ein Bild der Aufspannung (Rüstblatt) von selbst an den Arbeitsgang; beim ersten Mal fragt es, welche Aufspannung welcher Arbeitsgang ist. Jeder CAM-PC bekommt einen eigenen Schlüssel.</p>

    <!-- eingerichtete PCs -->
    <ul v-if="stand?.zugaenge?.length" class="mb-3 divide-y divide-line rounded-xl border border-line">
      <li v-for="z in stand.zugaenge" :key="z.id" class="flex items-center gap-3 px-3 py-2 text-sm">
        <Monitor :size="15" class="shrink-0" :class="z.verbunden ? 'text-ok' : 'text-mute'" />
        <span class="min-w-0 flex-1"><span class="block truncate font-medium">{{ z.bezeichnung }}</span><span class="block text-[11px] text-mute">{{ z.verbunden ? 'verbunden' : `zuletzt verbunden: ${zeit(z.zuletzt)}` }}</span></span>
        <button type="button" class="btn !py-1 text-xs" :class="sperrFrage === z.id ? '!border-accent !text-accent' : '!text-mute'" @click="sperren(z)"><Ban :size="13" /> {{ sperrFrage === z.id ? 'Wirklich sperren?' : 'Sperren' }}</button>
      </li>
    </ul>

    <div v-if="stand?.zugaenge?.length && stand.aktualisieren" class="mb-3 text-xs">
      <button type="button" class="inline-flex items-center gap-1 text-mute hover:text-ink" @click="aktualOffen = !aktualOffen"><RefreshCw :size="13" /> Add-in auf einem PC aktualisieren</button>
      <div v-if="aktualOffen" class="mt-2 space-y-2 rounded-xl border border-line p-3">
        <p class="text-mute">Einmal nötig für „Programm und Rüstblatt automatisch senden“, danach fragt das Add-in beim Start von Fusion selbst nach neuen Fassungen. Auf dem CAM-PC in PowerShell einfügen, Enter, dann Fusion neu starten. Der Schlüssel des PCs bleibt.</p>
        <div class="relative">
          <pre class="max-h-32 overflow-auto whitespace-pre-wrap break-all rounded-xl bg-surface p-3 pr-12 text-[11px] leading-snug">{{ stand.aktualisieren }}</pre>
          <button type="button" class="btn absolute right-2 top-2 !px-2 !py-1" title="Kopieren" @click="kopieren(stand.aktualisieren)"><Copy :size="14" /></button>
        </div>
      </div>
    </div>

    <div v-if="neuOffen" class="flex flex-wrap items-center gap-2">
      <input v-model="neuName" class="field !w-60" placeholder="Name des PCs, z. B. CAM-PC Halle" @keydown.enter.prevent="einrichten" />
      <button type="button" class="btn btn-primary" :disabled="!neuName.trim()" @click="einrichten">Schlüssel erzeugen</button>
      <button type="button" class="btn" @click="neuOffen = false">Abbrechen</button>
    </div>
    <button v-else type="button" class="btn" @click="neuOffen = true"><Plus :size="15" /> PC einrichten</button>

    <div v-if="befehl" class="mt-4 space-y-3 rounded-xl border border-accent/30 bg-accent-soft/30 p-4 text-sm">
      <p class="font-medium">Befehl für „{{ befehl.pc }}“: nur jetzt sichtbar</p>
      <ol class="list-decimal space-y-1.5 pl-5 text-xs leading-relaxed">
        <li>Auf <strong>diesem</strong> CAM-PC Windows PowerShell öffnen (Startmenü → „PowerShell“, als normaler Benutzer).</li>
        <li>Den Befehl kopieren, dort einfügen und mit Enter ausführen. Er legt das Add-in in den Add-in-Ordner von Fusion.</li>
        <li>Fusion neu starten. Das Add-in startet von selbst; hier steht dann „verbunden“.</li>
      </ol>
      <div class="relative">
        <pre class="max-h-40 overflow-auto whitespace-pre-wrap break-all rounded-xl bg-surface p-3 pr-12 text-[11px] leading-snug">{{ befehl.text }}</pre>
        <button type="button" class="btn absolute right-2 top-2 !px-2 !py-1" title="Kopieren" @click="kopieren()"><Copy :size="14" /></button>
      </div>
      <p class="flex items-start gap-1.5 text-xs text-mute"><PlugZap :size="14" class="mt-0.5 shrink-0" /> Weitere PCs: jeweils „PC einrichten“ mit eigenem Namen. Den Befehl nicht weitergeben und nirgends ablegen.</p>
    </div>
    <p class="mt-3 flex items-start gap-1.5 text-[11px] text-mute"><ShieldCheck :size="13" class="mt-0.5 shrink-0" /> Der Schlüssel eines PCs erlaubt nur, Modelle abzuholen, die du gerade an Fusion schickst, Bauteile und ihre Arbeitsgänge zu suchen, dort Programme und Rüstblätter anzuhängen und bei einem Bauteil ohne eigenen Arbeitsgang den Arbeitsplan anzulegen, sonst nichts in CNC One. Gespeichert ist nur sein Fingerabdruck; ein gesperrter PC kann sofort nichts mehr.</p>
  </section>
</template>
