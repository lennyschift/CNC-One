<script setup>
// Schnellzugriff: Knöpfe zu den Bereichen, die man oft braucht (Auswahl in den Einstellungen).
import { computed } from 'vue';
import { ArrowRight } from '@lucide/vue';
import { ZIELE } from '../../data/homeFenster.js';
import { useHome } from '../../stores/home.js';

const props = defineProps({fenster: Object, einstellungen: Boolean, daten: null });
const home = useHome();
const gewaehlt = computed(() => (props.fenster.opt?.ziele ?? []).filter((z) => ZIELE[z]));
function umschalten(z) {
  const l = props.fenster.opt?.ziele ?? [];
  home.opt(props.fenster.id, { ziele: l.includes(z) ? l.filter((x) => x !== z) : [...l, z] });
}
</script>

<template>
  <div v-if="einstellungen" class="mb-3 flex flex-wrap gap-1.5 rounded-xl bg-surface2 p-2">
    <button v-for="(z, k) in ZIELE" :key="k" type="button" class="rounded-full border px-2.5 py-1 text-xs transition" :class="gewaehlt.includes(k) ? 'border-accent/50 bg-accent-soft text-accent' : 'border-line bg-surface text-mute hover:text-ink'" @click="umschalten(k)">{{ z.label }}</button>
  </div>
  <div class="grid gap-2 [grid-template-columns:repeat(auto-fill,minmax(150px,1fr))]">
    <RouterLink v-for="(z, i) in gewaehlt" :key="z" :to="ZIELE[z].to" class="btn justify-between" :class="i === 0 ? 'btn-primary' : ''">{{ ZIELE[z].label }} <ArrowRight :size="14" /></RouterLink>
  </div>
</template>
