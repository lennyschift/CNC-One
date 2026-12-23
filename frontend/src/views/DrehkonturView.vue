<script setup>
// Drehkontur aus einer STEP-Datei vom Computer: ohne Bauteil, Angebot oder Fertigung. Die Datei bleibt im Browser.
import { ref, defineAsyncComponent, onBeforeUnmount } from 'vue';
import { FileUp, Disc } from '@lucide/vue';
import { useUi } from '../stores/ui.js';

const ModelViewer = defineAsyncComponent(() => import('../components/ModelViewer.vue'));
const ui = useUi();
const datei = ref(null); // { url, name }
const drueber = ref(false);
function nehmen(liste) {
  const f = [...(liste ?? [])].find((x) => /\.(step|stp)$/i.test(x.name));
  if (!f) { ui.toast('Bitte eine STEP-Datei (.step oder .stp) wählen', 'warn'); return; }
  if (datei.value) URL.revokeObjectURL(datei.value.url);
  datei.value = { url: URL.createObjectURL(f), name: f.name };
}
onBeforeUnmount(() => { if (datei.value) URL.revokeObjectURL(datei.value.url); });
</script>

<template>
  <div class="flex h-full min-h-[560px] flex-col gap-4" @dragover.prevent="drueber = true" @dragleave.self="drueber = false" @drop.prevent="drueber = false; nehmen($event.dataTransfer.files)">
    <div class="flex flex-wrap items-center gap-3">
      <div class="min-w-0"><h1 class="text-xl font-semibold">Drehkontur</h1><p class="text-sm text-mute">Kontur eines Drehteils mit allen Maßen (X als Durchmesser, Z) und Ausgabe für die Steuerung. Es wird nichts angelegt oder gespeichert.</p></div>
      <label v-if="datei" class="btn ml-auto cursor-pointer"><FileUp :size="15" /> Andere Datei<input type="file" accept=".step,.stp" class="hidden" @change="nehmen($event.target.files); $event.target.value = ''" /></label>
    </div>
    <div v-if="datei" class="min-h-0 flex-1"><ModelViewer :key="datei.url" :url="datei.url" :name="datei.name" nur-ansehen kontur-start /></div>
    <label v-else class="grid min-h-0 flex-1 cursor-pointer place-items-center rounded-2xl border-2 border-dashed p-10 text-center" :class="drueber ? 'border-accent bg-accent-soft' : 'border-line hover:border-accent/50'">
      <span><Disc :size="34" class="mx-auto text-accent" /><span class="mt-3 block font-medium">STEP-Datei hierher ziehen oder klicken</span><span class="mt-1 block text-sm text-mute">Bei angelegten Bauteilen geht es direkt im 3D-Modell: Knopf „Drehkontur“, dann „Maße und Programm“.</span></span>
      <input type="file" accept=".step,.stp" class="hidden" @change="nehmen($event.target.files); $event.target.value = ''" />
    </label>
  </div>
</template>
