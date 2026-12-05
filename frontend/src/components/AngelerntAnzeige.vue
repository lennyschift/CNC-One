<script setup>
// Was das System für einen Kunden angelernt hat, lesbar und einzeln löschbar: die Spalten der Tabellen in Anfrage-Mails
// (je Absender, dazu der Standard des Kunden). Die Regeln der Zeichnungserkennung stehen in KundeErkennung.vue.
import { ref, onMounted } from 'vue';
import { Brain, Table2, Trash2, Loader } from '@lucide/vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';

const props = defineProps({ kunde: { type: String, required: true }, darf: { type: Boolean, default: false } });
const ui = useUi();
const d = ref(null);

async function laden() {
  try { d.value = await call('cnc_one.api.mail.angelernt', { kunde: props.kunde }); } catch (e) { ui.toast(e.message, 'warn'); }
}
onMounted(laden);

const ROLLEN = { teilenummer: 'Teilenummer', bezeichnung: 'Bezeichnung', zeichnungsnr: 'Zeichnungsnummer', revision: 'Index', zeichnungsdatum: 'Zeichnungsdatum', menge: 'Menge', liefertermin: 'Liefertermin', werkstoff: 'Werkstoff', hinweis: 'Bemerkung' };
async function tabelleVergessen(kontakt = '') {
  if (!confirm(kontakt ? `Angelernte Spalten für ${kontakt} löschen?` : 'Standard-Spalten des Kunden löschen?')) return;
  try { d.value = await call('cnc_one.api.mail.tabellenvorlage_entfernen', { kunde: props.kunde, kontakt }); ui.toast('Gelöscht', 'ok'); } catch (e) { ui.toast(e.message, 'warn'); }
}
const spaltenText = (s) => Object.entries(s ?? {}).map(([r, k]) => `${ROLLEN[r] ?? r} = „${k}“`).join(' · ');
</script>

<template>
  <section>
    <h3 class="mb-2 flex items-center gap-2 text-sm font-semibold"><Brain :size="15" class="text-accent" /> Angelernt</h3>
    <div v-if="!d" class="flex items-center gap-2 text-sm text-mute"><Loader :size="14" class="animate-spin" /> Lädt …</div>
    <div v-else class="space-y-3 text-sm">
      <div class="rounded-xl border border-line p-3">
        <div class="mb-2 flex items-center gap-2"><Table2 :size="15" class="text-mute" /><span class="font-medium">Tabellen in Anfrage-Mails</span></div>
        <p v-if="!Object.keys(d.tabellen.kunde).length && !Object.keys(d.tabellen.kontakte).length" class="text-xs text-mute">Nichts angelernt – Spalten werden an den Überschriften erkannt.</p>
        <div v-for="(spalten, adresse) in d.tabellen.kontakte" :key="adresse" class="flex items-start gap-3 border-t border-line py-2 first:border-0">
          <span class="w-36 shrink-0 truncate font-medium" :title="adresse">{{ adresse }}</span>
          <span class="min-w-0 flex-1 text-xs text-mute">{{ spaltenText(spalten) }}</span>
          <button v-if="darf" type="button" class="text-mute hover:text-ink" title="Löschen" @click="tabelleVergessen(adresse)"><Trash2 :size="14" /></button>
        </div>
        <div v-if="Object.keys(d.tabellen.kunde).length" class="flex items-start gap-3 border-t border-line py-2">
          <span class="w-36 shrink-0 font-medium">Standard des Kunden</span>
          <span class="min-w-0 flex-1 text-xs text-mute">{{ spaltenText(d.tabellen.kunde) }} <span class="block">(gilt für Absender ohne eigene Spalten)</span></span>
          <button v-if="darf" type="button" class="text-mute hover:text-ink" title="Löschen" @click="tabelleVergessen('')"><Trash2 :size="14" /></button>
        </div>
      </div>
    </div>
  </section>
</template>
