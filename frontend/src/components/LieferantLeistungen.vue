<script setup>
// Leistungen eines Lieferanten: welche Behandlungen er macht (aus Stammdaten › Behandlungen; je Eigenschaft lässt sich
// einschränken, z. B. Farbe nur natur und schwarz – nichts gewählt = alles) und welches Rohmaterial er liefert
// (ISO-Gruppen und/oder einzelne Werkstoffe). Daraus schlagen die Anfragen passende Lieferanten vor.
import { ref, computed } from 'vue';
import { X, Paintbrush, Layers, ChevronDown } from '@lucide/vue';
import { useStamm } from '../stores/stamm.js';
import { useWerkstoff } from '../stores/werkstoff.js';
import { ISO_GRUPPEN } from '../lib/iso.js';
import { behandlungen } from '../lib/behandlung.js';

const props = defineProps({ leistungen: { type: Object, required: true }, darf: { type: Boolean, default: false } });
const stamm = useStamm();
const ws = useWerkstoff();

const l = props.leistungen;
l.behandlungen ??= [];
l.iso ??= [];
l.werkstoffe ??= [];

const alle = computed(() => behandlungen(stamm.arten).slice().sort((x, y) => x.name.localeCompare(y.name, 'de')));
const eintrag = (name) => l.behandlungen.find((b) => b.art === name);
function behandlungUmschalten(name) {
  const i = l.behandlungen.findIndex((b) => b.art === name);
  if (i >= 0) l.behandlungen.splice(i, 1);
  else l.behandlungen.push({ art: name, werte: {} });
}
// Einschränkung je Eigenschaft (keine Werte gewählt = alle)
function wertUmschalten(name, eig, wert) {
  const b = eintrag(name);
  if (!b) return;
  b.werte ??= {};
  const liste = b.werte[eig] ?? [];
  b.werte = { ...b.werte, [eig]: liste.includes(wert) ? liste.filter((x) => x !== wert) : [...liste, wert] };
  if (!b.werte[eig].length) { const { [eig]: _, ...rest } = b.werte; b.werte = rest; }
}
const offen = ref('');
const einschraenkung = (b) => Object.entries(b?.werte ?? {}).map(([k, v]) => `${k}: ${v.join(', ')}`).join(' · ');

const umschalten = (liste, w) => { const i = liste.indexOf(w); if (i >= 0) liste.splice(i, 1); else liste.push(w); };
const werkstoffNeu = ref('');
const werkstoffe = computed(() => ws.materialien.filter((m) => m.aktiv !== false && !l.werkstoffe.includes(m.name)).map((m) => m.name).sort());
function werkstoffHinzu() { if (werkstoffNeu.value && !l.werkstoffe.includes(werkstoffNeu.value)) l.werkstoffe.push(werkstoffNeu.value); werkstoffNeu.value = ''; }
</script>

<template>
  <section class="space-y-3 rounded-xl border border-line p-3">
    <div>
      <h3 class="flex items-center gap-2 text-sm font-semibold"><Paintbrush :size="15" class="text-accent" /> Behandlungen</h3>
      <p class="mb-2 text-xs text-mute">Anklicken, was der Lieferant macht. Über den Pfeil lässt sich einschränken (z. B. nur bestimmte Farben); ohne Einschränkung gilt alles.</p>
      <div class="flex flex-wrap gap-1.5">
        <span v-for="a in alle" :key="a.id" class="inline-flex items-center overflow-hidden rounded-full border text-xs transition" :class="eintrag(a.name) ? 'border-accent bg-accent-soft text-accent' : 'border-line text-mute'">
          <button type="button" class="px-2.5 py-1 hover:text-ink" :disabled="!darf" @click="behandlungUmschalten(a.name)">{{ a.name }}</button>
          <button v-if="eintrag(a.name) && a.eigenschaften?.length" type="button" class="border-l border-accent/30 px-1.5 py-1 hover:text-ink" title="Einschränken" @click="offen = offen === a.name ? '' : a.name"><ChevronDown :size="12" /></button>
        </span>
        <span v-if="!alle.length" class="text-xs text-mute">Noch keine Behandlungen (Stammdaten › Behandlungen).</span>
      </div>
      <div v-for="b in l.behandlungen.filter((x) => einschraenkung(x) && offen !== x.art)" :key="`e-${b.art}`" class="mt-1 text-[11px] text-mute">{{ b.art }} nur: {{ einschraenkung(b) }}</div>
      <div v-if="offen && eintrag(offen)" class="mt-2 space-y-1.5 rounded-lg bg-surface2 p-2.5">
        <div class="text-xs font-semibold">{{ offen }}: nur diese Werte (nichts gewählt = alle)</div>
        <div v-for="e in alle.find((a) => a.name === offen)?.eigenschaften ?? []" :key="e.name" class="flex flex-wrap items-center gap-1">
          <span class="w-24 shrink-0 text-[11px] text-mute">{{ e.name }}</span>
          <button v-for="w in e.werte" :key="w" type="button" :disabled="!darf" class="rounded-full border px-2 py-0.5 text-[11px] transition" :class="eintrag(offen).werte?.[e.name]?.includes(w) ? 'border-accent bg-surface text-accent' : 'border-line text-mute hover:text-ink'" @click="wertUmschalten(offen, e.name, w)">{{ w }}</button>
        </div>
      </div>
    </div>

    <div class="border-t border-line pt-3">
      <h3 class="flex items-center gap-2 text-sm font-semibold"><Layers :size="15" class="text-accent" /> Rohmaterial</h3>
      <p class="mb-2 text-xs text-mute">Ganze ISO-Gruppen (z. B. N für Alu und Messing) und/oder einzelne Werkstoffe, etwa Sonderlegierungen.</p>
      <div class="mb-2 flex flex-wrap gap-1.5">
        <button v-for="g in ISO_GRUPPEN" :key="g.code" type="button" :disabled="!darf" class="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition" :class="l.iso.includes(g.code) ? 'font-medium text-ink' : 'border-line text-mute hover:text-ink'" :style="l.iso.includes(g.code) ? { borderColor: g.farbe, background: 'var(--surface-2)' } : {}" @click="umschalten(l.iso, g.code)">
          <span class="grid h-4 w-4 place-items-center rounded text-[10px] font-bold" :style="{ background: g.farbe, color: g.schrift }">{{ g.code }}</span>{{ g.name }}
        </button>
      </div>
      <div class="flex flex-wrap items-center gap-1.5">
        <span v-for="(w, i) in l.werkstoffe" :key="w" class="inline-flex items-center gap-1 rounded-lg border border-line bg-surface2 px-2 py-1 text-xs">{{ w }}
          <button v-if="darf" type="button" class="text-mute hover:text-accent" title="Entfernen" @click="l.werkstoffe.splice(i, 1)"><X :size="12" /></button></span>
        <select v-if="darf" v-model="werkstoffNeu" class="field !w-56 !py-1 text-xs" @change="werkstoffHinzu"><option value="">+ einzelner Werkstoff …</option><option v-for="w in werkstoffe" :key="w" :value="w">{{ w }}</option></select>
      </div>
    </div>
  </section>
</template>
