<script setup>
// Beleg per Mail schicken. Angebot: bei einer Mail-Anfrage als Antwort im selben Verlauf, sonst an den Kontakt des Kunden.
// Auftragsbestätigung (mit `auftrag`): an den Ansprechpartner des Auftrags. Rechnung (mit `rechnung`): an die Rechnungs-E-Mail
// des Kunden, Betreff „Rechnung … zu Bestellnummer …“. Nachfassen (Angebot mit `nachfassen`): Erinnerung an ein gesendetes
// Angebot als Antwort auf unsere letzte Mail dazu, das PDF auf Wunsch noch einmal dabei. Empfänger, Betreff und Text sind vorbelegt
// und änderbar; der Beleg hängt als PDF an. Links steht das PDF groß (mit Schalter für die Bauteilbilder), rechts die Mail.
import { ref, computed, onMounted, defineAsyncComponent } from 'vue';
import { X, Send, FileText, Reply, AlertTriangle, Loader, Download, BellRing } from '@lucide/vue';
import { call } from '../data/api.js';
import BilderSchalter from './BilderSchalter.vue';
import MailHtml from './MailHtml.vue';
import Toggle from './Toggle.vue';
import { benutzer } from '../data/repo.js';
import { useBelege } from '../stores/belege.js';
import { belegPdfUrl } from '../lib/belegpdf.js';
import { useMail } from '../stores/mail.js';
import { useUi } from '../stores/ui.js';
import MailFeld from './MailFeld.vue';

const props = defineProps({ angebot: { type: Object, default: null }, auftrag: { type: Object, default: null }, rechnung: { type: Object, default: null }, nachfassen: { type: Boolean, default: false } });
const emit = defineEmits(['schliessen', 'gesendet', 'bilder']);
const DrawingViewer = defineAsyncComponent(() => import('./DrawingViewer.vue'));
const ui = useUi();
const belege = useBelege();
const mail = useMail();

const v = ref(null);
const sendet = ref(false);
const geladen = ref(Date.now()); // neu laden nach dem Umschalten der Bauteilbilder
const zitieren = ref(true);
const mitPdf = ref(true); // Nachfassen: Angebot noch einmal anhängen
const istAdmin = (benutzer()?.rollen ?? []).some((x) => ['CNC Admin', 'System Manager'].includes(x));

const re = computed(() => !!props.rechnung);
const ab = computed(() => !re.value && !!props.auftrag);
const nf = computed(() => !re.value && !ab.value && props.nachfassen);
const kopf = computed(() => {
  if (re.value) return { titel: 'Rechnung per Mail senden', id: props.rechnung.nummer || props.rechnung.id, kunde: props.rechnung.kundeName };
  return ab.value
    ? { titel: 'Auftragsbestätigung per Mail senden', id: props.auftrag.id, kunde: props.auftrag.kundeName }
    : { titel: nf.value ? 'Angebot nachfassen' : 'Angebot per Mail senden', id: props.angebot.id, kunde: props.angebot.kopf.kundeName };
});
const beleg = computed(() => {
  if (re.value) return { doctype: 'Rechnung', id: props.rechnung.id };
  return ab.value ? { doctype: 'Auftrag', id: props.auftrag.id } : { doctype: 'Angebot', id: props.angebot.id };
});
const pdfUrl = computed(() => belegPdfUrl(beleg.value.doctype, beleg.value.id, re.value ? props.rechnung.status : geladen.value));
function bilderGeaendert() { geladen.value = Date.now(); emit('bilder'); }

onMounted(async () => {
  try {
    if (re.value) v.value = await call('cnc_one.api.mail.rechnung_vorschlag', { rechnung: props.rechnung.id });
    else if (nf.value) v.value = await call('cnc_one.api.mail.nachfassen_vorschlag', { angebot: props.angebot.id });
    else v.value = ab.value
      ? await call('cnc_one.api.mail.ab_vorschlag', { auftrag: props.auftrag.id })
      : await call('cnc_one.api.mail.antwort_vorschlag', { angebot: props.angebot.id });
  } catch (e) { ui.toast(e.message, 'warn'); emit('schliessen'); }
});

const ohneERechnung = ref(false); // PDF ohne Rechnungsdaten: nur mit ausdrücklicher Zustimmung
const gesperrt = computed(() => !v.value || !v.value.bereit || !v.value.an.trim() || (!!v.value.keineERechnung && !ohneERechnung.value));

async function senden() {
  sendet.value = true;
  try {
    if (re.value) {
      const r = await call('cnc_one.api.mail.rechnung_senden', { rechnung: props.rechnung.id, an: v.value.an, cc: v.value.cc, betreff: v.value.betreff, text: v.value.text, ohne_erechnung: ohneERechnung.value ? 1 : 0 });
      ui.toast(`Rechnung an ${v.value.an} geschickt`, 'ok');
      if (r.hinweis) ui.toast(r.hinweis, 'warn');
      emit('gesendet', r);
      return;
    }
    if (ab.value) {
      const r = await call('cnc_one.api.mail.ab_senden', { auftrag: props.auftrag.id, an: v.value.an, cc: v.value.cc, betreff: v.value.betreff, text: v.value.text });
      belege.auftragEinsetzen(r.auftrag);
      ui.toast(`Auftragsbestätigung an ${v.value.an} geschickt`, 'ok');
      if (r.hinweis) ui.toast(r.hinweis, 'warn');
      emit('gesendet', r);
      return;
    }
    if (nf.value) {
      const r = await call('cnc_one.api.mail.nachfassen_senden', { angebot: props.angebot.id, an: v.value.an, cc: v.value.cc, betreff: v.value.betreff, text: v.value.text, pdf: mitPdf.value ? 1 : 0 });
      belege.einsetzen(r.angebot);
      ui.toast(`Nachgefasst: Mail an ${v.value.an} geschickt`, 'ok');
      if (r.hinweis) ui.toast(r.hinweis, 'warn');
      emit('gesendet', r);
      return;
    }
    const r = await call('cnc_one.api.mail.angebot_senden', { angebot: props.angebot.id, an: v.value.an, cc: v.value.cc, betreff: v.value.betreff, text: v.value.text, zitieren: zitieren.value ? 1 : 0 });
    belege.einsetzen(r.angebot);
    if (r.mailAnfrage) mail.zaehlen();
    ui.toast(`Angebot an ${v.value.an} geschickt`, 'ok');
    if (r.hinweis) ui.toast(r.hinweis, 'warn');
    emit('gesendet', r);
  } catch (e) {
    ui.toast(`Nicht gesendet: ${e.message}`, 'warn');
  } finally {
    sendet.value = false;
  }
}
const zeit = (iso) => (iso ? new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <Transition name="pop" appear>
        <div class="card flex h-[94vh] w-[min(1500px,97vw)] flex-col overflow-hidden shadow-2xl">
          <header class="flex items-center justify-between border-b border-line px-6 py-4">
            <div>
              <h2 class="text-base font-semibold">{{ kopf.titel }}</h2>
              <p class="text-xs text-mute">{{ kopf.id }} · {{ kopf.kunde }}<template v-if="v?.absender"> · von {{ v.absender }}</template></p>
            </div>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
          </header>

          <div class="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)_auto] lg:grid-cols-[minmax(0,1fr)_440px] lg:grid-rows-1">
          <!-- das PDF, wie es angehängt wird -->
          <section class="flex min-h-[40vh] min-w-0 flex-col border-b border-line bg-surface2/50 lg:border-b-0 lg:border-r">
            <div class="flex flex-wrap items-center gap-3 px-4 py-2">
              <span class="flex min-w-0 flex-1 items-center gap-1.5 truncate text-xs text-mute"><FileText :size="14" class="shrink-0" /> {{ v?.anhang || 'PDF' }}</span>
              <BilderSchalter v-if="!re && !nf" :doctype="beleg.doctype" :beleg-id="beleg.id" @geaendert="bilderGeaendert" />
              <a :href="pdfUrl" :download="v?.anhang" class="btn !py-1 text-xs"><Download :size="14" /> Herunterladen</a>
            </div>
            <div class="min-h-0 flex-1 px-3 pb-3"><DrawingViewer :key="pdfUrl" :url="pdfUrl" :name="v?.anhang || ''" /></div>
          </section>
          <div v-if="!v" class="flex items-center gap-2 p-6 text-sm text-mute"><Loader :size="15" class="animate-spin" /> Wird vorbereitet …</div>
          <div v-else class="min-h-0 space-y-3 overflow-auto px-6 py-5">
            <p v-if="v.ohneAdresse" class="flex items-start gap-2 rounded-xl bg-warn/10 px-3 py-2 text-sm text-warn"><AlertTriangle :size="15" class="mt-0.5 shrink-0" /> Beim Kunden ist keine E-Mail für Rechnungen hinterlegt (Stammdaten → Kunden → Steuer und Rechnung). Bitte die Adresse hier eintragen.</p>
 <div v-if="v.keineERechnung" class="space-y-2 rounded-xl border border-accent/50 bg-accent-soft px-3 py-2 text-sm text-accent" role="alert">
              <p class="flex items-start gap-2"><AlertTriangle :size="15" class="mt-0.5 shrink-0" /><span><strong>Das ist keine E-Rechnung,</strong> nur ein normales PDF. {{ v.keineERechnung }} Besser zuerst die fehlenden Angaben ergänzen und in der Rechnung „E-Rechnung neu erzeugen“ drücken.</span></p>
              <label class="flex cursor-pointer items-center gap-2"><input v-model="ohneERechnung" type="checkbox" class="accent-[var(--accent)]" /> Trotzdem als normales PDF senden</label>
            </div>
            <p v-if="v.gesendetAm" class="rounded-xl bg-surface2 px-3 py-2 text-sm">Schon gesendet am {{ zeit(v.gesendetAm) }}. Erneut senden schickt die aktuelle Fassung.</p>
            <p v-if="nf" class="flex items-start gap-2 rounded-xl bg-accent-soft/60 px-3 py-2 text-sm"><BellRing :size="15" class="mt-0.5 shrink-0 text-accent" />
              <span>Angebot gesendet am {{ zeit(v.versandt) }}<template v-if="v.anzahl">, schon {{ v.anzahl }}× nachgefasst (zuletzt {{ zeit(v.nachgefasst) }})</template>.
                <template v-if="v.bezug"> Die Mail geht als Antwort auf „{{ v.bezug.betreff }}“ vom {{ zeit(v.bezug.datum) }}, im selben Verlauf.</template></span></p>
            <p v-if="v.antwortAuf" class="flex items-center gap-2 rounded-xl bg-accent-soft/60 px-3 py-2 text-sm"><Reply :size="15" class="shrink-0 text-accent" /> Antwort auf die Anfrage von <strong>{{ v.antwortAuf.vonName }}</strong> vom {{ zeit(v.antwortAuf.datum) }}, im selben Verlauf</p>
            <p v-if="!v.bereit" class="flex items-start gap-2 rounded-xl bg-warn/10 px-3 py-2 text-sm text-warn">
              <AlertTriangle :size="15" class="mt-0.5 shrink-0" />
              <span>Die Mail-Anbindung ist noch nicht eingerichtet (SMTP-Server, Benutzer, Passwort).<RouterLink v-if="istAdmin" to="/stammdaten/mail" class="ml-1 underline" @click="emit('schliessen')">Jetzt einrichten</RouterLink></span>
            </p>
            <label class="block"><span class="label mb-1 block">An</span><MailFeld v-model="v.an" bevorzugt="Kunde" :bezug="[v.cc]" placeholder="kunde@firma.de" /></label>
            <label class="block"><span class="label mb-1 block">CC</span><MailFeld v-model="v.cc" bevorzugt="Kunde" :bezug="[v.an]" placeholder="mehrere mit Komma trennen" /></label>
            <label class="block"><span class="label mb-1 block">Betreff</span><input v-model="v.betreff" class="field" /></label>
            <label class="block"><span class="label mb-1 block">Text</span><textarea v-model="v.text" rows="12" class="field font-[inherit] leading-relaxed" /></label>
            <div v-if="v.zitat" class="rounded-xl border border-line p-3">
              <Toggle v-model="zitieren" klein label="Anfrage darunter zitieren" />
              <div v-if="zitieren" class="mt-2">
                <p class="mb-1 text-xs text-mute">{{ v.zitat.kopf }}</p>
                <div class="max-h-64 overflow-auto border-l-2 border-line pl-3">
                  <MailHtml v-if="v.zitat.html" :html="v.zitat.html" />
                  <div v-else class="whitespace-pre-wrap text-sm text-mute">{{ v.zitat.text }}</div>
                </div>
              </div>
            </div>
            <Toggle v-if="nf" v-model="mitPdf" klein :label="`Angebot noch einmal anhängen (${v.anhang})`" />
            <p v-else class="flex items-center gap-1.5 text-xs text-mute"><FileText :size="14" /> Anhang: {{ v.anhang }}</p>
          </div>
          </div>

          <footer class="flex items-center justify-end gap-2 border-t border-line px-6 py-4">
            <span v-if="nf" class="mr-auto text-xs text-mute">Am Angebot wird „nachgefasst am“ vermerkt; die Klingel erinnert erst nach der eingestellten Frist wieder.</span>
            <span v-else-if="!ab && !re && angebot.status === 'Entwurf'" class="mr-auto text-xs text-mute">Nach dem Senden steht das Angebot auf „Gesendet“.</span>
            <button class="btn" @click="emit('schliessen')">Abbrechen</button>
            <button class="btn btn-primary" :disabled="gesperrt || sendet" :class="gesperrt ? 'pointer-events-none opacity-40' : ''" @click="senden">
              <Send :size="15" /> {{ sendet ? 'Wird gesendet …' : 'Senden' }}
            </button>
          </footer>
        </div>
      </Transition>
    </div>
  </Teleport>
</template>
