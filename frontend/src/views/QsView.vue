<script setup>
// QS – Qualitätsmanagement. Reiter: Prüfmittel (gegliedert nach Art → Maß → Exemplare, Import aus Excel),
// Prüfberichte (welche Fertigungsbauteile einen brauchen; Ballons und Messwerte folgen) und die Gliederung (Arten).
import { ref, computed, onMounted, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Ruler, ClipboardCheck, ListTree, ScanLine, Plus, FileSpreadsheet, Search, X, Pencil, Copy, Trash2, ChevronDown, ChevronRight, AlertTriangle, Check, Play } from '@lucide/vue';
import { useQs } from '../stores/qs.js';
import { useUi } from '../stores/ui.js';
import { call } from '../data/api.js';
import { datumText, kwText } from '../lib/kw.js';
import { tageBis } from '../lib/frist.js';
import PruefmittelDialog from '../components/qs/PruefmittelDialog.vue';
import PruefmittelImport from '../components/qs/PruefmittelImport.vue';
import PartImage from '../components/PartImage.vue';
import StatusBadge from '../components/StatusBadge.vue';

const route = useRoute();
const router = useRouter();
const qs = useQs();
const ui = useUi();
const REITER = [
  { id: 'pruefmittel', label: 'Prüfmittel', icon: Ruler },
  { id: 'berichte', label: 'Prüfberichte', icon: ClipboardCheck },
  { id: 'plaene', label: 'Prüfpläne', icon: ScanLine },
  { id: 'gliederung', label: 'Gliederung', icon: ListTree },
];
const reiter = computed(() => (REITER.some((r) => r.id === route.params.reiter) ? route.params.reiter : 'pruefmittel'));
onMounted(() => { qs.laden(); });
watch(reiter, (r) => { if (r === 'berichte') qs.berichteLaden(); if (r === 'plaene') qs.plaeneLaden(); }, { immediate: true });
const planSuche = ref('');
const plaeneGefiltert = computed(() => {
  const q = planSuche.value.trim().toLowerCase();
  return q ? qs.plaene.filter((p) => [p.id, p.teilenummer, p.name, p.kundeName, p.revision].some((x) => (x || '').toLowerCase().includes(q))) : qs.plaene;
});

// ---- Prüfmittel
const suche = ref('');
const artFilter = ref('');
const mitAusgemustert = ref(false);
const zu = ref(new Set()); // zugeklappte Arten
const norm = (t) => String(t ?? '').toLowerCase().normalize('NFD').replace(/\p{M}/gu, '');
const passt = (p) => {
  if (!mitAusgemustert.value && p.status === 'Ausgemustert') return false;
  const w = norm(suche.value).split(/\s+/).filter(Boolean);
  return !w.length || w.every((x) => norm([p.art, p.mass, qs.lieferantName(p.lieferant), p.inventarnr, p.info, p.id].join(' ')).includes(x));
};
const gefiltert = computed(() => qs.gliederung
  .filter((g) => !artFilter.value || g.art === artFilter.value)
  .map((g) => ({ ...g, masse: g.masse.map((m) => ({ ...m, exemplare: m.exemplare.filter(passt) })).filter((m) => m.exemplare.length) }))
  .filter((g) => g.masse.length || (!suche.value && artFilter.value === g.art)));
const anzahlJe = (art) => qs.pruefmittel.filter((p) => p.art === art && p.status !== 'Ausgemustert').length;
const faellig = computed(() => qs.pruefmittel.filter((p) => p.status === 'Aktiv' && p.naechstePruefung && tageBis(p.naechstePruefung) < 0).length);
function umklappen(art) { const s = new Set(zu.value); if (s.has(art)) s.delete(art); else s.add(art); zu.value = s; }

const dialog = ref(null); // { vorlage } oder null
const importOffen = ref(false);
const neu = (art = '', mass = '') => { dialog.value = { vorlage: { art: art || artFilter.value || qs.arten[0]?.id || '', mass } }; };
const bearbeiten = (p) => { dialog.value = { vorlage: p }; };
const gleiches = (p) => { const { id, inventarnr, datum, ...rest } = p; dialog.value = { vorlage: { ...rest, inventarnr: '', datum: '' } }; };
function loeschen(p) { if (confirm(`${p.art} ${p.mass} (${p.id}) wirklich löschen? Lieber „Ausgemustert“ setzen, wenn es nur nicht mehr benutzt wird.`)) qs.loeschen(p.id); }
const pruefKlasse = (p) => { if (!p.naechstePruefung) return 'text-mute'; const t = tageBis(p.naechstePruefung); return t < 0 ? 'font-semibold text-accent' : t <= 30 ? 'text-warn' : 'text-mute'; };
const STATUS_KLASSE = { Aktiv: 'bg-ok/15 text-ok', Gesperrt: 'bg-accent-soft text-accent', Ausgemustert: 'bg-surface2 text-mute' };

// ---- Gliederung (Arten)
const NL = String.fromCharCode(10);
const artNeu = ref({ bezeichnung: '', massHinweis: '', masstyp: 'Bohrung' });
const artBearb = ref(null);
async function artAnlegen() {
  if (!artNeu.value.bezeichnung.trim()) return;
  const letzte = Math.max(0, ...qs.arten.map((a) => a.reihenfolge));
  if (await qs.artSpeichern({ ...artNeu.value, reihenfolge: letzte + 10, aktiv: true })) artNeu.value = { bezeichnung: '', massHinweis: '', masstyp: 'Bohrung' };
}
async function artFertig() {
  const b = { ...artBearb.value };
  const alt = qs.artVon(b.id);
  // Maßtyp gewechselt und Toleranzen unverändert: Standard des neuen Typs nehmen
  if (alt && alt.masstyp !== b.masstyp && (b.toleranzenEigen || '').trim() === alt.toleranzen.join(NL)) b.toleranzenEigen = '';
  if (await qs.artSpeichern(b)) artBearb.value = null;
}
async function artVerschieben(a, schritt) {
  const l = [...qs.arten];
  const i = l.findIndex((x) => x.id === a.id);
  const j = i + schritt;
  if (j < 0 || j >= l.length) return;
  [l[i], l[j]] = [l[j], l[i]];
  for (const [k, x] of l.entries()) if (x.reihenfolge !== (k + 1) * 10) await qs.artSpeichern({ ...x, reihenfolge: (k + 1) * 10 });
}

// ---- Prüfberichte
const UMFANG = { 'Jedes Stück': 'jedes Stück messen', 'Erstes Stück je Los': '1 Stück je Los/Charge', Stichprobe: 'Stichprobe' };
const planLink = (x) => ({ path: `/pruefplan/${encodeURIComponent(x.bauteilId)}`, query: { rev: x.revision || '' } });
const startet = ref('');
async function laufStarten(x) {
  startet.value = x.id;
  try {
    const l = await call('cnc_one.api.pruefplan.lauf_anlegen', { fb: x.id, art: 'Endprüfung' });
    router.push(`/prueflauf/${l.id}`);
  } catch (e) { ui.toast(e?.message || 'Der Prüflauf ließ sich nicht anlegen.', 'warn'); } finally { startet.value = ''; }
}
// Fertigungsbauteil ohne Bauteil: Bauteil zur Teilenummer suchen/anlegen, dann direkt in den Prüfplan
const nrEingabe = ref({});
const ordnet = ref('');
async function bauteilZuordnen(x) {
  const nr = (x.teilenummer || nrEingabe.value[x.id] || '').trim();
  if (!nr) { ui.toast('Bitte die Teilenummer eingeben.', 'warn'); return; }
  ordnet.value = x.id;
  try {
    const r = await call('cnc_one.api.pruefplan.bauteil_zuordnen', { fb: x.id, teilenummer: nr });
    x.bauteilId = r.bauteil; x.revision = r.revision || ''; x.teilenummer = x.teilenummer || nr;
    router.push(planLink(x));
  } catch (e) { ui.toast(e?.message || 'Das Bauteil ließ sich nicht zuordnen.', 'warn'); } finally { ordnet.value = ''; }
}
async function berichtWeg(x) { if (await qs.pruefberichtSetzen(x.id, 0)) qs.berichte = qs.berichte.filter((y) => y.id !== x.id); }
</script>

<template>
  <div class="mx-auto max-w-[1400px]">
    <div class="mb-4 flex flex-wrap items-center gap-2">
      <RouterLink v-for="r in REITER" :key="r.id" :to="`/qs/${r.id}`" class="inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-sm transition" :class="reiter === r.id ? 'border-accent/50 bg-accent-soft font-medium text-accent' : 'border-line bg-surface text-mute hover:text-ink'">
        <component :is="r.icon" :size="15" /> {{ r.label }}
        <span v-if="r.id === 'pruefmittel' && qs.geladen" class="text-xs tnum opacity-70">{{ qs.pruefmittel.filter((p) => p.status !== 'Ausgemustert').length }}</span>
        <span v-if="r.id === 'berichte' && qs.berichte.length" class="text-xs tnum opacity-70">{{ qs.berichte.length }}</span>
        <span v-if="r.id === 'plaene' && qs.plaene.length" class="text-xs tnum opacity-70">{{ qs.plaene.length }}</span>
      </RouterLink>
    </div>

    <!-- ===== Prüfmittel ===== -->
    <template v-if="reiter === 'pruefmittel'">
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <label class="relative min-w-[220px] flex-1 sm:max-w-sm">
          <Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
          <input v-model="suche" class="field !pl-9 !pr-8" placeholder="Art, Maß, Lieferant, Inventar-Nr. …" />
          <button v-if="suche" class="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-mute hover:text-ink" title="Suche leeren" @click="suche = ''"><X :size="14" /></button>
        </label>
        <select v-model="artFilter" class="field !w-56"><option value="">alle Arten</option><option v-for="a in qs.arten" :key="a.id" :value="a.id">{{ a.bezeichnung }} ({{ anzahlJe(a.id) }})</option></select>
        <label class="inline-flex items-center gap-2 text-xs text-mute"><input v-model="mitAusgemustert" type="checkbox" class="accent-[var(--accent)]" /> Ausgemusterte zeigen</label>
        <span v-if="faellig" class="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent"><AlertTriangle :size="13" /> {{ faellig }} Prüfung überfällig</span>
        <button class="btn ml-auto" @click="importOffen = true"><FileSpreadsheet :size="15" /> Excel importieren</button>
        <button class="btn btn-primary" @click="neu()"><Plus :size="15" /> Prüfmittel</button>
      </div>

      <div v-if="!qs.geladen" class="card p-6 text-sm text-mute">Wird geladen …</div>
      <div v-else-if="!gefiltert.length" class="card grid place-items-center px-6 py-14 text-center">
        <Ruler :size="34" :stroke-width="1.4" class="text-mute" />
        <p class="mt-3 text-sm font-medium">{{ qs.pruefmittel.length ? 'Nichts gefunden' : 'Noch keine Prüfmittel' }}</p>
        <p class="mt-1 text-xs text-mute">Einzeln anlegen oder die vorhandene Liste aus Excel übernehmen.</p>
      </div>
      <div class="space-y-3">
        <section v-for="g in gefiltert" :key="g.art" class="card overflow-hidden">
          <header class="flex items-center gap-2 border-b border-line px-4 py-2.5">
            <button class="flex flex-1 items-center gap-2 text-left" @click="umklappen(g.art)">
              <component :is="zu.has(g.art) ? ChevronRight : ChevronDown" :size="16" class="text-mute" />
              <span class="text-sm font-semibold">{{ g.art }}</span>
              <span class="rounded-full bg-surface2 px-2 py-0.5 text-xs text-mute tnum">{{ g.masse.reduce((s, m) => s + m.exemplare.length, 0) }} Stk · {{ g.masse.length }} Maße</span>
            </button>
            <button class="btn !py-1 !text-xs" @click="neu(g.art)"><Plus :size="13" /> {{ g.art }}</button>
          </header>
          <div v-if="!zu.has(g.art)" class="divide-y divide-line">
            <div v-for="m in g.masse" :key="m.mass" class="grid gap-x-4 px-4 py-2 sm:grid-cols-[180px_1fr]">
              <div class="flex items-start gap-2 py-1">
                <span class="text-sm font-semibold tnum [overflow-wrap:anywhere]">{{ m.mass || '(ohne Maß)' }}</span>
                <span class="mt-0.5 rounded-full bg-surface2 px-1.5 text-[11px] text-mute tnum" :title="`${m.exemplare.length} Exemplar(e)`">{{ m.exemplare.length }}×</span>
              </div>
              <ul class="divide-y divide-line/60">
                <li v-for="p in m.exemplare" :key="p.id" class="group flex flex-wrap items-center gap-x-4 gap-y-0.5 py-1.5 text-sm" :class="p.status === 'Ausgemustert' ? 'opacity-55' : ''">
                  <span class="w-20 shrink-0 text-xs text-mute tnum">{{ p.id }}</span>
                  <span class="min-w-[9rem] flex-1 [overflow-wrap:anywhere]">{{ p.lieferant ? qs.lieferantName(p.lieferant) : 'Lieferant –' }}<span v-if="p.inventarnr" class="ml-2 text-xs text-mute">Nr. {{ p.inventarnr }}</span></span>
                  <span class="text-xs text-mute tnum" title="Datum">{{ datumText(p.datum) }}</span>
                  <span v-if="p.naechstePruefung" class="text-xs tnum" :class="pruefKlasse(p)" title="Nächste Prüfung / Kalibrierung">Prüfung {{ datumText(p.naechstePruefung) }} · {{ kwText(p.naechstePruefung) }}</span>
                  <span class="rounded-full px-2 py-0.5 text-[11px] font-medium" :class="STATUS_KLASSE[p.status]">{{ p.status }}</span>
                  <span v-if="p.info" class="basis-full text-xs text-mute [overflow-wrap:anywhere]">{{ p.info }}</span>
                  <span class="ml-auto flex gap-0.5 opacity-60 transition group-hover:opacity-100">
                    <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" title="Bearbeiten" @click="bearbeiten(p)"><Pencil :size="13" /></button>
                    <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" title="Gleiches Prüfmittel noch einmal anlegen (z. B. anderer Lieferant)" @click="gleiches(p)"><Copy :size="13" /></button>
                    <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-accent-soft hover:text-accent" title="Löschen" @click="loeschen(p)"><Trash2 :size="13" /></button>
                  </span>
                </li>
              </ul>
            </div>
            <div v-if="!g.masse.length" class="px-4 py-3 text-xs text-mute">Noch keine Prüfmittel dieser Art.</div>
          </div>
        </section>
      </div>
    </template>

    <!-- ===== Prüfberichte ===== -->
    <template v-else-if="reiter === 'berichte'">
      <div class="card mb-4 border-dashed p-4 text-sm">
        <p class="font-medium">Prüfberichte: Balloons in der Zeichnung setzen und Messwerte je Teil erfassen</p>
        <p class="mt-1 text-xs text-mute">Hier stehen die Fertigungsbauteile, die einen Prüfbericht brauchen. Ob, legst du je Kunde fest (Stammdaten → Kunde → Qualität); bei „bei Bedarf“ schaltest du es in der Fertigung je Bauteil ein. So geht’s: 1. „Prüfplan anlegen“ öffnet die Zeichnung, dort Balloons setzen und Merkmale prüfen, dann freigeben. 2. „Messen“ legt den Prüflauf an. Der Prüfplan (Balloons und Merkmale) hängt am Bauteil und seiner Revision, der Prüflauf (Messwerte je Seriennummer) am Fertigungsbauteil.</p>
      </div>
      <div v-if="!qs.berichte.length" class="card grid place-items-center px-6 py-14 text-center text-sm text-mute"><ClipboardCheck :size="34" :stroke-width="1.4" class="mb-3" />Zurzeit braucht kein Fertigungsbauteil einen Prüfbericht.</div>
      <div class="space-y-2">
        <div v-for="x in qs.berichte" :key="x.id" class="card flex flex-wrap items-center gap-4 p-3">
          <PartImage iso :teil="{ name: x.name, teilenummer: x.teilenummer, material: x.material, vorschaubild: x.vorschaubild }" :groesse="48" />
          <RouterLink :to="`/fertigung/${x.id}`" class="min-w-[14rem] flex-1 hover:underline">
            <div class="text-sm font-medium [overflow-wrap:anywhere]">{{ x.name || 'Ohne Bezeichnung' }}</div>
            <div class="text-xs text-mute [overflow-wrap:anywhere]">{{ x.teilenummer }} · {{ x.id }} · {{ x.auftragId }} · {{ x.kundeName }}</div>
            <div v-if="x.kundenSerialnr" class="text-[11px] font-medium text-accent">Kunden-Serialnr. {{ x.kundenSerialnr }}</div>
          </RouterLink>
          <div class="min-w-[14rem] flex-1 text-xs">
            <div><span class="text-mute">Bestellnr.</span> {{ x.bestellnr || '—' }} · <span class="text-mute">Einkäufer</span> {{ x.einkaeufer || '—' }}</div>
            <div class="[overflow-wrap:anywhere]"><span class="text-mute">Werkstoff</span> {{ x.werkstoff || x.material || '—' }}<template v-if="x.rohteil"> · {{ x.rohteil }}</template></div>
            <div class="[overflow-wrap:anywhere]"><span class="text-mute">Charge</span>
              <template v-for="(c, i) in x.chargen" :key="c.id"><template v-if="i">; </template><RouterLink :to="{ path: '/lager', query: { gruppe: 'roh', suche: c.interneNr } }" class="text-accent hover:underline">{{ c.text }}</RouterLink><a v-if="c.zeugnisDatei" :href="c.zeugnisDatei" target="_blank" rel="noopener" class="ml-1 text-accent hover:underline">Zeugnis</a></template>
              <span v-if="!x.chargen.length" class="text-warn">noch keine gewählt</span>
            </div>
          </div>
          <div class="text-xs">
            <div class="tnum">{{ x.menge }} Stk<template v-if="x.termin"> · fertig bis {{ datumText(x.termin) }} · {{ kwText(x.termin) }}</template></div>
            <div class="text-mute">{{ UMFANG[x.pruefumfang] || 'Umfang nicht festgelegt' }}<template v-if="x.hinweis"> · {{ x.hinweis }}</template></div>
          </div>
          <StatusBadge :status="x.status" />
          <RouterLink v-if="x.lauf" :to="`/prueflauf/${x.lauf.id}`" class="rounded-full px-2.5 py-1 text-xs font-medium" :class="x.lauf.status === 'Offen' ? 'bg-warn/15 text-warn' : x.lauf.ergebnis === 'n.i.O.' ? 'bg-accent-soft text-accent' : 'bg-ok/15 text-ok'">{{ x.lauf.id }} · {{ x.lauf.status === 'Offen' ? 'in Arbeit' : x.lauf.ergebnis }}</RouterLink>
          <!-- Weg zum Prüfbericht: Prüfplan (Balloons) anlegen → freigeben → Prüflauf (Messwerte) -->
          <div v-if="!x.bauteilId" class="flex items-center gap-2">
            <input v-if="!x.teilenummer" v-model="nrEingabe[x.id]" class="field !w-40 !py-1 text-xs" placeholder="Teilenummer" @keydown.enter="bauteilZuordnen(x)" />
            <button class="btn btn-primary !py-1 text-xs" :disabled="ordnet === x.id || (!x.teilenummer && !(nrEingabe[x.id] || '').trim())"
              :title="`Noch kein Bauteil: sucht das Bauteil des Kunden zur Teilenummer${x.teilenummer ? ' ' + x.teilenummer : ''} oder legt es an, trägt es ein und öffnet den Prüfplan`" @click="bauteilZuordnen(x)">
              <ScanLine :size="14" /> Bauteil zuordnen · Prüfplan anlegen
            </button>
          </div>
          <template v-else>
            <RouterLink :to="planLink(x)" class="btn !py-1 text-xs" :class="!x.plan ? 'btn-primary' : ''" :title="x.plan ? `${x.plan.id} · ${x.plan.merkmale} Merkmale` : 'Zeichnung öffnen, Balloons setzen, Merkmale erfassen'">
              <ScanLine :size="14" />
              <template v-if="!x.plan">Prüfplan anlegen · Balloons setzen</template>
              <template v-else-if="x.plan.status !== 'Freigegeben'">Prüfplan bearbeiten (Entwurf, {{ x.plan.merkmale }} Merkmale)</template>
              <template v-else>Prüfplan · {{ x.plan.merkmale }} Merkmale <Check :size="13" class="text-ok" /></template>
            </RouterLink>
            <button v-if="!x.lauf" class="btn !py-1 text-xs" :class="x.plan?.status === 'Freigegeben' ? 'btn-primary' : ''" :disabled="x.plan?.status !== 'Freigegeben' || startet === x.id"
              :title="x.plan?.status === 'Freigegeben' ? 'Prüflauf anlegen und Messwerte erfassen' : 'Erst den Prüfplan anlegen und freigeben'" @click="laufStarten(x)">
              <Play :size="14" /> Messen
            </button>
          </template>
          <button v-if="x.pruefberichtNoetig && !x.kundeJedes" class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" title="Doch kein Prüfbericht nötig" @click="berichtWeg(x)"><X :size="14" /></button>
        </div>
      </div>
    </template>

    <!-- ===== Prüfpläne ===== -->
    <template v-else-if="reiter === 'plaene'">
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <div class="relative"><Search :size="15" class="absolute left-3 top-1/2 -translate-y-1/2 text-mute" /><input v-model="planSuche" class="field !w-72 !pl-9" placeholder="Teilenummer, Bauteil, Kunde …" /></div>
        <p class="text-xs text-mute">Ein Prüfplan hängt am Bauteil und seiner Revision; anlegen über Bauteil → „Prüfplan öffnen“ oder in der Fertigung.</p>
      </div>
      <div v-if="!plaeneGefiltert.length" class="card grid place-items-center px-6 py-14 text-center text-sm text-mute"><ScanLine :size="34" :stroke-width="1.4" class="mb-3" />{{ qs.plaene.length ? 'Keine Treffer' : 'Noch kein Prüfplan angelegt.' }}</div>
      <div class="space-y-2">
        <RouterLink v-for="p in plaeneGefiltert" :key="p.id" :to="{ path: `/pruefplan/${p.bauteilId}`, query: p.revision ? { rev: p.revision } : {} }" class="card flex flex-wrap items-center gap-4 p-3 hover:bg-surface2/50">
          <div class="min-w-[14rem] flex-1">
            <div class="text-sm font-medium [overflow-wrap:anywhere]">{{ p.name || 'Ohne Bezeichnung' }}</div>
            <div class="text-xs text-mute [overflow-wrap:anywhere]">{{ p.teilenummer }}<template v-if="p.revision"> · Rev. {{ p.revision }}</template> · {{ p.kundeName }} · {{ p.id }}</div>
          </div>
          <div class="text-xs text-mute tnum">{{ p.merkmale }} Merkmale · {{ p.laeufe }} Prüfläufe</div>
          <div class="text-xs text-mute">geändert {{ datumText(p.geaendert.slice(0, 10)) }}</div>
          <span class="rounded-full px-2.5 py-1 text-xs font-medium" :class="p.status === 'Freigegeben' ? 'bg-ok/15 text-ok' : 'bg-warn/15 text-warn'">{{ p.status }}<template v-if="p.status === 'Freigegeben' && p.freigegebenVon"> · {{ p.freigegebenVon }}</template></span>
        </RouterLink>
      </div>
    </template>

    <!-- ===== Gliederung ===== -->
    <template v-else>
      <div class="card p-4">
        <p class="mb-3 text-xs text-mute">Die Arten gliedern die Prüfmittel (Art → Maß → Exemplare). Der Maßtyp legt fest, wie das Maß eingegeben wird (Nennmaß + Toleranz aus der Auswahl, Gewinde, Messbereich oder frei); eine Art mit Prüfmitteln lässt sich nicht löschen, nur abschalten.</p>
        <ul class="divide-y divide-line">
          <li v-for="(a, i) in qs.arten" :key="a.id" class="flex flex-wrap items-center gap-2 py-2">
            <div v-if="artBearb?.id === a.id" class="w-full space-y-2 rounded-xl bg-surface2/60 p-3">
              <div class="flex flex-wrap items-center gap-2">
                <input v-model="artBearb.bezeichnung" class="field !w-56" @keydown.enter="artFertig" />
                <select v-model="artBearb.masstyp" class="field !w-44" title="Wie das Maß eingegeben wird"><option v-for="t in qs.masstypen" :key="t" :value="t">Maß: {{ t }}</option></select>
                <input v-if="artBearb.masstyp === 'Frei'" v-model="artBearb.massHinweis" class="field !w-48" placeholder="Beispiel Maß" @keydown.enter="artFertig" />
                <label class="inline-flex items-center gap-1.5 text-xs"><input v-model="artBearb.aktiv" type="checkbox" class="accent-[var(--accent)]" /> aktiv</label>
                <button class="btn btn-primary !py-1" @click="artFertig"><Check :size="14" /></button><button class="btn !py-1" @click="artBearb = null"><X :size="14" /></button>
              </div>
              <label v-if="['Bohrung', 'Welle', 'Gewinde innen', 'Gewinde außen'].includes(artBearb.masstyp)" class="block">
                <span class="mb-0.5 block text-[11px] text-mute">Toleranzen zur Auswahl – eine je Zeile (leer = Standard für {{ artBearb.masstyp }})</span>
                <textarea v-model="artBearb.toleranzenEigen" rows="4" class="field !w-64 resize-y font-mono text-xs" /></label>
            </div>
            <template v-else>
              <span class="min-w-[12rem] flex-1 text-sm font-medium" :class="a.aktiv ? '' : 'text-mute line-through'">{{ a.bezeichnung }}</span>
              <span class="w-56 text-xs text-mute">{{ a.masstyp === 'Frei' ? (a.massHinweis ? `frei, z. B. ${a.massHinweis}` : 'frei') : a.masstyp }}<span v-if="a.toleranzen.length" class="block [overflow-wrap:anywhere]" :title="a.toleranzenEigen ? 'eigene Auswahl' : 'Standardauswahl'">{{ a.toleranzen.join(' · ') }}</span></span>
              <span class="w-16 text-xs text-mute tnum">{{ anzahlJe(a.id) }} Stk</span>
              <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 disabled:opacity-30" :disabled="i === 0" title="Nach oben" @click="artVerschieben(a, -1)">↑</button>
              <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 disabled:opacity-30" :disabled="i === qs.arten.length - 1" title="Nach unten" @click="artVerschieben(a, 1)">↓</button>
              <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-surface2 hover:text-ink" title="Bearbeiten" @click="artBearb = { ...a, toleranzenEigen: a.toleranzen.join(NL) }"><Pencil :size="13" /></button>
              <button class="grid h-7 w-7 place-items-center rounded-md text-mute hover:bg-accent-soft hover:text-accent disabled:opacity-30" :disabled="anzahlJe(a.id) > 0" :title="anzahlJe(a.id) ? 'Hat noch Prüfmittel' : 'Löschen'" @click="qs.artLoeschen(a.id)"><Trash2 :size="13" /></button>
            </template>
          </li>
        </ul>
        <div class="mt-3 flex flex-wrap gap-2 border-t border-line pt-3">
          <input v-model="artNeu.bezeichnung" class="field !w-56" placeholder="Neue Art, z. B. Kegellehrdorn" @keydown.enter="artAnlegen" />
          <select v-model="artNeu.masstyp" class="field !w-44" title="Wie das Maß eingegeben wird"><option v-for="t in qs.masstypen" :key="t" :value="t">Maß: {{ t }}</option></select>
          <input v-if="artNeu.masstyp === 'Frei'" v-model="artNeu.massHinweis" class="field !w-48" placeholder="Beispiel Maß" @keydown.enter="artAnlegen" />
          <button class="btn btn-primary" :disabled="!artNeu.bezeichnung.trim()" @click="artAnlegen"><Plus :size="15" /> Art anlegen</button>
        </div>
      </div>
    </template>

    <PruefmittelDialog v-if="dialog" :vorlage="dialog.vorlage" @zu="dialog = null" />
    <PruefmittelImport v-if="importOffen" @zu="importOffen = false" />
  </div>
</template>
