<script setup>
// 3D-Ansicht zum Revisionsvergleich: das neue Modell grau, geänderte Flächen grün (neu) und rot (alt, an derselben Stelle,
// halb durchsichtig); nur am Rand berührte Nachbarflächen blass. Drehen, verschieben, zoomen wie in der 3D-Ansicht.
// Ein Klick in der Liste (fokus) dreht die Ansicht auf die Stelle.
import { ref, onMounted, onBeforeUnmount, watch } from 'vue';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { useResizeObserver } from '@vueuse/core';
import { modellGruppe, kameraAusrichten, lichter, flaecheHervorheben } from '../lib/modell3d.js';

const props = defineProps({
  netze: { type: Object, required: true }, // { alt, neu } aus dem Worker
  ergebnis: { type: Object, required: true },
  altZeigen: { type: Boolean, default: false },
  fokus: { type: Object, default: null }, // geänderte Fläche aus der Liste
});
const box = ref(null);
let renderer, szene, kamera, steuerung, modell, altGruppe, rahmen = 0;
const reste = [];

function flaechenDreiecke(netz, nr) {
  const f = netz.flaechen?.[nr];
  if (!f) return [];
  const l = [];
  for (let t = f[0]; t <= f[1]; t++) l.push(t);
  return l;
}

function hervorheben(netze, liste, farbe, deckkraft, versatz) {
  const g = new THREE.Group();
  for (const x of liste) {
    const netz = netze[x.netz];
    if (!netz) continue;
    const dreiecke = x.nr >= 0 ? flaechenDreiecke(netz, x.nr) : [];
    if (!dreiecke.length) continue;
    const m = flaecheHervorheben(netz, dreiecke, farbe, x.rand ? deckkraft * 0.35 : deckkraft);
    if (versatz) m.position.set(...versatz);
    g.add(m);
    reste.push(m);
  }
  return g;
}

function aufbauen() {
  const w = box.value.clientWidth || 600;
  const h = box.value.clientHeight || 400;
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(w, h);
  box.value.appendChild(renderer.domElement);
  szene = new THREE.Scene();
  lichter(szene);
  kamera = new THREE.PerspectiveCamera(35, w / h, 0.1, 1e6);
  steuerung = new OrbitControls(kamera, renderer.domElement);
  steuerung.enableDamping = true;
  modell = modellGruppe(props.netze.neu, { farbe: '#c9d1d9' });
  szene.add(modell.gruppe);
  // geänderte Flächen in CAD-Koordinaten in die (gedrehte) Modellgruppe hängen
  const v = props.ergebnis.verschoben;
  modell.gruppe.add(hervorheben(props.netze.neu, props.ergebnis.geaendert.neu, 0x16a34a, 0.75));
  modell.gruppe.add(hervorheben(props.netze.alt, props.ergebnis.geaendert.alt, 0xdc2626, 0.6, v));
  altGruppe = modellGruppe(props.netze.alt, { farbe: '#dc2626' });
  altGruppe.gruppe.traverse((o) => { if (o.material) { o.material.transparent = true; o.material.opacity = 0.18; o.material.depthWrite = false; } });
  // das alte Modell in CAD-Koordinaten des neuen (anderer Nullpunkt herausgerechnet)
  altGruppe.gruppe.rotation.set(0, 0, 0);
  if (v) altGruppe.gruppe.position.set(...v);
  altGruppe.gruppe.visible = props.altZeigen;
  modell.gruppe.add(altGruppe.gruppe);
  kameraAusrichten(kamera, steuerung.target, modell.gruppe, [1, 0.8, 1.2]);
  const schleife = () => { rahmen = requestAnimationFrame(schleife); steuerung.update(); renderer.render(szene, kamera); };
  schleife();
}

watch(() => props.altZeigen, (v) => { if (altGruppe) altGruppe.gruppe.visible = v; });
watch(() => props.fokus, (f) => {
  if (!f?.stelle || !modell) return;
  const p = new THREE.Vector3(...f.stelle).applyMatrix4(modell.gruppe.matrixWorld);
  const r = new THREE.Box3().setFromObject(modell.gruppe).getBoundingSphere(new THREE.Sphere()).radius;
  const richtung = kamera.position.clone().sub(steuerung.target).normalize();
  steuerung.target.copy(p);
  kamera.position.copy(p).addScaledVector(richtung, r * 0.9);
});

useResizeObserver(box, () => {
  if (!renderer) return;
  const w = box.value.clientWidth;
  const h = box.value.clientHeight;
  renderer.setSize(w, h);
  kamera.aspect = w / h;
  kamera.updateProjectionMatrix();
});
onMounted(aufbauen);
onBeforeUnmount(() => {
  cancelAnimationFrame(rahmen);
  reste.forEach((m) => m.userData.entsorgen?.());
  modell?.entsorgen();
  altGruppe?.entsorgen();
  steuerung?.dispose();
  renderer?.dispose();
  renderer?.domElement.remove();
});
</script>

<template>
  <div ref="box" class="relative h-full w-full overflow-hidden rounded-xl bg-surface2/60" />
</template>
