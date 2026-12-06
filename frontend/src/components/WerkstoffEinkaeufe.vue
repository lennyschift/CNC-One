<script setup>
// Letzte Einkäufe eines Werkstoffs im Werkstoff-Dialog: Datum, Abmessung, Menge, €/kg, Lieferant. Bewusst kein Verlauf,
// weil der Preis je kg stark an der Menge hängt (Zuschnitt, Mindermenge, Fracht); die Menge steht immer daneben.
// Quellen: Wareneingang (Charge mit Gewicht und Preis) und Zuschläge auf Materialanfragen (jede Staffelmenge).
import { ref, watch } from 'vue';
import { useWerkstoff } from '../stores/werkstoff.js';
import { zahl } from '../lib/format.js';
import { datumText } from '../lib/kw.js';

const props = defineProps({ werkstoff: { type: String, default: '' }, richtwert: { type: Number, default: 0 } });
const ws = useWerkstoff();
const liste = ref(null);
watch(() => props.werkstoff, async (w) => { liste.value = w ? ((await ws.einkaeufe(w)) ?? []) : []; }, { immediate: true });
</script>

<template>
  <div v-if="werkstoff" class="border-t border-line pt-3">
    <div class="mb-2 flex flex-wrap items-baseline justify-between gap-2">
      <span class="text-sm font-semibold">Letzte Einkäufe</span>
      <span class="text-xs text-mute">Richtwert Kalkulation: {{ zahl(richtwert) }} €/kg</span>
    </div>
    <p v-if="liste === null" class="py-3 text-center text-sm text-mute">Lädt …</p>
    <p v-else-if="!liste.length" class="text-xs text-mute">Noch keine Einkäufe mit Preis. Sie kommen aus dem Wareneingang (Gewicht und Preis an der Charge) und aus Zuschlägen auf Materialanfragen.</p>
    <table v-else class="w-full text-sm">
      <thead>
        <tr class="text-left text-xs text-mute">
          <th class="py-1 pr-2 font-medium">Datum</th><th class="py-1 pr-2 font-medium">Abmessung</th><th class="py-1 pr-2 text-right font-medium">Menge</th>
          <th class="py-1 pr-2 text-right font-medium">€/kg</th><th class="py-1 font-medium">Lieferant</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(e, i) in liste" :key="i" class="border-t border-line align-top">
          <td class="py-1.5 pr-2 tnum">{{ datumText(e.datum) }}</td>
          <td class="py-1.5 pr-2">{{ e.text || '–' }}<div class="text-[11px] text-mute">{{ e.quelle }} {{ e.beleg }}</div></td>
          <td class="py-1.5 pr-2 text-right tnum">{{ zahl(e.mengeKg, 1) }} kg</td>
          <td class="py-1.5 pr-2 text-right font-medium tnum">{{ zahl(e.preisKg) }}</td>
          <td class="py-1.5">{{ e.lieferant || '–' }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
