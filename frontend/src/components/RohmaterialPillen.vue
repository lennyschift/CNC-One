<script setup>
// Filter für Rohmaterial als Pillen: ISO-Gruppen (Farbe + Buchstabe) und darunter die Formen (Symbol). Mehrere wählbar,
// eine leere Reihe heißt „alle“. Die Listen `iso` und `formen` werden direkt geändert (Stammdaten Rohmaterial, Lager).
import { ISO_GRUPPEN } from '../lib/iso.js';
import { FORMEN } from '../lib/werkstoffbaum.js';
import FormSymbol from './FormSymbol.vue';

const props = defineProps({ iso: { type: Array, required: true }, formen: { type: Array, required: true } });
const umschalten = (l, v) => { const i = l.indexOf(v); if (i >= 0) l.splice(i, 1); else l.push(v); };
const zuruecksetzen = () => { props.iso.splice(0); props.formen.splice(0); };
</script>

<template>
  <div class="space-y-2">
    <div class="flex flex-wrap items-center gap-1.5">
      <span class="w-24 shrink-0 text-xs text-mute">ISO-Gruppe</span>
      <button v-for="g in ISO_GRUPPEN" :key="g.code" type="button" class="pille" :class="iso.includes(g.code) ? 'an' : ''" :style="iso.includes(g.code) ? { borderColor: g.farbe } : {}" @click="umschalten(iso, g.code)">
        <span class="grid h-5 w-5 place-items-center rounded text-[11px] font-bold" :style="{ background: g.farbe, color: g.schrift }">{{ g.code }}</span>{{ g.name }}
      </button>
    </div>
    <div class="flex flex-wrap items-center gap-1.5">
      <span class="w-24 shrink-0 text-xs text-mute">Form</span>
      <button v-for="f in FORMEN" :key="f.id" type="button" class="pille" :class="formen.includes(f.id) ? 'an' : ''" @click="umschalten(formen, f.id)"><FormSymbol :form="f.id" :groesse="18" /> {{ f.label }}</button>
      <button v-if="iso.length || formen.length" type="button" class="ml-1 text-xs text-mute underline hover:text-ink" @click="zuruecksetzen">zurücksetzen</button>
    </div>
  </div>
</template>

<style scoped>
.pille { display: inline-flex; align-items: center; gap: 0.375rem; border-radius: 9999px; border: 1px solid var(--color-line); background: var(--color-surface); padding: 0.25rem 0.75rem; font-size: 0.8125rem; color: var(--color-mute); transition: all 0.12s; }
.pille:hover { color: var(--color-ink); }
.pille.an { border-width: 1.5px; border-color: var(--color-ink); background: var(--color-surface2); color: var(--color-ink); font-weight: 500; }
</style>
