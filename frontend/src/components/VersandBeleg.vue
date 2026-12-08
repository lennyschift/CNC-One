<script setup>
// Die Mails zu einem Beleg (Auftrag, Rechnung …) mit ihrem Status aus dem Versandprotokoll.
import { ref, watch } from 'vue';
import { call } from '../data/api.js';
import VersandStatus from './VersandStatus.vue';

const props = defineProps({ typ: { type: String, required: true }, name: { type: String, default: '' }, stand: { type: [String, Number], default: '' } });
const liste = ref([]);

async function laden() {
  if (!props.name) return;
  try {
    liste.value = await call('cnc_one.api.versand.fuer', { bezug_typ: props.typ, bezug_name: props.name });
  } catch {
    liste.value = [];
  }
}
watch(() => [props.typ, props.name, props.stand], laden, { immediate: true });
</script>

<template>
  <span v-if="liste.length" class="flex flex-col gap-1">
    <span v-for="v in liste" :key="v.id" class="flex flex-wrap items-start gap-1.5 text-xs">
      <span v-if="liste.length > 1" class="pt-0.5 text-mute tnum">{{ v.datum.slice(8, 10) }}.{{ v.datum.slice(5, 7) }}. {{ v.datum.slice(11, 16) }}</span>
      <VersandStatus :v="v" />
    </span>
  </span>
</template>
