<script setup>
// Alles, was außer Kopf, Positionen und Summen in einer empfangenen E-Rechnung steht: Empfänger, Umsatzsteuer je Satz, Zu- und
// Abschläge, Zahlung, Bezüge, Texte und Anlagen. „Alle Angaben“ zeigt jedes einzelne Feld der Datei, nichts wird weggelassen.
import { computed, ref, watch } from 'vue';
import { FileCode2, ChevronDown, Paperclip, RotateCcw } from '@lucide/vue';
import { call } from '../data/api.js';
import { eur, zahl } from '../lib/format.js';
import { useUi } from '../stores/ui.js';

const props = defineProps({ rechnung: { type: Object, required: true } });
const emit = defineEmits(['neuEinlesen']);
const ui = useUi();
const a = computed(() => props.rechnung.angaben ?? {});
const e = computed(() => a.value.empfaenger ?? {});
const tag = (iso) => (iso ? iso.split('-').reverse().join('.') : '');

const zeilen = computed(() => {
  const x = a.value, z = x.zahlung ?? {}, b = x.bezuege ?? {}, s = x.summen ?? {};
  return [
    ['Art', [x.typText, x.typ && `(${x.typ})`].filter(Boolean).join(' ')],
    ['Gerichtet an', [e.value.name, e.value.strasse, e.value.zusatz, [e.value.plz, e.value.ort].filter(Boolean).join(' ')].filter(Boolean).join(', ')],
    ['USt-IdNr. des Empfängers', e.value.ust_id],
    ['Unsere Kundennummer', e.value.nummer],
    ['Steuernummer des Lieferanten', x.steuernummer],
    ['Zahlungsbedingung', z.bedingung],
    ['Skonto', (z.skonto ?? []).map((k) => `${zahl(k.prozent)} % bei Zahlung in ${k.tage} Tagen`).join('\n')],
    ['Zahlungsweg', (z.wege ?? []).map((w) => [w.text, w.kontoinhaber, w.iban, w.bic && `BIC ${w.bic}`, w.unserKonto && `von unserem Konto ${w.unserKonto}`].filter(Boolean).join(' · ')).filter(Boolean).join('\n')],
    ['Verwendungszweck', z.verwendungszweck],
    ['Mandat / Gläubiger-ID', [z.mandat, z.glaeubigerId].filter(Boolean).join(' / ')],
    ['Zahlungsempfänger', z.empfaenger],
    ['Schon bezahlt', s.bezahlt ? eur(s.bezahlt) : ''],
    ['Zu zahlen', s.zahlbar != null ? eur(s.zahlbar) : ''],
    ['Lieferscheine', (b.lieferscheine ?? []).join(', ')],
    ['Lieferort', b.lieferort],
    ['Auftragsnummer des Lieferanten', b.auftrag],
    ['Vertrag', b.vertrag],
    ['Projekt', b.projekt],
    ['Unsere Referenz', b.kaeuferreferenz],
    ['Bezug auf Rechnung', (b.vorrechnungen ?? []).map((v) => [v.nummer, v.datum && `vom ${tag(v.datum)}`].filter(Boolean).join(' ')).join(', ')],
    ['Texte', (x.hinweise ?? []).join('\n\n')],
    ['Rechtliche Angaben', x.rechtliches],
  ].filter(([, w]) => w);
});

// ---- jede einzelne Angabe der Datei und die Anlagen darin
const alles = ref(null);
const offen = ref(false);
watch(() => props.rechnung.id, async (id) => {
  alles.value = null;
  try { alles.value = await call('cnc_one.api.eingangsrechnung.alles', { id }); } catch (err) { ui.toast(err.message, 'warn'); }
}, { immediate: true });
const gruppen = computed(() => {
  const out = [];
  for (const x of alles.value?.angaben ?? []) {
    let g = out.find((y) => y.name === x.gruppe);
    if (!g) out.push(g = { name: x.gruppe, felder: [] });
    g.felder.push(x);
  }
  return out;
});
const anlageUrl = (nr) => `/api/method/cnc_one.api.eingangsrechnung.anlage?id=${encodeURIComponent(props.rechnung.id)}&nr=${nr}`;
const frage = ref(false);
function neuEinlesen() {
  if (!frage.value) { frage.value = true; return; }
  frage.value = false;
  emit('neuEinlesen');
}
</script>

<template>
  <section class="card p-5">
    <div class="mb-3 flex flex-wrap items-center gap-2">
      <h3 class="flex items-center gap-2 text-sm font-semibold"><FileCode2 :size="15" class="text-accent" /> Weitere Angaben der E-Rechnung</h3>
      <button v-if="rechnung.status === 'Neu'" type="button" class="btn ml-auto !py-1 !text-xs" :class="frage ? '!border-accent !text-accent' : '!text-mute'" title="Liest die Originaldatei noch einmal ein" @click="neuEinlesen" @blur="frage = false"><RotateCcw :size="13" /> {{ frage ? 'Eigene Änderungen überschreiben?' : 'Neu einlesen' }}</button>
    </div>

    <p v-if="!rechnung.angaben" class="text-xs text-mute">Diese Rechnung wurde eingelesen, bevor CNC One alle Angaben gespeichert hat.{{ rechnung.status === 'Neu' ? ' Mit „Neu einlesen“ kommen sie dazu.' : '' }}</p>
    <table v-if="a.steuern?.length" class="mb-3 w-full text-sm">
      <thead><tr class="border-b border-line text-left text-[11px] text-mute"><th class="py-1 font-medium">Umsatzsteuer</th><th class="py-1 text-right font-medium">Satz</th><th class="py-1 text-right font-medium">auf</th><th class="py-1 text-right font-medium">Betrag</th></tr></thead>
      <tbody><tr v-for="(s, i) in a.steuern" :key="i" class="border-b border-line/60 align-top"><td class="py-1 pr-2">{{ s.text }}<span v-if="s.grund" class="block text-xs text-mute">{{ s.grund }}</span></td><td class="py-1 text-right tnum">{{ zahl(s.satz) }} %</td><td class="py-1 text-right tnum">{{ eur(s.basis) }}</td><td class="py-1 text-right tnum">{{ eur(s.betrag) }}</td></tr></tbody>
    </table>
    <table v-if="a.zuAbschlaege?.length" class="mb-3 w-full text-sm">
      <thead><tr class="border-b border-line text-left text-[11px] text-mute"><th class="py-1 font-medium">Zu- und Abschläge auf die ganze Rechnung</th><th class="py-1 text-right font-medium">Betrag</th></tr></thead>
      <tbody><tr v-for="(z, i) in a.zuAbschlaege" :key="i" class="border-b border-line/60"><td class="py-1">{{ z.art }}{{ z.grund ? `: ${z.grund}` : '' }}{{ z.satz ? ` (${zahl(z.satz)} %)` : '' }}</td><td class="py-1 text-right tnum">{{ eur(z.betrag) }}</td></tr></tbody>
    </table>
    <dl v-if="zeilen.length" class="grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-[190px_1fr]">
      <template v-for="[n, w] in zeilen" :key="n"><dt class="text-xs text-mute sm:pt-0.5">{{ n }}</dt><dd class="whitespace-pre-line [overflow-wrap:anywhere]">{{ w }}</dd></template>
    </dl>

    <div v-if="alles?.anlagen.length" class="mt-4">
      <div class="label mb-1">Anlagen in der E-Rechnung</div>
      <ul class="space-y-1 text-sm">
        <li v-for="x in alles.anlagen" :key="x.nr" class="flex items-center gap-2"><Paperclip :size="13" class="shrink-0 text-mute" />
          <a v-if="x.ladbar" :href="anlageUrl(x.nr)" class="text-accent hover:underline [overflow-wrap:anywhere]">{{ x.name }}</a><span v-else class="[overflow-wrap:anywhere]">{{ x.name }} <span class="text-xs text-warn">(diese Dateiart ist gesperrt)</span></span>
          <span v-if="x.text && x.text !== x.name" class="text-xs text-mute">{{ x.text }}</span></li>
      </ul>
    </div>

    <template v-if="gruppen.length">
      <button type="button" class="mt-4 flex items-center gap-1 text-xs text-accent hover:underline" :aria-expanded="offen" @click="offen = !offen"><ChevronDown :size="14" class="transition" :class="offen ? 'rotate-180' : ''" /> {{ offen ? 'Weniger zeigen' : `Alle ${alles.angaben.length} Angaben der Datei zeigen` }}</button>
      <div v-if="offen" class="mt-3 space-y-4">
        <div v-for="g in gruppen" :key="g.name">
          <div class="mb-1 text-xs font-semibold">{{ g.name }}</div>
          <dl class="grid gap-x-4 gap-y-0.5 text-xs sm:grid-cols-[190px_1fr]">
            <template v-for="(f, i) in g.felder" :key="i"><dt class="text-mute" :title="f.feld">{{ f.name }}</dt><dd class="whitespace-pre-line [overflow-wrap:anywhere]">{{ f.wert }}</dd></template>
          </dl>
        </div>
      </div>
    </template>
  </section>
</template>
