<script setup>
// Lieferanten für eine Anfrage wählen. Passende Lieferanten (laut ihren Leistungen: Behandlung mit ihren Eigenschaften
// bzw. Rohmaterial nach ISO-Gruppe/Werkstoff) stehen oben mit Grund; „Vorgeschlagene wählen“ hakt sie an. Gewählt wird
// nichts von selbst, damit keine Anfrage an den falschen Lieferanten geht.
import { computed } from 'vue';
import { Sparkles } from '@lucide/vue';
import { lieferantenVorschlag } from '../lib/behandlung.js';

const props = defineProps({
  lieferanten: { type: Array, required: true },
  gewaehlt: { type: Object, required: true }, // { [id]: true }
  bedarfe: { type: Array, default: () => [] }, // [{ art, werte } | { werkstoff, iso }]
  spalten: { type: Boolean, default: false },
  extra: { type: Object, default: () => ({}) }, // weitere Gründe je Lieferantenname, z. B. { 'Eloxal GmbH': ['zuletzt beauftragt'] }
});

const vorschlag = computed(() => {
  const v = lieferantenVorschlag(props.lieferanten, props.bedarfe);
  for (const l of props.lieferanten) if (props.extra[l.name]?.length) v[l.id] = [...new Set([...props.extra[l.name], ...(v[l.id] ?? [])])];
  return v;
});
const sortiert = computed(() => [...props.lieferanten].sort((a, b) => (vorschlag.value[b.id]?.length ?? 0) - (vorschlag.value[a.id]?.length ?? 0)));
const offen = computed(() => Object.keys(vorschlag.value).filter((id) => !props.gewaehlt[id]));
function vorgeschlageneWaehlen() { for (const id of offen.value) props.gewaehlt[id] = true; }
</script>

<template>
  <div>
    <div v-if="Object.keys(vorschlag).length" class="mb-2 flex flex-wrap items-center gap-2 text-xs">
      <span class="inline-flex items-center gap-1 text-ok"><Sparkles :size="13" /> {{ Object.keys(vorschlag).length }} vorgeschlagene{{ Object.keys(vorschlag).length === 1 ? 'r' : '' }} Lieferant{{ Object.keys(vorschlag).length === 1 ? '' : 'en' }}</span>
      <button v-if="offen.length" type="button" class="btn !py-1 !text-xs" @click="vorgeschlageneWaehlen">Vorgeschlagene wählen</button>
    </div>
    <p v-else-if="bedarfe.length" class="mb-2 text-xs text-mute">Noch kein Vorschlag: kein Lieferant hat dafür Leistungen hinterlegt (Stammdaten › Lieferanten › Leistungen) und es wurde noch nie angefragt.</p>
    <div :class="spalten ? 'grid gap-1.5 sm:grid-cols-2' : 'space-y-1.5'">
      <label v-for="l in sortiert" :key="l.id" class="flex cursor-pointer items-start gap-3 rounded-xl border px-3 py-2 text-sm transition" :class="gewaehlt[l.id] ? 'border-accent bg-accent-soft' : vorschlag[l.id] ? 'border-ok/50 hover:border-ok' : 'border-line hover:border-mute'">
        <input v-model="gewaehlt[l.id]" type="checkbox" class="mt-0.5 accent-[var(--accent)]" />
        <span class="min-w-0 flex-1">
          <span class="block">{{ l.name }}</span>
          <span v-if="vorschlag[l.id]" class="mt-0.5 flex flex-wrap gap-1"><span v-for="g in vorschlag[l.id]" :key="g" class="rounded-full bg-ok/10 px-2 py-px text-[11px] text-ok">passt: {{ g }}</span></span>
        </span>
        <span v-if="l.leistung" class="text-right text-xs text-mute">{{ l.leistung }}</span>
      </label>
    </div>
  </div>
</template>
