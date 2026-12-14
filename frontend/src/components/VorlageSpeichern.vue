<script setup>
// „Als Vorlage speichern“: die aktuellen Arbeitsgänge (Workbench, Arbeitsplan, Fertigung) als Arbeitsplan-Vorlage
// ablegen – für alle Kunden oder nur für diesen. Gleicher Name überschreibt die vorhandene Vorlage.
import { ref, computed, nextTick } from 'vue';
import { BookmarkPlus } from '@lucide/vue';
import { useStamm } from '../stores/stamm.js';
import { useUi } from '../stores/ui.js';

const props = defineProps({
  arbeitsgaenge: { type: Array, default: () => [] },
  kundeId: { type: String, default: '' },
  vorschlag: { type: String, default: '' },
  klein: { type: Boolean, default: false },
});
const stamm = useStamm();
const ui = useUi();

const offen = ref(false);
const name = ref('');
const nurKunde = ref(false);
const laeuft = ref(false);
const feld = ref(null);

const agText = computed(() => (props.arbeitsgaenge.length === 1 ? '1 Arbeitsgang' : `${props.arbeitsgaenge.length} Arbeitsgänge`));
const leer = computed(() => !props.arbeitsgaenge?.length);
const vorhanden = computed(() => {
  const n = name.value.trim().toLowerCase();
  const k = nurKunde.value ? props.kundeId || '' : '';
  return !!n && stamm.vorlagen.some((v) => v.name.trim().toLowerCase() === n && (v.kundeId || '') === k);
});

async function oeffnen() {
  if (leer.value) return;
  name.value = props.vorschlag || '';
  nurKunde.value = false;
  offen.value = true;
  await nextTick();
  feld.value?.focus();
  feld.value?.select();
}
async function speichern() {
  if (!name.value.trim() || laeuft.value) return;
  laeuft.value = true;
  try {
    const v = await stamm.vorlageAusPlan(name.value, nurKunde.value ? props.kundeId : '', props.arbeitsgaenge);
    if (v) {
      ui.toast(`Vorlage „${v.name}“ ${v.ueberschrieben ? 'aktualisiert' : 'gespeichert'} (${agText.value})`, 'ok');
      offen.value = false;
    }
  } finally { laeuft.value = false; }
}
</script>

<template>
  <span class="relative inline-flex">
    <button type="button" :class="[klein ? 'mini' : 'btn', leer ? 'pointer-events-none opacity-40' : '']" :disabled="leer"
      :title="leer ? 'Erst Arbeitsgänge anlegen' : 'Die aktuellen Arbeitsgänge als Vorlage für andere Bauteile speichern'" @click="oeffnen">
      <BookmarkPlus :size="klein ? 12 : 15" /> Als Vorlage speichern
    </button>
    <template v-if="offen">
      <div class="fixed inset-0 z-40" @click="offen = false" />
      <div class="card absolute right-0 top-full z-50 mt-1 w-72 space-y-2 p-3 text-left text-sm normal-case tracking-normal shadow-lg" @keydown.esc="offen = false">
        <div class="font-medium">Als Vorlage speichern</div>
        <input ref="feld" v-model="name" class="field" placeholder="Name der Vorlage" @keydown.enter="speichern" />
        <label v-if="kundeId" class="flex items-center gap-2 text-xs"><input v-model="nurKunde" type="checkbox" /> nur für diesen Kunden</label>
        <p class="text-xs text-mute">{{ agText }} mit Maschinen und Zeiten.<template v-if="vorhanden"> <span class="text-warn">Eine Vorlage mit diesem Namen gibt es schon, sie wird überschrieben.</span></template></p>
        <div class="flex justify-end gap-2">
          <button type="button" class="btn !py-1 text-xs" @click="offen = false">Abbrechen</button>
          <button type="button" class="btn btn-primary !py-1 text-xs" :disabled="!name.trim() || laeuft" @click="speichern">{{ vorhanden ? 'Überschreiben' : 'Speichern' }}</button>
        </div>
      </div>
    </template>
  </span>
</template>
