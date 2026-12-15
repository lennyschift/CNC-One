<script setup>
import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { ArrowLeft, Printer, PackageCheck, XCircle, PenLine, FileType, Download } from '@lucide/vue';
import { useUi } from '../stores/ui.js';
import BelegPdf from '../components/BelegPdf.vue';
import BelegEditor from '../components/BelegEditor.vue';
import BilderSchalter from '../components/BilderSchalter.vue';
import { belegPdfUrl, pdfDrucken, pdfHerunterladen } from '../lib/belegpdf.js';
import StatusBadge from '../components/StatusBadge.vue';
import { useLieferung } from '../stores/lieferung.js';
import { useRechnung } from '../stores/rechnung.js';

const route = useRoute();
const l = useLieferung();
const re = useRechnung();
const ls = computed(() => l.lieferschein(route.params.id));
const auftraege = computed(() => [...new Set((ls.value?.positionen ?? []).map((p) => p.auftragId).filter(Boolean))]);
const stornoFrage = ref(false);
function stornieren() {
  if (!stornoFrage.value) { stornoFrage.value = true; setTimeout(() => { stornoFrage.value = false; }, 4000); return; }
  l.stornieren(ls.value.id);
  stornoFrage.value = false;
}
// Angezeigt und gedruckt wird das PDF vom Server; nach „geliefert“ ist es festgeschrieben
const ui = useUi();
const geladen = ref(Date.now()); // neu laden, wenn z. B. die Bauteilbilder umgeschaltet werden
const textGeaendert = ref(0);
const pdfUrl = computed(() => (ls.value ? belegPdfUrl('Lieferschein', ls.value.id, `${ls.value.status}-${geladen.value}-${textGeaendert.value}`) : ''));
// bereit: im Blatt beschriften (Einleitung, Hinweis je Position, allgemeine Hinweise), sonst das abgelegte PDF
const bearbeitbar = computed(() => ls.value?.status === 'Bereit');
const ansicht = ref('bearbeiten');
const editor = ref(null);
function zeigePdf() {
  editor.value?.alleSpeichern();
  ansicht.value = 'pdf';
}
async function herunterladen(name) {
  try { await pdfHerunterladen(pdfUrl.value, name); } catch (e) { ui.toast(e.message, 'warn'); }
}
async function drucken() {
  await editor.value?.alleSpeichern();
  try { await pdfDrucken(pdfUrl.value); } catch (e) { ui.toast(e.message, 'warn'); }
}
async function geliefert() {
  await editor.value?.alleSpeichern();
  l.geliefertSetzen(ls.value.id);
}
</script>

<template>
  <div v-if="ls" class="mx-auto grid max-w-[1300px] items-start gap-6 xl:grid-cols-[1fr_340px]">
    <div class="min-w-0">
      <div class="no-print mx-auto mb-3 flex max-w-[820px] flex-wrap items-center justify-between gap-2">
        <div v-if="bearbeitbar" class="inline-flex rounded-xl border border-line bg-surface p-0.5 text-sm">
          <button class="flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition" :class="ansicht === 'bearbeiten' ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="ansicht = 'bearbeiten'"><PenLine :size="14" /> Im Blatt bearbeiten</button>
          <button class="flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition" :class="ansicht === 'pdf' ? 'bg-accent-soft font-medium text-accent' : 'text-mute hover:text-ink'" @click="zeigePdf"><FileType :size="14" /> PDF ansehen</button>
        </div>
        <span v-else />
        <BilderSchalter :doctype="'Lieferschein'" :beleg-id="ls.id" class="justify-end" @geaendert="geladen = Date.now()" />
      </div>
      <BelegEditor v-if="bearbeitbar && ansicht === 'bearbeiten'" ref="editor" doctype="Lieferschein" :beleg-id="ls.id" :stand="String(geladen)" @gespeichert="textGeaendert++" />
      <BelegPdf v-else :url="pdfUrl" :name="`Lieferschein ${ls.id}.pdf`" />
    </div>

    <aside class="no-print space-y-4 xl:sticky xl:top-0">
      <RouterLink to="/lieferscheine" class="inline-flex items-center gap-1.5 text-sm text-mute hover:text-ink"><ArrowLeft :size="15" /> Alle Lieferscheine</RouterLink>
      <section class="card p-5">
        <div class="flex items-center justify-between"><h2 class="font-semibold tnum">{{ ls.id }}</h2><StatusBadge :status="ls.status" /></div>
        <p class="mt-1 text-sm text-mute">{{ ls.kundeName }}</p>
        <div class="mt-5 space-y-2">
          <button v-if="ls.status === 'Bereit'" class="btn btn-primary w-full justify-center" @click="geliefert"><PackageCheck :size="16" /> Als geliefert markieren</button>
          <button class="btn w-full justify-center" @click="drucken"><Printer :size="16" /> Drucken</button>
          <button class="btn w-full justify-center" @click="herunterladen(`Lieferschein ${ls.id}.pdf`)"><Download :size="16" /> PDF herunterladen</button>
          <button v-if="ls.status !== 'Storniert'" class="btn w-full justify-center" :class="stornoFrage ? '!border-accent !bg-accent-soft !text-accent' : '!text-mute'" @click="stornieren"><XCircle :size="16" /> {{ stornoFrage ? 'Wirklich stornieren?' : 'Stornieren' }}</button>
        </div>
        <p v-if="ls.status === 'Bereit'" class="mt-3 text-xs text-mute">Hinweise zu den Positionen und allgemeine Angaben schreibst du direkt im Blatt, auch fett, größer oder farbig. Mit „geliefert“ wird der Lieferschein festgeschrieben.</p>
        <p v-if="ls.status === 'Bereit'" class="mt-2 text-xs text-mute">Die Menge ist im Fertigbauteil Lager schon abgebucht. Ist noch nicht alles gefertigt, steht dort ein Minus, das mit der Fertigung ausgeglichen wird.</p>
        <p v-if="ls.status === 'Storniert'" class="mt-3 text-xs text-mute">Storniert: die Menge ist ins Lager zurückgebucht und im Auftrag wieder frei.</p>
      </section>
      <section v-if="ls.rechnungen?.length" class="card p-5">
        <h3 class="mb-2 text-sm font-semibold">Berechnet in</h3>
        <ul class="space-y-1 text-sm"><li v-for="r in ls.rechnungen" :key="r"><RouterLink :to="`/rechnungen/${r}`" class="text-accent hover:underline tnum">{{ re.rechnung(r)?.nummer || 'Entwurf' }}</RouterLink></li></ul>
      </section>
      <section v-if="auftraege.length" class="card p-5">
        <h3 class="mb-2 text-sm font-semibold">Zugehörige Aufträge</h3>
        <ul class="space-y-1 text-sm"><li v-for="a in auftraege" :key="a"><RouterLink :to="`/auftraege/${a}`" class="text-accent hover:underline tnum">{{ a }}</RouterLink></li></ul>
      </section>
    </aside>
  </div>
  <div v-else class="card mx-auto grid max-w-lg place-items-center p-14 text-center">
    <p class="font-medium">Lieferschein nicht gefunden</p>
    <RouterLink to="/lieferscheine" class="btn mt-4">Zur Liste</RouterLink>
  </div>
</template>
