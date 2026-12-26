<script setup>
import FilterLeiste from '../components/FilterLeiste.vue';
import ListenTabelle from '../components/ListenTabelle.vue';
import { ref, computed, onMounted, watch } from 'vue';
import { useRoute } from 'vue-router';
import { fehltAnAdresse, ohneERechnung } from '../lib/rechnungsadresse.js';
import { Plus, Search, Building2, Trash2, MapPin, UserRound, Phone, X, ShieldCheck, FileScan, Landmark, ClipboardCheck, ChevronDown, Mail, TriangleAlert } from '@lucide/vue';
import KundeSchwaerzen from '../components/KundeSchwaerzen.vue';
import { ZEUGNISSE, zeugnisKurz } from '../lib/werkstoffbaum.js';
import { useWerkstoff } from '../stores/werkstoff.js';
import StammNav from '../components/StammNav.vue';
import StammDialog from '../components/StammDialog.vue';
import Toggle from '../components/Toggle.vue';
import AngelerntAnzeige from '../components/AngelerntAnzeige.vue';
import KundeErkennung from '../components/KundeErkennung.vue';
import { useStammdaten } from '../stores/stammdaten.js';
import { useFirma } from '../stores/firma.js';
import MailFeld from '../components/MailFeld.vue';

const firma = useFirma();

const store = useStammdaten();
const ws = useWerkstoff();
const pruefungUmschalten = (k, p) => { const l = k.materialPruefungen ?? []; k.materialPruefungen = l.includes(p) ? l.filter((x) => x !== p) : [...l, p]; };
onMounted(() => store.laden('kunde'));

const suche = ref('');
const inaktive = ref(false);
const liste = computed(() => store.listen.kunde ?? []);
const ort = (k) => { const a = k.adressen.find((x) => x.standard) ?? k.adressen[0]; return a ? [a.plz, a.ort].filter(Boolean).join(' ') : ''; };
const kontakt = (k) => { const c = k.kontakte.find((x) => x.rechnungskontakt) ?? k.kontakte[0]; return c ? [c.vorname, c.nachname].filter(Boolean).join(' ') : ''; };
// Filter (anpassbar, siehe FilterLeiste): erst die Schnellfilter oben, dann die gespeicherten/angehefteten Filter
const zeilen = ref([]);
const beschriftungen = {'name': 'Name', 'kuerzel': 'Kürzel', 'aktiv': 'Aktiv', 'adressen.ort': 'Ort', 'adressen.plz': 'PLZ', 'adressen.land': 'Land', 'kontakte.nachname': 'Ansprechpartner', 'zahlungszielTage': 'Zahlungsziel (Tage)'};
const vorgefiltert = computed(() => {
  const q = suche.value.trim().toLowerCase();
  return liste.value.filter((k) => (inaktive.value || k.aktiv) && (!q || `${k.name} ${k.kuerzel} ${k.id} ${ort(k)} ${kontakt(k)} ${k.ustId}`.toLowerCase().includes(q)));
});

const adresseFehlt = (x) => { const f = fehltAnAdresse(x); return ohneERechnung(x) ? `Keine E-Rechnung möglich: ${f.join(', ')} fehlt` : ''; };
const SPALTEN = [
  { key: 'name', label: 'Name', minBreite: '200px' }, { key: 'kuerzel', label: 'Kürzel' }, { key: 'ort', label: 'Ort', wert: ort },
  { key: 'kontakt', label: 'Ansprechpartner', wert: kontakt, filter: (k) => k.kontakte.map((c) => [c.vorname, c.nachname].filter(Boolean).join(' ')) }, { key: 'id', label: 'Nummer', einzeilig: true },
];

const leerAdresse = () => ({ typ: 'Rechnung und Lieferung', strasse: '', plz: '', ort: '', land: '', standard: false });
const TELEFON_ARTEN = ['Arbeit', 'Mobil', 'Zentrale', 'Fax', 'Privat', 'Sonstige'];
const leerKontakt = (bereich = 'Einkauf') => ({ anrede: '', vorname: '', nachname: '', email: '', telefon: '', telefonnummern: [{ art: 'Arbeit', nummer: '' }], rechnungskontakt: false, bereich, abteilung: '' });
// Bereiche der Ansprechpartner: feste für jeden Kunden, eigene je Kunde dazu (Reiter)
const STANDARD_BEREICHE = ['Einkauf', 'Konstruktion', 'QS'];
const leer = () => ({ id: '', name: '', kuerzel: '', aktiv: true, ustId: '', steuernummer: '', zahlungsbedingung: '', leitwegId: '', lieferantennr: '', zahlungszielTage: 0, bankIban: '', bestellPraefix: '', rechnungEmail: '', materialZeugnis: '', materialPruefungen: [], pruefbericht: '', pruefumfang: '', pruefberichtHinweis: '', telefonnummern: [], adressen: [leerAdresse()], kontakte: [leerKontakt()], kontaktBereiche: [] });

const k = ref(null);
const schwaerzen = ref(null); // Reiter „Zeichnungen“: speichert beim Speichern des Kunden mit
const erkennung = ref(null);
const speichert = ref(false);
const neu = computed(() => !k.value?.id);
const darf = computed(() => store.darf('kunde'));
// Reiter der Kundenmaske
const tab = ref('allgemein');
const TABS = [
  { id: 'allgemein', label: 'Allgemein', icon: Landmark },
  { id: 'adressen', label: 'Adressen', icon: MapPin, anzahl: () => k.value?.adressen.length },
  { id: 'kontakte', label: 'Ansprechpartner', icon: UserRound, anzahl: () => k.value?.kontakte.length },
  { id: 'material', label: 'Material-Vorgaben', icon: ShieldCheck },
  { id: 'qualitaet', label: 'Qualität / Prüfberichte', icon: ClipboardCheck },
  { id: 'zeichnungen', label: 'Zeichnungen: Schwärzen & Erkennung', icon: FileScan, nurGespeichert: true },
];
function oeffnen(x) {
  tab.value = 'allgemein';
  k.value = x ? JSON.parse(JSON.stringify(x)) : leer();
  k.value.telefonnummern ??= [];
  k.value.kontaktBereiche ??= [];
  for (const c of k.value.kontakte) {
    c.telefonnummern ??= c.telefon ? [{ art: 'Arbeit', nummer: c.telefon }] : [];
    c.bereich ||= 'Einkauf';
    c.abteilung ??= '';
  }
  bereichAktiv.value = 'Einkauf';
  offen.value = new Set(k.value.id ? [] : k.value.kontakte);
}

// Sprung aus der Rechnung: ?kunde=…&reiter=adressen öffnet den Kunden gleich
const route = useRoute();
watch(() => [route.query.kunde, liste.value.length], ([id]) => {
  const x = id && !k.value && liste.value.find((y) => y.id === id);
  if (!x) return;
  oeffnen(x);
  if (TABS.some((t) => t.id === route.query.reiter)) tab.value = route.query.reiter;
}, { immediate: true });

// ---- Ansprechpartner nach Bereich: Reiter je Bereich, in der Liste zuerst nur Namen, aufklappbar
const bereichAktiv = ref('Einkauf');
const offen = ref(new Set());
const bereiche = computed(() => {
  const alle = [...STANDARD_BEREICHE, ...(k.value?.kontaktBereiche ?? []), ...(k.value?.kontakte ?? []).map((c) => c.bereich)];
  return alle.filter((b, i) => b && alle.findIndex((x) => x.toLowerCase() === b.toLowerCase()) === i);
});
const imBereich = computed(() => (k.value?.kontakte ?? []).map((c, i) => ({ c, i })).filter(({ c }) => (c.bereich || 'Einkauf') === bereichAktiv.value));
const anzahlIn = (b) => (k.value?.kontakte ?? []).filter((c) => (c.bereich || 'Einkauf') === b).length;
const kontaktName = (c) => [c.anrede, c.vorname, c.nachname].filter(Boolean).join(' ') || c.email || 'Neuer Ansprechpartner';
function umschalten(c) {
  const s = new Set(offen.value);
  if (s.has(c)) s.delete(c); else s.add(c);
  offen.value = s;
}
function kontaktDazu() {
  const c = leerKontakt(bereichAktiv.value);
  k.value.kontakte.push(c);
  offen.value = new Set([...offen.value, k.value.kontakte.at(-1)]);
}
const neuerBereich = ref(null); // Eingabe für einen eigenen Bereich
function bereichAnlegen() {
  const t = (neuerBereich.value ?? '').trim();
  neuerBereich.value = null;
  if (!t) return;
  const da = bereiche.value.find((b) => b.toLowerCase() === t.toLowerCase());
  if (!da) k.value.kontaktBereiche.push(t);
  bereichAktiv.value = da ?? t;
}
function bereichEntfernen(b) {
  k.value.kontaktBereiche = k.value.kontaktBereiche.filter((x) => x !== b);
  if (bereichAktiv.value === b) bereichAktiv.value = 'Einkauf';
}
// neue Nummer: die erste Art, die noch fehlt (Arbeit, dann Mobil …)
function nummerDazu(liste, start = 'Arbeit') {
  const frei = TELEFON_ARTEN.slice(TELEFON_ARTEN.indexOf(start)).concat(TELEFON_ARTEN).find((a) => !liste.some((n) => n.art === a));
  liste.push({ art: frei ?? 'Sonstige', nummer: '' });
}
function standardAdresse(i) { k.value.adressen.forEach((a, j) => { a.standard = j === i; }); }
function rechnungsKontakt(i) { k.value.kontakte.forEach((c, j) => { c.rechnungskontakt = j === i && !c.rechnungskontakt; }); }
async function speichern() {
  speichert.value = true;
  if (schwaerzen.value && !(await schwaerzen.value.speichernWennGeaendert())) { speichert.value = false; return; }
  if (erkennung.value && !(await erkennung.value.speichernWennGeaendert())) { speichert.value = false; return; }
  const rec = await store.speichern('kunde', k.value);
  speichert.value = false;
  if (rec) k.value = null;
}
async function loeschen() { if (await store.loeschen('kunde', k.value.id)) k.value = null; }
</script>

<template>
  <div class="mx-auto max-w-[1800px]">
    <StammNav />
    <div class="mb-4 flex flex-wrap items-center gap-3">
      <p class="mr-auto text-sm text-mute">Firmen, für die Angebote, Aufträge und Rechnungen entstehen.</p>
      <label class="relative">
        <Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
        <input v-model="suche" class="field !w-60 !pl-9" placeholder="Kunde suchen …" />
      </label>
      <Toggle v-model="inaktive" klein label="Inaktive anzeigen" />
      <button v-if="darf" class="btn btn-primary" @click="oeffnen()"><Plus :size="16" /> Neuer Kunde</button>
    </div>

    <FilterLeiste v-model="zeilen" class="mb-4" :liste="vorgefiltert" modul="kunden" :beschriftungen="beschriftungen" :standard-angeheftet="[]" />
    <ListenTabelle :spalten="SPALTEN" :zeilen="zeilen" modul="kunden" min-breite="760px" @oeffnen="oeffnen">
      <template #name="{ x }"><span class="flex items-center gap-2.5 py-1 font-medium"><Building2 :size="16" class="shrink-0 text-mute" /><span class="[overflow-wrap:anywhere]">{{ x.name }}</span><span v-if="!x.aktiv" class="rounded-full bg-surface2 px-2 py-0.5 text-[10px] font-normal text-mute">inaktiv</span></span></template>
      <template #ort="{ x }"><span v-if="x.aktiv && adresseFehlt(x)" class="inline-flex items-start gap-1 text-xs text-warn"><TriangleAlert :size="13" class="mt-0.5 shrink-0" /> {{ adresseFehlt(x) }}</span><span v-else>{{ ort(x) }}</span></template>
      <template #id="{ x }"><span class="tnum">{{ x.id }}</span></template>
      <template #leer><p class="px-6 py-12 text-center text-sm text-mute">{{ store.listen.kunde === null ? 'Lädt …' : liste.length ? 'Keine Treffer.' : 'Noch keine Kunden.' }}</p></template>
    </ListenTabelle>

    <StammDialog v-if="k" :titel="neu ? 'Neuer Kunde' : k.name" :untertitel="neu ? '' : k.id" breite="1180px" :neu="neu" :schreibgeschuetzt="!darf" :speichert="speichert" :gueltig="!!k.name.trim()" @schliessen="k = null" @speichern="speichern" @loeschen="loeschen">
      <nav class="-mt-1 flex flex-wrap gap-1 border-b border-line pb-2" role="tablist">
        <button v-for="t in TABS" :key="t.id" type="button" role="tab" :aria-selected="tab === t.id" class="flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition disabled:opacity-40"
          :class="tab === t.id ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:bg-surface2 hover:text-ink'" :disabled="t.nurGespeichert && neu" :title="t.nurGespeichert && neu ? 'Erst den Kunden speichern' : ''" @click="tab = t.id">
          <component :is="t.icon" :size="14" /> {{ t.label }}<span v-if="t.anzahl?.()" class="rounded-full bg-surface2 px-1.5 text-[10px] tnum">{{ t.anzahl() }}</span>
        </button>
      </nav>
      <button v-if="ohneERechnung(k) && tab !== 'adressen'" type="button" class="flex w-full items-start gap-2 rounded-xl bg-warn/10 px-3 py-2 text-left text-xs text-warn" @click="tab = 'adressen'"><TriangleAlert :size="14" class="mt-0.5 shrink-0" /><span>In der Rechnungsadresse fehlt: {{ fehltAnAdresse(k).join(', ') }}. Ohne PLZ und Ort kann CNC One für diesen Kunden keine E-Rechnung erzeugen. <span class="underline">Jetzt eintragen</span></span></button>
      <div class="min-h-[58vh] space-y-5">
      <template v-if="tab === 'allgemein'">
      <div class="grid gap-3 sm:grid-cols-[1fr_140px]">
        <label class="block"><span class="label mb-1 block">Name der Firma</span><input v-model="k.name" class="field" autofocus /></label>
        <label class="block"><span class="label mb-1 block">Kürzel</span><input v-model="k.kuerzel" class="field" placeholder="z. B. MUM" /></label>
      </div>
      <div class="grid gap-3 sm:grid-cols-2">
        <label class="block"><span class="label mb-1 block">USt-IdNr.</span><input v-model="k.ustId" class="field" placeholder="DE123456789" /></label>
        <label class="block"><span class="label mb-1 block">Steuernummer</span><input v-model="k.steuernummer" class="field" /></label>
        <label class="block"><span class="label mb-1 block">Zahlungsbedingung</span><input v-model="k.zahlungsbedingung" class="field" placeholder="z. B. 14 Tage netto" /></label>
        <label class="block"><span class="label mb-1 block">Leitweg-ID (E-Rechnung)</span><input v-model="k.leitwegId" class="field" /></label>
        <label class="block"><span class="label mb-1 block">Unsere Lieferantennummer beim Kunden</span><input v-model="k.lieferantennr" class="field" /></label>
        <label class="block"><span class="label mb-1 block">Zahlungsziel (Tage)</span><input v-model.number="k.zahlungszielTage" type="number" min="0" class="field" placeholder="leer oder 0 = Standard der Firma" /></label>
        <label class="block"><span class="label mb-1 block">Überweisung auf Konto</span>
          <select v-model="k.bankIban" class="field">
            <option value="">{{ firma.firma.banken[0] ? `Standard (${firma.firma.banken[0].bezeichnung})` : 'Standard' }}</option>
            <option v-for="b in firma.firma.banken" :key="b.iban" :value="b.iban.replace(/\s/g, '')">{{ b.bezeichnung }} · {{ b.iban }}</option>
          </select>
          <span class="mt-1 block text-[11px] text-mute">Vorgabe für Rechnungen an diesen Kunden, in der Rechnung änderbar.</span>
        </label>
        <label class="block"><span class="label mb-1 block">Anfang der Bestellnummern</span><input v-model="k.bestellPraefix" class="field tnum" placeholder="z. B. 60000" />
          <span class="mt-1 block text-[11px] text-mute">Steht beim Eintragen einer Bestellnummer dieses Kunden schon im Feld.</span>
        </label>
        <label class="block"><span class="label mb-1 block">E-Mail für Rechnungen</span><MailFeld v-model="k.rechnungEmail" bevorzugt="Kunde" placeholder="z. B. rechnung@kunde.de" />
          <span class="mt-1 block text-[11px] text-mute">Rechnungen gehen per Mail hierhin, mehrere mit Komma. Leer = Rechnungskontakt.</span>
        </label>
      </div>
      <section>
        <div class="mb-2 flex items-center justify-between"><h3 class="flex items-center gap-2 text-sm font-semibold"><Phone :size="15" class="text-accent" /> Telefon der Firma</h3><button type="button" class="btn !py-1 !text-xs" @click="nummerDazu(k.telefonnummern, 'Zentrale')"><Plus :size="13" /> Nummer</button></div>
        <div class="space-y-1.5">
          <div v-for="(n, j) in k.telefonnummern" :key="j" class="grid grid-cols-[110px_1fr_28px] items-center gap-2">
            <select v-model="n.art" class="field !py-1.5 text-sm"><option v-for="a in TELEFON_ARTEN" :key="a">{{ a }}</option></select>
            <input v-model="n.nummer" class="field !py-1.5" type="tel" :placeholder="`Telefon ${n.art}`" />
            <button type="button" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:text-accent" title="Nummer entfernen" @click="k.telefonnummern.splice(j, 1)"><X :size="14" /></button>
          </div>
          <p v-if="!k.telefonnummern.length" class="text-xs text-mute">Noch keine Nummer, z. B. Zentrale oder Fax.</p>
        </div>
      </section>
      <Toggle v-model="k.aktiv" label="Aktiv (in Auswahllisten sichtbar)" />
      </template>

      <section v-if="tab === 'material'">
        <h3 class="mb-1 flex items-center gap-2 text-sm font-semibold"><ShieldCheck :size="15" class="text-accent" /> Material-Vorgaben</h3>
        <p class="mb-2 text-xs text-mute">Gilt als Mindestanforderung für jedes Rohmaterial dieses Kunden (Workbench, Auftrag, Fertigung).</p>
        <div class="flex flex-wrap items-center gap-3">
          <div class="flex gap-1 rounded-xl border border-line bg-surface2 p-1 text-xs" role="radiogroup" aria-label="Werkszeugnis">
            <button v-for="z in ZEUGNISSE" :key="z" type="button" class="rounded-lg px-3 py-1" :class="(k.materialZeugnis || '') === z ? 'bg-surface font-medium shadow-sm' : 'text-mute hover:text-ink'" @click="k.materialZeugnis = z">{{ z ? `Zeugnis ${zeugnisKurz(z)}` : 'kein Zeugnis' }}</button>
          </div>
          <button v-for="a in ws.baum.anforderungen" :key="a.name" type="button" class="rounded-full border px-2.5 py-1 text-xs transition" :class="(k.materialPruefungen ?? []).includes(a.name) ? 'border-accent bg-accent-soft text-accent' : 'border-line text-mute hover:text-ink'" @click="pruefungUmschalten(k, a.name)">{{ a.name }}</button>
        </div>
      </section>



      <section v-if="tab === 'qualitaet'">
        <h3 class="mb-1 flex items-center gap-2 text-sm font-semibold"><ClipboardCheck :size="15" class="text-accent" /> Prüfberichte</h3>
        <p class="mb-3 text-xs text-mute">Braucht dieser Kunde einen Prüfbericht (Ballons in der Zeichnung, Messwerte)? „Für jedes Fertigungsbauteil“ kennzeichnet jedes neue Fertigungsbauteil automatisch; „bei Bedarf“ schaltest du es in der Fertigung je Bauteil ein. Die offenen stehen im QS-Modul.</p>
        <div class="space-y-3">
          <div class="flex flex-wrap gap-1 rounded-xl border border-line bg-surface2 p-1 text-xs" role="radiogroup" aria-label="Prüfbericht">
            <button v-for="o in [['', 'nicht nötig'], ['Bei Bedarf', 'bei Bedarf'], ['Jedes Fertigungsbauteil', 'für jedes Fertigungsbauteil']]" :key="o[0]" type="button" class="rounded-lg px-3 py-1" :class="(k.pruefbericht || '') === o[0] ? 'bg-surface font-medium shadow-sm' : 'text-mute hover:text-ink'" @click="k.pruefbericht = o[0]">{{ o[1] }}</button>
          </div>
          <div v-if="k.pruefbericht">
            <div class="label mb-1">Wie viele Teile messen?</div>
            <div class="flex flex-wrap gap-1 rounded-xl border border-line bg-surface2 p-1 text-xs" role="radiogroup" aria-label="Prüfumfang">
              <button v-for="o in [['Jedes Stück', 'jedes Stück'], ['Erstes Stück je Los', '1 Stück je Los/Charge'], ['Stichprobe', 'Stichprobe']]" :key="o[0]" type="button" class="rounded-lg px-3 py-1" :class="k.pruefumfang === o[0] ? 'bg-surface font-medium shadow-sm' : 'text-mute hover:text-ink'" @click="k.pruefumfang = o[0]">{{ o[1] }}</button>
            </div>
          </div>
          <label v-if="k.pruefbericht" class="block"><span class="label mb-1 block">Hinweis zum Prüfbericht</span><textarea v-model="k.pruefberichtHinweis" rows="2" class="field resize-y" placeholder="z. B. Formular des Kunden, Stichprobe 5 Stück, Erstmusterprüfbericht" /></label>
        </div>
      </section>

      <section v-if="tab === 'adressen'">
        <div class="mb-2 flex items-center justify-between"><h3 class="flex items-center gap-2 text-sm font-semibold"><MapPin :size="15" class="text-accent" /> Adressen</h3><button type="button" class="btn !py-1 !text-xs" @click="k.adressen.push(leerAdresse())"><Plus :size="13" /> Adresse</button></div>
        <p v-if="ohneERechnung(k)" class="mb-2 flex items-start gap-2 rounded-xl bg-warn/10 px-3 py-2 text-xs text-warn"><TriangleAlert :size="14" class="mt-0.5 shrink-0" /> In der Rechnungsadresse fehlt: {{ fehltAnAdresse(k).join(', ') }}. Ohne PLZ und Ort gibt es keine E-Rechnung.</p>
        <div class="space-y-2">
          <div v-for="(a, i) in k.adressen" :key="i" class="rounded-xl border border-line p-3">
            <div class="grid gap-2 sm:grid-cols-[1fr_1fr]">
              <select v-model="a.typ" class="field"><option>Rechnung und Lieferung</option><option>Rechnung</option><option>Lieferung</option></select>
              <input v-model="a.strasse" class="field" placeholder="Straße und Hausnummer" />
              <div class="grid grid-cols-[90px_1fr] gap-2"><input v-model="a.plz" class="field" placeholder="PLZ" /><input v-model="a.ort" class="field" placeholder="Ort" /></div>
              <input v-model="a.land" class="field" placeholder="Land (leer = Deutschland)" />
            </div>
            <div class="mt-2 flex items-center justify-between">
              <label class="flex cursor-pointer items-center gap-2 text-xs text-mute"><input type="radio" :checked="a.standard" class="accent-[var(--accent)]" @change="standardAdresse(i)" /> Standardadresse</label>
              <button type="button" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:text-accent" title="Adresse entfernen" @click="k.adressen.splice(i, 1)"><Trash2 :size="14" /></button>
            </div>
          </div>
        </div>
      </section>

      <section v-if="tab === 'kontakte'">
        <div class="mb-3 flex flex-wrap items-center gap-1.5">
          <button v-for="b in bereiche" :key="b" type="button" class="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm transition"
            :class="bereichAktiv === b ? 'border-accent bg-accent-soft font-medium text-accent' : 'border-line text-mute hover:text-ink'" @click="bereichAktiv = b">
            {{ b }} <span class="text-xs tnum opacity-70">{{ anzahlIn(b) }}</span>
            <X v-if="!STANDARD_BEREICHE.includes(b) && !anzahlIn(b)" :size="12" class="opacity-60 hover:opacity-100" title="Bereich entfernen" @click.stop="bereichEntfernen(b)" />
          </button>
          <input v-if="neuerBereich !== null" v-model="neuerBereich" class="field !w-40 !py-1 text-sm" placeholder="z. B. Messraum" autofocus @keydown.enter.prevent="bereichAnlegen" @keydown.esc="neuerBereich = null" @blur="bereichAnlegen" />
          <button v-else type="button" class="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs text-mute hover:text-accent" title="Eigenen Bereich anlegen" @click="neuerBereich = ''"><Plus :size="13" /> Bereich</button>
          <button type="button" class="btn ml-auto !py-1 !text-xs" @click="kontaktDazu"><Plus :size="13" /> Ansprechpartner {{ bereichAktiv }}</button>
        </div>
        <p v-if="!imBereich.length" class="rounded-xl bg-surface2 px-3 py-2 text-sm text-mute">Noch kein Ansprechpartner in {{ bereichAktiv }}.</p>
        <div class="space-y-1.5">
          <div v-for="{ c, i } in imBereich" :key="i" class="rounded-xl border border-line">
            <button type="button" class="flex w-full items-center gap-2 px-3 py-2 text-left" @click="umschalten(c)">
              <ChevronDown :size="15" class="shrink-0 text-mute transition" :class="offen.has(c) ? '' : '-rotate-90'" />
              <span class="font-medium">{{ kontaktName(c) }}</span>
              <span v-if="c.abteilung && !offen.has(c)" class="text-xs text-mute">· {{ c.abteilung }}</span>
              <span v-if="c.rechnungskontakt" class="rounded-full bg-accent-soft px-2 py-0.5 text-[10px] font-medium text-accent">Rechnungskontakt</span>
              <span v-if="!offen.has(c) && c.email" class="ml-auto hidden items-center gap-1 text-xs text-mute sm:inline-flex"><Mail :size="12" /> {{ c.email }}</span>
            </button>
            <div v-if="offen.has(c)" class="border-t border-line p-3">
              <div class="grid gap-2 sm:grid-cols-[100px_1fr_1fr]">
                <select v-model="c.anrede" class="field"><option value="">–</option><option>Herr</option><option>Frau</option></select>
                <input v-model="c.vorname" class="field" placeholder="Vorname" />
                <input v-model="c.nachname" class="field" placeholder="Nachname" />
                <span class="hidden sm:block" />
                <MailFeld v-model="c.email" einzeln class="sm:col-span-2" placeholder="E-Mail" />
                <span class="hidden sm:block" />
                <label class="flex items-center gap-2 text-xs text-mute">Abteilung<input v-model="c.abteilung" class="field" placeholder="z. B. TE-3" /></label>
                <label class="flex items-center gap-2 text-xs text-mute">Bereich
                  <select v-model="c.bereich" class="field !py-1.5 text-sm"><option v-for="b in bereiche" :key="b" :value="b">{{ b }}</option></select>
                </label>
              </div>
              <div class="mt-2 space-y-1.5">
                <div v-for="(n, j) in c.telefonnummern" :key="j" class="grid grid-cols-[110px_1fr_28px] items-center gap-2">
                  <select v-model="n.art" class="field !py-1.5 text-sm"><option v-for="a in TELEFON_ARTEN" :key="a">{{ a }}</option></select>
                  <input v-model="n.nummer" class="field !py-1.5" type="tel" :placeholder="`Telefon ${n.art}`" />
                  <button type="button" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:text-accent" title="Nummer entfernen" @click="c.telefonnummern.splice(j, 1)"><X :size="14" /></button>
                </div>
                <button type="button" class="inline-flex items-center gap-1.5 text-xs text-mute hover:text-accent" @click="nummerDazu(c.telefonnummern)"><Phone :size="13" /> Nummer hinzufügen</button>
              </div>
              <div class="mt-2 flex items-center justify-between">
                <label class="flex cursor-pointer items-center gap-2 text-xs text-mute"><input type="checkbox" :checked="c.rechnungskontakt" class="accent-[var(--accent)]" @change="rechnungsKontakt(i)" /> Rechnungskontakt (Empfänger von Angeboten und Rechnungen)</label>
                <button type="button" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:text-accent" title="Ansprechpartner entfernen" @click="k.kontakte.splice(i, 1)"><Trash2 :size="14" /></button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- bleibt geladen (v-show): Änderungen gehen beim Reiterwechsel nicht verloren und werden mit gespeichert -->
      <div v-if="!neu" v-show="tab === 'zeichnungen'" class="space-y-5">
        <section>
          <h3 class="mb-2 flex items-center gap-2 text-sm font-semibold"><ShieldCheck :size="15" class="text-accent" /> Schwärzen der Zeichnungen</h3>
          <KundeSchwaerzen ref="schwaerzen" :kunde-id="k.id" :kunde-name="k.name" :darf="darf" />
        </section>
        <section class="border-t border-line pt-4">
          <h3 class="mb-2 flex items-center gap-2 text-sm font-semibold"><FileScan :size="15" class="text-accent" /> Zeichnungserkennung: welche Angabe in welches Feld</h3>
          <KundeErkennung ref="erkennung" :kunde-id="k.id" :darf="darf" />
        </section>
        <section class="border-t border-line pt-4">
          <AngelerntAnzeige :kunde="k.id" :darf="darf" />
        </section>
      </div>
      </div>
    </StammDialog>
  </div>
</template>
