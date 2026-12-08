<script setup>
// Prüflauf: Messwerte je Merkmal und Teil (Spalten = Seriennummern) erfassen. Zahlen streng (Komma oder Punkt), Farbe sofort
// nach i.O./n.i.O., Enter springt zur nächsten Zeile derselben Spalte, Lehrenmerkmale mit gut/Ausschuss. Speichert
// automatisch. „Abschließen“ friert Merkmale und Toleranzen ein und legt das PDF ab; danach nur noch Ausgaben, Mail
// oder eine neue Fassung.
import { ref, computed, watch, onMounted, onBeforeUnmount, nextTick } from 'vue';
import { useRoute, useRouter, RouterLink } from 'vue-router';
import { ArrowLeft, Loader, Lock, FileText, FileDown, Sheet, FileSpreadsheet, Archive, Mail, CopyPlus, Trash2, Plus, Minus, Check, X, AlertTriangle, Image as ImageIcon, PanelLeftClose, PanelLeftOpen } from '@lucide/vue';
import PlanZeichnung from '../components/pruefplan/PlanZeichnung.vue';
import ZahlEingabe from '../components/pruefplan/ZahlEingabe.vue';
import PruefberichtMail from '../components/pruefplan/PruefberichtMail.vue';
import DatumFeld from '../components/DatumFeld.vue';
import Toggle from '../components/Toggle.vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import { useQs } from '../stores/qs.js';
import { status as statusVon, gesamt, toleranzText, grenzenText, STATUS_TEXT } from '../lib/pruefplan/toleranz';
import { herunterladen, ansehen } from '../lib/pruefplan/datei.js';

const route = useRoute();
const router = useRouter();
const ui = useUi();
const qs = useQs();
const lauf = ref(null);
const werte = ref({}); // "key|spalte" -> { w, g }
const offen = computed(() => lauf.value?.status === 'Offen');
const speichern = ref('');
const mailOffen = ref(false);
const zeichnungAn = ref(true);
const auswahl = ref('');
const zeichnung = ref(null);
const breite = ref(Number(localStorage.getItem('cnc-prueflauf-zeichnung')) || 40); // Anteil der Zeichnung in %
const teiler = ref(null);
function ziehen(e) {
  const box = teiler.value?.parentElement?.getBoundingClientRect();
  if (!box) return;
  e.preventDefault();
  const weiter = (ev) => { breite.value = Math.min(80, Math.max(20, ((ev.clientX - box.left) / box.width) * 100)); };
  const ende = () => {
    window.removeEventListener('pointermove', weiter);
    window.removeEventListener('pointerup', ende);
    localStorage.setItem('cnc-prueflauf-zeichnung', String(Math.round(breite.value)));
  };
  window.addEventListener('pointermove', weiter);
  window.addEventListener('pointerup', ende);
}
let ausstehend = {}; // noch nicht gesendete Zellen
let timer = 0;

function setzen(l) {
  lauf.value = l;
  const w = {};
  for (const x of l.werte) w[`${x.m}|${x.s}`] = { w: x.w, g: x.g };
  werte.value = w;
}
async function laden() {
  try { setzen(await call('cnc_one.api.pruefplan.lauf_laden', { id: route.params.id })); } catch (e) { ui.toast(e.message, 'warn'); }
}

const zelle = (m, s) => werte.value[`${m.key}|${s}`] || { w: null, g: '' };
const zStatus = (m, s) => statusVon(m, lauf.value.allgKlasse, zelle(m, s).w, zelle(m, s).g);
const zeilenStatus = (m) => gesamt(lauf.value.spalten.map((_x, s) => zStatus(m, s)));
const teilStatus = (s) => gesamt(lauf.value.merkmale.map((m) => zStatus(m, s)));
const ergebnis = computed(() => (lauf.value ? gesamt(lauf.value.merkmale.map(zeilenStatus)) : 'offen'));
const fehlend = computed(() => (lauf.value ? lauf.value.merkmale.reduce((n, m) => n + lauf.value.spalten.filter((_x, s) => zStatus(m, s) === 'offen').length, 0) : 0));
const farben = computed(() => Object.fromEntries((lauf.value?.merkmale || []).map((m) => [m.key, zeilenStatus(m)])));

function aendern(m, s, feld, v) {
  const k = `${m.key}|${s}`;
  werte.value[k] = { ...zelle(m, s), [feld]: v };
  ausstehend[k] = { m: m.key, s, w: feld === 'w' ? v : null, g: feld === 'g' ? v : '' };
  planen();
}
function planen(sofort = false) {
  clearTimeout(timer);
  speichern.value = 'laeuft';
  timer = setTimeout(sichern, sofort ? 0 : 600);
}
async function sichern(extra = {}) {
  const liste = Object.values(ausstehend);
  ausstehend = {};
  try {
    const l = await call('cnc_one.api.pruefplan.lauf_speichern', { id: lauf.value.id, daten: { werte: liste, ...extra } });
    // eigene, noch nicht gesendete Eingaben nicht überschreiben
    const offenNoch = { ...ausstehend };
    setzen(l);
    for (const [k, x] of Object.entries(offenNoch)) werte.value[k] = { w: x.w, g: x.g };
    speichern.value = Object.keys(ausstehend).length ? 'laeuft' : 'ok';
  } catch (e) {
    speichern.value = 'fehler';
    ui.toast(`Nicht gespeichert: ${e.message}`, 'warn');
  }
}
function kopf(feld, v) {
  lauf.value[feld] = v;
  clearTimeout(timer);
  sichern({ [feld]: v });
}
function weiter(e, s) {
  // nächste Zeile mit Eingabefeld in dieser Spalte (Lehren-Zeilen haben keins)
  let zeile = e.target.closest('tr')?.nextElementSibling;
  while (zeile && !zeile.querySelector(`[data-spalte="${s}"] input`)) zeile = zeile.nextElementSibling;
  const ziel = zeile?.querySelector(`[data-spalte="${s}"] input`);
  if (ziel) { ziel.focus(); ziel.select(); } else e.target.blur();
}

// ---- Spalten
function spalteName(s, name) { const sp = [...lauf.value.spalten]; sp[s] = name; kopf('spalten', sp); }
function spalteDazu() { const sp = [...lauf.value.spalten, `Teil ${lauf.value.spalten.length + 1}`]; kopf('spalten', sp); }
function spalteWeg() {
  const s = lauf.value.spalten.length - 1;
  if (s < 1) return;
  const hatWerte = lauf.value.merkmale.some((m) => zelle(m, s).w !== null || zelle(m, s).g);
  if (hatWerte && !window.confirm(`Spalte „${lauf.value.spalten[s]}“ mit ihren Messwerten entfernen?`)) return;
  kopf('spalten', lauf.value.spalten.slice(0, -1));
}

// ---- Prüfmittel
const allePm = computed(() => qs.pruefmittel.filter((p) => p.status === 'Aktiv'));
function pmSetzen(m, id) { kopf('pruefmittel', { ...lauf.value.pruefmittel, [m.key]: id || undefined }); }
const pmInfo = (m) => lauf.value.pruefmittelInfo[lauf.value.pruefmittel[m.key]];

// ---- Abschluss und Ausgaben
const arbeitet = ref('');
async function abschliessen() {
  clearTimeout(timer);
  if (Object.keys(ausstehend).length) await sichern();
  if (!window.confirm('Prüflauf abschließen? Danach sind Werte und Toleranzen festgeschrieben; Änderungen nur noch über eine neue Fassung.')) return;
  arbeitet.value = 'abschluss';
  try {
    let r = await call('cnc_one.api.pruefplan.lauf_abschliessen', { id: lauf.value.id });
    if (r.offen) {
      if (!window.confirm(`Es fehlen noch ${r.fehlend} Messwerte. Trotzdem abschließen? (Ergebnis bleibt dann bei den fehlenden „offen“)`)) return;
      r = await call('cnc_one.api.pruefplan.lauf_abschliessen', { id: lauf.value.id, trotzdem: 1 });
    }
    setzen(r);
    ui.toast(`Prüflauf abgeschlossen: ${r.ergebnis}`, r.ergebnis === 'n.i.O.' ? 'warn' : 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); } finally { arbeitet.value = ''; }
}
async function ausgabe(art, nurAnsehen = false) {
  arbeitet.value = art;
  try {
    const r = await call('cnc_one.api.pruefbericht.ausgabe', { id: lauf.value.id, art });
    if (nurAnsehen) ansehen(r); else herunterladen(r);
  } catch (e) { ui.toast(e.message, 'warn'); } finally { arbeitet.value = ''; }
}
async function neueFassung() {
  if (!window.confirm('Neue Fassung anlegen? Die jetzige bleibt als „ersetzt“ erhalten, die Werte werden übernommen.')) return;
  try { const r = await call('cnc_one.api.pruefplan.lauf_neue_fassung', { id: lauf.value.id }); router.push(`/prueflauf/${r.id}`); } catch (e) { ui.toast(e.message, 'warn'); }
}
async function loeschen() {
  if (!window.confirm('Diesen offenen Prüflauf mit allen Werten löschen?')) return;
  try { await call('cnc_one.api.pruefplan.lauf_loeschen', { id: lauf.value.id }); router.push(`/fertigung/${lauf.value.fbId}`); } catch (e) { ui.toast(e.message, 'warn'); }
}

function waehlen(key) {
  auswahl.value = key;
  if (!key) return;
  nextTick(() => document.querySelector(`[data-merkmal="${key}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }));
}
function zeigen(m) { auswahl.value = m.key; zeichnung.value?.zeigen(m); }

const BADGE = { ok: 'bg-ok/15 text-ok', nok: 'bg-accent-soft text-accent', offen: 'bg-surface2 text-mute' };
const ERG = { 'i.O.': 'ok', 'n.i.O.': 'nok', offen: 'offen' };
onMounted(() => { laden(); if (!qs.geladen) qs.laden(); });
onBeforeUnmount(() => { if (Object.keys(ausstehend).length) { clearTimeout(timer); sichern(); } });
watch(() => route.params.id, laden);
</script>

<template>
  <div v-if="!lauf" class="grid h-64 place-items-center text-sm text-mute"><span class="flex items-center gap-2"><Loader :size="16" class="animate-spin" /> Lädt …</span></div>
  <div v-else class="flex h-[calc(100vh-7.5rem)] min-h-[520px] flex-col gap-3">
    <!-- Kopf -->
    <div class="flex flex-wrap items-center gap-2">
      <RouterLink :to="`/fertigung/${lauf.fbId}`" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Zum Fertigungsbauteil"><ArrowLeft :size="18" /></RouterLink>
      <div class="mr-auto min-w-0">
        <h1 class="text-lg font-semibold">Prüflauf {{ lauf.id }}<span v-if="lauf.fassung > 1" class="font-normal text-mute"> · Fassung {{ lauf.fassung }}</span></h1>
        <p class="text-xs text-mute">{{ lauf.teilenummer }} {{ lauf.name }}<template v-if="lauf.revision"> · Rev. {{ lauf.revision }}</template> · {{ lauf.kundeName }} · Auftrag {{ lauf.auftragId }} · {{ lauf.menge }} Stk · ISO 2768-{{ lauf.allgKlasse }}</p>
        <p v-if="lauf.material" class="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs">
          <span><span class="text-mute">Bestellnr.:</span> {{ lauf.material.bestellnr || '—' }}</span>
          <span><span class="text-mute">Einkäufer:</span> {{ lauf.material.einkaeufer || '—' }}</span>
          <span><span class="text-mute">Werkstoff:</span> {{ lauf.material.werkstoff || '—' }}<template v-if="lauf.material.rohteil"> · {{ lauf.material.rohteil }}</template></span>
          <span><span class="text-mute">Charge:</span>
            <template v-for="(c, i) in lauf.material.chargen" :key="c.id"><template v-if="i">; </template>
              <RouterLink :to="{ path: '/lager', query: { gruppe: 'roh', suche: c.interneNr } }" class="font-medium text-accent hover:underline" :title="c.lieferant ? `Lieferant ${c.lieferant}` : ''">{{ c.interneNr }}</RouterLink><template v-if="c.chargennr"> (Charge {{ c.chargennr }})</template>
              <a v-if="c.zeugnisDatei" :href="c.zeugnisDatei" target="_blank" rel="noopener" class="ml-1 text-accent hover:underline">Zeugnis {{ c.zeugnis }}</a><span v-else-if="c.zeugnis" class="ml-1 text-mute">{{ c.zeugnis }}</span>
            </template>
            <span v-if="!lauf.material.chargen.length" class="text-warn">in der Fertigung noch keine gewählt</span>
          </span>
        </p>
      </div>
      <span v-if="offen" class="text-xs" :class="speichern === 'fehler' ? 'text-accent' : 'text-mute'"><Loader v-if="speichern === 'laeuft'" :size="12" class="mr-1 inline animate-spin" />{{ speichern === 'laeuft' ? 'speichert …' : speichern === 'ok' ? 'gespeichert' : speichern === 'fehler' ? 'nicht gespeichert' : '' }}</span>
      <span class="rounded-full px-3 py-1 text-sm font-semibold" :class="BADGE[offen ? ergebnis : ERG[lauf.ergebnis]]">{{ offen ? STATUS_TEXT[ergebnis] : lauf.ergebnis }}<template v-if="offen && fehlend"> · {{ fehlend }} fehlen</template></span>
      <span v-if="!offen" class="inline-flex items-center gap-1.5 rounded-full bg-surface2 px-3 py-1 text-sm text-mute"><Lock :size="13" /> {{ lauf.status }} {{ lauf.abgeschlossenAm.slice(0, 10) }}</span>
      <button v-if="offen && lauf.planStatus !== 'Freigegeben'" class="btn" disabled title="Der Prüfplan wurde geändert"><AlertTriangle :size="15" class="text-warn" /> Plan nicht freigegeben</button>
      <button v-if="offen && lauf.berichtErlaubt !== false" class="btn btn-primary" :disabled="!!arbeitet" @click="abschliessen"><Check :size="15" /> Abschließen</button>
      <span v-else-if="offen" class="inline-flex items-center gap-1.5 rounded-full bg-surface2 px-3 py-1 text-xs text-mute" title="Der Prüfbericht enthält die Originalzeichnung des Kunden. Das Recht „Prüfbericht mit Original“ vergibt der Chef in der Benutzerverwaltung."><Lock :size="13" /> Abschließen und Bericht: Büro bzw. Recht „Prüfbericht mit Original“</span>
    </div>

    <!-- Angaben und Ausgaben -->
    <div class="card flex flex-wrap items-end gap-3 px-4 py-3">
      <label class="block"><span class="label mb-1 block">Art</span>
        <select :value="lauf.art" class="field !w-auto" :disabled="!offen" @change="kopf('art', $event.target.value)"><option>Endprüfung</option><option>Erstmuster</option><option>Zwischenprüfung</option></select>
      </label>
      <label class="block w-48"><span class="label mb-1 block">Prüfer</span><input :value="lauf.pruefer" class="field" maxlength="140" :readonly="!offen" @change="kopf('pruefer', $event.target.value)" /></label>
      <div class="w-44"><span class="label mb-1 block">Datum</span><DatumFeld :model-value="lauf.datum" :disabled="!offen" @update:model-value="(v) => offen && kopf('datum', v)" /></div>
      <Toggle :model-value="lauf.stichprobe" klein label="Stichprobe" :disabled="!offen" @update:model-value="(v) => offen && kopf('stichprobe', v)" />
      <label class="block min-w-[220px] flex-1"><span class="label mb-1 block">Bemerkung (steht im Bericht)</span><input :value="lauf.bemerkung" class="field" maxlength="2000" :readonly="!offen" @change="kopf('bemerkung', $event.target.value)" /></label>
      <div class="flex flex-wrap gap-1.5">
        <template v-if="lauf.berichtErlaubt !== false">
        <button class="btn !px-2.5" :disabled="!!arbeitet" title="Prüfbericht ansehen" @click="ausgabe('pdf', true)"><FileText :size="15" /> Bericht</button>
        <button class="btn !px-2.5" :disabled="!!arbeitet" title="Zeichnung mit Balloons (PDF)" @click="ausgabe('zeichnung')"><FileDown :size="15" /></button>
        </template>
        <button class="btn !px-2.5" :disabled="!!arbeitet" title="Messwerte als Excel" @click="ausgabe('xlsx')"><FileSpreadsheet :size="15" /></button>
        <button class="btn !px-2.5" :disabled="!!arbeitet" title="Messwerte als CSV (Semikolon, Dezimalkomma)" @click="ausgabe('csv')"><Sheet :size="15" /></button>
        <button v-if="lauf.berichtErlaubt !== false" class="btn !px-2.5" :disabled="!!arbeitet" title="Alles als ZIP (Bericht, Zeichnung, Excel, CSV)" @click="ausgabe('zip')"><Archive :size="15" /></button>
        <button v-if="!offen && lauf.berichtErlaubt !== false" class="btn !px-2.5" title="Prüfbericht per Mail schicken" @click="mailOffen = true"><Mail :size="15" /> Mail</button>
        <button v-if="lauf.status === 'Abgeschlossen'" class="btn !px-2.5" title="Neue Fassung zum Ändern" @click="neueFassung"><CopyPlus :size="15" /> Neue Fassung</button>
        <button v-if="offen" class="btn !px-2.5 hover:text-accent" title="Prüflauf löschen" @click="loeschen"><Trash2 :size="15" /></button>
        <Loader v-if="arbeitet" :size="16" class="self-center animate-spin text-mute" />
      </div>
    </div>

    <div class="flex min-h-0 flex-1">
      <template v-if="zeichnungAn">
        <div class="card hidden min-h-0 min-w-0 overflow-hidden xl:block" :style="{ width: `${breite}%` }">
          <PlanZeichnung ref="zeichnung" :url="lauf.zeichnung" :merkmale="lauf.merkmale" :stil="lauf.stil" :auswahl="auswahl" :farben="farben" modus="ansicht" @waehlen="waehlen" />
        </div>
        <!-- Griff zum Verteilen der Breite zwischen Zeichnung und Tabelle -->
        <div ref="teiler" class="group hidden w-3 shrink-0 cursor-col-resize touch-none place-items-center xl:grid" title="Ziehen: Zeichnung größer oder kleiner" @pointerdown="ziehen" @dblclick="breite = 40">
          <span class="h-12 w-1 rounded-full bg-line group-hover:bg-accent" />
        </div>
      </template>
      <div class="card min-h-0 min-w-0 flex-1 overflow-auto">
        <table class="w-full border-collapse text-sm">
          <thead class="sticky top-0 z-10 bg-surface">
            <tr class="border-b border-line text-left text-xs text-mute">
              <th class="px-2 py-2"><button class="hidden h-6 w-6 place-items-center rounded hover:bg-surface2 xl:grid" :title="zeichnungAn ? 'Zeichnung ausblenden' : 'Zeichnung zeigen'" @click="zeichnungAn = !zeichnungAn"><PanelLeftClose v-if="zeichnungAn" :size="14" /><PanelLeftOpen v-else :size="14" /></button></th>
              <th class="px-2 py-2 font-medium">Merkmal</th>
              <th class="px-2 py-2 font-medium">Toleranz · Grenzen</th>
              <th class="px-2 py-2 font-medium">Prüfmittel</th>
              <th v-for="(sp, s) in lauf.spalten" :key="s" class="min-w-[96px] px-1 py-2 font-medium">
                <input v-if="offen" :value="sp" class="field !py-0.5 text-xs" maxlength="40" title="Spaltenname (z. B. Seriennummer)" @change="spalteName(s, $event.target.value)" />
                <span v-else>{{ sp }}</span>
              </th>
              <th class="px-2 py-2 font-medium">
                <span v-if="offen" class="flex gap-1"><button class="grid h-6 w-6 place-items-center rounded border border-line hover:bg-surface2" title="Spalte hinzufügen" @click="spalteDazu"><Plus :size="13" /></button><button class="grid h-6 w-6 place-items-center rounded border border-line hover:bg-surface2" title="Letzte Spalte entfernen" @click="spalteWeg"><Minus :size="13" /></button></span>
                <span v-else>Ergebnis</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in lauf.merkmale" :key="m.key" :data-merkmal="m.key" class="border-b border-line align-top" :class="auswahl === m.key ? 'bg-accent-soft/40' : ''">
              <td class="px-2 py-2"><button class="grid h-7 min-w-7 place-items-center rounded-full border-2 px-1 text-xs font-bold" :class="zeilenStatus(m) === 'nok' ? 'border-accent text-accent' : zeilenStatus(m) === 'ok' ? 'border-ok text-ok' : 'border-line text-mute'" title="In der Zeichnung zeigen" @click="zeigen(m)">{{ m.nr }}</button></td>
              <td class="max-w-[220px] px-2 py-2">
                <div class="[overflow-wrap:anywhere]">{{ m.bezeichnung || '—' }}</div>
                <div class="text-xs text-mute">{{ m.nennText || m.nenn }}</div>
                <img v-if="m.ausschnitt" :src="m.ausschnitt" alt="" class="mt-1 h-8 max-w-[140px] rounded border border-line bg-white object-contain" />
                <div v-if="m.hinweis" class="mt-1 text-xs text-warn">{{ m.hinweis }}</div>
              </td>
              <td class="px-2 py-2 text-xs"><div>{{ m.toleranzText || toleranzText(m, lauf.allgKlasse) }}</div><div class="tabular-nums text-mute">{{ grenzenText(m, lauf.allgKlasse) }}</div></td>
              <td class="px-2 py-2">
                <select v-if="offen" :value="lauf.pruefmittel[m.key] || ''" class="field !w-44 !py-1 text-xs" @change="pmSetzen(m, $event.target.value)">
                  <option value="">–</option>
                  <optgroup v-if="lauf.vorschlaege[m.key]" label="Passend"><option v-for="p in lauf.vorschlaege[m.key]" :key="p.id" :value="p.id">{{ p.text }}{{ p.faellig ? ' (Prüfung fällig!)' : '' }}</option></optgroup>
                  <optgroup label="Alle Prüfmittel"><option v-for="p in allePm" :key="p.id" :value="p.id">{{ p.art }} {{ p.mass }}{{ p.inventarnr ? ` (${p.inventarnr})` : '' }}</option></optgroup>
                </select>
                <span v-else class="text-xs">{{ pmInfo(m)?.text || '—' }}</span>
                <div v-if="pmInfo(m)?.faellig || (pmInfo(m) && pmInfo(m).status !== 'Aktiv')" class="mt-1 flex items-center gap-1 text-xs text-warn"><AlertTriangle :size="11" /> {{ pmInfo(m).faellig ? 'Prüfung fällig' : pmInfo(m).status }}</div>
              </td>
              <td v-for="(_sp, s) in lauf.spalten" :key="s" class="px-1 py-1.5" :data-spalte="s">
                <div v-if="m.pruefung === 'lehre'" class="flex gap-1">
                  <button class="grid h-8 flex-1 place-items-center rounded-lg border text-xs font-semibold" :class="zelle(m, s).g === 'i.O.' ? 'border-ok bg-ok/15 text-ok' : 'border-line text-mute hover:bg-surface2'" :disabled="!offen" title="Lehre gut" @click="aendern(m, s, 'g', zelle(m, s).g === 'i.O.' ? '' : 'i.O.')"><Check :size="14" /></button>
                  <button class="grid h-8 flex-1 place-items-center rounded-lg border text-xs font-semibold" :class="zelle(m, s).g === 'n.i.O.' ? 'border-accent bg-accent-soft text-accent' : 'border-line text-mute hover:bg-surface2'" :disabled="!offen" title="Ausschuss" @click="aendern(m, s, 'g', zelle(m, s).g === 'n.i.O.' ? '' : 'n.i.O.')"><X :size="14" /></button>
                </div>
                <ZahlEingabe v-else :model-value="zelle(m, s).w" :readonly="!offen" :status="zStatus(m, s)" feld-klasse="!py-1 text-right" @update:model-value="(v) => aendern(m, s, 'w', v)" @enter="(e) => weiter(e, s)" @blur="Object.keys(ausstehend).length && planen(true)" />
                <div v-if="zStatus(m, s) !== 'offen'" class="mt-0.5 text-right text-[11px] font-semibold" :class="zStatus(m, s) === 'nok' ? 'text-accent' : 'text-ok'">{{ STATUS_TEXT[zStatus(m, s)] }}</div>
              </td>
              <td class="px-2 py-2"><span class="rounded-full px-2 py-0.5 text-xs font-semibold" :class="BADGE[zeilenStatus(m)]">{{ STATUS_TEXT[zeilenStatus(m)] }}</span></td>
            </tr>
          </tbody>
          <tfoot v-if="lauf.merkmale.length" class="sticky bottom-0 bg-surface">
            <tr class="border-t-2 border-line text-xs">
              <td colspan="4" class="px-2 py-2 text-right font-medium text-mute">Ergebnis je Teil</td>
              <td v-for="(_sp, s) in lauf.spalten" :key="s" class="px-1 py-2 text-center">
                <span class="inline-block rounded-full px-2.5 py-0.5 font-semibold" :class="BADGE[teilStatus(s)]">{{ STATUS_TEXT[teilStatus(s)] }}</span>
              </td>
              <td class="px-2 py-2"><span class="rounded-full px-2 py-0.5 font-semibold" :class="BADGE[ergebnis]">{{ STATUS_TEXT[ergebnis] }}</span></td>
            </tr>
          </tfoot>
        </table>
        <p v-if="!lauf.merkmale.length" class="px-4 py-8 text-center text-sm text-mute"><ImageIcon :size="16" class="mr-1 inline" /> Der Prüfplan hat keine Merkmale.</p>
      </div>
    </div>
    <PruefberichtMail v-if="mailOffen" :lauf="lauf" @schliessen="mailOffen = false" />
  </div>
</template>
