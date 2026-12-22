<script setup>
// Liefertermin-Abfrage eines Kunden beantworten (Liste der offenen Bestellungen im Mailtext, gelbe Felder ausfüllen).
// Je Bestellposition: Bauteil mit Bild, unser Auftrag und Fertigungsbauteil (Klick springt hin), Lieferstand mit
// Lieferscheinen, Arbeitsgänge, Termine (Bedarf des Kunden, Liefertermin bei uns, Fertig bis) und die Antwort:
// Liefermenge und Avisiertes Lieferdatum, vorbelegt aus unseren Daten, mit Teillieferungen (eine Zeile je Lieferung).
// Die Antwort geht als Antwort auf dieselbe Mail zurück, in der Tabelle des Kunden sind nur die gelben Felder ausgefüllt.
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { CalendarClock, ArrowLeft, Mail, Plus, Trash2, Send, Save, AlertTriangle, CheckCircle2, Circle, Loader, Truck, Factory, ClipboardList, Search, X, Reply, PackageCheck, CircleDashed, Undo2, ArrowRight } from '@lucide/vue';
import { call } from '../data/api.js';
import PartImage from '../components/PartImage.vue';
import MailHtml from '../components/MailHtml.vue';
import Toggle from '../components/Toggle.vue';
import StatusBadge from '../components/StatusBadge.vue';
import { useMail } from '../stores/mail.js';
import { useUi } from '../stores/ui.js';
import { gruppeStand, summe, abweichung } from '../lib/terminabfrage.js';
import DatumFeld from '../components/DatumFeld.vue';
import MailFeld from '../components/MailFeld.vue';

const route = useRoute();
const router = useRouter();
const ui = useUi();
const mail = useMail();

const t = ref(null);
const antworten = ref({});
const gespeichert = ref('');
const speichert = ref(false);
const mailOffen = ref(lesen('cnc_one_terminabfrage_mail') === '1');
const mailHtml = ref('');
const filter = ref('alle');
const suche = ref('');

function lesen(k) { try { return localStorage.getItem(k); } catch { return null; } }
function merken(k, w) { try { localStorage.setItem(k, w); } catch { /* egal */ } }
watch(mailOffen, (w) => merken('cnc_one_terminabfrage_mail', w ? '1' : '0'));

const kopie = (x) => JSON.parse(JSON.stringify(x));

async function laden() {
  try {
    const r = await call('cnc_one.api.terminabfrage.laden', { id: route.params.id });
    einsetzen(r);
    const d = await call('cnc_one.api.mail.detail', { id: route.params.id });
    const eingang = (d.nachrichten || []).filter((n) => n.richtung === 'Eingang' && n.html);
    mailHtml.value = eingang.length ? eingang[eingang.length - 1].html : '';
  } catch (e) {
    ui.toast(e.message, 'warn');
  }
}

function einsetzen(r) {
  t.value = r;
  const a = {};
  for (const g of r.gruppen) a[g.schluessel] = kopie(g.antwort ?? (g.vorschlag?.length ? g.vorschlag : g.bisher.length ? g.bisher : [{ menge: null, datum: '' }]));
  antworten.value = a;
  gespeichert.value = JSON.stringify(a);
}

// An den Server nur ausgefüllte Lieferungen; eine Zeile ganz ohne Angaben geht so zurück, wie der Kunde sie geschickt hat
function fuerServer() {
  const out = {};
  for (const [k, liste] of Object.entries(antworten.value)) {
    const voll = liste.filter((e) => (e.menge !== null && e.menge !== '') || e.datum);
    if (voll.length) out[k] = voll.map((e) => ({ menge: Number(e.menge) || 0, datum: e.datum || '' }));
  }
  return out;
}

const geaendert = computed(() => t.value && JSON.stringify(antworten.value) !== gespeichert.value);

// automatisch zwischenspeichern
let zeitgeber = null;
watch(antworten, () => {
  if (!geaendert.value) return;
  clearTimeout(zeitgeber);
  zeitgeber = setTimeout(speichern, 1500);
}, { deep: true });
async function speichern() {
  if (!geaendert.value || speichert.value) return;
  speichert.value = true;
  const stand = JSON.stringify(antworten.value);
  try {
    await call('cnc_one.api.terminabfrage.speichern', { id: route.params.id, zeilen: fuerServer() });
    gespeichert.value = stand;
  } catch (e) {
    ui.toast(`Nicht gespeichert: ${e.message}`, 'warn');
  } finally {
    speichert.value = false;
  }
}
onBeforeUnmount(() => { clearTimeout(zeitgeber); if (geaendert.value) speichern(); });

const gruppen = computed(() => (t.value?.gruppen ?? []).map((g) => ({ ...g, stand: gruppeStand(g, antworten.value[g.schluessel] ?? []) })));
const zaehler = computed(() => {
  const z = { alle: gruppen.value.length, geaendert: 0, ueberfaellig: 0, offen: 0, teil: 0, fehlt: 0 };
  for (const g of gruppen.value) {
    if (g.stand.geaendert) z.geaendert++;
    if (g.stand.ueberfaellig) z.ueberfaellig++;
    if (!g.auftrag) z.fehlt++;
    if (g.stand.teillieferung) z.teil++;
    if (g.stand.mengeWarnung) z.offen++;
  }
  return z;
});
const FILTER = [
  { id: 'alle', label: 'Alle', passt: () => true },
  { id: 'geaendert', label: 'Anders als bisher', passt: (g) => g.stand.geaendert },
  { id: 'ueberfaellig', label: 'Termin überschritten', passt: (g) => g.stand.ueberfaellig },
  { id: 'teil', label: 'Teillieferung', passt: (g) => g.stand.teillieferung },
  { id: 'offen', label: 'Menge prüfen', passt: (g) => g.stand.mengeWarnung },
  { id: 'fehlt', label: 'Nicht zugeordnet', passt: (g) => !g.auftrag },
];
// Bestellnummern des Kunden mit Anzahl Positionen (Filter)
const bestellung = ref('');
const bestellungen = computed(() => {
  const m = new Map();
  for (const g of gruppen.value) m.set(g.kunde.bestellung, (m.get(g.kunde.bestellung) || 0) + 1);
  return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([nr, n]) => ({ nr, n }));
});
const sichtbar = computed(() => {
  const f = FILTER.find((x) => x.id === filter.value);
  const s = suche.value.trim().toLowerCase();
  return gruppen.value.filter((g) => f.passt(g) && (!bestellung.value || g.kunde.bestellung === bestellung.value) && (!s || [g.kunde.bestellung, g.kunde.material, g.kunde.bezeichnung, g.auftrag?.id, g.auftrag?.teil.name, g.auftrag?.teil.teilenummer].some((x) => (x || '').toLowerCase().includes(s))));
});

function teillieferung(g) {
  const liste = antworten.value[g.schluessel];
  const rest = Math.max(0, (g.auftrag ? g.auftrag.bestellt - g.auftrag.geliefert : g.kunde.bestellmenge || 0) - summe(liste));
  // die leere Anfangszeile einer nicht zugeordneten Position wird die erste Lieferung
  if (liste.length === 1 && liste[0].menge === null && !liste[0].datum) { liste[0].menge = rest; return; }
  liste.push({ menge: rest, datum: liste[liste.length - 1]?.datum || '' });
}
function entfernen(g, i) { antworten.value[g.schluessel].splice(i, 1); }
function zuruecksetzen(g) { antworten.value[g.schluessel] = kopie(g.vorschlag?.length ? g.vorschlag : g.bisher); }

const tag = (iso) => (iso ? new Date(iso + 'T00:00:00').toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }) : '–');
const kurz = (iso) => (iso ? new Date(iso + 'T00:00:00').toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' }) : '–');
const zeit = (iso) => (iso ? new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
const heute = new Date().toISOString().slice(0, 10);
const prozent = (a, b) => (b > 0 ? Math.min(100, Math.round((a / b) * 100)) : 0);
// Wo die Teile gerade stehen: erster Arbeitsgang, der noch nicht fertig ist
const aktuellIndex = (fb) => fb.arbeitsgaenge.findIndex((a) => a.status !== 'Fertig');

// ---- Senden
const dialog = ref(null);
const sendet = ref(false);
const uebernehmen = ref(true);
async function vorschau() {
  await speichern();
  try {
    dialog.value = await call('cnc_one.api.terminabfrage.vorschau', { id: route.params.id, zeilen: fuerServer() });
  } catch (e) {
    ui.toast(e.message, 'warn');
  }
}
// Text im Dialog geändert: Vorschau links nachziehen
let vorschauZeit = null;
watch(() => dialog.value?.text, (neu, alt) => {
  if (neu === undefined || alt === undefined) return;
  clearTimeout(vorschauZeit);
  vorschauZeit = setTimeout(async () => {
    try {
      const r = await call('cnc_one.api.terminabfrage.vorschau', { id: route.params.id, zeilen: fuerServer(), text: neu });
      if (dialog.value) dialog.value.html = r.html;
    } catch { /* Vorschau ist nicht wichtig */ }
  }, 600);
});
async function senden() {
  sendet.value = true;
  try {
    const v = dialog.value;
    const r = await call('cnc_one.api.terminabfrage.senden', { id: route.params.id, an: v.an, cc: v.cc, betreff: v.betreff, text: v.text, zeilen: fuerServer(), uebernehmen: uebernehmen.value ? 1 : 0 });
    einsetzen(r);
    dialog.value = null;
    mail.laden();
    ui.toast(`Antwort an ${v.an} geschickt` + (r.termineGeaendert ? ` · ${r.termineGeaendert} Liefertermin${r.termineGeaendert === 1 ? '' : 'e'} in den Aufträgen geändert` : ''), 'ok');
    if (r.hinweis) ui.toast(r.hinweis, 'warn');
  } catch (e) {
    ui.toast(`Nicht gesendet: ${e.message}`, 'warn');
  } finally {
    sendet.value = false;
  }
}
const termineAnders = computed(() => gruppen.value.filter((g) => g.auftrag && g.sicher && g.stand.terminNeu && g.stand.terminNeu !== g.auftrag.termin).length);

onMounted(laden);
watch(() => route.params.id, (id, alt) => { if (id && alt && id !== alt) { t.value = null; laden(); } });
</script>

<template>
  <div class="mx-auto max-w-[1800px] px-4 py-5 sm:px-6">
    <div v-if="!t" class="flex items-center gap-2 p-6 text-sm text-mute"><Loader :size="15" class="animate-spin" /> Liste wird gelesen und mit den Aufträgen abgeglichen …</div>
    <template v-else>
      <!-- Kopf -->
      <section class="card mb-4 p-5">
        <div class="flex flex-wrap items-start gap-3">
          <div class="min-w-0 flex-1">
            <RouterLink :to="`/posteingang/${t.id}`" class="mb-1 inline-flex items-center gap-1 text-xs text-mute hover:text-ink"><ArrowLeft :size="13" /> Zur Mail im Posteingang</RouterLink>
            <h1 class="flex items-center gap-2 text-xl font-semibold tracking-tight"><CalendarClock :size="20" class="text-accent" /> Liefertermine beantworten</h1>
            <p class="mt-0.5 text-sm text-mute">
              <strong class="text-ink">{{ t.kundeName || 'Kunde nicht zugeordnet' }}</strong> · {{ t.nachricht.betreff }} · {{ t.nachricht.vonName }} · {{ zeit(t.nachricht.datum) }}
            </p>
            <p v-if="t.gesendetAm" class="mt-2 inline-flex items-center gap-1.5 rounded-full bg-ok/10 px-2.5 py-1 text-xs text-ok"><CheckCircle2 :size="13" /> Beantwortet am {{ zeit(t.gesendetAm) }} an {{ t.gesendetAn }}</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-xs text-mute">
              <template v-if="speichert"><Loader :size="12" class="inline animate-spin" /> speichert …</template>
              <template v-else-if="geaendert">nicht gespeichert</template>
              <template v-else-if="t.gespeichertAm">gespeichert</template>
            </span>
            <button class="btn !py-1.5 text-sm" :class="mailOffen ? '!border-accent !text-accent' : ''" @click="mailOffen = !mailOffen"><Mail :size="15" /> {{ mailOffen ? 'Mail ausblenden' : 'Mail daneben' }}</button>
            <button class="btn !py-1.5 text-sm" :disabled="!geaendert" @click="speichern"><Save :size="15" /> Speichern</button>
            <button class="btn btn-primary !py-1.5 text-sm" @click="vorschau"><Send :size="15" /> {{ t.gesendetAm ? 'Erneut antworten' : 'Antwort ansehen und senden' }}</button>
          </div>
        </div>
        <!-- Kennzahlen = Filter -->
        <div class="mt-4 flex flex-wrap items-center gap-2">
          <button v-for="f in FILTER" :key="f.id" class="chip" :class="[filter === f.id ? 'chip-aktiv' : '', f.id === 'ueberfaellig' && zaehler[f.id] ? 'chip-warn' : '', f.id === 'fehlt' && zaehler[f.id] ? 'chip-warn' : '']" @click="filter = f.id">
            {{ f.label }} <span class="tnum opacity-70">{{ zaehler[f.id] }}</span>
          </button>
          <select v-model="bestellung" class="field ml-auto !w-auto !py-1.5 text-sm" title="Nach Bestellnummer filtern">
            <option value="">Alle Bestellungen ({{ bestellungen.length }})</option>
            <option v-for="b in bestellungen" :key="b.nr" :value="b.nr">{{ b.nr }} · {{ b.n }} Pos.</option>
          </select>
          <label class="relative">
            <Search :size="14" class="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-mute" />
            <input v-model="suche" class="field !py-1.5 !pl-8 text-sm" placeholder="Bestellung, Teil, Auftrag …" />
            <button v-if="suche" class="absolute right-2 top-1/2 -translate-y-1/2 text-mute" @click="suche = ''"><X :size="14" /></button>
          </label>
        </div>
      </section>

      <div class="grid gap-4" :class="mailOffen ? 'xl:grid-cols-[minmax(0,40%)_minmax(0,1fr)]' : ''">
        <aside v-if="mailOffen" class="card h-fit max-h-[calc(100vh-7rem)] overflow-auto p-4 xl:sticky xl:top-4">
          <p class="mb-2 text-xs text-mute">So kam die Liste vom Kunden</p>
          <MailHtml v-if="mailHtml" :html="mailHtml" />
        </aside>

        <div class="space-y-2.5">
          <p v-if="!sichtbar.length" class="card p-6 text-sm text-mute">Keine Zeile passt zum Filter.</p>
          <article v-for="g in sichtbar" :key="g.schluessel" class="card zeile p-3.5" :class="!g.auftrag ? 'zeile-fehlt' : g.stand.ueberfaellig ? 'zeile-warn' : ''">
            <div class="grid items-start gap-x-5 gap-y-3 md:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] 2xl:grid-cols-[minmax(0,1.3fr)_minmax(0,0.9fr)_minmax(0,1fr)_minmax(0,1.15fr)]">
              <!-- Bauteil und Bestellung -->
              <div class="flex min-w-0 gap-3">
                <component :is="g.auftrag ? 'RouterLink' : 'div'" :to="g.auftrag ? `/auftraege/${g.auftrag.id}` : undefined" class="shrink-0" :title="g.auftrag ? `Auftrag ${g.auftrag.id} öffnen` : ''">
                  <PartImage :teil="g.auftrag?.teil ?? { name: g.kunde.bezeichnung, teilenummer: g.kunde.material }" :bild="g.auftrag?.teil.bild || ''" :groesse="76" />
                </component>
                <div class="min-w-0">
                  <component :is="g.auftrag ? 'RouterLink' : 'div'" :to="g.auftrag ? `/auftraege/${g.auftrag.id}` : undefined" class="block truncate font-semibold hover:text-accent">{{ g.kunde.material || g.auftrag?.teil.teilenummer }}</component>
                  <p class="truncate text-sm text-mute">{{ g.auftrag?.teil.name || g.kunde.bezeichnung }}</p>
                  <p class="mt-1 text-xs text-mute tnum">Bestellung <span class="text-ink">{{ g.kunde.bestellung }}</span> · Pos. {{ g.kunde.position }} · {{ g.kunde.bestellmenge ?? '–' }} {{ g.kunde.einheit }}</p>
                  <div class="mt-1.5 flex flex-wrap gap-1.5">
                    <RouterLink v-if="g.auftrag" :to="`/auftraege/${g.auftrag.id}`" class="marke"><ClipboardList :size="12" /> {{ g.auftrag.id }}</RouterLink>
                    <RouterLink v-if="g.auftrag?.fertigung" :to="`/fertigung/${g.auftrag.fertigung.id}`" class="marke"><Factory :size="12" /> {{ g.auftrag.fertigung.id }}</RouterLink>
                    <span v-if="!g.auftrag" class="marke !border-warn/50 !text-warn"><AlertTriangle :size="12" /> nicht zugeordnet</span>
                  </div>
                  <p v-if="g.grund" class="mt-1 flex items-start gap-1 text-xs" :class="g.sicher ? 'text-mute' : 'text-warn'"><AlertTriangle v-if="!g.sicher" :size="12" class="mt-0.5 shrink-0" />{{ g.grund }}</p>
                </div>
              </div>

              <!-- Lieferstand -->
              <div v-if="g.auftrag" class="min-w-0 text-sm">
                <p class="label mb-1">Lieferstand</p>
                <div class="flex items-baseline justify-between gap-2 tnum"><span><strong>{{ g.auftrag.geliefert }}</strong> / {{ g.auftrag.bestellt }} geliefert</span><StatusBadge :status="g.auftrag.lieferstatus === 'Nicht geliefert' ? 'Offen' : g.auftrag.lieferstatus" /></div>
                <div class="balken mt-1.5"><div :style="{ width: prozent(g.auftrag.geliefert, g.auftrag.bestellt) + '%' }" /></div>
                <div v-if="g.auftrag.lieferscheine.length" class="mt-1.5 flex flex-wrap gap-1.5">
                  <RouterLink v-for="ls in g.auftrag.lieferscheine" :key="ls.id" :to="`/lieferscheine/${ls.id}`" class="marke" :title="ls.status"><Truck :size="12" /> {{ ls.menge }} Stk · {{ kurz(ls.datum) }}</RouterLink>
                </div>
              </div>

              <!-- Fertigung -->
              <div v-if="g.auftrag" class="min-w-0 text-sm">
                <p class="label mb-1">Fertigung</p>
                <template v-if="g.auftrag.fertigung">
                  <div class="flex items-baseline justify-between gap-2 tnum">
                    <span><strong>{{ g.auftrag.fertigung.produziert }}</strong> / {{ g.auftrag.fertigung.menge }} fertig</span>
                    <StatusBadge :status="g.auftrag.fertigung.status" />
                  </div>
                  <p class="mt-1.5 text-xs">
                    <template v-if="!g.auftrag.fertigung.arbeitsgaenge.length"><span class="text-mute">keine Arbeitsgänge</span></template>
                    <template v-else-if="aktuellIndex(g.auftrag.fertigung) < 0"><span class="text-ok">alle Arbeitsgänge erledigt</span></template>
                    <template v-else>Gerade bei <strong class="text-warn">{{ g.auftrag.fertigung.arbeitsgaenge[aktuellIndex(g.auftrag.fertigung)].name }}</strong></template>
                  </p>
                </template>
                <p v-else class="text-xs text-mute">Noch nicht in der Fertigung</p>
              </div>

              <!-- ohne Auftrag: Platz halten, damit die Antwort rechts bündig steht -->
              <div v-if="!g.auftrag" class="hidden text-xs text-mute 2xl:col-span-2 2xl:block">
                <p class="label mb-1">Bei uns</p>
                <p>Keine passende Auftragsposition. Die Zeile geht so zurück, wie sie eingetragen ist.</p>
              </div>

              <!-- Termine und Antwort -->
              <div class="min-w-0 md:col-span-2 2xl:col-span-1">
                <div class="mb-1.5 grid grid-cols-3 gap-2 text-xs">
                  <div><p class="label">Bedarf Kunde</p><p class="tnum" :class="g.kunde.bedarf && g.kunde.bedarf < heute ? 'text-warn' : ''">{{ tag(g.kunde.bedarf) }}</p></div>
                  <div><p class="label">Liefertermin</p><p class="tnum">{{ tag(g.auftrag?.termin) }}</p></div>
                  <div><p class="label">Fertig bis</p><p class="tnum" :title="g.auftrag?.fertigung?.fertigBisFest ? 'in der Fertigung von Hand gesetzt' : 'Liefertermin minus Versandvorlauf'">{{ tag(g.auftrag?.fertigung?.fertigBis) }}<span v-if="g.auftrag?.fertigung?.fertigBisFest"> ✎</span></p></div>
                </div>
                <div class="antwort">
                  <div class="mb-1 flex items-center justify-between text-[11px] text-mute">
                    <span>Antwort an den Kunden</span>
                    <span v-if="g.bisher.length" class="tnum" :title="'So steht es bisher in der Liste des Kunden'">bisher: <template v-for="(b, i) in g.bisher" :key="i">{{ i ? ' + ' : '' }}{{ b.menge ?? '–' }} am {{ kurz(b.datum) }}</template></span>
                  </div>
                  <div v-for="(e, i) in antworten[g.schluessel]" :key="i" class="mb-1 flex items-center gap-1.5">
                    <input v-model.number="e.menge" type="number" min="0" class="field gelb !w-20 !px-2 !py-1 text-right text-sm tnum" title="Liefermenge" />
                    <span class="text-xs text-mute">{{ g.kunde.einheit || 'Stk' }} am</span>
                    <DatumFeld v-model="e.datum" class="gelb !w-44 !pl-2 !py-1 text-sm tnum" title="Avisiertes Lieferdatum" klein />
                    <button v-if="antworten[g.schluessel].length > 1" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-accent" title="Teillieferung entfernen" @click="entfernen(g, i)"><Trash2 :size="14" /></button>
                  </div>
                  <div class="mt-1 flex flex-wrap items-center gap-2 text-xs">
                    <button class="inline-flex items-center gap-1 text-accent hover:underline" @click="teillieferung(g)"><Plus :size="13" /> Teillieferung</button>
                    <button v-if="g.stand.geaendertGegenVorschlag && g.vorschlag?.length" class="inline-flex items-center gap-1 text-mute hover:text-ink" title="Zurück auf den Vorschlag aus unseren Daten" @click="zuruecksetzen(g)"><Undo2 :size="13" /> Vorschlag</button>
                    <span v-if="g.stand.geaendert" class="rounded-full bg-accent-soft px-2 py-0.5 text-accent">anders als bisher</span>
                    <span v-if="g.stand.mengeWarnung" class="text-warn">{{ g.stand.mengeWarnung }}</span>
                    <span v-if="g.hinweis" class="inline-flex items-center gap-1" :class="g.stand.ueberfaellig ? 'text-warn' : 'text-mute'"><PackageCheck v-if="g.hinweis === 'Vollständig geliefert'" :size="13" /><AlertTriangle v-else :size="12" />{{ g.hinweis }}</span>
                  </div>
                </div>
              </div>
            </div>
            <!-- Arbeitsgänge als Kette: wo die Teile gerade stehen, Menge je Arbeitsgang, am Ende die Lieferung -->
            <RouterLink v-if="g.auftrag?.fertigung?.arbeitsgaenge.length" :to="`/fertigung/${g.auftrag.fertigung.id}`" class="kette mt-3" title="Fertigungsbauteil öffnen">
              <template v-for="(a, i) in g.auftrag.fertigung.arbeitsgaenge" :key="i">
                <ArrowRight v-if="i" :size="15" class="shrink-0" :class="a.gebucht > 0 || g.auftrag.fertigung.arbeitsgaenge[i - 1].status === 'Fertig' ? 'text-ok' : 'text-line'" />
                <div class="schritt" :class="[a.status === 'Fertig' ? 'schritt-fertig' : '', i === aktuellIndex(g.auftrag.fertigung) ? 'schritt-aktuell' : '']" :title="`${a.name}: ${a.status}${a.maschine ? ' · ' + a.maschine : ''}${a.lieferant ? ' · ' + a.lieferant : ''}`">
                  <div class="flex items-center gap-1 whitespace-nowrap text-xs font-medium">
                    <CheckCircle2 v-if="a.status === 'Fertig'" :size="12" /><CircleDashed v-else-if="i === aktuellIndex(g.auftrag.fertigung)" :size="12" /><Circle v-else :size="12" />
                    <Truck v-if="a.typ === 'Fremd'" :size="12" />{{ a.name }}
                  </div>
                  <div class="whitespace-nowrap text-[11px] tnum"><strong>{{ a.gebucht }}</strong> / {{ g.auftrag.fertigung.menge }} Stk</div>
                  <div class="schritt-balken"><div :style="{ width: prozent(a.gebucht, g.auftrag.fertigung.menge) + '%' }" /></div>
                </div>
              </template>
              <ArrowRight :size="15" class="shrink-0" :class="g.auftrag.geliefert > 0 ? 'text-ok' : 'text-line'" />
              <div class="schritt" :class="g.auftrag.geliefert >= g.auftrag.bestellt ? 'schritt-fertig' : ''">
                <div class="flex items-center gap-1 whitespace-nowrap text-xs font-medium"><Truck :size="12" /> Geliefert</div>
                <div class="whitespace-nowrap text-[11px] tnum"><strong>{{ g.auftrag.geliefert }}</strong> / {{ g.auftrag.bestellt }} Stk</div>
                <div class="schritt-balken"><div :style="{ width: prozent(g.auftrag.geliefert, g.auftrag.bestellt) + '%' }" /></div>
              </div>
            </RouterLink>
          </article>

          <!-- Bei uns offen, aber nicht in der Liste des Kunden -->
          <section v-if="t.fehlend.length" class="card p-4">
            <h2 class="mb-1 flex items-center gap-2 text-sm font-semibold"><AlertTriangle :size="15" class="text-warn" /> Bei uns offen, aber nicht in der Liste des Kunden</h2>
            <p class="mb-3 text-xs text-mute">Diese Positionen sind bei uns noch nicht vollständig geliefert, stehen aber nicht in der Übersicht (schon geliefert und nicht gebucht, storniert oder unter anderer Bestellnummer?).</p>
            <div class="grid gap-2 sm:grid-cols-2 2xl:grid-cols-3">
              <RouterLink v-for="f in t.fehlend" :key="f.auftragId + f.posKey" :to="`/auftraege/${f.auftragId}`" class="flex items-center gap-3 rounded-xl border border-line p-2.5 hover:border-accent">
                <PartImage :teil="f.teil" :bild="f.teil.bild" :groesse="44" />
                <div class="min-w-0 text-sm">
                  <p class="truncate font-medium">{{ f.teil.teilenummer || f.teil.name }}</p>
                  <p class="truncate text-xs text-mute tnum">{{ f.auftragId }} · Best. {{ f.bestellnr || '–' }} {{ f.bestellposition }} · {{ f.geliefert }}/{{ f.bestellt }} geliefert · LT {{ tag(f.termin) }}</p>
                </div>
              </RouterLink>
            </div>
          </section>
        </div>
      </div>
    </template>

    <!-- Antwort ansehen und senden -->
    <Teleport to="body">
      <div v-if="dialog" class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="dialog = null">
        <div class="card flex h-[94vh] w-[min(1500px,97vw)] flex-col overflow-hidden shadow-2xl">
          <header class="flex items-center justify-between border-b border-line px-6 py-4">
            <div>
              <h2 class="text-base font-semibold">Antwort auf die Liefertermin-Abfrage</h2>
              <p class="text-xs text-mute">{{ t.kundeName }} · {{ dialog.zeilen }} Zeilen ausgefüllt<template v-if="dialog.absender"> · von {{ dialog.absender }}</template></p>
            </div>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="dialog = null"><X :size="18" /></button>
          </header>
          <div class="grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)_auto] lg:grid-cols-[minmax(0,1fr)_420px] lg:grid-rows-1">
            <section class="min-h-[40vh] overflow-auto border-b border-line bg-surface2/50 p-4 lg:border-b-0 lg:border-r">
              <p class="mb-2 text-xs text-mute">So geht die Mail raus: unsere Antwort mit der ausgefüllten Liste (nur die gelben Felder, Teillieferung = kopierte Zeile), darunter die Mail des Kunden</p>
              <MailHtml :html="dialog.html" />
            </section>
            <div class="min-h-0 space-y-3 overflow-auto px-6 py-5">
              <p class="flex items-center gap-2 rounded-xl bg-accent-soft/60 px-3 py-2 text-sm"><Reply :size="15" class="shrink-0 text-accent" /> Antwort auf die Mail von <strong>{{ t.nachricht.vonName }}</strong>, im selben Verlauf</p>
              <p v-if="!dialog.bereit" class="flex items-start gap-2 rounded-xl bg-warn/10 px-3 py-2 text-sm text-warn"><AlertTriangle :size="15" class="mt-0.5 shrink-0" /> Die Mail-Anbindung ist noch nicht eingerichtet (SMTP-Server, Benutzer, Passwort).</p>
              <label class="block"><span class="label mb-1 block">An</span><MailFeld v-model="dialog.an" bevorzugt="Kunde" :bezug="[dialog.cc]" /></label>
              <label class="block"><span class="label mb-1 block">CC</span><MailFeld v-model="dialog.cc" bevorzugt="Kunde" :bezug="[dialog.an]" placeholder="mehrere mit Komma trennen" /></label>
              <label class="block"><span class="label mb-1 block">Betreff</span><input v-model="dialog.betreff" class="field" /></label>
              <label class="block"><span class="label mb-1 block">Text</span><textarea v-model="dialog.text" rows="12" class="field font-[inherit] leading-relaxed" /><span class="mt-1 block text-xs text-mute">„[Tabelle]“ ist die Stelle, an der die ausgefüllte Tabelle steht. Darunter folgt die Mail des Kunden als Zitat.</span></label>
              <div class="rounded-xl border border-line p-3">
                <Toggle v-model="uebernehmen" klein label="Geänderte Termine in die Aufträge übernehmen" />
                <p class="mt-1.5 text-xs text-mute">
                  <template v-if="termineAnders">{{ termineAnders }} Liefertermin{{ termineAnders === 1 ? '' : 'e' }} weich{{ termineAnders === 1 ? 't' : 'en' }} vom Auftrag ab. </template>
                  Als Auftragsänderung mit Protokoll; „Fertig bis“ in der Fertigung rutscht mit. Bei Teillieferungen gilt der früheste Termin.
                </p>
              </div>
            </div>
          </div>
          <footer class="flex items-center justify-end gap-2 border-t border-line px-6 py-4">
            <button class="btn" @click="dialog = null">Abbrechen</button>
            <button class="btn btn-primary" :disabled="!dialog.bereit || sendet || !dialog.an.trim()" :class="!dialog.bereit || !dialog.an.trim() ? 'pointer-events-none opacity-40' : ''" @click="senden"><Send :size="15" /> {{ sendet ? 'Wird gesendet …' : 'Senden' }}</button>
          </footer>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.chip { display: inline-flex; align-items: center; gap: 0.35rem; border: 1px solid var(--line); border-radius: 999px; padding: 0.3rem 0.75rem; font-size: 0.8rem; background: var(--surface); transition: all 0.15s; }
.chip:hover { border-color: var(--accent); }
.chip-aktiv { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.chip-warn:not(.chip-aktiv) { color: var(--warn); }
.zeile { border-left: 3px solid transparent; }
.zeile-warn { border-left-color: var(--warn); }
.zeile-fehlt { border-left-color: var(--line); opacity: 0.85; }
.marke { display: inline-flex; align-items: center; gap: 0.25rem; border: 1px solid var(--line); border-radius: 0.5rem; padding: 0.1rem 0.45rem; font-size: 0.72rem; font-variant-numeric: tabular-nums; color: var(--mute); background: var(--surface2); }
a.marke:hover { border-color: var(--accent); color: var(--accent); }
.balken { height: 6px; border-radius: 999px; background: var(--surface2); overflow: hidden; }
.balken > div { height: 100%; background: var(--ok); border-radius: 999px; transition: width 0.4s; }
.kette { display: flex; align-items: center; gap: 0.4rem; overflow-x: auto; padding: 0.5rem 0.25rem 0.25rem; border-top: 1px dashed var(--line); }
.schritt { flex: 0 0 auto; min-width: 6.5rem; border: 1px solid var(--line); border-radius: 0.6rem; padding: 0.3rem 0.55rem; background: var(--surface2); color: var(--mute); }
.schritt-fertig { border-color: color-mix(in srgb, var(--ok) 40%, var(--line)); background: color-mix(in srgb, var(--ok) 9%, var(--surface)); color: var(--ok); }
.schritt-aktuell { border-color: var(--warn); background: color-mix(in srgb, var(--warn) 12%, var(--surface)); color: var(--ink); box-shadow: 0 0 0 2px color-mix(in srgb, var(--warn) 25%, transparent); }
.schritt-balken { margin-top: 0.25rem; height: 3px; border-radius: 999px; background: var(--line); overflow: hidden; }
.schritt-balken > div { height: 100%; background: currentColor; }
.schritt-aktuell .schritt-balken > div { background: var(--warn); }
.ag { display: inline-flex; align-items: center; gap: 0.2rem; border-radius: 0.45rem; padding: 0.1rem 0.4rem; font-size: 0.7rem; background: var(--surface2); color: var(--mute); }
.ag-fertig { background: color-mix(in srgb, var(--ok) 14%, transparent); color: var(--ok); }
.ag-laeuft { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.antwort { border-radius: 0.75rem; padding: 0.5rem 0.6rem; background: color-mix(in srgb, #facc15 9%, var(--surface)); border: 1px solid color-mix(in srgb, #facc15 35%, var(--line)); }
.gelb { background: color-mix(in srgb, #facc15 16%, var(--surface)); }
</style>
