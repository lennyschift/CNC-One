<script setup>
// Übersicht über die Angebote ohne Auftrag: Anzahl und Wert je Absagegrund im gewählten Zeitraum, als Balken.
// Rechnet auf allen abgelehnten Angeboten; ein Klick auf einen Grund filtert die Liste darunter.
import { ref, computed } from 'vue';
import { ThumbsDown } from '@lucide/vue';
import { auswertung, zeitraum } from '../lib/absage.js';
import { eur } from '../lib/format.js';

const props = defineProps({ angebote: { type: Array, required: true } });
const emit = defineEmits(['grund']);
const ZEITRAEUME = { '90t': 'letzte 90 Tage', '12m': 'letzte 12 Monate', jahr: 'dieses Jahr', vorjahr: 'Vorjahr', alle: 'alle' };
const raum = ref('12m');
const r = computed(() => auswertung(props.angebote, zeitraum(raum.value)));
const max = computed(() => Math.max(0, ...r.value.zeilen.map((z) => z.wert)) || 1);
</script>

<template>
  <section class="card mb-4 p-5">
    <div class="mb-4 flex flex-wrap items-center gap-3">
      <h3 class="flex items-center gap-2 text-sm font-semibold"><ThumbsDown :size="15" class="text-accent" /> Kein Auftrag nach Grund</h3>
      <span class="text-xs text-mute tnum">{{ r.anzahl }} Angebot{{ r.anzahl === 1 ? '' : 'e' }} · {{ eur(r.wert) }}</span>
      <div class="ml-auto flex gap-1 rounded-xl border border-line bg-surface p-0.5">
        <button v-for="(l, k) in ZEITRAEUME" :key="k" class="rounded-lg px-2.5 py-1 text-xs transition" :class="raum === k ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="raum = k">{{ l }}</button>
      </div>
    </div>
    <ul v-if="r.zeilen.length" class="space-y-2.5">
      <li v-for="z in r.zeilen" :key="z.grund" class="grid cursor-pointer grid-cols-[minmax(140px,220px)_1fr_auto] items-center gap-3 rounded-lg px-1 hover:bg-surface2" title="Nur Angebote mit diesem Grund in der Liste zeigen" @click="emit('grund', z.grund)">
        <span class="text-sm [overflow-wrap:anywhere]">{{ z.grund }}</span>
        <span class="h-3 overflow-hidden rounded-full bg-surface2"><span class="block h-full rounded-full bg-accent transition-all duration-500" :style="{ width: `${(z.wert / max) * 100}%` }" /></span>
        <span class="text-right text-xs tnum"><strong class="text-sm">{{ eur(z.wert) }}</strong> · {{ z.angebote }} Angebot{{ z.angebote === 1 ? '' : 'e' }} · {{ Math.round(z.anteil * 100) }} %</span>
      </li>
    </ul>
    <p v-else class="text-sm text-mute">Keine abgelehnten Angebote in diesem Zeitraum.</p>
  </section>
</template>
