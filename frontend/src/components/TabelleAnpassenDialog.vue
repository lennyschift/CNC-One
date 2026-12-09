<script setup>
// „Tabelle anpassen“: welche Spalten die Tabelle der Anfrage-Mail hat, in welcher Reihenfolge und mit welcher Überschrift,
// je Anfrage-Art (Fremdvergabe, Material, Sonstiges). Gilt für alle Anfragen dieser Art, gespeichert in den Mail-Einstellungen.
import { ref, computed, onMounted } from 'vue';
import { X, ArrowUp, ArrowDown, RotateCcw, Loader, Check } from '@lucide/vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import Toggle from './Toggle.vue';

const props = defineProps({ art: { type: String, default: '' } });
const emit = defineEmits(['schliessen', 'gespeichert']);
const ui = useUi();

const daten = ref(null);
const art = ref('');
const entwurf = ref({});
const speichert = ref(false);

onMounted(async () => {
  try {
    daten.value = await call('cnc_one.api.anfrage.tabelle_layout');
    entwurf.value = JSON.parse(JSON.stringify(daten.value.layouts));
    art.value = daten.value.arten.includes(props.art) ? props.art : daten.value.arten[0];
  } catch (e) { ui.toast(e.message, 'warn'); emit('schliessen'); }
});

const katalog = computed(() => Object.fromEntries((daten.value?.katalog ?? []).map((k) => [k.k, k])));
const layout = computed(() => entwurf.value[art.value]);
const geaendert = computed(() => daten.value && JSON.stringify(entwurf.value[art.value]) !== JSON.stringify(daten.value.layouts[art.value]));
const vorschau = computed(() => (layout.value?.spalten ?? []).filter((s) => s.an).map((s) => s.t || katalog.value[s.k]?.t));

function schieben(i, d) {
  const l = layout.value.spalten;
  const j = i + d;
  if (j < 0 || j >= l.length) return;
  [l[i], l[j]] = [l[j], l[i]];
}
function standard() {
  layout.value.spalten = daten.value.katalog.map((k) => ({ k: k.k, t: k.t, an: k.k !== 'rohmaterial' }));
  layout.value.leereAusblenden = true;
}

async function speichern() {
  speichert.value = true;
  try {
    daten.value = await call('cnc_one.api.anfrage.tabelle_layout_speichern', { art: art.value, layout: JSON.stringify(layout.value) });
    entwurf.value[art.value] = JSON.parse(JSON.stringify(daten.value.layouts[art.value]));
    ui.toast(`Tabelle für ${art.value} gespeichert`, 'ok');
    emit('gespeichert');
  } catch (e) { ui.toast(e.message, 'warn'); } finally { speichert.value = false; }
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-[60] grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <div class="card flex max-h-[92vh] w-[min(720px,96vw)] flex-col overflow-hidden shadow-2xl">
        <header class="flex items-center justify-between border-b border-line px-6 py-4">
          <div>
            <h2 class="text-base font-semibold">Tabelle der Anfrage-Mail anpassen</h2>
            <p class="text-xs text-mute">Gilt für alle Anfragen dieser Art, auch für schon angelegte, die noch verschickt werden.</p>
          </div>
          <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
        </header>
        <div v-if="!daten" class="flex items-center gap-2 p-6 text-sm text-mute"><Loader :size="15" class="animate-spin" /> Wird geladen …</div>
        <div v-else class="min-h-0 flex-1 space-y-4 overflow-auto px-6 py-5">
          <div class="flex flex-wrap gap-1.5">
            <button v-for="a in daten.arten" :key="a" type="button" class="rounded-full border px-3 py-1 text-sm"
              :class="a === art ? 'border-accent bg-accent/10 text-accent' : 'border-line text-mute hover:bg-surface2'" @click="art = a">{{ a }}</button>
          </div>
          <div class="rounded-xl border border-line">
            <div class="grid grid-cols-[auto_1fr_1.3fr_auto] items-center gap-x-3 border-b border-line px-3 py-2 text-[11px] uppercase tracking-wide text-mute">
              <span>In Tabelle</span><span>Spalte</span><span>Überschrift in der Mail</span><span>Reihenfolge</span>
            </div>
            <div v-for="(s, i) in layout.spalten" :key="s.k" class="grid grid-cols-[auto_1fr_1.3fr_auto] items-center gap-x-3 border-b border-line px-3 py-2 last:border-0" :class="s.an ? '' : 'opacity-60'">
              <input v-model="s.an" type="checkbox" class="h-4 w-4 accent-[var(--color-accent)]" :aria-label="`${katalog[s.k]?.t} in der Tabelle`" />
              <div class="min-w-0">
                <div class="text-sm font-medium">{{ katalog[s.k]?.t }}</div>
                <div class="text-[11px] leading-snug text-mute">{{ katalog[s.k]?.erklaerung }}</div>
              </div>
              <input v-model="s.t" class="field !py-1 text-sm" :placeholder="katalog[s.k]?.t" :disabled="!s.an" maxlength="40" />
              <div class="flex gap-0.5">
                <button type="button" class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 disabled:opacity-30" :disabled="i === 0" title="nach vorne" @click="schieben(i, -1)"><ArrowUp :size="14" /></button>
                <button type="button" class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 disabled:opacity-30" :disabled="i === layout.spalten.length - 1" title="nach hinten" @click="schieben(i, 1)"><ArrowDown :size="14" /></button>
              </div>
            </div>
          </div>
          <Toggle v-model="layout.leereAusblenden" klein label="Spalten weglassen, die in keiner Zeile etwas enthalten" />
          <div class="rounded-xl bg-surface2 px-3 py-2 text-xs">
            <span class="text-mute">Kopf der Tabelle: </span>
            <span v-if="vorschau.length">{{ vorschau.join(' · ') }}</span>
            <span v-else class="text-warn">keine Spalte gewählt</span>
          </div>
        </div>
        <footer v-if="daten" class="flex items-center justify-between gap-3 border-t border-line px-6 py-3">
          <button type="button" class="btn text-sm" @click="standard"><RotateCcw :size="14" /> Standard</button>
          <div class="flex gap-2">
            <button type="button" class="btn text-sm" @click="emit('schliessen')">Schließen</button>
            <button type="button" class="btn btn-primary text-sm" :disabled="!geaendert || !vorschau.length || speichert" :class="!geaendert || !vorschau.length || speichert ? 'pointer-events-none opacity-40' : ''" @click="speichern">
              <Loader v-if="speichert" :size="14" class="animate-spin" /><Check v-else :size="14" /> Für {{ art }} speichern
            </button>
          </div>
        </footer>
      </div>
    </div>
  </Teleport>
</template>
