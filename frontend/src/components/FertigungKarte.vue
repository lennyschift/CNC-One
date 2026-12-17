<script setup>
import { computed } from 'vue';
import { Truck, Cog, CalendarClock, Flame, AlertTriangle, ListChecks, ClipboardCheck, FileCode } from '@lucide/vue';
import PartImage from './PartImage.vue';
import WiederholZeichen from './WiederholZeichen.vue';
import MaterialChip from './MaterialChip.vue';
import ProjektMarke from './ProjektMarke.vue';
import ParallelHinweis from './ParallelHinweis.vue';
import { useBelege } from '../stores/belege.js';
import { bereichText } from '../lib/serien.js';
import { kwText, datumMitKw } from '../lib/kw.js';
import { produziert, fortschritt, ueberproduktion, tageBis, zeitenFehlen, checkOffen, checkStand, zielTermin } from '../lib/fertigung.js';

// parallel: andere offene Stellen desselben Bauteils (lib/parallel.js, von der Übersicht berechnet)
const props = defineProps({ fb: { type: Object, required: true }, parallel: { type: Array, default: () => [] } });
defineEmits(['drag']);

const projekt = computed(() => useBelege().auftrag(props.fb.auftragId)?.projekt ?? '');
const fertig = computed(() => produziert(props.fb));
const anteil = computed(() => fortschritt(props.fb));
const ueber = computed(() => ueberproduktion(props.fb));
const tage = computed(() => tageBis(zielTermin(props.fb)));
const terminText = computed(() => {
  if (tage.value === null) return 'kein Termin';
  if (props.fb.status === 'Fertig') return new Date(zielTermin(props.fb)).toLocaleDateString('de-DE');
  if (tage.value < 0) return `${-tage.value} Tg überfällig`;
  if (tage.value === 0) return `heute · ${kwText(zielTermin(props.fb))}`;
  return `in ${tage.value} Tg · ${kwText(zielTermin(props.fb))}`;
});
const terminFarbe = computed(() => {
  if (props.fb.status === 'Fertig' || tage.value === null) return 'text-mute';
  if (tage.value < 0) return 'text-accent';
  if (tage.value <= 3) return 'text-warn';
  return 'text-mute';
});
const weg = computed(() => props.fb.arbeitsgaenge.some((a) => a.typ === 'fremd' && (a.sendungen ?? []).some((s) => s.datumWeg && !s.datumZurueck)));
</script>

<template>
  <RouterLink :to="`/fertigung/${fb.id}`" class="card block cursor-grab p-3.5 transition hover:-translate-y-px hover:border-accent/40 active:cursor-grabbing" draggable="true" @dragstart="$emit('drag', fb.id)">
    <div class="flex items-start gap-3">
      <PartImage iso :teil="fb.teil" :groesse="52" />
      <div class="min-w-0 flex-1">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0 text-sm font-medium [overflow-wrap:anywhere]">{{ fb.teil.name }}<WiederholZeichen class="ml-1.5" :bauteil="fb.teil.bauteilId" :fertigung="fb.id" :auftrag="fb.auftragId ?? ''" :groesse="14" /></div>
          <span v-if="fb.prioritaet !== 'Normal'" class="inline-flex shrink-0 items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-semibold" :class="fb.prioritaet === 'Eilig' ? 'bg-accent-soft text-accent' : 'bg-surface2 text-warn'"><Flame :size="10" />{{ fb.prioritaet }}</span>
        </div>
        <div class="text-xs text-mute [overflow-wrap:anywhere]">{{ fb.teil.teilenummer || 'ohne Teilenummer' }}</div>
        <div class="mt-0.5 text-[11px] text-mute tnum [overflow-wrap:anywhere]">{{ fb.auftragId }} · {{ fb.kundeName }}</div>
        <ProjektMarke v-if="projekt" :projekt="projekt" class="mt-1" />
        <div v-if="fb.kundenSerialnr" class="mt-0.5 [overflow-wrap:anywhere] text-[11px] font-medium text-accent tnum" title="Nummer des Kunden für alle Teile dieser Position (z. B. aus dem Werkzeugbau); steht auf der Auftragsbestätigung. Nicht zu verwechseln mit unseren Seriennummern je Stück.">Kunden-Serialnr. {{ fb.kundenSerialnr }}</div>
        <div v-if="fb.serienVon" class="mt-0.5 [overflow-wrap:anywhere] text-[11px] text-mute tnum"># {{ bereichText(fb.serienVon, fb.serienBis, fb.serienStellen) }}</div>
      </div>
    </div>

    <div class="mt-3">
      <div class="mb-1 flex justify-between text-xs"><span class="text-mute">Fortschritt</span><span class="font-medium tnum">{{ fertig }} / {{ fb.menge }} Stk<span v-if="ueber" class="ml-1.5 rounded-md bg-surface2 px-1.5 py-0.5 text-[10px] text-ok">+{{ ueber }} fürs Lager</span></span></div>
      <div class="h-1.5 overflow-hidden rounded-full bg-line"><div class="h-full rounded-full transition-all duration-500" :class="anteil >= 1 ? 'bg-ok' : 'bg-accent'" :style="{ width: Math.max(anteil * 100, fertig ? 4 : 0) + '%' }" /></div>
    </div>

    <div class="mt-3 flex items-center justify-between gap-2">
      <div class="flex min-w-0 flex-wrap gap-1">
        <span v-if="!fb.arbeitsgaenge.length" class="inline-flex items-center gap-1 rounded-md bg-accent-soft px-1.5 py-0.5 text-[10px] text-accent">Keine Arbeitsgänge</span>
        <span v-for="a in fb.arbeitsgaenge" :key="a.id" class="inline-flex items-center gap-1 rounded-md bg-surface2 [overflow-wrap:anywhere] px-1.5 py-0.5 text-[10px] text-mute" :class="a.status === 'Läuft' ? '!text-ink ring-1 ring-accent/50' : ''">
          <Truck v-if="a.typ === 'fremd'" :size="10" /><Cog v-else :size="10" />{{ a.typ === 'fremd' ? (a.lieferant || 'Fremd') : (a.maschine || 'Maschine?') }}
        </span>
      </div>
      <span class="inline-flex shrink-0 items-center gap-1 text-[11px]" :class="terminFarbe" :title="`Fertig bis ${fb.fertigBis ? datumMitKw(fb.fertigBis) : '–'} · Liefertermin beim Kunden ${fb.termin ? datumMitKw(fb.termin) : '–'}`"><CalendarClock :size="12" />{{ terminText }}</span>
    </div>
    <div v-if="weg" class="mt-2 inline-flex items-center gap-1 rounded-md bg-surface2 px-2 py-0.5 text-[11px] text-warn"><Truck :size="11" /> Beim Lieferanten</div>
    <ParallelHinweis v-if="fb.status !== 'Fertig'" klein fertigung :stellen="parallel" class="mr-1 mt-2" />
    <MaterialChip :fb="fb" class="mr-1 mt-2" />
    <div v-if="fb.status === 'Offen' && checkStand(fb).alle" class="mr-1 mt-2 inline-flex items-center gap-1 rounded-md bg-surface2 px-2 py-0.5 text-[11px] tnum" :class="checkOffen(fb).length ? 'text-warn' : 'text-ok'" :title="checkOffen(fb).length ? `Vor dem Start noch offen: ${checkOffen(fb).map((p) => p.text).join(', ')}` : 'Checkliste erledigt, bereit zum Start'"><ListChecks :size="11" /> {{ checkStand(fb).erledigt }}/{{ checkStand(fb).alle }}</div>
    <div v-if="fb.programme" class="mr-1 mt-2 inline-flex items-center gap-1 rounded-md bg-surface2 px-2 py-0.5 text-[11px] tnum" :class="fb.programme.pruefen ? 'text-warn' : 'text-mute'" :title="fb.programme.pruefen ? `${fb.programme.pruefen} CNC-Programm(e) stammen aus einer anderen Revision und sind noch zu prüfen` : 'CNC-Programme an den Arbeitsgängen'"><FileCode :size="11" /> {{ fb.programme.anzahl }} {{ fb.programme.anzahl === 1 ? 'Programm' : 'Programme' }}<template v-if="fb.programme.pruefen"> · prüfen</template></div>
    <div v-if="fb.pruefbericht" class="ml-1 mt-2 inline-flex items-center gap-1 rounded-md bg-warn/15 px-2 py-0.5 text-[11px] font-medium text-warn" title="Prüfbericht erforderlich"><ClipboardCheck :size="11" /> Prüfbericht</div>
    <div v-if="zeitenFehlen(fb).length" class="ml-1 mt-2 inline-flex items-center gap-1 rounded-md bg-surface2 px-2 py-0.5 text-[11px] text-warn"><AlertTriangle :size="11" /> Zeiten fehlen</div>
  </RouterLink>
</template>
