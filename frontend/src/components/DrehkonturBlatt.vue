<script setup>
// Maßblatt der Drehkontur zum Programmieren an der Drehmaschine: alle Punkte mit X (Durchmesser) und Z ab wählbarem
// Nullpunkt, Messen zwischen zwei Punkten, zweite Aufspannung, Drucken, Komplettdatei (.gtc) und DXF für TURN PLUS und Kontur in DIN PLUS.
// Rechnet nur im Browser, gespeichert wird nichts (Rechenweg: lib/drehkontur.js, lib/kontur2d.js).
import { ref, reactive, computed, watch, nextTick } from 'vue';
import { X, Printer, FileDown, Copy, FlipHorizontal2, Crosshair, Maximize2, ShieldCheck, AlertTriangle } from '@lucide/vue';
import { useEventListener, useResizeObserver } from '@vueuse/core';
import { programmKontur, massbild, einpassen, alsDxf, alsDinPlus, auswahl, elementText } from '../lib/kontur2d.js';
import { alsGtc, gtcMasse, gtcName, gtcNameOk } from '../lib/turnplus.js';
import { zahl } from '../lib/format.js';
import { useUi } from '../stores/ui.js';

const props = defineProps({ profil: { type: Object, required: true }, name: { type: String, default: '' } });
const emit = defineEmits(['schliessen']);
const ui = useUi();

const gedreht = ref(false);
const nullArt = ref('rechts'); // 'rechts' | 'links' | 'wert'
const nullWert = ref(0); // Lage des Nullpunkts ab rechtem Ende
const nullWaehlen = ref(false);
const masse = ref('alle'); // 'alle' | 'gewaehlt' | 'keine'
const nummern = ref(true);
const formen = ref(true);
const teil = ref('alles');
const gewaehlt = ref([]); // Punkt-Nummern in der Reihenfolge des Anklickens
const element = ref(0);
const reiter = ref('punkte'); // 'punkte' | 'programm'

const nullZ = computed(() => (nullArt.value === 'links' ? -(props.profil.zMax - props.profil.zMin) : nullArt.value === 'wert' ? Number(nullWert.value) || 0 : 0));
const kontur = computed(() => programmKontur(props.profil, { gedreht: gedreht.value, nullZ: nullZ.value }));
const pr = computed(() => props.profil.pruefung ?? {});
watch(gedreht, () => { gewaehlt.value = []; element.value = 0; nullArt.value = 'rechts'; });

// ---- Bild: Rad = Zoom, ziehen = verschieben
const flaeche = ref(null);
const groesse = ref({ b: 900, h: 600 });
const lage = ref(null);
const passen = () => { if (kontur.value.punkte.length) lage.value = einpassen(kontur.value, groesse.value.b, groesse.value.h); };
let angefasst = false;
useResizeObserver(flaeche, (e) => { const r = e[0].contentRect; groesse.value = { b: r.width, h: r.height }; if (!angefasst || !lage.value) passen(); });
watch(kontur, (n, a) => { if (n.punkte.length !== a?.punkte.length || !angefasst) passen(); else if (lage.value && a?.punkte[0]) lage.value = { ...lage.value, z: lage.value.z + (a.punkte[0].z - n.punkte[0].z) * lage.value.k }; });
const bild = computed(() => (lage.value ? massbild(kontur.value, lage.value, { masse: masse.value, gewaehlt: gewaehlt.value, nummern: nummern.value, formen: formen.value, zahl }) : null));
function rad(e) {
  if (!lage.value) return;
  const r = flaeche.value.getBoundingClientRect(); const x = e.clientX - r.left; const y = e.clientY - r.top;
  const f = Math.exp(-e.deltaY * 0.0015); const l = lage.value;
  const k = Math.min(5000, Math.max(0.02, l.k * f)); const g = k / l.k;
  lage.value = { k, z: x - (x - l.z) * g, y: y - (y - l.y) * g };
  angefasst = true;
}
let zug = null;
function start(e) { if (e.button === 0 || e.button === 1) zug = { x: e.clientX, y: e.clientY, l: { ...lage.value }, weit: false }; }
useEventListener(window, 'pointermove', (e) => {
  if (!zug) return;
  const dx = e.clientX - zug.x; const dy = e.clientY - zug.y;
  if (!zug.weit && Math.hypot(dx, dy) < 4) return;
  zug.weit = true; angefasst = true;
  lage.value = { ...zug.l, z: zug.l.z + dx, y: zug.l.y + dy };
});
let gezogen = false;
useEventListener(window, 'pointerup', () => { gezogen = !!zug?.weit; zug = null; setTimeout(() => { gezogen = false; }, 0); });
useEventListener(window, 'keydown', (e) => { if (e.key === 'Escape') { if (nullWaehlen.value) nullWaehlen.value = false; else emit('schliessen'); } });
function ganz() { angefasst = false; passen(); }

function punktKlick(nr) {
  if (gezogen) return;
  if (nullWaehlen.value) {
    const p = kontur.value.punkte[nr - 1];
    nullWert.value = Math.round((p.z + nullZ.value) * 1e5) / 1e5;
    nullArt.value = 'wert';
    nullWaehlen.value = false;
    return;
  }
  element.value = 0;
  gewaehlt.value = gewaehlt.value.includes(nr) ? gewaehlt.value.filter((x) => x !== nr) : [...gewaehlt.value, nr];
  zeileZeigen(nr);
}
function elementKlick(nr) { if (gezogen || nullWaehlen.value) return; element.value = element.value === nr ? 0 : nr; zeileZeigen(nr); }
const tabelle = ref(null);
async function zeileZeigen(nr) { reiter.value = 'punkte'; await nextTick(); tabelle.value?.querySelector(`[data-nr="${nr}"]`)?.scrollIntoView({ block: 'nearest' }); }

const messung = computed(() => {
  if (gewaehlt.value.length < 2) return null;
  const [a, b] = gewaehlt.value.slice(-2).map((n) => kontur.value.punkte[n - 1]);
  return a && b ? { a, b, dx: Math.abs(b.x - a.x), dz: Math.abs(b.z - a.z), weg: Math.hypot(b.r - a.r, b.z - a.z), winkel: (Math.atan2(Math.abs(b.r - a.r), Math.abs(b.z - a.z)) * 180) / Math.PI } : null;
});
const elementDaten = computed(() => (element.value ? kontur.value.elemente[element.value - 1] : null));
const angenaehert = computed(() => auswahl(kontur.value, teil.value).filter((e) => !e.genau).length);

// ---- Ausgabe
const basisName = computed(() => (props.name || 'Kontur').replace(/\.(step|stp)$/i, '').replace(/[^A-Za-z0-9_-]+/g, '_'));
const programm = computed(() => alsDinPlus(kontur.value, teil.value));
function speichern(inhalt, name) {
  const url = URL.createObjectURL(new Blob([inhalt], { type: 'application/octet-stream' }));
  const a = document.createElement('a'); a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
const TEIL = { alles: '', aussen: '_aussen', innen: '_innen' };
const dxf = () => speichern(alsDxf(kontur.value, teil.value), `${basisName.value}${gedreht.value ? '_S2' : ''}${TEIL[teil.value]}.dxf`);
// Komplettdatei für TURN PLUS: immer die ganze Kontur, dazu eine Vollstange als Rohteil (Vorschlag, änderbar)
const gtc = reactive({ name: '', durchmesser: 0, vorn: 1, hinten: 1 });
const gtcFertig = computed(() => gtcMasse(kontur.value));
watch(() => (kontur.value.punkte.length ? gtcFertig.value.rMax : 0), (r) => { if (r) gtc.durchmesser = Math.ceil(2 * r + 2 - 1e-6); }, { immediate: true });
const gtcLaenge = computed(() => gtcFertig.value.zMax - gtcFertig.value.zMin + (Number(gtc.vorn) || 0) + (Number(gtc.hinten) || 0));
const gtcHinweis = computed(() => {
  if (!gtcName(gtc.name)) return 'Bitte eine Programmnummer eintragen.';
  if (!gtcNameOk(gtc.name)) return 'Programmnummer: höchstens 8 Zeichen, nur Buchstaben und Ziffern.';
  if (!(Number(gtc.durchmesser) >= 2 * gtcFertig.value.rMax - 1e-4)) return `Das Rohteil braucht mindestens ⌀${zahl(2 * gtcFertig.value.rMax, 3)}.`;
  if (Number(gtc.vorn) < 0 || Number(gtc.hinten) < 0) return 'Das Planaufmaß darf nicht negativ sein.';
  return '';
});
function gtcSpeichern() {
  try { speichern(alsGtc(kontur.value, { name: gtc.name, stange: gtc }), `${gtcName(gtc.name)}.gtc`); } catch (e) { ui.toast(e.message, 'warn'); }
}
async function kopieren() { try { await navigator.clipboard.writeText(programm.value); ui.toast('Kontur kopiert', 'ok'); } catch { speichern(programm.value, `${basisName.value}.txt`); } }

const nullText = computed(() => (nullArt.value === 'rechts' ? 'rechte Planfläche' : nullArt.value === 'links' ? 'linke Planfläche' : `${zahl(nullWert.value, 3)} mm ab rechtem Ende`));
const sauber = (t) => String(t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
function drucken() {
  const b = 1040; const h = 560;
  const m = massbild(kontur.value, einpassen(kontur.value, b, h), { masse: masse.value, gewaehlt: gewaehlt.value, nummern: nummern.value, formen: formen.value, zahl });
  const farbe = { exakt: '#111', angenaehert: '#c2410c', hinterschnitt: '#c21616', achse: 'none' };
  const svg = `<svg viewBox="0 0 ${b} ${h}" xmlns="http://www.w3.org/2000/svg" font-family="Arial" font-size="11">
    <defs><pattern id="s" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V7" stroke="#bbb" stroke-width="1"/></pattern></defs>
    <path d="${m.schnitt}" fill="url(#s)"/><path d="${m.schnittUnten}" fill="none" stroke="#999" stroke-width=".8"/>
    ${m.linien.map((l) => `<path d="${l.pfad}" fill="none" stroke="${l.art === 'mitte' ? '#555' : '#aaa'}" stroke-width=".6" ${l.art === 'mitte' ? 'stroke-dasharray="14 3 3 3"' : ''}/>`).join('')}
    ${m.elemente.map((e) => `<path d="${e.pfad}" fill="none" stroke="${farbe[e.art]}" stroke-width="1.6"/>`).join('')}
    ${m.punkte.map((p) => `<circle cx="${p.x}" cy="${p.y}" r="2" fill="#111"/>`).join('')}
    ${m.texte.map((t) => `<text x="${t.x}" y="${t.y}" text-anchor="${t.anker}" ${t.dreh ? `transform="rotate(${t.dreh} ${t.x} ${t.y})"` : ''} fill="${t.art === 'mass' ? '#111' : '#1d4ed8'}" font-size="${t.art === 'mass' ? 11 : 9.5}">${sauber(t.t)}</text>`).join('')}
    <g transform="translate(${m.null.x} ${m.null.y})"><circle r="6" fill="#fff" stroke="#111"/><path d="M0 0L6 0A6 6 0 0 0 0 -6ZM0 0L-6 0A6 6 0 0 0 0 6Z" fill="#111"/></g></svg>`;
  const zeilen = kontur.value.punkte.map((p, i) => { const e = kontur.value.elemente[i]; return `<tr><td>${p.nr}</td><td>${zahl(p.x, 3)}</td><td>${zahl(p.z, 3)}</td><td>${sauber(elementText(e, zahl))}</td></tr>`; }).join('');
  const html = `<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Drehkontur ${sauber(props.name)}</title><style>
    @page{size:A4 landscape;margin:10mm}body{font:11px Arial;margin:0;color:#111}h1{font-size:15px;margin:0 0 2px}p{margin:0 0 4px;color:#444}svg{width:100%;height:auto;max-height:165mm}
    .t{columns:3;column-gap:8mm;break-before:page}table{width:100%;border-collapse:collapse}td,th{border-bottom:1px solid #ccc;padding:2px 5px;text-align:right}td:last-child,th:last-child{text-align:left}tr{break-inside:avoid}</style></head><body>
    <h1>Drehkontur ${sauber(props.name)}${gedreht.value ? ' – 2. Aufspannung' : ''}</h1><p>X als Durchmesser, Z ab ${sauber(nullText.value)}, Maße in mm aus dem 3D-Modell (Nennmaße, ohne Toleranzen).${pr.value.ok ? '' : ' <b>Kontur nicht vollständig geprüft.</b>'}${pr.value.angenaehert ? ' <b>Orange: angenähert, keine Drehfläche.</b>' : ''}</p>
    ${svg}<div class="t"><table><thead><tr><th>Nr.</th><th>X ⌀</th><th>Z</th><th>weiter mit</th></tr></thead><tbody>${zeilen}</tbody></table></div></body></html>`;
  const f = window.open('', '_blank');
  if (!f) { ui.toast('Der Browser hat das Druckfenster blockiert. Bitte Pop-ups für CNC One erlauben.', 'warn'); return; }
  f.document.write(html); f.document.close(); f.focus();
  setTimeout(() => f.print(), 300);
}
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-[60] flex flex-col bg-bg" role="dialog" aria-label="Drehkontur Maße">
      <header class="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-surface px-4 py-2.5 text-xs">
        <div class="min-w-0"><h2 class="text-sm font-semibold">Drehkontur: Maße und Programm</h2><p class="break-all text-mute">{{ name }}</p></div>
        <span v-if="pr.ok && !pr.angenaehert" class="inline-flex items-center gap-1 font-medium text-ok" :title="`${pr.genau} Elemente, ${pr.cad} davon mit den Zahlen aus der STEP-Datei; ${pr.eckenCad} von ${pr.ecken} Ecken liegen auf Kreiskanten des CAD-Modells. Kein Punkt des Modells liegt außerhalb der Kontur.`"><ShieldCheck :size="15" /> Kontur geprüft</span>
        <span v-else class="inline-flex items-center gap-1 font-medium text-warn" title="Orange Abschnitte sind keine Drehflächen (z. B. Sechskant, Fräsung): sie zeigen den Umriss beim Drehen aus dem Netz"><AlertTriangle :size="15" /> {{ pr.ok ? `${pr.angenaehert} Abschnitt${pr.angenaehert === 1 ? '' : 'e'} angenähert (orange)` : 'Kontur bitte prüfen' }}</span>
        <div class="flex items-center gap-1">
          <span class="text-mute">Z0</span>
          <button type="button" class="wahl" :class="nullArt === 'rechts' ? 'an' : ''" @click="nullArt = 'rechts'">rechts</button>
          <button type="button" class="wahl" :class="nullArt === 'links' ? 'an' : ''" @click="nullArt = 'links'">links</button>
          <button type="button" class="wahl" :class="nullWaehlen ? 'an' : ''" title="Einen Punkt der Kontur als Z0 anklicken" @click="nullWaehlen = !nullWaehlen"><Crosshair :size="13" /> {{ nullWaehlen ? 'Punkt anklicken …' : 'Punkt' }}</button>
          <label v-if="nullArt === 'wert'" class="flex items-center gap-1" title="Lage des Nullpunkts ab dem rechten Ende, nach links negativ"><input v-model.number="nullWert" type="number" step="0.1" class="field !w-24 !py-1 text-right tnum" /> mm</label>
        </div>
        <button type="button" class="wahl" :class="gedreht ? 'an' : ''" title="Teil umgedreht: die linke Seite liegt rechts" @click="gedreht = !gedreht"><FlipHorizontal2 :size="14" /> 2. Aufspannung</button>
        <div class="flex items-center gap-1"><span class="text-mute">Maße</span>
          <button v-for="(t, k) in { alle: 'alle', gewaehlt: 'nur angeklickte', keine: 'keine' }" :key="k" type="button" class="wahl" :class="masse === k ? 'an' : ''" @click="masse = k">{{ t }}</button></div>
        <label class="flex cursor-pointer items-center gap-1"><input v-model="nummern" type="checkbox" class="accent-[var(--accent)]" /> Nummern</label>
        <label class="flex cursor-pointer items-center gap-1"><input v-model="formen" type="checkbox" class="accent-[var(--accent)]" /> Radien, Winkel</label>
        <span class="ml-auto flex items-center gap-2">
          <button type="button" class="btn !py-1.5 text-xs" @click="drucken"><Printer :size="14" /> Drucken</button>
          <button type="button" class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" title="Schließen (Esc)" @click="emit('schliessen')"><X :size="18" /></button>
        </span>
      </header>
      <div class="flex min-h-0 flex-1 flex-col lg:flex-row">
        <div ref="flaeche" class="blatt relative min-h-[40vh] min-w-0 flex-1 overflow-hidden" :class="nullWaehlen ? 'cursor-crosshair' : 'cursor-grab active:cursor-grabbing'" @wheel.prevent="rad" @pointerdown="start">
          <svg v-if="bild" class="absolute inset-0 h-full w-full select-none">
            <defs><pattern id="dk-schraffur" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V7" stroke="var(--line)" stroke-width="1.2" /></pattern></defs>
            <path :d="bild.schnitt" fill="url(#dk-schraffur)" /><path :d="bild.schnittUnten" fill="none" stroke="var(--line)" />
            <path v-for="(l, i) in bild.linien" :key="i" :d="l.pfad" fill="none" :class="l.art" />
            <g v-for="e in bild.elemente" :key="e.nr">
              <path :d="e.pfad" fill="none" :class="['kontur', e.art, element === e.nr ? 'gewaehlt' : '']" />
              <path :d="e.pfad" fill="none" stroke="transparent" stroke-width="11" class="cursor-pointer" @click="elementKlick(e.nr)" />
            </g>
            <g :transform="`translate(${bild.null.x} ${bild.null.y})`" class="nullpunkt"><circle r="7" /><path d="M0 0L7 0A7 7 0 0 0 0 -7ZM0 0L-7 0A7 7 0 0 0 0 7Z" /></g>
            <text v-for="(t, i) in bild.texte" :key="`t${i}`" :x="t.x" :y="t.y" :text-anchor="t.anker" :transform="t.dreh ? `rotate(${t.dreh} ${t.x} ${t.y})` : undefined" :class="[t.art, t.punkt && gewaehlt.includes(t.punkt) ? 'gewaehlt' : '']">{{ t.t }}</text>
            <g v-for="p in bild.punkte" :key="`p${p.nr}`" class="cursor-pointer" @click="punktKlick(p.nr)">
              <circle :cx="p.x" :cy="p.y" r="9" fill="transparent" /><circle :cx="p.x" :cy="p.y" :r="gewaehlt.includes(p.nr) ? 5 : 3.2" :class="['punkt', p.angenaehert ? 'angenaehert' : '', gewaehlt.includes(p.nr) ? 'gewaehlt' : '']" />
              <title>{{ `Punkt ${p.nr}: X ${zahl(kontur.punkte[p.nr - 1].x, 3)} · Z ${zahl(kontur.punkte[p.nr - 1].z, 3)}` }}</title>
            </g>
          </svg>
          <button type="button" class="btn absolute left-3 top-3 !py-1 text-xs" title="Ganze Kontur zeigen" @click="ganz"><Maximize2 :size="13" /> Einpassen</button>
          <div v-if="messung || elementDaten" class="absolute bottom-3 left-3 rounded-xl border border-line bg-surface px-3 py-2 text-xs shadow-lg tnum">
            <template v-if="elementDaten">
              <div class="font-semibold">Punkt {{ elementDaten.von }} → {{ elementDaten.bis }}: {{ elementText(elementDaten, zahl) }}</div>
              <div v-if="elementDaten.art === 'Bogen'" class="text-mute">Mitte X {{ zahl(2 * elementDaten.mr, 3) }} · Z {{ zahl(elementDaten.mz, 3) }} · I {{ zahl(elementDaten.i, 3) }} · K {{ zahl(elementDaten.k, 3) }}</div>
              <div v-else class="text-mute">ΔX {{ zahl(Math.abs(2 * elementDaten.dr), 3) }} (⌀) · ΔZ {{ zahl(Math.abs(elementDaten.dz), 3) }}</div>
            </template>
            <template v-else>
              <div class="font-semibold">Punkt {{ messung.a.nr }} → {{ messung.b.nr }}</div>
              <div>ΔX {{ zahl(messung.dx, 3) }} (⌀) · ΔZ {{ zahl(messung.dz, 3) }}</div>
              <div class="text-mute">direkt {{ zahl(messung.weg, 3) }} · {{ zahl(messung.winkel, 3) }}° zur Achse</div>
            </template>
            <button type="button" class="mt-1 text-accent hover:underline" @click="gewaehlt = []; element = 0">Auswahl löschen</button>
          </div>
        </div>
        <aside class="flex min-h-0 w-full flex-col border-l border-line bg-surface text-xs lg:w-[390px]">
          <div class="flex gap-1 border-b border-line p-2"><button type="button" class="wahl flex-1 justify-center" :class="reiter === 'punkte' ? 'an' : ''" @click="reiter = 'punkte'">Punkte</button><button type="button" class="wahl flex-1 justify-center" :class="reiter === 'programm' ? 'an' : ''" @click="reiter = 'programm'">Für die Steuerung</button></div>
          <div v-if="reiter === 'punkte'" ref="tabelle" class="min-h-0 flex-1 overflow-auto">
            <table class="w-full tnum">
              <thead class="sticky top-0 bg-surface2 text-mute"><tr><th class="px-2 py-1.5 text-right">Nr.</th><th class="px-2 text-right">X ⌀</th><th class="px-2 text-right">Z</th><th class="px-2 text-left">weiter mit</th></tr></thead>
              <tbody>
                <tr v-for="(p, i) in kontur.punkte" :key="p.nr" :data-nr="p.nr" class="cursor-pointer border-t border-line hover:bg-surface2" :class="gewaehlt.includes(p.nr) || element === p.nr ? 'bg-accent-soft' : ''" @click="punktKlick(p.nr)">
                  <td class="px-2 py-1 text-right text-mute">{{ p.nr }}</td><td class="px-2 text-right font-medium">{{ zahl(p.x, 3) }}</td><td class="px-2 text-right font-medium">{{ zahl(p.z, 3) }}</td>
                  <td class="px-2" :class="kontur.elemente[i].genau ? '' : 'text-[#d97706]'">{{ elementText(kontur.elemente[i], zahl) }}<span v-if="kontur.elemente[i].verdeckt" class="text-[#ef2b2b]"> · Hinterschnitt</span></td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-3">
            <div class="flex items-center gap-1"><span class="text-mute">Kontur</span><button v-for="(t, k) in { alles: 'ganz', aussen: 'nur außen', innen: 'nur innen' }" :key="k" type="button" class="wahl" :class="teil === k ? 'an' : ''" @click="teil = k">{{ t }}</button></div>
            <p v-if="angenaehert || !pr.ok" class="flex items-start gap-1.5 text-warn"><AlertTriangle :size="14" class="mt-0.5 shrink-0" /> {{ pr.ok ? 'Enthält angenäherte Abschnitte (z. B. Sechskant). Bitte vor dem Drehen selbst festlegen.' : 'Die Kontur ließ sich nicht vollständig prüfen. Nicht ungeprüft verwenden.' }}</p>
            <div class="rounded-xl border border-line p-3">
              <p class="font-semibold">TURN PLUS (.gtc)</p>
              <p class="mt-0.5 text-mute">Fertigteil und Rohteil für den CNC PILOT 3190, ohne Arbeitsgänge: die planst du in TURN PLUS. Immer die ganze Kontur, Z0 und Aufspannung wie im Bild.</p>
              <div class="mt-2 grid grid-cols-2 gap-2">
                <label class="col-span-2 block"><span class="mb-0.5 block text-mute">Programmnummer (Dateiname an der Maschine)</span><input v-model="gtc.name" maxlength="8" class="field !py-1 tnum" placeholder="z. B. 88" @keydown.enter="gtcHinweis || !kontur.punkte.length ? null : gtcSpeichern()" /></label>
                <label class="col-span-2 block"><span class="mb-0.5 block text-mute">Rohteil Vollstange ⌀ (mm)</span><input v-model.number="gtc.durchmesser" type="number" step="1" min="0" class="field !py-1 tnum" /></label>
                <label class="block"><span class="mb-0.5 block text-mute">Planaufmaß rechts</span><input v-model.number="gtc.vorn" type="number" step="0.5" min="0" class="field !py-1 tnum" /></label>
                <label class="block"><span class="mb-0.5 block text-mute">Planaufmaß links</span><input v-model.number="gtc.hinten" type="number" step="0.5" min="0" class="field !py-1 tnum" /></label>
              </div>
              <p class="mt-1.5 tnum text-mute">Rohteillänge {{ zahl(gtcLaenge, 3) }} mm</p>
              <button type="button" class="btn btn-primary mt-2 !py-1.5 text-xs" :disabled="!!gtcHinweis || !kontur.punkte.length" :title="gtcHinweis" @click="gtcSpeichern"><FileDown :size="14" /> GTC speichern</button>
              <p v-if="gtcHinweis" class="mt-1.5 text-mute">{{ gtcHinweis }}</p>
              <p class="mt-2 flex items-start gap-1.5 text-warn"><AlertTriangle :size="14" class="mt-0.5 shrink-0" /> <span>Noch nicht an der Maschine erprobt: Kontur in TURN PLUS erst ansehen. Als Werkstoff steht immer „St 37-k“ in der Datei, bitte vor dem Arbeitsplan umstellen, sonst passen die Schnittwerte nicht.</span></p>
            </div>
            <div class="rounded-xl border border-line p-3">
              <p class="font-semibold">DXF für TURN PLUS</p>
              <p class="mt-0.5 text-mute">Linien und Bögen auf der Ebene KONTUR, Maßstab 1:1, über der Drehmitte. Die Steuerung braucht dafür die Option DXF-Import.</p>
              <button type="button" class="btn btn-primary mt-2 !py-1.5 text-xs" :disabled="!auswahl(kontur, teil).length" @click="dxf"><FileDown :size="14" /> DXF speichern</button>
            </div>
            <div class="flex min-h-0 flex-col rounded-xl border border-line p-3">
              <div class="flex items-start justify-between gap-2"><div><p class="font-semibold">Kontur in DIN PLUS</p><p class="mt-0.5 text-mute">Für den Abschnitt FERTIGTEIL. X als Durchmesser, I/K vom Bogenanfang zur Mitte. Noch nicht an der Maschine geprüft: erst in der Simulation ansehen.</p></div>
                <button type="button" class="btn shrink-0 !py-1 text-xs" @click="kopieren"><Copy :size="13" /> Kopieren</button></div>
              <pre class="mt-2 select-text overflow-auto rounded-lg bg-surface2 p-2 text-[11px] leading-relaxed">{{ programm || 'Keine Kontur in dieser Auswahl' }}</pre>
            </div>
            <p class="text-mute">Alle Maße sind Nennmaße aus dem 3D-Modell. Toleranzen und Passungen stehen in der Zeichnung.</p>
          </div>
        </aside>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.wahl { display: inline-flex; align-items: center; gap: 0.3rem; white-space: nowrap; border-radius: 0.55rem; padding: 0.3rem 0.6rem; color: var(--mute); }
.wahl:hover { background: var(--surface-2); color: var(--ink); }
.wahl.an { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
.blatt { background: var(--surface); touch-action: none; }
.mitte { stroke: var(--mute); stroke-dasharray: 14 3 3 3; stroke-width: 0.8; }
.hilf { stroke: var(--mute); stroke-width: 0.6; opacity: 0.55; }
.kontur { stroke-width: 2.2; pointer-events: none; }
.kontur.exakt { stroke: #16a34a; }
.kontur.angenaehert { stroke: #f59e0b; }
.kontur.hinterschnitt { stroke: #ef2b2b; }
.kontur.achse { stroke: none; }
.kontur.gewaehlt { stroke: #2563eb; stroke-width: 4; }
.punkt { fill: #0f8a07; stroke: var(--surface); stroke-width: 1; }
.punkt.angenaehert { fill: #d97706; }
.punkt.gewaehlt { fill: #2563eb; }
.nullpunkt circle { fill: var(--surface); stroke: var(--ink); }
.nullpunkt path { fill: var(--ink); }
text { pointer-events: none; font-variant-numeric: tabular-nums; }
text.mass { fill: var(--ink); font-size: 11.5px; }
text.mass.gewaehlt { fill: #2563eb; font-weight: 700; }
text.form { fill: #2563eb; font-size: 10.5px; }
text.nr { fill: var(--mute); font-size: 10px; }
</style>
