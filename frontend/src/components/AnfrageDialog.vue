<script setup>
// Lieferantenanfrage für Fremdvergaben (Behandlungen) aus der Workbench: EINE Anfrage mit einer Nummer an mehrere
// mögliche Lieferanten (passende werden vorgeschlagen, der zuletzt beauftragte auch – angehakt wird nichts von selbst).
// Die Angebote stehen danach im Arbeitsgang untereinander zum Vergleichen. Je Position ein gewünschter Liefertermin:
// 3 Arbeitstage vor dem Liefertermin des Bauteils (änderbar).
import { ref, reactive, computed, onMounted } from 'vue';
import { X, Send, Plus, Mail } from '@lucide/vue';
import PartImage from './PartImage.vue';
import NumField from './NumField.vue';
import VorlagenChips from './VorlagenChips.vue';
import LieferantenWahl from './LieferantenWahl.vue';
import { bedarfAusArbeitsgang } from '../lib/behandlung.js';
import AnfrageMailDialog from './AnfrageMailDialog.vue';
import { repo } from '../data/repo.js';
import { fremdPositionen, mailText, terminVorher } from '../lib/anfrage.js';
import DatumFeld from './DatumFeld.vue';
import { agText } from '../lib/fertigung.js';
import { artikelText, anforderungenVon, anforderungenText } from '../lib/werkstoffbaum.js';
import { useAnfragen } from '../stores/anfragen.js';

const props = defineProps({
  teile: { type: Array, required: true },
  // optional: Position (Arbeitsgang-Id), die vorab angehakt ist
  vorgewaehlt: { type: String, default: '' },
  // Bezug zum (gespeicherten) Angebot: { angebotId }
  bezug: { type: Object, default: () => ({}) },
});
const emit = defineEmits(['schliessen']);
const anfragen = useAnfragen();

const lieferanten = ref([]);
const gewaehlt = reactive({});
const notiz = ref('');

// Alle Fremdvergaben des Angebots als wählbare Positionen
// Schon angefragte Fremdvergaben sind nicht vorgewählt, damit nichts doppelt rausgeht.
const positionen = reactive(fremdPositionen(props.teile).map((p) => {
  const schon = anfragen.fuerArbeitsgang(p.ag.id);
  return {
    key: p.key, teil: p.teil, ag: p.ag, mengen: [...p.mengen], schon,
    an: props.vorgewaehlt ? p.ag.id === props.vorgewaehlt : !schon.length,
    liefertermin: terminVorher(p.teil.liefertermin, 3),
  };
}));

onMounted(async () => { lieferanten.value = await repo.lieferanten.liste(); });
// Weitere Vorschläge (nur Hinweis, nichts angehakt): der zuletzt beauftragte Lieferant (am Arbeitsgang, z. B. aus dem
// Arbeitsplan des Bauteils) und Lieferanten, die diese Behandlung schon einmal angefragt bekommen haben
const extra = computed(() => {
  const aus = {};
  const dazu = (name, grund) => { if (name) (aus[name] ??= []).includes(grund) || aus[name].push(grund); };
  for (const p of positionen.filter((x) => x.an)) {
    dazu(p.ag.lieferant, 'zuletzt beauftragt');
    const art = (p.ag.name || '').toLowerCase();
    if (!art) continue;
    for (const a of anfragen.liste ?? []) {
      if (a.positionen?.some((q) => (q.agName || '').toLowerCase().startsWith(art))) dazu(a.lieferantName, a.antwort ? `hat ${p.ag.name} schon angeboten` : `${p.ag.name} schon angefragt`);
    }
  }
  return aus;
});

const aktiv = computed(() => positionen.filter((p) => p.an));
// Anforderungen ans Rohmaterial (Werkszeugnis, Prüfungen) für die Vorschau
const anforderungen = (t) => (t?.roh ? anforderungenText(anforderungenVon(t.roh)) : '');
const kontext = computed(() => ({ art: 'Fremdvergabe', texte: aktiv.value.flatMap((p) => [p.ag.name, p.teil.material]) }));
const mailVorgang = ref('');
const auswahl = computed(() => lieferanten.value.filter((l) => gewaehlt[l.id]));
// Was angefragt wird (Arbeitsgang mit Verfahren und Farbe): passende Lieferanten laut ihren Leistungen vorschlagen
const bedarfe = computed(() => aktiv.value.map((p) => bedarfAusArbeitsgang(p.ag)));
const vorschau = computed(() => mailText({
  id: `LA-${new Date().getFullYear()}-NNNN`,
  notiz: notiz.value,
  positionen: aktiv.value.map((p) => ({ key: p.key, agName: agText(p.ag), mengen: p.mengen, teil: { ...p.teil, material: artikelText(p.teil.material, p.teil.roh) || p.teil.material }, anforderungen: anforderungen(p.teil) })),
}));

function mengeHinzu(p) { p.mengen.push((Math.max(0, ...p.mengen) || 5) * 2); }
function mengeWeg(p, i) { if (p.mengen.length > 1) p.mengen.splice(i, 1); }
const bereit = computed(() => auswahl.value.length && aktiv.value.length);

const speichert = ref(false);
async function senden() {
  if (speichert.value) return;
  speichert.value = true;
  const neu = await anfragen.anlegen({
    lieferanten: auswahl.value,
    notiz: notiz.value,
    angebotId: props.bezug.angebotId,
    positionen: aktiv.value.map((p) => ({
      teil: p.teil,
      agId: p.ag.id,
      agName: agText(p.ag),
      liefertermin: p.liefertermin || '',
      mengen: [...new Set(p.mengen.map((m) => Math.floor(Number(m)) || 0).filter((m) => m > 0))].sort((a, b) => a - b),
    })),
  });
  speichert.value = false;
  if (neu) mailVorgang.value = neu[0].vorgang;
}
</script>

<template>
  <Teleport to="body">
    <AnfrageMailDialog v-if="mailVorgang" :vorgang="mailVorgang" @schliessen="emit('schliessen')" @gesendet="emit('schliessen')" />
    <div v-else class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')">
      <Transition name="pop" appear>
        <div class="card flex max-h-[92vh] w-[min(1360px,96vw)] flex-col overflow-hidden shadow-2xl">
          <header class="flex items-center justify-between border-b border-line px-6 py-4">
            <div><h2 class="text-base font-semibold">Lieferantenanfrage</h2><p class="text-xs text-mute">Eine Anfrage mit einer Nummer an alle gewählten Lieferanten; ihre Angebote stehen danach im Arbeitsgang zum Vergleichen</p></div>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
          </header>

          <div class="grid min-h-0 flex-1 gap-6 overflow-auto px-6 py-5 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
            <div class="space-y-5">
              <div>
                <div class="label mb-2">Was soll angefragt werden?</div>
                <div class="space-y-2">
                  <div v-for="p in positionen" :key="p.key" class="rounded-xl border p-3 transition" :class="p.an ? 'border-accent/60 bg-accent-soft/40' : 'border-line'">
                    <div class="flex items-center gap-3">
                      <input v-model="p.an" type="checkbox" class="h-4 w-4 accent-[var(--accent)]" />
                      <PartImage :teil="p.teil" :groesse="40" />
                      <div class="min-w-0 flex-1">
                        <div class="break-words text-sm font-medium">{{ agText(p.ag) || 'Fremdvergabe' }}</div>
                        <div class="break-words text-xs text-mute">{{ p.teil.name }} · {{ p.teil.teilenummer || 'ohne Teilenummer' }}</div>
                        <div v-if="p.schon.length" class="mt-1 flex flex-wrap items-center gap-1 text-[11px]"><span class="text-warn">schon angefragt:</span><span v-for="s in p.schon" :key="s.id" class="rounded-full bg-warn/10 px-2 py-px text-warn">{{ s.id }} · {{ s.lieferantName }} · {{ s.status }}</span></div>
                      </div>
                    </div>
                    <div v-if="p.an" class="mt-3 flex flex-wrap items-end gap-2 pl-7">
                      <div v-for="(m, i) in p.mengen" :key="i" class="relative"><NumField v-model="p.mengen[i]" unit="Stk" :decimals="0" :min="1" class="w-28" />
                        <button v-if="p.mengen.length > 1" class="absolute -right-1.5 -top-1.5 grid h-4 w-4 place-items-center rounded-full bg-line text-mute hover:bg-accent hover:text-white" @click="mengeWeg(p, i)"><X :size="10" /></button>
                      </div>
                      <button class="btn !px-2.5" title="Menge hinzufügen" @click="mengeHinzu(p)"><Plus :size="15" /></button>
                      <label class="ml-auto block w-44"><span class="label mb-1 block">Liefertermin an uns</span><DatumFeld v-model="p.liefertermin" klein /></label>
                    </div>
                    <div v-if="p.an && p.teil.liefertermin" class="mt-1 pl-7 text-[11px] text-mute">Liefertermin des Bauteils {{ new Date(`${p.teil.liefertermin}T12:00:00`).toLocaleDateString('de-DE') }}, angefragt 3 Arbeitstage vorher</div>
                    <div v-else-if="p.an" class="mt-1 pl-7 text-[11px] text-mute">Das Bauteil hat noch keinen Liefertermin; mit Termin wird hier automatisch 3 Arbeitstage vorher vorgeschlagen.</div>
                  </div>
                  <p v-if="!positionen.length" class="rounded-xl border border-dashed border-line px-4 py-6 text-center text-sm text-mute">Kein Bauteil hat eine Fremdvergabe. Lege am Bauteil einen Arbeitsgang „Fremdvergabe“ an.</p>
                </div>
              </div>

              <div>
                <div class="label mb-2">An welche Lieferanten?</div>
                <VorlagenChips v-model:notiz="notiz" class="mb-2" :kontext="kontext" :lieferanten="lieferanten" :gewaehlt="gewaehlt" />
                <LieferantenWahl :lieferanten="lieferanten" :gewaehlt="gewaehlt" :bedarfe="bedarfe" :extra="extra" />
                <p class="mt-1.5 text-xs text-mute">Alle gewählten Lieferanten bekommen dieselbe Anfrage mit einer Nummer (eine Mail, Lieferanten in BCC).</p>
              </div>

              <label class="block"><span class="label mb-1 block">Hinweis an die Lieferanten</span><textarea v-model="notiz" rows="2" class="field resize-y" placeholder="z. B. Farbe, Maskierung, Termin …" /></label>
            </div>

            <div>
              <div class="label mb-2 flex items-center gap-1.5"><Mail :size="13" /> Vorschau des Anschreibens</div>
              <div class="rounded-xl border border-line bg-surface2 p-4 text-[13px] leading-relaxed">
                <div class="mb-2 font-medium">{{ aktiv.length ? vorschau.betreff : '–' }}</div>
                <pre v-if="aktiv.length" class="whitespace-pre-wrap font-sans text-mute">{{ vorschau.text }}</pre>
                <p v-else class="text-mute">Bitte mindestens eine Position wählen.</p>
              </div>
              <p class="mt-2 text-xs text-mute">Die Anfragenummer steht im Betreff und im Text. Der Lieferant nennt sie in seinem Angebot, so lässt es sich später zuordnen.</p>
            </div>
          </div>

          <footer class="flex items-center justify-between gap-4 border-t border-line bg-surface2 px-6 py-4">
            <span class="text-sm text-mute">{{ aktiv.length }} Position{{ aktiv.length === 1 ? '' : 'en' }} · {{ auswahl.length }} Lieferant{{ auswahl.length === 1 ? '' : 'en' }}</span>
            <div class="flex gap-2">
              <button class="btn" @click="emit('schliessen')">Abbrechen</button>
              <button class="btn btn-primary" :disabled="!bereit || speichert" :class="!bereit || speichert ? 'pointer-events-none opacity-40' : ''" @click="senden"><Send :size="16" /> Anlegen und Mail schreiben</button>
            </div>
          </footer>
        </div>
      </Transition>
    </div>
  </Teleport>
</template>
