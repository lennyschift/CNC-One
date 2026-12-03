<script setup>
// Zeichnet ein Auswertungsergebnis ({ x, reihen, geld, einheit, wertLabel, summe }) als Säulen, Balken, Linie, Fläche,
// Ring, große Zahl oder Tabelle. Passt sich der Fenstergröße an. Farben: geprüfte Palette (8 Reihen, feste Reihenfolge,
// Hell/Dunkel je eigene Stufen); da einige helle Farben unter 3:1 Kontrast liegen, gibt es immer Legende, Hinweis beim
// Überfahren und die Tabellenansicht.
import { ref, computed, onMounted, onBeforeUnmount } from 'vue';
import { achse, stapeln, wertebereich, ring, ringPfad, saeulenPfad, balkenPfad, wertText, beschriftungsSchritt } from '../../lib/diagramm.js';

const props = defineProps({
  daten: { type: Object, required: true },
  darstellung: { type: String, default: 'saeulen' },
  gestapelt: { type: Boolean, default: true },
});

const box = ref(null);
const groesse = ref({ w: 400, h: 220 });
let beob = null;
onMounted(() => {
  beob = new ResizeObserver(([e]) => { groesse.value = { w: Math.max(120, e.contentRect.width), h: Math.max(80, e.contentRect.height) }; });
  beob.observe(box.value);
});
onBeforeUnmount(() => beob?.disconnect());

const farbe = (i) => `var(--s${(i % 8) + 1})`;
const fmt = (v, kurz = false) => wertText(v, { geld: props.daten.geld, einheit: props.daten.einheit, kurz });
const x = computed(() => props.daten.x ?? []);
const reihen = computed(() => props.daten.reihen ?? []);
const mehrere = computed(() => reihen.value.length > 1);
const leer = computed(() => !x.value.length || reihen.value.every((r) => r.werte.every((w) => !w)));
const gestapelt = computed(() => props.gestapelt && mehrere.value);

// ---- Ring: Segmente aus der ersten Reihe (bei Aufteilung: Summe je x), höchstens 8 (Rest „Sonstige“)
const ringDaten = computed(() => {
  let teile = x.value.map((a, i) => ({ label: a.label, wert: reihen.value.reduce((s, r) => s + (Number(r.werte[i]) || 0), 0) }));
  teile.sort((a, b) => b.wert - a.wert);
  if (teile.length > 8) {
    const rest = teile.slice(7).reduce((s, t) => s + t.wert, 0);
    teile = [...teile.slice(0, 7), { label: `Sonstige (${teile.length - 7})`, wert: rest }];
  }
  const segs = ring(teile.map((t) => t.wert));
  return { teile, segs, summe: teile.reduce((s, t) => s + Math.max(0, t.wert), 0) };
});

// ---- Achsen und Zeichenfläche
const L = computed(() => (props.darstellung === 'balken' ? Math.min(groesse.value.w * 0.4, Math.max(60, ...x.value.map((a) => a.label.length * 6.4 + 8))) : 56));
const R = 10;
const T = 8;
const B = computed(() => (props.darstellung === 'balken' ? 20 : 22));
const pw = computed(() => groesse.value.w - L.value - R);
const ph = computed(() => groesse.value.h - T - B.value);
const bereich = computed(() => wertebereich(reihen.value, gestapelt.value && ['saeulen', 'balken', 'flaeche'].includes(props.darstellung)));
const ax = computed(() => achse(bereich.value[0], bereich.value[1], props.darstellung === 'balken' ? Math.max(2, Math.floor(pw.value / 90)) : Math.max(2, Math.floor(ph.value / 40))));
const yWert = (v) => T + ph.value - ((v - ax.value.min) / (ax.value.max - ax.value.min)) * ph.value; // senkrechte Achse
const xWert = (v) => L.value + ((v - ax.value.min) / (ax.value.max - ax.value.min)) * pw.value; // waagrechte Achse (Balken)
const band = computed(() => pw.value / Math.max(1, x.value.length));
const bandH = computed(() => ph.value / Math.max(1, x.value.length));
const xMitte = (i) => L.value + band.value * (i + 0.5);
const schritt = computed(() => beschriftungsSchritt(x.value.length, pw.value, props.darstellung === 'saeulen' ? 52 : 60));

// Säulen: gestapelt oder nebeneinander; 2 px Abstand zwischen Säulen und Segmenten
const saeulen = computed(() => {
  if (props.darstellung !== 'saeulen') return [];
  const luecke = Math.min(band.value * 0.3, 14);
  const breiteGruppe = Math.max(2, band.value - luecke);
  const out = [];
  if (gestapelt.value || !mehrere.value) {
    const st = stapeln(reihen.value);
    st.forEach((segs, i) => segs.forEach((s, k) => {
      const oben = k === segs.length - 1 || segs.slice(k + 1).every((z) => !z.wert || Math.sign(z.wert) !== Math.sign(s.wert));
      // Grundlinie = Seite zur Null, Datenende = Seite weg von der Null (dort die Rundung)
      const basis = yWert(s.wert >= 0 ? s.von : s.bis);
      const ende = yWert(s.wert >= 0 ? s.bis : s.von);
      const d = saeulenPfad(L.value + band.value * i + luecke / 2, basis, ende, breiteGruppe, oben ? 4 : 0);
      if (d) out.push({ d, farbe: farbe(s.reihe), i, k, abstand: k > 0 });
    }));
  } else {
    const n = reihen.value.length;
    const w = Math.max(1.5, (breiteGruppe - (n - 1) * 2) / n);
    reihen.value.forEach((r, k) => r.werte.forEach((v, i) => {
      const d = saeulenPfad(L.value + band.value * i + luecke / 2 + k * (w + 2), yWert(0), yWert(v), w);
      if (d) out.push({ d, farbe: farbe(k), i, k });
    }));
  }
  return out;
});
// Balken quer (für Merkmale wie Kunde): nebeneinander gestapelt nach rechts
const balken = computed(() => {
  if (props.darstellung !== 'balken') return [];
  const luecke = Math.min(bandH.value * 0.3, 10);
  const hoehe = Math.max(2, bandH.value - luecke);
  const out = [];
  if (gestapelt.value || !mehrere.value) {
    stapeln(reihen.value).forEach((segs, i) => segs.forEach((s, k) => {
      const aussen = k === segs.length - 1 || segs.slice(k + 1).every((z) => !z.wert || Math.sign(z.wert) !== Math.sign(s.wert));
      const basis = xWert(s.wert >= 0 ? s.von : s.bis);
      const ende = xWert(s.wert >= 0 ? s.bis : s.von);
      const d = balkenPfad(basis, ende, T + bandH.value * i + luecke / 2, hoehe, aussen ? 4 : 0);
      if (d) out.push({ d, farbe: farbe(s.reihe), i, k });
    }));
  } else {
    const n = reihen.value.length;
    const h = Math.max(1.5, (hoehe - (n - 1) * 2) / n);
    reihen.value.forEach((r, k) => r.werte.forEach((v, i) => {
      const d = balkenPfad(xWert(0), xWert(v), T + bandH.value * i + luecke / 2 + k * (h + 2), h);
      if (d) out.push({ d, farbe: farbe(k), i, k });
    }));
  }
  return out;
});
// Linie und Fläche (Fläche gestapelt, wenn mehrere Reihen und gestapelt)
const linien = computed(() => {
  if (!['linie', 'flaeche'].includes(props.darstellung)) return [];
  const st = props.darstellung === 'flaeche' && gestapelt.value ? stapeln(reihen.value) : null;
  return reihen.value.map((r, k) => {
    const pts = r.werte.map((v, i) => [xMitte(i), yWert(st ? st[i][k].bis : v)]);
    const unten = r.werte.map((v, i) => [xMitte(i), yWert(st ? st[i][k].von : 0)]);
    const d = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' ');
    const flaeche = `${d} ${[...unten].reverse().map((p) => `L${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' ')} Z`;
    return { k, d, flaeche, pts };
  });
});

// ---- Überfahren: Index des nächsten x
const hover = ref(null);
const zeiger = ref({ x: 0, y: 0 });
function bewegen(e) {
  const r = box.value.getBoundingClientRect();
  const px = e.clientX - r.left;
  const py = e.clientY - r.top;
  zeiger.value = { x: px, y: py };
  if (props.darstellung === 'balken') {
    const i = Math.floor((py - T) / bandH.value);
    hover.value = i >= 0 && i < x.value.length && px >= L.value ? i : null;
  } else {
    const i = Math.floor((px - L.value) / band.value);
    hover.value = i >= 0 && i < x.value.length && py >= T && py <= T + ph.value + 4 ? i : null;
  }
}
const hinweis = computed(() => {
  if (hover.value === null) return null;
  const i = hover.value;
  const zeilen = reihen.value.map((r, k) => ({ name: r.name, wert: r.werte[i], farbe: farbe(k) })).filter((z) => mehrere.value ? z.wert : true);
  const summe = reihen.value.reduce((s, r) => s + (Number(r.werte[i]) || 0), 0);
  return { titel: x.value[i].label, zeilen, summe: mehrere.value ? summe : null };
});
const hinweisStil = computed(() => {
  const links = zeiger.value.x > groesse.value.w / 2;
  return { top: `${Math.min(zeiger.value.y + 12, groesse.value.h - 40)}px`, ...(links ? { right: `${groesse.value.w - zeiger.value.x + 12}px` } : { left: `${zeiger.value.x + 12}px` }) };
});
// Ring: Überfahren eines Segments
const ringHover = ref(null);
const ringMass = computed(() => {
  const r = Math.max(20, Math.min(groesse.value.w * (groesse.value.w > 360 ? 0.5 : 1), groesse.value.h) / 2 - 6);
  return { cx: r + 4, cy: groesse.value.h / 2, r, ri: r * 0.62 };
});
// Große Zahl: Verlauf der Summen als kleine Linie
const verlauf = computed(() => {
  const s = x.value.map((_a, i) => reihen.value.reduce((t, r) => t + (Number(r.werte[i]) || 0), 0));
  if (s.length < 2) return '';
  const max = Math.max(...s, 0);
  const min = Math.min(...s, 0);
  const w = groesse.value.w;
  const h = Math.min(60, groesse.value.h * 0.35);
  return s.map((v, i) => `${i ? 'L' : 'M'}${((i / (s.length - 1)) * w).toFixed(1)} ${(h - ((v - min) / (max - min || 1)) * (h - 4) - 2).toFixed(1)}`).join(' ');
});
const gesamt = computed(() => props.daten.summe ?? reihen.value.reduce((s, r) => s + r.werte.reduce((a, b) => a + (Number(b) || 0), 0), 0));
</script>

<template>
  <div class="diagramm flex h-full min-h-0 flex-col">
    <!-- Legende (ab zwei Reihen; Ring: Segmente) -->
    <div v-if="mehrere && !['ring', 'zahl', 'tabelle'].includes(darstellung)" class="mb-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-mute">
      <span v-for="(r, k) in reihen" :key="r.name" class="inline-flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-sm" :style="{ background: farbe(k) }" />{{ r.name }}</span>
    </div>

    <div ref="box" class="relative min-h-0 flex-1" @pointermove="bewegen" @pointerleave="hover = null; ringHover = null">
      <div v-if="leer && darstellung !== 'tabelle'" class="grid h-full place-items-center text-sm text-mute">Keine Daten im gewählten Zeitraum.</div>

      <!-- Tabelle -->
      <div v-else-if="darstellung === 'tabelle'" class="absolute inset-0 overflow-auto">
        <table class="w-full text-xs tnum">
          <thead class="sticky top-0 bg-surface text-mute"><tr><th class="py-1 pr-2 text-left font-medium" />
            <th v-for="r in reihen" :key="r.name" class="py-1 pl-2 text-right font-medium">{{ r.name }}</th><th v-if="mehrere" class="py-1 pl-2 text-right font-medium">Summe</th></tr></thead>
          <tbody class="divide-y divide-line">
            <tr v-for="(a, i) in x" :key="a.key"><td class="py-1 pr-2 [overflow-wrap:anywhere]">{{ a.label }}</td>
              <td v-for="r in reihen" :key="r.name" class="py-1 pl-2 text-right">{{ fmt(r.werte[i]) }}</td>
              <td v-if="mehrere" class="py-1 pl-2 text-right font-medium">{{ fmt(reihen.reduce((s, r) => s + (Number(r.werte[i]) || 0), 0)) }}</td></tr>
          </tbody>
        </table>
      </div>

      <!-- Große Zahl -->
      <div v-else-if="darstellung === 'zahl'" class="flex h-full flex-col justify-center">
        <div class="font-semibold tnum leading-none" :style="{ fontSize: `${Math.max(22, Math.min(56, groesse.h * 0.32, groesse.w / 7))}px` }">{{ gesamt === null ? '–' : fmt(gesamt) }}</div>
        <div class="mt-1 text-xs text-mute">{{ daten.wertLabel }}<template v-if="x.length > 1"> · {{ x[0].label }} bis {{ x.at(-1).label }}</template></div>
        <svg v-if="verlauf" class="mt-2 w-full overflow-visible" :height="Math.min(60, groesse.h * 0.35)"><path :d="verlauf" fill="none" stroke="var(--s1)" stroke-width="2" stroke-linejoin="round" /></svg>
      </div>

      <!-- Ring -->
      <div v-else-if="darstellung === 'ring'" class="flex h-full items-center gap-4">
        <svg :width="ringMass.r * 2 + 8" :height="groesse.h" class="shrink-0">
          <path v-for="s in ringDaten.segs" :key="s.index" :d="ringPfad(ringMass.cx, ringMass.cy, ringMass.r * (ringHover === s.index ? 1.03 : 1), ringMass.ri, s.start, s.ende)" :fill="farbe(s.index)" stroke="var(--surface)" stroke-width="2" @pointerenter="ringHover = s.index" />
          <text :x="ringMass.cx" :y="ringMass.cy - 2" text-anchor="middle" class="fill-[var(--ink)] text-[13px] font-semibold tnum">{{ fmt(ringHover !== null ? ringDaten.teile[ringHover].wert : ringDaten.summe, true) }}</text>
          <text :x="ringMass.cx" :y="ringMass.cy + 14" text-anchor="middle" class="fill-[var(--mute)] text-[10px]">{{ ringHover !== null ? `${Math.round((ringDaten.segs.find((s) => s.index === ringHover)?.anteil ?? 0) * 100)} %` : 'gesamt' }}</text>
        </svg>
        <ul class="min-w-0 flex-1 space-y-1 overflow-auto text-xs" :style="{ maxHeight: `${groesse.h}px` }">
          <li v-for="(t, i) in ringDaten.teile" :key="t.label" class="flex items-center gap-2 rounded px-1 py-0.5" :class="ringHover === i ? 'bg-surface2' : ''" @pointerenter="ringHover = i">
            <span class="h-2.5 w-2.5 shrink-0 rounded-sm" :style="{ background: farbe(i) }" />
            <span class="min-w-0 flex-1 [overflow-wrap:anywhere]">{{ t.label }}</span>
            <span class="shrink-0 tnum text-mute">{{ ringDaten.summe ? Math.round((Math.max(0, t.wert) / ringDaten.summe) * 100) : 0 }} %</span>
            <span class="shrink-0 font-medium tnum">{{ fmt(t.wert, true) }}</span>
          </li>
        </ul>
      </div>

      <!-- Säulen, Balken, Linie, Fläche -->
      <svg v-else :width="groesse.w" :height="groesse.h" class="block select-none">
        <!-- Gitter und Achsenbeschriftung (zurückhaltend) -->
        <template v-if="darstellung === 'balken'">
          <g v-for="v in ax.schritte" :key="v">
            <line :x1="xWert(v)" :x2="xWert(v)" :y1="T" :y2="T + ph" stroke="var(--line)" :stroke-dasharray="v === 0 ? '' : '2 3'" />
            <text :x="xWert(v)" :y="T + ph + 14" text-anchor="middle" class="fill-[var(--mute)] text-[10px] tnum">{{ fmt(v, true) }}</text>
          </g>
          <text v-for="(a, i) in x" :key="a.key" :x="L - 6" :y="T + bandH * (i + 0.5) + 3.5" text-anchor="end" class="text-[11px]" :class="hover === i ? 'fill-[var(--ink)] font-medium' : 'fill-[var(--mute)]'">{{ a.label.length > L / 6.4 ? `${a.label.slice(0, Math.floor(L / 6.4) - 1)}…` : a.label }}<title>{{ a.label }}</title></text>
          <rect v-if="hover !== null" :x="L" :y="T + bandH * hover" :width="pw" :height="bandH" fill="var(--ink)" opacity="0.04" />
          <path v-for="b in balken" :key="`${b.i}-${b.k}`" :d="b.d" :fill="b.farbe" stroke="var(--surface)" stroke-width="1" />
        </template>
        <template v-else>
          <g v-for="v in ax.schritte" :key="v">
            <line :x1="L" :x2="L + pw" :y1="yWert(v)" :y2="yWert(v)" stroke="var(--line)" :stroke-dasharray="v === 0 ? '' : '2 3'" />
            <text :x="L - 6" :y="yWert(v) + 3.5" text-anchor="end" class="fill-[var(--mute)] text-[10px] tnum">{{ fmt(v, true) }}</text>
          </g>
          <template v-for="(a, i) in x" :key="a.key">
            <text v-if="i % schritt === 0" :x="xMitte(i)" :y="T + ph + 15" text-anchor="middle" class="text-[10px]" :class="hover === i ? 'fill-[var(--ink)] font-medium' : 'fill-[var(--mute)]'">{{ a.label }}</text>
          </template>
          <rect v-if="hover !== null && darstellung === 'saeulen'" :x="L + band * hover" :y="T" :width="band" :height="ph" fill="var(--ink)" opacity="0.04" />
          <line v-if="hover !== null && darstellung !== 'saeulen'" :x1="xMitte(hover)" :x2="xMitte(hover)" :y1="T" :y2="T + ph" stroke="var(--mute)" stroke-width="1" />
          <path v-for="s in saeulen" :key="`${s.i}-${s.k}`" :d="s.d" :fill="s.farbe" stroke="var(--surface)" :stroke-width="s.abstand ? 2 : 1" />
          <template v-for="l in linien" :key="l.k">
            <path v-if="darstellung === 'flaeche'" :d="l.flaeche" :fill="farbe(l.k)" :opacity="gestapelt ? 0.85 : 0.18" :stroke="gestapelt ? 'var(--surface)' : 'none'" stroke-width="1" />
            <path :d="l.d" fill="none" :stroke="farbe(l.k)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
            <circle v-if="hover !== null" :cx="l.pts[hover][0]" :cy="l.pts[hover][1]" r="4.5" :fill="farbe(l.k)" stroke="var(--surface)" stroke-width="2" />
            <circle v-if="x.length === 1" :cx="l.pts[0][0]" :cy="l.pts[0][1]" r="4" :fill="farbe(l.k)" />
          </template>
        </template>
      </svg>

      <!-- Hinweis beim Überfahren -->
      <div v-if="hinweis && !['ring', 'zahl', 'tabelle'].includes(darstellung) && !leer" class="pointer-events-none absolute z-20 min-w-[9rem] rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs shadow-lg" :style="hinweisStil">
        <div class="mb-0.5 font-semibold">{{ hinweis.titel }}</div>
        <div v-for="z in hinweis.zeilen" :key="z.name" class="flex items-center gap-2"><span class="h-2 w-2 shrink-0 rounded-sm" :style="{ background: z.farbe }" /><span class="flex-1 text-mute">{{ z.name }}</span><span class="font-medium tnum">{{ fmt(z.wert) }}</span></div>
        <div v-if="hinweis.summe !== null" class="mt-0.5 flex justify-between border-t border-line pt-0.5"><span class="text-mute">Summe</span><span class="font-semibold tnum">{{ fmt(hinweis.summe) }}</span></div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* geprüfte Palette (8 Reihen, feste Reihenfolge); Dunkel: eigene Stufen für die dunkle Fläche */
.diagramm {
  --s1: #257de0; --s2: #f47230; --s3: #00b894; --s4: #f2a600;
  --s5: #ee7fac; --s6: #008a17; --s7: #6a4ce2; --s8: #ec4647;
}
:global(.dark) .diagramm {
  --s1: #338ced; --s2: #e76624; --s3: #00a888; --s4: #d28e05;
  --s5: #e24d8b; --s6: #0aac23; --s7: #9887ef; --s8: #eb6263;
}
</style>
