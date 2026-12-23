<script setup>
// Lieferschein an einen Lieferanten: Warenausgang zur Fremdvergabe (Eloxieren, Härten …). Vorgeschlagen werden die offenen
// Fremd-Arbeitsgänge der Fertigung (api/lieferschein_extern.py), mehrere Bauteile auf einem Lieferschein; dazu freie
// Positionen (Beistellung, Rücksendung …). Aufruf aus der Lieferscheinliste, dem Auftrag oder der Fertigung.
import { ref, reactive, computed, watch, onMounted } from 'vue';
import { Plus, Trash2, AlertTriangle, CheckCircle2 } from '@lucide/vue';
import StammDialog from './StammDialog.vue';
import PartImage from './PartImage.vue';
import NumField from './NumField.vue';
import DatumFeld from './DatumFeld.vue';
import { useLieferung } from '../stores/lieferung.js';
import { vorauswahl } from '../lib/lieferextern.js';

const props = defineProps({
  auftragId: { type: String, default: '' }, // nur Bauteile dieses Auftrags vorschlagen
  fertigungId: { type: String, default: '' }, // zusammen mit agId: dieser Arbeitsgang ist gewählt
  agId: { type: String, default: '' },
  sendungId: { type: String, default: '' }, // schon angelegte Sendung ohne Lieferschein
  lieferant: { type: String, default: '' },
  menge: { type: Number, default: 0 }, // in der Fertigung eingetragene Menge der Sendung
});
const emit = defineEmits(['schliessen', 'angelegt']);
const l = useLieferung();

const lieferant = ref(props.lieferant);
const lieferanten = ref([]);
const zeilen = reactive([]); // Vorschläge mit { aktiv, menge }
const frei = reactive([]); // { bezeichnung, menge }
const kopf = reactive({ lieferdatum: '', bemerkung: '', adresse: '', merken: false });
const geladen = ref(false);
const speichert = ref(false);
const alle = ref(false); // auch Arbeitsgänge zeigen, die für andere Lieferanten geplant sind

const eintrag = computed(() => lieferanten.value.find((x) => x.id === lieferant.value) ?? null);
watch(eintrag, (x) => { kopf.adresse = x?.adresse ?? ''; kopf.merken = !!x && !x.adresse; });
onMounted(async () => {
  const v = await l.externVorschlaege(props.auftragId);
  if (v) {
    lieferanten.value = v.lieferanten;
    const { liste, lieferant: wer } = vorauswahl(v.zeilen, props);
    lieferant.value = wer;
    if (props.menge > 0) { const z = liste.find((x) => x.fest && !x.sendungId); if (z) z.menge = props.menge; }
    zeilen.push(...liste);
  }
  geladen.value = true;
});
const passt = (z) => !z.lieferant || z.lieferant === lieferant.value;
const sichtbar = computed(() => zeilen.filter((z) => passt(z) || alle.value || z.aktiv));
const weitere = computed(() => zeilen.length - sichtbar.value.length);
function lieferantWaehlen() {
  // die Auswahl folgt dem Lieferanten: abwählen, was für einen anderen geplant ist (außer dem ausdrücklich gewählten Arbeitsgang)
  for (const z of zeilen) z.aktiv = z.fest || (z.lieferant === lieferant.value && z.bereit > 0);
}
const aktive = computed(() => zeilen.filter((z) => z.aktiv));
const freie = computed(() => frei.filter((x) => x.bezeichnung.trim()));
const adresseAnders = computed(() => kopf.adresse.trim() !== (eintrag.value?.adresse ?? '').trim());
const gueltig = computed(() => !!lieferant.value && aktive.value.length + freie.value.length > 0 && [...aktive.value, ...freie.value].every((z) => z.menge > 0));
const gesamt = computed(() => [...aktive.value, ...freie.value].reduce((n, z) => n + z.menge, 0));

async function anlegen() {
  if (speichert.value || !gueltig.value) return;
  speichert.value = true;
  const rec = await l.externAnlegen({
    lieferant: lieferant.value, lieferdatum: kopf.lieferdatum || null, bemerkung: kopf.bemerkung, adresse: kopf.adresse, adresse_merken: kopf.merken && adresseAnders.value ? 1 : 0,
    positionen: [
      ...aktive.value.map((z) => ({ fertigungId: z.fertigungId, agId: z.agId, sendungId: z.sendungId, menge: z.menge })),
      ...freie.value.map((x) => ({ bezeichnung: x.bezeichnung.trim(), menge: x.menge })),
    ],
  });
  speichert.value = false;
  if (rec) emit('angelegt', rec);
}
const de = (iso) => (iso ? new Date(iso).toLocaleDateString('de-DE') : '');
</script>

<template>
  <StammDialog titel="Lieferschein an Lieferanten" :untertitel="auftragId ? `Fremdvergabe aus ${auftragId}` : 'Warenausgang zur Fremdvergabe'" breite="900px" neu speichern-text="Lieferschein anlegen" :speichert="speichert" :gueltig="gueltig" @schliessen="emit('schliessen')" @speichern="anlegen">
    <p v-if="!geladen" class="py-8 text-center text-sm text-mute">Lädt …</p>
    <template v-else>
      <div class="grid gap-3 sm:grid-cols-2">
        <div class="space-y-3">
          <label class="block"><span class="label mb-1 block">Lieferant <span class="text-accent">*</span></span>
            <select v-model="lieferant" class="field" @change="lieferantWaehlen"><option value="" disabled>– wählen –</option><option v-for="x in lieferanten" :key="x.id" :value="x.id">{{ x.id }}{{ x.leistung ? ` · ${x.leistung}` : '' }}</option></select></label>
          <label class="block"><span class="label mb-1 block">Lieferdatum</span><DatumFeld v-model="kopf.lieferdatum" /></label>
        </div>
        <div>
          <label class="block"><span class="label mb-1 block">Anschrift</span><textarea v-model="kopf.adresse" class="field" rows="4" placeholder="Straße, PLZ und Ort" :disabled="!lieferant" /></label>
          <label v-if="lieferant && adresseAnders && kopf.adresse.trim()" class="mt-1.5 flex items-center gap-2 text-xs"><input v-model="kopf.merken" type="checkbox" class="h-4 w-4 accent-[var(--accent)]" /> beim Lieferanten merken</label>
          <p v-else-if="lieferant && !kopf.adresse.trim()" class="mt-1.5 flex items-center gap-1.5 text-xs text-warn"><AlertTriangle :size="13" /> Beim Lieferanten ist keine Anschrift hinterlegt.</p>
        </div>
      </div>
      <label class="block"><span class="label mb-1 block">Bemerkung</span><input v-model="kopf.bemerkung" class="field" /></label>

      <section>
        <h3 class="mb-2 text-sm font-semibold">Aus der Fertigung <span class="font-normal text-mute">· offene Fremd-Arbeitsgänge</span></h3>
        <p v-if="!zeilen.length" class="rounded-xl border border-dashed border-line px-4 py-6 text-center text-sm text-mute">{{ auftragId ? 'In diesem Auftrag gibt es keine offene Fremdvergabe. Vorgeschlagen wird erst, wenn die Fertigung gestartet ist.' : 'In der laufenden Fertigung gibt es keine offene Fremdvergabe.' }}</p>
        <div class="space-y-2">
          <div v-for="z in sichtbar" :key="`${z.fertigungId}|${z.agId}|${z.sendungId}`" class="rounded-xl border p-3 transition" :class="z.aktiv ? 'border-line bg-surface' : 'border-line/60 bg-surface2'">
            <div class="flex items-start gap-3">
              <input v-model="z.aktiv" type="checkbox" class="mt-1 h-4 w-4 accent-[var(--accent)]" title="Mitschicken" />
              <PartImage :teil="z.teil" :groesse="48" />
              <div class="min-w-0 flex-1">
                <div class="break-words font-medium">{{ z.teil.name || 'Ohne Bezeichnung' }} <span class="text-xs font-normal text-mute">{{ z.teil.teilenummer }}</span></div>
                <div class="break-words text-sm text-accent">{{ z.arbeitsgang }}</div>
                <div class="break-words text-xs text-mute">{{ [z.fertigungId, z.auftragId, z.kundeName, z.fertigBis ? `fertig bis ${de(z.fertigBis)}` : ''].filter(Boolean).join(' · ') }}<template v-if="z.lieferant && z.lieferant !== lieferant"> · <span class="text-warn">geplant für {{ z.lieferant }}</span></template></div>
                <div class="mt-2 flex flex-wrap items-end gap-3">
                  <NumField v-if="z.aktiv" v-model="z.menge" label="Menge" unit="Stk" :decimals="0" :min="1" class="w-36" />
                  <span class="pb-2 text-xs" :class="z.bereit >= z.offen ? 'text-ok' : 'text-warn'"><CheckCircle2 v-if="z.bereit >= z.offen" :size="13" class="mr-1 inline" /><AlertTriangle v-else :size="13" class="mr-1 inline" />{{ z.bereit >= z.offen ? `alle ${z.offen} Stk versandbereit` : `${z.bereit} von ${z.offen} Stk versandbereit${z.offenDavor ? `, davor noch offen: ${z.offenDavor}` : ''}` }}</span>
                </div>
                <p v-if="z.aktiv && z.menge > z.offen" class="mt-1 text-xs text-warn">Offen sind nur {{ z.offen }} Stk.</p>
              </div>
            </div>
          </div>
        </div>
        <button v-if="weitere || alle" type="button" class="mt-2 text-xs text-accent hover:underline" @click="alle = !alle">{{ alle ? 'Nur diesen Lieferanten zeigen' : `${weitere} weitere für andere Lieferanten zeigen` }}</button>
      </section>

      <section>
        <h3 class="mb-2 text-sm font-semibold">Andere Ware <span class="font-normal text-mute">· z. B. Beistellung, Muster, Rücksendung</span></h3>
        <div v-for="(x, i) in frei" :key="i" class="mb-2 flex items-end gap-2">
          <label class="block min-w-0 flex-1"><span class="label mb-1 block">Bezeichnung</span><input v-model="x.bezeichnung" class="field" maxlength="140" /></label>
          <NumField v-model="x.menge" label="Menge" unit="Stk" :decimals="0" :min="1" class="w-36" />
          <button type="button" class="mb-2 text-mute hover:text-accent" title="Entfernen" @click="frei.splice(i, 1)"><Trash2 :size="15" /></button>
        </div>
        <button type="button" class="btn !py-1 text-xs" @click="frei.push({ bezeichnung: '', menge: 1 })"><Plus :size="13" /> Freie Position</button>
      </section>
      <p v-if="gesamt" class="text-right text-sm text-mute">{{ aktive.length + freie.length }} Position{{ aktive.length + freie.length === 1 ? '' : 'en' }} · <span class="font-medium text-ink tnum">{{ gesamt }} Stk</span></p>
    </template>
  </StammDialog>
</template>
