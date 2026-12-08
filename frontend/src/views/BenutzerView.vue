<script setup>
// Benutzerverwaltung (nur Chef: CNC Admin): anlegen mit Einladung, Rollen, sperren, abmelden, Passwort-Mail, löschen.
import { ref, computed, onMounted } from 'vue';
import { UserPlus, Search, Lock, LockOpen, LogOut, KeyRound, Trash2, Save, X, ShieldCheck, Pencil } from '@lucide/vue';
import { call } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import { benutzer as ich } from '../data/repo.js';
import { datumMitKw } from '../lib/kw.js';

const ui = useUi();
const istChef = computed(() => (ich()?.rollen ?? []).some((r) => ['CNC Admin', 'System Manager'].includes(r)));
const liste = ref([]);
const rollen = ref([]);
const zusatzrechte = ref([]); // Zusatzrechte je Benutzer, z. B. Prüfbericht mit Original
const suche = ref('');
const gesperrteZeigen = ref(true);
const laedt = ref(false);
const bearbeiten = ref(null); // Kopie im Dialog
const arbeitet = ref('');

async function laden() {
  laedt.value = true;
  try {
    const r = await call('cnc_one.api.benutzer.liste');
    liste.value = r.benutzer;
    rollen.value = r.rollen;
    zusatzrechte.value = r.zusatzrechte ?? [];
  } catch (e) {
    ui.toast(e.message, 'warn');
  } finally {
    laedt.value = false;
  }
}
onMounted(() => { if (istChef.value) laden(); });

const gefiltert = computed(() => {
  const s = suche.value.trim().toLowerCase();
  return liste.value.filter((u) => (gesperrteZeigen.value || u.aktiv) && (!s || `${u.name} ${u.email} ${u.rollen.join(' ')}`.toLowerCase().includes(s)));
});
const ROLLE_FARBE = { 'CNC Admin': 'bg-accent-soft text-accent', 'CNC Vertrieb': 'bg-ok/15 text-ok', 'CNC Fertigung': 'bg-warn/15 text-warn', 'CNC Buchhaltung': 'bg-surface2 text-ink' };
const kurz = (r) => r.replace('CNC ', '');
const initialen = (u) => `${u.vorname?.[0] ?? ''}${u.nachname?.[0] ?? ''}`.toUpperCase() || u.email[0].toUpperCase();
function zeit(iso) {
  if (!iso) return 'nie';
  return `${datumMitKw(iso.slice(0, 10))}, ${iso.slice(11, 16)}`;
}

function neu() { bearbeiten.value = { id: '', vorname: '', nachname: '', email: '', aktiv: true, rollen: ['CNC Vertrieb'], zusatz: [], einladen: true }; }
function aendern(u) { bearbeiten.value = JSON.parse(JSON.stringify(u)); }
function zusatzUm(r) {
  const l = bearbeiten.value.zusatz ?? [];
  bearbeiten.value.zusatz = l.includes(r) ? l.filter((x) => x !== r) : [...l, r];
}
const zusatzName = (id) => zusatzrechte.value.find((z) => z.id === id)?.name ?? id;
const nurFertigung = (u) => !u.rollen.some((r) => ['CNC Admin', 'CNC Vertrieb', 'CNC Buchhaltung'].includes(r));
function rolleUm(r) {
  const l = bearbeiten.value.rollen;
  bearbeiten.value.rollen = l.includes(r) ? l.filter((x) => x !== r) : [...l, r];
}
function ersetzen(u) {
  const i = liste.value.findIndex((x) => x.id === u.id);
  if (i >= 0) liste.value.splice(i, 1, u); else liste.value.push(u);
}
async function aktion(methode, args, text) {
  arbeitet.value = methode;
  try {
    const r = await call(`cnc_one.api.benutzer.${methode}`, args);
    if (r?.id) ersetzen(r);
    if (text) ui.toast(text, 'ok');
    return r;
  } catch (e) {
    ui.toast(e.message, 'warn');
    return null;
  } finally {
    arbeitet.value = '';
  }
}
async function speichern() {
  const b = bearbeiten.value;
  const r = await aktion('speichern', { daten: b }, b.id ? 'Benutzer gespeichert' : b.einladen ? `Angelegt – Einladung an ${b.email} geschickt` : 'Benutzer angelegt');
  if (r) bearbeiten.value = null;
}
const sperren = (u) => aktion('speichern', { daten: { ...u, aktiv: !u.aktiv } }, u.aktiv ? `${u.name} gesperrt und abgemeldet` : `${u.name} entsperrt`);
const abmelden = (u) => aktion('abmelden', { id: u.id }, `${u.name} auf allen Geräten abgemeldet`);
const passwort = (u) => aktion('passwort_mail', { id: u.id }, `Mail zum Passwort-Setzen an ${u.email} geschickt`);
async function loeschen(u) {
  if (!confirm(`${u.name} (${u.email}) endgültig löschen?\n\nDas lässt sich nicht rückgängig machen. Hat der Benutzer schon Belege angelegt, geht es nicht – dann bitte sperren.`)) return;
  if (await aktion('loeschen', { id: u.id }, `${u.name} gelöscht`)) liste.value = liste.value.filter((x) => x.id !== u.id);
}
</script>

<template>
  <div class="mx-auto max-w-[1200px]">
    <div v-if="!istChef" class="card p-6 text-sm text-mute">Die Benutzerverwaltung ist nur für den Chef (Rolle CNC Admin).</div>
    <template v-else>
      <div class="mb-4 flex flex-wrap items-center gap-3">
        <div class="relative min-w-[240px] flex-1"><Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" /><input v-model="suche" class="field !pl-9" placeholder="Name, E-Mail oder Rolle suchen" /></div>
        <label class="flex cursor-pointer items-center gap-2 text-sm text-mute"><input v-model="gesperrteZeigen" type="checkbox" class="accent-[var(--accent)]" /> Gesperrte zeigen</label>
        <button class="btn btn-primary" @click="neu"><UserPlus :size="15" /> Benutzer anlegen</button>
      </div>

      <div class="card overflow-hidden">
        <div v-if="laedt && !liste.length" class="p-6 text-sm text-mute">Lädt …</div>
        <div v-for="u in gefiltert" :key="u.id" class="flex flex-wrap items-center gap-4 border-b border-line px-4 py-3 last:border-0" :class="u.aktiv ? '' : 'opacity-60'">
          <span class="grid h-10 w-10 shrink-0 place-items-center rounded-full text-sm font-semibold" :class="u.aktiv ? 'bg-accent-soft text-accent' : 'bg-surface2 text-mute'">{{ initialen(u) }}</span>
          <div class="min-w-[220px] flex-1">
            <div class="flex flex-wrap items-center gap-2 text-sm font-medium">{{ u.name }}
              <span v-if="u.ich" class="rounded-md bg-surface2 px-1.5 py-0.5 text-[10px] text-mute">du</span>
              <span v-if="!u.aktiv" class="inline-flex items-center gap-1 rounded-md bg-accent-soft px-1.5 py-0.5 text-[10px] font-medium text-accent"><Lock :size="10" /> gesperrt</span>
              <span v-if="u.angemeldet" class="inline-flex items-center gap-1 rounded-md bg-ok/15 px-1.5 py-0.5 text-[10px] font-medium text-ok" :title="`${u.angemeldet} offene Sitzung(en)`">angemeldet</span>
            </div>
            <div class="text-xs text-mute [overflow-wrap:anywhere]">{{ u.email }}</div>
            <div class="mt-1 flex flex-wrap gap-1">
              <span v-for="r in u.rollen" :key="r" class="rounded-md px-1.5 py-0.5 text-[11px] font-medium" :class="ROLLE_FARBE[r]">{{ kurz(r) }}</span>
              <span v-if="!u.rollen.length" class="text-[11px] text-warn">keine CNC-Rolle – kann CNC One nicht nutzen</span>
              <span v-for="z in u.zusatz ?? []" :key="z" class="rounded-md border border-ok/40 px-1.5 py-0.5 text-[11px] text-ok" title="Zusatzrecht">+ {{ zusatzName(z) }}</span>
              <span v-for="r in u.andereRollen" :key="r" class="rounded-md border border-line px-1.5 py-0.5 text-[11px] text-mute" title="Rolle aus Frappe, wird hier nicht geändert">{{ r }}</span>
            </div>
          </div>
          <div class="w-52 text-[11px] text-mute">
            <div>Letzte Anmeldung: <span class="text-ink">{{ zeit(u.letzteAnmeldung) }}</span></div>
            <div>Zuletzt aktiv: <span class="text-ink">{{ zeit(u.zuletztAktiv) }}</span></div>
            <div>Angelegt: {{ datumMitKw(u.angelegt) }}</div>
          </div>
          <div class="flex shrink-0 items-center gap-0.5">
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Bearbeiten (Name, Rollen)" @click="aendern(u)"><Pencil :size="15" /></button>
            <button v-if="!u.ich" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" :title="u.aktiv ? 'Sperren (meldet sofort überall ab)' : 'Entsperren'" :disabled="!!arbeitet" @click="sperren(u)"><Lock v-if="u.aktiv" :size="15" /><LockOpen v-else :size="15" /></button>
            <button v-if="!u.ich && u.angemeldet" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Auf allen Geräten abmelden" :disabled="!!arbeitet" @click="abmelden(u)"><LogOut :size="15" /></button>
            <button v-if="u.aktiv" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink" title="Mail zum Passwort-Setzen schicken" :disabled="!!arbeitet" @click="passwort(u)"><KeyRound :size="15" /></button>
            <button v-if="!u.ich" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-accent-soft hover:text-accent" title="Löschen (nur wenn noch keine Belege angelegt)" :disabled="!!arbeitet" @click="loeschen(u)"><Trash2 :size="15" /></button>
          </div>
        </div>
        <p v-if="!laedt && !gefiltert.length" class="p-6 text-sm text-mute">Keine Benutzer gefunden.</p>
      </div>
      <p class="mt-3 text-xs text-mute">Passwörter sieht hier niemand: Neue Benutzer bekommen eine Einladung per Mail und setzen ihr Passwort selbst. Gesperrte Benutzer werden sofort überall abgemeldet. Es bleibt immer mindestens ein aktiver Chef (CNC Admin).</p>
    </template>

    <Teleport to="body">
      <div v-if="bearbeiten" class="fixed inset-0 z-[60] grid place-items-center bg-black/35 p-4" @click.self="bearbeiten = null">
        <form class="card w-full max-w-xl p-5 shadow-2xl" role="dialog" aria-label="Benutzer" @submit.prevent="speichern">
          <div class="mb-4 flex items-center"><h2 class="flex-1 text-base font-semibold">{{ bearbeiten.id ? bearbeiten.name : 'Neuer Benutzer' }}</h2>
            <button type="button" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen" @click="bearbeiten = null"><X :size="16" /></button></div>
          <div class="grid gap-3 sm:grid-cols-2">
            <label class="block"><span class="label mb-1 block">Vorname</span><input v-model="bearbeiten.vorname" class="field" required autofocus /></label>
            <label class="block"><span class="label mb-1 block">Nachname</span><input v-model="bearbeiten.nachname" class="field" /></label>
            <label class="block sm:col-span-2"><span class="label mb-1 block">E-Mail (Anmeldename)</span>
              <input v-model="bearbeiten.email" type="email" class="field" :disabled="!!bearbeiten.id" required />
              <span v-if="bearbeiten.id" class="mt-1 block text-[11px] text-mute">Die Adresse ist der Anmeldename und lässt sich hier nicht ändern.</span></label>
          </div>
          <div class="mt-4">
            <div class="label mb-1.5 flex items-center gap-1.5"><ShieldCheck :size="13" /> Rollen – was darf der Benutzer?</div>
            <label v-for="r in rollen" :key="r.id" class="flex cursor-pointer items-start gap-3 rounded-xl px-2 py-2 hover:bg-surface2">
              <input type="checkbox" class="mt-0.5 h-4 w-4 accent-[var(--accent)]" :checked="bearbeiten.rollen.includes(r.id)" @change="rolleUm(r.id)" />
              <span><span class="block text-sm font-medium">{{ kurz(r.id) }}</span><span class="block text-xs text-mute">{{ r.text }}</span></span>
            </label>
          </div>
          <div v-if="zusatzrechte.length" class="mt-4">
            <div class="label mb-1.5 flex items-center gap-1.5"><ShieldCheck :size="13" /> Zusatzrechte</div>
            <label v-for="z in zusatzrechte" :key="z.id" class="flex cursor-pointer items-start gap-3 rounded-xl px-2 py-2 hover:bg-surface2">
              <input type="checkbox" class="mt-0.5 h-4 w-4 accent-[var(--accent)]" :checked="(bearbeiten.zusatz ?? []).includes(z.id)" @change="zusatzUm(z.id)" />
              <span><span class="block text-sm font-medium">{{ z.name }}</span><span class="block text-xs text-mute">{{ z.text }}</span>
                <span v-if="!nurFertigung(bearbeiten)" class="mt-0.5 block text-[11px] text-ok">Mit einer Büro-Rolle ist das ohnehin erlaubt.</span></span>
            </label>
          </div>
          <label v-if="!bearbeiten.id" class="mt-3 flex cursor-pointer items-center gap-2 text-sm"><input v-model="bearbeiten.einladen" type="checkbox" class="accent-[var(--accent)]" /> Einladung per Mail schicken (Benutzer setzt sein Passwort selbst)</label>
          <label v-else-if="!bearbeiten.ich" class="mt-3 flex cursor-pointer items-center gap-2 text-sm"><input v-model="bearbeiten.aktiv" type="checkbox" class="accent-[var(--accent)]" /> Aktiv (darf sich anmelden)</label>
          <div class="mt-5 flex justify-end gap-2">
            <button type="button" class="btn" @click="bearbeiten = null">Abbrechen</button>
            <button type="submit" class="btn btn-primary" :disabled="!!arbeitet || !bearbeiten.vorname.trim() || !bearbeiten.rollen.length"><Save :size="15" /> {{ bearbeiten.id ? 'Speichern' : 'Anlegen' }}</button>
          </div>
        </form>
      </div>
    </Teleport>
  </div>
</template>
