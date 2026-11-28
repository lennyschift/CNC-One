<script setup>
// Bestellnummer des Kunden. Hat der Kunde einen festen Anfang (z. B. 60000 aus SAP), steht er beim Hineinklicken
// schon im leeren Feld; man tippt nur noch den fortlaufenden Teil.
import { computed, ref, onMounted, nextTick } from 'vue';
import { stammdatenRoh } from '../data/repo.js';

const props = defineProps({
  modelValue: { type: String, default: '' },
  kundeId: { type: String, default: '' },
  platzhalter: { type: String, default: 'z. B. 4500012345' },
  autofocus: { type: Boolean, default: false },
});
const emit = defineEmits(['update:modelValue', 'change', 'enter', 'esc']);
const feld = ref(null);

const praefix = computed(() => (stammdatenRoh().kunden ?? []).find((k) => k.id === props.kundeId)?.bestellPraefix ?? '');

async function fokus() {
  if (props.modelValue || !praefix.value) return;
  emit('update:modelValue', praefix.value);
  await nextTick();
  const el = feld.value;
  if (el) el.setSelectionRange(el.value.length, el.value.length);
}
onMounted(async () => {
  if (!props.autofocus) return;
  await nextTick();
  feld.value?.focus();
});
// nur der Anfang eingetragen: wie leer behandeln
function verlassen() {
  if (praefix.value && props.modelValue.trim() === praefix.value) emit('update:modelValue', '');
}
</script>

<template>
  <input
    ref="feld"
    :value="modelValue"
    class="field tnum"
    :placeholder="praefix ? `${praefix}…` : platzhalter"
    :title="praefix ? `Bestellnummern dieses Kunden beginnen mit ${praefix}` : ''"
    @input="emit('update:modelValue', $event.target.value)"
    @focus="fokus"
    @blur="verlassen"
    @change="emit('change')"
    @keydown.enter="emit('enter')"
    @keydown.esc="emit('esc')"
  />
</template>
