<script setup>
import { ref, computed } from 'vue';
import { useRouter } from 'vue-router';
import { MapPin, UserRound, Hash, Eye, FilePlus2, Send, Check, Loader, AlertTriangle, Inbox, Lock, ClipboardList, LogOut, Layers, ShoppingCart, FileText, Paperclip, FileSpreadsheet, MailPlus } from '@lucide/vue';
import FreieAnfrageDialog from '../components/FreieAnfrageDialog.vue';
import AnfrageMailDialog from '../components/AnfrageMailDialog.vue';
import { useBelege } from '../stores/belege.js';
import AnfrageDialog from '../components/AnfrageDialog.vue';
import MaterialAnfrageDialog from '../components/MaterialAnfrageDialog.vue';
import BauteilWahlDialog from '../components/BauteilWahlDialog.vue';
import AngebotAnfragen from '../components/AngebotAnfragen.vue';
import BestellungImportDialog from '../components/BestellungImportDialog.vue';
import AuftragDialog from '../components/AuftragDialog.vue';
import BelegLink from '../components/BelegLink.vue';
import NachgereichtDialog from '../components/NachgereichtDialog.vue';
import { useAnfragen } from '../stores/anfragen.js';
import { fremdPositionen } from '../lib/anfrage.js';
import { useUi } from '../stores/ui.js';
import AngebotsfristFeld from '../components/AngebotsfristFeld.vue';
import CustomerCombobox from '../components/CustomerCombobox.vue';
import PartList from '../components/PartList.vue';
import PartEditor from '../components/PartEditor.vue';
import AnimatedNumber from '../components/AnimatedNumber.vue';
import NumField from '../components/NumField.vue';
import Toggle from '../components/Toggle.vue';
import { repo } from '../data/repo.js';
import { eur } from '../lib/format.js';
import { useAngebot } from '../stores/angebot.js';
import WorkbenchExportDialog from '../components/WorkbenchExportDialog.vue';
import { onMounted } from 'vue';

const a = useAngebot();
const anfragenStore = useAnfragen();
const ui = useUi();
const router = useRouter();

// Der Entwurf wird laufend gespeichert. Der Knopf speichert sofort und öffnet die Ansicht des Angebots.
async function ansehen() {
  if (!kunde.value) { ui.toast('Bitte zuerst einen Kunden wählen', 'warn'); return; }
  if (!a.teile.length) { ui.toast('Das Angebot enthält noch kein Bauteil', 'warn'); return; }
  await a.speichern();
  if (a.speicherStand === 'gespeichert' && a.angebotId) router.push(`/angebote/${a.angebotId}`);
}
const ziel = computed(() => ({ angebotId: a.angebotId }));
const bezug = computed(() => ({ angebotId: a.angebotId ?? '' }));
const anzahlAnfragen = computed(() => anfragenStore.fuerAngebot(ziel.value).length);
const anfrageOffen = ref(false);
// Workbench als Excel-Tabelle (Auswahl im Dialog)
const exportOffen = ref(false);
const exportInfo = computed(() => ({ angebotId: a.angebotId ?? '', kundeName: kunde.value?.name ?? '', anfrageNr: a.kopf.anfrageNr ?? '', projekt: a.kopf.projekt ?? '' }));
const anfrageAg = ref('');
const anzahlFremd = computed(() => fremdPositionen(a.teile).length);
// Eine Anfrage gehört zu einem gespeicherten Angebot: der Entwurf wird vorher gespeichert.
async function anfrageOeffnen(ag) {
  await a.speichern();
  if (!a.angebotId) { ui.toast('Das Angebot konnte nicht gespeichert werden', 'warn'); return; }
  anfrageAg.value = ag?.id ?? '';
  anfrageOffen.value = true;
}
// Material aller Positionen anfragen (mit Lagerabgleich); braucht ebenfalls das gespeicherte Angebot
const materialOffen = ref(false);
const anzahlMaterial = computed(() => new Set(a.teile.filter((t) => t.material).map((t) => [t.material, t.roh?.zustand, t.roh?.abmessungId, t.roh?.ausfuehrung].join('|'))).size);
async function materialOeffnen() {
  await a.speichern();
  if (!a.angebotId) { ui.toast('Das Angebot konnte nicht gespeichert werden', 'warn'); return; }
  materialOffen.value = true;
}
// Freie Lieferantenanfrage zum Angebot: Freitext je Position, ohne Fremd-Arbeitsgang oder Rohmaterial; danach gleich die Mail
const freiOffen = ref(false);
const freiMail = ref('');
async function freiOeffnen() {
  await a.speichern();
  if (!a.angebotId) { ui.toast('Das Angebot konnte nicht gespeichert werden', 'warn'); return; }
  freiOffen.value = true;
}
function freiAngelegt(neu) {
  freiOffen.value = false;
  if (neu?.length) freiMail.value = neu[0].vorgang;
}
async function neuesAngebot() {
  await a.neu();
  ui.toast('Neues, leeres Angebot');
}
const kunden = ref([]);
onMounted(async () => { kunden.value = await repo.kunden.liste(); });
const kunde = computed(() => kunden.value.find((k) => k.id === a.kopf.kundeId) ?? null);
// Ansprechpartner (Einkäufer) je Angebot aus den Kontakten des Kunden; leer = Rechnungskontakt des Kunden
// Einkäufer zuerst, andere Bereiche (Konstruktion, QS …) danach mit Bereich im Namen
const kontakte = computed(() => { const alle = kunde.value?.kontakte ?? []; const ek = (k) => (k.bereich || 'Einkauf') === 'Einkauf'; return [...alle.filter(ek), ...alle.filter((k) => !ek(k))]; });
const kontaktWahl = computed({
  get: () => {
    if (!a.kopf.kontaktName && !a.kopf.kontaktEmail) return '';
    const i = kontakte.value.findIndex((k) => (a.kopf.kontaktEmail ? k.email === a.kopf.kontaktEmail : k.name === a.kopf.kontaktName));
    return i >= 0 ? String(i) : 'eigen';
  },
  set: (v) => {
    if (v === 'eigen') return;
    const k = v === '' ? null : kontakte.value[Number(v)];
    a.kopf.kontaktName = k?.name ?? '';
    a.kopf.kontaktEmail = k?.email ?? '';
  },
});
const mwst = computed(() => a.netto * 0.19);
// Nur ansehen verlassen: zurück zum Entwurf, der vorher offen war, sonst ein neues Angebot
const belege = useBelege();
const vorherigerEntwurf = computed(() => {
  const x = a.nurAnsicht?.zurueckZu ? belege.angebot(a.nurAnsicht.zurueckZu) : null;
  return x && x.status === 'Entwurf' ? x : null;
});
// Aus einer Bestellung des Kunden: Bestellung einlesen, danach direkt den Auftrag anlegen (kein Angebot an den Kunden)
const bestellungOffen = ref(false);
const auftragOffen = ref(false);
const bestellsumme = computed(() => a.teile.reduce((x, t) => x + (Number(t.bestellung?.preis) || 0) * (Number(t.bestellung?.menge) || 0), 0));
const angebotRecord = computed(() => (a.angebotId ? belege.angebot(a.angebotId) : null));
async function auftragOeffnen() {
  if (!kunde.value) { ui.toast('Bitte zuerst einen Kunden wählen', 'warn'); return; }
  if (!a.teile.length) { ui.toast('Der Entwurf enthält noch kein Bauteil', 'warn'); return; }
  await a.speichern();
  if (a.speicherStand !== 'gespeichert' || !angebotRecord.value) return;
  auftragOffen.value = true;
}
async function auftragAngelegt(neu) {
  auftragOffen.value = false;
  const rec = angebotRecord.value;
  if (rec) belege.einsetzen({ ...rec, status: 'Bestellt' });
  await a.neu();
  router.push(`/auftraege/${neu.id}`);
}
const de = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('de-DE') : '');

async function ansichtVerlassen() {
  if (vorherigerEntwurf.value) await a.ausAngebot(vorherigerEntwurf.value);
  else await a.neu();
}
</script>

<template>
  <div class="mx-auto flex max-w-[1500px] flex-col gap-4">
    <!-- Nur ansehen: gesendetes Angebot -->
    <div v-if="a.nurAnsicht" class="flex flex-wrap items-center gap-3 rounded-2xl border border-warn/40 bg-warn/10 px-5 py-3 text-sm">
      <Lock :size="16" class="shrink-0 text-warn" />
      <span class="min-w-0 flex-1"><strong class="tnum">{{ a.angebotId }}</strong> ist {{ a.nurAnsicht.status.toLowerCase() }}: Hier siehst du, wie kalkuliert wurde. Änderungen sind nicht möglich.</span>
      <RouterLink :to="`/angebote/${a.angebotId}`" class="btn !py-1.5"><Eye :size="15" /> Zum Angebot</RouterLink>
      <RouterLink v-if="a.nurAnsicht.auftragId" :to="`/auftraege/${a.nurAnsicht.auftragId}`" class="btn !py-1.5"><ClipboardList :size="15" /> Zum Auftrag {{ a.nurAnsicht.auftragId }}</RouterLink>
      <button class="btn !py-1.5" @click="ansichtVerlassen"><LogOut :size="15" /> {{ vorherigerEntwurf ? `Zurück zu ${vorherigerEntwurf.id}` : 'Neues Angebot' }}</button>
    </div>
    <!-- Entwurf aus einer Bestellung des Kunden: wird nicht gesendet, daraus entsteht direkt der Auftrag -->
    <div v-if="a.kopf.bestellung && !a.nurAnsicht" class="flex flex-wrap items-center gap-3 rounded-2xl border border-accent/40 bg-accent-soft/60 px-5 py-3 text-sm">
      <ShoppingCart :size="16" class="shrink-0 text-accent" />
      <span class="min-w-0 flex-1">Aus der <strong>Bestellung {{ a.kopf.bestellung.nr || '(ohne Nummer)' }}</strong><template v-if="a.kopf.bestellung.datum"> vom {{ de(a.kopf.bestellung.datum) }}</template>: Preise wie bestellt ({{ eur(bestellsumme) }} netto). Rohmaterial und Arbeitsgänge ausarbeiten, dann den Auftrag anlegen. Ein Angebot an den Kunden gibt es nicht.</span>
      <BelegLink v-if="a.kopf.bestellung.datei" :url="a.kopf.bestellung.datei" name="Bestellung" :titel="a.kopf.bestellung.nr" class="btn !py-1.5"><FileText :size="15" /> Bestellung</BelegLink>
      <button class="btn btn-primary !py-1.5" @click="auftragOeffnen"><ClipboardList :size="15" /> Auftrag anlegen</button>
    </div>
    <!-- Angebotskopf -->
    <section class="card p-5">
      <RouterLink v-if="a.mailAnfrage" :to="`/posteingang/${a.mailAnfrage.id}`" class="mb-4 flex items-center gap-2 rounded-xl bg-accent-soft/60 px-3.5 py-2 text-sm hover:bg-accent-soft">
        <Inbox :size="15" class="shrink-0 text-accent" />
        <span class="min-w-0 truncate">Aus der Mail-Anfrage von <strong>{{ a.mailAnfrage.vonName || a.mailAnfrage.vonEmail }}</strong>: {{ a.mailAnfrage.betreff }}</span>
        <span class="ml-auto shrink-0 text-xs text-accent">Mail ansehen</span>
      </RouterLink>
      <!-- Im Mail-Verlauf nachgeschickte Zeichnungen/Modelle -->
      <div v-if="a.mailAnfrage?.nachgereicht" class="-mt-2 mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-accent/40 px-3.5 py-2 text-sm">
        <Paperclip :size="15" class="shrink-0 text-accent" />
        <span><strong>{{ a.mailAnfrage.nachgereicht }} Datei{{ a.mailAnfrage.nachgereicht === 1 ? '' : 'en' }}</strong> im Mail-Verlauf nachgeschickt, noch nicht zugeordnet.</span>
        <button v-if="!a.nurAnsicht" class="btn btn-primary ml-auto !py-1 text-sm" @click="a.nachgereichtLaden()">Zuordnen</button>
        <span v-else class="ml-auto text-xs text-mute">Das Angebot ist versendet: zum Ergänzen eine neue Fassung anlegen.</span>
      </div>
      <NachgereichtDialog v-if="a.nachgereicht && a.nachgereicht.mailId === a.mailAnfrage?.id && !a.nurAnsicht" @schliessen="a.nachgereichtZeigen(null, [])" />
      <div class="grid gap-5 lg:grid-cols-[1fr_auto]">
        <fieldset :disabled="!!a.nurAnsicht" class="m-0 grid min-w-0 gap-4 border-0 p-0 md:grid-cols-[minmax(240px,1.2fr)_1fr_120px_1fr]">
          <CustomerCombobox v-model="a.kopf.kundeId" />
          <label class="block"><span class="label mb-1 block">Anfrage-Nr. des Kunden</span><input v-model="a.kopf.anfrageNr" class="field" placeholder="z. B. RFQ-2026-118" /></label>
          <NumField v-model="a.kopf.gueltigWochen" label="Gültig" unit="Wo." :decimals="0" :min="1" />
          <label class="block"><span class="label mb-1 block">Lieferzeit</span><input v-model="a.kopf.lieferzeit" class="field" placeholder="Nach Absprache" :title="a.fruehesterTermin ? `Frühester Liefertermin der Bauteile: ${new Date(a.fruehesterTermin + 'T00:00:00').toLocaleDateString('de-DE')}` : ''" /></label>
          <label class="block"><span class="label mb-1 block">Projekt <span class="font-normal normal-case text-mute">(nur intern)</span></span><input v-model="a.kopf.projekt" class="field" placeholder="z. B. Prüfstand 2027" /></label>
          <AngebotsfristFeld v-model="a.kopf.angebotsfrist" :angebot-id="a.angebotId || ''" :aus-mail="!!a.mailAnfrage" :gesendet="!!a.nurAnsicht" />
          <label class="block md:col-span-2"><span class="label mb-1 block">Ansprechpartner (Einkäufer)</span>
            <select v-model="kontaktWahl" class="field" :disabled="!kunde">
              <option value="">{{ kunde?.kontakt ? `Rechnungskontakt: ${kunde.kontakt.name}` : '– wie beim Kunden –' }}</option>
              <option v-for="(k, i) in kontakte" :key="i" :value="String(i)">{{ k.name || k.email }}{{ k.name && k.email ? ` · ${k.email}` : '' }}{{ k.bereich && k.bereich !== 'Einkauf' ? ` (${k.bereich})` : '' }}</option>
              <option v-if="kontaktWahl === 'eigen'" value="eigen">{{ a.kopf.kontaktName || a.kopf.kontaktEmail }}{{ a.kopf.kontaktName && a.kopf.kontaktEmail ? ` · ${a.kopf.kontaktEmail}` : '' }}</option>
            </select>
          </label>

          <Transition name="fade">
            <div v-if="kunde" class="grid gap-3 text-sm md:col-span-4 md:grid-cols-3">
              <div class="flex gap-2.5 rounded-xl bg-surface2 px-3.5 py-2.5"><MapPin :size="16" class="mt-0.5 shrink-0 text-mute" /><div><div v-for="z in kunde.adresse" :key="z">{{ z }}</div></div></div>
              <div class="flex gap-2.5 rounded-xl bg-surface2 px-3.5 py-2.5"><UserRound :size="16" class="mt-0.5 shrink-0 text-mute" /><div><div>{{ a.kopf.kontaktName || kunde.kontakt?.name || '–' }}</div><div class="text-xs text-mute">{{ a.kopf.kontaktName || a.kopf.kontaktEmail ? a.kopf.kontaktEmail : kunde.kontakt?.email }}</div></div></div>
              <div class="flex gap-2.5 rounded-xl bg-surface2 px-3.5 py-2.5"><Hash :size="16" class="mt-0.5 shrink-0 text-mute" /><div><div class="text-xs text-mute">Lieferanten-Nr. bei Kunde</div><div>{{ kunde.lieferantennr || '–' }}</div></div></div>
            </div>
          </Transition>
        </fieldset>

        <!-- Summe -->
        <div class="min-w-[250px] rounded-2xl bg-ink px-5 py-4 text-bg">
          <div class="text-xs opacity-60">Angebotssumme netto · {{ a.teile.length }} Position{{ a.teile.length === 1 ? '' : 'en' }}</div>
          <div class="mt-1 text-3xl font-semibold tracking-tight"><AnimatedNumber :value="a.netto" :format="eur" /></div>
          <div class="mt-1 text-xs opacity-60 tnum">zzgl. 19 % MwSt. {{ eur(mwst) }}</div>
          <div class="mt-3 flex h-1.5 overflow-hidden rounded-full bg-white/15">
            <div v-for="(t, i) in a.teile" :key="t.id" class="h-full transition-all duration-500" :style="{ width: (a.netto > 0 ? (a.ergebnisse[t.id].gesamt / a.netto) * 100 : 0) + '%', background: 'var(--accent)', opacity: 1 - (i % 4) * 0.22 }" :title="t.name" />
          </div>
          <button v-if="anzahlFremd && !a.nurAnsicht" class="btn mt-4 w-full justify-center !border-white/20 !bg-white/10 !text-bg hover:!bg-white/20" @click="anfrageOeffnen()"><Send :size="15" /> Lieferantenanfrage ({{ anzahlFremd }} Fremdvergabe{{ anzahlFremd === 1 ? '' : 'n' }}<template v-if="anzahlAnfragen">, {{ anzahlAnfragen }} gesendet</template>)</button>
          <button v-if="anzahlMaterial && !a.nurAnsicht" class="btn mt-2 w-full justify-center !border-white/20 !bg-white/10 !text-bg hover:!bg-white/20" title="Rohmaterial aller Positionen mit Lagerabgleich anfragen" @click="materialOeffnen"><Layers :size="15" /> Material anfragen ({{ anzahlMaterial }} Artikel)</button>
          <button v-if="!a.nurAnsicht" class="btn mt-2 w-full justify-center !border-white/20 !bg-white/10 !text-bg hover:!bg-white/20" title="Frei formulierte Anfrage an Lieferanten: Freitext je Position, Menge, Wunschtermin, optional mit Bauteil und geschwärzter Zeichnung – ohne Fremd-Arbeitsgang oder Rohmaterial aus dem Baum" @click="freiOeffnen"><MailPlus :size="15" /> Freie Lieferantenanfrage</button>
          <button v-if="!a.nurAnsicht && !a.kopf.bestellung" class="btn mt-2 w-full justify-center !border-white/20 !bg-white/10 !text-bg hover:!bg-white/20" title="Bestellung des Kunden mit Zeichnungen und STEP-Modellen einlesen: Wiederholteile mit ihrer Kalkulation, Preise wie bestellt" @click="bestellungOffen = true"><ShoppingCart :size="15" /> Bestellung einlesen</button>
          <div v-if="!a.nurAnsicht" class="mt-2 flex gap-2">
            <button v-if="a.kopf.bestellung" class="btn btn-primary flex-1 justify-center" @click="auftragOeffnen"><ClipboardList :size="16" /> Auftrag anlegen</button>
            <button v-else class="btn btn-primary flex-1 justify-center" @click="ansehen"><Eye :size="16" /> Angebot ansehen</button>
            <button class="btn !border-white/20 !bg-white/10 !text-bg hover:!bg-white/20" title="Als Excel-Tabelle exportieren (Preise, Zeiten, Kosten …)" :disabled="!a.teile.length" @click="exportOffen = true"><FileSpreadsheet :size="16" /></button>
            <button class="btn !border-white/20 !bg-white/10 !text-bg hover:!bg-white/20" title="Neues, leeres Angebot beginnen" @click="neuesAngebot"><FilePlus2 :size="16" /></button>
          </div>
          <button v-if="a.nurAnsicht && a.teile.length" class="btn mt-2 w-full justify-center !border-white/20 !bg-white/10 !text-bg hover:!bg-white/20" @click="exportOffen = true"><FileSpreadsheet :size="15" /> Als Excel exportieren</button>
          <div v-if="!a.nurAnsicht" class="mt-3 flex items-center justify-center gap-1.5 text-xs opacity-70">
            <Loader v-if="a.speicherStand === 'speichert' || a.speicherStand === 'offen'" :size="12" class="animate-spin" />
            <AlertTriangle v-else-if="a.speicherStand === 'fehler'" :size="12" />
            <Check v-else :size="12" />
            {{ a.speicherStand === 'fehler' ? 'Speichern fehlgeschlagen' : a.speicherStand === 'gespeichert' ? (a.angebotId ? `${a.angebotId} gespeichert` : 'Noch nichts zu speichern') : 'Speichert …' }}
          </div>
        </div>
      </div>
    </section>

    <AngebotAnfragen :ziel="ziel" variante="leiste" />

    <!-- Arbeitsbereich -->
    <div class="grid items-start gap-4 lg:grid-cols-[340px_1fr]">
      <PartList class="max-h-[calc(100vh-9rem)] lg:sticky lg:top-0" />
      <Transition name="slide" mode="out-in">
        <PartEditor v-if="a.auswahl" :key="a.auswahl.id" :teil="a.auswahl" :ergebnis="a.ergebnisse[a.auswahl.id]" @anfrage="anfrageOeffnen" />
        <div v-else class="card grid place-items-center p-16 text-center text-mute">
          <p class="text-sm">Bauteil auswählen oder mit <span class="kbd">N</span> ein neues anlegen.</p>
        </div>
      </Transition>
    </div>

    <BauteilWahlDialog v-if="ui.bauteilWahlOffen" @schliessen="ui.bauteilWahlOffen = false" />
    <AnfrageDialog v-if="anfrageOffen" :teile="a.teile" :vorgewaehlt="anfrageAg" :bezug="bezug" @schliessen="anfrageOffen = false" />
    <BestellungImportDialog v-if="bestellungOffen" @schliessen="bestellungOffen = false" />
    <AuftragDialog v-if="auftragOffen && angebotRecord" :angebot="angebotRecord" @schliessen="auftragOffen = false" @angelegt="auftragAngelegt" />
    <MaterialAnfrageDialog v-if="materialOffen" :teile="a.teile" :angebot-id="a.angebotId" @schliessen="materialOffen = false" />
    <FreieAnfrageDialog v-if="freiOffen" :angebot-id="a.angebotId" :teile="a.teile" @schliessen="freiOffen = false" @angelegt="freiAngelegt" />
    <AnfrageMailDialog v-if="freiMail" :vorgang="freiMail" @schliessen="freiMail = ''" @gesendet="freiMail = ''" />
    <WorkbenchExportDialog v-if="exportOffen" :teile="a.teile" :ergebnisse="a.ergebnisse" :info="exportInfo" @schliessen="exportOffen = false" />
  </div>
</template>
