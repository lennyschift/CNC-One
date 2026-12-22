<script setup>
// Prüfbericht per Mail an den Kunden: An/CC/Betreff/Text vorbelegt (Ansprechpartner des Auftrags), Anhänge wählbar
// (Bericht, markierte Zeichnung, Excel, CSV). Geht über das Postfach, Kopie in „Gesendet“.
import { ref, onMounted } from 'vue';
import { X, Send, Loader, AlertTriangle, Mail } from '@lucide/vue';
import { call } from '../../data/api.js';
import { useUi } from '../../stores/ui.js';
import MailFeld from '../MailFeld.vue';

const props = defineProps({ lauf: { type: Object, required: true } });
const emit = defineEmits(['schliessen']);
const ui = useUi();
const v = ref(null);
const anhaenge = ref([]);
const sendet = ref(false);

onMounted(async () => {
  try {
    v.value = await call('cnc_one.api.pruefbericht.mail_vorschlag', { id: props.lauf.id });
    anhaenge.value = v.value.anhaenge.filter((a) => a.an).map((a) => a.art);
  } catch (e) { ui.toast(e.message, 'warn'); emit('schliessen'); }
});
async function senden() {
  sendet.value = true;
  try {
    const r = await call('cnc_one.api.pruefbericht.mail_senden', { id: props.lauf.id, an: v.value.an, cc: v.value.cc, betreff: v.value.betreff, text: v.value.text, anhaenge: anhaenge.value });
    ui.toast(`Prüfbericht an ${v.value.an} geschickt`, 'ok');
    if (r.hinweis) ui.toast(r.hinweis, 'warn');
    emit('schliessen');
  } catch (e) { ui.toast(`Nicht gesendet: ${e.message}`, 'warn'); } finally { sendet.value = false; }
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4" @mousedown.self="emit('schliessen')">
      <div class="card flex max-h-[92vh] w-[min(720px,96vw)] flex-col overflow-hidden shadow-2xl">
        <header class="flex items-center gap-3 border-b border-line px-6 py-4">
          <Mail :size="18" class="text-accent" />
          <h2 class="flex-1 text-base font-semibold">Prüfbericht {{ lauf.id }} per Mail</h2>
          <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen" @click="emit('schliessen')"><X :size="18" /></button>
        </header>
        <div v-if="!v" class="flex items-center gap-2 p-6 text-sm text-mute"><Loader :size="15" class="animate-spin" /> Wird vorbereitet …</div>
        <div v-else class="space-y-3 overflow-auto px-6 py-5">
          <p v-if="!v.bereit" class="flex items-center gap-2 rounded-xl bg-warn/10 px-3 py-2 text-sm text-warn"><AlertTriangle :size="15" /> Die Mail-Anbindung ist noch nicht eingerichtet (Stammdaten → Mail).</p>
          <div class="grid grid-cols-[70px_minmax(0,1fr)] items-center gap-x-3 gap-y-2">
            <span class="label">An</span><MailFeld v-model="v.an" bevorzugt="Kunde" :bezug="[v.cc]" placeholder="name@firma.de, mehrere mit Komma" />
            <span class="label">CC</span><MailFeld v-model="v.cc" bevorzugt="Kunde" :bezug="[v.an]" />
            <span class="label">Betreff</span><input v-model="v.betreff" class="field" />
          </div>
          <textarea v-model="v.text" rows="9" class="field resize-y leading-relaxed" />
          <div><p class="label mb-1">Anhänge</p>
            <label v-for="a in v.anhaenge" :key="a.art" class="mr-4 inline-flex cursor-pointer items-center gap-2 py-0.5 text-sm"><input v-model="anhaenge" type="checkbox" :value="a.art" class="accent-[var(--accent)]" /> {{ a.text }}</label>
          </div>
        </div>
        <footer class="flex justify-end gap-2 border-t border-line px-6 py-4">
          <button class="btn" @click="emit('schliessen')">Abbrechen</button>
          <button class="btn btn-primary" :disabled="!v || !v.bereit || !v.an.trim() || !anhaenge.length || sendet" @click="senden"><Send :size="15" /> {{ sendet ? 'Wird gesendet …' : 'Senden' }}</button>
        </footer>
      </div>
    </div>
  </Teleport>
</template>
