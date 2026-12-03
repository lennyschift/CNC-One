<script setup>
// Kennzahlen als Kacheln; welche, wählt jeder selbst (Einstellungen im Anpassen-Modus). Klick führt zum Bereich.
import { computed } from 'vue';
import { KENNZAHLEN } from '../../data/homeFenster.js';
import { eur } from '../../lib/format.js';
import { useHome } from '../../stores/home.js';

const props = defineProps({ fenster: Object, daten: Object, einstellungen: Boolean });
const home = useHome();
const erlaubt = computed(() => Object.entries(KENNZAHLEN).filter(([, k]) => home.preise || !k.geld));
const gewaehlt = computed(() => (props.fenster.opt?.kpis ?? []).filter((k) => KENNZAHLEN[k] && (home.preise || !KENNZAHLEN[k].geld)));
function umschalten(k) {
  const l = props.fenster.opt?.kpis ?? [];
  home.opt(props.fenster.id, { kpis: l.includes(k) ? l.filter((x) => x !== k) : [...l, k] });
}
const wert = (k) => props.daten?.[k];
const ton = (k) => (wert(k) > 0 && KENNZAHLEN[k].ton ? (KENNZAHLEN[k].ton === 'accent' ? 'text-accent' : 'text-warn') : '');
</script>

<template>
  <div v-if="einstellungen" class="mb-3 flex flex-wrap gap-1.5 rounded-xl bg-surface2 p-2">
    <button v-for="[k, x] in erlaubt" :key="k" type="button" class="rounded-full border px-2.5 py-1 text-xs transition" :class="gewaehlt.includes(k) ? 'border-accent/50 bg-accent-soft text-accent' : 'border-line bg-surface text-mute hover:text-ink'" @click="umschalten(k)">{{ x.label }}</button>
  </div>
  <div v-if="!gewaehlt.length" class="py-6 text-center text-sm text-mute">Keine Kennzahl gewählt. Unter „Anpassen“ → Einstellungen auswählen.</div>
  <div class="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(160px,1fr))]">
    <RouterLink v-for="k in gewaehlt" :key="k" :to="KENNZAHLEN[k].ziel" class="rounded-xl border border-line bg-surface2/50 px-3.5 py-3 transition hover:border-mute/40 hover:bg-surface2">
      <div class="text-xs text-mute">{{ KENNZAHLEN[k].label }}</div>
      <div class="mt-1 text-2xl font-semibold tnum" :class="ton(k)">
        <template v-if="wert(k) === undefined || wert(k) === null">–</template>
        <template v-else-if="KENNZAHLEN[k].geld">{{ eur(wert(k)) }}</template>
        <template v-else>{{ wert(k) }}</template>
      </div>
      <div v-if="KENNZAHLEN[k].hinweis" class="mt-0.5 text-[11px] text-mute">{{ KENNZAHLEN[k].hinweis }}</div>
    </RouterLink>
  </div>
</template>
