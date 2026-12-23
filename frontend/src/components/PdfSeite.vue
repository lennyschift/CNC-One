<script setup>
// Erste Seite einer PDF als kleines Bild (Rüstblatt am Arbeitsgang). Zum Lesen gibt es den DrawingViewer.
import { ref, onMounted, onBeforeUnmount } from 'vue';
import { FileText } from '@lucide/vue';
import { pdfjs } from '../lib/pdf.js';

const props = defineProps({ url: { type: String, required: true } });
const flaeche = ref(null);
const stand = ref('laedt');
let aufgabe = null;
onMounted(async () => {
  try {
    aufgabe = pdfjs.getDocument({ isEvalSupported: false, url: props.url, withCredentials: true });
    const seite = await (await aufgabe.promise).getPage(1);
    const basis = seite.getViewport({ scale: 1 });
    const viewport = seite.getViewport({ scale: Math.min(680 / basis.width, 440 / basis.height) });
    const canvas = flaeche.value;
    if (!canvas) return;
    canvas.width = Math.floor(viewport.width);
    canvas.height = Math.floor(viewport.height);
    await seite.render({ canvas, canvasContext: canvas.getContext('2d'), viewport }).promise;
    stand.value = 'bereit';
  } catch { stand.value = 'fehler'; }
});
onBeforeUnmount(() => aufgabe?.destroy());
</script>

<template>
  <span class="flex items-center justify-center overflow-hidden">
    <canvas v-show="stand === 'bereit'" ref="flaeche" class="max-h-full max-w-full" />
    <span v-if="stand !== 'bereit'" class="flex flex-col items-center gap-2 text-sm text-neutral-600"><FileText :size="40" :stroke-width="1.3" /> {{ stand === 'laedt' ? 'Lädt …' : 'PDF öffnen' }}</span>
  </span>
</template>
