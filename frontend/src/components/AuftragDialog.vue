<script setup>
import { ref, reactive, computed, onMounted } from 'vue';
import { mitZip } from '../lib/zipUi.js';
import { X, AlertTriangle, ShoppingCart, ChevronDown, Workflow, Truck, Hash, FileUp, Loader, CheckCircle2 } from '@lucide/vue';
import BestellungDialog from './BestellungDialog.vue';
import { pdfjs } from '../lib/pdf.js';
import { textAusSeite } from '../lib/zeichnungText.js';
import { bestellungLesen } from '../lib/bestellung.js';
import PartImage from './PartImage.vue';
import BestellnrFeld from './BestellnrFeld.vue';
import NumField from './NumField.vue';
import Toggle from './Toggle.vue';
import ArbeitsplanEditor from './ArbeitsplanEditor.vue';
import { optionen, auftragsPosition } from '../lib/beleg.js';
import { useBelege } from '../stores/belege.js';
import { planAus } from '../lib/fertigung.js';
import { useStamm } from '../stores/stamm.js';
import { eur, uid } from '../lib/format.js';
import { bereich, bereichText, formatNr, hoechste } from '../lib/serien.js';
import SerienFeld from './SerienFeld.vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import DatumFeld from './DatumFeld.vue';

const props = defineProps({ angebot: { type: Object, required: true } });
const emit = defineEmits(['schliessen', 'angelegt']);
const ui = useUi();
const b = useBelege();
const stamm = useStamm();
const kundeId = props.angebot.kopf.kundeId;

const bestellt = computed(() => b.bestelltFuer(props.angebot.id));
// aus einer Bestellung des Kunden (Workbench „Bestellung einlesen“): Nummer, Menge, Termin und Preis laut Bestellung
const bestellnr = reactive({ wert: props.angebot.kopf.bestellung?.nr ?? '' });
const bestellungVon = (p) => (Number(p.teil.bestellung?.preis) > 0 ? p.teil.bestellung : null);

// pro Angebotsposition: Auswahl der Staffel, Menge, Liefertermin und welche Kosten berechnet werden
const zustand = reactive(props.angebot.positionen.map((p) => {
  const opt = optionen(p.teil, p.ergebnis);
  // Arbeitsplan: am Bauteil gespeichert hat Vorrang, sonst der aus dem Angebot, sonst leer
  const plan = stamm.planFuer(kundeId, p.teil.teilenummer) ?? JSON.parse(JSON.stringify(p.teil.arbeitsgaenge ?? []));
  const best = bestellungVon(p);
  return { key: p.key, aktiv: (bestellt.value[p.key] ?? 0) === 0, optId: opt[0].id, menge: best?.menge || opt[0].menge, termin: best?.termin || p.teil.liefertermin || '', kundenSerialnr: '', serienStart: '', teilenummer: '', kostenAus: {}, plan, planSpeichern: true, planOffen: false };
}));

// Seriennummern: Stammdaten des Bauteils (Kennzeichen und letzte vergebene Nummer) frisch holen
const bauteile = ref({});
onMounted(async () => {
  try {
    const l = await call('cnc_one.api.stammdaten.liste', { art: 'bauteil' });
    bauteile.value = Object.fromEntries(l.map((b) => [b.id, b]));
    // Startnummer vorbelegen: die letzte vergebene Nummer des Bauteils plus eins
    props.angebot.positionen.forEach((p, i) => {
      const b = bauteile.value[p.bauteilId];
      if (b?.seriennummern && b.letzteSeriennummer > 0 && !zustand[i].serienStart) zustand[i].serienStart = formatNr(b.letzteSeriennummer + 1, b.serienStellen);
    });
  } catch { /* ohne Stammdaten geht der Dialog trotzdem, die Nummer wird dann von Hand eingegeben */ }
});
const serieVon = (p) => (p.bauteilId && bauteile.value[p.bauteilId] ? !!bauteile.value[p.bauteilId].seriennummern : !!(p.seriennummern || p.teil.seriennummern));
const letzte = (p) => bauteile.value[p.bauteilId]?.letzteSeriennummer ?? 0;
const stellenVon = (p) => bauteile.value[p.bauteilId]?.serienStellen ?? 4;

const sicht = computed(() => props.angebot.positionen.map((p, i) => {
  const z = zustand[i];
  const opts = optionen(p.teil, p.ergebnis);
  const opt = opts.find((o) => o.id === z.optId) ?? opts[0];
  const best = bestellungVon(p);
  const kalk = auftragsPosition(p.teil, p.ergebnis, opt, z.menge);
  // Preis laut Bestellung: Stückpreis wie bestellt, keine eigenen Kostenzeilen
  const pos = best ? { ...kalk, einzelpreis: Number(best.preis), kosten: [], unterStaffel: false } : kalk;
  const kosten = pos.kosten.map((k) => ({ ...k, an: !z.kostenAus[k.label] }));
  const summe = pos.einzelpreis * pos.menge + kosten.filter((k) => k.an).reduce((s, k) => s + k.betrag, 0);
  const stellen = stellenVon(p);
  const br = bereich(z.serienStart, pos.menge);
  const serie = serieVon(p) ? { letzte: letzte(p), stellen, bereich: br, passt: !br || br.bis <= hoechste(stellen) } : null;
  return { p, z, opts: best ? [] : opts, opt, pos, kosten, summe, serie, best };
}));

const gesamt = computed(() => sicht.value.filter((s) => s.z.aktiv).reduce((x, s) => x + s.summe, 0));
const anzahl = computed(() => sicht.value.filter((s) => s.z.aktiv).length);
// Auftrag nur für echte Bauteile: ohne Teilenummer hier nachtragen (sie geht auch ins Angebot und ans Bauteil)
const nummerVon = (s) => String(s.p.teil.teilenummer ?? '').trim() || String(s.z.teilenummer ?? '').trim();
const ohneNummer = computed(() => sicht.value.filter((s) => s.z.aktiv && !nummerVon(s)));
const serieFehlt = computed(() => sicht.value.some((s) => s.z.aktiv && s.serie && (!s.serie.bereich || !s.serie.passt)));

function waehle(s, o) { s.z.optId = o.id; s.z.menge = o.menge; }

// Bestellung des Kunden (PDF): Nummer, Mengen und Termine vorbelegen; nach dem Anlegen wird sie mit dem Auftrag
// abgeglichen (PDF links, Werte rechts) und an den Auftrag gekoppelt
const bestellPdf = ref(null);
const liest = ref(false);
const gelesen = ref(null); // { kopf, positionen }
const zuordnung = reactive({}); // Angebotsposition → Position der Bestellung
const norm = (t) => String(t ?? '').toLowerCase().replace(/[^a-z0-9]/g, '');
function passendeBestellposition(p, positionen) {
  const tn = norm(p.teil.teilenummer), zn = norm(p.teil.zeichnungsnr);
  return positionen.find((x) => tn && (norm(x.teilenummer) === tn || norm(x.text).includes(tn)))
    ?? positionen.find((x) => zn && zn.length > 4 && norm(x.text).includes(zn)) ?? null;
}
async function bestellungGewaehlt(f) {
  if (f && /\.zip$/i.test(f.name)) f = (await mitZip([f], ['pdf']))[0];
  if (!f) return;
  if (!/\.pdf$/i.test(f.name) && f.type !== 'application/pdf') { ui.toast('Bitte eine PDF-Datei wählen.', 'warn'); return; }
  bestellPdf.value = f;
  liest.value = true;
  try {
    const aufgabe = pdfjs.getDocument({ isEvalSupported: false, data: new Uint8Array(await f.arrayBuffer()) });
    const doc = await aufgabe.promise;
    const seiten = [];
    for (let i = 1; i <= Math.min(doc.numPages, 10); i++) seiten.push(await textAusSeite(await doc.getPage(i)));
    aufgabe.destroy();
    const vorlage = (await call('cnc_one.api.bestellung.erkennen', { kunde: kundeId }).catch(() => ({}))).vorlage ?? {};
    const r = bestellungLesen(seiten, vorlage);
    gelesen.value = r;
    if (r.kopf.bestellnr && !bestellnr.wert) bestellnr.wert = r.kopf.bestellnr;
    sicht.value.forEach((s) => {
      const x = passendeBestellposition(s.p, r.positionen);
      zuordnung[s.p.key] = x;
      if (!x) return;
      s.z.aktiv = true;
      if (x.menge) {
        s.z.menge = x.menge;
        // die Staffel, die zur bestellten Menge passt
        const o = [...s.opts].filter((o) => o.menge <= x.menge).sort((a, b) => b.menge - a.menge)[0];
        if (o) s.z.optId = o.id;
      }
      if (x.termin) s.z.termin = x.termin;
      // Seriennummern laut Bestellung: als Startnummer übernehmen (ohne Kennzeichen am Bauteil schaltet der Server sie ein)
      if (x.serien) s.z.serienStart = formatNr(x.serien.von, x.serien.stellen);
    });
    const ohne = sicht.value.filter((s) => !zuordnung[s.p.key]).length;
    ui.toast(ohne ? `Bestellung gelesen, ${ohne} Position(en) nicht gefunden` : 'Bestellung gelesen, alle Positionen gefunden', ohne ? 'warn' : 'ok');
  } catch (e) {
    ui.toast(`Das PDF ließ sich nicht lesen: ${e.message}`, 'warn');
    bestellPdf.value = null;
  } finally { liest.value = false; }
}
const neuerAuftrag = ref(null);

const speichert = ref(false);
// Gleich nach dem Auftrag: Schwärzungsentwürfe für die Zeichnungen der Positionen, im Hintergrund im Browser (die
// Zeichnungen verlassen den Rechner nicht). Freigeben muss ein Mensch, im Auftrag oder in der Fertigung.
async function entwuerfeAnstossen(auftragId) {
  try {
    const liste = await call('cnc_one.api.schwaerzen.zeichnungen_fuer_auftrag', { auftrag: auftragId });
    if (!liste?.length) return;
    const { useSchwaerzen } = await import('../stores/schwaerzen.js');
    useSchwaerzen().automatisch(liste);
    ui.toast(`Schwärzungsentwürfe für ${liste.length} Zeichnung${liste.length === 1 ? '' : 'en'} werden erstellt (bitte danach prüfen)`, 'ok');
  } catch { /* der Auftrag ist angelegt; schwärzen geht auch später */ }
}

async function anlegen() {
  if (speichert.value) return;
  const aktive = sicht.value.filter((s) => s.z.aktiv);
  // Der Server rechnet Preise und Summen selbst; hier geht nur die Auswahl hin.
  const positionen = aktive.map((s) => ({
    angebotKey: s.p.key,
    ...(String(s.p.teil.teilenummer ?? '').trim() ? {} : { teilenummer: nummerVon(s) }),
    optionId: s.z.optId,
    menge: s.z.menge,
    termin: s.z.termin,
    kostenAus: Object.keys(s.z.kostenAus).filter((label) => s.z.kostenAus[label]),
    arbeitsgaenge: planAus(s.z.plan, uid),
    planSpeichern: s.z.planSpeichern,
    kundenSerialnr: s.z.kundenSerialnr,
    serienStart: s.serie || zuordnung[s.p.key]?.serien ? String(s.z.serienStart ?? '') : '',
    serienBestellung: zuordnung[s.p.key]?.serien ?? null,
    ...(s.best ? { bestellposition: s.best.position ?? '', bestellpreis: Number(s.best.preis), preisform: 'Bestellung' } : {}),
  }));
  speichert.value = true;
  const neu = await b.auftragAnlegen({ angebotId: props.angebot.id, kundenbestellnr: bestellnr.wert, positionen });
  speichert.value = false;
  if (!neu) return;
  entwuerfeAnstossen(neu.id);
  for (const s of aktive) {
    if (s.z.planSpeichern && s.z.plan.length) stamm.planEintragen(kundeId, nummerVon(s), planAus(s.z.plan, uid));
  }
  // mit Bestellung: gleich mit dem Auftrag abgleichen und koppeln
  if (bestellPdf.value) { neuerAuftrag.value = neu; return; }
  emit('angelegt', neu);
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <Transition name="pop" appear>
        <div class="card flex max-h-[92vh] w-[min(920px,96vw)] flex-col overflow-hidden shadow-2xl">
          <header class="flex items-center justify-between border-b border-line px-6 py-4">
            <div>
              <h2 class="text-base font-semibold">In Auftrag übernehmen</h2>
              <p class="text-xs text-mute">{{ angebot.id }} · {{ angebot.kopf.kundeName }}</p>
            </div>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
          </header>

          <div class="min-h-0 flex-1 space-y-3 overflow-auto px-6 py-5">
            <div class="flex flex-wrap items-end gap-3">
              <label class="block w-full max-w-sm"><span class="label mb-1 block">Bestellnummer des Kunden</span><BestellnrFeld v-model="bestellnr.wert" :kunde-id="kundeId" platzhalter="z. B. PO-48211" /></label>
              <label class="btn cursor-pointer" title="Mengen, Termine und Bestellnummer aus dem PDF übernehmen; nach dem Anlegen wird die Bestellung mit dem Auftrag abgeglichen"
                @dragover.prevent @drop.prevent.stop="bestellungGewaehlt($event.dataTransfer?.files?.[0])">
                <Loader v-if="liest" :size="15" class="animate-spin" /><FileUp v-else :size="15" /> {{ bestellPdf ? bestellPdf.name : 'Bestellung des Kunden (PDF)' }}
                <input type="file" accept="application/pdf,.pdf,.zip" class="hidden" @change="bestellungGewaehlt($event.target.files[0]); $event.target.value = ''" />
              </label>
            </div>
            <p v-if="bestellPdf && !liest" class="text-xs text-mute">Nach „Auftrag anlegen“ öffnet sich der Abgleich: links die Bestellung, rechts die erkannten Werte gegen den Auftrag.</p>

            <p v-if="ohneNummer.length" class="flex items-start gap-2 rounded-xl bg-warn/10 px-3 py-2 text-sm text-warn"><AlertTriangle :size="15" class="mt-0.5 shrink-0" /> {{ ohneNummer.length === 1 ? 'Eine Position hat' : `${ohneNummer.length} Positionen haben` }} keine Teilenummer: {{ ohneNummer.map((s) => s.p.teil.name).join(', ') }}. Ein Auftrag geht nur für Bauteile mit Teilenummer: bitte unten an der Position eintragen (sie kommt auch ins Angebot und ans Bauteil).</p>

            <div v-for="s in sicht" :key="s.p.key" class="rounded-2xl border p-4 transition" :class="s.z.aktiv ? 'border-line bg-surface' : 'border-line/60 bg-surface2 opacity-70'">
              <div class="flex items-start gap-4">
                <PartImage iso :teil="s.p.teil" :groesse="60" />
                <div class="min-w-0 flex-1">
                  <div class="flex items-start justify-between gap-3">
                    <div>
                      <div class="font-medium"><span v-if="s.best?.position" class="mr-1.5 text-mute" title="Position in der Bestellung des Kunden">Pos. {{ s.best.position }}</span>{{ s.p.teil.name }}</div>
                      <div class="text-xs text-mute">{{ s.p.teil.teilenummer }}<input v-if="!s.p.teil.teilenummer" v-model="s.z.teilenummer" class="field !inline-block !w-44 !py-0.5 text-xs" :class="s.z.aktiv && !s.z.teilenummer.trim() ? '!border-warn !bg-warn/10' : ''" placeholder="Teilenummer eintragen" /><template v-if="bestellt[s.p.key]"> · bereits bestellt: {{ bestellt[s.p.key] }} Stk</template></div>
                      <div v-if="zuordnung[s.p.key]" class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-ok"><CheckCircle2 :size="13" /> In der Bestellung: Pos. {{ zuordnung[s.p.key].bestellposition || '–' }} · {{ zuordnung[s.p.key].menge }} {{ zuordnung[s.p.key].einheit || 'Stk' }} × {{ eur(zuordnung[s.p.key].preis) }}<template v-if="zuordnung[s.p.key].betrag"> = {{ eur(zuordnung[s.p.key].betrag) }}</template></div>
                      <div v-else-if="gelesen" class="mt-1 text-xs text-warn">Nicht in der Bestellung gefunden</div>
                      <div v-if="zuordnung[s.p.key]?.serien" class="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs" :class="s.serie ? 'text-mute' : 'text-warn'"><Hash :size="12" class="text-accent" /> Seriennummern laut Bestellung {{ formatNr(zuordnung[s.p.key].serien.von, zuordnung[s.p.key].serien.stellen) }} bis {{ formatNr(zuordnung[s.p.key].serien.bis, zuordnung[s.p.key].serien.stellen) }}<template v-if="!s.serie"> · am Bauteil noch nicht eingeschaltet, wird mit dem Auftrag eingeschaltet</template><template v-if="zuordnung[s.p.key].serien.anzahl !== s.z.menge"> · {{ zuordnung[s.p.key].serien.anzahl }} Nummern für {{ s.z.menge }} Stk</template></div>
                    </div>
                    <Toggle v-model="s.z.aktiv" label="Bestellen" />
                  </div>

                  <div v-if="s.z.aktiv" class="mt-3 space-y-3">
                    <div class="flex flex-wrap items-end gap-3">
                      <div v-if="s.opts.length > 1">
                        <div class="label mb-1">Angebotene Staffel</div>
                        <div class="flex flex-wrap gap-1.5">
                          <button v-for="o in s.opts" :key="o.id" class="rounded-xl border px-3 py-1.5 text-left text-sm transition" :class="s.z.optId === o.id ? 'border-accent bg-accent-soft text-accent' : 'border-line hover:border-mute'" @click="waehle(s, o)">
                            <div class="font-semibold tnum">{{ o.label }}</div><div class="text-[11px] opacity-80 tnum">{{ eur(o.einzel) }} / Stk</div>
                          </button>
                        </div>
                      </div>
                      <NumField v-model="s.z.menge" label="Bestellte Menge" unit="Stk" :decimals="0" :min="1" class="w-36" />
                      <label class="block"><span class="label mb-1 block">Liefertermin</span><DatumFeld v-model="s.z.termin" /></label>
                      <label class="block" title="Nummer des Kunden für alle Teile dieser Position (z. B. aus dem Werkzeugbau); steht auf der Auftragsbestätigung. Nicht zu verwechseln mit unseren Seriennummern je Stück."><span class="label mb-1 block">Kunden-Serialnr.</span><input v-model="s.z.kundenSerialnr" class="field w-52" maxlength="60" placeholder="falls vorhanden" /></label>
                    </div>

                    <div v-if="s.serie" class="rounded-xl border border-line p-3">
                      <div class="flex flex-wrap items-end gap-3">
                        <SerienFeld v-model="s.z.serienStart" :stellen="s.serie.stellen" label="Seriennummern ab" class="w-44" />
                        <div class="pb-2 text-sm"><Hash :size="14" class="mr-1 inline text-accent" /><template v-if="s.serie.bereich && s.serie.passt">Nummern <span class="font-semibold tnum">{{ bereichText(s.serie.bereich.von, s.serie.bereich.bis, s.serie.stellen) }}</span> ({{ s.pos.menge }} Stk)</template><span v-else-if="s.serie.bereich" class="text-warn">Die Nummern bis {{ s.serie.bereich.bis }} passen nicht in {{ s.serie.stellen }} Stellen.</span><span v-else class="text-warn">Bitte die erste Nummer eingeben, die der Kunde genannt hat.</span></div>
                      </div>
                      <p class="mt-1.5 text-xs text-mute"><template v-if="s.serie.letzte">Letzte vergebene Nummer dieses Bauteils: <span class="tnum">{{ formatNr(s.serie.letzte, s.serie.stellen) }}</span>. </template><template v-else>Für dieses Bauteil ist noch keine Nummer gespeichert, die Startnummer bitte aus der Bestellung eintragen. </template>Seriennummern bestehen nur aus Ziffern ({{ s.serie.stellen }} Stellen, z. B. {{ formatNr(1, s.serie.stellen) }}), laufen fortlaufend und die letzte wird am Bauteil gemerkt.</p>
                      <p v-if="s.serie.bereich && s.serie.letzte && s.serie.bereich.von !== s.serie.letzte + 1" class="mt-1 flex items-center gap-1.5 text-xs text-warn"><AlertTriangle :size="13" /> Das ist nicht die nächste Nummer nach {{ formatNr(s.serie.letzte, s.serie.stellen) }}. Bitte prüfen.</p>
                    </div>

                    <p v-if="s.pos.unterStaffel" class="flex items-center gap-2 text-xs text-warn"><AlertTriangle :size="14" /> Der Staffelpreis gilt ab {{ s.pos.staffelMenge }} Stk, die Menge liegt darunter.</p>

                    <div class="rounded-xl bg-surface2 px-4 py-3 text-sm">
                      <div v-if="s.best" class="mb-1 text-xs text-mute">Preis laut Bestellung des Kunden</div>
                      <div class="flex justify-between"><span>{{ s.pos.menge }} Stk × {{ eur(s.pos.einzelpreis) }}</span><span class="tnum">{{ eur(s.pos.einzelpreis * s.pos.menge) }}</span></div>
                      <div v-for="k in s.kosten" :key="k.label" class="mt-1.5 flex items-center justify-between gap-3 text-mute">
                        <span class="flex items-center gap-2">↳ {{ k.label }}</span>
                        <span class="flex items-center gap-3"><label class="flex cursor-pointer items-center gap-1.5 text-xs"><input type="checkbox" :checked="k.an" class="accent-[var(--accent)]" @change="s.z.kostenAus[k.label] = !$event.target.checked" /> berechnen</label><span class="tnum" :class="k.an ? '' : 'line-through opacity-50'">{{ eur(k.betrag) }}</span></span>
                      </div>
                      <div class="mt-2 flex justify-between border-t border-line pt-2 font-semibold"><span>Summe Position</span><span class="tnum">{{ eur(s.summe) }}</span></div>
                    </div>

                    <div class="rounded-xl border border-line">
                      <button class="flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm" @click="s.z.planOffen = !s.z.planOffen">
                        <Workflow :size="15" class="text-accent" />
                        <span class="font-medium">Arbeitsgänge</span>
                        <span class="text-xs text-mute">{{ s.z.plan.length ? s.z.plan.map((a) => a.name || '?').join(' → ') : 'noch keine, kann auch später in der Fertigung ergänzt werden' }}</span>
                        <ChevronDown :size="15" class="ml-auto text-mute transition" :class="s.z.planOffen ? 'rotate-180' : ''" />
                      </button>
                      <div v-if="s.z.planOffen" class="border-t border-line p-4">
                        <ArbeitsplanEditor :arbeitsgaenge="s.z.plan" :kunde-id="kundeId" :teilenummer="s.p.teil.teilenummer" :teil-info="s.p.teil" />
                        <div class="mt-3"><Toggle v-model="s.z.planSpeichern" klein label="Beim Anlegen des Auftrags am Bauteil speichern" /></div>
                        <p v-if="s.z.plan.some((a) => a.typ === 'fremd')" class="mt-2 flex items-center gap-1.5 text-xs text-mute"><Truck :size="13" /> Fremdvergaben werden nach dem Auftrag beim Lieferanten bestellt (folgt als eigener Schritt).</p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <footer class="flex items-center justify-between gap-4 border-t border-line bg-surface2 px-6 py-4">
            <div><div class="text-xs text-mute">{{ anzahl }} Position{{ anzahl === 1 ? '' : 'en' }}</div><div class="text-xl font-semibold tnum">{{ eur(gesamt) }} <span class="text-xs font-normal text-mute">netto</span></div></div>
            <div class="flex gap-2">
              <button class="btn" @click="emit('schliessen')">Abbrechen</button>
              <button class="btn btn-primary" :disabled="!anzahl || speichert || serieFehlt || ohneNummer.length > 0" :class="!anzahl || speichert || serieFehlt || ohneNummer.length ? 'pointer-events-none opacity-40' : ''" :title="ohneNummer.length ? 'Erst die fehlenden Teilenummern eintragen' : ''" @click="anlegen"><ShoppingCart :size="16" /> Auftrag anlegen</button>
            </div>
          </footer>
        </div>
      </Transition>
    </div>
    <BestellungDialog v-if="neuerAuftrag" :auftrag="neuerAuftrag" :datei="bestellPdf" @schliessen="emit('angelegt', neuerAuftrag)" @fertig="emit('angelegt', $event)" />
  </Teleport>
</template>
