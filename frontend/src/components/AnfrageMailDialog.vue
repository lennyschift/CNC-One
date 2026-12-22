<script setup>
// Lieferantenanfrage per Mail: eine Mail für den ganzen Vorgang, die Lieferanten stehen in BCC und sehen sich nicht.
// An, CC, BCC, Betreff und Text sind frei änderbar; {tabelle} im Text wird zur Tabelle der Positionen.
import { ref, computed, onMounted, watch, onBeforeUnmount } from 'vue';
import { X, Send, AlertTriangle, Loader, EyeOff, Table2, Eye, ShieldCheck, ShieldAlert, FileText, CalendarClock } from '@lucide/vue';
import SchwaerzenDialog from './SchwaerzenDialog.vue';
import { useSchwaerzen } from '../stores/schwaerzen.js';
import { call } from '../data/api.js';
import Toggle from './Toggle.vue';
import MailHtml from './MailHtml.vue';
import { benutzer } from '../data/repo.js';
import { useAnfragen } from '../stores/anfragen.js';
import { useUi } from '../stores/ui.js';
import DatumFeld from './DatumFeld.vue';
import TabelleAnpassenDialog from './TabelleAnpassenDialog.vue';
import MailFeld from './MailFeld.vue';

const props = defineProps({ vorgang: { type: String, required: true } });
const emit = defineEmits(['schliessen', 'gesendet']);
const ui = useUi();
const anfragen = useAnfragen();

const v = ref(null);
const sendet = ref(false);
const zeichnungen = ref(true);
const modelle = ref(false);
const textfeld = ref(null);
const anpassen = ref(false);
const istAdmin = (benutzer()?.rollen ?? []).some((x) => ['CNC Admin', 'System Manager'].includes(x));

onMounted(async () => {
  try { v.value = await call('cnc_one.api.anfrage.mail_vorschlag', { vorgang: props.vorgang }); } catch (e) { ui.toast(e.message, 'warn'); emit('schliessen'); return; }
  // Zeichnungen gehen nur geschwärzt und geprüft an Partner: fehlende Fassungen jetzt im Hintergrund erzeugen
  if (v.value.zeichnungenListe?.length) sw.automatisch(v.value.zeichnungenListe);
});

// ---- Geschwärzte Zeichnungen
const sw = useSchwaerzen();
const pruefen = ref(null);
const zStatus = (z) => {
  const s = sw.stand[z.url];
  const a = sw.arbeit[z.url];
  if (s?.status === 'Freigegeben') return { ok: true, text: `geprüft von ${s.geprueftVon}`, farbe: 'text-ok' };
  if (a) return { ok: false, text: a.text, farbe: a.phase === 'fehler' ? 'text-accent' : 'text-mute', laeuft: a.phase !== 'fehler' };
  if (s?.status === 'Ungeprüft') return { ok: false, text: s.pruefungBestanden ? 'geschwärzt, bitte prüfen' : 'Prüfung nicht bestanden', farbe: 'text-warn' };
  return { ok: false, text: 'noch nicht geschwärzt', farbe: 'text-mute' };
};
const zeichnungenOk = computed(() => !zeichnungen.value || !(v.value?.zeichnungenListe?.length) || v.value.zeichnungenListe.every((z) => zStatus(z).ok));

// Gewünschter Liefertermin je Position (für alle Lieferanten gleich); steht als Spalte in der Tabelle
const alleTermin = ref('');
async function termineSetzen(termine, alle = '') {
  try {
    const r = await call('cnc_one.api.anfrage.liefertermine', { vorgang: props.vorgang, termine: JSON.stringify(termine), alle });
    anfragen.alleEinsetzen(r);
    const neu = r[0]?.positionen ?? [];
    for (const p of v.value.positionen ?? []) p.liefertermin = neu.find((x) => x.key === p.key)?.liefertermin ?? p.liefertermin;
    vorschauNeu();
  } catch (e) { ui.toast(e.message, 'warn'); }
}
function fuerAlle() { if (alleTermin.value) termineSetzen({}, alleTermin.value); }

// Vorschau: die Mail genau so, wie sie verschickt wird (HTML vom Server, Tabelle an der Stelle {tabelle})
const html = ref('');
let zeitgeber = null;
let nr = 0;
const vorschauNeu = () => vorschauLaden(v.value?.text);
watch(() => v.value?.text, (text) => vorschauLaden(text));
function vorschauLaden(text) {
  if (text == null) return;
  clearTimeout(zeitgeber);
  zeitgeber = setTimeout(async () => {
    const meins = ++nr;
    try {
      const r = await call('cnc_one.api.anfrage.mail_ansehen', { vorgang: props.vorgang, text });
      if (meins === nr) html.value = r.html;
    } catch { /* nur Vorschau */ }
  }, html.value ? 300 : 0);
}
onBeforeUnmount(() => clearTimeout(zeitgeber));

// Platzhalter für die Tabelle an der Cursorstelle einsetzen (falls er gelöscht wurde)
function tabelleEinfuegen() {
  const el = textfeld.value;
  const pos = el?.selectionStart ?? v.value.text.length;
  v.value.text = `${v.value.text.slice(0, pos)}{tabelle}${v.value.text.slice(pos)}`;
}

async function senden() {
  sendet.value = true;
  try {
    const r = await call('cnc_one.api.anfrage.mail_senden', {
      vorgang: props.vorgang, an: v.value.an, cc: v.value.cc, bcc: v.value.bcc, betreff: v.value.betreff, text: v.value.text,
      zeichnungen: zeichnungen.value ? 1 : 0, modelle: modelle.value ? 1 : 0,
    });
    anfragen.alleEinsetzen(r.anfragen);
    ui.toast(`Anfrage ${props.vorgang} verschickt`, 'ok');
    if (r.hinweis) ui.toast(r.hinweis, 'warn');
    emit('gesendet', r);
  } catch (e) {
    ui.toast(`Nicht gesendet: ${e.message}`, 'warn');
  } finally {
    sendet.value = false;
  }
}
const zeit = (iso) => (iso ? new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
const bereit = () => v.value && v.value.bereit && (v.value.an.trim() || v.value.cc.trim() || v.value.bcc.trim()) && v.value.betreff.trim() && zeichnungenOk.value;
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-[55] grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <Transition name="pop" appear>
        <div class="card flex max-h-[94vh] w-[min(1280px,97vw)] flex-col overflow-hidden shadow-2xl">
          <header class="flex items-center justify-between border-b border-line px-6 py-4">
            <div>
              <h2 class="text-base font-semibold">Anfrage per Mail senden</h2>
              <p class="text-xs text-mute">Vorgang {{ vorgang }}<template v-if="v?.absender"> · von {{ v.absender }}</template></p>
            </div>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
          </header>

          <div v-if="!v" class="flex items-center gap-2 p-6 text-sm text-mute"><Loader :size="15" class="animate-spin" /> Wird vorbereitet …</div>
          <div v-else class="grid min-h-0 flex-1 gap-5 overflow-auto px-6 py-5 lg:grid-cols-[1fr_1fr]">
           <div class="space-y-3">
            <p v-if="v.versendetAm" class="rounded-xl bg-surface2 px-3 py-2 text-sm">Schon verschickt am {{ zeit(v.versendetAm) }}. Erneut senden schickt die Mail noch einmal.</p>
            <p v-if="!v.bereit" class="flex items-start gap-2 rounded-xl bg-warn/10 px-3 py-2 text-sm text-warn">
              <AlertTriangle :size="15" class="mt-0.5 shrink-0" />
              <span>Die Mail-Anbindung ist noch nicht eingerichtet (SMTP-Server, Benutzer, Passwort).<RouterLink v-if="istAdmin" to="/stammdaten/mail" class="ml-1 underline" @click="emit('schliessen')">Jetzt einrichten</RouterLink></span>
            </p>
            <p v-if="v.ohneAdresse.length" class="flex items-start gap-2 rounded-xl bg-warn/10 px-3 py-2 text-sm text-warn">
              <AlertTriangle :size="15" class="mt-0.5 shrink-0" />
              <span>Ohne Mail-Adresse: {{ v.ohneAdresse.join(', ') }}. Bitte unten in BCC ergänzen oder beim Lieferanten in den Stammdaten eintragen.</span>
            </p>
            <div class="grid gap-3 sm:grid-cols-2">
              <label class="block"><span class="label mb-1 block">An</span><MailFeld v-model="v.an" bevorzugt="Lieferant" :bezug="[v.cc, v.bcc]" placeholder="z. B. unsere eigene Adresse" /></label>
              <label class="block"><span class="label mb-1 block">CC</span><MailFeld v-model="v.cc" bevorzugt="Lieferant" :bezug="[v.an, v.bcc]" placeholder="mehrere mit Komma trennen" /></label>
            </div>
            <label class="block">
              <span class="label mb-1 flex items-center gap-1.5"><EyeOff :size="12" /> BCC – die Lieferanten (sehen sich nicht gegenseitig)</span>
              <MailFeld v-model="v.bcc" bevorzugt="Lieferant" :bezug="[v.an, v.cc]" />
            </label>
            <label class="block"><span class="label mb-1 block">Betreff</span><input v-model="v.betreff" class="field" /></label>
            <section v-if="v.positionen?.length" class="rounded-xl border border-line px-3 py-2.5">
              <div class="mb-2 flex flex-wrap items-center gap-2">
                <span class="label flex items-center gap-1.5"><CalendarClock :size="12" /> Gewünschter Liefertermin</span>
                <span v-if="v.positionen.length > 1" class="ml-auto flex items-center gap-1.5 text-xs">für alle <DatumFeld v-model="alleTermin" class="!w-44 !py-1 text-xs" klein /><button type="button" class="btn !py-1 !text-xs" :disabled="!alleTermin" @click="fuerAlle">setzen</button></span>
              </div>
              <div class="space-y-1">
                <div v-for="(p, i) in v.positionen" :key="p.key" class="flex items-center gap-2 text-xs">
                  <span class="w-5 text-right text-mute">{{ i + 1 }}</span>
                  <span class="min-w-0 flex-1 truncate" :title="p.text">{{ p.text }}</span>
                  <DatumFeld :model-value="p.liefertermin" class="!w-44 !py-1 text-xs" @change="termineSetzen({ [p.key]: $event })" klein />
                </div>
              </div>
              <p class="mt-1.5 text-[11px] text-mute">Steht als Spalte „Liefertermin“ in der Tabelle der Mail; leer = keine Angabe.</p>
            </section>
            <label class="block">
              <span class="label mb-1 flex items-center justify-between">
                <span>Text</span>
                <button v-if="!v.text.includes('{tabelle}')" type="button" class="inline-flex items-center gap-1 text-xs normal-case tracking-normal text-accent hover:underline" @click="tabelleEinfuegen"><Table2 :size="12" /> Tabelle hier einsetzen</button>
              </span>
              <textarea ref="textfeld" v-model="v.text" rows="14" class="field font-[inherit] leading-relaxed" />
              <span class="mt-1 flex flex-wrap items-center justify-between gap-2 text-[11px] text-mute">
                <span>An der Stelle <code class="rounded bg-surface2 px-1">{tabelle}</code> steht in der Mail die Tabelle der Positionen (siehe Vorschau).</span>
                <button type="button" class="inline-flex items-center gap-1 text-xs text-accent hover:underline" @click.prevent="anpassen = true"><Table2 :size="12" /> Tabelle anpassen</button>
              </span>
            </label>
            <div v-if="v.zeichnungen" class="flex flex-wrap gap-5">
              <Toggle v-model="zeichnungen" klein label="Zeichnungen anhängen (nur geschwärzt)" />
              <Toggle v-model="modelle" klein label="3D-Modelle anhängen" />
            </div>
            <p v-if="modelle" class="flex items-start gap-1.5 rounded-xl bg-warn/10 px-3 py-2 text-xs text-warn"><AlertTriangle :size="13" class="mt-0.5 shrink-0" /> 3D-Modelle gehen im Original hinaus. Im Dateikopf einer STEP-Datei können Firma, Bearbeiter und Teilenamen des Kunden stehen.</p>
            <section v-if="zeichnungen && v.zeichnungenListe?.length" class="rounded-xl border border-line">
              <div class="flex items-center gap-1.5 border-b border-line px-3 py-2 text-xs font-medium"><ShieldCheck :size="13" class="text-accent" /> Zeichnungen für die Partner — nur geschwärzt und von Ihnen geprüft</div>
              <div v-for="z in v.zeichnungenListe" :key="z.url" class="flex items-center gap-2 border-b border-line px-3 py-2 text-xs last:border-0">
                <FileText :size="14" class="shrink-0 text-mute" />
                <span class="min-w-0 flex-1 truncate"><span class="font-medium">{{ z.teilenummer || z.dateiname }}</span> <span class="text-mute">{{ z.name }}</span></span>
                <span class="flex items-center gap-1" :class="zStatus(z).farbe"><Loader v-if="zStatus(z).laeuft" :size="12" class="animate-spin" /><ShieldCheck v-else-if="zStatus(z).ok" :size="12" /><ShieldAlert v-else :size="12" />{{ zStatus(z).text }}</span>
                <button type="button" class="btn !px-2.5 !py-1 text-xs" :class="zStatus(z).ok ? '' : 'btn-primary'" :disabled="zStatus(z).laeuft" @click="pruefen = z">{{ zStatus(z).ok ? 'Ansehen' : 'Prüfen' }}</button>
              </div>
              <p v-if="!zeichnungenOk" class="px-3 py-2 text-xs text-warn">Senden geht erst, wenn alle Zeichnungen geprüft und freigegeben sind — oder ohne Zeichnungen.</p>
            </section>
           </div>
           <div class="min-w-0">
            <div class="label mb-1 flex items-center gap-1.5"><Eye :size="12" /> So kommt die Mail beim Lieferanten an</div>
            <div class="rounded-xl border border-line bg-white p-4 text-[13px] text-[#1c1c1c]">
              <div class="mb-3 space-y-0.5 border-b border-[#e5e5e5] pb-2">
                <div><span class="text-[#777]">Von: </span>{{ v.absender }}</div>
                <div><span class="text-[#777]">Betreff: </span><span class="font-medium">{{ v.betreff }}</span></div>
              </div>
              <MailHtml v-if="html" :html="html" />
              <div v-else class="flex items-center gap-2 text-[#777]"><Loader :size="13" class="animate-spin" /> Vorschau wird erstellt …</div>
            </div>
           </div>
          </div>

          <footer class="flex items-center justify-end gap-2 border-t border-line px-6 py-4">
            <span class="mr-auto text-xs text-mute">Antworten mit der Nummer {{ vorgang }} landen automatisch bei der Anfrage des Lieferanten.</span>
            <button class="btn" @click="emit('schliessen')">Später</button>
            <button class="btn btn-primary" :disabled="!bereit() || sendet" :class="!bereit() ? 'pointer-events-none opacity-40' : ''" @click="senden">
              <Send :size="15" /> {{ sendet ? 'Wird gesendet …' : 'Senden' }}
            </button>
          </footer>
        </div>
      </Transition>
    </div>
    <SchwaerzenDialog v-if="pruefen" :eintrag="pruefen" @schliessen="pruefen = null" @freigegeben="pruefen = null" />
    <TabelleAnpassenDialog v-if="anpassen" :art="v?.art" @schliessen="anpassen = false" @gespeichert="vorschauNeu" />
  </Teleport>
</template>
