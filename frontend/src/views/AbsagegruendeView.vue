<script setup>
// Gründe, warum aus einem Angebot kein Auftrag wurde (zu teuer, Liefertermin …). Auswahl im Dialog „Kein Auftrag“
// am Angebot. Abgeschaltete oder entfernte Gründe bleiben an alten Angeboten als Text stehen.
import { ref, computed, onMounted } from 'vue';
import { Check, Plus, Trash2, ChevronUp, ChevronDown, RotateCcw, ThumbsDown } from '@lucide/vue';
import StammNav from '../components/StammNav.vue';
import Toggle from '../components/Toggle.vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import { useBelege } from '../stores/belege.js';

const ui = useUi();
const b = useBelege();
const gruende = ref([]);
const standard = ref([]);
const darf = ref(false);
const speichert = ref(false);
const gespeichert = ref('');
const geaendert = computed(() => JSON.stringify(gruende.value) !== gespeichert.value);
// wie oft jeder Grund an Angeboten steht (aus der geladenen Angebotsliste)
const verwendet = computed(() => {
  const n = {};
  for (const a of b.angebote) if (a.absage?.grund) n[a.absage.grund] = (n[a.absage.grund] ?? 0) + 1;
  return n;
});

function setzen(r) {
  gruende.value = r.gruende.map((g) => ({ ...g }));
  gespeichert.value = JSON.stringify(gruende.value);
  standard.value = r.standard;
  darf.value = r.darf;
}
onMounted(async () => {
  try { setzen(await call('cnc_one.api.angebot.absagegruende_liste')); } catch (e) { ui.toast(e.message, 'warn'); }
});

function dazu() { gruende.value.push({ id: '', text: '', aktiv: true }); }
function schieben(i, r) {
  const j = i + r;
  if (j < 0 || j >= gruende.value.length) return;
  const l = gruende.value;
  [l[i], l[j]] = [l[j], l[i]];
}
function standardDazu() {
  const da = new Set(gruende.value.map((g) => g.id));
  const fehlen = standard.value.filter((g) => !da.has(g.id));
  gruende.value.push(...fehlen.map((g) => ({ ...g })));
  ui.toast(fehlen.length ? `${fehlen.length} Standardgründe ergänzt` : 'Alle Standardgründe sind schon da');
}
async function speichern() {
  speichert.value = true;
  try {
    setzen(await call('cnc_one.api.angebot.absagegruende_speichern', { gruende: gruende.value.filter((g) => g.text.trim()) }));
    await b.absagegruendeLaden(true);
    ui.toast('Absagegründe gespeichert', 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); } finally { speichert.value = false; }
}
</script>

<template>
  <div class="mx-auto max-w-[900px]">
    <StammNav />
    <p class="mb-4 text-sm text-mute">
      Wird aus einem Angebot kein Auftrag, wählt man am Angebot einen dieser Gründe („Kein Auftrag“). Die Angebotsliste
      (Filter „Abgelehnt“) und die Startseite zeigen dann Anzahl und Wert je Grund. Umbenennen ändert alte Angebote nicht,
      abgeschaltete Gründe stehen nicht mehr zur Auswahl.
    </p>
    <section class="card overflow-hidden">
      <div v-for="(g, i) in gruende" :key="i" class="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3 last:border-0" :class="g.aktiv ? '' : 'opacity-60'">
        <ThumbsDown :size="16" class="shrink-0 text-accent" />
        <input v-model="g.text" class="field min-w-[200px] flex-1 !py-1.5 text-sm font-medium" placeholder="z. B. Qualität / Zertifikat fehlt" :disabled="!darf" />
        <span class="w-28 text-right text-xs text-mute tnum">{{ verwendet[g.id] ? `${verwendet[g.id]}× verwendet` : '' }}</span>
        <Toggle v-model="g.aktiv" klein label="aktiv" :class="darf ? '' : 'pointer-events-none'" />
        <div v-if="darf" class="flex">
          <button class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2" title="Nach oben" @click="schieben(i, -1)"><ChevronUp :size="15" /></button>
          <button class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2" title="Nach unten" @click="schieben(i, 1)"><ChevronDown :size="15" /></button>
          <button class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:text-accent" title="Grund entfernen (an alten Angeboten bleibt er als Text stehen)" @click="gruende.splice(i, 1)"><Trash2 :size="15" /></button>
        </div>
      </div>
      <p v-if="!gruende.length" class="px-4 py-8 text-center text-sm text-mute">Noch keine Gründe.</p>
    </section>
    <div class="mt-4 flex flex-wrap items-center gap-2">
      <template v-if="darf">
        <button class="btn" @click="dazu"><Plus :size="15" /> Grund hinzufügen</button>
        <button class="btn" title="Zu teuer, Liefertermin zu spät, Kunde fertigt selbst, Projekt gestoppt, Keine Rückmeldung, Sonstiges" @click="standardDazu"><RotateCcw :size="15" /> Standardgründe ergänzen</button>
        <span v-if="geaendert" class="ml-auto text-xs text-warn">Nicht gespeichert</span>
        <button class="btn btn-primary" :class="geaendert ? '' : 'pointer-events-none ml-auto opacity-40'" :disabled="speichert || !geaendert" @click="speichern"><Check :size="15" /> Speichern</button>
      </template>
      <span v-else class="text-xs text-mute">Ändern dürfen Administratoren und der Vertrieb.</span>
    </div>
  </div>
</template>
