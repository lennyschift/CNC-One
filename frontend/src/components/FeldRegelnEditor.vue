<script setup>
// Regeln der Zeichnungserkennung bearbeiten: je Regel das ZIEL-FELD (Teilenummer, Rohmaterial, Oberfläche …), die Art
// (Stichwort, feste Stelle, Muster) und wo der Wert steht. Reihenfolge = Vorrang (die erste Regel, die etwas findet, gilt).
// Mit `seite` zeigt jede Regel, was sie auf dieser Zeichnung findet.
import { computed } from 'vue';
import { Plus, Trash2, ArrowUp, ArrowDown, Check, X } from '@lucide/vue';
import { FELD_ZIELE, RICHTUNG_TEXT, ART_TEXT, neueId } from '../lib/feldregeln/regeln';
import { regelProbe } from '../lib/feldregeln/erkennen';

const props = defineProps({
  regeln: { type: Array, required: true }, // wird direkt geändert
  seite: { type: Object, default: null },
  andere: { type: Array, default: () => [] }, // übrige Regeln (Beschriftungen erkennen)
  darf: { type: Boolean, default: true },
  filter: { type: String, default: '' }, // nur Regeln dieses Feldes zeigen
});
const emit = defineEmits(['geaendert', 'zeigen']);

const sichtbar = computed(() => props.regeln.map((r, i) => ({ r, i })).filter((x) => !props.filter || x.r.feld === props.filter));
const geaendert = () => emit('geaendert');
const stichworteText = (r) => r.stichworte.join('; ');
function stichworteSetzen(r, text) {
  r.stichworte = text.split(/[;\n]/).map((x) => x.trim()).filter(Boolean);
  geaendert();
}
function artSetzen(r, art) {
  r.art = art;
  if (art === 'bereich' && !r.bereich) r.bereich = { ecke: 'ur', dx: 100, dy: 30, b: 40, h: 6 };
  if (art === 'muster' && !r.muster) r.muster = '';
  geaendert();
}
function dazu() {
  props.regeln.push({ id: neueId(), feld: props.filter || 'werkstoff', art: 'stichwort', stichworte: [], richtung: 'auto', aktiv: true });
  geaendert();
}
function weg(i) { props.regeln.splice(i, 1); geaendert(); }
function schieben(i, d) {
  const j = i + d;
  if (j < 0 || j >= props.regeln.length) return;
  const [r] = props.regeln.splice(i, 1);
  props.regeln.splice(j, 0, r);
  geaendert();
}
const probe = (r) => {
  if (!props.seite || !r.aktiv) return null;
  if (r.art === 'stichwort' && !r.stichworte.length) return null;
  try { return { f: regelProbe(props.seite, r, props.andere) }; } catch { return null; }
};
const ECKEN = { ol: 'oben links', or: 'oben rechts', ul: 'unten links', ur: 'unten rechts' };
</script>

<template>
  <div class="space-y-2">
    <div v-for="{ r, i } in sichtbar" :key="r.id" class="rounded-xl border border-line px-3 py-2.5" :class="r.aktiv ? '' : 'opacity-55'">
      <div class="flex flex-wrap items-center gap-2">
        <input v-model="r.aktiv" type="checkbox" class="h-4 w-4 accent-[var(--accent)]" :disabled="!darf" title="Regel aktiv" @change="geaendert" />
        <select v-model="r.feld" class="field !w-auto !py-1 text-sm font-medium" :disabled="!darf" title="In dieses Feld kommt der Wert" @change="geaendert">
          <option v-for="f in FELD_ZIELE" :key="f.id" :value="f.id">{{ f.label }}</option>
        </select>
        <span class="text-xs text-mute">aus</span>
        <select :value="r.art" class="field !w-auto !py-1 text-sm" :disabled="!darf" @change="artSetzen(r, $event.target.value)">
          <option v-for="(t, a) in ART_TEXT" :key="a" :value="a">{{ t }}</option>
        </select>
        <span class="ml-auto flex items-center gap-0.5">
          <button v-if="darf" type="button" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink disabled:opacity-30" title="Höher (Vorrang)" :disabled="i === 0" @click="schieben(i, -1)"><ArrowUp :size="14" /></button>
          <button v-if="darf" type="button" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-ink disabled:opacity-30" title="Tiefer" :disabled="i === regeln.length - 1" @click="schieben(i, 1)"><ArrowDown :size="14" /></button>
          <button v-if="darf" type="button" class="grid h-7 w-7 place-items-center rounded-lg text-mute hover:bg-surface2 hover:text-accent" title="Regel löschen" @click="weg(i)"><Trash2 :size="14" /></button>
        </span>
      </div>
      <div class="mt-2 grid gap-2">
        <template v-if="r.art === 'stichwort'">
          <label class="block min-w-0"><span class="mb-0.5 block text-[11px] text-mute">Stichwörter (mit ; trennen), z. B. Material; Werkstoff</span>
            <input :value="stichworteText(r)" class="field !py-1 text-sm" :disabled="!darf" placeholder="Material; Werkstoff" @change="stichworteSetzen(r, $event.target.value)" />
          </label>
          <label class="block"><span class="mb-0.5 block text-[11px] text-mute">Wert steht</span>
            <select v-model="r.richtung" class="field !py-1 text-sm" :disabled="!darf" @change="geaendert">
              <option v-for="(t, k) in RICHTUNG_TEXT" :key="k" :value="k">{{ t }}</option>
            </select>
          </label>
        </template>
        <div v-else-if="r.art === 'bereich'" class="flex flex-wrap items-end gap-2 text-sm">
          <label class="block"><span class="mb-0.5 block text-[11px] text-mute">von der Ecke</span>
            <select v-model="r.bereich.ecke" class="field !w-auto !py-1 text-sm" :disabled="!darf" @change="geaendert"><option v-for="(t, k) in ECKEN" :key="k" :value="k">{{ t }}</option></select>
          </label>
          <label v-for="[k, t] in [['dx', 'waagrecht'], ['dy', 'senkrecht'], ['b', 'Breite'], ['h', 'Höhe']]" :key="k" class="block">
            <span class="mb-0.5 block text-[11px] text-mute">{{ t }} (mm)</span>
            <input v-model.number="r.bereich[k]" type="number" step="0.5" class="field !w-24 !py-1 text-sm tnum" :disabled="!darf" @change="geaendert" />
          </label>
        </div>
        <label v-else class="block"><span class="mb-0.5 block text-[11px] text-mute">Suchmuster (regulärer Ausdruck; die erste Klammer ist der Wert) oder @werkstoff für bekannte Werkstoffe</span>
          <input v-model="r.muster" class="field !py-1 font-mono text-sm" :disabled="!darf" placeholder="z. B. (eloxiert\s+\w+)" @change="geaendert" />
        </label>
      </div>
      <template v-for="p in [probe(r)]" :key="'p'">
        <button v-if="p" type="button" class="mt-1.5 flex max-w-full items-center gap-1 text-left text-xs" :class="p.f ? 'text-ok hover:underline' : 'text-mute'" :disabled="!p.f" @click="emit('zeigen', p.f)">
          <component :is="p.f ? Check : X" :size="12" class="shrink-0" />
          <span v-if="p.f" class="min-w-0 break-words">findet hier „{{ p.f.wert }}“ <span class="text-mute">({{ p.f.wie }})</span></span>
          <span v-else>findet auf dieser Zeichnung nichts</span>
        </button>
      </template>
    </div>
    <p v-if="!sichtbar.length" class="rounded-xl bg-surface2 px-3 py-2 text-xs text-mute">Keine Regeln{{ filter ? ' für dieses Feld' : '' }}.</p>
    <button v-if="darf" type="button" class="btn !py-1 text-xs" @click="dazu"><Plus :size="13" /> Regel hinzufügen</button>
  </div>
</template>
