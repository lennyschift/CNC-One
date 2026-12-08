<script setup>
// Status einer gesendeten Mail aus dem Versandprotokoll: Kennzeichen, auf Klick die Einzelheiten
// (Antwort des Servers, abgelehnte Empfänger, Rückläufer, Kopie im Gesendet-Ordner).
import { computed, ref } from 'vue';
import { MailCheck, MailX, Clock, MailWarning, FolderX, ChevronDown } from '@lucide/vue';
import { datumMitKw } from '../lib/kw.js';

const props = defineProps({
  v: { type: Object, default: null },
  offen: { type: Boolean, default: false }, // Einzelheiten gleich zeigen
});
const auf = ref(props.offen);

const ARTEN = {
  Angenommen: { text: 'vom Server angenommen', farbe: 'text-ok', icon: MailCheck, hilfe: 'Der Mailserver hat die Mail angenommen und verschickt. Kommt kein Rückläufer, ist sie angekommen.' },
  Zugestellt: { text: 'zugestellt', farbe: 'text-ok', icon: MailCheck, hilfe: 'Der Server des Empfängers hat die Zustellung bestätigt.' },
  'Teilweise abgelehnt': { text: 'Empfänger abgelehnt', farbe: 'text-accent', icon: MailWarning, hilfe: 'Der Mailserver hat einzelne Empfänger nicht angenommen; die übrigen haben die Mail bekommen.' },
  Verzögert: { text: 'verzögert', farbe: 'text-warn', icon: Clock, hilfe: 'Der Server des Empfängers nimmt die Mail gerade nicht an; es wird weiter versucht.' },
  'Nicht zugestellt': { text: 'nicht zugestellt', farbe: 'text-accent', icon: MailX, hilfe: 'Es kam ein Rückläufer: Die Mail ist beim Empfänger nicht angekommen.' },
};
const art = computed(() => ARTEN[props.v?.status] ?? ARTEN.Angenommen);
const zeit = (iso) => (iso ? `${datumMitKw(iso.slice(0, 10))} ${iso.slice(11, 16)}` : '');
</script>

<template>
  <span v-if="v" class="inline-flex flex-col items-start gap-1">
    <span class="inline-flex flex-wrap items-center gap-1.5">
      <button type="button" class="inline-flex items-center gap-1 rounded-full border border-line bg-surface2 px-2 py-0.5 text-[11px] font-medium hover:border-ink/30" :class="art.farbe" :title="art.hilfe" @click.stop="auf = !auf">
        <component :is="art.icon" :size="12" />{{ art.text }}<ChevronDown :size="11" class="text-mute transition" :class="auf ? 'rotate-180' : ''" />
      </button>
      <span v-if="!v.kopieOk" class="inline-flex items-center gap-1 rounded-full border border-line bg-surface2 px-2 py-0.5 text-[11px] font-medium text-warn" :title="v.kopieHinweis || 'Die Kopie im Gesendet-Ordner fehlt.'"><FolderX :size="12" /> Kopie fehlt</span>
    </span>
    <span v-if="auf" class="block w-full max-w-[560px] rounded-xl border border-line bg-surface2 px-3 py-2 text-xs leading-relaxed" @click.stop>
      <span class="block text-mute">{{ art.hilfe }}</span>
      <span v-if="v.rueckmeldung.length || v.rueckmeldungDatum" class="mt-1.5 block">
        <span class="font-medium text-accent">Rückläufer {{ zeit(v.rueckmeldungDatum) }}</span><template v-if="v.rueckmeldungBetreff"> · „{{ v.rueckmeldungBetreff }}“</template>
        <span v-for="r in v.rueckmeldung" :key="r.adresse" class="block break-words"><b>{{ r.adresse }}</b><template v-if="r.grund"> – {{ r.grund }}</template><template v-else-if="r.status"> – Status {{ r.status }}</template></span>
      </span>
      <span v-if="v.abgelehnt.length" class="mt-1.5 block">
        <span class="font-medium text-accent">Vom Server abgelehnt</span>
        <span v-for="r in v.abgelehnt" :key="r.adresse" class="block break-words"><b>{{ r.adresse }}</b><template v-if="r.grund"> – {{ r.grund }}</template></span>
      </span>
      <span class="mt-1.5 block break-words"><span class="text-mute">Gesendet:</span> {{ zeit(v.datum) }}<template v-if="v.benutzer"> · {{ v.benutzer }}</template></span>
      <span class="block break-words"><span class="text-mute">An:</span> {{ v.empfaenger }}</span>
      <span v-if="v.serverAntwort" class="block break-words"><span class="text-mute">Antwort des Servers:</span> <span class="font-mono text-[11px]">{{ v.serverAntwort }}</span></span>
      <span class="block break-words"><span class="text-mute">Kopie in „{{ v.kopieOrdner || 'Gesendet' }}“:</span> <span :class="v.kopieOk ? 'text-ok' : 'text-warn'">{{ v.kopieOk ? 'abgelegt' : (v.kopieHinweis || 'fehlt') }}</span></span>
      <span class="block break-all font-mono text-[10px] text-mute">{{ v.messageId }}</span>
    </span>
  </span>
</template>
