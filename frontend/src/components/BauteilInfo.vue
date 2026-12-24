<script setup>
// Leiste mit Teilenummer, Zeichnungsnummer, Bezeichnung, Stückzahl und Material über einer groß gezeigten Zeichnung oder
// einem 3D-Modell. Bricht um statt zu kürzen, die Werte lassen sich markieren und kopieren.
defineProps({ info: { type: Array, required: true } }); // aus lib/bauteilInfo.js
</script>

<template>
  <dl class="flex flex-wrap items-baseline gap-x-6 gap-y-1 text-sm">
    <div v-for="x in info" :key="x.label" class="flex items-baseline gap-1.5">
      <dt class="shrink-0 text-xs text-mute">{{ x.label }}</dt>
      <dd class="select-text font-semibold [overflow-wrap:anywhere]">{{ x.wert }}</dd>
    </div>
  </dl>
</template>
