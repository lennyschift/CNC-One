<script setup>
// Klingel oben rechts: wichtige Meldungen an einem Ort, abhaken, auf später legen, eigene Erinnerungen.
// Zahl = offene wichtige Meldungen (rot, ohne Blinken); nur Hinweise → kleine graue Zahl.
import { ref, computed, onMounted, onBeforeUnmount } from 'vue';
import { useRouter } from 'vue-router';
import { onClickOutside } from '@vueuse/core';
import {
  Bell, Check, Clock, RotateCcw, Settings2, Plus, X, StickyNote, MailWarning, Inbox, Hourglass, Factory, Send, FileInput, Receipt, Ruler, ClipboardCheck, CheckCheck, Paperclip,
} from '@lucide/vue';
import { useMeldungen } from '../stores/meldungen.js';
import { datumMitKw, alsIso } from '../lib/kw.js';
import DatumFeld from './DatumFeld.vue';
import PartImage from './PartImage.vue';

const m = useMeldungen();
const router = useRouter();
const offen = ref(false);
const wurzel = ref(null);
const reiter = ref('offen');
const ansicht = ref('liste'); // liste | einstellungen | erinnerung
const spaeterFuer = ref('');
onClickOutside(wurzel, () => { offen.value = false; spaeterFuer.value = ''; });

let takt = null;
onMounted(() => { m.laden(); takt = setInterval(() => { if (!offen.value) m.laden(); }, 120000); });
onBeforeUnmount(() => clearInterval(takt));

function umschalten() {
  offen.value = !offen.value;
  if (offen.value) { ansicht.value = 'liste'; m.laden(true); }
}

const SYMBOL = { erinnerung: StickyNote, mailfehler: MailWarning, anfragen: Inbox, angebotsfrist: Hourglass, nachgereicht: Paperclip, fertigung: Factory, lieferant: Send, eingangsrechnung: FileInput, rechnung: Receipt, pruefmittel: Ruler, pruefbericht: ClipboardCheck };
const zahl = computed(() => m.stand.wichtig);
const hinweise = computed(() => m.stand.offen.length - m.stand.wichtig);
const liste = computed(() => m.stand[reiter.value] ?? []);
const REITER = [['offen', 'Offen'], ['spaeter', 'Später'], ['erledigt', 'Erledigt']];

function oeffnen(x) {
  if (!x.link) return;
  offen.value = false;
  router.push(x.link);
}
function inTagen(n) {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return alsIso(d);
}
function naechsterMontag() {
  const d = new Date();
  d.setDate(d.getDate() + (((8 - d.getDay()) % 7) || 7));
  return alsIso(d);
}
const spaeterBis = ref('');
async function spaeterSetzen(key, bis) {
  if (!bis) return;
  if (await m.spaeter(key, bis)) { spaeterFuer.value = ''; spaeterBis.value = ''; }
}
const hinweiseKeys = computed(() => m.stand.offen.filter((x) => x.stufe !== 'wichtig').map((x) => x.key));

// eigene Erinnerung
const neu = ref({ text: '', datum: '', notiz: '', link: '' });
function erinnerungNeu() {
  neu.value = { text: '', datum: '', notiz: '', link: '' };
  ansicht.value = 'erinnerung';
}
function hierVerlinken() { neu.value.link = router.currentRoute.value.fullPath; }
async function erinnerungSpeichern() {
  if (!neu.value.text.trim()) return;
  if (await m.erinnerungSpeichern(neu.value)) { ansicht.value = 'liste'; reiter.value = neu.value.datum && neu.value.datum > alsIso(new Date()) ? reiter.value : 'offen'; }
}
const geplant = computed(() => m.stand.erinnerungen.filter((e) => e.datum && e.datum > alsIso(new Date())).sort((a, b) => a.datum.localeCompare(b.datum)));

function artUm(id) {
  const aus = m.stand.arten.filter((a) => !a.aktiv).map((a) => a.id);
  m.artenSetzen(aus.includes(id) ? aus.filter((x) => x !== id) : [...aus, id]);
}
</script>

<template>
  <div ref="wurzel" class="relative">
    <button class="btn relative !px-2.5 !py-2" :class="offen ? '!bg-accent-soft !text-accent' : ''" :title="zahl ? `${zahl} wichtige Meldung${zahl === 1 ? '' : 'en'}` : 'Meldungen'" aria-haspopup="dialog" :aria-expanded="offen" @click="umschalten">
      <Bell :size="17" />
      <span v-if="zahl" class="absolute -right-1.5 -top-1.5 grid h-[18px] min-w-[18px] place-items-center rounded-full bg-accent px-1 text-[10px] font-bold text-white tnum">{{ zahl > 99 ? '99+' : zahl }}</span>
      <span v-else-if="hinweise > 0" class="absolute -right-1 -top-1 grid h-4 min-w-4 place-items-center rounded-full bg-mute px-1 text-[9px] font-semibold text-white tnum">{{ hinweise > 99 ? '99+' : hinweise }}</span>
    </button>
    <Transition name="pop">
      <div v-if="offen" class="card absolute right-0 z-40 mt-2 flex max-h-[78vh] w-[460px] max-w-[calc(100vw-2rem)] flex-col overflow-hidden shadow-2xl" role="dialog" aria-label="Meldungen">
        <header class="flex items-center gap-2 border-b border-line px-4 py-2.5">
          <h2 class="flex-1 text-sm font-semibold">{{ ansicht === 'einstellungen' ? 'Welche Meldungen?' : ansicht === 'erinnerung' ? 'Neue Erinnerung' : 'Meldungen' }}</h2>
          <template v-if="ansicht === 'liste'">
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Eigene Erinnerung anlegen" @click="erinnerungNeu"><Plus :size="16" /></button>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Einstellen, welche Meldungen kommen" @click="ansicht = 'einstellungen'"><Settings2 :size="16" /></button>
          </template>
          <button v-else class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Zurück" @click="ansicht = 'liste'"><X :size="16" /></button>
        </header>

        <!-- Liste -->
        <template v-if="ansicht === 'liste'">
          <div class="flex items-center gap-1 border-b border-line px-3 py-1.5 text-xs">
            <button v-for="[id, t] in REITER" :key="id" class="rounded-lg px-2.5 py-1" :class="reiter === id ? 'bg-surface2 font-medium text-ink' : 'text-mute hover:text-ink'" @click="reiter = id; spaeterFuer = ''">
              {{ t }} <span class="tnum">{{ (m.stand[id] ?? []).length }}</span></button>
            <button v-if="reiter === 'offen' && hinweiseKeys.length" class="ml-auto inline-flex items-center gap-1 rounded-lg px-2 py-1 text-mute hover:bg-surface2 hover:text-ink" title="Alle Hinweise (nicht die wichtigen) abhaken" @click="m.erledigen(hinweiseKeys)"><CheckCheck :size="13" /> Hinweise abhaken</button>
          </div>
          <div class="min-h-0 flex-1 overflow-auto">
            <p v-if="!liste.length" class="px-4 py-8 text-center text-sm text-mute">{{ reiter === 'offen' ? 'Alles erledigt – nichts Wichtiges offen.' : reiter === 'spaeter' ? 'Nichts auf später gelegt.' : 'Noch nichts abgehakt.' }}</p>
            <div v-for="x in liste" :key="x.key" class="group border-b border-line/70 px-3 py-2.5 last:border-0">
              <div class="flex gap-3">
                <PartImage v-if="x.bauteilId" :teil="{ name: x.titel, vorschaubild: x.vorschaubild, material: x.material }" :bild="x.vorschaubild" :groesse="48" class="shrink-0" />
                <span v-else class="grid h-9 w-9 shrink-0 place-items-center rounded-xl" :class="x.stufe === 'wichtig' ? 'bg-accent-soft text-accent' : 'bg-surface2 text-mute'"><component :is="SYMBOL[x.art] ?? Bell" :size="17" /></span>
                <button class="min-w-0 flex-1 text-left" :class="x.link ? 'cursor-pointer' : 'cursor-default'" @click="oeffnen(x)">
                  <span class="block text-sm font-medium [overflow-wrap:anywhere]" :class="x.stufe === 'wichtig' && reiter === 'offen' ? 'text-ink' : 'text-ink/80'">{{ x.titel }}</span>
                  <span v-if="x.text" class="block text-xs text-mute [overflow-wrap:anywhere]">{{ x.text }}</span>
                  <span class="mt-0.5 flex flex-wrap gap-x-2 text-[11px] text-mute">
                    <span v-if="x.datum">{{ datumMitKw(x.datum) }}</span>
                    <span v-if="x.spaeterBis">wieder ab {{ datumMitKw(x.spaeterBis) }}</span>
                    <span v-if="x.stufe === 'wichtig'" class="font-medium text-accent">wichtig</span>
                  </span>
                </button>
                <div class="flex shrink-0 items-start gap-0.5">
                  <template v-if="reiter === 'offen'">
                    <button class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Später erinnern" @click="spaeterFuer = spaeterFuer === x.key ? '' : x.key"><Clock :size="15" /></button>
                    <button class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-ok/15 hover:text-ok" :title="x.eigen ? 'Erledigt (Erinnerung löschen)' : 'Erledigt – kommt wieder, wenn sich etwas ändert'" @click="m.erledigen(x.key)"><Check :size="16" /></button>
                  </template>
                  <button v-else class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Wieder unter „Offen“ anzeigen" @click="m.zurueckholen(x.key)"><RotateCcw :size="15" /></button>
                </div>
              </div>
              <!-- „Später“: eigener Block unter der Meldung (nichts überlagert den Text) -->
              <div v-if="spaeterFuer === x.key" class="relative mt-2 rounded-xl border border-line bg-surface2 p-2.5 text-xs">
                <div class="mb-1.5 font-medium text-mute">Wieder zeigen ab:</div>
                <div class="flex flex-wrap items-center gap-1.5">
                  <button type="button" class="btn !px-2 !py-1 !text-xs" @click="spaeterSetzen(x.key, inTagen(1))">morgen</button>
                  <button type="button" class="btn !px-2 !py-1 !text-xs" @click="spaeterSetzen(x.key, naechsterMontag())">Montag</button>
                  <button type="button" class="btn !px-2 !py-1 !text-xs" @click="spaeterSetzen(x.key, inTagen(7))">in 1 Woche</button>
                  <DatumFeld v-model="spaeterBis" klein class="w-44 shrink-0" feld-klasse="!py-1 text-xs" placeholder="Datum oder KW" @change="(v) => spaeterSetzen(x.key, v)" />
                </div>
              </div>
            </div>
            <div v-if="reiter === 'offen' && geplant.length" class="border-t border-line bg-surface2/50 px-4 py-2.5">
              <div class="label mb-1">Geplante Erinnerungen</div>
              <div v-for="e in geplant" :key="e.id" class="flex items-center gap-2 py-0.5 text-xs">
                <StickyNote :size="13" class="shrink-0 text-mute" /><span class="flex-1 [overflow-wrap:anywhere]">{{ e.text }}</span><span class="text-mute">{{ datumMitKw(e.datum) }}</span>
                <button class="text-mute hover:text-accent" title="Löschen" @click="m.erledigen(`erinnerung:${e.id}`)"><X :size="13" /></button>
              </div>
            </div>
          </div>
        </template>

        <!-- Einstellungen: welche Arten -->
        <div v-else-if="ansicht === 'einstellungen'" class="min-h-0 flex-1 space-y-1 overflow-auto p-3">
          <p class="px-1 pb-2 text-xs text-mute">Gilt nur für dich. Abgehakte Meldungen kommen wieder, sobald sich etwas ändert (z. B. eine weitere neue Anfrage).</p>
          <label v-for="a in m.stand.arten" :key="a.id" class="flex cursor-pointer items-center gap-3 rounded-xl px-2 py-2 hover:bg-surface2">
            <input type="checkbox" class="h-4 w-4 accent-[var(--accent)]" :checked="a.aktiv" @change="artUm(a.id)" />
            <component :is="SYMBOL[a.id] ?? Bell" :size="16" class="shrink-0 text-mute" />
            <span class="min-w-0"><span class="block text-sm">{{ a.label }}</span><span class="block text-[11px] text-mute">{{ a.text }}</span></span>
          </label>
        </div>

        <!-- Eigene Erinnerung -->
        <form v-else class="space-y-3 p-4" @submit.prevent="erinnerungSpeichern">
          <label class="block"><span class="label mb-1 block">Woran erinnern?</span><input v-model="neu.text" class="field" maxlength="200" placeholder="z. B. Lehrdorn Ø12 H7 nachbestellen" autofocus /></label>
          <label class="block"><span class="label mb-1 block">Ab wann zeigen?</span><DatumFeld v-model="neu.datum" /><span class="mt-1 block text-[11px] text-mute">leer = sofort</span></label>
          <label class="block"><span class="label mb-1 block">Notiz</span><textarea v-model="neu.notiz" rows="2" class="field resize-y" maxlength="500" /></label>
          <div>
            <span class="label mb-1 block">Verknüpfte Seite</span>
            <div class="flex gap-2"><input v-model="neu.link" class="field flex-1" placeholder="/auftraege/AUF-…" />
              <button type="button" class="btn !text-xs" title="Die Seite, auf der du gerade bist" @click="hierVerlinken">diese Seite</button></div>
          </div>
          <div class="flex justify-end gap-2 pt-1">
            <button type="button" class="btn" @click="ansicht = 'liste'">Abbrechen</button>
            <button type="submit" class="btn btn-primary" :disabled="!neu.text.trim()">Speichern</button>
          </div>
        </form>
      </div>
    </Transition>
  </div>
</template>
