<script setup>
// Kein Auftrag: Grund aus der Liste (Stammdaten › Absagegründe), optionale Notiz und – bei mehreren Positionen – je
// Position ein anderer Grund (z. B. eine Position zu teuer, der Rest Projekt gestoppt). Auch zum Ändern einer Absage.
import { ref, reactive, computed, onMounted } from 'vue';
import { X, XCircle, Settings2, SplitSquareHorizontal } from '@lucide/vue';
import PartImage from './PartImage.vue';
import { useBelege } from '../stores/belege.js';
import { eur } from '../lib/format.js';

const props = defineProps({ angebot: { type: Object, required: true } });
const emit = defineEmits(['schliessen', 'gespeichert']);
const b = useBelege();

const alt = props.angebot.absage;
const grund = ref(alt?.grund ?? '');
const notiz = ref(alt?.notiz ?? '');
const jePosition = ref(Object.keys(alt?.positionen ?? {}).length > 0);
const posGrund = reactive(Object.fromEntries(props.angebot.positionen.map((p) => [p.key, alt?.positionen?.[p.key]?.grund ?? ''])));

onMounted(() => b.absagegruendeLaden(true));
// zur Auswahl: aktive Gründe, dazu der bisher gewählte, falls er inzwischen abgeschaltet ist
const gruende = computed(() => b.absagegruende.filter((g) => g.aktiv || g.id === grund.value || Object.values(posGrund).includes(g.id)));
const mehrere = computed(() => props.angebot.positionen.length > 1);

const speichert = ref(false);
async function speichern() {
  if (!grund.value || speichert.value) return;
  speichert.value = true;
  const positionen = jePosition.value ? Object.fromEntries(Object.entries(posGrund).filter(([, g]) => g && g !== grund.value)) : {};
  const rec = await b.angebotAblehnen(props.angebot.id, { grund: grund.value, notiz: notiz.value, positionen });
  speichert.value = false;
  if (rec) emit('gespeichert', rec);
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <Transition name="pop" appear>
        <div class="card flex max-h-[92vh] w-[min(640px,96vw)] flex-col overflow-hidden shadow-2xl">
          <header class="flex items-center justify-between border-b border-line px-6 py-4">
            <div>
              <h2 class="flex items-center gap-2 text-base font-semibold"><XCircle :size="17" class="text-accent" /> Kein Auftrag zu {{ angebot.id }}</h2>
              <p class="text-xs text-mute">Warum wurde nichts daraus? Für die Übersicht in der Angebotsliste und auf der Startseite. Lässt sich zurücknehmen.</p>
            </div>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
          </header>

          <div class="min-h-0 flex-1 space-y-5 overflow-auto px-6 py-5">
            <div>
              <div class="label mb-2">Grund</div>
              <div class="flex flex-wrap gap-2">
                <button v-for="g in gruende" :key="g.id" type="button" class="rounded-full border px-3.5 py-1.5 text-sm transition" :class="grund === g.id ? 'border-accent bg-accent-soft font-medium text-accent' : 'border-line hover:border-accent/50'" @click="grund = g.id">{{ g.text }}</button>
              </div>
              <RouterLink to="/stammdaten/absagegruende" class="mt-2 inline-flex items-center gap-1 text-xs text-mute hover:text-accent" @click="emit('schliessen')"><Settings2 :size="12" /> Gründe in den Stammdaten anpassen</RouterLink>
            </div>

            <label class="block"><span class="label mb-1 block">Notiz (intern)</span>
              <textarea v-model="notiz" rows="3" class="field resize-y text-sm" placeholder="z. B. Mitbewerber 15 % günstiger, Kunde meldet sich 2027 wieder" /></label>

            <div v-if="mehrere">
              <button type="button" class="flex items-center gap-2 text-sm" :class="jePosition ? 'font-medium text-accent' : 'text-mute hover:text-ink'" @click="jePosition = !jePosition">
                <SplitSquareHorizontal :size="15" /> {{ jePosition ? 'Je Position abweichender Grund' : 'Einzelne Positionen haben einen anderen Grund …' }}
              </button>
              <ul v-if="jePosition" class="mt-3 space-y-2">
                <li v-for="p in angebot.positionen" :key="p.key" class="flex flex-wrap items-center gap-3 rounded-xl border border-line px-3 py-2">
                  <PartImage :teil="p.teil" :groesse="36" />
                  <div class="min-w-[160px] flex-1">
                    <div class="text-sm font-medium [overflow-wrap:anywhere]">{{ p.teil.name || 'Bauteil' }}</div>
                    <div class="text-xs text-mute tnum">{{ [p.teil.teilenummer, eur(p.ergebnis?.gesamt ?? 0)].filter(Boolean).join(' · ') }}</div>
                  </div>
                  <select v-model="posGrund[p.key]" class="field !w-auto !py-1.5 text-sm">
                    <option value="">wie oben{{ grund ? ` (${gruende.find((g) => g.id === grund)?.text ?? ''})` : '' }}</option>
                    <option v-for="g in gruende" :key="g.id" :value="g.id">{{ g.text }}</option>
                  </select>
                </li>
              </ul>
            </div>
          </div>

          <footer class="flex items-center justify-end gap-2 border-t border-line bg-surface2 px-6 py-4">
            <button class="btn" @click="emit('schliessen')">Abbrechen</button>
            <button class="btn btn-primary" :disabled="!grund || speichert" :class="!grund || speichert ? 'pointer-events-none opacity-40' : ''" @click="speichern"><XCircle :size="16" /> {{ alt ? 'Absage ändern' : 'Als „kein Auftrag“ kennzeichnen' }}</button>
          </footer>
        </div>
      </Transition>
    </div>
  </Teleport>
</template>
