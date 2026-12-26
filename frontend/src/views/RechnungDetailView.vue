<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { useEventListener, watchDebounced } from '@vueuse/core';
import { useRoute, useRouter } from 'vue-router';
import { ArrowLeft, Printer, Lock, Trash2, Banknote, BellRing, Undo2, FileText, Truck, ShieldCheck, FileDown, TriangleAlert, PenLine, FileType, Send, MailCheck, Download } from '@lucide/vue';
import BelegPdf from '../components/BelegPdf.vue';
import BelegEditor from '../components/BelegEditor.vue';
import AngebotMailDialog from '../components/AngebotMailDialog.vue';
import BilderSchalter from '../components/BilderSchalter.vue';
import { belegPdfUrl, pdfDrucken, pdfHerunterladen } from '../lib/belegpdf.js';
import { useUi } from '../stores/ui.js';
import StatusBadge from '../components/StatusBadge.vue';
import BestellnrFeld from '../components/BestellnrFeld.vue';
import BankWahl from '../components/BankWahl.vue';
import NumField from '../components/NumField.vue';
import { useRechnung } from '../stores/rechnung.js';
import { useFirma } from '../stores/firma.js';
import { benutzer } from '../data/repo.js';
import { eur } from '../lib/format.js';
import DatumFeld from '../components/DatumFeld.vue';
import VersandBeleg from '../components/VersandBeleg.vue';
import RechnungPruefung from '../components/RechnungPruefung.vue';

const route = useRoute();
const router = useRouter();
const store = useRechnung();
const firma = useFirma();
const r = computed(() => store.rechnung(route.params.id));
const darfBuchen = computed(() => (benutzer()?.rollen ?? []).some((x) => ['CNC Admin', 'CNC Buchhaltung', 'System Manager'].includes(x)));
const festgeschrieben = computed(() => ['Offen', 'Teilbezahlt', 'Bezahlt'].includes(r.value?.status));
const mitNummer = computed(() => !!r.value?.nummer && r.value.status !== 'Entwurf');
const zahlbar = computed(() => ['Offen', 'Teilbezahlt'].includes(r.value?.status));
// Rechnung per Mail an die Rechnungs-E-Mail des Kunden
const mailOffen = ref(false);
function mailGesendet(res) { mailOffen.value = false; if (res?.rechnung) store.uebernehmen(res.rechnung); }
const zeitpunkt = (iso) => (iso ? new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');

// ---- Entwurf bearbeiten: Einleitung, Hinweise je Position und Bemerkung direkt im Blatt (BelegEditor),
// Datum, Zahlungsziel, Bestellnummer und Konto rechts; beides wird gleich gespeichert und die Vorschau zeigt es
const form = reactive({ rechnungsdatum: '', zahlungszielTage: 0, kundenbestellnr: '', bankIban: '', leistungsdatum: '' });
const ausForm = () => JSON.stringify({ ...form, zahlungszielTage: Number(form.zahlungszielTage) || 0 });
let gespeichert = '';
watch(() => r.value?.id, () => {
  const x = r.value;
  if (!x) return;
  Object.assign(form, { rechnungsdatum: x.rechnungsdatum, zahlungszielTage: x.zahlungszielTage, kundenbestellnr: x.kundenbestellnr, bankIban: x.bankIban, leistungsdatum: x.leistungFrei ? x.leistungBis || '' : '' });
  gespeichert = ausForm();
}, { immediate: true });
const speichert = ref(false);
watchDebounced(form, async () => {
  if (r.value?.status !== 'Entwurf' || ausForm() === gespeichert || !form.rechnungsdatum) return;
  const stand = ausForm();
  speichert.value = true;
  if (await store.speichern(r.value.id, { rechnungsdatum: form.rechnungsdatum, kundenbestellnr: form.kundenbestellnr, bankIban: form.bankIban, zahlungszielTage: Number(form.zahlungszielTage) || 0, ...(r.value.leistungFrei ? { leistungsdatum: form.leistungsdatum || null } : {}) })) { gespeichert = stand; geladen.value = Date.now(); pruefen(); }
  speichert.value = false;
}, { debounce: 600, deep: true });
// Entwurf: im Blatt bearbeiten oder das PDF ansehen, wie es gedruckt wird
const ansicht = ref('bearbeiten');
const editor = ref(null);
const textGeaendert = ref(0); // nach dem Speichern eines Textes ist das PDF neu zu erzeugen

// zweite Bestätigung bei Aktionen, die sich nicht zurücknehmen lassen
const frage = ref('');
function bestaetigt(name, fn) {
  if (frage.value !== name) { frage.value = name; setTimeout(() => { if (frage.value === name) frage.value = ''; }, 5000); return; }
  frage.value = '';
  fn();
}
async function verwerfen() { if (await store.verwerfen(r.value.id)) router.push('/rechnungen'); }

// ---- Zahlung
const zahlung = reactive({ betrag: 0, datum: new Date().toISOString().slice(0, 10), referenz: '', konto: '' });
watch(() => r.value?.offen, (o) => { zahlung.betrag = o || 0; }, { immediate: true });
const konten = computed(() => [...(r.value?.firma?.banken ?? firma.firma.banken).map((b) => b.bezeichnung), 'Bar', 'Sonstiges']);
async function zahlen() {
  const rec = await store.zahlungErfassen(r.value.id, { betrag: Number(zahlung.betrag), zahlungsdatum: zahlung.datum, referenz: zahlung.referenz, konto: zahlung.konto });
  if (rec) Object.assign(zahlung, { referenz: '', konto: '' });
}
const stornoGrund = reactive({ rechnung: '', zahlung: '' });
const zahlungWeg = ref('');
async function zahlungStorno(id) {
  if (!stornoGrund.zahlung.trim()) return;
  if (await store.zahlungStornieren(id, stornoGrund.zahlung)) { zahlungWeg.value = ''; stornoGrund.zahlung = ''; }
}

// ---- Prüfung vor dem Festschreiben und Stornieren: fehlt z. B. die PLZ des Kunden, gibt es keine E-Rechnung
const punkte = ref([]);
const stornoPunkte = ref([]);
const stopp = (liste) => liste.some((p) => p.stopp);
async function pruefen() {
  if (r.value?.status === 'Entwurf') punkte.value = (await store.pruefen(r.value.id)) ?? [];
}
watch(() => [r.value?.id, r.value?.status], () => { punkte.value = r.value?.pruefung ?? []; stornoPunkte.value = []; pruefen(); }, { immediate: true });
// zurück aus den Stammdaten (auch in einem anderen Tab geändert): neu prüfen
useEventListener(window, 'focus', () => pruefen());
async function stornoPruefen() { if (festgeschrieben.value) stornoPunkte.value = (await store.pruefen(r.value.id, true)) ?? []; }

// ---- Storno und Mahnung
async function stornieren() { await store.stornieren(r.value.id, stornoGrund.rechnung, stopp(stornoPunkte.value)); stornoGrund.rechnung = ''; }
const naechsteStufe = computed(() => {
  const aktive = (r.value?.mahnungen ?? []).filter((m) => m.status !== 'Zurückgezogen').map((m) => m.stufe);
  return ['Zahlungserinnerung', '1. Mahnung', '2. Mahnung'].find((s) => !aktive.includes(s)) ?? null;
});
async function mahnen() { const m = await store.mahnungAnlegen(r.value.id); if (m) router.push(`/mahnungen/${m.id}`); }

const lieferscheine = computed(() => r.value?.lieferscheine ?? []);
// ---- E-Rechnung
const laedt = ref(false);
const datei = computed(() => `/api/method/cnc_one.api.erechnung.herunterladen?id=${encodeURIComponent(r.value.id)}`);
async function eRechnungNeu() { laedt.value = true; await store.eRechnungNeu(r.value.id); laedt.value = false; }
const de = (iso) => (iso ? new Date(iso).toLocaleDateString('de-DE') : '');
// Angezeigt und gedruckt wird das PDF: als Entwurf mit Stempel, festgeschrieben die abgelegte E-Rechnung
const ui = useUi();
const geladen = ref(Date.now()); // neu laden, wenn z. B. die Bauteilbilder umgeschaltet werden
const pdfUrl = computed(() => (r.value ? belegPdfUrl('Rechnung', r.value.id, `${r.value.status}-${r.value.nummer ?? ''}-${r.value.eRechnung?.status ?? ''}-${geladen.value}-${textGeaendert.value}`) : ''));
const bearbeitbar = computed(() => r.value?.status === 'Entwurf');
async function herunterladen(name) {
  try { await pdfHerunterladen(pdfUrl.value, name); } catch (e) { ui.toast(e.message, 'warn'); }
}
async function drucken() {
  await editor.value?.alleSpeichern();
  try { await pdfDrucken(pdfUrl.value); } catch (e) { ui.toast(e.message, 'warn'); }
}
async function festschreiben() {
  await editor.value?.alleSpeichern();
  store.festschreiben(r.value.id, stopp(punkte.value));
}
function zeigePdf() {
  editor.value?.alleSpeichern();
  ansicht.value = 'pdf';
}
</script>

<template>
  <div v-if="r" class="mx-auto grid max-w-[1300px] items-start gap-6 xl:grid-cols-[1fr_360px]">
    <div class="min-w-0">
      <div class="no-print mx-auto mb-3 flex max-w-[820px] flex-wrap items-center justify-between gap-2">
        <div v-if="bearbeitbar" class="inline-flex rounded-xl border border-line bg-surface p-0.5 text-sm">
          <button class="flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition" :class="ansicht === 'bearbeiten' ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="ansicht = 'bearbeiten'"><PenLine :size="14" /> Im Blatt bearbeiten</button>
          <button class="flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition" :class="ansicht === 'pdf' ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="zeigePdf"><FileType :size="14" /> PDF ansehen</button>
        </div>
        <span v-else />
        <BilderSchalter :doctype="'Rechnung'" :beleg-id="r.id" class="justify-end" @geaendert="geladen = Date.now()" />
      </div>
      <BelegEditor v-if="bearbeitbar && ansicht === 'bearbeiten'" ref="editor" doctype="Rechnung" :beleg-id="r.id" :stand="String(geladen)" @gespeichert="textGeaendert++" />
      <BelegPdf v-else :url="pdfUrl" :name="`${r.nummer ? `Rechnung ${r.nummer}` : 'Rechnung Entwurf'}.pdf`" />
    </div>

    <aside class="no-print space-y-4 xl:sticky xl:top-0">
      <RouterLink to="/rechnungen" class="inline-flex items-center gap-1.5 text-sm text-mute hover:text-ink"><ArrowLeft :size="15" /> Alle Rechnungen</RouterLink>

      <section class="card p-5">
        <div class="flex items-center justify-between"><h2 class="font-semibold tnum">{{ r.nummer || 'Entwurf' }}</h2><StatusBadge :status="r.status" /></div>
        <p class="mt-1 text-sm text-mute">{{ r.kundeName }} · <RouterLink :to="`/auftraege/${r.auftragId}`" class="text-accent hover:underline tnum">{{ r.auftragId }}</RouterLink></p>
        <dl class="mt-4 grid grid-cols-3 gap-2 text-center">
          <div class="rounded-xl bg-surface2 px-2 py-2"><dt class="text-[11px] text-mute">Brutto</dt><dd class="text-sm font-semibold tnum">{{ eur(r.brutto) }}</dd></div>
          <div class="rounded-xl bg-surface2 px-2 py-2"><dt class="text-[11px] text-mute">Bezahlt</dt><dd class="text-sm font-semibold tnum text-ok">{{ eur(r.bezahlt) }}</dd></div>
          <div class="rounded-xl px-2 py-2" :class="r.offen > 0 && r.tageUeberfaellig > 0 ? 'bg-accent-soft text-accent' : 'bg-surface2'"><dt class="text-[11px]" :class="r.tageUeberfaellig > 0 ? '' : 'text-mute'">Offen</dt><dd class="text-sm font-semibold tnum">{{ eur(r.offen) }}</dd></div>
        </dl>
        <p v-if="r.tageUeberfaellig > 0" class="mt-3 rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent">{{ r.tageUeberfaellig }} Tage überfällig (fällig am {{ de(r.faelligAm) }}).</p>

        <div class="mt-4 space-y-2">
          <template v-if="r.status === 'Entwurf'">
            <RechnungPruefung :punkte="punkte" :kunde-id="r.kundeId" />
            <button v-if="darfBuchen" class="btn w-full justify-center" :class="stopp(punkte) ? '!border-accent !text-accent' : 'btn-primary'" @click="bestaetigt('fest', festschreiben)"><Lock :size="16" /> {{ frage === 'fest' ? (stopp(punkte) ? 'Wirklich trotz Warnung?' : 'Wirklich festschreiben?') : stopp(punkte) ? 'Trotzdem festschreiben' : 'Festschreiben' }}</button>
            <p v-else class="text-xs text-mute">Festschreiben darf nur die Buchhaltung.</p>
            <p class="text-xs text-mute">Beim Festschreiben bekommt die Rechnung ihre lückenlose Nummer und das heutige Datum. Danach lässt sie sich nur noch stornieren.</p>
            <button class="btn w-full justify-center !text-mute" @click="bestaetigt('weg', verwerfen)"><Trash2 :size="16" /> {{ frage === 'weg' ? 'Wirklich verwerfen?' : 'Entwurf verwerfen' }}</button>
          </template>
          <template v-if="mitNummer">
            <p v-if="!r.eRechnung?.zugferd && r.status !== 'Storniert'" class="flex items-start gap-2 rounded-xl border border-accent/50 bg-accent-soft px-3 py-2 text-xs text-accent" role="alert"><TriangleAlert :size="15" class="mt-0.5 shrink-0" /><span><strong>Keine E-Rechnung,</strong> nur ein normales PDF. {{ r.eRechnung?.hinweis || 'Bitte unten erzeugen.' }}</span></p>
            <button class="btn w-full justify-center" :class="r.gesendetAm ? '' : 'btn-primary'" @click="mailOffen = true"><Send :size="16" /> {{ r.gesendetAm ? 'Erneut per Mail senden' : 'Per Mail senden' }}</button>
            <p v-if="r.gesendetAm" class="flex items-start gap-1.5 text-xs text-mute"><MailCheck :size="14" class="mt-0.5 shrink-0 text-ok" /> Gesendet am {{ zeitpunkt(r.gesendetAm) }} an {{ r.gesendetAn }}</p>
            <VersandBeleg v-if="r.gesendetAm" typ="Rechnung" :name="r.id" :stand="r.gesendetAm" />
            <p v-else class="flex items-start gap-1.5 text-xs text-warn"><TriangleAlert :size="14" class="mt-0.5 shrink-0" /> Noch nicht per Mail verschickt.</p>
          </template>
          <button class="btn w-full justify-center" @click="drucken"><Printer :size="16" /> Drucken</button>
          <button class="btn w-full justify-center" @click="herunterladen(`${r.nummer ? `Rechnung ${r.nummer}` : 'Rechnung Entwurf'}.pdf`)"><Download :size="16" /> PDF herunterladen</button>
        </div>
      </section>

      <!-- E-Rechnung -->
      <section v-if="mitNummer && r.eRechnung" class="card p-5">
        <h3 class="mb-2 flex items-center gap-2 text-sm font-semibold"><FileDown :size="16" class="text-accent" /> E-Rechnung</h3>
        <p class="mb-3 text-xs text-mute">Die Rechnung als PDF mit eingebetteten Rechnungsdaten (ZUGFeRD, PDF/A-3), zum Versenden per E-Mail.</p>
        <a v-if="r.eRechnung.pdf" :href="datei" target="_blank" rel="noopener" class="btn w-full justify-center"><FileDown :size="16" /> {{ r.eRechnung.zugferd ? 'PDF mit ZUGFeRD' : 'PDF (ohne ZUGFeRD)' }}</a>
        <p v-if="r.eRechnung.hinweis" class="mt-3 flex items-start gap-1.5 rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent"><TriangleAlert :size="14" class="mt-0.5 shrink-0" /><span>{{ r.eRechnung.hinweis }} Die Angaben stehen in den <RouterLink to="/stammdaten/firma" class="underline">Firmendaten</RouterLink> und beim Kunden (Anschrift).</span></p>
        <p v-else-if="r.eRechnung.status === 'Fehler'" class="mt-3 text-xs text-accent">Die E-Rechnung ließ sich nicht erzeugen.</p>
        <button v-if="darfBuchen" class="btn mt-2 w-full justify-center !text-mute" :disabled="laedt" @click="eRechnungNeu">{{ r.eRechnung.status ? 'E-Rechnung neu erzeugen' : 'E-Rechnung erzeugen' }}</button>
      </section>

      <!-- Entwurf bearbeiten -->
      <section v-if="r.status === 'Entwurf'" class="card p-5">
        <h3 class="mb-3 text-sm font-semibold">Angaben</h3>
        <div class="grid grid-cols-2 gap-3">
          <label class="block"><span class="label mb-1 block">Rechnungsdatum</span><DatumFeld v-model="form.rechnungsdatum" /></label>
          <NumField v-model="form.zahlungszielTage" label="Zahlungsziel" unit="Tage" :decimals="0" />
          <label class="col-span-2 block"><span class="label mb-1 block">Bestellnummer des Kunden</span><BestellnrFeld v-model="form.kundenbestellnr" :kunde-id="r.kundeId" /></label>
          <div class="col-span-2">
            <label v-if="r.leistungFrei" class="block"><span class="label mb-1 block">Leistungsdatum (nur ohne Lieferschein)</span><DatumFeld v-model="form.leistungsdatum" /></label>
            <p class="mt-1 text-xs text-mute">Leistungsdatum auf der Rechnung: <span class="text-ink">{{ r.leistungText || (r.leistungBis ? (r.leistungVon === r.leistungBis ? de(r.leistungBis) : `${de(r.leistungVon)} – ${de(r.leistungBis)}`) : 'fehlt') }}</span><template v-if="!r.leistungFrei"> (aus den Lieferscheinen)</template></p>
          </div>
          <BankWahl v-model="form.bankIban" :text="r.zahlungshinweis" class="col-span-2" />
        </div>
        <p class="mt-3 text-xs text-mute">{{ speichert ? 'Wird gespeichert …' : 'Änderungen werden gleich gespeichert und im Blatt gezeigt.' }} Einleitung, Hinweise zu den Positionen und Bemerkung schreibst du direkt im Blatt.</p>
      </section>

      <!-- Zahlung -->
      <section v-if="zahlbar && darfBuchen" class="card p-5">
        <h3 class="mb-3 flex items-center gap-2 text-sm font-semibold"><Banknote :size="16" class="text-accent" /> Zahlung erfassen</h3>
        <div class="grid grid-cols-2 gap-3">
          <NumField v-model="zahlung.betrag" label="Betrag" unit="€" />
          <label class="block"><span class="label mb-1 block">Datum</span><DatumFeld v-model="zahlung.datum" /></label>
          <label class="block"><span class="label mb-1 block">Eingegangen auf</span><select v-model="zahlung.konto" class="field"><option value="">–</option><option v-for="k in konten" :key="k">{{ k }}</option></select></label>
          <label class="block"><span class="label mb-1 block">Verwendungszweck</span><input v-model="zahlung.referenz" class="field" /></label>
        </div>
        <button class="btn btn-primary mt-3 w-full justify-center" :disabled="!(zahlung.betrag > 0)" @click="zahlen">Zahlung buchen</button>
      </section>
      <section v-if="r.zahlungen.length" class="card p-5">
        <h3 class="mb-3 text-sm font-semibold">Zahlungen</h3>
        <ul class="space-y-2">
          <li v-for="z in r.zahlungen" :key="z.id" class="rounded-xl border border-line p-3 text-sm" :class="z.storniert ? 'opacity-50' : ''">
            <div class="flex items-center justify-between gap-3"><span class="tnum" :class="z.storniert ? 'line-through' : 'font-semibold'">{{ eur(z.betrag) }}</span><span class="text-xs text-mute">{{ de(z.datum) }}</span></div>
            <div class="text-xs text-mute">{{ z.konto }}<template v-if="z.referenz"> · {{ z.referenz }}</template><template v-if="z.storniert"> · storniert: {{ z.stornoGrund }}</template></div>
            <template v-if="!z.storniert && darfBuchen">
              <button v-if="zahlungWeg !== z.id" class="mt-1 text-xs text-mute hover:text-accent" @click="zahlungWeg = z.id">Stornieren …</button>
              <div v-else class="mt-2 flex gap-2"><input v-model="stornoGrund.zahlung" class="field !py-1.5" placeholder="Grund (Pflicht)" /><button class="btn !py-1.5" :disabled="!stornoGrund.zahlung.trim()" @click="zahlungStorno(z.id)">OK</button></div>
            </template>
          </li>
        </ul>
      </section>

      <!-- Mahnung -->
      <section v-if="zahlbar && darfBuchen && r.tageUeberfaellig > 0 && naechsteStufe" class="card p-5">
        <h3 class="mb-2 flex items-center gap-2 text-sm font-semibold"><BellRing :size="16" class="text-accent" /> Mahnwesen</h3>
        <button class="btn w-full justify-center" @click="mahnen">{{ naechsteStufe }} anlegen</button>
      </section>
      <section v-if="r.mahnungen.length" class="card p-5">
        <h3 class="mb-2 text-sm font-semibold">Mahnungen zu dieser Rechnung</h3>
        <ul class="space-y-1.5 text-sm"><li v-for="m in r.mahnungen" :key="m.id" class="flex items-center justify-between gap-2"><RouterLink :to="`/mahnungen/${m.id}`" class="text-accent hover:underline">{{ m.stufe }}</RouterLink><span class="flex items-center gap-2 text-xs text-mute">{{ de(m.datum) }} <StatusBadge :status="m.status" /></span></li></ul>
      </section>

      <!-- Storno -->
      <section v-if="festgeschrieben && darfBuchen" class="card p-5">
        <h3 class="mb-2 flex items-center gap-2 text-sm font-semibold"><Undo2 :size="16" class="text-accent" /> Stornieren</h3>
        <p class="mb-2 text-xs text-mute">Erzeugt eine Stornorechnung mit eigener Nummer. Menge und Sonderkosten sind danach im Auftrag wieder frei.</p>
        <RechnungPruefung :punkte="stornoPunkte" :kunde-id="r.kundeId" class="mb-2" />
        <input v-model="stornoGrund.rechnung" class="field" placeholder="Grund (Pflicht)" @focus="stornoPruefen" />
        <button class="btn mt-2 w-full justify-center" :class="frage === 'storno' ? '!border-accent !bg-accent-soft !text-accent' : '!text-mute'" :disabled="!stornoGrund.rechnung.trim()" @click="bestaetigt('storno', stornieren)">{{ frage === 'storno' ? (stopp(stornoPunkte) ? 'Wirklich ohne E-Rechnung stornieren?' : 'Wirklich stornieren?') : 'Rechnung stornieren' }}</button>
      </section>
      <section v-if="r.stornoZu || r.storniertDurch" class="card p-5 text-sm">
        <p v-if="r.stornoZu">Stornorechnung zu <RouterLink :to="`/rechnungen/${r.stornoZu}`" class="text-accent hover:underline tnum">{{ store.rechnung(r.stornoZu)?.nummer || r.stornoZu }}</RouterLink>. Grund: {{ r.stornoGrund }}</p>
        <p v-if="r.storniertDurch">Storniert durch <RouterLink :to="`/rechnungen/${r.storniertDurch}`" class="text-accent hover:underline tnum">{{ store.rechnung(r.storniertDurch)?.nummer || r.storniertDurch }}</RouterLink>.</p>
      </section>

      <section class="card p-5">
        <h3 class="mb-2 text-sm font-semibold">Herkunft</h3>
        <ul class="space-y-1 text-sm">
          <li class="flex items-center gap-2"><FileText :size="14" class="text-mute" /> Auftrag <RouterLink :to="`/auftraege/${r.auftragId}`" class="text-accent hover:underline tnum">{{ r.auftragId }}</RouterLink></li>
          <li v-for="l in lieferscheine" :key="l.id" class="flex items-center gap-2"><Truck :size="14" class="text-mute" /> Lieferschein <RouterLink :to="`/lieferscheine/${l.id}`" class="text-accent hover:underline tnum">{{ l.id }}</RouterLink><span v-if="l.datum" class="text-xs text-mute">vom {{ de(l.datum) }}</span></li>
        </ul>
        <p v-if="r.inhaltHash" class="mt-3 flex items-start gap-1.5 break-all text-[11px] text-mute"><ShieldCheck :size="13" class="mt-0.5 shrink-0" /> Prüfsumme (SHA-256) {{ r.inhaltHash }}<br />festgeschrieben {{ de(r.festgeschriebenAm) }} von {{ r.festgeschriebenVon }}</p>
      </section>
    </aside>
    <AngebotMailDialog v-if="mailOffen" :rechnung="r" @schliessen="mailOffen = false" @gesendet="mailGesendet" />
  </div>
  <div v-else class="card mx-auto grid max-w-lg place-items-center p-14 text-center">
    <p class="font-medium">Rechnung nicht gefunden</p>
    <RouterLink to="/rechnungen" class="btn mt-4">Zur Liste</RouterLink>
  </div>
</template>
