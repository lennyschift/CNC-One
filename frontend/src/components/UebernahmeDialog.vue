<script setup>
// Anfrage aus der Mail in die Workbench übernehmen: je Bauteil (Zeichnung/Modell der Mail) alle Angaben prüfen und ändern –
// Teilenummer, Bezeichnung, Zeichnungsnummer, Index, Zeichnungsdatum, Menge/Staffel, Liefertermin, Werkstoff, Bemerkung.
// Die Werte kommen aus der Tabelle der Mail (falls es eine gibt, Spalten zuordnen wie gewohnt), sonst aus dem Mailtext und
// dem Dateinamen. Was der Dateiname beim Kunden ist (Teilenummer oder Zeichnungsnummer), wird beim Kunden gemerkt, die
// Spalten der Tabelle je Kontakt (und als Standard des Kunden). Die Zeichnung selbst wird danach in der Workbench gelesen und
// füllt, was hier noch leer ist (z. B. die Teilenummer aus dem Schriftfeld).
import { ref, computed, watch, defineAsyncComponent } from 'vue';
import { useEventListener } from '@vueuse/core';
import { X, Table2, Check, Sparkles, AlertTriangle, MousePointerClick, Heading, Mail, FileText, Box, ChevronDown, Inbox, Info } from '@lucide/vue';
import { ROLLEN, tabelleDeuten, rollenMitKopf, zeileWerte, passtZu, vorlageAus } from '../lib/mailtabelle.js';
import { dateiPfad } from '../lib/mailanfrage.js';
import { FELDER, mailDateien, bauteileVorschlagen, mengenEingabe } from '../lib/uebernahme.js';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import DatumFeld from './DatumFeld.vue';

const props = defineProps({ anfrage: { type: Object, required: true } });
const emit = defineEmits(['schliessen', 'uebernehmen']);
const ui = useUi();

// Die Mail links daneben, damit sich die Werte mit dem Original vergleichen lassen (ein- und ausblendbar, gemerkt)
const MailHtml = defineAsyncComponent(() => import('./MailHtml.vue'));
const eingaenge = computed(() => props.anfrage.nachrichten.filter((n) => n.richtung === 'Eingang'));
const mailZeigen = ref((() => { try { return localStorage.getItem('cnc_one_tabelle_mail') !== '0'; } catch { return true; } })());
watch(mailZeigen, (v) => { try { localStorage.setItem('cnc_one_tabelle_mail', v ? '1' : '0'); } catch { /* ohne Speicher */ } });

const FARBE = { teilenummer: 'rolle-teil', bezeichnung: 'rolle-name', zeichnungsnr: 'rolle-znr', revision: 'rolle-znr', zeichnungsdatum: 'rolle-znr', menge: 'rolle-menge', liefertermin: 'rolle-termin', werkstoff: 'rolle-name', hinweis: 'rolle-name' };
const QUELLE = { vorlage: 'angelernt', stichwort: 'Überschrift', inhalt: 'Inhalt' };

const dateienMail = computed(() => mailDateien(props.anfrage.nachrichten));
const dateien = computed(() => dateienMail.value.map(dateiPfad));
const text = computed(() => eingaenge.value.map((n) => n.text || '').join('\n\n'));

// ---- Was ist der Dateiname beim Kunden? (gemerkt beim Kunden)
let vorlage = props.anfrage.tabellenVorlage ?? { spalten: {}, quelle: '', dateiname: 'teilenummer' };
const dateiRolle = ref(vorlage.dateiname || 'teilenummer');
const dateiRolleAnfang = dateiRolle.value;

// ---- Tabelle der Mail (falls es eine gibt)
const hatTabelle = computed(() => (props.anfrage.tabellen ?? []).length > 0);
let erkannt = tabelleDeuten(props.anfrage.tabellen, vorlage.spalten, dateien.value, dateiRolle.value);
const tabelleOffen = ref(hatTabelle.value);
const tIndex = ref(erkannt?.tabelle ?? 0);
const kopfIndex = ref(erkannt?.kopf ?? 0);
const tabelle = computed(() => props.anfrage.tabellen?.[tIndex.value] ?? []);
const breite = computed(() => Math.max(0, ...tabelle.value.map((z) => z.length)));
const leer = () => Array(breite.value).fill('');
const rollen = ref(erkannt ? [...erkannt.rollen] : leer());
const quellen = ref(erkannt ? [...erkannt.quellen] : leer());
const anfang = JSON.stringify(rollen.value);

const kopfzeile = computed(() => (kopfIndex.value >= 0 ? tabelle.value[kopfIndex.value] : []));
const datenStart = computed(() => kopfIndex.value + 1);

function neuErkennen() {
  if (!hatTabelle.value) return;
  const r = rollenMitKopf(tabelle.value, kopfIndex.value, vorlage.spalten, dateien.value, dateiRolle.value);
  rollen.value = r.rollen;
  quellen.value = r.quellen;
}
watch(dateiRolle, () => { if (!geaendert.value) neuErkennen(); });
const vorlageDa = ref(!!vorlage.quelle);
async function vorlageVergessen() {
  try {
    vorlage = await call('cnc_one.api.mail.tabellenvorlage_vergessen', { id: props.anfrage.id });
    vorlageDa.value = !!vorlage.quelle;
    erkannt = tabelleDeuten(props.anfrage.tabellen, vorlage.spalten, dateien.value, dateiRolle.value);
    if (erkannt) { tIndex.value = erkannt.tabelle; kopfIndex.value = erkannt.kopf; }
    neuErkennen();
  } catch (e) { ui.toast(e.message, 'warn'); }
}
function tabelleWaehlen(i) {
  tIndex.value = i;
  const d = tabelleDeuten([props.anfrage.tabellen[i]], vorlage.spalten, dateien.value, dateiRolle.value);
  kopfIndex.value = d?.kopf ?? 0;
  neuErkennen();
}
function kopfWaehlen(i) {
  kopfIndex.value = kopfIndex.value === i ? -1 : i;
  neuErkennen();
}
// Jede Rolle nur einmal (außer Bezeichnung über mehrere Spalten): bekommt eine Spalte sie, verliert die bisherige sie
function rolleSetzen(sp, rolle) {
  rollen.value = rollen.value.map((r, i) => (i === sp ? rolle : r === rolle && rolle && rolle !== 'bezeichnung' ? '' : r));
  quellen.value = quellen.value.map((q, i) => (i === sp ? (rolle ? 'hand' : '') : rollen.value[i] ? q : ''));
}
const waehle = ref('');
useEventListener(window, 'keydown', (ev) => { if (ev.key === 'Escape' && waehle.value) { ev.stopPropagation(); waehle.value = ''; } });
function zelleGeklickt(sp) {
  if (!waehle.value) return;
  rolleSetzen(sp, waehle.value);
  waehle.value = '';
}

// Je Datenzeile: welche Zeichnung/welches Modell (vorgeschlagen über Teilenummer oder Zeichnungsnummer) und ob sie zählt
const zeilen = ref([]);
watch([rollen, tIndex, kopfIndex], () => {
  zeilen.value = tabelle.value.map((z, zi) => {
    if (zi < datenStart.value) return null;
    const w = zeileWerte(z, rollen.value);
    const datei = dateien.value.find((n) => passtZu(w.teilenummer, n) || passtZu(w.zeichnungsnr, n)) ?? '';
    return { datei, an: !!datei };
  });
}, { immediate: true, deep: true });
const tabellenZeilen = computed(() => zeilen.value
  .map((e, zi) => (e?.an && e.datei ? { datei: e.datei, werte: zeileWerte(tabelle.value[zi], rollen.value) } : null))
  .filter(Boolean));
const hatNummerSpalte = computed(() => rollen.value.includes('teilenummer') || rollen.value.includes('zeichnungsnr'));
const geaendert = computed(() => JSON.stringify(rollen.value) !== anfang);
const quelleText = computed(() => {
  if (!erkannt) return 'Keine Spalten erkannt, bitte zuordnen';
  if (geaendert.value) return 'Geänderte Zuordnung';
  if (vorlage.quelle === 'Kontakt' && quellen.value.includes('vorlage')) return `Spalten wie zuletzt bei ${props.anfrage.vonName || props.anfrage.vonEmail}`;
  if (vorlage.quelle === 'Kunde' && quellen.value.includes('vorlage')) return `Spalten wie zuletzt bei ${props.anfrage.kundeName}`;
  return 'Spalten automatisch erkannt';
});
const rollenLabel = (r) => ROLLEN.find((x) => x.id === r)?.label ?? '';

// ---- Bauteile mit allen Angaben (Vorschlag; Änderungen von Hand bleiben, auch wenn sich die Zuordnung oben ändert)
const vorschlaege = computed(() => bauteileVorschlagen({ dateien: dateienMail.value, text: text.value, tabellenZeilen: tabellenZeilen.value, dateiRolle: dateiRolle.value }));
const hand = ref({});
const aus = ref({});
const anzeige = (b, f) => (f === 'menge' ? (b.werte.menge ?? []).join('/') : (b.werte[f] ?? ''));
const wert = (b, f) => (hand.value[b.key] && f in hand.value[b.key] ? hand.value[b.key][f] : anzeige(b, f));
function setzen(b, f, v) {
  hand.value = { ...hand.value, [b.key]: { ...(hand.value[b.key] ?? {}), [f]: v } };
}
function zuruecksetzen(b, f) {
  const { [f]: _weg, ...rest } = hand.value[b.key] ?? {};
  hand.value = { ...hand.value, [b.key]: rest };
}
const vonHand = (b, f) => !!hand.value[b.key] && f in hand.value[b.key] && hand.value[b.key][f] !== anzeige(b, f);
const quelle = (b, f) => (vonHand(b, f) ? 'von Hand' : b.quelle[f] ? `aus ${b.quelle[f]}` : '');
const gewaehlt = computed(() => vorschlaege.value.filter((b) => !aus.value[b.key]));
// Bauteile ohne Teilenummer: die Zeichnung muss sie liefern (Schriftfeld), sonst in der Workbench eintragen
const ohneNummer = computed(() => gewaehlt.value.filter((b) => !String(wert(b, 'teilenummer')).trim()).length);

const symbol = (d) => (d.art === 'STEP' ? Box : FileText);

function uebernehmen() {
  const bauteile = gewaehlt.value.map((b) => {
    const werte = Object.fromEntries(FELDER.map((f) => [f.id, wert(b, f.id)]));
    werte.menge = mengenEingabe(werte.menge);
    const q = vonHand(b, 'teilenummer') ? 'Mail' : b.quelle.teilenummer || '';
    return { pfade: b.pfade, werte, nummerQuelle: q };
  });
  const spalten = hatTabelle.value && tabellenZeilen.value.length && hatNummerSpalte.value && kopfIndex.value >= 0 ? vorlageAus(kopfzeile.value, rollen.value) : null;
  emit('uebernehmen', {
    bauteile,
    spalten: spalten && (spalten.teilenummer || spalten.zeichnungsnr) ? spalten : null,
    dateiRolle: dateiRolle.value !== dateiRolleAnfang ? dateiRolle.value : '',
  });
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <Transition name="pop" appear>
        <div class="card flex h-[94vh] max-h-[94vh] flex-col overflow-hidden shadow-2xl" :class="mailZeigen ? 'w-[98vw] max-w-[1900px]' : 'w-[min(1300px,97vw)]'">
          <header class="flex items-center justify-between border-b border-line px-6 py-4">
            <div>
              <h2 class="flex items-center gap-2 text-base font-semibold"><Inbox :size="17" class="text-accent" /> Anfrage in die Workbench übernehmen</h2>
              <p class="text-xs text-mute">{{ anfrage.betreff }} · {{ anfrage.kundeName }}</p>
            </div>
            <div class="flex items-center gap-2">
              <button class="btn !py-1 !text-xs" :class="mailZeigen ? '!border-accent !bg-accent-soft !text-accent' : ''" :title="mailZeigen ? 'Mail ausblenden' : 'Mail links daneben anzeigen'" @click="mailZeigen = !mailZeigen"><Mail :size="14" /> {{ mailZeigen ? 'Mail ausblenden' : 'Mail anzeigen' }}</button>
              <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
            </div>
          </header>

          <div class="flex min-h-0 flex-1 flex-col lg:flex-row">
            <aside v-if="mailZeigen" class="max-h-[35vh] shrink-0 overflow-auto border-b border-line bg-white px-5 py-4 text-[#1c1c1c] lg:max-h-none lg:w-[38%] lg:border-b-0 lg:border-r">
              <div v-for="(n, i) in eingaenge" :key="i" :class="i ? 'mt-5 border-t border-neutral-200 pt-4' : ''">
                <p class="mb-2 text-[11px] text-neutral-500">{{ n.vonName || n.vonEmail }} · {{ new Date(n.datum).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' }) }}</p>
                <MailHtml v-if="n.html" :html="n.html" />
                <div v-else class="whitespace-pre-wrap break-words text-sm">{{ n.text }}</div>
              </div>
            </aside>

            <div class="min-w-0 flex-1 space-y-4 overflow-auto px-6 py-5">
              <!-- Was ist der Dateiname? -->
              <div class="flex flex-wrap items-center gap-2 text-xs">
                <span class="text-mute">Der Dateiname der Zeichnung ist bei {{ anfrage.kundeName || 'diesem Kunden' }} die</span>
                <div class="inline-flex rounded-lg border border-line p-0.5">
                  <button class="rounded-md px-2.5 py-1 font-medium" :class="dateiRolle === 'teilenummer' ? 'bg-accent text-white' : 'text-mute hover:text-ink'" @click="dateiRolle = 'teilenummer'">Teilenummer</button>
                  <button class="rounded-md px-2.5 py-1 font-medium" :class="dateiRolle === 'zeichnungsnr' ? 'bg-accent text-white' : 'text-mute hover:text-ink'" @click="dateiRolle = 'zeichnungsnr'">Zeichnungsnummer</button>
                </div>
                <span v-if="dateiRolle !== dateiRolleAnfang" class="text-accent">wird beim Kunden gemerkt</span>
              </div>

              <!-- Tabelle der Mail -->
              <section v-if="hatTabelle" class="rounded-xl border border-line">
                <button class="flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm font-medium" @click="tabelleOffen = !tabelleOffen">
                  <Table2 :size="15" class="text-accent" /> Tabelle aus der Mail
                  <span class="ml-1 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-normal" :class="erkannt && !geaendert ? 'bg-accent-soft text-accent' : 'bg-surface2 text-mute'"><Sparkles :size="12" /> {{ quelleText }}</span>
                  <span class="ml-auto text-xs font-normal text-mute">{{ tabellenZeilen.length }} Zeile{{ tabellenZeilen.length === 1 ? '' : 'n' }} mit Zeichnung</span>
                  <ChevronDown :size="15" class="text-mute transition" :class="tabelleOffen ? 'rotate-180' : ''" />
                </button>
                <div v-if="tabelleOffen" class="space-y-3 border-t border-line px-4 py-3">
                  <div class="flex flex-wrap items-center gap-2 text-xs">
                    <button v-if="vorlageDa" class="text-mute underline hover:text-ink" @click="vorlageVergessen">angelernte Spalten zurücksetzen</button>
                    <select v-if="anfrage.tabellen.length > 1" class="field !w-auto !py-1 text-xs" :value="tIndex" @change="tabelleWaehlen(Number($event.target.value))">
                      <option v-for="(t, i) in anfrage.tabellen" :key="i" :value="i">Tabelle {{ i + 1 }} ({{ t.length }} Zeilen)</option>
                    </select>
                    <span class="ml-auto inline-flex items-center gap-1 text-mute"><MousePointerClick :size="13" /> Per Klick zuordnen:</span>
                    <button
                      v-for="r in ROLLEN" :key="r.id" class="rounded-full border border-transparent px-2.5 py-1 font-medium transition"
                      :class="[FARBE[r.id], waehle === r.id ? 'ring-2 ring-accent' : 'opacity-80 hover:opacity-100']"
                      @click="waehle = waehle === r.id ? '' : r.id"
                    >{{ r.label }}</button>
                  </div>
                  <p v-if="waehle" class="rounded-lg bg-accent-soft/60 px-3 py-1.5 text-xs text-accent">Jetzt in eine Zelle der Spalte für <strong>{{ rollenLabel(waehle) }}</strong> klicken (Esc oder erneut auf die Schaltfläche zum Abbrechen).</p>
                  <div class="overflow-x-auto rounded-lg border border-line">
                    <table class="w-full text-sm">
                      <thead>
                        <tr class="bg-surface2">
                          <th class="w-16 px-2 py-1.5" />
                          <th v-for="i in breite" :key="i" class="min-w-[165px] px-2 py-1.5 text-left font-normal" :class="FARBE[rollen[i - 1]]">
                            <select class="field !py-1 text-xs" :value="rollen[i - 1] ?? ''" @change="rolleSetzen(i - 1, $event.target.value)">
                              <option value="">–</option>
                              <option v-for="r in ROLLEN" :key="r.id" :value="r.id">{{ r.label }}</option>
                            </select>
                            <div v-if="rollen[i - 1] && quellen[i - 1] && quellen[i - 1] !== 'hand'" class="mt-0.5 text-[10px] text-mute">aus {{ QUELLE[quellen[i - 1]] }}</div>
                          </th>
                          <th class="min-w-[190px] px-2 py-1.5 text-left text-xs font-medium text-mute">Zeichnung / Modell</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr
                          v-for="(z, zi) in tabelle" :key="zi" class="border-b border-line last:border-0"
                          :class="[zi === kopfIndex ? 'bg-surface2 font-medium' : '', zi < datenStart && zi !== kopfIndex ? 'opacity-40' : '', zi >= datenStart && !zeilen[zi]?.datei ? 'text-mute' : '']"
                        >
                          <td class="whitespace-nowrap px-2 py-1.5">
                            <input v-if="zi >= datenStart && zeilen[zi]" v-model="zeilen[zi].an" type="checkbox" class="mr-1.5 h-4 w-4 align-middle accent-[var(--accent)]" :disabled="!zeilen[zi].datei" />
                            <button class="align-middle text-mute hover:text-accent" :class="zi === kopfIndex ? '!text-accent' : ''" :title="zi === kopfIndex ? 'Kopfzeile (Klick: keine Kopfzeile)' : 'Diese Zeile ist die Kopfzeile'" @click="kopfWaehlen(zi)"><Heading :size="14" /></button>
                          </td>
                          <td
                            v-for="i in breite" :key="i" class="px-2 py-1.5 align-top" :class="[FARBE[rollen[i - 1]], waehle ? 'cursor-crosshair hover:outline hover:outline-2 hover:outline-accent' : '']"
                            @click="zelleGeklickt(i - 1)"
                          >{{ z[i - 1] }}</td>
                          <td class="px-2 py-1.5 align-top">
                            <select v-if="zi >= datenStart && zeilen[zi]" v-model="zeilen[zi].datei" class="field !py-1 text-xs" @change="zeilen[zi].an = !!zeilen[zi].datei">
                              <option value="">– keine –</option>
                              <option v-for="n in dateien" :key="n" :value="n">{{ n }}</option>
                            </select>
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <p v-if="!hatNummerSpalte" class="flex items-center gap-1.5 text-xs text-warn"><AlertTriangle :size="13" /> Bitte die Spalte mit der Teilenummer oder der Zeichnungsnummer zuordnen.</p>
                </div>
              </section>

              <!-- Bauteile -->
              <section>
                <h3 class="mb-2 flex items-center gap-2 text-sm font-semibold">
                  Bauteile aus der Anfrage
                  <span class="text-xs font-normal text-mute">{{ gewaehlt.length }} von {{ vorschlaege.length }} übernehmen</span>
                </h3>
                <p v-if="!vorschlaege.length" class="rounded-xl bg-surface2 px-4 py-3 text-sm text-mute">Die Mail hat keine Zeichnung und kein Modell. Übernommen wird nur der Angebotsentwurf; Bauteile lassen sich in der Workbench anlegen.</p>
                <div class="space-y-2.5">
                  <article v-for="b in vorschlaege" :key="b.key" class="rounded-xl border border-line px-4 py-3" :class="aus[b.key] ? 'opacity-50' : ''">
                    <div class="mb-2 flex flex-wrap items-center gap-2">
                      <input type="checkbox" class="h-4 w-4 accent-[var(--accent)]" :checked="!aus[b.key]" :title="aus[b.key] ? 'Übernehmen' : 'Nicht übernehmen'" @change="aus = { ...aus, [b.key]: !$event.target.checked }" />
                      <span v-for="d in b.dateien" :key="dateiPfad(d)" class="inline-flex items-center gap-1 rounded-md bg-surface2 px-2 py-0.5 text-xs" :title="d.ordner ? `${d.ordner}/${d.name}` : d.name">
                        <component :is="symbol(d)" :size="12" class="text-accent" /> {{ d.name }}<span v-if="d.tif" class="text-mute"> (aus {{ d.tif }})</span>
                      </span>
                    </div>
                    <div v-if="!aus[b.key]" class="grid gap-x-3 gap-y-2 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
                      <label v-for="f in FELDER" :key="f.id" class="block min-w-0">
                        <span class="mb-0.5 flex items-baseline gap-1.5 text-[11px] text-mute">
                          <span class="font-medium text-ink/80">{{ f.label }}</span>
                          <span v-if="quelle(b, f.id)" :class="vonHand(b, f.id) ? 'text-accent' : ''">{{ quelle(b, f.id) }}</span>
                          <button v-if="vonHand(b, f.id)" type="button" class="underline hover:text-ink" @click.prevent="zuruecksetzen(b, f.id)">zurück</button>
                        </span>
                        <DatumFeld v-if="f.datum" :model-value="wert(b, f.id)" class="!py-1" klein @update:model-value="setzen(b, f.id, $event)" />
                        <input
                          v-else class="field !py-1 text-sm" :class="f.id === 'menge' ? 'tnum' : ''" :value="wert(b, f.id)"
                          :placeholder="f.id === 'teilenummer' ? 'aus der Zeichnung' : f.id === 'menge' ? 'z. B. 5/8/10/12' : ''"
                          @input="setzen(b, f.id, $event.target.value)"
                        />
                      </label>
                    </div>
                  </article>
                </div>
              </section>
              <p v-if="ohneNummer" class="flex items-start gap-1.5 text-xs text-mute">
                <Info :size="13" class="mt-0.5 shrink-0" /> {{ ohneNummer }} Bauteil{{ ohneNummer === 1 ? '' : 'e' }} ohne Teilenummer: Sie wird in der Workbench aus dem Schriftfeld der Zeichnung gelesen (beim Kunden anlernbar), sonst dort eintragen.
              </p>
            </div>
          </div>

          <footer class="flex flex-wrap items-center justify-end gap-2 border-t border-line px-6 py-4">
            <span v-if="hatTabelle && tabellenZeilen.length && hatNummerSpalte && kopfIndex >= 0" class="mr-auto text-xs text-mute">Spalten werden für {{ anfrage.vonEmail }} gemerkt</span>
            <button class="btn" @click="emit('schliessen')">Abbrechen</button>
            <button class="btn btn-primary" @click="uebernehmen">
              <Check :size="15" /> Übernehmen<template v-if="vorschlaege.length"> · {{ gewaehlt.length }} Bauteil{{ gewaehlt.length === 1 ? '' : 'e' }}</template>
            </button>
          </footer>
        </div>
      </Transition>
    </div>
  </Teleport>
</template>

<style scoped>
.rolle-teil { background: color-mix(in srgb, #2563eb 9%, transparent); }
.rolle-name { background: color-mix(in srgb, #7c3aed 9%, transparent); }
.rolle-znr { background: color-mix(in srgb, #0891b2 9%, transparent); }
.rolle-menge { background: color-mix(in srgb, #16a34a 10%, transparent); }
.rolle-termin { background: color-mix(in srgb, #d97706 11%, transparent); }
</style>
