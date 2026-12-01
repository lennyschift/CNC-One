<script setup>
// Wiederholteil-Zeichen (Pfeile im Kreis) an jeder Bauteil-Karte: grün = schon gefertigt, orange = schon kalkuliert,
// aber noch nie gefertigt. Der Beleg, in dem das Teil gerade steht, zählt nicht mit. Der Hinweis nennt Anzahl und
// letzten Beleg; die Einzelheiten zeigt die Historie am Bauteil.
import { computed, watch } from 'vue';
import { RefreshCw } from '@lucide/vue';
import { useWiederholung, wiederholStand } from '../stores/wiederholung.js';

const props = defineProps({
  bauteil: { type: String, default: '' },
  angebot: { type: String, default: '' },
  auftrag: { type: String, default: '' },
  fertigung: { type: String, default: '' },
  frueher: { type: Boolean, default: false },
  groesse: { type: Number, default: 15 },
  mitText: { type: Boolean, default: false },
});
const w = useWiederholung();
watch(() => props.bauteil, (b) => w.anfordern(b), { immediate: true });
const stand = computed(() => wiederholStand(w.daten[props.bauteil], props));
const farbe = computed(() => (stand.value.art === 'gefertigt' ? 'text-ok' : 'text-warn'));
const kurz = computed(() => (stand.value.art === 'gefertigt' ? 'Wiederholteil' : 'schon kalkuliert'));
</script>

<template>
  <span v-if="stand.art" class="inline-flex shrink-0 items-center gap-1 align-middle" :class="farbe" :title="stand.text" :aria-label="stand.text">
    <RefreshCw :size="groesse" :stroke-width="2.4" />
    <span v-if="mitText" class="text-[11px] font-semibold">{{ kurz }}</span>
  </span>
</template>
