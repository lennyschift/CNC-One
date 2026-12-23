<script setup>
// Anhänge einer Mail, die beim Abruf nicht übernommen wurden, von Hand holen: aus dem Postfach oder vom Computer.
// Je Datei steht dabei, warum sie nicht kam; Fragliches braucht einen eigenen Haken, Programme bleiben gesperrt
// (Regeln: logic/anhang_holen.py).
import { ref, reactive, computed, onMounted } from 'vue';
import { X, Loader, ShieldAlert, AlertTriangle, CheckCircle2, Ban, Download, FileUp, MailWarning } from '@lucide/vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';

const props = defineProps({ nachricht: { type: String, required: true } });
const emit = defineEmits(['schliessen', 'geaendert']);
const ui = useUi();
const MAX_BYTES = 20 * 1024 * 1024;

const laedt = ref(true);
const arbeitet = ref(false);
const fehler = ref('');
const stand = ref({ gefunden: false, warnung: '', dateien: [] });
const gewaehlt = reactive({}); // Nummer → true
const hoch = ref(null); // Dateien vom Computer, die eine Bestätigung brauchen: { dateien, offen }

const STUFE = {
  da: { icon: CheckCircle2, farbe: 'text-ok', text: 'schon übernommen' },
  ok: { icon: CheckCircle2, farbe: 'text-ok', text: 'geprüft, in Ordnung' },
  frage: { icon: AlertTriangle, farbe: 'text-warn', text: 'nur übernehmen, wenn du die Datei erwartest' },
  inhalt: { icon: AlertTriangle, farbe: 'text-warn', text: 'nur die Zeichnungen und 3D-Modelle daraus' },
  gesperrt: { icon: Ban, farbe: 'text-accent', text: 'bleibt gesperrt' },
};
const waehlbar = (x) => ['ok', 'frage', 'inhalt'].includes(x.stufe);
const auswahl = computed(() => stand.value.dateien.filter((x) => gewaehlt[x.nr] && waehlbar(x)));
const offen = computed(() => stand.value.dateien.filter(waehlbar));
const groesse = (b) => (b > 1048576 ? `${(b / 1048576).toFixed(1).replace('.', ',')} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

async function pruefen() {
  laedt.value = true;
  fehler.value = '';
  try {
    stand.value = await call('cnc_one.api.mail.anhaenge_pruefen', { nachricht: props.nachricht });
    for (const k of Object.keys(gewaehlt)) delete gewaehlt[k];
    // Unbedenkliches ist vorgewählt, Fragliches nie
    if (!stand.value.warnung) for (const x of stand.value.dateien) if (x.stufe === 'ok') gewaehlt[x.nr] = true;
  } catch (e) { fehler.value = e.message; }
  laedt.value = false;
}
onMounted(pruefen);

function melden(r) {
  ui.toast(r.uebernommen ? `${r.uebernommen} Datei${r.uebernommen === 1 ? '' : 'en'} übernommen` : 'Nichts Neues übernommen', r.uebernommen ? 'ok' : 'info');
  emit('geaendert');
}
async function holen() {
  if (arbeitet.value || !auswahl.value.length) return;
  arbeitet.value = true;
  try {
    const nummern = auswahl.value.map((x) => x.nr);
    const r = await call('cnc_one.api.mail.anhaenge_nachholen', { nachricht: props.nachricht, nummern, bestaetigt: auswahl.value.filter((x) => x.stufe !== 'ok').map((x) => x.nr) });
    melden(r);
    await pruefen();
    if (!offen.value.length && !fehler.value) emit('schliessen');
  } catch (e) { ui.toast(e.message, 'warn'); }
  arbeitet.value = false;
}

async function vomComputer(liste) {
  const dateien = [];
  let summe = 0;
  for (const f of liste) {
    summe += f.size;
    if (dateien.length >= 10 || summe > MAX_BYTES) { ui.toast('Höchstens 10 Dateien und zusammen 20 MB', 'warn'); return; }
    const bytes = new Uint8Array(await f.arrayBuffer());
    let s = '';
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    dateien.push({ name: f.name, inhalt: btoa(s) });
  }
  if (dateien.length) await hochladen(dateien, false);
}
async function hochladen(dateien, bestaetigt) {
  arbeitet.value = true;
  try {
    const r = await call('cnc_one.api.mail.anhaenge_hochladen', { nachricht: props.nachricht, anhaenge: dateien, bestaetigt: bestaetigt ? 1 : 0 });
    if (r.offen.length) hoch.value = { dateien, offen: r.offen };
    else { hoch.value = null; melden(r); emit('schliessen'); }
  } catch (e) { ui.toast(e.message, 'warn'); }
  arbeitet.value = false;
}
// Gesperrtes weglassen, den Rest mit Bestätigung übernehmen
const hochUebrig = computed(() => (hoch.value ? hoch.value.dateien.filter((_f, i) => hoch.value.offen.find((x) => x.nr === String(i))?.stufe !== 'gesperrt') : []));
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <div class="card flex max-h-[90vh] w-[min(680px,96vw)] flex-col overflow-hidden shadow-2xl" role="dialog" aria-label="Anhänge holen">
        <header class="flex items-start justify-between gap-3 border-b border-line px-6 py-4">
          <div><h2 class="text-base font-semibold">Anhänge dieser Mail</h2><p class="text-xs text-mute">Was beim automatischen Abruf nicht übernommen wurde, holst du hier von Hand.</p></div>
          <button type="button" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen" @click="emit('schliessen')"><X :size="18" /></button>
        </header>
        <div class="min-h-0 flex-1 space-y-3 overflow-auto px-6 py-5">
          <p v-if="stand.warnung" class="flex items-start gap-2 rounded-xl border border-accent/40 bg-accent-soft px-3 py-2 text-sm text-accent"><ShieldAlert :size="16" class="mt-0.5 shrink-0" /> {{ stand.warnung }} Frag im Zweifel telefonisch nach, bevor du etwas übernimmst.</p>
          <p v-if="laedt" class="flex items-center justify-center gap-2 py-8 text-sm text-mute"><Loader :size="16" class="animate-spin" /> Mail wird im Postfach gesucht …</p>
          <p v-else-if="fehler" class="flex items-start gap-2 text-sm text-warn"><MailWarning :size="16" class="mt-0.5 shrink-0" /> {{ fehler }}</p>
          <p v-else-if="!stand.gefunden" class="flex items-start gap-2 text-sm text-warn"><MailWarning :size="16" class="mt-0.5 shrink-0" /> Diese Mail liegt nicht mehr im Postfach. Hast du die Datei gespeichert, füge sie unten vom Computer hinzu.</p>
          <p v-else-if="!stand.dateien.length" class="py-4 text-center text-sm text-mute">Diese Mail hat keine Anhänge.</p>
          <template v-else>
            <label v-for="x in stand.dateien" :key="x.nr" class="flex items-start gap-3 rounded-xl border border-line p-3" :class="[waehlbar(x) ? 'cursor-pointer hover:border-accent/40' : 'bg-surface2', x.aus ? 'ml-6' : '']">
              <input v-model="gewaehlt[x.nr]" type="checkbox" class="mt-0.5 h-4 w-4 accent-[var(--accent)]" :disabled="!waehlbar(x)" />
              <span class="min-w-0 flex-1">
                <span class="block break-all text-sm font-medium">{{ x.name }} <span class="text-xs font-normal text-mute tnum">{{ groesse(x.groesse) }}</span></span>
                <span v-if="x.aus" class="block break-all text-xs text-mute">aus {{ x.aus }}</span>
                <span class="mt-0.5 flex items-start gap-1.5 text-xs" :class="STUFE[x.stufe].farbe"><component :is="STUFE[x.stufe].icon" :size="13" class="mt-0.5 shrink-0" /><span>{{ x.grund ? `${x.grund} – ` : '' }}{{ STUFE[x.stufe].text }}</span></span>
              </span>
            </label>
          </template>

          <div v-if="hoch" class="rounded-xl border border-warn/50 p-3 text-sm">
            <p class="font-medium">Bitte prüfen, bevor die Dateien übernommen werden:</p>
            <p v-for="x in hoch.offen.filter((o) => o.grund)" :key="x.nr" class="mt-1 break-words text-xs" :class="STUFE[x.stufe].farbe">{{ x.name }}: {{ x.grund }} – {{ STUFE[x.stufe].text }}</p>
            <div class="mt-3 flex gap-2">
              <button v-if="hochUebrig.length" type="button" class="btn !py-1 text-xs" :disabled="arbeitet" @click="hochladen(hochUebrig, true)">{{ hochUebrig.length === hoch.dateien.length ? 'Trotzdem übernehmen' : 'Ohne die gesperrten übernehmen' }}</button>
              <button type="button" class="btn !py-1 text-xs" @click="hoch = null">Abbrechen</button>
            </div>
          </div>
        </div>
        <footer class="flex flex-wrap items-center gap-2 border-t border-line bg-surface2 px-6 py-4">
          <label class="btn cursor-pointer" :class="arbeitet ? 'pointer-events-none opacity-60' : ''" title="Datei selbst hinzufügen, z. B. aus Outlook gespeichert und entpackt"><FileUp :size="15" /> Vom Computer
            <input type="file" multiple class="hidden" @change="vomComputer([...$event.target.files]); $event.target.value = ''" /></label>
          <span class="ml-auto" />
          <button type="button" class="btn" @click="emit('schliessen')">Schließen</button>
          <button type="button" class="btn btn-primary" :disabled="arbeitet || laedt || !auswahl.length" @click="holen"><Loader v-if="arbeitet" :size="15" class="animate-spin" /><Download v-else :size="15" /> {{ auswahl.length ? `${auswahl.length} übernehmen` : 'Übernehmen' }}</button>
        </footer>
      </div>
    </div>
  </Teleport>
</template>
