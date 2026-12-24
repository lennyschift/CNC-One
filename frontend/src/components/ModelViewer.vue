<script setup>
// 3D-Ansicht eines STEP-Modells: drehen (linke Maustaste), verschieben (rechte), zoomen (Rad), feste Ansichten, Kanten,
// Vollbild und „aktuelle Ansicht als Vorschaubild“. Werkzeuge: Kante oder Fläche anklicken (Länge, Radius, Durchmesser,
// Bohrung oder Welle), Abstand messen mit Fangpunkten (Endpunkt, Kantenmitte, Kreismitte, Achse, Ebene), Rohteil als Quader
// oder Rundmaterial mit Aufmaß und Gewicht, Schnitt entlang einer Achse und Röntgenansicht. Three.js wird nur bei Bedarf geladen.
import { ref, shallowRef, computed, defineAsyncComponent, onMounted, onBeforeUnmount, watch, nextTick } from 'vue';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { CSS2DRenderer, CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js';
import { useEventListener, useResizeObserver } from '@vueuse/core';
import { Maximize2, Minimize2, Scan, ImagePlus, Loader, AlertTriangle, Spline, Download, Ruler, Box, Scissors, ScanEye, MousePointerClick, X, Check, MonitorUp, RotateCw, RotateCcw, Crosshair, ArrowDownToLine, Disc, ChevronDown, TableProperties } from '@lucide/vue';
import { stepNetze } from '../lib/step.js';
import { ANSICHTEN, modellGruppe, abmessungen, kameraAusrichten, lichter, flaecheHervorheben, rohteilLinien, richtungsPfeile, rohteilMasse } from '../lib/modell3d.js';
import { pfeilFeld, pfeilWert, aufmassAendern, aufmassText } from '../lib/aufmass.js';
import { cadKanten, kanteAmStrahl, fangpunkt, flaechenpunkt, messen } from '../lib/kanten.js';
import { volumenUndFlaeche, rohteile, rundmaterial, quader, flaecheGenau, flaecheZuDreieck, gewichtKg, ACHSEN, drehteilErkennen, drehrohteil, achseZuFlaeche, quaderBasis } from '../lib/messen.js';
import { zahl } from '../lib/format.js';
import AufmassEingabe from './AufmassEingabe.vue';
import BauteilInfo from './BauteilInfo.vue';
import FusionKnopf from './FusionKnopf.vue';
import { drehprofil } from '../lib/drehkontur.js';
import { fusionRohteil } from '../lib/fusion.js';

const DrehkonturBlatt = defineAsyncComponent(() => import('./DrehkonturBlatt.vue'));

const props = defineProps({
  url: { type: String, required: true },
  name: { type: String, default: '' },
  dichte: { type: Number, default: 0 }, // kg/dm³ des gewählten Rohmaterials (0 = unbekannt)
  dichteGeschaetzt: { type: Boolean, default: false }, // Richtwert, am Rohmaterial ist keine Dichte gepflegt
  aufmass: { type: [Number, Object], default: 0 }, // mm je Seite oder Aufmaß-Objekt (lib/aufmass.js)
  nurAnsehen: { type: Boolean, default: false }, // z. B. in der Fertigung: nichts ans Bauteil übernehmen
  info: { type: Array, default: () => [] }, // Angaben zum Bauteil (lib/bauteilInfo.js), nur im Vollbild
  konturStart: { type: Boolean, default: false }, // gleich mit der Drehkontur öffnen (Seite „Drehkontur“)
  fensterKnopf: { type: Boolean, default: false }, // Knopf für das eigene Fenster (zweiter Bildschirm), meldet 'fenster'
});
const emit = defineEmits(['geladen', 'vorschau', 'gewicht', 'rohteil', 'vorschlag', 'update:aufmass', 'fenster']);

const huelle = ref(null);
const stand = ref('laedt'); // 'laedt' | 'bereit' | 'fehler'
const fehler = ref('');
const masse = ref(null);
const kantenAn = ref(true);
const ansicht = ref('iso');
const vollbild = ref(false);

// Werkzeuge
const werkzeug = ref('flaeche'); // 'flaeche' (anklicken zeigt Maß) | 'messen' (zwei Fangpunkte)
const flaechenInfo = ref(null); // Analyse der angeklickten Fläche
const kantenInfo = ref(null); // angeklickte CAD-Kante (Gerade, Kreis, Bogen, Kurve)
const messung = ref([]); // bis zu zwei Fangpunkte { punkt, art, kante?, analyse?, normale?, achse? }
// Rohteil im Modell zeigen: in der Workbench zuerst an; ein- und ausschalten per Knopf, die Wahl bleibt gemerkt
const ROH_AN = 'cnc_one_rohteil_an';
const rohteilAn = ref(!props.nurAnsehen && (() => { try { return localStorage.getItem(ROH_AN) !== '0'; } catch { return true; } })());
function rohteilUmschalten() {
  rohteilAn.value = !rohteilAn.value;
  if (!props.nurAnsehen) { try { localStorage.setItem(ROH_AN, rohteilAn.value ? '1' : '0'); } catch { /* privat */ } }
}
const rohteilWahl = ref(''); // '' = Vorschlag | 'Quader' | 'X' | 'Y' | 'Z' | 'Drehen'
const richtungenAn = ref(true); // Richtungspfeile am Rohteil
// Drehfrästeil: erkannte Hauptdrehachse oder eine per Klick auf einen Durchmesser gewählte Referenzachse
const dreh = ref(null); // { istDrehteil, anteil, haupt, achsen }
const drehAchse = ref(null); // gewählte Achse (Gruppe gleichachsiger Zylinder)
const drehReferenz = ref(false); // true: Achse kommt aus einer angeklickten Fläche
const drehDurchmesser = ref('huelle'); // 'huelle' (alles, was absteht) | 'drehen' (größter Drehdurchmesser)
const achseWaehlen = ref(false); // nächster Klick auf eine runde Fläche legt die Drehachse fest
// Ausrichtung des Quaders wie in Fusion: ebene Fläche als Z-Ebene, dann Kante (oder Fläche) als X-Richtung
const ausrichtung = shallowRef(null); // { basis: [X, Y, Z], z, x } oder null = CAD-Achsen
const ausrichtWahl = ref(''); // '' | 'z' (Fläche anklicken) | 'x' (Kante anklicken)
const hinweis = ref('');
const schnitt = ref({ an: false, achse: 'X', anteil: 0.5, umgekehrt: false });
const roentgen = ref(false);
const konturAn = ref(false); // Drehkontur wie im CAM: Achse waagerecht, Halbschnitt, Kontur mit Eckpunkten
const halbschnitt = ref(true);
const konturProfil = shallowRef(null); // fertige Drehkontur (drehprofil) für das Maßblatt
const blattOffen = ref(false);
const profilInfo = shallowRef(null); // { rechnet } bzw. { laenge, dMax, hinterschnitt }
const kennwerte = ref(null); // { volumen, flaeche }

let renderer = null;
let renderer2d = null;
let szene = null;
let kamera = null;
let perspektive = null; // normale 3D-Ansicht
let parallel = null; // Drehkontur: Parallelprojektion wie im CAD/CAM (echtes 2D, kein Blick um die Ecke)
let steuerung = null;
let modell = null;
let netzeAktuell = [];
let beobachter = null;
let aktiv = true;
let hervorhebung = null;
let rohteilObjekt = null;
let messObjekte = [];
let hoverObjekte = [];
let kantenObjekt = null;
let kantenListe = null; // CAD-Kanten des geladenen Modells (einmal berechnet)
let analysen = new Map(); // genaue Flächenart je 'netz:fläche' (Rundung, Kegel …), einmal berechnet
const schnittEbene = new THREE.Plane(new THREE.Vector3(1, 0, 0), 0);
const konturEbene = new THREE.Plane(new THREE.Vector3(1, 0, 0), 0);
let aktiveEbenen = []; // Schnittebenen, die gerade gelten (Schnitt oder Halbschnitt der Drehkontur)
let konturObjekt = null; // Linien, Eckpunkte und X/Z-Kreuz der Drehkontur
let konturBasis = null; // { a, u, n, o } in CAD-Koordinaten
let konturEcken = []; // [{ welt: Vector3, z, r }] für die Anzeige unter dem Zeiger
let konturElemente = []; // Abschnitte (Radius, Gerade) mit Punkten in Weltkoordinaten und Text
let konturLabel = null;
const raycaster = new THREE.Raycaster();

const zeichnen = () => {
  if (!renderer) return;
  renderer.render(szene, kamera);
  renderer2d.render(szene, kamera);
};

function groesseAnpassen() {
  const el = huelle.value;
  if (!el || !renderer) return;
  const w = Math.max(el.clientWidth, 1);
  const h = Math.max(el.clientHeight, 1);
  renderer.setSize(w, h, false);
  renderer2d.setSize(w, h);
  perspektive.aspect = w / h;
  perspektive.updateProjectionMatrix();
  const halb = (parallel.top - parallel.bottom) / 2;
  Object.assign(parallel, { left: -halb * (w / h), right: halb * (w / h) });
  parallel.updateProjectionMatrix();
  zeichnen();
}

// Zwischen Perspektive und Parallelprojektion wechseln; Blickrichtung und Ausschnitt bleiben gleich
function kameraWechseln(zuParallel) {
  const neu = zuParallel ? parallel : perspektive;
  if (!neu || kamera === neu) return;
  const alt = kamera;
  const abstand = alt.position.distanceTo(steuerung.target);
  const r = huelle.value;
  const aspect = r ? Math.max(r.clientWidth, 1) / Math.max(r.clientHeight, 1) : 1;
  neu.position.copy(alt.position);
  neu.quaternion.copy(alt.quaternion);
  if (zuParallel) {
    const halb = abstand * Math.tan((perspektive.fov * Math.PI) / 360);
    Object.assign(parallel, { top: halb, bottom: -halb, left: -halb * aspect, right: halb * aspect, zoom: 1, near: abstand / 100, far: abstand * 100 });
  } else {
    const halb = (parallel.top - parallel.bottom) / 2 / parallel.zoom;
    const d = halb / Math.tan((perspektive.fov * Math.PI) / 360);
    const richtung = alt.position.clone().sub(steuerung.target).normalize();
    perspektive.position.copy(steuerung.target).add(richtung.multiplyScalar(d));
    Object.assign(perspektive, { aspect, near: d / 100, far: d * 100 });
  }
  neu.updateProjectionMatrix();
  kamera = neu;
  steuerung.object = neu;
  steuerung.update();
  zeichnen();
}

function zeigen(name) {
  if (!modell) return;
  ansicht.value = name;
  kameraAusrichten(kamera, steuerung.target, modell.gruppe, ANSICHTEN[name].richtung);
  steuerung.update();
  zeichnen();
}

function entfernen(obj) {
  if (!obj) return;
  obj.parent?.remove(obj);
  obj.userData.entsorgen?.();
  obj.traverse?.((o) => { if (o.element) o.element.remove(); });
}

function modellEntfernen() {
  if (!modell) return;
  [hervorhebung, rohteilObjekt, kantenObjekt, konturObjekt, konturLabel, ...messObjekte, ...hoverObjekte].forEach(entfernen);
  konturObjekt = null;
  konturLabel = null;
  konturEcken = [];
  hervorhebung = null;
  rohteilObjekt = null;
  kantenObjekt = null;
  messObjekte = [];
  hoverObjekte = [];
  hoverSchluessel = '';
  kantenListe = null;
  analysen = new Map();
  szene.remove(modell.gruppe);
  modell.entsorgen();
  modell = null;
}

async function laden() {
  stand.value = 'laedt';
  fehler.value = '';
  masse.value = null;
  flaechenInfo.value = null;
  kantenInfo.value = null;
  messung.value = [];
  dreh.value = null;
  drehAchse.value = null;
  drehReferenz.value = false;
  achseWaehlen.value = false;
  ausrichtung.value = null;
  ausrichtWahl.value = '';
  if (konturAn.value) konturAn.value = false;
  konturLauf++;
  konturBasis = null;
  profilInfo.value = null;
  modellEntfernen();
  zeichnen();
  const url = props.url;
  try {
    const netze = await stepNetze(url);
    if (!aktiv || url !== props.url) return;
    netzeAktuell = netze;
    modell = modellGruppe(netze);
    modell.kanten.visible = kantenAn.value;
    szene.add(modell.gruppe);
    masse.value = abmessungen(netze);
    kennwerte.value = volumenUndFlaeche(netze);
    try { dreh.value = drehteilErkennen(netze); } catch { dreh.value = null; }
    drehAchse.value = dreh.value?.haupt ?? null;
    stand.value = 'bereit';
    await nextTick();
    groesseAnpassen();
    zeigen('iso');
    darstellungAnwenden();
    emit('geladen', netze);
    if (props.konturStart) { if (konturAchse.value) konturAn.value = true; else hinweis.value = 'Keine Drehachse erkannt: einen Durchmesser anklicken, dann „Als Drehachse verwenden“ und die Drehkontur einschalten.'; }
    // Kanten im Leerlauf vorbereiten, damit das erste Fangen nicht stockt
    (window.requestIdleCallback ?? setTimeout)(() => { if (modell && netzeAktuell === netze) cadKantenZeigen(); });
  } catch (e) {
    if (!aktiv) return;
    stand.value = 'fehler';
    fehler.value = e.message;
  }
}

function alsVorschau() {
  if (!modell) return;
  zeichnen();
  renderer.domElement.toBlob((blob) => blob && emit('vorschau', blob), 'image/png');
}

// Statt der Kanten nach Knickwinkel der Dreiecke die echten CAD-Kanten zeichnen (wie in Fusion): kleine Rundungen zeigen
// dann keine Striche quer über die Fläche. Nur wenn alle Netze CAD-Flächen kennen.
function cadKantenZeigen() {
  const liste = kantenHolen();
  if (!modell || !liste.length || netzeAktuell.some((n) => !(n.flaechen ?? []).length)) return;
  const pkt = [];
  for (const k of liste) for (let i = 1; i < k.punkte.length; i++) pkt.push(...k.punkte[i - 1], ...k.punkte[i]);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pkt, 3));
  const mat = new THREE.LineBasicMaterial({ color: 0x1f2933, transparent: true, opacity: 0.55 });
  for (const alt of [...modell.kanten.children]) { modell.kanten.remove(alt); alt.geometry.dispose(); alt.material.dispose(); }
  modell.kanten.add(new THREE.LineSegments(geo, mat));
  const vorher = modell.entsorgen;
  modell.entsorgen = () => { vorher(); geo.dispose(); mat.dispose(); };
  darstellungAnwenden();
}

// ---- Kanten, Flächen und Fangpunkte unter dem Mauszeiger
function kantenHolen() {
  if (!kantenListe) { try { kantenListe = cadKanten(netzeAktuell); } catch { kantenListe = []; } }
  return kantenListe;
}
// Was liegt unter dem Mauszeiger? Getroffene Fläche (mit Analyse), nächste CAD-Kante und der Fangpunkt
function suchen(e) {
  const r = renderer.domElement.getBoundingClientRect();
  raycaster.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), kamera);
  const treffer = raycaster.intersectObjects(modell.netze, false).find((t) => aktiveEbenen.every((e) => e.distanceToPoint(t.point) >= 0));
  let analyse = null;
  let klick = null;
  if (treffer) {
    const netz = netzeAktuell[treffer.object.userData.netz];
    const f = flaecheZuDreieck(netz, treffer.faceIndex);
    if (f >= 0) {
      const schluessel = `${treffer.object.userData.netz}:${f}`;
      if (!analysen.has(schluessel)) analysen.set(schluessel, { ...flaecheGenau(netz, f, dreh.value?.achsen ?? []), netz, schluessel });
      analyse = analysen.get(schluessel);
    }
    klick = modell.gruppe.worldToLocal(treffer.point.clone()).toArray();
  }
  // Strahl in CAD-Koordinaten (die Gruppe ist nur gedreht)
  const o = modell.gruppe.worldToLocal(raycaster.ray.origin.clone()).toArray();
  const d = raycaster.ray.direction.clone().applyQuaternion(modell.gruppe.quaternion.clone().invert()).toArray();
  // Winkel je Bildpunkt (in der Parallelprojektion: Bildpunkt in mm geteilt durch den Abstand zur Bildmitte)
  const proPixel = kamera.isOrthographicCamera
    ? (kamera.top - kamera.bottom) / kamera.zoom / Math.max(r.height, 1) / Math.max(kamera.position.distanceTo(steuerung.target), 1e-6)
    : (2 * Math.tan((kamera.fov * Math.PI) / 360)) / Math.max(r.height, 1);
  // wie in Fusion: auf einer schmalen Rundung oder Fase gewinnt die Fläche, die Kante nur ganz nah daran
  const schmal = analyse && (analyse.art === 'Rundung' || analyse.art === 'Kegel' || analyse.rundung);
  const fangPx = werkzeug.value === 'messen' ? 8 : schmal ? 2.5 : 5;
  const kante = aktiveEbenen.length || roentgen.value ? null : kanteAmStrahl(kantenHolen(), o, d, { proPixel, fangPx, bisT: treffer ? treffer.distance : Infinity });
  let fang = null;
  if (kante) fang = fangpunkt(kante, 10 * proPixel * kante.t);
  else if (analyse) fang = flaechenpunkt(klick, analyse);
  return { analyse, kante, fang };
}

// ---- Klicken: Maß der Kante/Fläche zeigen bzw. Fangpunkt setzen (Ziehen zum Drehen zählt nicht als Klick)
let unten = null;
function runter(e) {
  if (e.button === 0 && modell && stand.value === 'bereit') {
    const griff = griffAm(e);
    if (griff && ziehenStarten(e, griff)) {
      e.stopImmediatePropagation(); // die Ansicht dreht sich dabei nicht
      e.preventDefault();
      unten = null;
      return;
    }
  }
  unten = { x: e.clientX, y: e.clientY };
}
function hoch(e) {
  if (ziehen) { ziehenBeenden(e); return; }
  if (!unten || Math.hypot(e.clientX - unten.x, e.clientY - unten.y) > 4 || e.button !== 0 || !modell) { unten = null; return; }
  unten = null;
  const { analyse, kante, fang } = suchen(e);
  if (ausrichtWahl.value) { ausrichtenKlick(analyse, kante); return; }
  if (achseWaehlen.value) {
    if (analyse?.art !== 'Zylinder') { hinweis.value = 'Bitte einen Durchmesser anklicken (Welle, Absatz oder Bohrung).'; return; }
    drehAchseAus(analyse);
    flaechenInfo.value = analyse;
    kantenInfo.value = null;
    hervorhebungZeichnen();
    return;
  }
  if (werkzeug.value === 'messen') {
    if (!fang) return;
    messung.value = messung.value.length >= 2 ? [fang] : [...messung.value, fang];
    messungZeichnen();
  } else if (kante) {
    // Kante angeklickt: Länge, Radius oder Durchmesser
    kantenInfo.value = kante.kante;
    flaechenInfo.value = null;
    hervorhebungZeichnen();
  } else {
    flaechenInfo.value = analyse;
    kantenInfo.value = null;
    hervorhebungZeichnen();
  }
  hoverSchluessel = '';
  zeichnen();
}

// Beim Überfahren: Kante hervorheben und beim Messen den Fangpunkt zeigen
let hoverPlan = 0;
function bewegen(e) {
  if (ziehen) { ziehenBewegen(e); return; }
  if (e.buttons || !modell || stand.value !== 'bereit') return;
  cancelAnimationFrame(hoverPlan);
  hoverPlan = requestAnimationFrame(() => {
    if (!modell) return;
    griffUnter.value = !!griffAm(e);
    if (griffUnter.value) { hoverZeichnen(null, null); return; }
    if (konturAn.value) konturHover(e);
    const { kante, fang, analyse } = suchen(e);
    hoverZeichnen(kante?.kante ?? null, werkzeug.value === 'messen' ? fang : null, kante ? null : analyse);
  });
}
function mausWeg() {
  cancelAnimationFrame(hoverPlan);
  griffUnter.value = false;
  hoverZeichnen(null, null);
}
let hoverSchluessel = '';
// Fläche unter dem Zeiger leicht einfärben (wie in Fusion), Kante in Orange, beim Messen den Fangpunkt
function hoverZeichnen(kante, fang, flaeche = null) {
  if (flaeche && (flaeche.schluessel === flaechenInfo.value?.schluessel || ausrichtWahl.value === 'x')) flaeche = null;
  const schluessel = `${kante && kantenListe ? kantenListe.indexOf(kante) : -1}|${fang ? fang.art + fang.punkt.map((v) => v.toFixed(3)).join(',') : ''}|${flaeche?.schluessel ?? ''}`;
  if (schluessel === hoverSchluessel) return;
  hoverSchluessel = schluessel;
  hoverObjekte.forEach(entfernen);
  hoverObjekte = [];
  if (!modell) return;
  if (kante && kante !== kantenInfo.value) hoverObjekte.push(linieZeichnen(kante.punkte, 0xf59e0b));
  if (flaeche) {
    const h = flaecheHervorheben(flaeche.netz, flaeche.dreiecke, 0xf59e0b, roentgen.value ? 0.5 : 0.32);
    h.material.clippingPlanes = aktiveEbenen;
    modell.gruppe.add(h);
    hoverObjekte.push(h);
  }
  if (fang) {
    hoverObjekte.push(kugelZeichnen(fang.punkt, 0xf59e0b, 0.011));
    const l = beschriftung(fangText(fang), fang.punkt);
    l.element.classList.add('fang');
    modell.gruppe.add(l);
    hoverObjekte.push(l);
  }
  zeichnen();
}

function modellRadius() {
  return masse.value ? Math.hypot(masse.value.x, masse.value.y, masse.value.z) / 2 : 50;
}
function linieZeichnen(punkte, farbe) {
  const geo = new THREE.BufferGeometry().setFromPoints(punkte.map((p) => new THREE.Vector3(...p)));
  const mat = new THREE.LineBasicMaterial({ color: farbe, depthTest: false, transparent: true });
  const linie = new THREE.Line(geo, mat);
  linie.renderOrder = 11;
  linie.userData.entsorgen = () => { geo.dispose(); mat.dispose(); };
  modell.gruppe.add(linie);
  return linie;
}
function kugelZeichnen(p, farbe, groesse = 0.012) {
  const kugel = new THREE.Mesh(new THREE.SphereGeometry(modellRadius() * groesse, 16, 12), new THREE.MeshBasicMaterial({ color: farbe, depthTest: false }));
  kugel.position.set(...p);
  kugel.renderOrder = 12;
  kugel.userData.entsorgen = () => { kugel.geometry.dispose(); kugel.material.dispose(); };
  modell.gruppe.add(kugel);
  return kugel;
}

function hervorhebungZeichnen() {
  entfernen(hervorhebung);
  hervorhebung = null;
  entfernen(kantenObjekt);
  kantenObjekt = null;
  if (kantenInfo.value && modell) kantenObjekt = linieZeichnen(kantenInfo.value.punkte, 0xd4242a);
  const a = flaechenInfo.value;
  if (a && modell) {
    hervorhebung = flaecheHervorheben(a.netz, a.dreiecke);
    modell.gruppe.add(hervorhebung);
  }
  zeichnen();
}

function beschriftung(text, ort) {
  const div = document.createElement('div');
  div.className = 'mess-beschriftung';
  div.textContent = text;
  const obj = new CSS2DObject(div);
  obj.position.set(...ort);
  return obj;
}

function messungZeichnen() {
  messObjekte.forEach(entfernen);
  messObjekte = [];
  if (!modell) return;
  for (const m of messung.value) {
    messObjekte.push(kugelZeichnen(m.punkt, 0x2563eb));
    if (m.kante) messObjekte.push(linieZeichnen(m.kante.punkte, 0x2563eb));
  }
  const e = messErgebnis.value;
  if (e) {
    const linie = linieZeichnen([e.von, e.bis], 0x2563eb);
    linie.add(beschriftung(`${mm(e.gesamt)} mm`, e.von.map((v, i) => (v + e.bis[i]) / 2)));
    messObjekte.push(linie);
    // Fußpunkt bei senkrechter Messung
    for (const p of [e.von, e.bis]) if (!messung.value.some((m) => m.punkt.every((v, i) => Math.abs(v - p[i]) < 1e-6))) messObjekte.push(kugelZeichnen(p, 0x2563eb, 0.007));
  }
  zeichnen();
}
const messErgebnis = computed(() => (messung.value.length === 2 ? messen(messung.value[0], messung.value[1]) : null));
// Beschreibung eines Fangpunkts mit dem Maß seines Elements
function fangText(f) {
  const k = f.kante;
  if (f.art === 'Kreismitte') return `Kreismitte ⌀${mm(2 * k.radius)}`;
  if (f.art === 'Bogenmitte') return `Mitte R${mm(k.radius)}`;
  if (k) return k.art === 'Gerade' ? `${f.art} · Kante ${mm(k.laenge)}` : f.art;
  if (f.analyse?.art === 'Rundung') return `Rundung R${mm(f.analyse.radius)}`;
  if (f.analyse?.art === 'Zylinder') return f.analyse.rundung ? `Mitte R${mm(f.analyse.radius)}` : `${f.art} ⌀${mm(f.analyse.durchmesser)}`;
  return f.art === 'Fläche' && f.normale ? 'Ebene Fläche' : f.art;
}

// ---- Rohteil
// Aufmaß auch ohne v-model änderbar (nur zum Ansehen)
// shallowRef und Kopie: der Wert geht auch per postMessage ans eigene Fenster (keine Vue-Proxys)
const kopie = (v) => (v && typeof v === 'object' ? JSON.parse(JSON.stringify(v)) : v ?? 0);
const aufmassWert = shallowRef(kopie(props.aufmass));
// gleicher Wert (z. B. das eigene Ziehen kommt über v-model zurück): nichts neu rechnen
watch(() => props.aufmass, (v) => { if (JSON.stringify(v ?? 0) !== JSON.stringify(aufmassWert.value ?? 0)) aufmassWert.value = kopie(v); }, { deep: true });
const rohteilListe = computed(() => (kennwerte.value ? rohteile(netzeAktuell, aufmassWert.value) : null));
const rohteil = computed(() => {
  if (!rohteilListe.value) return null;
  const w = rohteilWahl.value;
  if (w === 'Quader') return quader(netzeAktuell, aufmassWert.value, ausrichtung.value?.basis ?? null);
  if (ACHSEN[w]) return { ...rundmaterial(netzeAktuell, ACHSEN[w], aufmassWert.value), achsName: w };
  if (w === 'Drehen' || (w === '' && dreh.value?.istDrehteil)) return drehRohteil.value ?? rohteilListe.value.vorschlag;
  return rohteilListe.value.vorschlag;
});
// Drehfräs-Rohteil mittig auf der Drehachse; Durchmesser als Hülle oder als größter Drehdurchmesser
const drehRohteil = computed(() => {
  const g = drehAchse.value;
  if (!g || !kennwerte.value) return null;
  const d = drehDurchmesser.value === 'drehen' && g.aussenDurchmesser ? g.aussenDurchmesser : null;
  return drehrohteil(netzeAktuell, g.achse, g.punkt, { aufmass: aufmassWert.value, durchmesser: d });
});
const huelleDurchmesser = computed(() => drehRohteil.value?.huelleBauteil ?? 0);
const huelleGroesser = computed(() => !!drehAchse.value?.aussenDurchmesser && huelleDurchmesser.value > drehAchse.value.aussenDurchmesser + 0.05);
// Achse der Drehkontur: gewählte Referenzachse oder die erkannte Hauptachse
const konturAchse = computed(() => drehAchse.value ?? dreh.value?.haupt ?? null);
const istDrehen = computed(() => rohteilWahl.value === 'Drehen' || (rohteilWahl.value === '' && !!dreh.value?.istDrehteil));
function drehAchseAus(analyse) {
  drehAchse.value = achseZuFlaeche(dreh.value?.achsen ?? [], analyse);
  drehReferenz.value = true;
  achseWaehlen.value = false;
  hinweis.value = '';
  rohteilWahl.value = 'Drehen';
  rohteilAn.value = true;
}
// Klick beim Ausrichten des Quaders: erst die Z-Ebene (ebene Fläche), dann die X-Richtung (gerade Kante oder Fläche)
function ausrichtenKlick(analyse, kante) {
  if (ausrichtWahl.value === 'z') {
    if (analyse?.art !== 'Ebene') { hinweis.value = 'Bitte eine ebene Fläche anklicken: sie wird die Z-Ebene (Oberseite) des Quaders.'; return; }
    ausrichtung.value = { basis: quaderBasis(netzeAktuell, analyse.normale), z: analyse.normale, x: null };
    formFestlegen('Quader');
    ausrichtWahl.value = 'x';
    hinweis.value = '';
    flaechenInfo.value = analyse;
    kantenInfo.value = null;
    hervorhebungZeichnen();
    return;
  }
  const k = kante?.kante;
  const richtung = k?.art === 'Gerade' ? k.ende.map((v, i) => v - k.start[i]) : analyse?.art === 'Ebene' ? analyse.normale : null;
  if (!richtung) { hinweis.value = 'Bitte eine gerade Kante oder ebene Fläche für die X-Richtung anklicken (Esc: X automatisch).'; return; }
  const basis = quaderBasis(netzeAktuell, ausrichtung.value.z, richtung);
  if (!basis) { hinweis.value = 'Diese Kante steht senkrecht auf der Z-Ebene, bitte eine andere wählen.'; return; }
  ausrichtung.value = { ...ausrichtung.value, basis, x: richtung };
  ausrichtWahl.value = '';
  hinweis.value = '';
  kantenInfo.value = k ?? null;
  flaechenInfo.value = k ? null : analyse;
  hervorhebungZeichnen();
}
function ausrichtenUm() {
  achseWaehlen.value = false;
  hinweis.value = '';
  ausrichtWahl.value = ausrichtWahl.value ? '' : 'z';
}
function ausrichtungZuruecksetzen() {
  ausrichtung.value = null;
  ausrichtWahl.value = '';
  hinweis.value = '';
}
const hinweisText = computed(() => hinweis.value
  || (ausrichtWahl.value === 'z' ? 'Ebene Fläche anklicken: sie wird die Z-Ebene des Quaders (Esc bricht ab)'
    : ausrichtWahl.value === 'x' ? 'Gerade Kante (oder Fläche) für die X-Richtung anklicken – Esc: X automatisch (kleinste Grundfläche)'
      : 'Durchmesser anklicken, dessen Achse die Drehachse ist (Esc bricht ab)'));
// Bei „Auto“ springt das kleinste Rohteil sonst beim Ziehen oder Tippen zwischen Quader und Rund hin und her:
// sobald man am Aufmaß dreht, gilt die gerade gezeigte Form fest
function formFestlegen(form = null) {
  if (form) { rohteilWahl.value = form; rohteilAn.value = true; return; }
  if (rohteilWahl.value) return;
  const r = rohteil.value;
  if (!r) return;
  rohteilWahl.value = r.art === 'Quader' ? 'Quader' : r.drehteil ? 'Drehen' : r.achsName ?? '';
}
// Ausgangslage nach dem Ausprobieren: Auto, ohne Aufmaß, CAD-Achsen, Drehachse automatisch
function neuBerechnen() {
  if (eingabe) eingabeSchliessen(false);
  rohteilWahl.value = '';
  ausrichtungZuruecksetzen();
  drehDurchmesser.value = 'huelle';
  automatischeAchse();
  aufmassSetzen(0, false);
}
function automatischeAchse() {
  drehAchse.value = dreh.value?.haupt ?? null;
  drehReferenz.value = false;
  achseWaehlen.value = false;
  hinweis.value = '';
}
function achseWaehlenUm() {
  achseWaehlen.value = !achseWaehlen.value;
  hinweis.value = '';
}
// Rohteil ans Bauteil: Form, Maße (auf 0,1 mm) und Gewicht
function rohteilDaten() {
  const r = rohteil.value;
  if (!r) return null;
  const rund = (v) => Math.round(v * 100) / 100;
  const gewicht = Math.round(rohGewicht.value * 1000) / 1000;
  return r.art === 'Quader'
    ? { form: 'Flach', x: rund(r.x), y: rund(r.y), z: rund(r.z), gewicht, aufmass: aufmassWert.value }
    : { form: 'Rund', durchmesser: rund(r.durchmesser), laenge: rund(r.laenge), drehteil: !!r.drehteil, gewicht, aufmass: aufmassWert.value };
}
function rohteilUebernehmen() {
  const d = rohteilDaten();
  if (d) emit('rohteil', d);
}
// Das aktuelle Rohteil laufend als Vorschlag melden (die Workbench zeigt ihn beim Rohmaterial an)
watch(rohteil, () => { const d = rohteilDaten(); if (d && !props.nurAnsehen) emit('vorschlag', d); });
const rohteilText = (r) => (r.art === 'Quader' ? `Quader ${mm(r.x)} × ${mm(r.y)} × ${mm(r.z)}` : `Rund ⌀${mm(r.durchmesser)} × ${mm(r.laenge)}`);
const fertigGewicht = computed(() => (kennwerte.value && props.dichte ? gewichtKg(kennwerte.value.volumen, props.dichte) : 0));
// Das Rohteil steht als Leiste unter dem Modell (nicht darüber): das Modell rückt um ihre Höhe nach oben
// Bei breiter Ansicht (Vollbild, 2. Bildschirm) steht es als Spalte rechts daneben, das Modell rückt nach links.
// In der schmalen Workbench nur eine Zeile; Form, Drehachse und Aufmaß zum Aufklappen (Wahl bleibt im Browser gemerkt).
const flaecheEl = ref(null);
const flaecheBreite = ref(0);
useResizeObserver(flaecheEl, (e) => { flaecheBreite.value = e[0]?.contentRect.width ?? 0; });
const seitlich = computed(() => flaecheBreite.value >= 900);
const ROH_OFFEN = 'cnc_one_rohteil_offen';
const rohOffen = ref((() => { try { return localStorage.getItem(ROH_OFFEN) === '1'; } catch { return false; } })());
watch(rohOffen, (v) => { try { localStorage.setItem(ROH_OFFEN, v ? '1' : '0'); } catch { /* privat */ } });
const detailsZeigen = computed(() => seitlich.value || rohOffen.value);
const leiste = ref(null);
const leisteGroesse = ref({ h: 0, b: 0 });
useResizeObserver(leiste, (e) => { const g = e[0]?.borderBoxSize?.[0]; leisteGroesse.value = { h: Math.ceil(g?.blockSize ?? e[0]?.contentRect.height ?? 0), b: Math.ceil(g?.inlineSize ?? e[0]?.contentRect.width ?? 0) }; });
watch(() => rohteilAn.value && !!rohteil.value, (an) => { if (!an) leisteGroesse.value = { h: 0, b: 0 }; });
const leisteHoehe = computed(() => (seitlich.value ? 0 : leisteGroesse.value.h));
const leisteRechts = computed(() => (seitlich.value && rohteilAn.value && rohteil.value ? leisteGroesse.value.b : 0));
const rohGewicht = computed(() => (rohteil.value && props.dichte ? gewichtKg(rohteil.value.volumen, props.dichte) : 0));

function rohteilZeichnen() {
  if (eingabe) eingabe.input = null; // das alte Eingabefeld verschwindet gleich, sein blur zählt nicht
  entfernen(rohteilObjekt);
  rohteilObjekt = null;
  pfeilGruppe = null;
  if (rohteilAn.value && rohteil.value && modell) {
    rohteilObjekt = rohteilLinien(rohteil.value);
    // Drehachse als rote Strichlinie, etwas länger als das Rohteil
    if (rohteil.value.drehteil) {
      const r = rohteil.value;
      const a = new THREE.Vector3(...r.achse);
      const m = new THREE.Vector3(...r.mitte);
      const h = r.laenge * 0.62;
      const geo = new THREE.BufferGeometry().setFromPoints([m.clone().addScaledVector(a, -h), m.clone().addScaledVector(a, h)]);
      const mat = new THREE.LineDashedMaterial({ color: 0xd4242a, dashSize: 6, gapSize: 2, depthTest: false });
      const linie = new THREE.Line(geo, mat);
      linie.computeLineDistances();
      linie.renderOrder = 9;
      const alt = rohteilObjekt.userData.entsorgen;
      rohteilObjekt.userData.entsorgen = () => { alt?.(); geo.dispose(); mat.dispose(); };
      rohteilObjekt.add(linie);
    }
    // Richtungspfeile (X±/Y±/Z± bzw. Stirn A/B und Durchmesser), damit klar ist, wohin das Aufmaß wirkt
    // Maße am Rahmen (Kanten bzw. Durchmesser und Länge)
    rohteilObjekt.add(rohteilMasse(rohteil.value, mm));
    if (richtungenAn.value) {
      const pfeile = richtungsPfeile(rohteil.value, { text: pfeilText, bearbeiten: (richtung) => eingabeOeffnen(richtung, true) });
      const vorher = rohteilObjekt.userData.entsorgen;
      rohteilObjekt.userData.entsorgen = () => { vorher?.(); pfeile.userData.entsorgen(); };
      rohteilObjekt.add(pfeile);
      pfeilGruppe = pfeile;
    }
    modell.gruppe.add(rohteilObjekt);
    rohteilObjekt.updateMatrixWorld(true);
  }
  // Eingabe am Pfeil bleibt beim Neuzeichnen offen (der Wert wird beim Tippen live übernommen)
  if (eingabe && pfeilGruppe?.userData.pfeile[eingabe.richtung]) eingabeOeffnen(eingabe.richtung, false);
  else eingabe = null;
  zeichnen();
}

// ---- Am Pfeil ziehen oder den Wert an der Beschriftung eingeben (wie in Fusion)
let pfeilGruppe = null;
let ziehen = null; // { richtung, feld, faktor, start, von, dir, s0, rohteil }
let eingabe = null; // { richtung, feld, rohteil, text, vorher, input, neu }
const griffUnter = ref(false);
const zahlText = (v) => String(Math.round((v || 0) * 100) / 100).replace('.', ',');
function pfeilText(richtung, name) {
  const r = rohteil.value;
  return `${name} ${mm(pfeilWert(aufmassWert.value, r.art, richtung, r))}`;
}
// Strahl der Maus in CAD-Koordinaten (die Modellgruppe ist nur gedreht)
function strahl(e) {
  const r = renderer.domElement.getBoundingClientRect();
  raycaster.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), kamera);
  const o = modell.gruppe.worldToLocal(raycaster.ray.origin.clone());
  const d = raycaster.ray.direction.clone().applyQuaternion(modell.gruppe.quaternion.clone().invert());
  return { o, d };
}
function griffAm(e) {
  if (!pfeilGruppe || !modell) return null;
  strahl(e);
  const t = raycaster.intersectObjects(pfeilGruppe.userData.griffe, false)[0];
  return t?.object.userData.griff ?? null;
}
// Lage auf der Pfeil-Linie (von + s·dir), die dem Mausstrahl am nächsten liegt
function lageAufLinie(e, von, dir) {
  const { o, d } = strahl(e);
  const D = new THREE.Vector3(...dir);
  const w0 = new THREE.Vector3(...von).sub(o);
  const b = D.dot(d);
  const nenner = 1 - b * b;
  if (Math.abs(nenner) < 1e-4) return null; // man schaut genau entlang des Pfeils
  return (b * d.dot(w0) - D.dot(w0)) / nenner;
}
function ziehenStarten(e, griff) {
  const r = rohteil.value;
  const s0 = lageAufLinie(e, griff.von, griff.dir);
  if (s0 == null) return false;
  if (eingabe) eingabeSchliessen(true);
  formFestlegen();
  const { feld, faktor } = pfeilFeld(aufmassWert.value, r.art, griff.richtung);
  ziehen = { ...griff, feld, faktor, s0, start: pfeilWert(aufmassWert.value, r.art, griff.richtung, r), rohteil: r };
  try { renderer.domElement.setPointerCapture(e.pointerId); } catch { /* egal */ }
  return true;
}
function ziehenBewegen(e) {
  const s = lageAufLinie(e, ziehen.von, ziehen.dir);
  if (s == null) return;
  const schritt = e.shiftKey ? 0.1 : 0.5; // mit Umschalt feiner
  const wert = Math.max(0, Math.round((ziehen.start + (s - ziehen.s0) * ziehen.faktor) / schritt) * schritt);
  const neu = aufmassAendern(aufmassWert.value, ziehen.feld, wert, ziehen.rohteil);
  if (JSON.stringify(neu) !== JSON.stringify(aufmassWert.value)) aufmassWert.value = neu;
}
function ziehenBeenden(e) {
  try { renderer.domElement.releasePointerCapture(e.pointerId); } catch { /* egal */ }
  const { richtung } = ziehen;
  ziehen = null;
  aufmassSetzen(aufmassWert.value);
  // danach gleich eine Zahl eintippen können (nach dem Neuzeichnen)
  nextTick(() => eingabeOeffnen(richtung, true));
}
function eingabeOeffnen(richtung, frisch) {
  const ziel = pfeilGruppe?.userData.pfeile[richtung];
  if (!ziel || !rohteil.value) return;
  const r = rohteil.value;
  if (frisch || !eingabe || eingabe.richtung !== richtung) {
    if (eingabe) eingabeSchliessen(true);
    formFestlegen();
    const neuZiel = pfeilGruppe?.userData.pfeile[richtung];
    if (!neuZiel) return;
    eingabe = { richtung, feld: pfeilFeld(aufmassWert.value, r.art, richtung).feld, rohteil: r, text: zahlText(pfeilWert(aufmassWert.value, r.art, richtung, r)), vorher: kopie(aufmassWert.value), neu: true };
  }
  const div = pfeilGruppe.userData.pfeile[richtung].div;
  const name = div.textContent.replace(/\s[\d.,]+$/, '');
  div.textContent = `${name} `;
  div.classList.add('eingabe');
  const input = document.createElement('input');
  input.value = eingabe.text;
  input.inputMode = 'decimal';
  div.append(input, ' mm');
  eingabe.input = input;
  const e0 = eingabe;
  input.addEventListener('pointerdown', (e) => e.stopPropagation());
  input.addEventListener('click', (e) => e.stopPropagation());
  input.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Enter') { e.preventDefault(); eingabeSchliessen(true); } else if (e.key === 'Escape') { e.preventDefault(); eingabeSchliessen(false); }
  });
  input.addEventListener('input', () => {
    e0.text = input.value;
    const v = Number(input.value.replace(',', '.'));
    if (input.value.trim() !== '' && Number.isFinite(v)) aufmassWert.value = aufmassAendern(aufmassWert.value, e0.feld, v, e0.rohteil);
  });
  input.addEventListener('blur', () => { if (eingabe === e0 && e0.input === input) eingabeSchliessen(true); });
  if (!input.isConnected) zeichnen(); // die Beschriftung kommt erst beim Zeichnen ins Dokument
  input.focus({ preventScroll: true });
  if (e0.neu) input.select();
  else input.setSelectionRange(input.value.length, input.value.length);
  e0.neu = false;
}
function eingabeSchliessen(uebernehmen) {
  const e0 = eingabe;
  if (!e0) return;
  eingabe = null;
  if (uebernehmen) aufmassSetzen(aufmassWert.value);
  else aufmassWert.value = e0.vorher;
  rohteilZeichnen();
}
function achseAusFlaeche() {
  if (flaechenInfo.value?.art !== 'Zylinder') return;
  drehAchseAus(flaechenInfo.value);
}
function aufmassSetzen(v, festlegen = true) {
  if (festlegen) formFestlegen();
  aufmassWert.value = kopie(v);
  emit('update:aufmass', kopie(v));
}

// ---- Drehkontur wie im CAM: Modell so drehen, dass die Drehachse nach rechts (Z) und die Schnittebene nach oben (X)
// zeigt, vordere Hälfte wegschneiden, Kontur (Hülle über alle Winkel) mit Eckpunkten darauf zeichnen. Z0 = rechtes Ende.
function konturBasisAus(g) {
  const l = Math.hypot(...g.achse) || 1;
  const a = g.achse.map((x) => x / l);
  const bezug = Math.abs(a[2]) < 0.9 ? [0, 0, 1] : [0, 1, 0];
  const d = bezug[0] * a[0] + bezug[1] * a[1] + bezug[2] * a[2];
  const u0 = bezug.map((x, k) => x - d * a[k]);
  const lu = Math.hypot(...u0);
  const u = u0.map((x) => x / lu);
  const n = [a[1] * u[2] - a[2] * u[1], a[2] * u[0] - a[0] * u[2], a[0] * u[1] - a[1] * u[0]];
  return { a, u, n, o: [...g.punkt] };
}
function konturEntfernen() {
  entfernen(konturObjekt);
  konturObjekt = null;
  entfernen(konturLabel);
  konturLabel = null;
  konturEcken = [];
  konturElemente = [];
  konturProfil.value = null;
  blattOffen.value = false;
}
let konturLauf = 0;
async function konturZeigen() {
  if (!modell || !konturAchse.value) return;
  const lauf = ++konturLauf;
  let b = konturBasisAus(konturAchse.value);
  konturBasis = b;
  const { a, u, n } = b;
  modell.gruppe.quaternion.setFromRotationMatrix(new THREE.Matrix4().set(a[0], a[1], a[2], 0, u[0], u[1], u[2], 0, n[0], n[1], n[2], 0, 0, 0, 0, 1));
  modell.gruppe.updateMatrixWorld(true);
  rohteilZeichnen();
  kameraWechseln(true);
  zeigen('vorne');
  darstellungAnwenden();
  konturEntfernen();
  profilInfo.value = { rechnet: true };
  await new Promise((r) => setTimeout(r, 30));
  let p = null;
  try { p = drehprofil(netzeAktuell, b.a, b.o, { flaechen: konturAchse.value.flaechen ?? null }); } catch { p = null; }
  if (lauf !== konturLauf || !konturAn.value || !modell) return;
  if (!p?.zuege.length) { profilInfo.value = { fehler: true }; return; }
  // Achse auf die genaue aus dem CAD setzen, darauf bezieht sich die Kontur
  b = konturBasisAus({ achse: p.achse, punkt: p.punkt });
  konturBasis = b;
  konturProfil.value = p;
  konturZeichnen(p, b);
  const pr = p.pruefung ?? {};
  profilInfo.value = {
    laenge: p.zMax - p.zMin, dMax: 2 * p.rMax, hinterschnitt: p.zuege.some((z) => z.verdeckt.some(Boolean)),
    genau: pr.genau ?? 0, angenaehert: pr.angenaehert ?? 0, abweichung: pr.abweichung ?? 0,
    // Selbstprüfung: alles verkettet und kein Punkt des Modells außerhalb der Kontur
    ok: !!pr.ok, cad: pr.cad ?? 0, ecken: pr.ecken ?? 0, eckenCad: pr.eckenCad ?? 0, aussen: pr.aussen ?? 0,
  };
  zeichnen();
}
function konturZeichnen(p, { a, u, n, o }) {
  const vor = (p.zMax - p.zMin + p.rMax) * 1e-4; // knapp vor der Schnittfläche
  const P = (z, r) => [0, 1, 2].map((k) => o[k] + a[k] * z + u[k] * r + n[k] * vor);
  const gruen = []; const rot = []; const orange = []; const punkte = [];
  for (const zug of p.zuege) {
    // exakt aus CAD-Fläche grün (rot bei Hinterschnitt), angenähert (keine Drehfläche, z. B. Fräsung) orange
    for (let i = 1; i < zug.punkte.length; i++) (zug.verdeckt[i - 1] ? rot : zug.genau && !zug.genau[i - 1] ? orange : gruen).push(...P(...zug.punkte[i - 1]), ...P(...zug.punkte[i]));
  }
  for (const [z, r] of p.ecken) punkte.push(...P(z, r));
  // Achsenkreuz am rechten Ende (Z0): Z entlang der Achse nach rechts, X nach oben
  const L = Math.max(p.zMax - p.zMin, p.rMax) * 0.08;
  const kreuz = [...P(p.zMax, 0), ...P(p.zMax + L, 0), ...P(p.zMax, 0), ...P(p.zMax, L)];
  const gruppe = new THREE.Group();
  const reste = [];
  const linien = (pkt, farbe) => {
    if (!pkt.length) return;
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(pkt, 3));
    const mat = new THREE.LineBasicMaterial({ color: farbe, depthTest: false, transparent: true });
    const l = new THREE.LineSegments(geo, mat);
    l.renderOrder = 12;
    gruppe.add(l);
    reste.push(geo, mat);
  };
  linien(gruen, 0x16c60c);
  linien(rot, 0xef2b2b);
  linien(orange, 0xf59e0b);
  if (punkte.length) {
    // Eckpunkte als kleine runde Punkte, unabhängig vom Zoom gleich groß
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(punkte, 3));
    const mat = new THREE.PointsMaterial({ color: 0x0f8a07, size: 6, sizeAttenuation: false, map: punktTextur(), alphaTest: 0.5, depthTest: false, transparent: true });
    const pt = new THREE.Points(geo, mat);
    pt.renderOrder = 13;
    gruppe.add(pt);
    reste.push(geo, mat);
  }
  linien(kreuz, 0x1f2933);
  for (const [text, z, r] of [['Z', p.zMax + L * 1.25, 0], ['X', p.zMax, L * 1.25]]) {
    const div = document.createElement('div');
    div.className = 'achs-kreuz';
    div.textContent = text;
    const obj = new CSS2DObject(div);
    obj.position.set(...P(z, r));
    gruppe.add(obj);
  }
  gruppe.userData.entsorgen = () => reste.forEach((x) => x.dispose());
  modell.gruppe.add(gruppe);
  konturObjekt = gruppe;
  modell.gruppe.updateMatrixWorld(true);
  const welt = (z, r) => modell.gruppe.localToWorld(new THREE.Vector3(...P(z, r)));
  konturEcken = p.ecken.map(([z, r]) => ({ welt: welt(z, r), z: z - p.zMax, d: 2 * r }));
  konturElemente = (p.elemente ?? []).map((e) => ({ ...e, welt: e.punkte.map(([z, r]) => welt(z, r)), text: elementText(e) }));
}
// Text zu einem Abschnitt der Drehkontur: Radius, Durchmesser mit Länge, Planfläche oder Schräge mit Winkel zur Achse
function elementText(e) {
  if (e.genau === false) { const p = `⌀${zahl(2 * e.von[1], 3)}${Math.abs(e.von[1] - e.bis[1]) > 5e-4 ? ` → ⌀${zahl(2 * e.bis[1], 3)}` : ''}`; return `angenähert ${p} (keine Drehfläche, z. B. Fräsung)`; }
  if (e.art === 'Bogen') return `R ${zahl(e.radius, e.radius < 1 ? 3 : 2)}`;
  const dz = Math.abs(e.bis[0] - e.von[0]); const dr = Math.abs(e.bis[1] - e.von[1]);
  const d0 = 2 * e.von[1]; const d1 = 2 * e.bis[1];
  const klein = 1e-4 * Math.max(1, Math.hypot(dz, dr) * 100);
  if (dr < klein) return `⌀${zahl(d0, 3)} · L ${zahl(dz, 3)}`;
  if (dz < klein) return `Planfläche ⌀${zahl(Math.min(d0, d1), 3)} – ⌀${zahl(Math.max(d0, d1), 3)}`;
  const winkel = (Math.atan2(dr, dz) * 180) / Math.PI;
  return `Schräge ${zahl(winkel, 2)}° zur Achse · ⌀${zahl(d0, 3)} → ⌀${zahl(d1, 3)} · L ${zahl(dz, 3)}`;
}
let punktTexturCache = null;
function punktTextur() {
  if (punktTexturCache) return punktTexturCache;
  const c = document.createElement('canvas');
  c.width = 32; c.height = 32;
  const g = c.getContext('2d');
  g.fillStyle = '#fff';
  g.beginPath(); g.arc(16, 16, 14, 0, 2 * Math.PI); g.fill();
  punktTexturCache = new THREE.CanvasTexture(c);
  return punktTexturCache;
}
function konturAus() {
  konturLauf++;
  konturEntfernen();
  konturBasis = null;
  profilInfo.value = null;
  if (!modell) return;
  modell.gruppe.quaternion.identity();
  modell.gruppe.rotation.set(-Math.PI / 2, 0, 0);
  modell.gruppe.updateMatrixWorld(true);
  rohteilZeichnen();
  darstellungAnwenden();
  kameraWechseln(false);
  zeigen('iso');
}
// Drehkontur unter dem Zeiger: am Eckpunkt Z (ab rechtem Ende) und X als Durchmesser, auf einem Abschnitt dessen Maß
// (Radius, Durchmesser und Länge, Schräge mit Winkel). Der Abschnitt wird dabei kräftiger nachgezogen.
function konturHover(e) {
  if (!konturEcken.length && !konturElemente.length) return;
  const r = renderer.domElement.getBoundingClientRect();
  const mx = e.clientX - r.left; const my = e.clientY - r.top;
  const bild = (w) => { const v = w.clone().project(kamera); return [((v.x + 1) / 2) * r.width, ((1 - v.y) / 2) * r.height]; };
  let best = null;
  for (const k of konturEcken) {
    const [x, y] = bild(k.welt);
    const px = Math.hypot(x - mx, y - my);
    if (px < 8 && (!best || px < best.px)) best = { ziel: k, px, text: `Z ${zahl(k.z, 3)} · X ⌀${zahl(k.d, 3)}`, ort: k.welt };
  }
  if (!best) {
    for (const el of konturElemente) {
      const pk = el.welt.map(bild);
      for (let i = 1; i < pk.length; i++) {
        const [ax, ay] = pk[i - 1]; const [bx, by] = pk[i];
        const l2 = (bx - ax) ** 2 + (by - ay) ** 2 || 1;
        const t = Math.max(0, Math.min(1, ((mx - ax) * (bx - ax) + (my - ay) * (by - ay)) / l2));
        const px = Math.hypot(ax + t * (bx - ax) - mx, ay + t * (by - ay) - my);
        if (px < 6 && (!best || px < best.px)) best = { ziel: el, px, text: el.text, ort: el.welt.length === 2 ? el.welt[0].clone().lerp(el.welt[1], 0.5) : el.welt[Math.floor(el.welt.length / 2)] };
      }
    }
  }
  if (best?.ziel === konturLabel?.userData.ziel) return;
  entfernen(konturLabel);
  konturLabel = null;
  if (best) {
    const gruppe = new THREE.Group();
    const div = document.createElement('div');
    div.className = 'mess-beschriftung fang';
    div.textContent = best.text;
    const label = new CSS2DObject(div);
    label.position.copy(best.ort);
    gruppe.add(label);
    if (best.ziel.welt?.length > 1) {
      // Abschnitt hervorheben
      const pkt = [];
      for (let i = 1; i < best.ziel.welt.length; i++) pkt.push(...best.ziel.welt[i - 1].toArray(), ...best.ziel.welt[i].toArray());
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.Float32BufferAttribute(pkt, 3));
      const mat = new THREE.LineBasicMaterial({ color: 0x2563eb, depthTest: false, transparent: true });
      const linie = new THREE.LineSegments(geo, mat);
      linie.renderOrder = 14;
      gruppe.add(linie);
      gruppe.userData.entsorgen = () => { geo.dispose(); mat.dispose(); };
    }
    konturLabel = gruppe;
    konturLabel.userData.ziel = best.ziel;
    szene.add(konturLabel);
  }
  zeichnen();
}

// ---- Schnitt und Röntgen
function darstellungAnwenden() {
  if (!modell) return;
  const s = schnitt.value;
  if (s.an) {
    const box = new THREE.Box3();
    for (const n of netzeAktuell) for (let i = 0; i < n.position.length; i += 3) box.expandByPoint(new THREE.Vector3(n.position[i], n.position[i + 1], n.position[i + 2]));
    const k = { X: 0, Y: 1, Z: 2 }[s.achse];
    const lo = box.min.getComponent(k);
    const hi = box.max.getComponent(k);
    const normale = new THREE.Vector3().setComponent(k, s.umgekehrt ? 1 : -1);
    const lage = lo + (hi - lo) * s.anteil;
    // Ebene in CAD-Koordinaten, dann in Welt-Koordinaten (das Modell ist gedreht)
    schnittEbene.set(normale, s.umgekehrt ? -lage : lage).applyMatrix4(modell.gruppe.matrixWorld);
  }
  const kontur = konturAn.value && halbschnitt.value && konturBasis;
  if (kontur) {
    // vordere Hälfte (zum Betrachter) wegschneiden: die Kontur liegt dann genau auf der Schnittfläche
    const { n, o } = konturBasis;
    konturEbene.setFromNormalAndCoplanarPoint(new THREE.Vector3(-n[0], -n[1], -n[2]), new THREE.Vector3(...o)).applyMatrix4(modell.gruppe.matrixWorld);
  }
  const ebenen = kontur ? [konturEbene] : s.an ? [schnittEbene] : [];
  aktiveEbenen = ebenen;
  const geschnitten = ebenen.length > 0;
  modell.netze.forEach((m, i) => {
    m.material.clippingPlanes = ebenen;
    m.material.side = geschnitten ? THREE.FrontSide : THREE.DoubleSide;
    m.material.transparent = roentgen.value;
    m.material.opacity = roentgen.value ? 0.16 : 1;
    m.material.depthWrite = !roentgen.value;
    m.material.needsUpdate = true;
    const r = modell.rueckseiten[i];
    r.visible = geschnitten && !roentgen.value;
    r.material.clippingPlanes = ebenen;
    r.material.color.set(kontur ? 0x9aa3ad : 0xd4242a); // Schnittfläche der Drehkontur grau wie im CAM
  });
  modell.kanten.children.forEach((k) => { k.material.clippingPlanes = ebenen; k.material.opacity = roentgen.value ? 0.9 : 0.55; });
  if (hervorhebung) hervorhebung.material.clippingPlanes = ebenen;
  zeichnen();
}

onMounted(() => {
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  renderer.localClippingEnabled = true;
  renderer.domElement.className = 'block h-full w-full';
  huelle.value.appendChild(renderer.domElement);
  renderer2d = new CSS2DRenderer();
  renderer2d.domElement.className = 'pointer-events-none absolute inset-0';
  huelle.value.appendChild(renderer2d.domElement);
  szene = new THREE.Scene();
  lichter(szene);
  perspektive = new THREE.PerspectiveCamera(35, 1, 0.1, 10000);
  parallel = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 10000);
  kamera = perspektive;
  steuerung = new OrbitControls(kamera, renderer.domElement);
  steuerung.zoomToCursor = true; // Mausrad zoomt zur Stelle unter dem Zeiger, nicht zur Bildmitte
  steuerung.addEventListener('change', zeichnen);
  renderer.domElement.addEventListener('pointerdown', runter, { capture: true }); // vor OrbitControls: Ziehen am Pfeil
  renderer.domElement.addEventListener('pointerup', hoch);
  renderer.domElement.addEventListener('pointermove', bewegen);
  renderer.domElement.addEventListener('pointerleave', mausWeg);
  beobachter = new ResizeObserver(groesseAnpassen);
  beobachter.observe(huelle.value);
  laden();
});

onBeforeUnmount(() => {
  aktiv = false;
  cancelAnimationFrame(hoverPlan);
  beobachter?.disconnect();
  steuerung?.dispose();
  modellEntfernen();
  renderer?.dispose();
  renderer?.forceContextLoss();
  renderer = null;
});

watch(() => props.url, laden);
watch(kantenAn, (an) => { if (modell) { modell.kanten.visible = an; zeichnen(); } });
watch(vollbild, () => nextTick(groesseAnpassen));
watch([rohteilAn, rohteil, richtungenAn], rohteilZeichnen);
watch([schnitt, roentgen, halbschnitt], darstellungAnwenden, { deep: true });
watch(konturAn, (an) => (an ? konturZeigen() : konturAus()));
watch(konturAchse, () => { if (konturAn.value) konturZeigen(); });
watch(werkzeug, () => { messung.value = []; flaechenInfo.value = null; kantenInfo.value = null; hoverZeichnen(null, null); messungZeichnen(); hervorhebungZeichnen(); });
useEventListener(window, 'keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (ziehen) { aufmassWert.value = aufmassAendern(aufmassWert.value, ziehen.feld, ziehen.start, ziehen.rohteil); ziehen = null; aufmassSetzen(aufmassWert.value); return; }
  if (ausrichtWahl.value) { ausrichtWahl.value = ''; hinweis.value = ''; if (!ausrichtung.value?.basis) ausrichtung.value = null; } else if (achseWaehlen.value) { achseWaehlen.value = false; hinweis.value = ''; } else if (vollbild.value) vollbild.value = false;
  else if (messung.value.length || flaechenInfo.value || kantenInfo.value) { messung.value = []; flaechenInfo.value = null; kantenInfo.value = null; messungZeichnen(); hervorhebungZeichnen(); }
});

const mm = (v) => zahl(v, v < 10 ? 2 : 1);
const kg = (v) => `${zahl(v, v < 1 ? 3 : 2)} kg`;
const cm3 = (v) => `${zahl(v / 1000, 1)} cm³`;
</script>

<template>
  <div class="h-full">
    <Teleport to="body" :disabled="!vollbild">
      <div ref="flaecheEl" class="modell-flaeche overflow-hidden border border-line" :class="[vollbild ? 'fixed inset-3 z-50 rounded-3xl shadow-2xl' : 'relative h-full rounded-2xl', konturAn && stand === 'bereit' ? 'mit-kontur' : '']" :style="{ '--unten': `${leisteHoehe}px`, '--rechts': `${leisteRechts}px` }">
        <div ref="huelle" class="absolute left-0 top-0" :style="{ bottom: `${leisteHoehe}px`, right: `${leisteRechts}px` }" :class="griffUnter ? 'cursor-grab active:cursor-grabbing' : werkzeug === 'messen' || achseWaehlen || ausrichtWahl ? 'cursor-crosshair' : ''" />

        <!-- Kopf: Ansichten und Werkzeuge links, Datei-Knöpfe rechts; bei wenig Platz umbrechen statt überlappen.
             Darunter Schnitt, Hinweis bzw. „Drehfrästeil erkannt“ im Fluss. -->
        <div class="kopf">
          <BauteilInfo v-if="vollbild && info.length" :info="info" class="karte w-full !px-4 !py-2" />
          <div class="kopfzeile">
            <div v-if="stand === 'bereit'" class="werkzeug flex-wrap">
              <button v-for="(a, k) in ANSICHTEN" :key="k" class="knopf" :class="ansicht === k ? 'aktiv' : ''" @click="zeigen(k)">{{ a.label }}</button>
              <span class="mx-0.5 w-px self-stretch bg-line" />
              <button class="knopf" :class="kantenAn ? 'aktiv' : ''" title="Kanten ein-/ausblenden" @click="kantenAn = !kantenAn"><Spline :size="15" /></button>
              <button class="knopf" title="Modell einpassen" @click="zeigen(ansicht)"><Scan :size="15" /></button>
              <span class="mx-0.5 w-px self-stretch bg-line" />
              <button class="knopf" :class="werkzeug === 'flaeche' ? 'aktiv' : ''" title="Anklicken zeigt das Maß: Kante (Länge, Radius, Durchmesser) oder Fläche (Bohrung, Welle, Rundung, Ebene)" @click="werkzeug = 'flaeche'"><MousePointerClick :size="15" /></button>
              <button class="knopf" :class="werkzeug === 'messen' ? 'aktiv' : ''" title="Abstand messen: fängt Endpunkte, Kantenmitten, Kreis- und Bohrungsmitten und Flächen" @click="werkzeug = 'messen'"><Ruler :size="15" /></button>
              <button class="knopf" :class="rohteilAn ? 'aktiv' : ''" :title="rohteilAn ? 'Rohteil ausblenden (Modell ohne Rohteil, Drehachse und Maße)' : 'Rohteil einblenden: Quader oder Rundmaterial mit Aufmaß und Gewicht'" @click="rohteilUmschalten"><span class="flex items-center gap-1"><Box :size="15" /><span class="text-[11px]">Rohteil</span></span></button>
              <button class="knopf" :class="schnitt.an ? 'aktiv' : ''" title="Schnitt: Modell entlang einer Achse aufschneiden" @click="schnitt.an = !schnitt.an"><Scissors :size="15" /></button>
              <button class="knopf" :class="konturAn ? 'aktiv' : ''" :disabled="!konturAchse" :title="konturAchse ? 'Drehkontur wie im CAM: Achse waagerecht, Halbschnitt, Kontur mit Eckpunkten und Hinterschnitten' : 'Drehkontur: keine Drehachse erkannt (Durchmesser anklicken, dann Als Drehachse verwenden)'" @click="konturAn = !konturAn"><Disc :size="15" /></button>
              <button class="knopf" :class="roentgen ? 'aktiv' : ''" title="Röntgen: Außenhaut durchsichtig, Bohrungen und Innenkonturen sichtbar" @click="roentgen = !roentgen"><ScanEye :size="15" /></button>
            </div>
            <div class="werkzeug ml-auto">
              <button v-if="stand === 'bereit' && !nurAnsehen" class="knopf" title="Aktuelle Ansicht als Vorschaubild des Bauteils übernehmen" @click="alsVorschau"><ImagePlus :size="15" /></button>
              <FusionKnopf :url="url" :name="name" :rohteil="rohteilAn && rohteil ? fusionRohteil(rohteil, rohteilText(rohteil)) : null" />
              <a class="knopf" :href="url" :download="name || true" title="STEP-Datei herunterladen"><Download :size="15" /></a>
              <button v-if="fensterKnopf" class="knopf" title="Im eigenen Fenster zeigen (auf den zweiten Bildschirm ziehen)" @click="emit('fenster')"><MonitorUp :size="15" /></button>
              <button class="knopf" :title="vollbild ? 'Vollbild verlassen (Esc)' : 'Vollbild'" @click="vollbild = !vollbild"><Minimize2 v-if="vollbild" :size="15" /><Maximize2 v-else :size="15" /></button>
            </div>
          </div>

          <!-- Schnitt -->
          <div v-if="stand === 'bereit' && schnitt.an" class="karte w-60">
            <div class="mb-1.5 flex items-center gap-1 text-xs font-medium"><Scissors :size="13" class="text-accent" /> Schnitt
              <span class="ml-auto flex gap-0.5"><button v-for="a in ['X', 'Y', 'Z']" :key="a" class="knopf !h-6 !min-w-6" :class="schnitt.achse === a ? 'aktiv' : ''" @click="schnitt.achse = a">{{ a }}</button></span>
          </div>
            <input v-model.number="schnitt.anteil" type="range" min="0" max="1" step="0.005" class="w-full accent-[var(--accent)]" />
            <button class="mt-1 text-[11px] text-mute hover:text-ink" @click="schnitt.umgekehrt = !schnitt.umgekehrt">Andere Seite zeigen</button>
          </div>

          <!-- Hinweis beim Wählen der Drehachse, sonst „Drehfrästeil erkannt“ -->
          <div v-if="stand === 'bereit' && (achseWaehlen || ausrichtWahl || hinweis)" class="karte self-center text-xs">
            <span class="flex items-center gap-1.5"><Crosshair :size="13" class="text-accent" /> {{ hinweisText }}</span>
          </div>
          <div v-else-if="stand === 'bereit' && dreh?.istDrehteil && !schnitt.an" class="drehmarke flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium" :title="`Gedrehte Flächen um die Hauptachse: ${Math.round(dreh.anteil * 100)} % der Oberfläche`">
            <RotateCw :size="12" /> Drehfrästeil erkannt · ⌀{{ mm(dreh.haupt.aussenDurchmesser) }}
          </div>
        </div>

        <!-- Drehkontur -->
        <div v-if="konturAn && stand === 'bereit'" class="karte absolute z-[5] flex -translate-x-1/2 flex-wrap items-center gap-x-3 gap-y-1 !py-1.5 text-xs" :style="{ bottom: `${leisteHoehe + 12}px`, left: `calc((100% - ${leisteRechts}px) / 2)` }">
          <span class="flex items-center gap-1 font-semibold"><Disc :size="13" class="text-accent" /> Drehkontur</span>
          <span v-if="profilInfo?.rechnet" class="flex items-center gap-1 text-mute"><Loader :size="12" class="animate-spin" /> rechnet …</span>
          <span v-else-if="profilInfo?.fehler" class="text-warn">ließ sich nicht berechnen</span>
          <template v-else-if="profilInfo">
            <span class="tnum text-mute">L {{ mm(profilInfo.laenge) }} · ⌀ max {{ mm(profilInfo.dMax) }}</span>
            <span class="inline-flex items-center gap-1" :class="profilInfo.hinterschnitt ? 'font-medium text-[#ef2b2b]' : 'text-mute'"><i class="inline-block h-0.5 w-4" :class="profilInfo.hinterschnitt ? 'bg-[#ef2b2b]' : 'bg-[#16c60c]'" /> {{ profilInfo.hinterschnitt ? 'Hinterschnitt (rot)' : 'kein Hinterschnitt' }}</span>
            <span class="tnum" :class="profilInfo.ok ? 'text-ok' : 'font-medium text-warn'" :title="`${profilInfo.cad} von ${profilInfo.genau} Elementen haben genau die Maße aus der STEP-Datei, die übrigen sind aus dem Netz ausgeglichen (größte Abweichung ${zahl(profilInfo.abweichung, 4)} mm). ${profilInfo.eckenCad} von ${profilInfo.ecken} Ecken liegen auf Kreiskanten des CAD-Modells. Gegenprobe: ${profilInfo.aussen > 0.001 ? `ein Punkt des Modells liegt ${zahl(profilInfo.aussen, 3)} mm außerhalb` : 'kein Punkt des Modells liegt außerhalb der Kontur'}.`">
              {{ profilInfo.genau }} Elemente {{ profilInfo.cad === profilInfo.genau ? 'exakt aus dem CAD' : `(± ${zahl(Math.max(profilInfo.abweichung, 0.0001), 4)} mm)` }}{{ profilInfo.ok ? '' : ' · bitte prüfen' }}
            </span>
            <span v-if="profilInfo.angenaehert" class="inline-flex items-center gap-1 font-medium text-[#d97706]" title="Hier liegt keine Drehfläche (z. B. eine Fräsung): die Kontur zeigt den Umriss beim Drehen aus dem Netz, nicht aus CAD-Geometrie"><i class="inline-block h-0.5 w-4 bg-[#f59e0b]" /> {{ profilInfo.angenaehert }} angenähert</span>
          </template>
          <label class="inline-flex cursor-pointer items-center gap-1 text-mute"><input v-model="halbschnitt" type="checkbox" class="accent-[var(--accent)]" /> Halbschnitt</label>
          <span class="text-[10px] text-mute">Punkt überfahren: Z ab rechtem Ende, X als ⌀ · Linie überfahren: Radius, Schräge, Länge</span>
          <button v-if="konturProfil" class="btn btn-primary !py-1 text-xs" title="Alle Punkte mit X (Durchmesser) und Z, messen, drucken, DXF und Kontur für die Steuerung" @click="blattOffen = true"><TableProperties :size="13" /> Maße und Programm</button>
          <button class="text-mute hover:text-ink" title="Drehkontur schließen" @click="konturAn = false"><X :size="13" /></button>
        </div>

        <!-- Angeklickte Fläche -->
        <div v-if="flaechenInfo" class="karte unten max-w-[16rem]">
          <button class="absolute right-1.5 top-1.5 text-mute hover:text-ink" title="Schließen (Esc)" @click="flaechenInfo = null; hervorhebungZeichnen()"><X :size="13" /></button>
          <template v-if="flaechenInfo.art === 'Zylinder' && flaechenInfo.rundung">
            <div class="text-[11px] text-mute">Rundung {{ flaechenInfo.bohrung ? '(innen)' : '(außen)' }}</div>
            <div class="text-lg font-semibold tnum">R {{ zahl(flaechenInfo.radius, 2) }} mm</div>
            <div class="text-xs text-mute tnum">⌀ {{ zahl(flaechenInfo.durchmesser, 2) }} · {{ zahl(flaechenInfo.umlauf, 0) }}° · Länge {{ zahl(flaechenInfo.laenge, 2) }} mm</div>
          </template>
          <template v-else-if="flaechenInfo.art === 'Zylinder'">
            <div class="text-[11px] text-mute">{{ flaechenInfo.bohrung ? 'Bohrung' : 'Welle / Außendurchmesser' }}</div>
            <div class="text-lg font-semibold tnum">⌀ {{ zahl(flaechenInfo.durchmesser, 2) }} mm</div>
            <div class="text-xs text-mute tnum">R {{ zahl(flaechenInfo.radius, 2) }} · Länge {{ zahl(flaechenInfo.laenge, 2) }} mm</div>
            <button class="mt-1.5 inline-flex items-center gap-1 text-[11px] text-accent hover:underline" @click="achseAusFlaeche"><RotateCw :size="11" /> Als Drehachse verwenden</button>
          </template>
          <template v-else-if="flaechenInfo.art === 'Rundung'">
            <div class="text-[11px] text-mute">{{ flaechenInfo.kugel ? 'Kugelfläche' : 'Rundung' }} {{ flaechenInfo.aussen ? '(außen)' : '(innen, Hohlkehle)' }}</div>
            <div class="text-lg font-semibold tnum">R {{ zahl(flaechenInfo.radius, 2) }} mm</div>
            <div class="text-xs text-mute tnum">Fläche {{ zahl(flaechenInfo.flaeche, 2) }} mm²</div>
          </template>
          <template v-else-if="flaechenInfo.art === 'Kegel'">
            <div class="text-[11px] text-mute">Kegel / Fase</div>
            <div class="text-lg font-semibold tnum">{{ zahl(flaechenInfo.winkel, 1) }}° zur Achse</div>
            <div class="text-xs text-mute tnum">⌀ {{ zahl(flaechenInfo.durchmesserMin, 2) }} – {{ zahl(flaechenInfo.durchmesserMax, 2) }} · Länge {{ zahl(flaechenInfo.laenge, 2) }} mm · {{ zahl(90 - flaechenInfo.winkel, 1) }}° zur Planfläche · Öffnungswinkel {{ zahl(2 * flaechenInfo.winkel, 1) }}°</div>
          </template>
          <template v-else-if="flaechenInfo.art === 'Ebene'">
            <div class="text-[11px] text-mute">Ebene Fläche</div>
            <div class="text-sm font-semibold tnum">{{ zahl(flaechenInfo.flaeche / 100, 2) }} cm²</div>
          </template>
          <template v-else>
            <div class="text-[11px] text-mute">Freiformfläche</div>
            <div class="text-sm font-semibold tnum">{{ zahl(flaechenInfo.flaeche / 100, 2) }} cm²</div>
          </template>
        </div>

        <!-- Angeklickte Kante: Länge, Radius oder Durchmesser -->
        <div v-if="kantenInfo" class="karte unten max-w-[16rem]">
          <button class="absolute right-1.5 top-1.5 text-mute hover:text-ink" title="Schließen (Esc)" @click="kantenInfo = null; hervorhebungZeichnen()"><X :size="13" /></button>
          <template v-if="kantenInfo.art === 'Kreis'">
            <div class="text-[11px] text-mute">Kreiskante</div>
            <div class="text-lg font-semibold tnum">⌀ {{ zahl(2 * kantenInfo.radius, 2) }} mm</div>
            <div class="text-xs text-mute tnum">R {{ zahl(kantenInfo.radius, 2) }} · Umfang {{ zahl(kantenInfo.laenge, 2) }} mm</div>
          </template>
          <template v-else-if="kantenInfo.art === 'Bogen'">
            <div class="text-[11px] text-mute">Bogen</div>
            <div class="text-lg font-semibold tnum">R {{ zahl(kantenInfo.radius, 2) }} mm</div>
            <div class="text-xs text-mute tnum">⌀ {{ zahl(2 * kantenInfo.radius, 2) }} · {{ zahl((kantenInfo.winkel * 180) / Math.PI, 1) }}° · Bogenlänge {{ zahl(kantenInfo.laenge, 2) }} mm</div>
          </template>
          <template v-else>
            <div class="text-[11px] text-mute">{{ kantenInfo.art === 'Gerade' ? 'Gerade Kante' : 'Kurve' }}</div>
            <div class="text-lg font-semibold tnum">{{ zahl(kantenInfo.laenge, 2) }} mm</div>
            <div v-if="kantenInfo.art === 'Gerade'" class="text-xs text-mute tnum">ΔX {{ mm(Math.abs(kantenInfo.ende[0] - kantenInfo.start[0])) }} · ΔY {{ mm(Math.abs(kantenInfo.ende[1] - kantenInfo.start[1])) }} · ΔZ {{ mm(Math.abs(kantenInfo.ende[2] - kantenInfo.start[2])) }}</div>
          </template>
        </div>

        <!-- Messung -->
        <div v-if="werkzeug === 'messen' && stand === 'bereit'" class="karte unten max-w-[18rem]">
          <div class="flex items-center gap-1 text-xs font-medium"><Ruler :size="13" class="text-accent" /> Abstand messen</div>
          <p v-if="!messErgebnis" class="mt-0.5 text-[11px] text-mute">{{ messung.length ? `${fangText(messung[0])} – jetzt die zweite Stelle anklicken …` : 'Fängt Endpunkte, Kantenmitten, Kreis- und Bohrungsmitten sowie Flächen. Erste Stelle anklicken.' }}</p>
          <template v-else>
            <div class="text-lg font-semibold tnum">{{ mm(messErgebnis.gesamt) }} mm</div>
            <div class="text-[11px] text-mute tnum">{{ messErgebnis.art }} · ΔX {{ mm(messErgebnis.dx) }} · ΔY {{ mm(messErgebnis.dy) }} · ΔZ {{ mm(messErgebnis.dz) }}</div>
            <div class="text-[11px] text-mute">{{ messung.map(fangText).join(' → ') }}</div>
          </template>
        </div>

        <!-- Rohteil: bei breiter Ansicht als Spalte rechts, sonst als eine Zeile unter dem Modell (Einstellungen zum Aufklappen) -->
        <div v-if="rohteilAn && rohteil" ref="leiste" class="rohleiste absolute text-xs" :class="seitlich ? 'seitlich' : 'unten-leiste'">
          <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span class="flex items-center gap-1 font-medium"><Box :size="13" class="text-accent" /> Rohteil<span v-if="!rohteilWahl" class="text-[10px] font-normal text-mute">(Vorschlag)</span></span>
            <span class="text-sm font-semibold tnum">{{ rohteilText(rohteil) }} mm</span>
            <template v-if="!detailsZeigen">
              <span class="text-mute">Aufmaß {{ aufmassText(aufmassWert, rohteil.art) }}</span>
              <strong v-if="dichte" class="tnum">{{ kg(rohGewicht) }}<template v-if="dichteGeschaetzt">*</template></strong>
            </template>
            <span v-if="!seitlich" class="ml-auto flex items-center gap-1.5">
              <button class="knopf !h-6 !text-[11px]" :class="rohOffen ? 'aktiv' : ''" :title="rohOffen ? 'Einstellungen zuklappen' : 'Form, Drehachse, Aufmaß und Gewicht einstellen'" @click="rohOffen = !rohOffen"><span class="flex items-center gap-1">{{ rohOffen ? 'Weniger' : 'Einstellen' }} <ChevronDown :size="12" :class="rohOffen ? 'rotate-180' : ''" /></span></button>
              <button v-if="!nurAnsehen" class="btn !py-0.5 text-xs" title="Form, Maße und Gewicht ins Rohmaterial des Bauteils übernehmen" @click="rohteilUebernehmen"><ArrowDownToLine :size="13" /> Übernehmen</button>
            </span>
          </div>
          <span v-if="rohteil.kleiner" class="text-[11px] text-warn">Die feste Rohteilgröße ist kleiner als das Bauteil.</span>
          <template v-if="detailsZeigen">
            <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span class="flex flex-wrap gap-0.5">
                <button class="knopf !h-6" :class="rohteilWahl === '' ? 'aktiv' : ''" title="Kleinstes Rohteil" @click="rohteilWahl = ''">Auto</button>
                <button class="knopf !h-6" :class="rohteilWahl === 'Quader' ? 'aktiv' : ''" @click="rohteilWahl = 'Quader'">Quader</button>
                <button v-for="a in ['X', 'Y', 'Z']" :key="a" class="knopf !h-6" :class="rohteilWahl === a ? 'aktiv' : ''" :title="`Rundmaterial, Achse ${a}`" @click="rohteilWahl = a">⌀ {{ a }}</button>
                <button v-if="drehAchse" class="knopf !h-6" :class="rohteilWahl === 'Drehen' ? 'aktiv' : ''" title="Drehfräs-Rohteil: Rundmaterial mittig auf der Drehachse" @click="rohteilWahl = 'Drehen'"><span class="flex items-center gap-1"><RotateCw :size="12" /> Drehen</span></button>
              </span>
              <button class="knopf !h-6 !text-[11px]" title="Rohteil neu berechnen: Auto (kleinstes Rohteil), ohne Aufmaß, an den CAD-Achsen" @click="neuBerechnen"><span class="flex items-center gap-1"><RotateCcw :size="12" /> Neu berechnen</span></button>
            </div>
            <!-- Drehachse: automatisch erkannt oder Referenz-Durchmesser anklicken; Durchmesser als Hülle oder Drehdurchmesser -->
            <div v-if="istDrehen && drehAchse" class="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg bg-surface2 px-2 py-1">
              <span class="text-mute">Drehachse</span>
              <span class="font-medium">{{ drehReferenz ? 'aus angeklicktem Durchmesser' : 'automatisch erkannt' }}</span>
              <button class="knopf !h-6 !text-[11px]" :class="achseWaehlen ? 'aktiv' : ''" title="Einen Durchmesser anklicken, dessen Achse als Drehachse gilt (z. B. wenn eine Fräskontur die Erkennung stört)" @click="achseWaehlenUm"><span class="flex items-center gap-1"><Crosshair :size="12" /> {{ achseWaehlen ? 'Jetzt Durchmesser anklicken …' : 'Referenz anklicken' }}</span></button>
              <button v-if="drehReferenz && dreh?.haupt" class="text-[11px] text-mute hover:text-ink hover:underline" @click="automatischeAchse">wieder automatisch</button>
              <span v-if="drehAchse.aussenDurchmesser" class="flex gap-0.5" :class="seitlich ? '' : 'ml-auto'" role="radiogroup" aria-label="Durchmesser des Rohteils">
                <button class="knopf !h-6 !text-[11px]" :class="drehDurchmesser === 'huelle' ? 'aktiv' : ''" title="Alles, was absteht (auch Fräskonturen), muss ins Rohteil" @click="drehDurchmesser = 'huelle'">Hülle ⌀{{ mm(huelleDurchmesser) }}</button>
                <button class="knopf !h-6 !text-[11px]" :class="drehDurchmesser === 'drehen' ? 'aktiv' : ''" title="Größter gedrehter Durchmesser auf dieser Achse, abstehende Fräskonturen zählen nicht" @click="drehDurchmesser = 'drehen'">Drehdurchmesser ⌀{{ mm(drehAchse.aussenDurchmesser) }}</button>
              </span>
              <span v-if="huelleGroesser && drehDurchmesser === 'huelle'" class="w-full text-[11px] text-warn">Etwas steht über den Drehdurchmesser hinaus, z. B. eine Fräskontur.</span>
            </div>
            <!-- Quader ausrichten: Fläche als Z-Ebene, Kante als X-Richtung (wie in Fusion) -->
            <div v-if="rohteil.art === 'Quader' || ausrichtWahl" class="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg bg-surface2 px-2 py-1">
              <span class="text-mute">Ausrichtung</span>
              <span class="font-medium">{{ ausrichtung?.basis && rohteilWahl === 'Quader' ? (ausrichtung.x ? 'Fläche (Z) und Kante (X)' : 'Fläche (Z), X automatisch') : 'CAD-Achsen' }}</span>
              <button class="knopf !h-6 !text-[11px]" :class="ausrichtWahl ? 'aktiv' : ''" title="Eine ebene Fläche als Z-Ebene und eine Kante als X-Richtung anklicken; der Quader richtet sich danach aus" @click="ausrichtenUm"><span class="flex items-center gap-1"><Crosshair :size="12" /> {{ ausrichtWahl === 'z' ? 'Jetzt Fläche (Z) anklicken …' : ausrichtWahl === 'x' ? 'Jetzt Kante (X) anklicken …' : 'Fläche + Kante wählen' }}</span></button>
              <button v-if="ausrichtung" class="text-[11px] text-mute hover:text-ink hover:underline" @click="ausrichtungZuruecksetzen">wieder CAD-Achsen</button>
            </div>
            <AufmassEingabe class="w-full" :model-value="aufmassWert" :form="rohteil.art" :rohteil="rohteil" @update:model-value="aufmassSetzen">
              <button type="button" class="knopf !h-6 !text-[11px]" :class="richtungenAn ? 'aktiv' : ''" title="Richtungspfeile am Rohteil zeigen (X rot, Y grün, Z blau)" @click="richtungenAn = !richtungenAn">Richtungen</button>
            </AufmassEingabe>
            <span class="text-mute tnum" :title="dichte && dichteGeschaetzt ? `Dichte geschätzt (${zahl(dichte, 2)} kg/dm³), bitte am Rohmaterial in den Stammdaten pflegen` : ''">
              Fertig {{ cm3(kennwerte.volumen) }}<template v-if="dichte"> · {{ kg(fertigGewicht) }}</template> · Roh {{ cm3(rohteil.volumen) }}<template v-if="dichte"> · <strong class="text-ink">{{ kg(rohGewicht) }}</strong><template v-if="dichteGeschaetzt">*</template></template>
            </span>
            <span v-if="!dichte" class="text-mute">Für das Gewicht ein Rohmaterial mit Dichte wählen.</span>
            <button v-if="!nurAnsehen && seitlich" class="btn mt-auto justify-center !py-1 text-xs" title="Form, Maße und Gewicht ins Rohmaterial des Bauteils übernehmen" @click="rohteilUebernehmen"><ArrowDownToLine :size="13" /> Rohteil übernehmen</button>
          </template>
        </div>
        <div v-else-if="masse" class="absolute bottom-3 left-3 rounded-lg bg-surface/85 px-2.5 py-1 text-xs shadow-sm backdrop-blur tnum" title="Größe des umschließenden Quaders (X × Y × Z)">
          {{ mm(masse.x) }} × {{ mm(masse.y) }} × {{ mm(masse.z) }} mm
        </div>

        <div v-if="stand === 'laedt'" class="absolute inset-0 grid place-items-center">
          <div class="flex items-center gap-2 rounded-xl bg-surface/85 px-3.5 py-2 text-sm text-mute shadow-sm backdrop-blur"><Loader :size="15" class="animate-spin" /> 3D-Modell wird gelesen …</div>
        </div>
        <div v-else-if="stand === 'fehler'" class="absolute inset-0 grid place-items-center p-6 text-center">
          <div><AlertTriangle :size="22" class="mx-auto text-accent" /><p class="mt-2 text-sm">{{ fehler }}</p></div>
        </div>
      </div>
    </Teleport>
    <DrehkonturBlatt v-if="blattOffen && konturProfil" :profil="konturProfil" :name="name" @schliessen="blattOffen = false" />
    <div v-if="vollbild" class="grid h-full place-items-center rounded-2xl border border-dashed border-line text-xs text-mute">Im Vollbild geöffnet</div>
  </div>
</template>

<style scoped>
.modell-flaeche { background: radial-gradient(ellipse at 30% 15%, var(--surface), var(--surface-2) 70%); }
.kopf { position: absolute; left: 0.75rem; right: calc(var(--rechts, 0px) + 0.75rem); top: 0.75rem; z-index: 4; display: flex; flex-direction: column; align-items: flex-start; gap: 0.5rem; pointer-events: none; }
.kopf > *, .kopfzeile > * { pointer-events: auto; }
.kopf > .karte { position: relative; }
.kopfzeile { display: flex; width: 100%; flex-wrap: wrap; align-items: flex-start; gap: 0.5rem; pointer-events: none !important; }
.werkzeug { display: flex; gap: 0.15rem; border-radius: 0.8rem; padding: 0.2rem; background: color-mix(in srgb, var(--surface) 85%, transparent); box-shadow: 0 1px 3px rgb(0 0 0 / 0.08); backdrop-filter: blur(6px); }
.karte.unten { bottom: calc(var(--unten, 0px) + 0.75rem); right: calc(var(--rechts, 0px) + 0.75rem); }
.mit-kontur .karte.unten { bottom: calc(var(--unten, 0px) + 4.5rem); } /* über der Leiste der Drehkontur */
.rohleiste { display: flex; flex-direction: column; gap: 0.4rem; background: color-mix(in srgb, var(--surface) 96%, transparent); backdrop-filter: blur(6px); }
.rohleiste.unten-leiste { left: 0; right: 0; bottom: 0; max-height: 60%; overflow-y: auto; border-top: 1px solid var(--line); padding: 0.45rem 0.75rem; }
.rohleiste.seitlich { top: 0; right: 0; bottom: 0; width: 19rem; overflow-y: auto; overflow-x: hidden; border-left: 1px solid var(--line); padding: 0.75rem; gap: 0.6rem; }
.karte { position: absolute; border-radius: 0.8rem; padding: 0.55rem 0.7rem; background: color-mix(in srgb, var(--surface) 92%, transparent); box-shadow: 0 2px 8px rgb(0 0 0 / 0.1); backdrop-filter: blur(6px); }
.knopf { display: grid; grid-auto-flow: column; place-items: center; white-space: nowrap; height: 1.85rem; min-width: 1.85rem; padding: 0 0.5rem; border-radius: 0.6rem; font-size: 0.72rem; color: var(--mute); }
.knopf:hover { background: var(--surface-2); color: var(--ink); }
.knopf.aktiv { background: var(--accent-soft); color: var(--accent); }
.drehmarke { color: var(--ok); background: color-mix(in srgb, var(--ok) 14%, var(--surface)); }
:deep(.achs-beschriftung) { padding: 0.05rem 0.35rem; border-radius: 0.35rem; color: #fff; font-size: 0.68rem; font-weight: 700; white-space: nowrap; box-shadow: 0 1px 3px rgb(0 0 0 / 0.25); font-variant-numeric: tabular-nums; }
:deep(.achs-beschriftung.bearbeitbar) { pointer-events: auto; cursor: text; }
:deep(.achs-kreuz) { color: var(--ink); font-size: 11px; font-weight: 700; padding: 0 3px; border-radius: 4px; background: rgb(255 255 255 / 0.75); }
:deep(.achs-beschriftung.bearbeitbar:hover) { outline: 2px solid #fff; }
:deep(.achs-beschriftung input) { width: 3.4rem; margin: 0 0.15rem; padding: 0 0.25rem; border: 0; border-radius: 0.25rem; background: #fff; color: #1f2933; font: inherit; text-align: right; outline: none; }
:deep(.roh-mass) { padding: 0 0.35rem; border: 1.5px solid; border-radius: 0.35rem; background: color-mix(in srgb, var(--surface) 92%, transparent); color: var(--ink); font-size: 0.7rem; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
:deep(.mess-beschriftung) { padding: 0.1rem 0.4rem; border-radius: 0.4rem; background: #2563eb; color: #fff; font-size: 0.72rem; font-variant-numeric: tabular-nums; white-space: nowrap; }
:deep(.mess-beschriftung.fang) { background: #f59e0b; color: #1f2933; margin: -1.4rem 0 0 1.6rem; }
</style>
