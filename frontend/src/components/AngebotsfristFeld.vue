<script setup>
// Angebotsfrist: bis wann das Angebot beim Kunden sein muss. Beim Anlegen aus einer Anfrage-Mail erkennt der Server das
// Datum aus dem Mailtext; hier lässt es sich ändern oder erneut aus der Mail holen. Darunter steht, wie viel Zeit bleibt.
import { computed, ref } from 'vue';
import { Wand2 } from '@lucide/vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import { fristStand } from '../lib/frist.js';
import DatumFeld from './DatumFeld.vue';

const wert = defineModel({ type: String, default: '' });
const props = defineProps({ angebotId: { type: String, default: '' }, ausMail: { type: Boolean, default: false }, gesendet: { type: Boolean, default: false } });
const ui = useUi();
const sucht = ref(false);
const stand = computed(() => (props.gesendet ? null : fristStand(wert.value)));

async function ausMailHolen() {
  sucht.value = true;
  try {
    const r = await call('cnc_one.api.mail.angebotsfrist_erkennen', { angebot: props.angebotId });
    if (r.frist) { wert.value = r.frist; ui.toast('Angebotsfrist aus der Mail übernommen', 'ok'); }
    else ui.toast('In der Mail steht keine Angebotsfrist.', 'warn');
  } catch (e) { ui.toast(e.message, 'warn'); } finally { sucht.value = false; }
}
</script>

<template>
  <label class="block">
    <span class="label mb-1 flex items-center gap-1.5">Angebotsfrist
      <button v-if="ausMail && angebotId" type="button" class="ml-auto inline-flex items-center gap-1 text-[11px] font-normal normal-case tracking-normal text-mute hover:text-accent" :disabled="sucht" title="Datum aus dem Text der Anfrage-Mail erkennen" @click.prevent="ausMailHolen"><Wand2 :size="12" /> aus Mail</button>
    </span>
    <DatumFeld v-model="wert" class="tnum" :class="stand?.klasse === 'text-accent' ? '!border-accent' : ''" />
    <span v-if="stand" class="mt-1 block text-[11px] font-medium" :class="stand.klasse">{{ stand.text }}</span>
  </label>
</template>
