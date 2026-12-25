<script setup>
import FilterLeiste from '../components/FilterLeiste.vue';
import ListenTabelle from '../components/ListenTabelle.vue';
import { ref, computed, onMounted, watch } from 'vue';
import { Plus, Search, Workflow, Hash, FileText, Box, History, Download } from '@lucide/vue';
import Toggle from '../components/Toggle.vue';
import NumField from '../components/NumField.vue';
import SerienFeld from '../components/SerienFeld.vue';
import { formatNr } from '../lib/serien.js';
import StammNav from '../components/StammNav.vue';
import StammDialog from '../components/StammDialog.vue';
import PartImage from '../components/PartImage.vue';
import CustomerCombobox from '../components/CustomerCombobox.vue';
import ArbeitsplanEditor from '../components/ArbeitsplanEditor.vue';
import BauteilHistorie from '../components/BauteilHistorie.vue';
import AehnlicheBauteile from '../components/AehnlicheBauteile.vue';
import TeilefamilieKarte from '../components/TeilefamilieKarte.vue';
import SchwaerzenDialog from '../components/SchwaerzenDialog.vue';
import { useSchwaerzen } from '../stores/schwaerzen.js';
import { ShieldCheck, ShieldAlert, Ruler, GitCompare } from '@lucide/vue';
import RevisionVergleichDialog from '../components/RevisionVergleichDialog.vue';
import VergleichWahlDialog from '../components/VergleichWahlDialog.vue';
import AlterStandDialog from '../components/AlterStandDialog.vue';
import { call } from '../data/api.js';
import DruckMenu from '../components/DruckMenu.vue';
import { useUi } from '../stores/ui.js';
import { useWiederholung } from '../stores/wiederholung.js';
import { RouterLink } from 'vue-router';
import { repo } from '../data/repo.js';
import { useStammdaten } from '../stores/stammdaten.js';

const store = useStammdaten();
const kunden = ref([]);
const materialien = ref([]);
onMounted(async () => {
  store.laden('bauteil');
  [kunden.value, materialien.value] = await Promise.all([repo.kunden.liste(), repo.materialien.liste()]);
});

const kundenName = (id) => kunden.value.find((k) => k.id === id)?.name ?? id;
const SPALTEN = [
  { key: 'name', label: 'Bezeichnung', minBreite: '200px' },
  { key: 'teilenummer', label: 'Teilenummer', einzeilig: true },
  { key: 'zeichnungsnr', label: 'Zeichnung' },
  { key: 'material', label: 'Werkstoff' },
  { key: 'kunde', label: 'Kunde', wert: (x) => kundenName(x.kundeId) },
  { key: 'serie', label: 'Seriennr.', wert: (x) => (x.seriennummern ? 1 : 0), filter: (x) => (x.seriennummern ? 'mit Seriennummern' : 'ohne') },
  { key: 'plan', label: 'Arbeitsplan', wert: (x) => x.arbeitsgaenge.length, filter: (x) => x.arbeitsgaenge.map((a) => a.name), sortText: ['Wenige zuerst', 'Viele zuerst'] },
  { key: 'erstellt', label: 'Angelegt am', typ: 'datum' },
];
const suche = ref('');
const kundeFilter = ref('');
const liste = computed(() => store.listen.bauteil ?? []);
// Filter (anpassbar, siehe FilterLeiste): erst die Schnellfilter oben, dann die gespeicherten/angehefteten Filter
const zeilen = ref([]);
const tag = (d) => (d ? new Date(d.replace(' ', 'T')).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }) : '–');
const dateiVon = (url) => decodeURIComponent((url || '').split('/').pop() || '');
const beschriftungen = {'erstellt': 'Angelegt am', 'kundeName': 'Kunde', 'name': 'Bezeichnung', 'teilenummer': 'Teilenummer', 'material': 'Werkstoff', 'status': 'Status', 'seriennummern': 'Mit Seriennummern', 'revision': 'Revision'};
const vorgefiltert = computed(() => {
  const q = suche.value.trim().toLowerCase();
  return liste.value.filter((b) => (!kundeFilter.value || b.kundeId === kundeFilter.value)
    && (!q || `${b.name} ${b.teilenummer} ${b.zeichnungsnr} ${b.material} ${kundenName(b.kundeId)}`.toLowerCase().includes(q)));
});
const kundenMitBauteil = computed(() => kunden.value.filter((k) => liste.value.some((b) => b.kundeId === k.id)));

const leer = () => ({ id: '', kundeId: kundeFilter.value, teilenummer: '', name: '', zeichnungsnr: '', revision: '', material: '', status: 'Aktiv', notizIntern: '', seriennummern: false, serienStellen: 4, letzteSeriennummer: 0, arbeitsgaenge: [] });
const b = ref(null);
// Revisionsvergleich: die nächstältere Revision mit anderer Zeichnung oder anderem Modell
const vergleich = ref(null);
const wahl = ref(null); // Vergleich von Hand: { neu } oder {}
function vorgaengerVon(i) {
  const l = b.value?.revisionen ?? [];
  const r = l[i];
  if (!r) return null;
  return l.slice(i + 1).find((x) => (x.zeichnung && r.zeichnung && x.zeichnung !== r.zeichnung) || (x.stepDatei && r.stepDatei && x.stepDatei !== r.stepDatei)) ?? null;
}
const revisionsNamen = computed(() => [...new Set((b.value?.revisionen ?? []).map((r) => r.revision).filter(Boolean))]);
// Alten Stand von Hand einfügen oder wieder entfernen: nur Revisionen und Dateien nachziehen, übrige Eingaben bleiben
const ui = useUi();
const altOffen = ref(null); // jetziger Stand beim Öffnen, damit der Vergleich nicht gegen den eingefügten läuft
function altOeffnen() { altOffen.value = { revision: b.value.revision, zeichnung: b.value.zeichnung, stepDatei: b.value.stepDatei }; }
function standNachziehen(r) {
  const neu = { revisionen: r.revisionen, revision: r.revision, zeichnung: r.zeichnung, stepDatei: r.stepDatei, vorschaubild: r.vorschaubild, frueherGefertigt: r.frueher.gefertigt, frueherNotiz: r.frueher.notiz };
  const l = store.listen.bauteil?.find((x) => x.id === r.bauteil);
  // eine noch nicht gespeicherte Eingabe im Feld Revision nicht überschreiben
  const getippt = l && b.value.revision !== l.revision ? b.value.revision : null;
  if (l) Object.assign(l, JSON.parse(JSON.stringify(neu)));
  if (b.value?.id === r.bauteil) Object.assign(b.value, neu, getippt === null ? {} : { revision: getippt });
}
const weg = ref(''); // Rückfrage beim Entfernen
async function altEntfernen(r) {
  if (weg.value !== r.id) { weg.value = r.id; return; }
  weg.value = '';
  try {
    standNachziehen(await call('cnc_one.api.revision.alter_stand_entfernen', { bauteil: b.value.id, zeile: r.id })); useWiederholung().vergessen(b.value.id);
    ui.toast('Alter Stand entfernt, die Dateien bleiben im Dokumentenarchiv', 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); }
}
const speichert = ref(false);
const neu = computed(() => !b.value?.id);
const darf = computed(() => store.darf('bauteil'));
function oeffnen(x) { b.value = x ? JSON.parse(JSON.stringify(x)) : leer(); }
async function speichern() {
  speichert.value = true;
  const rec = await store.speichern('bauteil', b.value);
  speichert.value = false;
  if (rec) b.value = null;
}
async function loeschen() { if (await store.loeschen('bauteil', b.value.id)) b.value = null; }
// Geschwärzte Fassung der aktuellen Zeichnung (für Partner und Fertigung)
const sw = useSchwaerzen();
const schwaerzen = ref(null);
const zeichnungPdf = computed(() => (/\.pdf$/i.test(b.value?.zeichnung ?? '') ? b.value.zeichnung : ''));
watch(zeichnungPdf, (u) => { if (u) sw.statusLaden([u]); });
const swStand = computed(() => sw.stand[zeichnungPdf.value] ?? null);
function schwaerzenOeffnen() {
  schwaerzen.value = { url: zeichnungPdf.value, bauteil: b.value.id, kunde: b.value.kundeId, revision: b.value.revision, teilenummer: b.value.teilenummer, name: b.value.name, dateiname: decodeURIComponent(zeichnungPdf.value.split('/').pop()) };
}
</script>

<template>
  <div class="mx-auto max-w-[1800px]">
    <StammNav />
    <div class="mb-4 flex flex-wrap items-center gap-3">
      <p class="mr-auto text-sm text-mute">Bauteile der Kunden. Ein gespeicherter Arbeitsplan gilt automatisch für neue Angebote und Aufträge.</p>
      <select v-model="kundeFilter" class="field !w-auto"><option value="">Alle Kunden</option><option v-for="k in kundenMitBauteil" :key="k.id" :value="k.id">{{ k.name }}</option></select>
      <label class="relative">
        <Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
        <input v-model="suche" class="field !w-60 !pl-9" placeholder="Bauteil suchen …" />
      </label>
      <button v-if="darf" class="btn btn-primary" @click="oeffnen()"><Plus :size="16" /> Neues Bauteil</button>
    </div>

    <FilterLeiste v-model="zeilen" class="mb-4" :liste="vorgefiltert" modul="bauteile" :beschriftungen="beschriftungen" :standard-angeheftet="[]" />
    <ListenTabelle :spalten="SPALTEN" :zeilen="zeilen" modul="bauteile" :standard-sortierung="{ pfad: 'erstellt', richtung: 'ab' }" min-breite="1080px" @oeffnen="oeffnen">
      <template #name="{ x }"><div class="flex items-center gap-3"><PartImage :teil="x" :groesse="36" /><div class="min-w-0"><div class="flex flex-wrap items-center gap-1.5"><span class="font-medium [overflow-wrap:anywhere]">{{ x.name || 'Ohne Bezeichnung' }}</span><span v-if="x.status === 'Gesperrt'" class="rounded-full bg-accent-soft px-2 py-0.5 text-[10px] text-accent">gesperrt</span></div></div></div></template>
      <template #teilenummer="{ x }"><span class="tnum">{{ x.teilenummer || '–' }}</span></template>
      <template #zeichnungsnr="{ x }"><span class="tnum">{{ x.zeichnungsnr || '–' }}</span><span v-if="x.revision" class="ml-1 text-xs text-mute">Rev. {{ x.revision }}</span></template>
      <template #material="{ x }">{{ x.material || '–' }}</template>
      <template #kunde="{ x }">{{ kundenName(x.kundeId) }}</template>
      <template #serie="{ x }"><span v-if="x.seriennummern" class="inline-flex items-center gap-1 text-xs"><Hash :size="11" class="text-mute" />{{ x.letzteSeriennummer ? `bis ${formatNr(x.letzteSeriennummer, x.serienStellen)}` : 'ja' }}</span><span v-else class="text-mute">–</span></template>
      <template #plan="{ x }"><span class="flex items-start gap-1 text-xs" :class="x.arbeitsgaenge.length ? '' : 'text-mute'"><Workflow :size="12" class="mt-0.5 shrink-0 text-mute" />{{ x.arbeitsgaenge.length ? x.arbeitsgaenge.map((a) => a.name).filter(Boolean).join(' → ') : 'kein Arbeitsplan' }}</span></template>
      <template #erstellt="{ x }"><span class="tnum" :title="x.erstellt ? `Im System seit ${tag(x.erstellt)}, ${x.erstellt.slice(11, 16)} Uhr` : ''">{{ tag(x.erstellt) }}</span></template>
      <template #leer><p class="px-6 py-12 text-center text-sm text-mute">{{ store.listen.bauteil === null ? 'Lädt …' : liste.length ? 'Keine Treffer.' : 'Noch keine Bauteile. Sie entstehen auch automatisch, wenn ein Angebot ein Bauteil mit Teilenummer enthält.' }}</p></template>
    </ListenTabelle>

    <StammDialog v-if="b" :titel="neu ? 'Neues Bauteil' : (b.name || b.teilenummer)" :untertitel="neu ? '' : `${b.id} · ${kundenName(b.kundeId)} · im System seit ${tag(b.erstellt)}`" breite="1280px" :neu="neu" :schreibgeschuetzt="!darf" :speichert="speichert" :gueltig="!!b.kundeId && !!b.teilenummer.trim()" @schliessen="b = null" @speichern="speichern" @loeschen="loeschen">
      <div class="flex gap-4">
        <PartImage :teil="b" :groesse="96" />
        <div class="grid flex-1 gap-3 sm:grid-cols-2">
          <CustomerCombobox v-model="b.kundeId" />
          <label class="block"><span class="label mb-1 block">Teilenummer</span><input v-model="b.teilenummer" class="field" autofocus /></label>
          <label class="block"><span class="label mb-1 block">Bezeichnung</span><input v-model="b.name" class="field" /></label>
          <label class="block"><span class="label mb-1 block">Zeichnungsnummer</span><input v-model="b.zeichnungsnr" class="field" /></label>
          <label class="block"><span class="label mb-1 block">Revision</span><input v-model="b.revision" class="field" placeholder="z. B. B" list="bauteil-revisionen" />
            <datalist id="bauteil-revisionen"><option v-for="r in revisionsNamen" :key="r" :value="r" /></datalist>
          </label>
          <label class="block"><span class="label mb-1 block">Rohmaterial</span>
            <select v-model="b.material" class="field"><option value="">– keiner –</option><option v-for="m in materialien" :key="m.name" :value="m.name">{{ m.name }}</option></select>
          </label>
          <label class="block"><span class="label mb-1 block">Status</span><select v-model="b.status" class="field"><option>Aktiv</option><option>Gesperrt</option></select></label>
          <label class="block sm:col-span-2"><span class="label mb-1 block">Interne Notiz <span class="font-normal normal-case text-mute">(steht nicht auf Belegen)</span></span><textarea v-model="b.notizIntern" rows="2" class="field min-h-[56px] resize-y" /></label>
          <div class="flex flex-wrap items-end gap-4 sm:col-span-2">
            <Toggle v-model="b.seriennummern" klein label="Seriennummern führen" />
            <NumField v-if="b.seriennummern" v-model="b.serienStellen" label="Stellen der Seriennummer" :decimals="0" :min="1" class="w-44" hint="immer mit führenden Nullen" />
            <SerienFeld v-if="b.seriennummern" :model-value="b.letzteSeriennummer ? formatNr(b.letzteSeriennummer, b.serienStellen) : ''" :stellen="b.serienStellen" label="Letzte vergebene Seriennummer" hint="Der nächste Auftrag macht hier weiter" class="w-48" @update:model-value="b.letzteSeriennummer = Number($event) || 0" />
          </div>
        </div>
      </div>
      <!-- Frühere Angebote, Aufträge und Fertigungen (aus den Belegen gelesen) -->
      <BauteilHistorie v-if="b.id" :bauteil-id="b.id" />
      <div v-if="b.id && zeichnungPdf" class="flex flex-wrap items-center gap-2 rounded-2xl border border-line px-4 py-3 text-sm">
        <ShieldCheck v-if="swStand?.status === 'Freigegeben'" :size="16" class="text-ok" /><ShieldAlert v-else :size="16" class="text-warn" />
        <span class="font-semibold">Zeichnung ohne Kundendaten</span>
        <span class="text-xs text-mute">{{ swStand?.status === 'Freigegeben' ? `freigegeben von ${swStand.geprueftVon}` : swStand ? 'geschwärzt, noch nicht geprüft' : 'noch nicht geschwärzt' }}</span>
        <button type="button" class="btn ml-auto !px-2.5 !py-1 text-xs" @click="schwaerzenOeffnen">{{ swStand?.status === 'Freigegeben' ? 'Ansehen' : 'Schwärzen und prüfen' }}</button>
      </div>
      <div v-if="b.id && zeichnungPdf" class="flex flex-wrap items-center gap-2 rounded-2xl border border-line px-4 py-3 text-sm">
        <Ruler :size="16" class="text-mute" />
        <span class="font-semibold">Prüfplan</span>
        <span class="text-xs text-mute">Balloons und Prüfmerkmale für Revision {{ b.revision || '–' }} – Grundlage für die Prüfberichte</span>
        <RouterLink :to="`/pruefplan/${encodeURIComponent(b.id)}?rev=${encodeURIComponent(b.revision || '')}`" class="btn ml-auto !px-2.5 !py-1 text-xs" @click="b = null">Prüfplan öffnen</RouterLink>
      </div>
      <TeilefamilieKarte v-if="b.id && b.teilefamilie" :bauteil-id="b.id" :aktionen="darf" />
      <AehnlicheBauteile v-if="b.id" :bauteil-id="b.id" :kunde-id="b.kundeId" :teil="{ teilenummer: b.teilenummer, name: b.name, zeichnungsnr: b.zeichnungsnr, material: b.material, vorschaubild: b.vorschaubild }" :aktionen="darf" />
      <section v-if="b.id">
        <h3 class="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm font-semibold"><span class="mr-auto inline-flex items-center gap-2"><History :size="15" class="text-accent" /> Revisionen und Dateien</span>
          <button v-if="darf" type="button" class="inline-flex items-center gap-1 text-xs font-normal text-accent hover:underline" title="Zeichnung oder 3D-Modell von früher (vor CNC One) hier ablegen und gleich mit dem jetzigen Stand vergleichen" @click="altOeffnen"><Plus :size="13" /> Alten Stand einfügen …</button>
          <button v-if="b.revisionen?.length" type="button" class="inline-flex items-center gap-1 text-xs font-normal text-accent hover:underline" title="Zwei beliebige Fassungen vergleichen: Revisionen dieses Bauteils, ein anderes Bauteil oder eine Datei vom PC" @click="wahl = {}"><GitCompare :size="13" /> Vergleichen …</button></h3>
        <p v-if="!b.revisionen?.length" class="rounded-xl border border-line px-3 py-2 text-sm text-mute">Noch keine Zeichnung und kein 3D-Modell.</p>
        <div v-else class="divide-y divide-line rounded-xl border border-line">
          <div v-for="(r, i) in b.revisionen" :key="i" class="flex flex-wrap items-center gap-3 px-3 py-2 text-sm" :class="r.aeltereFassung ? 'opacity-60' : ''">
            <PartImage :teil="b" :bild="r.vorschaubild" :groesse="36" />
            <div class="min-w-0 flex-1">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-medium">Rev. {{ r.revision || '–' }}</span>
                <span v-if="r.aktuell" class="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">aktuell</span>
                <span v-else-if="r.aeltereFassung" class="rounded-full bg-surface2 px-2 py-0.5 text-[11px] text-mute">ältere Fassung</span>
                <span v-if="r.gefertigt" class="rounded-full bg-ok/15 px-2 py-0.5 text-[11px] font-medium text-ok">so gefertigt (vor CNC One)</span>
              </div>
              <div class="text-xs text-mute">
                <template v-if="r.datum">{{ new Date(r.datum.replace(' ', 'T')).toLocaleDateString('de-DE') }}</template><template v-if="r.angebot"> · mit Angebot {{ r.angebot }}</template><template v-if="r.vonHand"> · von Hand eingefügt</template><template v-if="r.notiz"> · {{ r.notiz }}</template>
              </div>
            </div>
            <a v-if="r.zeichnung" :href="r.zeichnung" target="_blank" rel="noopener" class="inline-flex items-center gap-1 text-xs text-accent hover:underline"><FileText :size="13" /> Zeichnung</a>
            <a v-if="r.zeichnung" :href="r.zeichnung" :download="dateiVon(r.zeichnung)" class="-ml-1.5 rounded-md p-1 text-mute hover:text-accent" title="Zeichnung herunterladen"><Download :size="14" /></a>
            <DruckMenu v-if="/\.pdf$/i.test(r.zeichnung)" klein class="-ml-2 rounded-md p-1 text-mute hover:text-accent" :url="r.zeichnung" :name="dateiVon(r.zeichnung)" />
            <a v-if="r.stepDatei" :href="r.stepDatei" :download="dateiVon(r.stepDatei)" class="inline-flex items-center gap-1 text-xs text-accent hover:underline" title="3D-Modell (STEP) herunterladen"><Box :size="13" /> 3D-Modell <Download :size="13" /></a>
            <button v-if="vorgaengerVon(i)" type="button" class="inline-flex items-center gap-1 text-xs text-accent hover:underline" :title="`Zeichnung und 3D-Modell gegen Rev. ${vorgaengerVon(i).revision || '–'} vergleichen`" @click="vergleich = { alt: vorgaengerVon(i), neu: r }"><GitCompare :size="13" /> mit Rev. {{ vorgaengerVon(i).revision || '–' }} vergleichen</button>
            <button v-if="r.zeichnung || r.stepDatei" type="button" class="text-xs text-mute hover:text-accent hover:underline" title="Diese Revision mit einer frei gewählten Fassung vergleichen" @click="wahl = { neu: { titel: `Rev. ${r.revision || '–'}`, revision: r.revision, zeichnung: r.zeichnung, stepDatei: r.stepDatei } }">mit … vergleichen</button>
            <button v-if="r.vonHand && darf" type="button" class="text-xs hover:underline" :class="weg === r.id ? 'font-medium text-accent' : 'text-mute hover:text-accent'" title="Diesen von Hand eingefügten Stand wieder herausnehmen" @click="altEntfernen(r)" @blur="weg = ''">{{ weg === r.id ? 'wirklich entfernen?' : 'entfernen' }}</button>
          </div>
        </div>
        <p class="mt-1.5 text-xs text-mute">Neue Revisionen und Dateien kommen mit der Zeichnung aus der Workbench. Eine hier gewählte Revision wird wieder die aktuelle.</p>
      </section>
      <section>
        <h3 class="mb-2 text-sm font-semibold">Arbeitsplan</h3>
        <ArbeitsplanEditor :arbeitsgaenge="b.arbeitsgaenge" :kunde-id="b.kundeId" :teilenummer="b.teilenummer" ohne-speichern :bauteil-id="b.id" :schreibgeschuetzt="!darf" />
      </section>
    </StammDialog>
    <AlterStandDialog v-if="altOffen && b" :bauteil-id="b.id" :kunde-id="b.kundeId" :titel="[b.teilenummer, b.name].filter(Boolean).join(' · ')" :jetzt="altOffen" @gespeichert="standNachziehen" @schliessen="altOffen = null" />
    <VergleichWahlDialog v-if="wahl && b" :kunde-id="b.kundeId" :titel="b.name || b.teilenummer" :bauteil-id="b.id" :neu="wahl.neu ?? null" @schliessen="wahl = null" />
    <RevisionVergleichDialog v-if="vergleich && b" :kunde-id="b.kundeId" :titel="b.name || b.teilenummer" :alt="vergleich.alt" :neu="vergleich.neu" @schliessen="vergleich = null" />
    <SchwaerzenDialog v-if="schwaerzen" :eintrag="schwaerzen" @schliessen="schwaerzen = null" @freigegeben="schwaerzen = null" />
  </div>
</template>
