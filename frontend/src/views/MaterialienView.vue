<script setup>
// Stammdaten Rohmaterial: der Rohmaterial-Baum. Werkstoffe (je ISO-Gruppe, mit Zuständen und Formen), Zustände, Ausführungen
// je Form, Abmessungsreihen je Form und Materialanforderungen. Alles, was hier steht, ist in der Workbench auswählbar;
// neue Einträge lassen sich auch direkt bei der Auswahl anlegen.
import { ref, computed, watch, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Layers, FlaskConical, Wrench, Ruler, ShieldCheck, ScrollText } from '@lucide/vue';
import StammNav from '../components/StammNav.vue';
import StammListe from '../components/StammListe.vue';
import WerkstoffbaumPflege from '../components/WerkstoffbaumPflege.vue';
import WerkstoffEinkaeufe from '../components/WerkstoffEinkaeufe.vue';
import FormSymbol from '../components/FormSymbol.vue';
import RohmaterialPillen from '../components/RohmaterialPillen.vue';
import { ISO_GRUPPEN, isoAusName } from '../lib/iso.js';
import { FORM_IDS } from '../lib/werkstoffbaum.js';
import { zahl } from '../lib/format.js';
import { datumText } from '../lib/kw.js';
import { useWerkstoff } from '../stores/werkstoff.js';
import { useStammdaten } from '../stores/stammdaten.js';
import { stammdatenRoh } from '../data/repo.js';
import { ZEUGNISSE, zeugnisKurz } from '../lib/werkstoffbaum.js';

const ws = useWerkstoff();
const darf = computed(() => useStammdaten().darf('material'));
const route = useRoute();
const router = useRouter();
const REITER = [
  { id: 'werkstoffe', label: 'Werkstoffe', icon: Layers },
  { id: 'zustand', label: 'Zustände', icon: FlaskConical },
  { id: 'ausfuehrung', label: 'Ausführungen', icon: Wrench },
  { id: 'abmessung', label: 'Abmessungen', icon: Ruler },
  { id: 'anforderung', label: 'Anforderungen', icon: ShieldCheck },
  { id: 'spezifikation', label: 'Spezifikationen', icon: ScrollText },
];
const reiter = ref(REITER.some((r) => r.id === route.query.reiter) ? route.query.reiter : 'werkstoffe');
watch(reiter, (r) => router.replace({ query: r === 'werkstoffe' ? {} : { reiter: r } }));

const felder = computed(() => [
  {
    key: 'isoGruppe', label: 'ISO-Gruppe (Zerspanung)', typ: 'auswahl',
    optionen: [{ wert: '', label: 'Automatisch aus dem Namen' }, ...Object.values(ISO_GRUPPEN).map((g) => ({ wert: g.code, label: `${g.code} · ${g.name}` }))],
    leer: (x) => (isoAusName(x.name) ? `${isoAusName(x.name)} (automatisch)` : '–'),
  },
  { key: 'kurz', label: 'Kurzname', typ: 'text', hinweis: 'z. B. AlZn5,5MgCu' },
  { key: 'preisKg', label: 'Richtwert je kg (Kalkulation)', typ: 'euro', suffix: '€/kg' },
  { key: 'dichte', label: 'Dichte', typ: 'zahl', suffix: 'g/cm³', decimals: 2 },
  { key: 'zustaende', label: 'Zustände', typ: 'mehrfach', optionen: ws.baum.zustaende.map((z) => ({ wert: z.code, label: z.code })), hinweis: 'Erst unter „Zustände“ anlegen.' },
  { key: 'formen', label: 'Formen (keine gewählt = alle)', typ: 'mehrfach', optionen: FORM_IDS.map((f) => ({ wert: f, label: f })) },
  { key: 'schreibweisen', label: 'Schreibweisen auf Zeichnungen (eine je Zeile, z. B. 3.4365, AlZnMgCu1,5)', typ: 'text-lang' },
]);

// Werkstoffspezifikationen: Norm des Kunden (oder allgemein) zu einem Grundwerkstoff. Gewicht und Preis rechnen mit dem
// Werkstoff, die Spezifikation geht mit in Anfrage, Charge und Fertigung.
const spezFelder = computed(() => [
  { key: 'material', label: 'Grundwerkstoff', typ: 'auswahl', optionen: [{ wert: '', label: 'Werkstoff wählen …' }, ...(stammdatenRoh().materialien ?? []).map((m) => ({ wert: m.name, label: m.name }))] },
  { key: 'kundeId', label: 'Kunde', typ: 'auswahl', optionen: [{ wert: '', label: 'alle Kunden' }, ...(stammdatenRoh().kunden ?? []).map((k) => ({ wert: k.id, label: k.name }))], leer: () => 'alle Kunden' },
  { key: 'zustand', label: 'Zustand (Vorgabe)', typ: 'auswahl', optionen: [{ wert: '', label: '–' }, ...ws.baum.zustaende.map((z) => ({ wert: z.code, label: z.code }))] },
  { key: 'ausfuehrung', label: 'Ausführung (Vorgabe)', typ: 'text', hinweis: 'z. B. stranggepresst' },
  { key: 'zeugnis', label: 'Werkszeugnis mindestens', typ: 'auswahl', optionen: ZEUGNISSE.map((z) => ({ wert: z, label: zeugnisKurz(z) })) },
  { key: 'pruefungen', label: 'Prüfungen und Nachweise', typ: 'mehrfach', optionen: ws.baum.anforderungen.map((a) => ({ wert: a.name, label: a.name })) },
  { key: 'schreibweisen', label: 'Schreibweisen auf Zeichnungen (eine je Zeile, z. B. AFR-MS-AL-09-7075T6EXTRUDEDBARS)', typ: 'text-lang' },
  { key: 'bemerkung', label: 'Bemerkung', typ: 'text-lang' },
]);

// Filter über der Liste: ISO-Gruppen und Formen als Pillen (mehrere wählbar, leere Reihe = alle)
const isoWahl = ref([]);
const formWahl = ref([]);
const isoVon = (x) => x.isoGruppe || isoAusName(x.name);
const vorfilter = (x) => (!isoWahl.value.length || isoWahl.value.includes(isoVon(x)))
  && (!formWahl.value.length || (x.formen?.length ? x.formen : FORM_IDS).some((f) => formWahl.value.includes(f)));

// letzter Einkauf je Werkstoff (€/kg mit Menge)
const letzte = ref({});
onMounted(async () => { letzte.value = (await ws.letzteEinkaeufe()) ?? {}; });
</script>

<template>
  <div class="mx-auto max-w-[1100px]">
    <StammNav />
    <div class="mb-4 flex flex-wrap gap-1 rounded-xl border border-line bg-surface p-1">
      <button v-for="r in REITER" :key="r.id" type="button" class="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition" :class="reiter === r.id ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="reiter = r.id">
        <component :is="r.icon" :size="15" /> {{ r.label }}
      </button>
    </div>
    <StammListe v-if="reiter === 'werkstoffe'" :nav="false" art="material" einzahl="Werkstoff" :icon="Layers" beschreibung="Werkstoffe mit Zuständen und Formen. Gesucht wird auch in Kurzname und Schreibweisen (z. B. 3.4365, Ergal, Alu)." :felder="felder" :spalten="['zustaende', 'formen', 'einkauf']" :kopfnamen="{ name: 'Werkstoff', formen: 'Formen', einkauf: 'Letzter Einkauf' }" :vorfilter="vorfilter">
      <template #filter>
        <RohmaterialPillen class="mb-3" :iso="isoWahl" :formen="formWahl" />
      </template>

      <template #name="{ x }">
        <span v-if="isoVon(x)" class="grid h-6 w-6 shrink-0 place-items-center rounded-md text-xs font-bold" :style="{ background: ISO_GRUPPEN[isoVon(x)]?.farbe, color: ISO_GRUPPEN[isoVon(x)]?.schrift }">{{ isoVon(x) }}</span>
        <span v-else class="h-6 w-6 shrink-0" />
        <span class="min-w-0">{{ x.name }}<span v-if="x.kurz" class="block text-xs font-normal text-mute">{{ x.kurz }}</span></span>
      </template>
      <template #zelle="{ x, s }">
        <template v-if="s === 'einkauf'">
          <template v-if="letzte[x.name]"><span class="font-medium text-ink">{{ zahl(letzte[x.name].preisKg) }} €/kg</span><span class="block text-xs">{{ zahl(letzte[x.name].mengeKg, 0) }} kg · {{ datumText(letzte[x.name].datum) }}</span></template>
          <span v-else class="text-xs">noch kein Einkauf</span>
        </template>
        <template v-else-if="s === 'formen'">
          <span class="flex flex-wrap gap-1"><FormSymbol v-for="f in (x.formen?.length ? x.formen : FORM_IDS)" :key="f" :form="f" :groesse="18" :title="f" /></span>
        </template>
        <template v-else>{{ x.zustaende?.length ? x.zustaende.join(', ') : '–' }}</template>
      </template>
      <template #mehr="{ x }">
        <WerkstoffEinkaeufe v-if="x?.id" :werkstoff="x.name" :richtwert="x.preisKg" />
      </template>
    </StammListe>
    <StammListe v-else-if="reiter === 'spezifikation'" :nav="false" art="spezifikation" einzahl="Spezifikation" :icon="ScrollText" beschreibung="Normen und Werkstoffspezifikationen (z. B. Kundennorm AFR-MS-AL-09 oder AMS 4045) zu einem Grundwerkstoff. Gewicht und Preis rechnen mit dem Werkstoff; die Spezifikation steht in der Anfrage, an der Charge und in der Fertigung. Die Erkennung findet sie über Kennung und Schreibweisen." :felder="spezFelder" :spalten="['material', 'kundeId', 'zustand']" :kopfnamen="{ name: 'Kennung' }" />
    <WerkstoffbaumPflege v-else :key="reiter" :art="reiter" :darf="darf" />
  </div>
</template>
