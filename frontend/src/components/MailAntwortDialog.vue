<script setup>
// Normale Mail schreiben wie in Outlook: Antworten, Allen antworten oder Weiterleiten auf eine Nachricht im Verlauf.
// Text frei, eigene Anhänge (Klick oder hineinziehen), beim Weiterleiten die Anhänge der Nachricht wählbar,
// die Nachricht darunter zitiert. Geht über das Postfach, Kopie in „Gesendet“, steht danach im Verlauf.
import { ref, computed, onMounted } from 'vue';
import { X, Send, Reply, ReplyAll, Forward, Paperclip, AlertTriangle, Loader, Trash2 } from '@lucide/vue';
import { call } from '../data/api.js';
import MailHtml from './MailHtml.vue';
import Toggle from './Toggle.vue';
import { benutzer } from '../data/repo.js';
import { useMail } from '../stores/mail.js';
import { useUi } from '../stores/ui.js';
import MailFeld from './MailFeld.vue';

const props = defineProps({
  anfrage: { type: Object, required: true },
  nachricht: { type: String, default: '' },
  modus: { type: String, default: 'antworten' }, // antworten | allen | weiterleiten
});
const emit = defineEmits(['schliessen', 'gesendet']);
const ui = useUi();
const mail = useMail();
const istAdmin = (benutzer()?.rollen ?? []).some((x) => ['CNC Admin', 'System Manager'].includes(x));
const MAX_BYTES = 20 * 1024 * 1024;

const v = ref(null);
const zitieren = ref(true);
const sendet = ref(false);
const dateien = ref([]); // { name, groesse, inhalt (base64) }
const bezug = ref([]); // URLs der mitgeschickten Anhänge der Nachricht (Weiterleiten)
const ziehen = ref(false);
const textfeld = ref(null);

const TITEL = { antworten: ['Antworten', Reply], allen: ['Allen antworten', ReplyAll], weiterleiten: ['Weiterleiten', Forward] };
const titel = computed(() => TITEL[props.modus] ?? TITEL.antworten);

onMounted(async () => {
  try {
    v.value = await call('cnc_one.api.mail.antwort_frei_vorschlag', {
      id: props.anfrage.id, nachricht: props.nachricht || null, allen: props.modus === 'allen' ? 1 : 0, weiterleiten: props.modus === 'weiterleiten' ? 1 : 0,
    });
    bezug.value = v.value.anhaengeBezug.filter((a) => !a.aus).map((a) => a.url);
    // Cursor in die leere Zeile nach der Anrede, wie im Mailprogramm
    setTimeout(() => {
      const t = textfeld.value;
      if (!t) return;
      const p = v.value.text.indexOf('\n\n') + 2;
      t.focus();
      t.setSelectionRange(p, p);
    }, 50);
  } catch (e) {
    ui.toast(e.message, 'warn');
    emit('schliessen');
  }
});

const summe = computed(() => dateien.value.reduce((s, f) => s + f.groesse, 0) + (v.value?.anhaengeBezug ?? []).filter((a) => bezug.value.includes(a.url)).reduce((s, a) => s + (a.groesse || 0), 0));
const groesse = (b) => (b > 1048576 ? `${(b / 1048576).toFixed(1).replace('.', ',')} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

async function hinzufuegen(liste) {
  for (const f of liste) {
    if (dateien.value.length >= 10) { ui.toast('Höchstens 10 Anhänge', 'warn'); break; }
    if (summe.value + f.size > MAX_BYTES) { ui.toast(`${f.name} ist zu groß – zusammen höchstens 20 MB`, 'warn'); continue; }
    const bytes = new Uint8Array(await f.arrayBuffer());
    let s = '';
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    dateien.value.push({ name: f.name, groesse: f.size, inhalt: btoa(s) });
  }
}
function gewaehlt(e) { hinzufuegen([...(e.target.files ?? [])]); e.target.value = ''; }
function fallen(e) { ziehen.value = false; hinzufuegen([...(e.dataTransfer?.files ?? [])]); }

const bereit = computed(() => v.value && v.value.bereit && v.value.an.trim() && v.value.betreff.trim() && v.value.text.trim());
async function senden() {
  if (!bereit.value) return;
  sendet.value = true;
  try {
    const r = await call('cnc_one.api.mail.antwort_frei_senden', {
      id: props.anfrage.id, an: v.value.an, cc: v.value.cc, betreff: v.value.betreff, text: v.value.text, nachricht: v.value.nachricht || null,
      zitieren: zitieren.value ? 1 : 0, anhaenge: dateien.value.map(({ name, inhalt }) => ({ name, inhalt })), bezug_anhaenge: bezug.value,
      weiterleiten: props.modus === 'weiterleiten' ? 1 : 0,
    });
    mail.eintragen(r.anfrage);
    ui.toast(`Mail an ${v.value.an} geschickt`, 'ok');
    if (r.hinweis) ui.toast(r.hinweis, 'warn');
    emit('gesendet', r);
  } catch (e) {
    ui.toast(`Nicht gesendet: ${e.message}`, 'warn');
  } finally {
    sendet.value = false;
  }
}
function taste(e) { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); senden(); } }
const zeit = (iso) => (iso ? new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')" @keydown="taste">
      <Transition name="pop" appear>
        <div class="card relative flex max-h-[94vh] w-[min(980px,97vw)] flex-col overflow-hidden shadow-2xl" @dragover.prevent.stop="ziehen = true" @dragleave.self="ziehen = false" @drop.prevent.stop="fallen">
          <header class="flex items-center gap-3 border-b border-line px-6 py-4">
            <component :is="titel[1]" :size="18" class="text-accent" />
            <div class="min-w-0 flex-1">
              <h2 class="text-base font-semibold">{{ titel[0] }}</h2>
              <p class="text-xs text-mute [overflow-wrap:anywhere]">{{ anfrage.betreff }}<template v-if="v?.absender"> · von {{ v.absender }}</template></p>
            </div>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen" @click="emit('schliessen')"><X :size="18" /></button>
          </header>

          <div v-if="!v" class="flex items-center gap-2 p-6 text-sm text-mute"><Loader :size="15" class="animate-spin" /> Wird vorbereitet …</div>
          <div v-else class="min-h-0 flex-1 space-y-3 overflow-auto px-6 py-5">
            <p v-if="!v.bereit" class="flex items-start gap-2 rounded-xl bg-warn/10 px-3 py-2 text-sm text-warn">
              <AlertTriangle :size="15" class="mt-0.5 shrink-0" />
              <span>Die Mail-Anbindung ist noch nicht eingerichtet (SMTP-Server, Benutzer, Passwort).<RouterLink v-if="istAdmin" to="/stammdaten/mail" class="ml-1 underline" @click="emit('schliessen')">Jetzt einrichten</RouterLink></span>
            </p>
            <p v-if="v.antwortAuf && modus !== 'weiterleiten'" class="flex items-center gap-2 rounded-xl bg-accent-soft/60 px-3 py-2 text-sm"><Reply :size="15" class="shrink-0 text-accent" /> Antwort auf die Mail von <strong>{{ v.antwortAuf.vonName }}</strong> vom {{ zeit(v.antwortAuf.datum) }}, im selben Verlauf</p>
            <div class="grid grid-cols-[70px_minmax(0,1fr)] items-center gap-x-3 gap-y-2">
              <span class="label">An</span><MailFeld v-model="v.an" :bezug="[v.cc]" placeholder="name@firma.de, mehrere mit Komma" :autofocus="modus === 'weiterleiten'" />
              <span class="label">CC</span><MailFeld v-model="v.cc" :bezug="[v.an]" placeholder="mehrere mit Komma trennen" />
              <span class="label">Betreff</span><input v-model="v.betreff" class="field" />
            </div>
            <textarea ref="textfeld" v-model="v.text" rows="14" class="field min-h-[260px] resize-y font-[inherit] leading-relaxed" />

            <!-- Anhänge -->
            <div class="rounded-xl border border-dashed p-3 transition" :class="ziehen ? 'border-accent bg-accent-soft/40' : 'border-line'">
              <div class="flex flex-wrap items-center gap-2">
                <label class="btn cursor-pointer !py-1 text-xs"><Paperclip :size="14" /> Datei anhängen<input type="file" multiple class="hidden" @change="gewaehlt" /></label>
                <span class="text-xs text-mute">oder hierher ziehen · höchstens 10 Dateien, zusammen 20 MB<template v-if="summe"> · jetzt {{ groesse(summe) }}</template></span>
              </div>
              <div v-if="dateien.length" class="mt-2 flex flex-wrap gap-1.5">
                <span v-for="(f, i) in dateien" :key="i" class="inline-flex items-center gap-1.5 rounded-lg bg-surface2 py-1 pl-2 pr-1 text-xs">
                  <Paperclip :size="12" class="text-mute" /><span class="[overflow-wrap:anywhere]">{{ f.name }}</span><span class="text-mute">{{ groesse(f.groesse) }}</span>
                  <button type="button" class="grid h-5 w-5 place-items-center rounded text-mute hover:text-accent" title="Entfernen" @click="dateien.splice(i, 1)"><Trash2 :size="12" /></button>
                </span>
              </div>
              <div v-if="v.anhaengeBezug.length" class="mt-3">
                <div class="mb-1 text-xs font-medium text-mute">Anhänge der weitergeleiteten Mail mitschicken:</div>
                <label v-for="a in v.anhaengeBezug" :key="a.url" class="flex cursor-pointer items-center gap-2 py-0.5 text-xs">
                  <input v-model="bezug" type="checkbox" :value="a.url" class="accent-[var(--accent)]" />
                  <span class="[overflow-wrap:anywhere]">{{ a.ordner ? `${a.ordner}/` : '' }}{{ a.name }}</span><span v-if="a.groesse" class="text-mute">{{ groesse(a.groesse) }}</span>
                  <span v-if="a.aus" class="text-mute">(aus {{ a.aus }})</span>
                </label>
              </div>
            </div>

            <div v-if="v.zitat" class="rounded-xl border border-line p-3">
              <Toggle v-model="zitieren" klein :label="modus === 'weiterleiten' ? 'Ursprüngliche Mail darunter' : 'Mail darunter zitieren'" />
              <div v-if="zitieren" class="mt-2">
                <p class="mb-1 text-xs text-mute">{{ v.zitat.kopf }}</p>
                <div class="max-h-64 overflow-auto border-l-2 border-line pl-3">
                  <MailHtml v-if="v.zitat.html" :html="v.zitat.html" />
                  <div v-else class="whitespace-pre-wrap text-sm text-mute">{{ v.zitat.text }}</div>
                </div>
              </div>
            </div>
          </div>

          <footer class="flex items-center justify-end gap-2 border-t border-line px-6 py-4">
            <span class="mr-auto text-xs text-mute">Strg + Enter sendet · Kopie landet in „Gesendet“ und im Verlauf</span>
            <button class="btn" @click="emit('schliessen')">Abbrechen</button>
            <button class="btn btn-primary" :disabled="!bereit || sendet" :class="!bereit ? 'pointer-events-none opacity-40' : ''" @click="senden">
              <Send :size="15" /> {{ sendet ? 'Wird gesendet …' : 'Senden' }}
            </button>
          </footer>
          <div v-if="ziehen" class="pointer-events-none absolute inset-0 grid place-items-center rounded-2xl border-2 border-dashed border-accent bg-accent-soft/50 text-sm font-medium text-accent">Dateien loslassen zum Anhängen</div>
        </div>
      </Transition>
    </div>
  </Teleport>
</template>
