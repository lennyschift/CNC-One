<script setup>
// Im Mail-Verlauf nachgeschickte Zeichnungen/Modelle (z. B. das Modell zur schon übernommenen Zeichnung) den Bauteilen der
// Workbench zuordnen. Vorgeschlagen wird wie beim Hineinziehen (lib/zuordnung.js: gleicher Name, sonst ähnlichster);
// je Datei änderbar: an ein Bauteil, als neues Bauteil oder nicht übernehmen.
import { ref, computed } from 'vue';
import { X, Paperclip, FileText, Box, Check } from '@lucide/vue';
import { useAngebot } from '../stores/angebot.js';
import { gruppieren } from '../lib/zuordnung.js';

const emit = defineEmits(['schliessen']);
const a = useAngebot();
const liste = computed(() => a.nachgereicht?.liste ?? []);

// Vorschlag je Datei
const vorhandene = a.teile.map((t) => ({ id: t.id, name: t.name, dateien: t.dateien }));
const ziele = ref(Object.fromEntries(liste.value.map((d) => [d.url, 'neu'])));
for (const g of gruppieren(liste.value.map((d) => ({ ...d })), { vorhandene })) {
  for (const d of g.dateien) if (g.teilId) ziele.value[d.url] = g.teilId;
}
const hat = (t, art) => t.dateien.some((d) => d.art === art);
const teilText = (t) => [t.teilenummer, t.name].filter(Boolean).join(' · ') + (hat(t, 'STEP') ? '' : ' (ohne Modell)');
const datum = (s) => (s ? new Date(s).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' }) : '');
const laeuft = ref(false);
const anzahl = computed(() => Object.values(ziele.value).filter((z) => z !== 'nein').length);

async function uebernehmen() {
  laeuft.value = true;
  await a.nachgereichtUebernehmen(liste.value.map((d) => ({ url: d.url, ziel: ziele.value[d.url] })));
  laeuft.value = false;
  emit('schliessen');
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <Transition name="pop" appear>
        <div class="card flex max-h-[90vh] w-[min(820px,96vw)] flex-col overflow-hidden shadow-2xl">
          <header class="flex items-center justify-between border-b border-line px-6 py-4">
            <div>
              <h2 class="flex items-center gap-2 text-base font-semibold"><Paperclip :size="17" class="text-accent" /> Nachgeschickte Dateien zuordnen</h2>
              <p class="text-xs text-mute">Kamen im Mail-Verlauf nach dem Übernehmen der Anfrage: {{ a.mailAnfrage?.betreff }}</p>
            </div>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
          </header>
          <div class="min-h-0 flex-1 space-y-2 overflow-auto px-6 py-4">
            <div v-for="d in liste" :key="d.url" class="grid items-center gap-2 rounded-xl border border-line px-3 py-2.5 sm:grid-cols-[1fr_minmax(260px,auto)]">
              <div class="min-w-0">
                <div class="flex items-start gap-1.5 text-sm font-medium">
                  <component :is="d.art === 'STEP' ? Box : FileText" :size="15" class="mt-0.5 shrink-0 text-accent" />
                  <span class="break-all">{{ d.name }}</span>
                </div>
                <div class="mt-0.5 text-[11px] text-mute">{{ d.art === 'STEP' ? '3D-Modell' : 'Zeichnung' }}<template v-if="d.tif"> · aus {{ d.tif }}</template><template v-if="d.aus"> · aus {{ d.aus }}</template> · {{ d.von }} {{ datum(d.datum) }}</div>
              </div>
              <select v-model="ziele[d.url]" class="field !py-1.5 text-sm">
                <optgroup label="An ein Bauteil">
                  <option v-for="t in a.teile" :key="t.id" :value="t.id">{{ teilText(t) }}</option>
                </optgroup>
                <option value="neu">Als neues Bauteil</option>
                <option value="nein">Nicht übernehmen</option>
              </select>
            </div>
          </div>
          <footer class="flex items-center justify-end gap-2 border-t border-line px-6 py-4">
            <span class="mr-auto text-xs text-mute">Vorschlag nach dem Dateinamen; bitte prüfen.</span>
            <button class="btn" @click="emit('schliessen')">Später</button>
            <button class="btn btn-primary" :disabled="laeuft" @click="uebernehmen"><Check :size="15" /> {{ laeuft ? 'Wird übernommen …' : anzahl ? `${anzahl} Datei${anzahl === 1 ? '' : 'en'} übernehmen` : 'Fertig' }}</button>
          </footer>
        </div>
      </Transition>
    </div>
  </Teleport>
</template>
