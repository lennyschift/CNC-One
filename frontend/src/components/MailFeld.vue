<script setup>
// Feld für Mail-Adressen mit Vorschlägen beim Tippen: Ansprechpartner von Kunden und Lieferanten und Adressen aus dem
// Mailverkehr. Suche über Name, Firma oder Adresse; mehrere Empfänger mit Komma (oder einer mit `einzeln`).
// Pfeile wählen, Eingabe/Tab übernimmt, Esc schließt. Freies Eintippen bleibt immer möglich.
import { ref, computed, watch, nextTick, onBeforeUnmount } from 'vue';
import { useAdressen } from '../stores/adressen.js';
import { teilAn, einsetzen, aufraeumen, vorschlaege, istAdresse } from '../lib/mailadressen.js';

defineOptions({ inheritAttrs: false });
const props = defineProps({
  modelValue: { type: String, default: '' },
  einzeln: Boolean,
  bevorzugt: { type: String, default: '' }, // 'Kunde' | 'Lieferant': steht in den Vorschlägen weiter oben
  bezug: { type: Array, default: () => [] }, // Inhalt der anderen Felder (An, CC, BCC)
});
const emit = defineEmits(['update:modelValue']);
const adressen = useAdressen();
const feld = ref(null);
const blatt = ref(null);
const offen = ref(false);
const cursor = ref(0);
const aktiv = ref(-1);
const pos = ref({});
const id = `mailfeld-${Math.random().toString(36).slice(2, 9)}`;

const teil = computed(() => (props.einzeln ? { von: 0, bis: props.modelValue?.length ?? 0, text: (props.modelValue ?? '').trim() } : teilAn(props.modelValue ?? '', cursor.value)));
const treffer = computed(() => {
  if (!offen.value) return [];
  const t = props.modelValue ?? '';
  const eigene = props.einzeln ? [] : [t.slice(0, teil.value.von), t.slice(teil.value.bis)];
  return vorschlaege(adressen.liste, teil.value.text, { vergeben: [...eigene, ...props.bezug], bevorzugt: props.bevorzugt });
});
// Schon fertig getippte Adressen nicht ungefragt durch einen ähnlichen Vorschlag ersetzen
watch(treffer, (l) => { aktiv.value = l.length && teil.value.text && !istAdresse(teil.value.text) ? 0 : -1; nextTick(platzieren); });

function merken() { cursor.value = feld.value?.selectionStart ?? (props.modelValue ?? '').length; }
function eingabe(e) { emit('update:modelValue', e.target.value); merken(); offen.value = true; }
function verlassen() {
  offen.value = false;
  const sauber = props.einzeln ? (props.modelValue ?? '').trim() : aufraeumen(props.modelValue);
  if (sauber !== (props.modelValue ?? '')) emit('update:modelValue', sauber);
}
function waehlen(a) {
  const r = einsetzen(props.modelValue ?? '', cursor.value, a.email, !props.einzeln);
  emit('update:modelValue', r.text);
  offen.value = false;
  cursor.value = r.cursor;
  nextTick(() => { feld.value?.focus(); feld.value?.setSelectionRange(r.cursor, r.cursor); });
}
function taste(e) {
  if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
  if (!offen.value) {
    if (e.key === 'ArrowDown') { e.preventDefault(); merken(); offen.value = true; }
    return;
  }
  const n = treffer.value.length;
  if (!n) return;
  if (e.key === 'ArrowDown') { e.preventDefault(); aktiv.value = (aktiv.value + 1) % n; }
  else if (e.key === 'ArrowUp') { e.preventDefault(); aktiv.value = (Math.max(aktiv.value, 0) - 1 + n) % n; }
  else if ((e.key === 'Enter' || (e.key === 'Tab' && !e.shiftKey)) && aktiv.value >= 0) { e.preventDefault(); e.stopPropagation(); waehlen(treffer.value[aktiv.value]); }
  else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); offen.value = false; }
}

// Liste am body, damit sie in Dialogen mit Scrollbereich nicht abgeschnitten wird
function platzieren() {
  const r = feld.value?.getBoundingClientRect();
  if (!r || !treffer.value.length) return;
  const h = blatt.value?.offsetHeight ?? 260;
  const breite = Math.min(Math.max(r.width, 340), window.innerWidth - 16);
  const unten = r.bottom + 4 + h <= window.innerHeight || r.top < h;
  pos.value = { top: `${unten ? r.bottom + 4 : r.top - 4 - h}px`, left: `${Math.max(8, Math.min(r.left, window.innerWidth - breite - 8))}px`, width: `${breite}px` };
}
function hoeren(an) {
  const f = an ? 'addEventListener' : 'removeEventListener';
  window[f]('resize', platzieren);
  window[f]('scroll', platzieren, true);
}
watch(offen, hoeren);
onBeforeUnmount(() => hoeren(false));
</script>

<template>
  <input
    ref="feld" type="text" inputmode="email" autocomplete="off" spellcheck="false" class="field" v-bind="$attrs" :value="modelValue"
    role="combobox" aria-autocomplete="list" :aria-expanded="treffer.length > 0" :aria-controls="id" :aria-activedescendant="aktiv >= 0 && treffer.length ? `${id}-${aktiv}` : undefined"
    @focus="adressen.laden()" @input="eingabe" @click="merken" @keydown="taste" @blur="verlassen"
  />
  <Teleport to="body">
    <div v-if="treffer.length" :id="id" ref="blatt" role="listbox" aria-label="Adressvorschläge" class="card fixed z-[95] max-h-[320px] overflow-auto p-1 shadow-2xl" :style="pos" @mousedown.prevent>
      <div
        v-for="(a, i) in treffer" :id="`${id}-${i}`" :key="a.email" role="option" :aria-selected="i === aktiv"
        class="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-1.5" :class="i === aktiv ? 'bg-accent-soft' : 'hover:bg-surface2'"
        @mousemove="aktiv = i" @click="waehlen(a)"
      >
        <div class="min-w-0 flex-1 [overflow-wrap:anywhere]">
          <p class="text-sm">{{ a.name || a.email }}</p>
          <p v-if="a.name || a.firma" class="text-xs text-mute">{{ [a.name ? a.email : '', a.firma].filter(Boolean).join(' · ') }}</p>
        </div>
        <span v-if="a.art || a.zusatz" class="shrink-0 text-right text-[11px] text-mute">{{ a.art }}<template v-if="a.zusatz"><br v-if="a.art" />{{ a.zusatz }}</template></span>
      </div>
    </div>
  </Teleport>
</template>
