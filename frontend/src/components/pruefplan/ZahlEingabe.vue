<script setup>
// Zahl streng eingeben: Komma oder Punkt, sonst nichts. Ungültiges („80.04.1“, „8O“) wird rot und nicht übernommen.
import { ref, watch } from 'vue';
import { zahl, de } from '../../lib/pruefplan/toleranz';

const props = defineProps({
  modelValue: { type: Number, default: null },
  placeholder: { type: String, default: '' },
  feldKlasse: { type: String, default: '' },
  status: { type: String, default: '' }, // 'ok' | 'nok' für die Farbe
  readonly: { type: Boolean, default: false },
});
const emit = defineEmits(['update:modelValue', 'enter', 'blur']);
const text = ref(props.modelValue == null ? '' : de(props.modelValue, 6));
const fokus = ref(false);
const ungueltig = ref(false);
watch(() => props.modelValue, (v) => { if (!fokus.value) { text.value = v == null ? '' : de(v, 6); ungueltig.value = false; } });

function eingabe(e) {
  text.value = e.target.value;
  if (!text.value.trim()) { ungueltig.value = false; emit('update:modelValue', null); return; }
  const z = zahl(text.value);
  ungueltig.value = z === null;
  if (z !== null) emit('update:modelValue', z);
}
function weg() {
  fokus.value = false;
  if (!ungueltig.value) text.value = props.modelValue == null ? '' : de(props.modelValue, 6);
  emit('blur');
}
const FARBE = { ok: 'border-ok/60 bg-ok/10', nok: 'border-accent/70 bg-accent-soft text-accent font-semibold' };
</script>

<template>
  <input
    :value="text" type="text" inputmode="decimal" :placeholder="placeholder" :readonly="readonly" autocomplete="off"
    class="field tabular-nums" :class="[feldKlasse, ungueltig ? '!border-accent !bg-accent-soft' : FARBE[status] || '']"
    :title="ungueltig ? 'Keine gültige Zahl (z. B. 12,34 oder -0,05)' : ''"
    @input="eingabe" @focus="fokus = true" @blur="weg" @keydown.enter.prevent="emit('enter', $event)"
  />
</template>
