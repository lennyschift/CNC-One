<script setup>
// Auswahl aus einer Liste (z. B. Farben eines Verfahrens) mit „Andere …“ für einen eigenen Wert.
// Ohne Liste ist es ein normales Eingabefeld.
import { ref, computed, nextTick } from 'vue';
import { X } from '@lucide/vue';

const props = defineProps({
  modelValue: { type: String, default: '' },
  optionen: { type: Array, default: () => [] },
  platzhalter: { type: String, default: '' },
});
const emit = defineEmits(['update:modelValue']);

const frei = ref(false);
const feld = ref(null);
const eigener = computed(() => !!props.modelValue && !props.optionen.includes(props.modelValue));
const alsEingabe = computed(() => !props.optionen.length || frei.value);

async function gewaehlt(w) {
  if (w === '__andere__') {
    frei.value = true;
    emit('update:modelValue', '');
    await nextTick();
    feld.value?.focus();
    return;
  }
  emit('update:modelValue', w);
}
function zurueck() { frei.value = false; if (!props.optionen.includes(props.modelValue)) emit('update:modelValue', ''); }
</script>

<template>
  <div v-if="alsEingabe" class="relative">
    <input ref="feld" :value="modelValue" class="field" :class="frei ? '!pr-7' : ''" :placeholder="platzhalter" @input="emit('update:modelValue', $event.target.value)" />
    <button v-if="frei" type="button" class="absolute right-1.5 top-1/2 grid h-5 w-5 -translate-y-1/2 place-items-center rounded text-mute hover:text-accent" title="Zurück zur Auswahl" @click="zurueck"><X :size="12" /></button>
  </div>
  <select v-else class="field" :value="modelValue" @change="gewaehlt($event.target.value)">
    <option value="">– wählen –</option>
    <option v-if="eigener" :value="modelValue">{{ modelValue }}</option>
    <option v-for="o in optionen" :key="o" :value="o">{{ o }}</option>
    <option value="__andere__">Andere …</option>
  </select>
</template>
