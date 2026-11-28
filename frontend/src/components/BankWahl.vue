<script setup>
// Auf welches unserer Konten der Kunde überweisen soll (Vorgabe am Kunden, je Rechnung änderbar). Der Satz dazu steht
// auf der Rechnung unter der Tabelle: „Bitte überweisen Sie … bis zum … auf folgendes Konto: …“.
import { computed } from 'vue';
import { Landmark, Check } from '@lucide/vue';
import { useFirma } from '../stores/firma.js';

const props = defineProps({
  modelValue: { type: String, default: '' }, // IBAN ohne Leerzeichen
  text: { type: String, default: '' }, // Zahlungshinweis, wie er auf der Rechnung steht (vom Server)
  deaktiviert: { type: Boolean, default: false },
});
const emit = defineEmits(['update:modelValue']);
const firma = useFirma();
const kurz = (iban) => String(iban ?? '').replace(/\s/g, '').toUpperCase();
const banken = computed(() => firma.firma.banken ?? []);
const gewaehlt = computed(() => banken.value.find((b) => kurz(b.iban) === kurz(props.modelValue)) ?? banken.value[0]);
</script>

<template>
  <div>
    <span class="label mb-1 flex items-center gap-1.5"><Landmark :size="12" /> Überweisung auf</span>
    <div v-if="banken.length" class="grid gap-1.5" :class="banken.length > 1 ? 'sm:grid-cols-2' : ''">
      <button
        v-for="b in banken"
        :key="b.iban"
        type="button"
        class="flex items-start gap-2 rounded-xl border px-3 py-2 text-left transition disabled:cursor-default"
        :class="gewaehlt === b ? 'border-accent bg-accent-soft/50' : 'border-line hover:border-accent/50'"
        :disabled="deaktiviert"
        @click="emit('update:modelValue', kurz(b.iban))"
      >
        <span class="mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full border" :class="gewaehlt === b ? 'border-accent bg-accent text-white' : 'border-line'"><Check v-if="gewaehlt === b" :size="10" /></span>
        <span class="min-w-0"><span class="block text-sm font-medium">{{ b.bezeichnung }}</span><span class="block truncate text-[11px] text-mute tnum">{{ b.iban }}</span></span>
      </button>
    </div>
    <p v-else class="text-xs text-warn">In den Firmendaten ist noch keine Bank hinterlegt.</p>
    <p v-if="text" class="mt-2 whitespace-pre-line rounded-lg bg-surface2 px-3 py-2 text-[11.5px] leading-snug text-mute">{{ text }}</p>
  </div>
</template>
