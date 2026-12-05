<script setup>
// Prüfplan und Prüfläufe eines Fertigungsbauteils: Plan öffnen/anlegen, Prüflauf starten, bisherige Läufe.
import { ref, onMounted } from 'vue';
import { useRouter, RouterLink } from 'vue-router';
import { ClipboardCheck, Ruler, Play, Loader, ShieldCheck, ShieldAlert, ChevronRight } from '@lucide/vue';
import { call } from '../../data/api.js';
import { useUi } from '../../stores/ui.js';

const props = defineProps({ fbId: { type: String, required: true } });
const router = useRouter();
const ui = useUi();
const d = ref(null);
const startet = ref(false);

async function laden() {
  try { d.value = await call('cnc_one.api.pruefplan.fuer_fb', { fb: props.fbId }); } catch (e) { ui.toast(e.message, 'warn'); }
}
async function starten(art) {
  startet.value = true;
  try { const l = await call('cnc_one.api.pruefplan.lauf_anlegen', { fb: props.fbId, art }); router.push(`/prueflauf/${l.id}`); } catch (e) { ui.toast(e.message, 'warn'); } finally { startet.value = false; }
}
const planLink = () => `/pruefplan/${encodeURIComponent(d.value.bauteilId)}?rev=${encodeURIComponent(d.value.revision)}`;
const FARBE = { 'i.O.': 'bg-ok/15 text-ok', 'n.i.O.': 'bg-accent-soft text-accent', offen: 'bg-surface2 text-mute' };
onMounted(laden);
</script>

<template>
  <section class="card p-4">
    <div class="mb-2 flex items-center gap-2"><ClipboardCheck :size="16" class="text-mute" /><h3 class="font-semibold">Prüfplan und Messwerte</h3></div>
    <div v-if="!d" class="flex items-center gap-2 text-sm text-mute"><Loader :size="14" class="animate-spin" /> Lädt …</div>
    <p v-else-if="!d.bauteilId" class="text-sm text-mute">Kein Bauteil zugeordnet.</p>
    <template v-else>
      <div class="flex flex-wrap items-center gap-2 text-sm">
        <template v-if="d.plan">
          <span class="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium" :class="d.plan.status === 'Freigegeben' ? 'bg-ok/15 text-ok' : 'bg-warn/15 text-warn'">
            <ShieldCheck v-if="d.plan.status === 'Freigegeben'" :size="13" /><ShieldAlert v-else :size="13" /> Prüfplan {{ d.plan.status === 'Freigegeben' ? 'freigegeben' : 'Entwurf' }} · {{ d.plan.merkmale }} Merkmale
          </span>
          <RouterLink :to="planLink()" class="btn !py-1 text-xs"><Ruler :size="14" /> Prüfplan öffnen</RouterLink>
          <button class="btn btn-primary !py-1 text-xs" :disabled="d.plan.status !== 'Freigegeben' || startet" :title="d.plan.status !== 'Freigegeben' ? 'Erst den Prüfplan freigeben' : ''" @click="starten('Endprüfung')"><Play :size="14" /> Prüflauf starten</button>
          <button class="btn !py-1 text-xs" :disabled="d.plan.status !== 'Freigegeben' || startet" @click="starten('Erstmuster')">Erstmuster</button>
        </template>
        <template v-else>
          <span class="text-mute">Für Revision {{ d.revision || '–' }} gibt es noch keinen Prüfplan.</span>
          <RouterLink :to="planLink()" class="btn btn-primary !py-1 text-xs"><Ruler :size="14" /> Prüfplan anlegen</RouterLink>
        </template>
      </div>
      <div v-if="d.laeufe.length" class="mt-3 divide-y divide-line rounded-xl border border-line">
        <RouterLink v-for="l in d.laeufe" :key="l.id" :to="`/prueflauf/${l.id}`" class="flex items-center gap-3 px-3 py-2 text-sm hover:bg-surface2">
          <span class="font-medium">{{ l.id }}</span><span class="text-xs text-mute">{{ l.art }}<template v-if="l.fassung > 1"> · Fassung {{ l.fassung }}</template> · {{ l.datum }} · {{ l.pruefer }}</span>
          <span class="ml-auto rounded-full px-2 py-0.5 text-xs font-semibold" :class="FARBE[l.ergebnis] || FARBE.offen">{{ l.ergebnis }}</span>
          <span class="w-24 text-right text-xs text-mute">{{ l.status }}</span><ChevronRight :size="14" class="text-mute" />
        </RouterLink>
      </div>
    </template>
  </section>
</template>
