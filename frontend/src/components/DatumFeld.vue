<script setup>
// Datumsfeld mit Kalenderwoche: zeigt immer Datum und KW. Eingabe als Tag (30.11.2026, 3011, 30.11.) oder als KW
// („KW 49“, „kw2/2027“) — eine KW ergibt den Montag der Woche. Der Kalender hat links die KW-Spalte: Klick auf einen Tag
// wählt den Tag, Klick auf die KW wählt die Woche (Montag). Wert (v-model) bleibt ein ISO-Text „JJJJ-MM-TT“ wie bisher.
import { ref, computed, watch, nextTick, onBeforeUnmount, useAttrs, normalizeClass } from 'vue';
import { CalendarDays, ChevronLeft, ChevronRight } from '@lucide/vue';
import { alsDatum, alsIso, isoWoche, kwText, datumText, eingabeDeuten, monatsWochen } from '../lib/kw.js';

defineOptions({ inheritAttrs: false });
const props = defineProps({
  modelValue: { type: String, default: '' },
  feldKlasse: { type: String, default: '' }, // Klassen für das Eingabefeld (z. B. „!py-1 text-xs gelb“)
  klein: Boolean,
  disabled: Boolean,
  placeholder: { type: String, default: 'TT.MM.JJJJ oder KW' },
});
const emit = defineEmits(['update:modelValue', 'change']);
const attrs = useAttrs();
// Breite (w-…) gilt für den Rahmen, alles andere am Feld
const klassen = computed(() => normalizeClass(attrs.class).split(/\s+/).filter(Boolean));
const rahmenKlasse = computed(() => klassen.value.filter((k) => /^!?(w-|min-w-|max-w-|flex-|shrink|grow|mt-|mb-|ml-|mr-)/.test(k)).join(' '));
const feldAttrs = computed(() => { const { class: _k, style: _s, ...rest } = attrs; return rest; });
const feldExtra = computed(() => [props.feldKlasse, ...klassen.value.filter((k) => !rahmenKlasse.value.split(' ').includes(k))].join(' '));

const text = ref('');
const fokus = ref(false);
const falsch = ref(false);
const anzeigen = () => { text.value = datumText(props.modelValue); falsch.value = false; };
watch(() => props.modelValue, () => { if (!fokus.value) anzeigen(); }, { immediate: true });
const kw = computed(() => (props.modelValue ? kwText(props.modelValue, alsDatum(props.modelValue)?.getFullYear()) : ''));

function setzen(iso) {
  if (iso === props.modelValue) { anzeigen(); return; }
  emit('update:modelValue', iso);
  emit('change', iso);
  text.value = datumText(iso);
  falsch.value = false;
}
function uebernehmen() {
  const iso = eingabeDeuten(text.value);
  if (iso === null) { falsch.value = true; return false; }
  setzen(iso);
  return true;
}
function verlassen() { fokus.value = false; if (!uebernehmen()) setTimeout(anzeigen, 1500); }
function taste(e) {
  if (e.key === 'Enter') { e.preventDefault(); uebernehmen(); }
  else if (e.key === 'Escape' && offen.value) { e.stopPropagation(); offen.value = false; }
  else if (e.key === 'ArrowDown' && e.altKey) { e.preventDefault(); oeffnen(); }
  else if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') && props.modelValue) {
    // Pfeil hoch/runter: ±1 Tag, mit Umschalt ±1 Woche
    e.preventDefault();
    const d = alsDatum(props.modelValue);
    d.setDate(d.getDate() + (e.key === 'ArrowUp' ? 1 : -1) * (e.shiftKey ? 7 : 1));
    setzen(alsIso(d));
  }
}

// ---- Kalender (am body, damit er in Dialogen mit Scrollbereich nicht abgeschnitten wird)
const offen = ref(false);
const rahmen = ref(null);
const blatt = ref(null);
const pos = ref({ top: 0, left: 0 });
const ansicht = ref({ jahr: 0, monat: 0 });
const heute = alsIso(new Date());
function oeffnen() {
  if (props.disabled) return;
  const d = alsDatum(props.modelValue) ?? new Date();
  ansicht.value = { jahr: d.getFullYear(), monat: d.getMonth() };
  offen.value = true;
  nextTick(platzieren);
}
function platzieren() {
  const r = rahmen.value?.getBoundingClientRect();
  if (!r) return;
  const h = blatt.value?.offsetHeight ?? 340;
  const w = blatt.value?.offsetWidth ?? 300;
  const unten = r.bottom + 6 + h <= window.innerHeight;
  pos.value = { top: unten ? r.bottom + 6 : Math.max(8, r.top - 6 - h), left: Math.min(Math.max(8, r.left), window.innerWidth - w - 8) };
}
function aussen(e) { if (offen.value && !rahmen.value?.contains(e.target) && !blatt.value?.contains(e.target)) offen.value = false; }
watch(offen, (o) => {
  if (o) { document.addEventListener('pointerdown', aussen, true); window.addEventListener('resize', platzieren); window.addEventListener('scroll', platzieren, true); }
  else { document.removeEventListener('pointerdown', aussen, true); window.removeEventListener('resize', platzieren); window.removeEventListener('scroll', platzieren, true); }
});
onBeforeUnmount(() => { offen.value = false; });

const wochen = computed(() => monatsWochen(ansicht.value.jahr, ansicht.value.monat));
const monatName = computed(() => new Date(ansicht.value.jahr, ansicht.value.monat, 1).toLocaleDateString('de-DE', { month: 'long', year: 'numeric' }));
function blaettern(n) {
  const d = new Date(ansicht.value.jahr, ansicht.value.monat + n, 1);
  ansicht.value = { jahr: d.getFullYear(), monat: d.getMonth() };
}
const gewaehlteWoche = computed(() => isoWoche(props.modelValue));
const istGewaehlteWoche = (w) => gewaehlteWoche.value && w.kw === gewaehlteWoche.value.kw && w.jahr === gewaehlteWoche.value.jahr;
function tagWaehlen(iso) { setzen(iso); offen.value = false; }
function wocheWaehlen(w) { setzen(w.tage[0].iso); offen.value = false; }
function heuteWaehlen() { setzen(heute); offen.value = false; }
</script>

<template>
  <div ref="rahmen" class="relative" :class="rahmenKlasse || 'w-full'" :style="attrs.style">
    <input
      v-model="text"
      type="text"
      inputmode="numeric"
      autocomplete="off"
      class="field tnum"
      :class="[klein ? '!pr-[5.2rem]' : '!pr-[5.6rem]', falsch ? '!border-accent' : '', feldExtra]"
      :placeholder="placeholder"
      :disabled="disabled"
      :title="falsch ? 'Nicht verstanden – z. B. 30.11.2026, 3011 oder KW 49' : 'Datum oder Kalenderwoche (z. B. KW 49 = Montag der Woche); Pfeil hoch/runter ±1 Tag, mit Umschalt ±1 Woche'"
      v-bind="feldAttrs"
      @focus="fokus = true"
      @blur="verlassen"
      @keydown="taste"
    />
    <span class="pointer-events-none absolute inset-y-0 right-7 flex items-center">
      <span v-if="kw" class="rounded-md bg-surface2 px-1.5 py-0.5 font-medium text-mute tnum" :class="klein ? 'text-[10px]' : 'text-[11px]'">{{ kw }}</span>
    </span>
    <button type="button" class="absolute inset-y-0 right-0 grid w-7 place-items-center text-mute hover:text-ink disabled:opacity-40" :disabled="disabled" title="Kalender (Alt+↓)" tabindex="-1" @click.stop="offen ? (offen = false) : oeffnen()">
      <CalendarDays :size="klein ? 13 : 15" />
    </button>

    <Teleport to="body">
      <div v-if="offen" ref="blatt" class="card fixed z-[90] w-[300px] p-3 shadow-2xl" :style="{ top: `${pos.top}px`, left: `${pos.left}px` }" role="dialog" aria-label="Kalender" @keydown.esc.stop="offen = false">
        <div class="mb-2 flex items-center gap-1">
          <button type="button" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Monat zurück" @click="blaettern(-1)"><ChevronLeft :size="16" /></button>
          <span class="flex-1 text-center text-sm font-semibold capitalize">{{ monatName }}</span>
          <button type="button" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Monat vor" @click="blaettern(1)"><ChevronRight :size="16" /></button>
        </div>
        <div class="grid grid-cols-[2.4rem_repeat(7,1fr)] gap-0.5 text-center text-[11px]">
          <span class="py-1 font-semibold text-accent" title="Kalenderwoche">KW</span>
          <span v-for="t in ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']" :key="t" class="py-1 font-medium text-mute">{{ t }}</span>
          <template v-for="w in wochen" :key="`${w.jahr}-${w.kw}`">
            <button type="button" class="rounded-md py-1.5 font-semibold tnum transition" :class="istGewaehlteWoche(w) ? 'bg-accent text-white' : 'bg-accent-soft/60 text-accent hover:bg-accent-soft'" :title="`KW ${w.kw}/${w.jahr} wählen (Montag ${datumText(w.tage[0].iso)})`" @click="wocheWaehlen(w)">{{ w.kw }}</button>
            <button
              v-for="(t, i) in w.tage"
              :key="t.iso"
              type="button"
              class="rounded-md py-1.5 text-xs tnum transition hover:bg-surface2"
              :class="[
                t.iso === modelValue ? '!bg-accent font-semibold text-white' : istGewaehlteWoche(w) ? 'bg-accent-soft/40' : '',
                t.imMonat ? (i > 4 ? 'text-mute' : '') : 'text-mute/50',
                t.iso === heute && t.iso !== modelValue ? 'font-semibold ring-1 ring-inset ring-accent/50' : '',
              ]"
              @click="tagWaehlen(t.iso)"
            >{{ t.tag }}</button>
          </template>
        </div>
        <div class="mt-2 flex items-center gap-2 border-t border-line pt-2 text-xs">
          <button type="button" class="rounded-lg px-2 py-1 text-mute hover:bg-surface2 hover:text-ink" @click="heuteWaehlen">Heute</button>
          <button v-if="modelValue" type="button" class="rounded-lg px-2 py-1 text-mute hover:bg-surface2 hover:text-ink" @click="setzen(''); offen = false">Leeren</button>
          <span class="ml-auto text-[11px] text-mute">KW anklicken = Montag</span>
        </div>
      </div>
    </Teleport>
  </div>
</template>
