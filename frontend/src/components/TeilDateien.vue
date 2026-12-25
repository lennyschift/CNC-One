<script setup>
// Zeichnung und 3D-Modell eines Workbench-Bauteils nebeneinander. Dateien lassen sich direkt auf die Fläche ziehen oder auswählen;
// sie werden sofort hochgeladen. Aus dem ersten gelesenen Modell entsteht automatisch das Vorschaubild des Bauteils.
import { ref, computed, defineAsyncComponent, onMounted, onBeforeUnmount, provide, watch } from 'vue';
import { Box, FileText, Loader, UploadCloud, X, FileWarning, ScanText, Merge, MonitorUp, Undo2, ShieldCheck, ShieldAlert, Download, GraduationCap, ShoppingCart, GitCompare, Tag, AlertTriangle, History, RefreshCw } from '@lucide/vue';
import SchwaerzenDialog from './SchwaerzenDialog.vue';
import { useSchwaerzen } from '../stores/schwaerzen.js';
import { fenster, oeffnen, senden, schliessen, empfangen } from '../lib/fenster.js';
import ErkennungsHinweis from './ErkennungsHinweis.vue';
import BelegLink from './BelegLink.vue';
import RevisionVergleichDialog from './RevisionVergleichDialog.vue';
import VergleichWahlDialog from './VergleichWahlDialog.vue';
import AlterStandDialog from './AlterStandDialog.vue';
import { useWiederholung, zuletztGefertigt } from '../stores/wiederholung.js';
import { bauteilInfo } from '../lib/bauteilInfo.js';
import { dateiName } from '../lib/belegpdf.js';
import { stuecke, revisionPruefen, revisionVergleichen } from '../lib/revision.js';
const ErkennungDialog = defineAsyncComponent(() => import('./ErkennungDialog.vue'));
import { useAngebot } from '../stores/angebot.js';
import { useUi } from '../stores/ui.js';
import { repo } from '../data/repo.js';
import { zahl } from '../lib/format.js';
import { hauptZeichnung, istGeschwaerzt } from '../lib/zuordnung.js';
import { dichteSchaetzen } from '../lib/erkennung.js';
import { ausModell, vorschlagAnwenden, rohText } from '../lib/rohmaterial.js';
import { vorschlagAbmessung, rohAusAbmessung } from '../lib/werkstoffbaum.js';
import { useWerkstoff } from '../stores/werkstoff.js';

const ModelViewer = defineAsyncComponent(() => import('./ModelViewer.vue'));
const DrawingViewer = defineAsyncComponent(() => import('./DrawingViewer.vue'));

const props = defineProps({ teil: { type: Object, required: true } });

const angebot = useAngebot();
// ohne angelegtes Bauteil gibt es noch keinen Arbeitsplan, an den Fusion etwas zurückschicken könnte
const fusionZiel = computed(() => {
  const id = angebot.zuordnung[props.teil.id]?.bauteilId || props.teil.bauteilId;
  return id ? { bauteil: id, revision: props.teil.revision || '' } : null;
});
provide('fusionZiel', fusionZiel);
// Name des Kunden für den Erkennungs-Dialog (Regeln werden für ihn gespeichert)
const kundenListe = ref([]);
onMounted(async () => { try { kundenListe.value = await repo.kunden.liste(); } catch { /* ohne Namen */ } });
const kundeName = computed(() => kundenListe.value.find((k) => k.id === angebot.kopf.kundeId)?.name ?? '');
const ui = useUi();

// Dichte des gewählten Rohmaterials (kg/dm³) für das Gewicht des Rohteils
const materialien = ref([]);
onMounted(async () => { materialien.value = await repo.materialien.liste(); });
// Dichte des gewählten Rohmaterials; ist keine gepflegt, ein Richtwert aus dem Werkstoff (als geschätzt gekennzeichnet)
const werkstoff = useWerkstoff();
const gepflegteDichte = computed(() => materialien.value.find((m) => m.name === props.teil.material)?.dichte ?? 0);
const dichte = computed(() => gepflegteDichte.value || dichteSchaetzen(props.teil.material));
const dichteGeschaetzt = computed(() => !gepflegteDichte.value && !!dichte.value);
const aufmass = computed({ get: () => props.teil.aufmass ?? 0, set: (v) => { props.teil.aufmass = v; } });
function gewichtUebernehmen(kg) {
  if (angebot.nurAnsicht) { ui.toast('Gesendetes Angebot: nur ansehen', 'warn'); return; }
  props.teil.gewichtKg = kg;
  ui.toast(`Rohteilgewicht ${zahl(kg, 3)} kg übernommen`, 'ok');
}
// Rohteil aus dem 3D-Modell: als Vorschlag merken (zeigt das Rohmaterial an) bzw. ins Rohmaterial übernehmen
function vorschlagMerken(r) {
  if (angebot.nurAnsicht) return;
  const v = ausModell(r);
  if (JSON.stringify(v) !== JSON.stringify(props.teil.rohVorschlag ?? null)) props.teil.rohVorschlag = v;
}
function rohteilUebernehmen(r) {
  if (angebot.nurAnsicht) { ui.toast('Gesendetes Angebot: nur ansehen', 'warn'); return; }
  const v = ausModell(r);
  props.teil.rohVorschlag = v;
  // nächste Abmessung aus der Reihe (Stammdaten), sonst die genauen Maße
  const std = vorschlagAbmessung(werkstoff.baum, werkstoff.werkstoff(props.teil.material), v);
  props.teil.roh = std ? rohAusAbmessung({ ...(props.teil.roh ?? {}), gewichtAuto: props.teil.roh?.gewichtAuto ?? true, laenge: std.laenge, breite: std.breite || props.teil.roh?.breite || 0 }, std.abm) : vorschlagAnwenden(props.teil.roh, v);
  // ohne gepflegte Dichte rechnet das Rohmaterial kein Gewicht: dann das Gewicht aus dem Modell nehmen
  if (!dichte.value && r.gewicht) props.teil.gewichtKg = r.gewicht;
  ui.toast(`Rohteil ${rohText(props.teil.roh)} mm übernommen`, 'ok');
}

const hochgeladen = (art) => computed(() => props.teil.dateien.filter((d) => d.art === art && d.url));
const zeichnungen = hochgeladen('Zeichnung');
const modelle = hochgeladen('STEP');
const ohneDatei = computed(() => props.teil.dateien.filter((d) => !d.url));
const laufend = computed(() => angebot.uploads[props.teil.id] ?? []);

const zWahl = ref(null); // null = Standard: das Original, nicht die geschwärzte Fassung
const mWahl = ref(0);
const zeichnung = computed(() => zeichnungen.value[zWahl.value] ?? hauptZeichnung(zeichnungen.value));
watch(() => props.teil.id, () => { zWahl.value = null; mWahl.value = 0; }); // anderes Bauteil: wieder der Standard

// Schwärzen jederzeit aus der Workbench: prüfen, freigeben, die geprüfte Fassung herunterladen (z. B. selbst verschicken)
const sw = useSchwaerzen();
const schwaerzen = ref(null);
const swStand = computed(() => (zeichnung.value?.url ? sw.stand[zeichnung.value.url] ?? null : null));
watch(() => zeichnung.value?.url, (u) => { if (u && /\.pdf$/i.test(u)) sw.statusLaden([u]); }, { immediate: true });
function schwaerzenOeffnen() {
  const d = zeichnung.value;
  if (!d?.url) return;
  schwaerzen.value = {
    url: d.url, bauteil: angebot.zuordnung[props.teil.id]?.bauteilId ?? '', kunde: angebot.kopf.kundeId ?? '', revision: props.teil.revision ?? '',
    teilenummer: props.teil.teilenummer ?? '', name: props.teil.name ?? '', dateiname: d.name,
  };
}
const modell = computed(() => modelle.value[mWahl.value] ?? modelle.value[0] ?? null);

const auswahlZ = ref(null);
const auswahlM = ref(null);
const ueber = ref('');

function ablegen(e, art) {
  ueber.value = '';
  const files = Array.from(e.dataTransfer?.files ?? []);
  if (!files.length) return;
  e.stopPropagation(); // nicht zusätzlich als neue Bauteile anlegen (DropOverlay)
  angebot.dateienHinzufuegen(files, props.teil);
  if (art === 'Zeichnung') zWahl.value = files.some((f) => !istGeschwaerzt(f)) ? zeichnungen.value.length : null;
  else mWahl.value = modelle.value.length;
}
function gewaehlt(e) {
  const files = Array.from(e.target.files ?? []);
  e.target.value = '';
  if (files.length) angebot.dateienHinzufuegen(files, props.teil);
}

// fehlt das Vorschaubild noch (das Vorladen im Hintergrund war noch nicht so weit), entsteht es jetzt
const modellGeladen = (netze) => angebot.vorschauAutomatisch(props.teil, netze);
const vorschauUebernehmen = (blob) => angebot.vorschaubildSetzen(props.teil, blob, true);
const nurAnsicht = computed(() => !!angebot.nurAnsicht);

// ---- Revision: aus dem Dateinamen nach der Regel des Kunden (anlernen per Klick auf das Stück), Abgleich mit dem Bauteil
const anlernen = ref(false);
const anlernName = computed(() => zeichnung.value?.name || modell.value?.name || '');
const anlernStuecke = computed(() => stuecke(anlernName.value));
async function stueckGewaehlt(i) { if (await angebot.revisionRegelLernen(anlernName.value, i)) anlernen.value = false; }
const revQuelle = computed(() => props.teil.revisionQuelle || '');
// Vergleichsgrundlage: die neueste bekannte Revision des Bauteils mit anderer Zeichnung oder anderem Modell
const zuordnung = computed(() => angebot.zuordnung[props.teil.id] ?? null);
const andereDateien = (x) => {
  const zUrl = zeichnung.value?.url ?? '';
  const mUrl = modell.value?.url ?? '';
  return (x.zeichnung && zUrl && x.zeichnung !== zUrl) || (x.stepDatei && mUrl && x.stepDatei !== mUrl);
};
const basis = computed(() => {
  const l = zuordnung.value?.revisionDateien ?? [];
  const r = props.teil.revision;
  // am liebsten die neueste andere Revision; sonst dieselbe Revision mit anderer Datei
  return l.find((x) => andereDateien(x) && (!r || revisionVergleichen(x.revision, r) !== 0)) ?? l.find(andereDateien) ?? null;
});
const basisHinweis = computed(() => {
  const b = basis.value;
  const r = props.teil.revision;
  if (!b) return null;
  if (!r) return { stufe: 'ok', text: 'Zeichnung oder Modell weichen vom Bauteil ab' };
  if (revisionVergleichen(b.revision, r) === 0) return { stufe: 'warn', text: `Rev. ${r} mit anderer Datei als am Bauteil gespeichert` };
  const gespeichert = (zuordnung.value?.revisionDateien ?? []).find((x) => revisionVergleichen(x.revision, r) === 0 && !andereDateien(x));
  if (gespeichert) return { stufe: 'bekannt', text: `Rev. ${r} wie am Bauteil gespeichert` };
  return revisionPruefen(r, zuordnung.value?.revisionen ?? [], zuordnung.value?.revision ?? '') ?? { stufe: 'ok', text: `Rev. ${r}` };
});
const vergleich = ref(null);
function vergleichOeffnen() {
  const zUrl = zeichnung.value?.url ?? '';
  const mUrl = modell.value?.url ?? '';
  vergleich.value = {
    alt: { revision: basis.value.revision, zeichnung: zUrl ? basis.value.zeichnung : '', stepDatei: mUrl ? basis.value.stepDatei : '' },
    neu: { revision: props.teil.revision || '', zeichnung: basis.value.zeichnung ? zUrl : '', stepDatei: basis.value.stepDatei ? mUrl : '' },
  };
}

// Alten Stand (vor CNC One) am Bauteil einfügen: dafür muss es das Bauteil geben, sonst jetzt speichern
const altOffen = ref(false);
async function altEinfuegen() {
  if (!zuordnung.value?.bauteilId && !nurAnsicht.value) await angebot.speichern();
  if (!zuordnung.value?.bauteilId) { ui.toast('Dafür braucht das Bauteil einen Kunden und eine Teilenummer.', 'warn'); return; }
  altOffen.value = true;
}
const jetzt = computed(() => ({ revision: props.teil.revision || '', zeichnung: zeichnung.value?.url ?? '', stepDatei: modell.value?.url ?? '' }));
// Zu welchem Zeichnungsstand zuletzt gefertigt wurde
const wdh = useWiederholung();
watch(() => zuordnung.value?.bauteilId, (b) => wdh.anfordern(b), { immediate: true });
const zuletzt = computed(() => zuletztGefertigt(wdh.daten[zuordnung.value?.bauteilId]));
const zuletztAnders = computed(() => !!zuletzt.value && revisionVergleichen(zuletzt.value.revision, props.teil.revision) !== 0);

// Vergleich von Hand: auch ohne erkannte neue Revision zwei beliebige Fassungen gegenüberstellen
const wahl = ref(false);
const wahlNeu = computed(() => ({ titel: `jetzt: ${zeichnung.value?.name || modell.value?.name || props.teil.name}`, revision: props.teil.revision || '', zeichnung: zeichnung.value?.url ?? '', stepDatei: modell.value?.url ?? '' }));
const wahlWeitere = computed(() => {
  const l = [];
  // weitere Dateien dieses Bauteils (z. B. alte und neue Zeichnung gleichzeitig vom Kunden)
  for (const d of [...zeichnungen.value, ...modelle.value]) {
    if (!d.url || d.url === zeichnung.value?.url || d.url === modell.value?.url) continue;
    l.push({ titel: d.name, revision: '', zeichnung: d.art === 'Zeichnung' ? d.url : '', stepDatei: d.art === 'STEP' ? d.url : '' });
  }
  // die anderen Bauteile im Angebot
  for (const t of angebot.teile) {
    if (t.id === props.teil.id) continue;
    const z = t.dateien.find((d) => d.art === 'Zeichnung' && d.url);
    const m = t.dateien.find((d) => d.art === 'STEP' && d.url);
    if (z || m) l.push({ titel: [t.teilenummer, t.name].filter(Boolean).join(' · ') || z?.name || m?.name, revision: t.revision || '', zeichnung: z?.url ?? '', stepDatei: m?.url ?? '' });
  }
  return l;
});

// Nummern, Bezeichnung, Stückzahl und Material stehen in der großen Ansicht und im eigenen Fenster mit dabei
const info = computed(() => bauteilInfo(props.teil));
// Zeichnung und Modell im eigenen Fenster (zweiter Bildschirm): es zeigt immer das gewählte Bauteil
const titel = computed(() => [props.teil.teilenummer, props.teil.name].filter(Boolean).join(' · '));
const inhaltZ = computed(() => ({ teilId: props.teil.id, titel: titel.value, url: zeichnung.value?.url ?? '', name: zeichnung.value?.name ?? '', info: info.value }));
const inhaltM = computed(() => ({
  teilId: props.teil.id, titel: titel.value, url: modell.value?.url ?? '', name: modell.value?.name ?? '', info: info.value,
  dichte: dichte.value, dichteGeschaetzt: dichteGeschaetzt.value, aufmass: JSON.parse(JSON.stringify(aufmass.value ?? 0)), vorschauFehlt: !props.teil.vorschaubild && !nurAnsicht.value, nurAnsicht: nurAnsicht.value, fusionZiel: fusionZiel.value,
}));
watch(inhaltZ, (v) => senden('zeichnung', v), { immediate: true });
watch(inhaltM, (v) => senden('modell', v), { immediate: true });
function imFenster(art) {
  if (!oeffnen(art, art === 'zeichnung' ? inhaltZ.value : inhaltM.value)) ui.toast('Der Browser hat das Fenster blockiert: Pop-ups für CNC One erlauben', 'warn');
}
let abmelden = null;
onMounted(() => {
  abmelden = empfangen((m) => {
    if (m.teilId !== props.teil.id) return;
    if (m.typ === 'gewicht') gewichtUebernehmen(m.kg);
    else if (m.typ === 'rohteil' && m.r) rohteilUebernehmen(m.r);
    else if (m.typ === 'vorschlag' && m.r) vorschlagMerken(m.r);
    else if (m.typ === 'vorschau' && m.blob && !nurAnsicht.value) angebot.vorschaubildSetzen(props.teil, m.blob, !m.auto);
    else if (m.typ === 'aufmass' && !nurAnsicht.value) aufmass.value = m.wert;
  });
});
onBeforeUnmount(() => abmelden?.());

const groesse = (b) => (!b ? '' : b > 1e6 ? `${zahl(b / 1e6, 1)} MB` : `${zahl(b / 1e3, 0)} KB`);

// Zeichnung und Modell sind auf zwei Bauteile verteilt (Namen passten nicht): das andere hierher holen
const fehlt = computed(() => (zeichnungen.value.length && !modelle.value.length ? 'STEP' : modelle.value.length && !zeichnungen.value.length ? 'Zeichnung' : ''));
const gegenstuecke = computed(() => {
  if (!fehlt.value) return [];
  const hat = fehlt.value === 'STEP' ? 'Zeichnung' : 'STEP';
  return angebot.teile.filter((t) => t.id !== props.teil.id && t.dateien.some((d) => d.art === fehlt.value && d.url) && !t.dateien.some((d) => d.art === hat));
});
const zusammenMit = ref('');
function zusammenfuehren() {
  if (zusammenMit.value) angebot.zusammenfuehren(props.teil.id, zusammenMit.value);
  zusammenMit.value = '';
}
</script>

<template>
  <section class="card p-5">
    <div class="mb-3 flex flex-wrap items-center gap-2">
      <h3 class="flex items-center gap-2 text-sm font-semibold"><Box :size="16" class="text-accent" /> Zeichnung und 3D-Modell</h3>
      <!-- Bestellung des Kunden zum Abgleichen: öffnet im Belegfenster (gern auf dem 2. Bildschirm) -->
      <BelegLink v-for="x in angebot.bestellPdfs" :key="x.datei" :url="x.datei" name="Bestellung" :titel="[x.nr && `Bestellung ${x.nr}`, x.auftrag].filter(Boolean).join(' · ')"
        class="inline-flex items-center gap-1 rounded-full border border-accent/40 bg-accent-soft/50 px-2.5 py-0.5 text-xs font-medium text-accent hover:bg-accent-soft">
        <ShoppingCart :size="13" /> Bestellung {{ x.nr || x.auftrag }}
      </BelegLink>
      <span v-if="laufend.length" class="ml-auto inline-flex items-center gap-1.5 text-xs text-mute"><Loader :size="13" class="animate-spin" /> {{ laufend.join(', ') }} wird hochgeladen …</span>
    </div>

    <ErkennungsHinweis v-if="!nurAnsicht" :teil="teil" class="mb-4" />
    <ErkennungDialog
      v-if="angebot.erkennungDialog?.teilId === teil.id" :url="angebot.erkennungDialog.url" :name="angebot.erkennungDialog.name" :feld="angebot.erkennungDialog.feld"
      :kunde-id="angebot.kopf.kundeId || ''" :kunde-name="kundeName" @geaendert="angebot.erkennungNeu(teil.id)" @schliessen="angebot.erkennungDialog = null"
    />

    <div v-if="gegenstuecke.length && !nurAnsicht" class="mb-4 flex flex-wrap items-center gap-2 rounded-xl bg-surface2 px-3 py-2 text-xs">
      <Merge :size="14" class="shrink-0 text-accent" />
      <span>{{ fehlt === 'STEP' ? 'Das 3D-Modell' : 'Die Zeichnung' }} liegt in einem anderen Bauteil? Gehört zusammen mit</span>
      <select v-model="zusammenMit" class="field !w-auto !py-1 !text-xs">
        <option value="">Bauteil wählen …</option>
        <option v-for="t in gegenstuecke" :key="t.id" :value="t.id">{{ t.name }}</option>
      </select>
      <button class="btn !py-1 !text-xs" :disabled="!zusammenMit" @click="zusammenfuehren">Zusammenführen</button>
      <span class="text-mute">Dateien kommen hierher, das andere Bauteil entfällt.</span>
    </div>

    <!-- Revision: Herkunft, Abweichungen, Anlernen; neue Revision gegenüber dem Bauteil → Vergleich -->
    <div v-if="zeichnungen.length || modelle.length" class="mb-3 flex flex-wrap items-center gap-2 text-xs">
      <span class="inline-flex items-center gap-1 rounded-full px-2 py-0.5" :class="revQuelle === 'Dateiname' ? 'bg-warn/15 text-warn' : 'bg-surface2 text-mute'"
        :title="revQuelle === 'Dateiname' ? 'Revision aus dem Dateinamen (Regel des Kunden); bestätigt, sobald das Schriftfeld dasselbe sagt' : revQuelle ? `Revision aus: ${revQuelle}` : 'Revision des Bauteils'">
        <Tag :size="12" /> Rev. {{ teil.revision || '–' }}<template v-if="revQuelle"> · {{ revQuelle === 'Dateiname' ? 'aus Dateiname' : revQuelle === 'Dateiname + Schriftfeld' ? 'Dateiname = Schriftfeld' : revQuelle }}</template>
      </span>
      <span v-if="teil.revisionAbweichung" class="inline-flex items-center gap-1 rounded-full bg-warn/15 px-2 py-0.5 font-medium text-warn" title="Zwei Quellen nennen verschiedene Revisionen: bitte prüfen und im Feld Revision richtigstellen"><AlertTriangle :size="12" /> abweichend – {{ teil.revisionAbweichung }}</span>
      <span v-if="teil.revisionDatei" class="inline-flex items-center gap-1 rounded-full bg-warn/15 px-2 py-0.5 text-warn"><AlertTriangle :size="12" /> Dateinamen uneinig: {{ teil.revisionDatei }}</span>
      <button v-if="basis && basisHinweis?.stufe === 'bekannt'" class="inline-flex items-center gap-1 text-accent hover:underline" :title="`${basisHinweis.text}: was hatte sich gegenüber Rev. ${basis.revision || '–'} geändert?`" @click="vergleichOeffnen"><GitCompare :size="12" /> Änderungen zu Rev. {{ basis.revision || '–' }}</button>
      <button class="inline-flex items-center gap-1 text-mute hover:text-accent hover:underline" title="Zeichnung oder 3D-Modell von Hand mit einer anderen Fassung vergleichen (andere Revision, anderes Bauteil, Datei vom PC)" @click="wahl = true"><GitCompare :size="12" /> Vergleichen …</button>
      <button class="inline-flex items-center gap-1 text-mute hover:text-accent hover:underline" title="Zeichnung oder 3D-Modell von früher (vor CNC One) am Bauteil ablegen und gleich mit dem jetzigen Stand vergleichen" @click="altEinfuegen"><History :size="12" /> Alten Stand einfügen …</button>
      <span v-if="zuletzt" class="inline-flex items-center gap-1 rounded-full px-2 py-0.5" :class="zuletztAnders ? 'bg-warn/15 text-warn' : 'bg-ok/15 text-ok'" title="Zeichnungsstand der letzten Fertigung"><RefreshCw :size="12" /> zuletzt gefertigt: Rev. {{ zuletzt.revision || '–' }} · {{ zuletzt.text }}</span>
      <template v-if="!nurAnsicht && angebot.kopf.kundeId && anlernName">
        <button v-if="!anlernen" class="text-mute hover:text-ink hover:underline" :title="angebot.revisionRegel ? `Regel des Kunden: ${angebot.revisionRegel.beispiel || ''}` : 'Zeigen, welches Stück des Dateinamens bei diesem Kunden die Revision ist'" @click="anlernen = true">
          {{ angebot.revisionRegel ? 'Revisionsregel ändern' : 'Revision im Dateinamen anlernen' }}
        </button>
        <span v-else class="flex flex-wrap items-center gap-1">
          <span class="text-mute">Welches Stück ist die Revision?</span>
          <button v-for="(s, i) in anlernStuecke" :key="i" class="rounded-md border border-line px-1.5 py-0.5 font-mono hover:border-accent hover:text-accent" @click="stueckGewaehlt(i)">{{ s }}</button>
          <button v-if="angebot.revisionRegel" class="text-mute hover:text-ink" title="Bei diesem Kunden keine Revision aus dem Dateinamen lesen" @click="angebot.revisionRegelLoeschen(); anlernen = false">Regel löschen</button>
          <button class="text-mute hover:text-ink" @click="anlernen = false"><X :size="12" /></button>
        </span>
      </template>
    </div>
    <div v-if="basis && basisHinweis?.stufe !== 'bekannt'" class="mb-4 flex flex-wrap items-center gap-2 rounded-xl border px-3.5 py-2 text-sm" :class="basisHinweis?.stufe === 'warn' ? 'border-warn/50 bg-warn/10' : 'border-accent/40 bg-accent-soft/50'">
      <GitCompare :size="16" class="shrink-0 text-accent" />
      <span class="min-w-0 flex-1">
        <strong>{{ basisHinweis?.text }}</strong>
        <span class="text-mute"> · Vergleich mit Rev. {{ basis.revision || '–' }}<template v-if="basis.datum"> vom {{ new Date(basis.datum.replace(' ', 'T')).toLocaleDateString('de-DE') }}</template></span>
      </span>
      <button class="btn btn-primary !py-1 text-sm" @click="vergleichOeffnen"><GitCompare :size="14" /> Änderungen ansehen</button>
    </div>
    <VergleichWahlDialog v-if="wahl" :kunde-id="angebot.kopf.kundeId || ''" :titel="teil.name" :bauteil-id="zuordnung?.bauteilId || ''" :neu="wahlNeu" :alt="basis ? { titel: `Bauteil Rev. ${basis.revision || '–'}`, revision: basis.revision, zeichnung: basis.zeichnung, stepDatei: basis.stepDatei } : null" :weitere="wahlWeitere" @schliessen="wahl = false" />
    <AlterStandDialog v-if="altOffen" :bauteil-id="zuordnung.bauteilId" :kunde-id="angebot.kopf.kundeId || ''" :titel="titel" :jetzt="jetzt" @gespeichert="angebot.alterStandEingetragen(teil, $event)" @schliessen="altOffen = false" />
    <RevisionVergleichDialog v-if="vergleich" :kunde-id="angebot.kopf.kundeId || ''" :titel="teil.name" :alt="vergleich.alt" :neu="vergleich.neu" @schliessen="vergleich = null" />

    <div class="grid gap-4 xl:grid-cols-2">
      <!-- Zeichnung -->
      <div class="flex min-w-0 flex-col gap-2">
        <div class="flex min-h-7 flex-wrap items-center gap-1.5">
          <span class="label mr-1">Zeichnung</span>
          <span v-for="(d, i) in zeichnungen" :key="d.url" class="datei" :class="d === zeichnung ? 'datei-aktiv' : ''">
            <button class="truncate" :title="d.name" @click="zWahl = i">{{ d.name }}</button>
            <span class="text-[10px] opacity-70 tnum">{{ groesse(d.groesse) }}</span>
            <button v-if="!nurAnsicht" class="opacity-60 hover:opacity-100" title="Vom Bauteil entfernen" @click="angebot.dateiEntfernen(teil, d)"><X :size="12" /></button>
          </span>
          <button v-if="zeichnung && !nurAnsicht" class="ml-auto inline-flex items-center gap-1 text-xs text-mute hover:text-ink" title="Angaben aus der Zeichnung erneut lesen" @click="angebot.erkennenFuer(teil, zeichnung)"><ScanText :size="13" /> Erkennen</button>
          <button v-if="zeichnung && !nurAnsicht && /\.pdf$/i.test(zeichnung.name)" class="inline-flex items-center gap-1 text-xs text-mute hover:text-ink" title="Erkennung ansehen, Werte anlernen und Regeln des Kunden bearbeiten" @click="angebot.erkennungOeffnen(teil, '', zeichnung)"><GraduationCap :size="13" /> Anlernen</button>
          <button v-if="zeichnung && /\.pdf$/i.test(zeichnung.url)" class="inline-flex items-center gap-1 text-xs hover:text-ink" :class="swStand?.status === 'Freigegeben' ? 'text-ok' : swStand ? 'text-warn' : 'text-mute'"
            :title="swStand?.status === 'Freigegeben' ? 'Geschwärzte Fassung ist geprüft und freigegeben' : swStand ? 'Geschwärzter Entwurf liegt vor, noch nicht geprüft' : 'Kundendaten entfernen, prüfen und freigeben'" @click="schwaerzenOeffnen">
            <ShieldCheck v-if="swStand?.status === 'Freigegeben'" :size="13" /><ShieldAlert v-else :size="13" /> Schwärzen</button>
          <a v-if="swStand?.status === 'Freigegeben' && swStand.ergebnisUrl" :href="swStand.ergebnisUrl" :download="swStand.ergebnisName || ''" class="inline-flex items-center gap-1 text-xs text-ok hover:underline" title="Geprüfte, geschwärzte Fassung herunterladen (z. B. um sie selbst zu verschicken)"><Download :size="13" /> PDF</a>
          <a v-if="zeichnung" :href="zeichnung.url" :download="dateiName(zeichnung.name)" class="inline-flex items-center gap-1 text-xs text-mute hover:text-ink" title="Zeichnung (PDF) auf den PC herunterladen"><Download :size="13" /> Herunterladen</a>
          <button v-if="zeichnungen.length && !nurAnsicht" class="text-xs text-mute hover:text-ink" @click="auswahlZ.click()">+ PDF</button>
          <button v-if="!fenster.zeichnung" class="inline-flex items-center gap-1 text-xs text-mute hover:text-ink" :class="zeichnung && !nurAnsicht ? '' : 'ml-auto'" title="Zeichnung in einem eigenen Fenster zeigen, z. B. auf dem zweiten Bildschirm" @click="imFenster('zeichnung')"><MonitorUp :size="13" /> 2. Bildschirm</button>
        </div>
        <div class="h-[460px]" @dragover.prevent="ueber = 'z'" @dragleave="ueber = ''" @drop.prevent="ablegen($event, 'Zeichnung')">
          <div v-if="zeichnung && fenster.zeichnung" class="leer">
            <MonitorUp :size="26" :stroke-width="1.4" />
            <span class="mt-2 text-sm font-medium text-ink">Zeichnung im eigenen Fenster</span>
            <span class="mt-0.5 text-xs">Es zeigt immer das gewählte Bauteil.</span>
            <span class="mt-3 flex gap-2"><button class="btn !py-1 !text-xs" @click="imFenster('zeichnung')">Nach vorne holen</button><button class="btn !py-1 !text-xs" @click="schliessen('zeichnung')"><Undo2 :size="13" /> Zurückholen</button></span>
          </div>
          <DrawingViewer
            v-else-if="zeichnung" :key="zeichnung.url" :url="zeichnung.url" :name="zeichnung.name" :info="info"
            :markierung="angebot.markierung?.teilId === teil.id ? angebot.markierung.lage : null"
            :fokus="angebot.fokus?.teilId === teil.id ? angebot.fokus : null"
            fenster="knopf" @fenster="imFenster('zeichnung')"
          />
          <div v-else-if="nurAnsicht" class="leer">Keine Zeichnung</div>
          <button v-else class="leer" :class="ueber === 'z' ? 'leer-aktiv' : ''" @click="auswahlZ.click()">
            <FileText :size="30" :stroke-width="1.4" />
            <span class="mt-2 text-sm font-medium text-ink">PDF-Zeichnung hierher ziehen</span>
            <span class="mt-0.5 text-xs">oder klicken zum Auswählen</span>
          </button>
        </div>
        <input ref="auswahlZ" type="file" accept=".pdf,.tif,.tiff,.zip,application/pdf" multiple class="hidden" @change="gewaehlt" />
      </div>

      <!-- 3D-Modell -->
      <div class="flex min-w-0 flex-col gap-2">
        <div class="flex min-h-7 flex-wrap items-center gap-1.5">
          <span class="label mr-1">3D-Modell</span>
          <span v-for="(d, i) in modelle" :key="d.url" class="datei" :class="d === modell ? 'datei-aktiv' : ''">
            <button class="truncate" :title="d.name" @click="mWahl = i">{{ d.name }}</button>
            <span class="text-[10px] opacity-70 tnum">{{ groesse(d.groesse) }}</span>
            <button v-if="!nurAnsicht" class="opacity-60 hover:opacity-100" title="Vom Bauteil entfernen" @click="angebot.dateiEntfernen(teil, d)"><X :size="12" /></button>
          </span>
          <a v-if="modell" :href="modell.url" :download="modell.name || true" class="ml-auto inline-flex items-center gap-1 text-xs text-mute hover:text-ink" title="3D-Modell (STEP) auf den PC herunterladen"><Download :size="13" /> Herunterladen</a>
          <button v-if="modelle.length && !nurAnsicht" class="text-xs text-mute hover:text-ink" @click="auswahlM.click()">+ STEP</button>
          <button v-if="!fenster.modell" class="inline-flex items-center gap-1 text-xs text-mute hover:text-ink" :class="modell ? '' : 'ml-auto'" title="3D-Modell in einem eigenen Fenster zeigen, z. B. auf dem zweiten Bildschirm" @click="imFenster('modell')"><MonitorUp :size="13" /> 2. Bildschirm</button>
        </div>
        <div class="h-[460px]" @dragover.prevent="ueber = 'm'" @dragleave="ueber = ''" @drop.prevent="ablegen($event, 'STEP')">
          <div v-if="modell && fenster.modell" class="leer">
            <MonitorUp :size="26" :stroke-width="1.4" />
            <span class="mt-2 text-sm font-medium text-ink">3D-Modell im eigenen Fenster</span>
            <span class="mt-0.5 text-xs">Es zeigt immer das gewählte Bauteil.</span>
            <span class="mt-3 flex gap-2"><button class="btn !py-1 !text-xs" @click="imFenster('modell')">Nach vorne holen</button><button class="btn !py-1 !text-xs" @click="schliessen('modell')"><Undo2 :size="13" /> Zurückholen</button></span>
          </div>
          <ModelViewer
            v-else-if="modell" :key="modell.url" v-model:aufmass="aufmass" :url="modell.url" :name="modell.name" :info="info" :dichte="dichte" :dichte-geschaetzt="dichteGeschaetzt"
            :nur-ansehen="nurAnsicht" fenster-knopf @geladen="modellGeladen" @vorschau="vorschauUebernehmen" @gewicht="gewichtUebernehmen" @rohteil="rohteilUebernehmen" @vorschlag="vorschlagMerken" @fenster="imFenster('modell')"
          />
          <div v-else-if="nurAnsicht" class="leer">Kein 3D-Modell</div>
          <button v-else class="leer" :class="ueber === 'm' ? 'leer-aktiv' : ''" @click="auswahlM.click()">
            <UploadCloud :size="30" :stroke-width="1.4" />
            <span class="mt-2 text-sm font-medium text-ink">STEP-Modell hierher ziehen</span>
            <span class="mt-0.5 text-xs">.step oder .stp, oder klicken zum Auswählen</span>
          </button>
        </div>
        <input ref="auswahlM" type="file" accept=".step,.stp,.zip" multiple class="hidden" @change="gewaehlt" />
      </div>
    </div>

    <p v-if="ohneDatei.length" class="mt-3 flex items-start gap-1.5 rounded-xl bg-surface2 px-3 py-2 text-xs text-mute">
      <FileWarning :size="14" class="mt-0.5 shrink-0" />
      <span>Nur als Name vermerkt (aus der Zeit vor dem Hochladen): {{ ohneDatei.map((d) => d.name).join(', ') }}. Zum Ansehen die Datei erneut hineinziehen.</span>
    </p>
  </section>
  <SchwaerzenDialog v-if="schwaerzen" :eintrag="schwaerzen" @schliessen="schwaerzen = null" @freigegeben="schwaerzen = null" />
</template>

<style scoped>
.datei { display: inline-flex; max-width: 16rem; align-items: center; gap: 0.35rem; border-radius: 0.6rem; background: var(--surface-2); padding: 0.2rem 0.5rem; font-size: 0.75rem; color: var(--mute); }
.datei-aktiv { background: var(--accent-soft); color: var(--accent); }
.leer { display: flex; height: 100%; width: 100%; flex-direction: column; align-items: center; justify-content: center; border-radius: 1rem; border: 2px dashed var(--line); color: var(--mute); transition: border-color 0.15s, background 0.15s; }
.leer:hover, .leer-aktiv { border-color: var(--accent); background: var(--accent-soft); }
</style>
