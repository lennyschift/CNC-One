<script setup>
// Stammdaten Behandlungen als Baum: Behandlung (Eloxieren, Hartcoatieren, Härten …) → Eigenschaften (Farbe, Schichtdicke,
// Härte …) → Werte. Einmal anlegen; im Arbeitsplan (Workbench, Bauteil, Fertigung) stehen die Werte dann als Auswahl,
// eigene Eingaben bleiben möglich. Lieferanten wählen aus denselben Behandlungen, was sie können. Jede Behandlung ist
// ein Fremdvergabe-Arbeitsgang.
import { ref, computed } from 'vue';
import { Paintbrush, Plus, Search, Trash2 } from '@lucide/vue';
import StammNav from '../components/StammNav.vue';
import EigenschaftenEditor from '../components/EigenschaftenEditor.vue';
import { useStamm } from '../stores/stamm.js';

const stamm = useStamm();
const suche = ref('');
const arten = computed(() => {
  const q = suche.value.trim().toLowerCase();
  return stamm.arten.filter((a) => a.typ === 'fremd' && !a.serie && (!q || a.name.toLowerCase().includes(q) || (a.schreibweisen ?? []).some((s) => s.toLowerCase().includes(q))))
    .sort((x, y) => x.name.localeCompare(y.name, 'de'));
});
const neu = ref('');
async function anlegen() { if (await stamm.artHinzu(neu.value, 'fremd')) neu.value = ''; }
async function loeschen(a) { if (confirm(`Behandlung „${a.name}“ löschen?`)) await stamm.artLoeschen(a.id); }
</script>

<template>
  <div class="mx-auto max-w-[1100px]">
    <StammNav />
    <div class="mb-4 flex flex-wrap items-end gap-3">
      <p class="mr-auto max-w-[600px] text-sm text-mute">Jede Behandlung mit ihren Eigenschaften und Werten, z. B. Eloxieren → Farbe (natur, schwarz) und Schichtdicke (10 µm, 20 µm), Härten → Härte (58-62 HRC). Einmal anlegen: im Arbeitsplan, in der Fertigung und bei den Lieferanten steht es dann zur Auswahl.</p>
      <label class="relative">
        <Search :size="15" class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
        <input v-model="suche" class="field !w-48 !pl-9" placeholder="Behandlung suchen …" />
      </label>
      <form class="flex gap-2" @submit.prevent="anlegen">
        <input v-model="neu" class="field !w-56" placeholder="Neue Behandlung, z. B. Strahlen" />
        <button class="btn btn-primary" type="submit" :disabled="!neu.trim()"><Plus :size="15" /> Anlegen</button>
      </form>
    </div>
    <div class="grid items-start gap-3 md:grid-cols-2 xl:grid-cols-3">
      <section v-for="a in arten" :key="a.id" class="card group p-4">
        <h3 class="mb-3 flex items-center gap-2 text-sm font-semibold">
          <Paintbrush :size="16" class="shrink-0 text-accent" />
          <input v-model="a.name" class="min-w-0 flex-1 bg-transparent outline-none" title="Name der Behandlung" @change="stamm.artSpeichern(a)" />
          <button class="text-mute opacity-0 transition hover:text-accent group-hover:opacity-100" title="Behandlung löschen" @click="loeschen(a)"><Trash2 :size="14" /></button>
        </h3>
        <EigenschaftenEditor :art="a" @aendern="stamm.artSpeichern(a)" />
      </section>
    </div>
    <p v-if="!arten.length" class="py-10 text-center text-sm text-mute">{{ suche ? 'Keine Behandlung gefunden.' : 'Noch keine Behandlungen. Oben anlegen.' }}</p>
  </div>
</template>
