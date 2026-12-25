<script setup>
// Fertigung als Liste: ein Fertigungsbauteil je Zeile mit dem aktuellen Arbeitsgang, Maschine, Plan- und Liefertermin.
import { Flame, AlertTriangle, Truck } from '@lucide/vue';
import ListenTabelle from './ListenTabelle.vue';
import PartImage from './PartImage.vue';
import WiederholZeichen from './WiederholZeichen.vue';
import ParallelHinweis from './ParallelHinweis.vue';
import MaterialChip from './MaterialChip.vue';
import StatusBadge from './StatusBadge.vue';
import { MATERIAL, produziert, tageBis, zeitenFehlen, zielTermin } from '../lib/fertigung.js';
import { kwText } from '../lib/kw.js';

// parallelZu(fb): andere offene Stellen desselben Bauteils (lib/parallel.js)
defineProps({ liste: { type: Array, required: true }, parallelZu: { type: Function, default: () => [] }, filterAus: { type: Boolean, default: false } });
const aktuell = (fb) => fb.arbeitsgaenge.find((a) => a.gebucht < fb.menge) ?? null;
const tag = (d) => (d ? `${new Date(d).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit' })} · ${kwText(d)}` : '–');
const terminFarbe = (fb) => {
  const t = tageBis(zielTermin(fb));
  if (fb.status === 'Fertig' || t === null) return 'text-mute';
  return t < 0 ? 'font-semibold text-accent' : t <= 3 ? 'text-warn' : '';
};
const material = (fb) => (fb.status === 'Fertig' || !fb.roh ? '' : MATERIAL[fb.roh.status]?.kurz ?? '');
const arbeitsgang = (fb) => aktuell(fb)?.name || (!aktuell(fb) ? (fb.arbeitsgaenge.length ? 'alle erledigt' : 'keine Arbeitsgänge') : 'ohne Namen');
const ort = (fb) => { const a = aktuell(fb); return !a ? '' : a.typ === 'fremd' ? a.lieferant || 'Lieferant offen' : a.maschine || 'Maschine offen'; };
const SPALTEN = [
  { key: 'bauteil', label: 'Bauteil', minBreite: '230px', wert: (fb) => fb.teil.name, filter: (fb) => [fb.teil.name, fb.teil.teilenummer] },
  { key: 'auftrag', label: 'Auftrag', einzeilig: true, wert: (fb) => fb.auftragId },
  { key: 'kunde', label: 'Kunde', wert: (fb) => fb.kundeName },
  { key: 'fortschritt', label: 'Fortschritt', rechts: true, filterbar: false, sortText: ['Wenig zuerst', 'Viel zuerst'], wert: (fb) => (fb.menge ? produziert(fb) / fb.menge : 0) },
  { key: 'arbeitsgang', label: 'Aktueller Arbeitsgang', wert: arbeitsgang },
  { key: 'maschine', label: 'Maschine / Lieferant', wert: ort },
  { key: 'geplant', label: 'Geplant', typ: 'datum', wert: (fb) => aktuell(fb)?.geplantAm || '' },
  { key: 'material', label: 'Material', wert: material },
  { key: 'fertigBis', label: 'Fertig bis', typ: 'datum', titel: 'Fertig bis (Liefertermin beim Kunden minus Versandvorlauf) und darunter der Liefertermin', wert: zielTermin },
  { key: 'status', label: 'Status' },
];
</script>

<template>
  <ListenTabelle :spalten="SPALTEN" :zeilen="liste" modul="fertigung" :link="(fb) => `/fertigung/${fb.id}`" :filter-aus="filterAus" min-breite="1080px" leer-text="Keine Fertigungsbauteile für diesen Filter.">
    <template #bauteil="{ x: fb }">
      <div class="flex items-center gap-3">
        <PartImage iso :teil="fb.teil" :groesse="36" />
        <div class="min-w-0">
          <div class="min-w-0 font-medium [overflow-wrap:anywhere]"><Flame v-if="fb.prioritaet !== 'Normal'" :size="12" class="mr-1.5 inline align-[-1px] text-accent" :title="fb.prioritaet" />{{ fb.teil.name }}<WiederholZeichen class="ml-1.5" :bauteil="fb.teil.bauteilId" :fertigung="fb.id" :auftrag="fb.auftragId ?? ''" :groesse="13" /></div>
          <div class="text-xs text-mute [overflow-wrap:anywhere]">{{ fb.teil.teilenummer || 'ohne Teilenummer' }}</div><ParallelHinweis v-if="fb.status !== 'Fertig'" klein fertigung :stellen="parallelZu(fb)" class="mt-0.5" /><div v-if="fb.kundenSerialnr" class="text-[11px] font-medium text-accent [overflow-wrap:anywhere]" title="Nummer des Kunden für alle Teile dieser Position">Kunden-Serialnr. {{ fb.kundenSerialnr }}</div>
        </div>
      </div>
    </template>
    <template #auftrag="{ x: fb }"><span class="tnum">{{ fb.auftragId || '–' }}</span></template>
    <template #kunde="{ x: fb }"><span class="[overflow-wrap:anywhere]">{{ fb.kundeName || '–' }}</span></template>
    <template #fortschritt="{ x: fb }">{{ produziert(fb) }} / {{ fb.menge }}</template>
    <template #arbeitsgang="{ x: fb }">
      <div v-if="aktuell(fb)" class="flex items-center gap-1"><Truck v-if="aktuell(fb).typ === 'fremd'" :size="12" class="shrink-0 text-mute" />{{ arbeitsgang(fb) }}</div>
      <span v-else class="text-xs" :class="fb.arbeitsgaenge.length ? 'text-mute' : 'text-accent'">{{ arbeitsgang(fb) }}</span>
      <div v-if="zeitenFehlen(fb).length" class="mt-0.5 flex items-center gap-1 text-[11px] text-warn"><AlertTriangle :size="11" /> Zeiten fehlen</div>
    </template>
    <template #maschine="{ x: fb }"><span :class="aktuell(fb)?.typ === 'intern' && !aktuell(fb).maschine ? 'text-warn' : aktuell(fb) ? '' : 'text-mute'">{{ ort(fb) || '–' }}</span></template>
    <template #geplant="{ x: fb }"><span class="tnum">{{ tag(aktuell(fb)?.geplantAm) }}</span></template>
    <template #material="{ x: fb }"><MaterialChip :fb="fb" /></template>
    <template #fertigBis="{ x: fb }"><div class="tnum" :class="terminFarbe(fb)">{{ tag(zielTermin(fb)) }}<div v-if="fb.termin" class="text-[11px] text-mute">LT {{ tag(fb.termin) }}</div></div></template>
    <template #status="{ x: fb }"><StatusBadge :status="fb.status" /></template>
  </ListenTabelle>
</template>
