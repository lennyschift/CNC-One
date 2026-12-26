<script setup>
// Eine Eingangsrechnung: links das PDF (beim Scrollen der rechten Seite bleibt es stehen), rechts daneben die Angaben in
// derselben Reihenfolge wie auf einer Rechnung: Rechnungssteller, Kopf, Positionen als Tabelle, darunter die Summen.
// Bei E-Rechnungen stammt alles aus der XML, bei PDF-Rechnungen aus dem Text (vorausgefüllt) oder von Hand.
// Kennt CNC One den Rechnungssteller noch nicht, steht sein Vorschlag als neuer Lieferant bereit.
// Prüfen setzt „sachlich und rechnerisch richtig“ mit Name und Zeit; danach nur noch die Bemerkung.
import { ref, computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ArrowLeft, Check, CheckCircle2, Banknote, XCircle, RotateCcw, Trash2, Inbox, FileCode2, AlertTriangle, Plus, Save, Building2, UserPlus, Sparkles, X } from '@lucide/vue';
import BelegPdf from '../components/BelegPdf.vue';
import StatusBadge from '../components/StatusBadge.vue';
import NumField from '../components/NumField.vue';
import { call } from '../data/api.js';
import { repo, stammdatenRoh } from '../data/repo.js';
import { eur } from '../lib/format.js';
import { useUi } from '../stores/ui.js';
import DatumFeld from '../components/DatumFeld.vue';
import MailFeld from '../components/MailFeld.vue';
import ERechnungAngaben from '../components/ERechnungAngaben.vue';

const route = useRoute();
const router = useRouter();
const ui = useUi();
const r = ref(null);
const form = ref(null);
const lieferanten = ref([]);
const speichert = ref(false);
function lieferantenLaden() { repo.lieferanten.liste().then((l) => { lieferanten.value = l; }).catch(() => {}); }
lieferantenLaden();

const FELDER = ['lieferantId', 'lieferantName', 'lieferantUstId', 'rechnungsnr', 'rechnungsdatum', 'faelligAm', 'leistungVon', 'leistungBis', 'art', 'netto', 'steuer', 'brutto', 'waehrung', 'iban', 'bestellreferenz', 'bemerkung', 'positionen'];
function setzen(x) {
  r.value = x;
  form.value = JSON.parse(JSON.stringify(Object.fromEntries(FELDER.map((k) => [k, x[k]]))));
  neuerLieferant.value = null;
}
async function laden() {
  try { setzen(await call('cnc_one.api.eingangsrechnung.detail', { id: route.params.id })); } catch (e) { ui.toast(e.message, 'warn'); }
}
watch(() => route.params.id, (id) => { if (id) laden(); }, { immediate: true });

const neu = computed(() => r.value?.status === 'Neu');
const geaendert = computed(() => r.value && JSON.stringify(form.value) !== JSON.stringify(Object.fromEntries(FELDER.map((k) => [k, r.value[k]]))));
const summePos = computed(() => Math.round((form.value?.positionen ?? []).reduce((n, p) => n + (Number(p.betrag) || 0), 0) * 100) / 100);
// Zu- und Abschläge auf die ganze Rechnung (z. B. Fracht, Rabatt) gehören zum Netto dazu
const zuAbschlaege = computed(() => Math.round((r.value?.angaben?.zuAbschlaege ?? []).reduce((n, z) => n + (Number(z.betrag) || 0), 0) * 100) / 100);
const posAbweichung = computed(() => form.value?.positionen?.length && Math.abs(summePos.value + zuAbschlaege.value - (form.value.netto || 0)) > 0.02);
const rechenfehler = computed(() => form.value && Math.abs((form.value.netto || 0) + (form.value.steuer || 0) - (form.value.brutto || 0)) > 0.02);
function steuerRechnen() { form.value.steuer = Math.round((form.value.netto || 0) * 19) / 100; form.value.brutto = Math.round(((form.value.netto || 0) + form.value.steuer) * 100) / 100; }
function nettoAusPositionen() { form.value.netto = Math.round((summePos.value + zuAbschlaege.value) * 100) / 100; steuerRechnen(); }
// Betrag einer Zeile aus Menge × Einzelpreis, wenn er noch fehlt
function betragRechnen(p) { if (Number(p.menge) && Number(p.einzelpreis)) p.betrag = Math.round(p.menge * p.einzelpreis * 100) / 100; }
function zeileDazu() { form.value.positionen.push({ bezeichnung: '', menge: 1, einheit: 'Stk', einzelpreis: 0, betrag: 0, steuersatz: 19 }); }

async function speichern() {
  speichert.value = true;
  try {
    setzen(await call('cnc_one.api.eingangsrechnung.speichern', { id: r.value.id, daten: neu.value ? form.value : { bemerkung: form.value.bemerkung } }));
    ui.toast('Gespeichert', 'ok');
    return true;
  } catch (e) {
    ui.toast(e.message, 'warn');
    return false;
  } finally {
    speichert.value = false;
  }
}
async function status(s) {
  if (geaendert.value && neu.value && !(await speichern())) return;
  try {
    setzen(await call('cnc_one.api.eingangsrechnung.status_setzen', { id: r.value.id, status: s }));
    ui.toast(s === 'Neu' ? 'Wieder geöffnet' : `Als ${s.toLowerCase()} markiert`, 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); }
}
async function neuEinlesen() {
  try {
    setzen(await call('cnc_one.api.eingangsrechnung.neu_einlesen', { id: r.value.id }));
    ui.toast('Aus dem Original neu eingelesen', 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); }
}
const loeschFrage = ref(false);
async function loeschen() {
  if (!loeschFrage.value) { loeschFrage.value = true; return; }
  try {
    await call('cnc_one.api.eingangsrechnung.loeschen', { id: r.value.id });
    ui.toast('Eingangsrechnung gelöscht (die Mail bleibt)', 'ok');
    router.push('/eingangsrechnungen');
  } catch (e) { ui.toast(e.message, 'warn'); }
}

// ---- Neuer Lieferant aus den Angaben der Rechnung
const neuerLieferant = ref(null);
const vorschlag = computed(() => {
  if (!r.value || form.value?.lieferantId) return null;
  const d = r.value.lieferantDaten ?? {};
  const name = d.name || r.value.lieferantName;
  if (!name && !d.ust_id && !d.iban) return null;
  return { name: name ?? '', strasse: d.strasse ?? '', plz: d.plz ?? '', ort: d.ort ?? '', land: d.land || 'DE', ust_id: d.ust_id || r.value.lieferantUstId || '', email: d.email ?? '', telefon: d.telefon ?? '', web: d.web ?? '', iban: d.iban || r.value.iban || '', bic: d.bic ?? '', leistung: '' };
});
// ähnlicher Name schon da? Dann eher zuordnen als neu anlegen
const aehnlich = computed(() => {
  const n = (vorschlag.value?.name ?? '').toLowerCase().replace(/\b(gmbh|ag|kg|co|ohg|ug|e\.k\.|mbh)\b|[^a-z0-9äöüß]/g, '');
  return n.length >= 4 ? lieferanten.value.filter((l) => l.name.toLowerCase().replace(/[^a-z0-9äöüß]/g, '').includes(n.slice(0, 8))).slice(0, 3) : [];
});
function neuStarten() { neuerLieferant.value = { ...vorschlag.value }; }
const legtAn = ref(false);
async function lieferantAnlegen() {
  legtAn.value = true;
  try {
    const erg = await call('cnc_one.api.eingangsrechnung.lieferant_anlegen', { id: r.value.id, daten: neuerLieferant.value });
    // neu in die Listen der Oberfläche (die Stammdaten kommen sonst erst beim nächsten Laden)
    const roh = stammdatenRoh().lieferanten ?? [];
    if (!roh.some((l) => l.id === erg.lieferant.id)) roh.push({ id: erg.lieferant.id, name: erg.lieferant.name, leistung: neuerLieferant.value?.leistung ?? '' });
    lieferanten.value = [...roh].sort((a, b) => a.name.localeCompare(b.name));
    setzen(erg.rechnung);
    ui.toast(`Lieferant ${erg.lieferant.name} angelegt und zugeordnet`, 'ok');
  } catch (e) { ui.toast(e.message, 'warn'); } finally { legtAn.value = false; }
}
const de = (iso) => (iso ? new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
</script>

<template>
  <div v-if="r && form" class="mx-auto max-w-[1800px]">
    <div class="mb-3 flex flex-wrap items-center gap-3">
      <RouterLink to="/eingangsrechnungen" class="inline-flex items-center gap-1.5 text-sm text-mute hover:text-ink"><ArrowLeft :size="15" /> Alle Eingangsrechnungen</RouterLink>
      <div class="ml-auto flex flex-wrap items-center gap-2">
        <span v-if="geaendert && neu" class="flex items-center gap-1.5 text-xs text-warn"><span class="size-1.5 rounded-full bg-warn" /> Nicht gespeichert</span>
        <button v-if="geaendert" class="btn btn-primary" :disabled="speichert" @click="speichern"><Save :size="15" /> Speichern</button>
        <button v-if="r.status === 'Neu'" class="btn" :class="geaendert ? '' : 'btn-primary'" title="Sachlich und rechnerisch richtig" @click="status('Geprüft')"><Check :size="15" /> Geprüft</button>
        <button v-if="['Neu', 'Geprüft'].includes(r.status)" class="btn" @click="status('Bezahlt')"><Banknote :size="15" /> Bezahlt</button>
        <button v-if="r.status === 'Neu'" class="btn !text-mute" @click="status('Abgelehnt')"><XCircle :size="15" /> Ablehnen</button>
        <button v-if="r.status !== 'Neu'" class="btn !text-mute" @click="status('Neu')"><RotateCcw :size="15" /> Wieder öffnen</button>
        <button v-if="r.loeschbar" class="btn !text-mute" title="Nur für falsche Dateien. Eine echte Rechnung bitte ablehnen, sie muss aufbewahrt werden." :class="loeschFrage ? '!border-accent !text-accent' : ''" @click="loeschen" @blur="loeschFrage = false"><Trash2 :size="15" /> {{ loeschFrage ? 'Keine echte Rechnung? Löschen' : 'Löschen' }}</button>
      </div>
    </div>

    <div class="grid items-start gap-5 xl:grid-cols-2">
      <!-- links: die Rechnung, wie sie kam -->
      <div class="min-w-0 xl:sticky xl:top-0 xl:max-h-[calc(100vh-7rem)] xl:overflow-y-auto xl:rounded-2xl">
        <BelegPdf v-if="r.pdf" :url="r.pdf" :name="`${r.lieferantName} ${r.rechnungsnr}.pdf`" />
        <div v-else class="card grid min-h-[300px] place-items-center p-10 text-center text-sm text-mute">
          <div><FileCode2 :size="30" class="mx-auto mb-2 text-accent" />Reine E-Rechnung (XRechnung) ohne PDF.<br>Die Angaben rechts stammen aus der XML.
            <a v-if="r.xml" :href="r.xml" target="_blank" rel="noopener" class="mt-3 block text-accent hover:underline">XML öffnen</a></div>
        </div>
      </div>

      <!-- rechts: die Angaben in der Reihenfolge der Rechnung -->
      <div class="min-w-0 space-y-4">
        <section class="card p-5">
          <div class="flex flex-wrap items-center gap-2">
            <h2 class="font-semibold tnum">{{ r.id }}</h2>
            <span class="rounded-full bg-surface2 px-2 py-0.5 text-xs text-mute">{{ r.format }}</span>
            <StatusBadge :status="r.status" />
            <RouterLink v-if="r.mailId" :to="`/posteingang/${r.mailId}`" class="ml-auto inline-flex items-center gap-1.5 rounded-full bg-surface2 px-2.5 py-1 text-xs hover:text-accent"><Inbox :size="13" class="text-accent" /> Aus der Mail</RouterLink>
            <a v-if="r.xml" :href="r.xml" target="_blank" rel="noopener" class="inline-flex items-center gap-1.5 rounded-full bg-surface2 px-2.5 py-1 text-xs hover:text-accent" :class="r.mailId ? '' : 'ml-auto'"><FileCode2 :size="13" class="text-accent" /> XML</a>
          </div>
          <div v-if="r.hinweise.length" class="mt-3 space-y-1 rounded-xl bg-warn/10 px-3 py-2 text-xs text-warn">
            <div v-for="h in r.hinweise" :key="h" class="flex gap-1.5"><AlertTriangle :size="13" class="mt-0.5 shrink-0" /> {{ h }}</div>
          </div>
          <p v-if="r.geprueftVon" class="mt-3 flex items-center gap-1.5 text-xs text-ok"><CheckCircle2 :size="13" /> geprüft von {{ r.geprueftVon }} am {{ de(r.geprueftAm) }}</p>

          <!-- Rechnungssteller -->
          <fieldset :disabled="!neu" class="m-0 mt-4 min-w-0 border-0 p-0">
            <span class="label mb-1 flex items-center gap-1.5"><Building2 :size="12" /> Rechnungssteller</span>
            <div class="flex flex-wrap items-center gap-2">
              <select v-model="form.lieferantId" class="field min-w-0 flex-1" :class="!form.lieferantId ? '!border-warn' : ''"><option value="">– noch keiner –</option><option v-for="l in lieferanten" :key="l.id" :value="l.id">{{ l.name }}</option></select>
              <button v-if="neu && vorschlag && !neuerLieferant" type="button" class="btn" @click="neuStarten"><UserPlus :size="15" /> Als neuen Lieferanten anlegen</button>
            </div>
            <p v-if="!form.lieferantId && form.lieferantName && !neuerLieferant" class="mt-1 text-xs text-mute">Laut Rechnung: <span class="font-medium text-ink">{{ form.lieferantName }}</span>{{ form.lieferantUstId ? ` · ${form.lieferantUstId}` : '' }}<template v-if="aehnlich.length"> · schon da? <button v-for="l in aehnlich" :key="l.id" type="button" class="ml-1 text-accent hover:underline" @click="form.lieferantId = l.id">{{ l.name }}</button></template></p>
          </fieldset>

          <!-- Vorschlag: neuer Lieferant aus der Rechnung -->
          <div v-if="neuerLieferant" class="mt-3 rounded-xl border border-accent/40 bg-accent-soft/30 p-3">
            <div class="mb-2 flex items-center gap-2 text-sm font-semibold"><Sparkles :size="15" class="text-accent" /> Neuer Lieferant aus der Rechnung
              <button type="button" class="ml-auto grid h-6 w-6 place-items-center rounded-md text-mute hover:text-ink" title="Abbrechen" @click="neuerLieferant = null"><X :size="14" /></button></div>
            <div class="grid gap-2 sm:grid-cols-6">
              <label class="block sm:col-span-4"><span class="label mb-1 block">Name</span><input v-model="neuerLieferant.name" class="field" /></label>
              <label class="block sm:col-span-2"><span class="label mb-1 block">Leistung</span><input v-model="neuerLieferant.leistung" class="field" placeholder="z. B. Härten" /></label>
              <label class="block sm:col-span-3"><span class="label mb-1 block">Straße</span><input v-model="neuerLieferant.strasse" class="field" /></label>
              <label class="block"><span class="label mb-1 block">PLZ</span><input v-model="neuerLieferant.plz" class="field tnum" /></label>
              <label class="block sm:col-span-2"><span class="label mb-1 block">Ort</span><input v-model="neuerLieferant.ort" class="field" /></label>
              <label class="block sm:col-span-2"><span class="label mb-1 block">USt-IdNr.</span><input v-model="neuerLieferant.ust_id" class="field tnum" /></label>
              <label class="block sm:col-span-2"><span class="label mb-1 block">E-Mail</span><MailFeld v-model="neuerLieferant.email" einzeln bevorzugt="Lieferant" /></label>
              <label class="block sm:col-span-2"><span class="label mb-1 block">Telefon</span><input v-model="neuerLieferant.telefon" class="field tnum" /></label>
            </div>
            <p class="mt-2 text-[11px] text-mute">Aus der Rechnung gelesen, bitte prüfen. Die USt-IdNr. und die Absenderadresse der Mail ordnen künftige Rechnungen von selbst zu.</p>
            <div class="mt-2 flex justify-end"><button type="button" class="btn btn-primary" :disabled="legtAn || !neuerLieferant.name.trim()" @click="lieferantAnlegen"><UserPlus :size="15" /> Lieferant anlegen und zuordnen</button></div>
          </div>

          <!-- Kopf der Rechnung -->
          <fieldset :disabled="!neu" class="m-0 mt-4 grid min-w-0 grid-cols-2 gap-3 border-0 p-0 sm:grid-cols-3">
            <label class="block"><span class="label mb-1 block">Rechnungsnummer</span><input v-model="form.rechnungsnr" class="field tnum" :class="!form.rechnungsnr ? '!border-warn' : ''" /></label>
            <label class="block"><span class="label mb-1 block">Rechnungsdatum</span><DatumFeld v-model="form.rechnungsdatum" :class="!form.rechnungsdatum ? '!border-warn' : ''" /></label>
            <label class="block"><span class="label mb-1 block">Fällig am</span><DatumFeld v-model="form.faelligAm" /></label>
            <label class="block"><span class="label mb-1 block">Leistung von</span><DatumFeld v-model="form.leistungVon" /></label>
            <label class="block"><span class="label mb-1 block">Leistung bis (Lieferdatum)</span><DatumFeld v-model="form.leistungBis" :class="!form.leistungBis ? '!border-warn' : ''" /></label>
            <label class="block"><span class="label mb-1 block">Art</span><select v-model="form.art" class="field"><option>Rechnung</option><option>Gutschrift</option></select></label>
            <label class="block"><span class="label mb-1 block">Unsere Bestellung</span><input v-model="form.bestellreferenz" class="field tnum" /></label>
            <label class="col-span-2 block"><span class="label mb-1 block">IBAN des Lieferanten</span><input v-model="form.iban" class="field tnum" /></label>
          </fieldset>
        </section>

        <!-- Positionen und Summen wie auf der Rechnung -->
        <section class="card overflow-hidden">
          <div class="flex items-center justify-between px-5 pb-2 pt-4"><h3 class="text-sm font-semibold">Positionen</h3><span class="text-xs text-mute">{{ form.positionen.length }} {{ form.positionen.length === 1 ? 'Zeile' : 'Zeilen' }}</span></div>
          <div class="overflow-x-auto">
            <table class="w-full min-w-[640px] text-sm">
              <thead>
                <tr class="border-y border-line bg-surface2/60 text-left text-[11px] uppercase tracking-wide text-mute">
                  <th class="w-9 py-1.5 pl-5 pr-1 font-medium">Pos</th>
                  <th class="px-1 py-1.5 font-medium">Bezeichnung</th>
                  <th class="w-[84px] px-1 py-1.5 text-right font-medium">Menge</th>
                  <th class="w-[60px] px-1 py-1.5 font-medium">Einh.</th>
                  <th class="w-[108px] px-1 py-1.5 text-right font-medium">Einzelpreis</th>
                  <th class="w-[60px] px-1 py-1.5 text-right font-medium">USt %</th>
                  <th class="w-[118px] px-1 py-1.5 text-right font-medium">Betrag € netto</th>
                  <th class="w-9 pr-3" />
                </tr>
              </thead>
              <tbody :class="!neu ? 'pointer-events-none' : ''">
                <tr v-for="(p, i) in form.positionen" :key="i" class="zeile border-b border-line/70 align-middle">
                  <td class="py-1 pl-5 pr-1 text-xs text-mute tnum">{{ i + 1 }}</td>
                  <td class="px-1 py-1"><textarea v-model="p.bezeichnung" rows="1" class="zelle block w-full resize-none [field-sizing:content] [overflow-wrap:anywhere]" :disabled="!neu" @keydown.enter.prevent /><div v-if="p.artikelnr || p.beschreibung" class="whitespace-pre-line px-1.5 pb-1 text-xs text-mute [overflow-wrap:anywhere]"><span v-if="p.artikelnr" class="tnum">Art.-Nr. {{ p.artikelnr }}{{ p.beschreibung ? '\n' : '' }}</span>{{ p.beschreibung }}</div></td>
                  <td class="px-1 py-1"><NumField v-model="p.menge" :decimals="3" :min="-1e9" class="zahl" @update:model-value="betragRechnen(p)" /></td>
                  <td class="px-1 py-1"><input v-model="p.einheit" class="zelle w-full" :disabled="!neu" /></td>
                  <td class="px-1 py-1"><NumField v-model="p.einzelpreis" :decimals="4" :min="-1e9" class="zahl" @update:model-value="betragRechnen(p)" /></td>
                  <td class="px-1 py-1"><NumField v-model="p.steuersatz" :decimals="0" class="zahl" /></td>
                  <td class="px-1 py-1"><NumField v-model="p.betrag" :min="-1e9" class="zahl font-medium" /></td>
                  <td class="pr-3 text-right"><button v-if="neu" type="button" class="text-mute opacity-0 transition hover:text-accent [.zeile:hover_&]:opacity-100" title="Zeile entfernen" @click="form.positionen.splice(i, 1)"><Trash2 :size="14" /></button></td>
                </tr>
                <tr v-if="!form.positionen.length"><td colspan="8" class="px-5 py-4 text-center text-xs text-mute">Keine Positionen{{ r.format === 'PDF' ? ' – bei PDF-Rechnungen optional, die Summen unten reichen' : '' }}.</td></tr>
              </tbody>
            </table>
          </div>
          <div class="flex flex-wrap items-start gap-4 px-5 py-4">
            <button v-if="neu" type="button" class="inline-flex items-center gap-1 text-xs text-accent hover:underline" @click="zeileDazu"><Plus :size="12" /> Zeile</button>
            <!-- Summenblock rechts, wie unter der Rechnungstabelle -->
            <fieldset :disabled="!neu" class="m-0 ml-auto grid w-full max-w-[340px] grid-cols-[1fr_150px] items-center gap-x-3 gap-y-1.5 border-0 p-0 text-sm">
              <template v-if="form.positionen.length">
                <span class="text-mute">Summe der Positionen</span><span class="pr-2 text-right tnum" :class="posAbweichung ? 'text-warn' : 'text-mute'">{{ eur(summePos) }}</span>
                <template v-if="zuAbschlaege"><span class="text-mute">Zu- und Abschläge</span><span class="pr-2 text-right tnum text-mute">{{ eur(zuAbschlaege) }}</span></template>
              </template>
              <span class="flex items-center gap-2">Netto <button v-if="neu && posAbweichung" type="button" class="text-[11px] text-accent hover:underline" title="Netto = Summe der Positionen, USt 19 % und Brutto mitrechnen" @click="nettoAusPositionen">aus Positionen</button></span>
              <NumField v-model="form.netto" unit="€" :min="-1e9" class="zahl" />
              <span class="flex items-center gap-2">Umsatzsteuer <button v-if="neu" type="button" class="text-[11px] text-accent hover:underline" title="19 % aus Netto, Brutto mitrechnen" @click="steuerRechnen">19 %</button></span>
              <NumField v-model="form.steuer" unit="€" :min="-1e9" class="zahl" />
              <span class="border-t border-line pt-1.5 font-semibold">Brutto</span>
              <div class="border-t border-line pt-1.5"><NumField v-model="form.brutto" unit="€" :min="-1e9" class="zahl font-semibold" /></div>
              <template v-if="Math.abs(r.zahlbetrag - r.brutto) > 0.004"><span class="font-semibold">Zu zahlen</span><span class="pr-2 text-right font-semibold tnum">{{ eur(r.zahlbetrag) }}</span></template>
              <p v-if="rechenfehler" class="col-span-2 text-right text-xs text-warn">Netto + USt ergibt nicht den Bruttobetrag.</p>
              <p v-if="posAbweichung" class="col-span-2 text-right text-xs text-warn">Die Positionen ergeben {{ eur(summePos + zuAbschlaege) }}, netto steht {{ eur(form.netto) }}.</p>
            </fieldset>
          </div>
        </section>

        <ERechnungAngaben v-if="['ZUGFeRD', 'XRechnung'].includes(r.format)" :rechnung="r" @neu-einlesen="neuEinlesen" />

        <section class="card p-5">
          <label class="block"><span class="label mb-1 block">Bemerkung (intern)</span><textarea v-model="form.bemerkung" rows="2" class="field resize-y text-sm" /></label>
        </section>
      </div>
    </div>
  </div>
  <div v-else class="card mx-auto max-w-lg p-10 text-center text-sm text-mute">Wird geladen …</div>
</template>

<style scoped>
.zelle { border-radius: 0.5rem; border: 1px solid transparent; background: transparent; padding: 0.25rem 0.4rem; outline: none; }
.zelle:hover { border-color: var(--line); }
.zelle:focus { border-color: var(--accent); background: var(--surface); }
.zahl :deep(input) { text-align: right; }
.zahl :deep(.field) { padding-top: 0.25rem; padding-bottom: 0.25rem; }
</style>
