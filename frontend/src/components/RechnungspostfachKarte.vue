<script setup>
// Eigenes Postfach nur für Eingangsrechnungen (z. B. rechnung@…). Jede Mail darin ist eine Rechnung: Sie kommt in den
// Posteingang (Register Rechnung), jede E-Rechnung und jedes Rechnungs-PDF wird gleich als Eingangsrechnung angelegt.
import { ref, computed, onMounted } from 'vue';
import { Receipt, PlugZap, RefreshCw, Check, AlertTriangle, KeyRound } from '@lucide/vue';
import Toggle from './Toggle.vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import DatumFeld from './DatumFeld.vue';

const ui = useUi();
const p = ref(null);
const stand = ref('');
const passwort = ref('');
const arbeitet = ref('');
const meldung = ref(null);

function uebernehmen(d) { p.value = d; stand.value = JSON.stringify(d); }
const geaendert = computed(() => !!p.value && (JSON.stringify(p.value) !== stand.value || !!passwort.value));
onMounted(async () => {
  try { uebernehmen(await call('cnc_one.api.mail.rechnungspostfach')); } catch (e) { ui.toast(e.message, 'warn'); }
});
function verschluesselungWechseln() {
  const port = { 'SSL/TLS': 993, STARTTLS: 143, 'Ohne (nur Test)': 143 }[p.value.verschluesselung];
  if (port) p.value.imapPort = port;
}
async function speichern(still = false) {
  arbeitet.value = 'speichern';
  try {
    uebernehmen(await call('cnc_one.api.mail.rechnungspostfach_speichern', { daten: { ...p.value, passwort: passwort.value } }));
    passwort.value = '';
    if (!still) ui.toast('Rechnungspostfach gespeichert', 'ok');
    return true;
  } catch (e) {
    ui.toast(e.message, 'warn');
    return false;
  } finally {
    arbeitet.value = '';
  }
}
async function testen() {
  if (geaendert.value && !(await speichern(true))) return;
  arbeitet.value = 'testen';
  meldung.value = null;
  try {
    const r = await call('cnc_one.api.mail.rechnungspostfach_testen');
    meldung.value = { ok: true, text: `Verbindung steht. Im Ordner liegen ${r.mails} Mail${r.mails === 1 ? '' : 's'} seit „Mails ab“ (bzw. den letzten 60 Tagen).` };
  } catch (e) {
    meldung.value = { ok: false, text: e.message };
  } finally {
    arbeitet.value = '';
  }
}
async function abrufen() {
  if (geaendert.value && !(await speichern(true))) return;
  arbeitet.value = 'abrufen';
  meldung.value = null;
  try {
    const r = await call('cnc_one.api.mail.rechnungspostfach_abrufen');
    uebernehmen(r.postfach);
    meldung.value = { ok: true, text: r.neu ? `${r.neu} neue Mail${r.neu === 1 ? '' : 's'} geholt; die Rechnungen stehen unter Eingangsrechnungen.` : 'Keine neuen Mails.' };
  } catch (e) {
    meldung.value = { ok: false, text: e.message };
  } finally {
    arbeitet.value = '';
  }
}
const zeit = (iso) => (iso ? new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : 'noch nie');
</script>

<template>
  <section class="card p-5">
    <div class="mb-1 flex flex-wrap items-center gap-3">
      <h2 class="flex items-center gap-2 text-sm font-semibold"><Receipt :size="16" class="text-accent" /> Rechnungspostfach</h2>
      <Toggle v-if="p" v-model="p.aktiv" klein label="Alle 5 Minuten automatisch abholen" class="ml-auto" />
    </div>
    <p class="mb-4 text-xs text-mute">Ein eigenes Postfach nur für Rechnungen der Lieferanten (z. B. rechnung@…). Hier werden alle Mails geholt, ohne Stichwörter. Jede E-Rechnung und jedes PDF, das nach Rechnung aussieht, wird gleich als Eingangsrechnung angelegt und aus dem Text vorausgefüllt. Kennt CNC One den Rechnungssteller noch nicht, schlägt es ihn als neuen Lieferanten vor. Im Postfach ändert sich nichts.</p>
    <div v-if="!p" class="text-sm text-mute">Wird geladen …</div>
    <template v-else>
      <div class="grid gap-3 sm:grid-cols-2">
        <label class="block"><span class="label mb-1 block">Benutzer (E-Mail-Adresse)</span><input v-model="p.benutzer" class="field" placeholder="rechnung@cnc-hohenstein.de" autocomplete="off" /></label>
        <label class="block"><span class="label mb-1 block">Passwort</span>
          <input v-model="passwort" type="password" class="field" :placeholder="p.passwortGesetzt ? '•••••••• gespeichert, zum Ändern neu eingeben' : 'Passwort des Postfachs'" autocomplete="new-password" /></label>
        <label class="block"><span class="label mb-1 block">Verschlüsselung</span>
          <select v-model="p.verschluesselung" class="field" @change="verschluesselungWechseln"><option>SSL/TLS</option><option>STARTTLS</option><option>Ohne (nur Test)</option></select></label>
        <div class="grid grid-cols-[1fr_90px] gap-3"><label class="block"><span class="label mb-1 block">IMAP-Server</span><input v-model="p.imapServer" class="field" /></label><label class="block"><span class="label mb-1 block">Port</span><input v-model.number="p.imapPort" class="field tnum" /></label></div>
        <label class="block"><span class="label mb-1 block">Ordner</span><input v-model="p.postfachOrdner" class="field" placeholder="INBOX" /></label>
        <label class="block"><span class="label mb-1 block">Nur Mails ab</span><DatumFeld v-model="p.abholenAb" /></label>
      </div>
      <p class="mt-2 flex items-center gap-1.5 text-xs text-mute"><KeyRound :size="13" /> Das Passwort wird verschlüsselt gespeichert und nie wieder angezeigt.</p>
      <div class="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
        <div class="text-sm">
          <div>Letzter Abruf: <span class="tnum">{{ zeit(p.letzterAbruf) }}</span></div>
          <div v-if="p.letzterFehler" class="mt-0.5 flex items-start gap-1.5 text-xs text-warn"><AlertTriangle :size="13" class="mt-0.5 shrink-0" /> {{ p.letzterFehler }}</div>
        </div>
        <div class="ml-auto flex flex-wrap items-center gap-2">
          <span v-if="geaendert" class="flex items-center gap-1.5 text-xs text-warn"><span class="size-1.5 rounded-full bg-warn" /> Nicht gespeichert</span>
          <button type="button" class="btn" :disabled="!!arbeitet" @click="testen"><PlugZap :size="15" /> {{ arbeitet === 'testen' ? 'Teste …' : 'Testen' }}</button>
          <button type="button" class="btn" :disabled="!!arbeitet" @click="abrufen"><RefreshCw :size="15" :class="arbeitet === 'abrufen' ? 'animate-spin' : ''" /> Jetzt abrufen</button>
          <button type="button" class="btn btn-primary" :disabled="!!arbeitet" @click="speichern()"><Check :size="15" /> Speichern</button>
        </div>
        <p v-if="meldung" class="w-full rounded-xl px-3 py-2 text-sm" :class="meldung.ok ? 'bg-ok/10 text-ok' : 'bg-warn/10 text-warn'">{{ meldung.text }}</p>
      </div>
    </template>
  </section>
</template>
