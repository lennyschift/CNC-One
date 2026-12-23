<script setup>
import { ref, computed, onMounted, watch, nextTick } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { vAutoAnimate } from '@formkit/auto-animate/vue';
import { ClipboardCheck, ArrowLeft, Hash, Cog, Truck, Timer, AlertTriangle, ChevronUp, ChevronDown, Trash2, Plus, NotebookPen, History, Send, PackageCheck, Save, Workflow, X, MessageSquareWarning, Pencil, Check, RotateCcw, CalendarClock } from '@lucide/vue';
import PartImage from '../components/PartImage.vue';
import WiederholZeichen from '../components/WiederholZeichen.vue';
import ParallelHinweis from '../components/ParallelHinweis.vue';
import { laufendeTeile, anderswo } from '../lib/parallel.js';
import { useBelege } from '../stores/belege.js';
import BauteilDateienAnsicht from '../components/BauteilDateienAnsicht.vue';
import FertigungCheckliste from '../components/FertigungCheckliste.vue';
import FertigungPruefung from '../components/pruefplan/FertigungPruefung.vue';
import FertigungMaterial from '../components/FertigungMaterial.vue';
import FertigungSerien from '../components/FertigungSerien.vue';
import ProgrammListe from '../components/ProgrammListe.vue';
import ProgrammeOhneArbeitsgang from '../components/ProgrammeOhneArbeitsgang.vue';
import { useProgramme } from '../lib/programmeLaden.js';
import { zahlAus } from '../lib/programme.js';
import NumField from '../components/NumField.vue';
import EigenschaftenWahl from '../components/EigenschaftenWahl.vue';
import StatusBadge from '../components/StatusBadge.vue';
import { repo } from '../data/repo.js';
import { useFertigung } from '../stores/fertigung.js';
import { useStamm } from '../stores/stamm.js';
import { STATUS, produziert, fortschritt, ueberproduktion, nochNichtGesendet, felderVon, maschinenFuer, sollMinuten, zeitGemeldet, versandKnapp } from '../lib/fertigung.js';
import { zahl } from '../lib/format.js';
import { bereichText, erledigt, offen as serieOffen } from '../lib/serien.js';
import DatumFeld from '../components/DatumFeld.vue';
import ExternLieferscheinDialog from '../components/ExternLieferscheinDialog.vue';
import VorlageSpeichern from '../components/VorlageSpeichern.vue';
import { datumMitKw } from '../lib/kw.js';
import { useQs } from '../stores/qs.js';

const route = useRoute();
const f = useFertigung();
const stamm = useStamm();
const fb = computed(() => f.bauteil(route.params.id));
// dasselbe Bauteil in anderen offenen Aufträgen: zusammen rüsten und fertigen
const belege = useBelege();
const parallel = computed(() => (fb.value && fb.value.status !== 'Fertig'
  ? anderswo(laufendeTeile(belege.auftraege, f.liste), fb.value.teil.bauteilId, fb.value.auftragId, fb.value.auftragPosKey) : []));
// CNC-Programme je Arbeitsgang; die Zahl auf der Karte der Übersicht zieht mit. Neu laden, wenn Arbeitsgänge dazukommen,
// wegfallen oder der Plan am Bauteil gespeichert wurde.
const programme = useProgramme(() => (fb.value ? { fb: fb.value.id } : null), (stand) => { if (fb.value) fb.value.programme = zahlAus(stand); });
watch(() => fb.value?.arbeitsgaenge.map((a) => a.id).join(), (neu, alt) => { if (neu && alt) programme.laden(); });
async function planSpeichern() { await f.planAmBauteilSpeichern(fb.value.id); programme.laden(); }
const qs = useQs();
async function pruefberichtUm() {
  const neu = !fb.value.pruefbericht;
  if (await qs.pruefberichtSetzen(fb.value.id, neu)) fb.value.pruefbericht = neu;
}

// Änderungen an Feldern (Namen, Zeiten, Material, Notizen ...) werden automatisch gespeichert.
const feldStand = (x) => (x ? JSON.stringify([x.id, felderVon(x)]) : '');
watch(() => feldStand(fb.value), (neu, alt) => {
  if (!neu || !alt) return;
  const id = JSON.parse(neu)[0];
  if (id === JSON.parse(alt)[0]) f.felderPlanen(id);
});

// „Fertig bis“ von Hand verschieben (bleibt dann stehen) oder leer = wieder automatisch aus dem Liefertermin
function fertigBisSetzen(wert) {
  fb.value.fertigBis = wert;
  fb.value.fertigBisFest = !!wert;
}

const maschinen = ref([]);
const lieferanten = ref([]);
onMounted(async () => { [maschinen.value, lieferanten.value] = await Promise.all([repo.maschinen.liste(), repo.lieferanten.liste()]); });

const buchMenge = ref({});
const sendMenge = ref({});
const fertig = computed(() => (fb.value ? produziert(fb.value) : 0));
const anteil = computed(() => (fb.value ? fortschritt(fb.value) : 0));
const ueber = computed(() => (fb.value ? ueberproduktion(fb.value) : 0));
const ring = computed(() => 2 * Math.PI * 34);
const stunden = (min) => zahl(min / 60, 1);
const zeit = (iso) => new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
const tag = (d) => (d ? new Date(d).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' }) : '–');
const geplantMin = (ag) => (ag.typ === 'fremd' ? 0 : ag.ruestMin + ag.stueckMin * fb.value.menge);
const rest = (ag) => Math.max(0, fb.value.menge - ag.gebucht);
const vorlagen = computed(() => (fb.value ? stamm.vorlagenFuer(fb.value.kundeId) : []));
const unbekannteArt = (ag) => !!ag.name && !stamm.arten.some((a) => a.name === ag.name);
const maschinenFuerAg = (ag) => {
  const l = maschinenFuer(maschinen.value, ag.name);
  return ag.maschine && !l.some((m) => m.name === ag.maschine) ? [...l, { name: ag.maschine }] : l;
};
// intern/extern lässt sich nur ändern, solange nichts gebucht und nichts versendet ist
const typFest = (ag) => ag.gebucht > 0 || (ag.sendungen ?? []).length > 0;
function neuerArbeitsgang(e) {
  if (e.target.value) f.arbeitsgangHinzu(fb.value.id, '', e.target.value);
  e.target.value = '';
}
const minText = (min) => (min >= 90 ? `${zahl(min / 60, 1)} h` : `${zahl(min, 0)} min`);
const abweichung = (ag) => {
  const soll = sollMinuten(ag, Math.max(ag.gebucht, fb.value.menge));
  const ist = (ag.istRuestMin || 0) + (ag.istBearbMin || 0);
  return soll > 0 ? Math.round((ist / soll - 1) * 100) : null;
};

function buchen(ag, menge) {
  f.buchen(fb.value.id, ag.id, menge ?? buchMenge.value[ag.id]);
  buchMenge.value[ag.id] = 0;
}
function maschineWechsel(ag, name) {
  ag.maschine = name;
}
function vorlageWahl(e) {
  if (e.target.value) f.vorlageAnwenden(fb.value.id, e.target.value);
  e.target.value = '';
}
// Lieferschein zum Lieferanten: der Dialog startet mit diesem Arbeitsgang (und der hier eingetragenen Menge)
const router = useRouter();
const externDialog = ref(null);
async function externOeffnen(ag, sendungId = '') {
  await f.flush(fb.value.id); // Lieferant und Bestellung zuerst speichern, sie stehen auf dem Lieferschein
  externDialog.value = { fertigungId: fb.value.id, agId: ag.id, sendungId, lieferant: ag.lieferant || '', menge: sendungId ? 0 : sendMenge.value[ag.id] || 0 };
}
function externAngelegt(rec) { sendMenge.value = {}; externDialog.value = null; router.push(`/lieferscheine/${rec.id}`); }
function sendungAnlegen(ag) {
  f.sendungAnlegen(fb.value.id, ag.id, sendMenge.value[ag.id] || undefined);
  sendMenge.value[ag.id] = 0;
}
// Hinweise: grundsätzlich zum Bauteil (Kopf) und je Arbeitsgang
const hinweisEdit = ref(null);
const hinweisFeld = ref(null);
watch(hinweisEdit, (neu, alt) => { if (neu !== null && alt === null) nextTick(() => hinweisFeld.value?.focus()); });
async function hinweisSpeichern() {
  const res = await f.hinweisSetzen(fb.value.id, hinweisEdit.value ?? '');
  if (res) hinweisEdit.value = null;
}
const agHinweisOffen = ref({});
const agHinweisZeigen = (ag) => !!ag.hinweis || !!agHinweisOffen.value[ag.id];
const sendungStatus = (s) => (s.datumZurueck ? 'zurück' : s.datumWeg ? 'beim Lieferanten' : 'geplant');
</script>

<template>
  <div v-if="fb" class="mx-auto max-w-[1720px] space-y-4">
    <RouterLink to="/fertigung" class="inline-flex items-center gap-1.5 text-sm text-mute hover:text-ink"><ArrowLeft :size="15" /> Fertigung</RouterLink>

    <!-- Kopf -->
    <section class="card p-6">
      <div class="flex flex-wrap items-start gap-6">
        <PartImage iso :teil="fb.teil" :groesse="128" />
        <div class="min-w-[260px] flex-1">
          <div class="flex items-center gap-3"><span class="text-sm text-mute tnum">{{ fb.id }}</span><StatusBadge :status="fb.status" /></div>
          <h2 class="mt-1 flex items-center gap-2 text-2xl font-semibold tracking-tight">{{ fb.teil.name }}<WiederholZeichen :bauteil="fb.teil.bauteilId" :fertigung="fb.id" :auftrag="fb.auftragId ?? ''" :groesse="20" mit-text /></h2>
          <p class="mt-0.5 text-sm text-mute">
            {{ fb.teil.teilenummer || 'ohne Teilenummer' }}<template v-if="fb.teil.zeichnungsnr"> · Zeichnung {{ fb.teil.zeichnungsnr }}</template><template v-if="fb.teil.revision"> · Rev. {{ fb.teil.revision }}</template><template v-if="fb.teil.material"> · {{ fb.teil.material }}</template>
          </p>
          <p v-if="fb.kundenSerialnr" class="mr-2 mt-1 inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-3 py-1 text-sm text-accent" title="Nummer des Kunden für alle Teile dieser Position (z. B. aus dem Werkzeugbau); steht auf der Auftragsbestätigung. Nicht zu verwechseln mit unseren Seriennummern je Stück.">Kunden-Serialnr. <span class="font-semibold tnum">{{ fb.kundenSerialnr }}</span></p>
          <p v-if="fb.serienVon" class="mt-1 inline-flex items-center gap-1.5 rounded-full bg-surface2 px-3 py-1 text-sm"><Hash :size="14" class="text-accent" /> Seriennummern <span class="font-semibold tnum">{{ bereichText(fb.serienVon, fb.serienBis, fb.serienStellen) }}</span></p>
          <p class="mt-1 text-sm">Auftrag <RouterLink :to="`/auftraege/${fb.auftragId}`" class="text-accent hover:underline tnum">{{ fb.auftragId }}</RouterLink> · {{ fb.kundeName }}</p>
          <ParallelHinweis fertigung :stellen="parallel" class="mt-2 max-w-xl" />
          <!-- Prüfbericht: aus der Einstellung des Kunden, hier je Bauteil änderbar -->
          <button type="button" class="mt-2 inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm transition" :class="fb.pruefbericht ? 'border-warn/50 bg-warn/15 font-medium text-warn' : 'border-line text-mute hover:text-ink'" :title="fb.pruefberichtKunde?.pruefbericht ? `Kunde: Prüfbericht ${fb.pruefberichtKunde.pruefbericht === 'Jedes Fertigungsbauteil' ? 'für jedes Fertigungsbauteil' : 'bei Bedarf'}${fb.pruefberichtKunde.pruefumfang ? ` · ${fb.pruefberichtKunde.pruefumfang}` : ''}` : 'Kunde braucht normalerweise keinen Prüfbericht'" @click="pruefberichtUm">
            <ClipboardCheck :size="14" /> {{ fb.pruefbericht ? 'Prüfbericht erforderlich' : 'Prüfbericht anfordern' }}<span v-if="fb.pruefbericht && fb.pruefberichtKunde?.pruefumfang" class="font-normal">· {{ fb.pruefberichtKunde.pruefumfang }}</span>
          </button>

          <div class="mt-4 flex flex-wrap items-end gap-3">
            <div>
              <div class="label mb-1">Status</div>
              <div class="flex gap-1 rounded-xl border border-line bg-surface2 p-1">
                <button v-for="s in STATUS" :key="s" class="rounded-lg px-3 py-1.5 text-sm transition" :class="fb.status === s ? 'bg-accent text-white shadow-sm' : 'text-mute hover:text-ink'" @click="f.statusSetzen(fb.id, s)">{{ s }}</button>
              </div>
            </div>
            <label class="block"><span class="label mb-1 block">Priorität</span>
              <select v-model="fb.prioritaet" class="field"><option>Normal</option><option>Hoch</option><option>Eilig</option></select>
            </label>
            <label class="block" title="An diesem Tag sollen die Teile beim Kunden sein (gilt auch im Auftrag)"><span class="label mb-1 block">Liefertermin beim Kunden</span><DatumFeld v-model="fb.termin" /></label>
            <label class="block" :title="fb.fertigBisFest ? 'Von Hand gesetzt: bleibt stehen, wenn sich der Liefertermin ändert' : 'Automatisch: Liefertermin minus Versandvorlauf (Stammdaten → Checkliste Fertigung)'">
              <span class="label mb-1 flex items-center gap-1.5">Fertig bis <span class="rounded bg-surface2 px-1.5 text-[10px] font-normal normal-case text-mute">{{ fb.fertigBisFest ? 'von Hand' : 'automatisch' }}</span></span>
              <span class="flex items-center gap-1">
                <DatumFeld :model-value="fb.fertigBis" @change="fertigBisSetzen($event)" />
                <button v-if="fb.fertigBisFest" class="grid h-9 w-9 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Wieder automatisch aus dem Liefertermin" @click="fertigBisSetzen('')"><RotateCcw :size="15" /></button>
              </span>
            </label>
          </div>
          <div v-if="versandKnapp(fb)" class="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-warn/40 bg-warn/10 px-3.5 py-2 text-sm">
            <AlertTriangle :size="15" class="shrink-0 text-warn" />
            <span class="flex-1">Fertig erst am {{ datumMitKw(fb.fertigBis) }}, der Liefertermin beim Kunden ({{ datumMitKw(fb.termin) }}) ist so nicht zu halten.</span>
            <button class="btn !py-1 text-xs" title="Liefertermin = Fertig bis plus Versandvorlauf, als Auftragsänderung mit Protokoll" @click="f.aendern(fb.id, 'kundentermin_nachziehen')"><CalendarClock :size="14" /> Liefertermin beim Kunden verschieben</button>
          </div>
        </div>

        <div class="flex items-center gap-4 rounded-2xl bg-surface2 px-5 py-4">
          <svg viewBox="0 0 80 80" class="h-20 w-20 -rotate-90">
            <circle cx="40" cy="40" r="34" fill="none" stroke="var(--line)" stroke-width="7" />
            <circle cx="40" cy="40" r="34" fill="none" :stroke="anteil >= 1 ? 'var(--ok)' : 'var(--accent)'" stroke-width="7" stroke-linecap="round" :stroke-dasharray="ring" :stroke-dashoffset="ring * (1 - anteil)" style="transition: stroke-dashoffset 0.5s ease" />
          </svg>
          <div>
            <div class="text-2xl font-semibold tnum">{{ fertig }}<span class="text-base font-normal text-mute"> / {{ fb.menge }}</span></div>
            <div class="text-xs text-mute">Stück fertig durch alle Arbeitsgänge</div>
            <div v-if="ueber" class="mt-1.5 inline-block rounded-md bg-surface px-2 py-0.5 text-xs font-medium text-ok">+{{ ueber }} Überproduktion, geht später ins Lager</div>
          </div>
        </div>
      </div>

      <!-- Grundsätzlich zu beachten (steht am Bauteil, gilt für jeden Auftrag) -->
      <div v-if="hinweisEdit !== null" class="mt-5 rounded-xl border border-warn/50 bg-warn/5 p-3">
        <div class="label mb-1.5 flex items-center gap-1.5"><MessageSquareWarning :size="13" class="text-warn" /> Zu beachten bei diesem Bauteil</div>
        <textarea ref="hinweisFeld" v-model="hinweisEdit" rows="3" class="field resize-y" placeholder="z. B. Gewinde M8 mit Lehre prüfen, Teile einzeln verpacken, Kanten nicht brechen …" @keydown.esc="hinweisEdit = null" />
        <div class="mt-2 flex items-center gap-2"><span class="text-[11px] text-mute">Gilt für jeden Auftrag dieses Bauteils.</span>
          <button type="button" class="btn ml-auto !py-1 text-xs" @click="hinweisEdit = null">Abbrechen</button>
          <button type="button" class="btn btn-primary !py-1 text-xs" @click="hinweisSpeichern"><Check :size="13" /> Speichern</button></div>
      </div>
      <div v-else-if="fb.hinweis" class="group mt-5 flex items-start gap-3 rounded-xl border border-warn/50 bg-warn/5 px-4 py-3">
        <MessageSquareWarning :size="20" class="mt-0.5 shrink-0 text-warn" />
        <div class="min-w-0 flex-1"><div class="label mb-0.5">Zu beachten</div><p class="whitespace-pre-line text-[15px] font-medium">{{ fb.hinweis }}</p></div>
        <button v-if="fb.teil.bauteilId" type="button" class="grid h-7 w-7 shrink-0 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Hinweis ändern" @click="hinweisEdit = fb.hinweis"><Pencil :size="14" /></button>
      </div>
      <button v-else-if="fb.teil.bauteilId" type="button" class="mt-4 inline-flex items-center gap-1.5 text-xs text-mute hover:text-accent" @click="hinweisEdit = ''"><MessageSquareWarning :size="13" /> Hinweis zum Bauteil hinzufügen (was grundsätzlich zu beachten ist)</button>
    </section>

    <!-- Zeichnung (nur ohne Kundendaten) und 3D-Modell, eingeklappt unter dem Kopf -->
    <BauteilDateienAnsicht v-if="fb.teil.bauteilId" :teil="fb.teil" :fb="fb.id" :kunde-id="fb.kundeId" nur-geschwaerzt aufklappbar />
    <FertigungPruefung v-if="fb.teil.bauteilId" :key="fb.id" :fb-id="fb.id" />

    <div class="grid items-start gap-4 xl:grid-cols-[270px_minmax(0,1fr)_390px]">
      <!-- Linke Spalte: Checkliste vor dem Start -->
      <aside class="space-y-4 xl:sticky xl:top-4">
        <FertigungCheckliste :fb="fb" />
      </aside>

      <!-- Arbeitsgänge -->
      <section class="space-y-3">
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="mr-auto text-sm font-semibold">Arbeitsgänge</h3>
          <select class="field !w-auto" @change="vorlageWahl"><option value="">Vorlage anwenden …</option><option v-for="v in vorlagen" :key="v.id" :value="v.id">{{ v.name }}{{ v.kundeId ? ' (Kunde)' : '' }}</option></select>
          <select class="field !w-auto" aria-label="Arbeitsgang hinzufügen" @change="neuerArbeitsgang"><option value="">+ Arbeitsgang hinzufügen …</option><option v-for="a in stamm.arten" :key="a.id" :value="a.name">{{ a.name }}{{ a.typ === 'fremd' ? ' (extern)' : '' }}</option></select>
          <button class="btn" :disabled="!fb.arbeitsgaenge.length" :class="!fb.arbeitsgaenge.length ? 'pointer-events-none opacity-40' : ''" title="Arbeitsplan für künftige Angebote und Aufträge am Bauteil speichern" @click="planSpeichern"><Save :size="15" /> Am Bauteil speichern</button>
          <VorlageSpeichern :arbeitsgaenge="fb.arbeitsgaenge" :kunde-id="fb.kundeId || ''" :vorschlag="fb.name || fb.teilenummer || ''" />
        </div>

        <ProgrammeOhneArbeitsgang :programme="programme" :arbeitsgaenge="fb.arbeitsgaenge" />

        <div v-if="!fb.arbeitsgaenge.length" class="card grid place-items-center px-6 py-12 text-center">
          <Workflow :size="34" class="text-mute" :stroke-width="1.4" />
          <p class="mt-3 text-sm font-medium">Dieses Bauteil hat noch keine Arbeitsgänge</p>
          <p class="mt-1 max-w-md text-xs text-mute">Wählen Sie eine Vorlage oder legen Sie Arbeitsgänge an. Erst dann lässt sich Menge buchen. Mit „Am Bauteil speichern“ gelten sie auch für künftige Aufträge.</p>
        </div>

        <div v-auto-animate class="space-y-3">
          <article v-for="(ag, i) in fb.arbeitsgaenge" :key="ag.id" class="card p-5">
            <div class="flex items-center gap-3">
              <span class="grid h-8 w-8 shrink-0 place-items-center rounded-full text-sm font-semibold tnum" :class="ag.status === 'Fertig' ? 'bg-ok text-white' : ag.status === 'Läuft' ? 'bg-accent text-white' : 'bg-surface2 text-mute'">{{ i + 1 }}</span>
              <select v-model="ag.name" class="min-w-0 flex-1 rounded-lg border border-transparent bg-transparent px-1 py-0.5 text-base font-semibold outline-none hover:border-line focus:border-accent" :class="!ag.name || unbekannteArt(ag) ? '!border-warn' : ''" aria-label="Arbeitsgang">
                <option value="" disabled>Arbeitsgang wählen …</option>
                <option v-if="unbekannteArt(ag)" :value="ag.name">{{ ag.name }} (nicht in den Stammdaten)</option>
                <option v-for="a in stamm.arten" :key="a.id" :value="a.name">{{ a.name }}</option>
              </select>
              <span class="flex shrink-0 rounded-lg border border-line bg-surface2 p-0.5 text-xs" role="radiogroup" aria-label="Intern oder extern" :title="typFest(ag) ? 'Nach Buchungen oder Sendungen nicht mehr änderbar' : ''">
                <button type="button" class="inline-flex items-center gap-1 rounded-md px-2 py-0.5" :class="ag.typ === 'intern' ? 'bg-surface font-medium text-accent shadow-sm' : 'text-mute'" :disabled="typFest(ag)" @click="ag.typ = 'intern'"><Cog :size="12" /> Intern</button>
                <button type="button" class="inline-flex items-center gap-1 rounded-md px-2 py-0.5" :class="ag.typ === 'fremd' ? 'bg-surface font-medium text-accent shadow-sm' : 'text-mute'" :disabled="typFest(ag)" @click="ag.typ = 'fremd'"><Truck :size="12" /> Extern</button>
              </span>
              <span v-if="ag.serie" class="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-0.5 text-xs text-accent"><Hash :size="12" /> Seriennummern</span>
              <StatusBadge :status="ag.status" />
              <div class="flex">
                <button class="grid h-7 w-7 place-items-center rounded-lg hover:bg-surface2" :class="ag.hinweis ? 'text-warn' : 'text-mute hover:text-ink'" title="Hinweis zu diesem Arbeitsgang" @click="agHinweisOffen[ag.id] = !agHinweisZeigen(ag)"><MessageSquareWarning :size="15" /></button>
                <button class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Nach oben" @click="f.arbeitsgangVerschieben(fb.id, ag.id, -1)"><ChevronUp :size="15" /></button>
                <button class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Nach unten" @click="f.arbeitsgangVerschieben(fb.id, ag.id, 1)"><ChevronDown :size="15" /></button>
                <button class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-accent-soft hover:text-accent" title="Arbeitsgang entfernen" @click="f.arbeitsgangWeg(fb.id, ag.id)"><Trash2 :size="15" /></button>
              </div>
            </div>

            <!-- Verfahren, Farbe, Schichtdicke (z. B. Oberfläche) -->
            <EigenschaftenWahl :ag="ag" class="mt-3" />

            <!-- Hinweis zu diesem Arbeitsgang an diesem Bauteil -->
            <div v-if="agHinweisZeigen(ag)" class="mt-3 flex items-start gap-2 rounded-xl border border-warn/40 bg-warn/5 px-3 py-2">
              <MessageSquareWarning :size="15" class="mt-1.5 shrink-0 text-warn" />
              <div class="min-w-0 flex-1">
                <textarea v-model="ag.hinweis" rows="1" class="w-full resize-y bg-transparent text-sm font-medium outline-none" style="field-sizing: content; min-height: 1.6rem" placeholder="Was bei diesem Arbeitsgang an diesem Bauteil zu beachten ist, z. B. Spannung nur an Fläche A, Programm O1234" />
                <div class="text-[10.5px] text-mute">Wird im Arbeitsplan des Bauteils mitgespeichert und gilt für künftige Aufträge (sonst „Am Bauteil speichern“).</div>
              </div>
            </div>

            <!-- intern -->
            <div v-if="ag.typ === 'intern'" class="mt-4 grid gap-3 sm:grid-cols-4">
              <label class="block"><span class="label mb-1 block">Maschine</span>
                <select class="field" :class="!ag.maschine && ag.status !== 'Fertig' ? '!border-warn' : ''" :value="ag.maschine" @change="maschineWechsel(ag, $event.target.value)"><option value="">– wählen –</option><option v-for="m in maschinenFuerAg(ag)" :key="m.name" :value="m.name">{{ m.name }}</option></select>
              </label>
              <label class="block"><span class="label mb-1 block">Geplant am</span><DatumFeld v-model="ag.geplantAm" /></label>
              <NumField v-model="ag.ruestMin" label="Rüstzeit" unit="min" :step="5" />
              <NumField v-model="ag.stueckMin" label="Stückzeit" unit="min" :step="0.5" :hint="`geplant ${stunden(geplantMin(ag))} h`" />
            </div>

            <!-- fremd: Sendungen -->
            <div v-else class="mt-4 space-y-3">
              <div class="grid gap-3 sm:grid-cols-3">
                <label class="block"><span class="label mb-1 block">Lieferant</span>
                  <select v-model="ag.lieferant" class="field"><option value="">– wählen –</option><option v-for="l in lieferanten" :key="l.id" :value="l.name">{{ l.name }}</option></select>
                </label>
                <label class="block"><span class="label mb-1 block">Anfrage / Bestellung</span><input v-model="ag.bestellung" class="field" :placeholder="ag.anfrageId || 'z. B. Bestellnummer'" /></label>
              </div>
              <div class="rounded-xl bg-surface2 p-3">
                <div class="mb-2 flex items-center justify-between text-xs text-mute"><span>Sendungen (auch Teilmengen)</span><span class="tnum">noch nicht gesendet: {{ nochNichtGesendet(fb, ag) }} Stk</span></div>
                <div v-auto-animate class="space-y-1.5">
                  <div v-for="s in ag.sendungen" :key="s.id" class="flex flex-wrap items-center gap-2 rounded-lg bg-surface px-3 py-2 text-sm">
                    <span class="w-16 font-semibold tnum">{{ s.menge }} Stk</span>
                    <span class="text-xs text-mute">weg {{ tag(s.datumWeg) }} · zurück {{ tag(s.datumZurueck) }}</span>
                    <span class="rounded-full px-2 py-0.5 text-[11px]" :class="s.datumZurueck ? 'bg-surface2 text-ok' : s.datumWeg ? 'bg-surface2 text-warn' : 'bg-surface2 text-mute'">{{ sendungStatus(s) }}</span>
                    <span v-if="s.abgehakt" class="text-[11px] text-mute">mit abgehakt</span>
                    <RouterLink v-if="s.lieferschein" :to="`/lieferscheine/${s.lieferschein}`" class="inline-flex items-center gap-1 text-xs text-accent hover:underline tnum" title="Lieferschein an den Lieferanten"><Truck :size="12" /> {{ s.lieferschein }}</RouterLink>
                    <span class="ml-auto flex gap-1.5">
                      <button v-if="!s.datumWeg && !s.lieferschein" class="btn !py-1 !text-xs" title="Lieferschein an den Lieferanten für diese Sendung" @click="externOeffnen(ag, s.id)"><Truck :size="13" /> Lieferschein</button>
                      <button v-if="!s.datumWeg" class="btn !py-1 !text-xs" @click="f.sendungWeg(fb.id, ag.id, s.id)"><Send :size="13" /> Ware weg</button>
                      <button v-else-if="!s.datumZurueck" class="btn btn-primary !py-1 !text-xs" @click="f.sendungZurueck(fb.id, ag.id, s.id)"><PackageCheck :size="13" /> Ware zurück</button>
                      <button v-if="!s.lieferschein" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:text-accent" title="Sendung entfernen" @click="f.sendungLoeschen(fb.id, ag.id, s.id)"><X :size="14" /></button>
                    </span>
                  </div>
                </div>
                <div v-if="nochNichtGesendet(fb, ag) > 0" class="mt-2.5 flex flex-wrap items-end gap-2">
                  <NumField v-model="sendMenge[ag.id]" label="Menge der Sendung" unit="Stk" :decimals="0" class="w-40" :hint="`Rest ${nochNichtGesendet(fb, ag)}`" />
                  <button class="btn btn-primary" title="Lieferschein an den Lieferanten; weitere Bauteile für ihn lassen sich dazunehmen" @click="externOeffnen(ag)"><Truck :size="15" /> Lieferschein an Lieferanten</button>
                  <button class="btn" title="Ohne Lieferschein, nur in der Fertigung vermerken" @click="sendungAnlegen(ag)"><Plus :size="15" /> Sendung ohne Lieferschein</button>
                  <span class="pb-2 text-xs text-mute">Leer lassen = alles, was noch fehlt.</span>
                </div>
              </div>
            </div>

            <ProgrammListe v-if="ag.typ === 'intern' || programme.ag(ag.id)?.programme.length" class="mt-4" :ag="ag" :programme="programme" />

            <!-- Fortschritt und Buchen -->
            <div class="mt-4 rounded-xl bg-surface2 p-3.5">
              <div class="mb-1.5 flex justify-between text-xs"><span class="text-mute">Gebucht</span><span class="font-medium tnum">{{ ag.gebucht }} / {{ fb.menge }} Stk<template v-if="ag.gebucht > fb.menge"> · <span class="text-ok">+{{ ag.gebucht - fb.menge }} Überproduktion</span></template></span></div>
              <div class="h-2 overflow-hidden rounded-full bg-line"><div class="h-full rounded-full transition-all duration-500" :class="ag.gebucht >= fb.menge ? 'bg-ok' : 'bg-accent'" :style="{ width: Math.min(100, (ag.gebucht / fb.menge) * 100) + '%' }" /></div>
              <div v-if="ag.typ === 'intern'" class="mt-3 flex flex-wrap items-end gap-2">
                <NumField v-model="buchMenge[ag.id]" label="Menge buchen" unit="Stk" :decimals="0" class="w-36" />
                <button class="btn btn-primary" :disabled="!buchMenge[ag.id]" :class="!buchMenge[ag.id] ? 'pointer-events-none opacity-40' : ''" @click="buchen(ag)">Buchen</button>
                <button class="btn" @click="buchen(ag, 1)">+1</button>
                <button class="btn" @click="buchen(ag, 5)">+5</button>
                <button class="btn" @click="buchen(ag, 10)">+10</button>
                <button v-if="rest(ag) > 0" class="btn" @click="buchen(ag, rest(ag))">Rest ({{ rest(ag) }})</button>
              </div>
              <p v-if="ag.serie && fb.serienVon" class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg bg-surface px-3 py-2 text-xs">
                <span class="inline-flex items-center gap-1 text-mute"><Hash :size="12" /> Seriennummern</span>
                <span v-if="erledigt(fb.serienVon, fb.serienBis, ag.gebucht)" class="text-ok">angebracht: <span class="font-semibold tnum">{{ bereichText(erledigt(fb.serienVon, fb.serienBis, ag.gebucht).von, erledigt(fb.serienVon, fb.serienBis, ag.gebucht).bis, fb.serienStellen) }}</span></span>
                <span v-if="serieOffen(fb.serienVon, fb.serienBis, ag.gebucht)" class="text-warn">noch offen: <span class="font-semibold tnum">{{ bereichText(serieOffen(fb.serienVon, fb.serienBis, ag.gebucht).von, serieOffen(fb.serienVon, fb.serienBis, ag.gebucht).bis, fb.serienStellen) }}</span></span>
              </p>
              <div v-if="ag.typ === 'intern' && (zeitGemeldet(ag) || ag.gebucht >= fb.menge)" class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg bg-surface px-3 py-2 text-xs">
                <span class="inline-flex items-center gap-1 font-medium"><Timer :size="13" class="text-accent" /> Ist-Zeiten</span>
                <template v-if="zeitGemeldet(ag)">
                  <span>Rüsten <strong class="tnum">{{ minText(ag.istRuestMin) }}</strong></span>
                  <span>Bearbeiten <strong class="tnum">{{ minText(ag.istBearbMin) }}</strong></span>
                  <span class="text-mute">geplant {{ minText(sollMinuten(ag, Math.max(ag.gebucht, fb.menge))) }}</span>
                  <span v-if="abweichung(ag) !== null" class="rounded-full px-2 py-0.5 font-medium tnum" :class="abweichung(ag) > 10 ? 'bg-accent-soft text-accent' : abweichung(ag) < -10 ? 'bg-surface2 text-ok' : 'bg-surface2 text-mute'">{{ abweichung(ag) > 0 ? '+' : '' }}{{ abweichung(ag) }} %</span>
                  <span class="text-mute">{{ ag.istVon }} · {{ zeit(ag.istAm) }}</span>
                </template>
                <span v-else class="inline-flex items-center gap-1 text-warn"><AlertTriangle :size="12" /> Zeiten fehlen</span>
                <button class="btn ml-auto !py-0.5 !text-xs" @click="f.zeitenMelden(fb.id, [ag.id])">{{ zeitGemeldet(ag) ? 'Ändern' : 'Nachtragen' }}</button>
              </div>
              <p v-if="i > 0 && ag.typ === 'intern' && ag.gebucht < fb.menge" class="mt-2 text-xs text-mute">Wird hier gebucht, gelten die Arbeitsgänge davor automatisch als abgehakt. Beim Abschließen werden die Zeiten abgefragt.</p>
              <p v-else-if="ag.typ === 'fremd'" class="mt-2 text-xs text-mute">Gebucht wird, was vom Lieferanten zurück ist.</p>
            </div>
          </article>
        </div>
      </section>

      <!-- Rechte Spalte: Rohmaterial oben -->
      <aside class="space-y-4">
        <FertigungMaterial :fb="fb" />
        <FertigungSerien :fb="fb" />

        <section class="card p-5">
          <h3 class="mb-4 flex items-center gap-2 text-sm font-semibold"><NotebookPen :size="16" class="text-accent" /> Prüfung und Notizen</h3>
          <label class="block"><span class="label mb-1 block">Prüfmaße und Qualität</span><textarea v-model="fb.notizen.pruefmasse" rows="3" class="field resize-y" placeholder="Gemessene Werte, Auffälligkeiten …" /></label>
          <label class="mt-3 block"><span class="label mb-1 block">Bemerkungen Fertigung</span><textarea v-model="fb.notizen.bemerkungen" rows="3" class="field resize-y" /></label>
        </section>

        <section class="card p-5">
          <h3 class="mb-3 flex items-center gap-2 text-sm font-semibold"><History :size="16" class="text-accent" /> Buchungen</h3>
          <ul v-auto-animate class="space-y-1.5">
            <li v-for="b in fb.buchungen" :key="b.id" class="group flex items-center gap-3 rounded-lg px-2 py-1.5 text-sm hover:bg-surface2">
              <span class="w-14 shrink-0 text-xs text-mute tnum">{{ zeit(b.zeit) }}</span>
              <span class="min-w-0 flex-1 truncate">{{ b.agName }}<span v-if="b.auto" class="ml-1.5 text-[11px] text-mute">abgehakt</span></span>
              <span class="font-medium tnum">+{{ b.menge }}</span>
              <button class="grid h-6 w-6 place-items-center rounded-md text-mute opacity-0 transition hover:text-accent group-hover:opacity-100" title="Buchung stornieren" @click="f.buchungLoeschen(fb.id, b.id)"><Trash2 :size="13" /></button>
            </li>
          </ul>
          <p v-if="!fb.buchungen.length" class="py-4 text-center text-xs text-mute">Noch keine Buchungen.</p>
        </section>
      </aside>
    </div>
    <ExternLieferscheinDialog v-if="externDialog" v-bind="externDialog" @schliessen="externDialog = null" @angelegt="externAngelegt" />
  </div>

  <div v-else class="card mx-auto grid max-w-lg place-items-center p-14 text-center">
    <p class="font-medium">Fertigungsbauteil nicht gefunden</p>
    <RouterLink to="/fertigung" class="btn mt-4">Zur Fertigung</RouterLink>
  </div>
</template>
