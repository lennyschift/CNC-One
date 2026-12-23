<script setup>
// Bestellung des Kunden (PDF) einlesen und prüfen. Ohne `auftrag`: daraus einen Auftrag anlegen (aus dem passenden
// Angebot, einem früheren Angebot oder nur mit dem Preis der Bestellung). Mit `auftrag`: die Bestellung an diesen Auftrag
// koppeln und abgleichen. Mit `auftrag` und `aenderung`: Änderungsbestellung (Nachverhandlung) übernehmen, je Position alt und
// neu nebeneinander (lib/aenderungsbestellung.js); Positionen, die nicht in der Bestellung stehen, bleiben. Aus „Auftrag anlegen“
// lässt sich dahin umschalten, wenn es den Auftrag schon gibt. Gelesen wird im Browser (lib/bestellung.js), abgeglichen auf dem Server (api/bestellung.py).
// Alles Erkannte lässt sich vor dem Anlegen ändern. Links steht das PDF, rechts was daraus gelesen wurde; alle Spalten
// der Bestellung bleiben an der Auftragsposition gespeichert (bestellung).
// Dateien werden erst GESAMMELT (Bestell-PDF, Zeichnungen, 3D-Modelle, auch ZIP, auch nacheinander) und erst mit „Einlesen“
// gelesen. Zeichnungen und Modelle kommen beim Anlegen an die Bauteile der Positionen. Dateien, die irgendwo im Dialog
// abgelegt werden, nimmt der Dialog selbst an (nie die Workbench dahinter).
import { mitZip } from '../lib/zipUi.js';
import { ref, computed, watch, onBeforeUnmount, defineAsyncComponent } from 'vue';
import { X, FileUp, AlertTriangle, CheckCircle2, CircleHelp, ShoppingCart, Link2, Columns3, Save, Plus, Trash2, Hash, FileText, Box, ScanText, Loader, PencilLine } from '@lucide/vue';
import PartImage from './PartImage.vue';
import ParallelHinweis from './ParallelHinweis.vue';
import { laufendeTeile, anderswo } from '../lib/parallel.js';
import BestellnrFeld from './BestellnrFeld.vue';
import NumField from './NumField.vue';
import SerienFeld from './SerienFeld.vue';
import CustomerCombobox from './CustomerCombobox.vue';
import { call, hochladen } from '../data/api.js';
import { pdfjs } from '../lib/pdf.js';
import { textAusSeite } from '../lib/zeichnungText.js';
import { istScan, ocrStarten } from '../lib/ocr.js';
import { bestellungLesen, positionenAus, zeilenAus, vorlageAus, ROLLEN } from '../lib/bestellung.js';
import { bestellungFinden, dateienZuordnen } from '../lib/bestellimport.js';
import { formatNr, bereichText, listeText } from '../lib/serien.js';
import { serienAbgleich, standardStart } from '../lib/serienAbgleich.js';
import { eur } from '../lib/format.js';
import { aenderung as aenderungRechnen, aenderungFuerServer } from '../lib/aenderungsbestellung.js';
import { useBelege } from '../stores/belege.js';
import { useFertigung } from '../stores/fertigung.js';
import { useUi } from '../stores/ui.js';
import DatumFeld from './DatumFeld.vue';

const props = defineProps({
  auftrag: { type: Object, default: null }, // Bestellung an diesen Auftrag koppeln
  aenderung: { type: Boolean, default: false }, // die Bestellung ändert den Auftrag (Nachverhandlung)
  kundeId: { type: String, default: '' },
  datei: { type: Object, default: null }, // schon gewählte Datei (z. B. per Drag & Drop)
  dateien: { type: Array, default: () => [] }, // mehrere Dateien auf einmal (z. B. alle Anhänge einer Mail): erst sammeln
});
const emit = defineEmits(['schliessen', 'fertig']);
const DrawingViewer = defineAsyncComponent(() => import('./DrawingViewer.vue'));
const b = useBelege();
const ui = useUi();
const fertigung = useFertigung();

// Der Auftrag, zu dem die Bestellung gehört (leer: daraus einen neuen anlegen) und ob sie ihn ändert
const ziel = ref(props.auftrag);
const alsAenderung = ref(!!props.auftrag && props.aenderung);
const schritt = ref('datei'); // datei | lesen | pruefen
const pdf = ref(null);
const fehler = ref('');
const kunde = ref(ziel.value?.kunde?.id ?? props.kundeId);
const kopf = ref({ bestellnr: '', datum: '', email: '' });
const vorlage = ref({});
const spalten = ref([]);
const zeilen = ref([]);
const text = ref('');
const pos = ref([]); // Positionen mit Abgleich vom Server und der Auswahl hier
const vorhanden = ref([]);
// Läuft das Bauteil schon in einem offenen Auftrag (z. B. frühere Bestellung desselben Kunden)? Dann zusammen fertigen.
const laufend = computed(() => laufendeTeile(b.auftraege));
const laeuftSchon = (p) => (p.bauteil?.id ? anderswo(laufend.value, p.bauteil.id, ziel.value?.id ?? '') : []);
const toleranz = ref(0.5);
const spaltenOffen = ref(false);
const arbeitet = ref(false);
// das PDF zum Ansehen neben den erkannten Werten
const pdfUrl = ref('');
watch(pdf, (f) => { if (pdfUrl.value) URL.revokeObjectURL(pdfUrl.value); pdfUrl.value = f ? URL.createObjectURL(f) : ''; });
onBeforeUnmount(() => { if (pdfUrl.value) URL.revokeObjectURL(pdfUrl.value); });

// ------------------------------------------------------------------ Dateien sammeln
const sammlung = ref([]); // vor dem Einlesen: [{ file, art: 'Zeichnung' (PDF) | 'STEP' }]
const bestellWahl = ref(-1); // welche Datei der Sammlung die Bestellung ist (-1: beim Einlesen suchen)
const zusatz = ref([]); // Zeichnungen und Modelle: [{ file, art, pos }] (pos = Index der Position oder -1)
const artVon = (f) => (/\.(stp|step)$/i.test(f.name) ? 'STEP' : 'Zeichnung');
const gleich = (a, b) => a.name === b.name && a.size === b.size;
const kb = (n) => `${Math.max(1, Math.round((n || 0) / 1024))} KB`;
async function dazu(files) {
  const neu = (await mitZip([...files], ['pdf', 'step', 'stp'])).filter((f) => f.size > 0);
  for (const f of neu) {
    if (!/\.(pdf|stp|step)$/i.test(f.name) && f.type !== 'application/pdf') { ui.toast(`${f.name}: nur PDF und STEP (auch als ZIP)`, 'warn'); continue; }
    if (sammlung.value.some((x) => gleich(x.file, f)) || zusatz.value.some((x) => gleich(x.file, f)) || (pdf.value && gleich(pdf.value, f))) continue;
    if (schritt.value === 'pruefen') zusatz.value.push({ file: f, art: artVon(f), pos: dateienZuordnen(pos.value, [f.name])[0] });
    else sammlung.value.push({ file: f, art: artVon(f) });
  }
  if (bestellWahl.value < 0 || bestellWahl.value >= sammlung.value.length) bestellWahl.value = vermutung();
}
// Bestellung nach dem Namen vermuten: das einzige PDF, sonst eines, das nach Bestellung klingt
function vermutung() {
  const pdfs = sammlung.value.map((x, i) => ({ x, i })).filter(({ x }) => x.art === 'Zeichnung');
  if (pdfs.length === 1) return pdfs[0].i;
  return pdfs.find(({ x }) => /bestell|order|purchase|\bpo\b|einkauf/i.test(x.file.name))?.i ?? -1;
}
function wegAusSammlung(i) {
  sammlung.value.splice(i, 1);
  bestellWahl.value = vermutung();
}
const pdfsGesammelt = computed(() => sammlung.value.filter((x) => x.art === 'Zeichnung').length);
// Ist die PDF ein Scan ohne Text (z. B. vom Kopierer), wird der Text erkannt (OCR, lib/ocr.js), wenn `ocr` erlaubt ist
const gescannt = ref(false); // die gelesene Bestellung kam aus der Texterkennung: Werte besonders prüfen
const lesestand = ref(''); // Fortschritt der Texterkennung
const ocrSeiten = new WeakMap(); // je Datei nur einmal erkennen (Suche nach der Bestellung, danach Lesen)
async function seitenVon(f, { ocr = false } = {}) {
  if (ocr && ocrSeiten.has(f)) return ocrSeiten.get(f);
  const aufgabe = pdfjs.getDocument({ isEvalSupported: false, data: new Uint8Array(await f.arrayBuffer()) });
  try {
    const doc = await aufgabe.promise;
    const n = Math.min(doc.numPages, 10);
    let seiten = [];
    for (let i = 1; i <= n; i++) seiten.push(await textAusSeite(await doc.getPage(i)));
    if (!ocr || !istScan(seiten)) return Object.assign(seiten, { scan: istScan(seiten) });
    const leser = await ocrStarten();
    try {
      seiten = [];
      for (let i = 1; i <= n; i++) {
        lesestand.value = `Scan ohne Text: Texterkennung Seite ${i} von ${n} …`;
        seiten.push(await leser.seite(await doc.getPage(i)));
      }
    } finally { lesestand.value = ''; leser.beenden(); }
    ocrSeiten.set(f, Object.assign(seiten, { scan: true, ocr: true }));
    return seiten;
  } finally { aufgabe.destroy(); }
}
// Erst jetzt lesen: die gewählte Bestellung, sonst unter den PDFs die mit der Positionstabelle
async function einlesen() {
  fehler.value = '';
  let i = bestellWahl.value;
  if (i < 0) {
    schritt.value = 'lesen';
    const pdfs = sammlung.value.map((x, j) => ({ x, j })).filter(({ x }) => x.art === 'Zeichnung');
    const lesungen = [];
    const scans = []; // PDFs ohne Text: erst lesen (OCR), wenn unter den übrigen keine Bestellung ist
    for (const { x } of pdfs) {
      try {
        const seiten = await seitenVon(x.file);
        if (seiten.scan) scans.push(lesungen.length);
        lesungen.push({ name: x.file.name, r: bestellungLesen(seiten) });
      } catch { lesungen.push({ name: x.file.name, r: null }); }
    }
    if (bestellungFinden(lesungen) < 0) {
      // nach dem Namen zuerst, was nach Bestellung klingt
      scans.sort((a, b) => Number(/bestell|order|\bpo\b|einkauf/i.test(pdfs[b].x.file.name)) - Number(/bestell|order|\bpo\b|einkauf/i.test(pdfs[a].x.file.name)));
      for (const k of scans) {
        try { lesungen[k] = { name: pdfs[k].x.file.name, r: bestellungLesen(await seitenVon(pdfs[k].x.file, { ocr: true })) }; } catch { /* bleibt ungelesen */ }
        if (bestellungFinden(lesungen) >= 0) break;
      }
    }
    const k = bestellungFinden(lesungen);
    if (k < 0) { schritt.value = 'datei'; fehler.value = 'Unter den PDFs ist keine Bestellung mit Positionstabelle zu erkennen. Bitte oben markieren, welche Datei die Bestellung ist.'; return; }
    i = pdfs[k].j;
    bestellWahl.value = i;
  }
  zusatz.value = sammlung.value.filter((_, j) => j !== i).map((x) => ({ file: x.file, art: x.art, pos: -1 }));
  await dateiGewaehlt(sammlung.value[i].file);
  if (schritt.value === 'pruefen') {
    const z = dateienZuordnen(pos.value, zusatz.value.map((x) => x.file.name));
    zusatz.value.forEach((x, k) => { x.pos = z[k]; });
  }
}

// ------------------------------------------------------------------ Lesen
async function dateiGewaehlt(f) {
  if (f && /\.zip$/i.test(f.name)) f = (await mitZip([f], ['pdf']))[0];
  if (!f) return;
  if (!/\.pdf$/i.test(f.name) && f.type !== 'application/pdf') { fehler.value = 'Bitte eine PDF-Datei wählen.'; return; }
  pdf.value = f;
  fehler.value = '';
  schritt.value = 'lesen';
  try {
    const seiten = await seitenVon(f, { ocr: true });
    gescannt.value = !!seiten.ocr;
    zeilen.value = zeilenAus(seiten);
    text.value = zeilen.value.map((z) => z.zellen.map((c) => c.text).join(' ')).join('\n');
    // Kunde aus dem Text (wenn nicht schon bekannt) und seine angelernten Spalten
    const e = await call('cnc_one.api.bestellung.erkennen', { text: text.value, kunde: kunde.value });
    if (!kunde.value) kunde.value = e.kunde;
    vorlage.value = e.vorlage ?? {};
    const r = bestellungLesen(seiten, vorlage.value);
    kopf.value = r.kopf;
    spalten.value = r.spalten;
    pos.value = r.positionen.map(neuePosition);
    if (!pos.value.length) { spaltenOffen.value = true; pos.value = [neuePosition({})]; }
    await abgleichen();
    schritt.value = 'pruefen';
  } catch (e) {
    fehler.value = e?.message ? `Das PDF ließ sich nicht lesen: ${e.message}` : 'Das PDF ließ sich nicht lesen.';
    schritt.value = 'datei';
  }
}
if (props.datei) { sammlung.value.push({ file: props.datei, art: 'Zeichnung' }); bestellWahl.value = 0; dateiGewaehlt(props.datei); }
// Anhänge einer Mail: gesammelt wie von Hand abgelegt; ist nur ein PDF dabei, wird es gleich gelesen
else if (props.dateien.length) {
  dazu(props.dateien).then(() => { if (pdfsGesammelt.value === 1 && bestellWahl.value >= 0) einlesen(); });
}

function neuePosition(p) {
  return {
    aktiv: true, bestellposition: p.bestellposition ?? '', kundenSerialnr: p.kundenSerialnr ?? '', teilenummer: p.teilenummer ?? '', bezeichnung: p.bezeichnung ?? '',
    menge: p.menge ?? 1, preis: p.preis ?? 0, preiseinheit: p.preiseinheit ?? 1, betrag: p.betrag ?? null, termin: p.termin ?? '', text: p.text ?? '',
    einheit: p.einheit ?? '', zeichnungsdatum: p.zeichnungsdatum ?? '', zeichnungsnr: p.zeichnungsnr ?? '', index: p.index ?? '', angaben: p.angaben ?? [],
    serien: p.serien ?? null, serienAuftrag: null, serienBelegt: [], serienEntschieden: false, serienManuell: false,
    bauteil: null, quellen: [], quelle: -1, abgleich: null, letzterAuftrag: null, preisform: '', auftragKey: '', erwartet: null,
    auftragWahl: '', mengeGelesen: p.menge !== undefined && p.menge !== null, wahl: {}, // Änderungsbestellung: gewählte Position, was übernommen wird
    // Seriennummern laut Bestellung haben Vorrang vor der nächsten Nummer am Bauteil
    serienStart: p.serien ? formatNr(p.serien.von, p.serien.stellen) : '',
  };
}

// Spalten anders zuordnen und neu lesen; auf Wunsch für diesen Kunden merken
async function neuLesen() {
  const v = { ...vorlage.value, spalten: { ...(vorlage.value.spalten ?? {}), ...vorlageAus(spalten.value) } };
  pos.value = positionenAus(zeilen.value, v).positionen.map(neuePosition);
  if (!pos.value.length) pos.value = [neuePosition({})];
  await abgleichen();
}
async function spaltenMerken() {
  if (!kunde.value) { ui.toast('Bitte zuerst den Kunden wählen.', 'warn'); return; }
  vorlage.value = await call('cnc_one.api.bestellung.vorlage_lernen', { kunde: kunde.value, vorlage: { ...vorlage.value, spalten: { ...(vorlage.value.spalten ?? {}), ...vorlageAus(spalten.value) } } });
  ui.toast('Spalten für diesen Kunden gemerkt');
}

// ------------------------------------------------------------------ Abgleich
let lauf = 0;
async function abgleichen() {
  if (!kunde.value && !ziel.value) return;
  const nr = ++lauf;
  const anfrage = pos.value.map((p) => ({ bestellposition: p.bestellposition, teilenummer: p.teilenummer, text: `${p.bezeichnung}\n${p.text}`, menge: p.menge, preis: p.preis, termin: p.termin, auftragWahl: ziel.value ? p.auftragWahl : '' }));
  const r = await call('cnc_one.api.bestellung.vorschlag', { kunde: kunde.value, positionen: anfrage, kundenbestellnr: kopf.value.bestellnr, auftrag: ziel.value?.id ?? '' });
  if (nr !== lauf) return;
  toleranz.value = r.toleranz;
  vorhanden.value = r.vorhanden;
  r.positionen.forEach((s, i) => {
    const p = pos.value[i];
    if (!p) return;
    // die gewählte Quelle bleibt gewählt, wenn es sie noch gibt
    const vorher = p.quelle >= 0 ? p.quellen[p.quelle] : null;
    const ohneAngebot = p.quelle === -2 && p.geladen; // „ohne Angebot“ selbst gewählt
    Object.assign(p, { bauteil: s.bauteil, quellen: s.quellen ?? [], letzterAuftrag: s.letzterAuftrag ?? null, auftragKey: s.auftragKey ?? '', erwartet: s.erwartet ?? null, serienAuftrag: s.serienAuftrag ?? null, serienBelegt: s.serienBelegt ?? [] });
    if (!p.teilenummer && s.teilenummer) p.teilenummer = s.teilenummer;
    const gleich = vorher ? p.quellen.findIndex((q) => q.angebot === vorher.angebot && q.angebotKey === vorher.angebotKey) : -1;
    p.quelle = ohneAngebot ? -2 : gleich >= 0 ? gleich : s.quelle ?? -1;
    p.geladen = true;
    p.abgleich = s.abgleich ?? null;
    if (!p.preisform) p.preisform = vorschlagPreisform(p);
    serienVorbelegen(p);
    // steht in der Änderungsbestellung keine Menge, gilt die des Auftrags (nicht 1 Stück)
    if (alsAenderung.value && !p.mengeGelesen && altZu(p)) { p.menge = altZu(p).menge; p.mengeGelesen = true; }
  });
}
let warten = null;
const neuAbgleichen = () => { clearTimeout(warten); warten = setTimeout(abgleichen, 450); };
watch(kunde, async (k, alt) => {
  if (schritt.value !== 'pruefen' || k === alt) return;
  vorlage.value = k ? ((await call('cnc_one.api.bestellung.erkennen', { kunde: k })).vorlage ?? {}) : {};
  abgleichen();
});

// Abgleich der gewählten Quelle (Angebot) oder, ohne Angebot, gegen den letzten Auftrag bzw. den Auftrag beim Koppeln
const abgleichVon = (p) => (p.quelle >= 0 && p.quellen[p.quelle] ? p.quellen[p.quelle].abgleich : p.abgleich);
const erwartetVon = (p) => (p.quelle >= 0 && p.quellen[p.quelle] ? p.quellen[p.quelle].erwartet : p.erwartet);
function vorschlagPreisform(p) {
  const a = abgleichVon(p);
  // umgelegt bestellt: Rechnung und Auftragsbestätigung so, wie der Kunde bestellt hat (sonst passt es in SAP nicht)
  return a?.status === 'umgelegt' ? 'Bestellung' : 'Angebot';
}
function quelleWaehlen(p, i) { p.quelle = Number(i); p.preisform = vorschlagPreisform(p); }

const STATUS = {
  gleich: { text: 'passt wie angeboten', klasse: 'bg-ok/10 text-ok', icon: CheckCircle2 },
  umgelegt: { text: 'passt, Kosten auf den Stückpreis umgelegt', klasse: 'bg-ok/10 text-ok', icon: CheckCircle2 },
  abweichend: { text: 'weicht ab', klasse: 'bg-warn/10 text-warn', icon: AlertTriangle },
  ohne_preis: { text: 'kein Preis in der Bestellung', klasse: 'bg-surface2 text-mute', icon: CircleHelp },
  ohne_vergleich: { text: 'nichts zum Vergleichen', klasse: 'bg-surface2 text-mute', icon: CircleHelp },
};
const kostenSumme = (e) => (e?.kosten ?? []).reduce((s, k) => s + (k.betrag || 0), 0);
const de = (iso) => (iso ? new Date(iso).toLocaleDateString('de-DE') : '');

// Was in der Bestellung steht, wird an der Auftragsposition gespeichert (ohne den Rohtext)
const bestellungVon = (p) => ({
  bestellposition: p.bestellposition, teilenummer: p.teilenummer, bezeichnung: p.bezeichnung, menge: p.menge, einheit: p.einheit,
  preis: p.preis, preiseinheit: p.preiseinheit, betrag: p.betrag, termin: p.termin, zeichnungsdatum: p.zeichnungsdatum,
  zeichnungsnr: p.zeichnungsnr, index: p.index, angaben: p.angaben, serien: p.serien,
});
// ------------------------------------------------------------------ Seriennummern
// Bestellung und CNC One nebeneinander, die erste Nummer frei wählbar (Kundennummern sind manchmal falsch oder durcheinander)
const snText = (von, bis, stellen) => bereichText(von, bis, stellen);
const mitSerien = (p) => !alsAenderung.value && !!(p.serien || p.serienManuell || p.serienAuftrag || (!ziel.value && p.bauteil?.seriennummern));
const serienMengeVon = (p) => (ziel.value ? (p.erwartet?.menge ?? p.menge) : p.menge);
function serienEingabe(p) {
  return { bestellung: p.serien, serienAuftrag: p.serienAuftrag, bauteil: p.bauteil, belegt: p.serienBelegt ?? [], menge: serienMengeVon(p), koppeln: !!ziel.value };
}
function serienVorbelegen(p) {
  if (p.serienEntschieden || !mitSerien(p)) return;
  const e = serienEingabe(p);
  const v = serienAbgleich({ ...e, start: '' });
  const start = standardStart({ ...e, cnc: v.cnc });
  if (start) p.serienStart = formatNr(start, v.stellen);
}
// in dieser Bestellung schon gewählte Bereiche desselben Bauteils (zwei Positionen dürfen sich nicht überschneiden)
function serienAndere(p) {
  if (!p.bauteil?.id) return [];
  return aktive.value.filter((x) => x !== p && x.bauteil?.id === p.bauteil.id && mitSerien(x)).map((x) => serienAbgleich({ ...serienEingabe(x), start: x.serienStart }).gewaehlt).filter(Boolean);
}
const serienSicht = (p) => serienAbgleich({ ...serienEingabe(p), andere: serienAndere(p), start: p.serienStart, entschieden: p.serienEntschieden });
function serienWaehlen(p, von) {
  p.serienStart = formatNr(von, serienSicht(p).stellen);
  p.serienEntschieden = true;
}
function serienVonHand(p) { p.serienManuell = true; p.serienEntschieden = true; if (!p.serienStart) serienVorbelegen(p); }
function serienEntfernen(p) { p.serienManuell = false; p.serienStart = ''; }
// Was an den Server geht: die gewählten Nummern (die Bestellung selbst bleibt in den Bestellangaben erhalten)
function serienGewaehlt(p) {
  if (!mitSerien(p)) return null;
  const s = serienSicht(p);
  return s.gewaehlt ? { von: s.gewaehlt.von, bis: s.gewaehlt.bis, stellen: s.stellen, anzahl: s.gewaehlt.bis - s.gewaehlt.von + 1 } : null;
}
// Hält die Seriennummern-Prüfung eine Position auf? Dann gibt es einen Text dazu.
function serienProblem(p) {
  if (!mitSerien(p)) return '';
  const name = p.bestellposition ? `Position ${p.bestellposition}` : p.teilenummer || p.bauteil?.teilenummer || 'Eine Position';
  const s = serienSicht(p);
  if (s.meldungen.some((m) => m.art === 'fehler')) return `${name}: Seriennummern prüfen.`;
  if (!s.gewaehlt && !ziel.value) return `${name}: bitte die erste Seriennummer eingeben.`;
  if (s.entscheiden) return `${name}: Seriennummern weichen ab, bitte Bestellung, CNC One oder eigene Nummer wählen.`;
  return '';
}
// Betrag laut Bestellung passt nicht zu Menge × Stückpreis (Tippfehler im PDF oder falsch gelesen)
const betragAbweichung = (p) => (p.betrag && p.preis && p.menge && Math.abs(p.preis * p.menge - p.betrag) > Math.max(0.05, p.betrag * 0.01) ? p.preis * p.menge - p.betrag : 0);

const aktive = computed(() => pos.value.filter((p) => p.aktiv));
const summe = computed(() => aktive.value.reduce((s, p) => {
  const e = erwartetVon(p);
  if (p.quelle >= 0 && p.preisform === 'Angebot' && e) return s + e.einzelpreis * p.menge + kostenSumme(e);
  return s + (p.preis || 0) * (p.menge || 0);
}, 0));
const abweichungen = computed(() => aktive.value.filter((p) => abgleichVon(p)?.status === 'abweichend').length);

// ------------------------------------------------------------------ Änderungsbestellung
const altZu = (p) => ziel.value?.positionen.find((x) => x.key === p.auftragKey) ?? null;
const aenderungVon = (p) => (alsAenderung.value && altZu(p) ? aenderungRechnen(p, altZu(p), p.wahl) : null);
// Zeilen, die auf dieselbe Position des Auftrags zeigen (z. B. geteilte Liefertermine): nicht eindeutig
const doppelt = (p) => aktive.value.some((x) => x !== p && x.auftragKey && x.auftragKey === p.auftragKey);
const bleibt = computed(() => (alsAenderung.value ? ziel.value.positionen.filter((x) => !x.entfallen && !aktive.value.some((p) => p.auftragKey === x.key)) : []));
const geaenderte = computed(() => aktive.value.map(aenderungVon).filter((a) => a?.anders).length);
const nettoNeu = computed(() => aktive.value.map(aenderungVon).filter(Boolean).reduce((s, a) => s + a.betragNeu - a.betragAlt, ziel.value?.netto ?? 0));
const grundEingabe = ref(null); // null: der Vorschlag gilt
const grundText = computed({
  get: () => grundEingabe.value ?? ['Änderungsbestellung', kopf.value.bestellnr, kopf.value.datum ? `vom ${de(kopf.value.datum)}` : ''].filter(Boolean).join(' '),
  set: (v) => { grundEingabe.value = v; },
});
// Eigene Nummer der Änderungsbestellung: ersetzt die des Auftrags nur auf Wunsch
const nrAnders = computed(() => !!kopf.value.bestellnr.trim() && !!ziel.value && kopf.value.bestellnr.trim() !== (ziel.value.kundenbestellnr ?? '').trim());
const nrErsetzen = ref(false);
const posName = (x) => [x.bestellposition ? `Pos. ${x.bestellposition}` : '', x.teil.teilenummer || x.teil.name, `${x.menge} Stk`].filter(Boolean).join(' · ');
function positionWaehlen(p, key) { p.auftragWahl = key; p.wahl = {}; abgleichen(); }
// laufende Aufträge des Kunden, zu denen die Bestellung eine Änderung sein kann
const moeglicheAuftraege = computed(() => (kunde.value && !ziel.value ? b.auftraege.filter((a) => a.kunde?.id === kunde.value && a.status !== 'Storniert' && a.lieferung?.status !== 'Geliefert') : []));
async function zurAenderung(id) {
  if (!id || arbeitet.value) return;
  arbeitet.value = true;
  try {
    await b.auftraegeNeuLaden();
    const a = b.auftrag(id);
    if (!a) { ui.toast(`Der Auftrag ${id} ist nicht zu finden.`, 'warn'); return; }
    ziel.value = a;
    alsAenderung.value = true;
    for (const p of pos.value) Object.assign(p, { auftragWahl: '', wahl: {} });
    await abgleichen();
  } catch (e) { ui.toast(e?.message ?? 'Der Auftrag ließ sich nicht laden.', 'warn'); } finally { arbeitet.value = false; }
}
const aenderungFehlt = computed(() => {
  if (!alsAenderung.value) return '';
  const mit = aktive.value.filter((p) => p.auftragKey);
  if (!mit.length) return 'Keine Zeile der Bestellung gehört zu einer Position des Auftrags.';
  const name = (p) => (p.bestellposition ? `Position ${p.bestellposition}` : p.teilenummer || 'Eine Position');
  const zwei = mit.find(doppelt);
  if (zwei) return `${name(zwei)}: Zwei Zeilen gehören zur selben Position des Auftrags. Bitte eine abwählen oder anders zuordnen.`;
  const p = mit.find((x) => aenderungVon(x)?.problem);
  if (p) return `${name(p)}: ${aenderungVon(p).problem}`;
  if (geaenderte.value && !grundText.value.trim()) return 'Bitte den Grund der Änderung angeben.';
  return '';
});
async function aendern() {
  if (arbeitet.value || aenderungFehlt.value) return;
  arbeitet.value = true;
  try {
    const positionen = aktive.value.filter((p) => p.auftragKey).map((p) => ({ auftragKey: p.auftragKey, bestellposition: p.bestellposition, bestellpreis: p.preis, bestellung: bestellungVon(p), ...aenderungFuerServer(aenderungVon(p)) }));
    let rec = await call('cnc_one.api.bestellung.aenderung_uebernehmen', { auftrag: ziel.value.id, positionen, grund: grundText.value, kundenbestellnr: nrAnders.value && (nrErsetzen.value || !ziel.value.kundenbestellnr) ? kopf.value.bestellnr : '' });
    const geaendert = rec.geaendert;
    try { rec = (await pdfAblegen(rec.id)) ?? rec; } catch { ui.toast('Die Änderung ist übernommen, das PDF ließ sich aber nicht ablegen.', 'warn'); }
    await zusatzAblegen(rec, (z) => (z.pos >= 0 && pos.value[z.pos]?.aktiv ? pos.value[z.pos].auftragKey : ''));
    b.auftragEinsetzen(rec);
    if (geaendert) await fertigung.neuLaden();
    ui.toast(geaendert ? `Änderung ${rec.aenderungNr} übernommen – bitte die geänderte Auftragsbestätigung senden` : 'Keine Abweichung zum Auftrag, die Änderungsbestellung ist abgelegt', 'ok');
    emit('fertig', rec);
  } catch (e) {
    ui.toast(e?.message ?? 'Die Änderungsbestellung ließ sich nicht übernehmen.', 'warn');
  } finally { arbeitet.value = false; }
}
const fehlt = computed(() => {
  if (!kunde.value) return 'Bitte den Kunden wählen.';
  if (!aktive.value.length) return 'Keine Position gewählt.';
  if (ziel.value) return aktive.value.some((p) => !p.auftragKey) ? 'Nicht jede Zeile gehört zu einer Position des Auftrags, diese werden übersprungen.' : '';
  const ohne = aktive.value.find((p) => p.quelle < 0 && !(p.preis > 0));
  if (ohne) return `Position ${ohne.bestellposition || ohne.teilenummer || ''}: ohne Angebot braucht es den Stückpreis der Bestellung.`;
  const ohneTeil = aktive.value.find((p) => p.quelle < 0 && !p.bauteil && !p.teilenummer.trim());
  if (ohneTeil) return 'Jede Position braucht eine Teilenummer oder ein Angebot.';
  return '';
});
const serienFehlt = computed(() => aktive.value.filter((p) => !ziel.value || p.auftragKey).map(serienProblem).find(Boolean) ?? '');
const blockiert = computed(() => (!!fehlt.value && !ziel.value) || !!serienFehlt.value);

// ------------------------------------------------------------------ Anlegen / Koppeln
async function pdfAblegen(auftragId) {
  if (!pdf.value) return null;
  const f = await hochladen(pdf.value, { doctype: 'Auftrag', docname: auftragId, name: `${alsAenderung.value ? 'Änderungsbestellung' : 'Bestellung'} ${(kopf.value.bestellnr || auftragId).replace(/[\\/:*?"<>|]+/g, '-')}.pdf` });
  return call('cnc_one.api.bestellung.datei_setzen', { auftrag: auftragId, datei: f.file_url, aenderung: alsAenderung.value ? 1 : 0 });
}

// Zeichnungen und Modelle an die Bauteile der Positionen (über den Auftrag hochgeladen); key je Datei
async function zusatzAblegen(rec, keyVon) {
  const liste = zusatz.value.map((z) => ({ z, key: keyVon(z) })).filter((x) => x.key);
  if (!liste.length) return;
  try {
    const dateien = [];
    for (const { z, key } of liste) {
      const f = await hochladen(z.file, { doctype: 'Auftrag', docname: rec.id });
      dateien.push({ key, url: f.file_url, art: z.art });
    }
    const r = await call('cnc_one.api.bestellung.dateien_an_bauteile', { auftrag: rec.id, dateien });
    for (const h of r.hinweise ?? []) ui.toast(h, 'warn');
  } catch (e) { ui.toast(`Zeichnungen/Modelle ließen sich nicht ablegen: ${e.message}`, 'warn'); }
}

async function anlegen() {
  if (arbeitet.value || blockiert.value) return;
  arbeitet.value = true;
  try {
    const positionen = aktive.value.map((p) => {
      const q = p.quellen[p.quelle];
      const gemeinsam = {
        menge: p.menge, termin: p.termin, bestellposition: p.bestellposition, kundenSerialnr: p.kundenSerialnr, bestellpreis: p.preis, bestellung: bestellungVon(p),
        serienStart: serienGewaehlt(p) ? String(p.serienStart) : '',
        // schaltet die Seriennummern am Bauteil ein, falls nötig (auch bei Nummern von Hand)
        serienBestellung: serienGewaehlt(p) && !p.bauteil?.seriennummern ? { ...(p.serien ?? {}), ...serienGewaehlt(p) } : p.serien,
      };
      if (p.quelle >= 0 && q) return { ...gemeinsam, angebot: q.angebot, angebotKey: q.angebotKey, optionId: q.optionId, preisform: p.preisform };
      return { ...gemeinsam, bauteil: p.bauteil?.id ?? '', teilenummer: p.teilenummer, bezeichnung: p.bezeichnung };
    });
    let rec = await call('cnc_one.api.bestellung.auftrag_anlegen', { kunde: kunde.value, positionen, kundenbestellnr: kopf.value.bestellnr, bestelldatum: kopf.value.datum || '' });
    try { rec = (await pdfAblegen(rec.id)) ?? rec; } catch { ui.toast('Der Auftrag ist angelegt, das PDF ließ sich aber nicht ablegen.', 'warn'); }
    const aktivListe = aktive.value;
    await zusatzAblegen(rec, (z) => (z.pos >= 0 ? rec.positionen?.[aktivListe.indexOf(pos.value[z.pos])]?.key : ''));
    b.auftragEinsetzen(rec);
    ui.toast(`Auftrag ${rec.id} aus der Bestellung angelegt`);
    for (const h of rec.hinweise ?? []) ui.toast(h, 'warn');
    emit('fertig', rec);
  } catch (e) {
    ui.toast(e?.message ?? 'Der Auftrag ließ sich nicht anlegen.', 'warn');
  } finally { arbeitet.value = false; }
}

async function koppeln() {
  if (arbeitet.value || blockiert.value) return;
  arbeitet.value = true;
  try {
    // gewählte Nummern gelten; stehen sie schon so im Auftrag, ändert sich nichts
    const positionen = aktive.value.filter((p) => p.auftragKey).map((p) => ({ auftragKey: p.auftragKey, bestellposition: p.bestellposition, kundenSerialnr: p.kundenSerialnr, bestellpreis: p.preis, termin: p.termin, bestellung: bestellungVon(p), serien: serienGewaehlt(p), serienUebernehmen: !!serienGewaehlt(p) }));
    let rec = await call('cnc_one.api.bestellung.koppeln', { auftrag: ziel.value.id, positionen, kundenbestellnr: kopf.value.bestellnr, bestelldatum: kopf.value.datum || '' });
    try { rec = (await pdfAblegen(rec.id)) ?? rec; } catch { ui.toast('Die Angaben sind übernommen, das PDF ließ sich aber nicht ablegen.', 'warn'); }
    await zusatzAblegen(rec, (z) => (z.pos >= 0 && pos.value[z.pos]?.aktiv ? pos.value[z.pos].auftragKey : ''));
    b.auftragEinsetzen(rec);
    ui.toast('Bestellung an den Auftrag gekoppelt');
    for (const h of rec.hinweise ?? []) ui.toast(h, 'warn');
    emit('fertig', rec);
  } catch (e) {
    ui.toast(e?.message ?? 'Die Bestellung ließ sich nicht koppeln.', 'warn');
  } finally { arbeitet.value = false; }
}

const ziehen = ref(false);
function fallen(e) { ziehen.value = false; dazu(e.dataTransfer?.files ?? []); }
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 grid place-items-center bg-black/45 p-4 backdrop-blur-[2px]" @mousedown.self="emit('schliessen')" @dragover.prevent @drop.prevent.stop="fallen">
      <Transition name="pop" appear>
        <div class="card flex max-h-[95vh] flex-col overflow-hidden shadow-2xl" :class="schritt === 'pruefen' && pdfUrl ? 'h-[95vh] w-[min(1700px,98vw)]' : 'w-[min(1080px,97vw)]'">
          <header class="flex items-center justify-between border-b border-line px-6 py-4">
            <div>
              <h2 class="text-base font-semibold">{{ alsAenderung ? 'Änderungsbestellung übernehmen' : ziel ? 'Bestellung an den Auftrag koppeln' : 'Auftrag aus Bestellung' }}</h2>
              <p class="text-xs text-mute">{{ ziel ? `${ziel.id} · ${ziel.kundeName}` : 'PDF der Bestellung des Kunden einlesen, prüfen und als Auftrag anlegen' }}<template v-if="pdf"> · {{ pdf.name }}</template></p>
            </div>
            <button class="grid h-8 w-8 place-items-center rounded-lg text-mute hover:bg-surface2" @click="emit('schliessen')"><X :size="18" /></button>
          </header>

          <!-- Datei wählen -->
          <div v-if="schritt !== 'pruefen'" class="p-6">
            <label class="grid cursor-pointer place-items-center rounded-2xl border-2 border-dashed px-6 py-16 text-center transition" :class="ziehen ? 'border-accent bg-accent-soft' : 'border-line hover:border-accent/50'"
              @dragover.prevent="ziehen = true" @dragleave="ziehen = false" @drop.prevent.stop="fallen">
              <FileUp :size="34" class="text-accent" :stroke-width="1.5" />
              <span class="mt-3 text-sm font-medium">{{ schritt === 'lesen' ? (lesestand || 'Bestellung wird gelesen …') : 'Bestell-PDF, Zeichnungen und 3D-Modelle hierher ziehen oder klicken' }}</span>
              <span class="mt-1 text-xs text-mute">Auch nacheinander und als ZIP. Gelesen wird erst mit „Einlesen“: Bestellnummer, Positionen, Mengen, Preise und Liefertermine werden erkannt und mit Angeboten und früheren Aufträgen abgeglichen; Zeichnungen und Modelle kommen an die Bauteile.</span>
              <input type="file" multiple accept="application/pdf,.pdf,.step,.stp,.zip" class="hidden" @change="dazu([...$event.target.files]); $event.target.value = ''" />
            </label>
            <div v-if="sammlung.length" class="mt-4 space-y-1.5">
              <div v-for="(x, i) in sammlung" :key="x.file.name + x.file.size" class="flex flex-wrap items-center gap-2 rounded-xl border px-3 py-2 text-sm" :class="bestellWahl === i ? 'border-accent bg-accent-soft/40' : 'border-line'">
                <component :is="x.art === 'STEP' ? Box : FileText" :size="15" class="shrink-0 text-accent" />
                <span class="min-w-0 flex-1 break-all">{{ x.file.name }} <span class="text-xs text-mute">· {{ kb(x.file.size) }}<template v-if="x.file.ausZip"> · aus {{ x.file.ausZip }}</template></span></span>
                <label v-if="x.art === 'Zeichnung'" class="flex cursor-pointer items-center gap-1.5 text-xs" :class="bestellWahl === i ? 'font-medium text-accent' : 'text-mute'">
                  <input type="radio" name="bestellung" :checked="bestellWahl === i" class="accent-[var(--accent)]" @change="bestellWahl = i" /> ist die Bestellung
                </label>
                <span v-else class="text-xs text-mute">3D-Modell</span>
                <button type="button" class="text-mute hover:text-warn" title="Wieder entfernen" @click="wegAusSammlung(i)"><X :size="14" /></button>
              </div>
              <div class="flex flex-wrap items-center gap-2 pt-1">
                <span class="text-xs text-mute">{{ bestellWahl >= 0 ? 'Die übrigen PDFs gelten als Zeichnungen.' : 'Welche Datei die Bestellung ist, wird beim Einlesen gesucht.' }}</span>
                <button type="button" class="btn btn-primary ml-auto" :disabled="!pdfsGesammelt || schritt === 'lesen'" @click="einlesen">
                  <Loader v-if="schritt === 'lesen'" :size="15" class="animate-spin" /><ScanText v-else :size="15" /> Einlesen
                </button>
              </div>
            </div>
            <p v-if="fehler" class="mt-3 text-sm text-warn">{{ fehler }}</p>
          </div>

          <!-- Prüfen: links das PDF, rechts die erkannten Werte -->
          <div v-else class="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,45vh)_minmax(0,1fr)]" :class="pdfUrl ? 'lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:grid-rows-1' : 'grid-rows-1'">
          <section v-if="pdfUrl" class="min-h-0 min-w-0 border-b border-line bg-surface2/50 p-3 lg:border-b-0 lg:border-r">
            <DrawingViewer :url="pdfUrl" :name="pdf?.name || 'Bestellung.pdf'" />
          </section>
          <div class="min-h-0 min-w-0 space-y-4 overflow-auto px-6 py-5">
            <div class="grid gap-3 md:grid-cols-[1.4fr_1fr_1fr]">
              <div v-if="!ziel"><CustomerCombobox v-model="kunde" /></div>
              <label class="block"><span class="label mb-1 block">Bestellnummer des Kunden</span><BestellnrFeld v-model="kopf.bestellnr" :kunde-id="kunde" @change="neuAbgleichen" /></label>
              <label class="block"><span class="label mb-1 block">Bestelldatum</span><DatumFeld v-model="kopf.datum" /></label>
            </div>
            <p v-if="gescannt" class="flex items-start gap-2 rounded-xl bg-warn/10 px-3.5 py-2.5 text-sm text-warn"><ScanText :size="15" class="mt-0.5 shrink-0" />
              <span>Die PDF ist ein Scan ohne Text, gelesen per Texterkennung. Bitte Nummern, Mengen und Preise mit dem PDF links vergleichen.</span></p>
            <p v-if="vorhanden.length" class="flex items-center gap-2 rounded-xl bg-warn/10 px-3.5 py-2.5 text-sm text-warn"><AlertTriangle :size="15" /> Zu dieser Bestellnummer gibt es schon
              <RouterLink v-for="a in vorhanden" :key="a" :to="`/auftraege/${a}`" class="font-semibold underline" @click="emit('schliessen')">{{ a }}</RouterLink>
              <button v-if="vorhanden.length === 1" type="button" class="btn ml-auto !py-1 text-xs" :disabled="arbeitet" @click="zurAenderung(vorhanden[0])"><PencilLine :size="13" /> Als Änderung zu {{ vorhanden[0] }} übernehmen</button></p>
            <!-- Nachverhandelt: die Bestellung ändert einen laufenden Auftrag -->
            <label v-if="moeglicheAuftraege.length" class="flex flex-wrap items-center gap-2 text-sm text-mute"><PencilLine :size="14" /> Änderungsbestellung zu einem laufenden Auftrag?
              <select class="field !w-auto !py-1 text-sm" :disabled="arbeitet" @change="zurAenderung($event.target.value); $event.target.value = ''">
                <option value="">Nein, neuer Auftrag</option>
                <option v-for="a in moeglicheAuftraege" :key="a.id" :value="a.id">{{ a.id }}{{ a.kundenbestellnr ? ` · ${a.kundenbestellnr}` : '' }} · {{ de(a.datum) }}</option>
              </select></label>
            <template v-if="alsAenderung">
              <p class="rounded-xl bg-surface2 px-3.5 py-2.5 text-sm text-mute">Links steht der Wert im Auftrag, rechts der neue. Übernommen wird, was angehakt ist. Positionen, die nicht in der Bestellung stehen, bleiben unverändert.</p>
              <label class="block"><span class="label mb-1 block">Grund der Änderung (steht im Verlauf und auf der Auftragsbestätigung)</span><input v-model="grundText" class="field" /></label>
              <label v-if="nrAnders && ziel.kundenbestellnr" class="flex items-start gap-2 text-sm"><input v-model="nrErsetzen" type="checkbox" class="mt-0.5 h-4 w-4 accent-[var(--color-accent)]" />
                <span>Bestellnummer im Auftrag ersetzen: <span class="tnum">{{ ziel.kundenbestellnr }}</span> → <span class="font-medium tnum">{{ kopf.bestellnr }}</span></span></label>
            </template>

            <!-- erkannte Spalten -->
            <div class="rounded-xl border border-line">
              <button type="button" class="flex w-full items-center gap-2 px-3.5 py-2 text-left text-xs text-mute" @click="spaltenOffen = !spaltenOffen">
                <Columns3 :size="14" /> Erkannte Spalten der Tabelle <span v-if="!spalten.length" class="text-warn">· keine Tabelle erkannt, Positionen bitte von Hand eintragen oder Spalten zuordnen</span>
                <span class="ml-auto">{{ spaltenOffen ? 'ausblenden' : 'ändern' }}</span>
              </button>
              <div v-if="spaltenOffen" class="border-t border-line px-3.5 py-3">
                <div v-if="spalten.length" class="flex flex-wrap gap-2">
                  <label v-for="(s, i) in spalten" :key="i" class="flex flex-col gap-1 rounded-lg bg-surface2 px-2.5 py-1.5 text-xs">
                    <span class="font-medium">{{ s.text }}</span>
                    <select v-model="s.rolle" class="field !py-1 text-xs"><option value="">– nicht verwenden –</option><option v-for="r in ROLLEN" :key="r.id" :value="r.id">{{ r.label }}</option></select>
                    <span class="text-[10px] text-mute">Zeile darunter</span>
                    <select v-model="s.rolle2" class="field !py-1 text-xs" title="Wenn in der Spalte zwei Angaben untereinander stehen (z. B. Bezeichnung und darunter die Materialnummer)"><option value="">– nichts –</option><option v-for="r in ROLLEN" :key="r.id" :value="r.id">{{ r.label }}</option></select>
                  </label>
                </div>
                <p v-else class="text-xs text-mute">Im PDF wurde keine Kopfzeile mit „Menge“ gefunden. Ist das PDF ein Scan (nur Bild)? Dann bitte die Positionen unten eintragen.</p>
                <div v-if="spalten.length" class="mt-2 flex gap-2">
                  <button class="btn !py-1 text-xs" @click="neuLesen">Neu lesen</button>
                  <button class="btn !py-1 text-xs" :disabled="!kunde" title="Beim nächsten PDF dieses Kunden gelten diese Spalten" @click="spaltenMerken"><Save :size="13" /> Für diesen Kunden merken</button>
                </div>
              </div>
            </div>

            <!-- Positionen -->
            <div v-for="(p, i) in pos" :key="i" class="rounded-2xl border p-4 transition" :class="p.aktiv ? 'border-line bg-surface' : 'border-line/60 bg-surface2 opacity-60'">
              <div class="flex items-start gap-4">
                <input v-model="p.aktiv" type="checkbox" class="mt-1.5 h-4 w-4 accent-[var(--color-accent)]" title="Position übernehmen" />
                <PartImage :teil="p.bauteil ?? { name: p.bezeichnung }" :bild="p.bauteil?.vorschaubild" :groesse="56" />
                <div class="min-w-0 flex-1 space-y-3">
                  <div class="grid gap-3 sm:grid-cols-[80px_1fr_1fr]">
                    <label class="block"><span class="label mb-1 block">Pos.</span><input v-model="p.bestellposition" class="field" /></label>
                    <label class="block"><span class="label mb-1 block">Teilenummer</span><input v-model="p.teilenummer" class="field" @change="neuAbgleichen" /></label>
                    <label class="block"><span class="label mb-1 block">Bezeichnung (Bestellung)</span><input v-model="p.bezeichnung" class="field" :placeholder="p.bauteil ? '' : 'neu: Bezeichnung'" :title="p.bauteil ? '' : 'Kein Bauteil gefunden, es wird mit dieser Bezeichnung angelegt'" /></label>
                  </div>
                  <div v-if="p.bauteil" class="rounded-lg bg-surface2 px-2.5 py-1.5 text-xs"><span class="text-mute">Bauteil bei uns:</span> <span class="font-medium">{{ p.bauteil.name || p.bauteil.teilenummer }}</span> <span class="text-mute tnum">{{ p.bauteil.teilenummer }}<template v-if="p.bauteil.zeichnungsnr && p.bauteil.zeichnungsnr !== p.bauteil.teilenummer"> · Zeichnung {{ p.bauteil.zeichnungsnr }}</template><template v-if="p.bauteil.revision"> · Rev. {{ p.bauteil.revision }}</template></span></div>
                  <div class="grid gap-3 sm:grid-cols-[110px_70px_150px_130px]">
                    <NumField v-model="p.menge" label="Menge" :unit="p.einheit || 'Stk'" :decimals="0" :min="alsAenderung ? 0 : 1" @update:model-value="p.mengeGelesen = true; neuAbgleichen()" />
                    <label class="block"><span class="label mb-1 block">ME</span><input v-model="p.einheit" class="field" placeholder="ST" /></label>
                    <NumField v-model="p.preis" label="Preis je Stück (Bestellung)" unit="€" :decimals="4" @update:model-value="neuAbgleichen" />
                    <NumField v-model="p.betrag" label="Betrag (Bestellung)" unit="€" :decimals="2" />
                  </div>
                  <p v-if="betragAbweichung(p)" class="flex items-center gap-1.5 text-xs text-warn"><AlertTriangle :size="13" /> Menge × Stückpreis = {{ eur(p.menge * p.preis) }}, in der Bestellung steht {{ eur(p.betrag) }}.</p>
                  <div class="grid gap-3 sm:grid-cols-[150px_150px_1fr]">
                    <label class="block"><span class="label mb-1 block">Liefertermin</span><DatumFeld v-model="p.termin" /></label>
                    <label v-if="!alsAenderung" class="block sm:col-span-3" title="Nummer des Kunden für alle Teile dieser Position (z. B. aus dem Werkzeugbau); steht auf der Auftragsbestätigung. Nicht zu verwechseln mit unseren Seriennummern je Stück."><span class="label mb-1 block">Kunden-Serialnr. (für alle Teile dieser Position)</span><input v-model="p.kundenSerialnr" class="field" maxlength="60" placeholder="falls der Kunde eine nennt, z. B. SN 2026/4711" /></label>
                    <label class="block" title="Datum bzw. Stand der Zeichnung laut Bestellung"><span class="label mb-1 block">Zeichnungsdatum</span><DatumFeld v-model="p.zeichnungsdatum" /></label>
                    <label v-if="!ziel" class="block"><span class="label mb-1 block">Preise aus</span>
                      <select class="field" :value="p.quelle < 0 ? -2 : p.quelle" @change="quelleWaehlen(p, $event.target.value)">
                        <option v-for="(q, qi) in p.quellen" :key="qi" :value="qi">{{ q.angebot }} · {{ de(q.datum) }} · {{ q.status }}{{ q.erwartet.staffelMenge ? ` · Staffel ${q.erwartet.staffelMenge}` : '' }}</option>
                        <option :value="-2">ohne Angebot: Preis laut Bestellung</option>
                      </select>
                    </label>
                    <label v-else class="block"><span class="label mb-1 block">Position im Auftrag</span>
                      <select class="field" :class="p.auftragKey ? '' : '!border-warn'" :value="p.auftragKey || '-'" @change="positionWaehlen(p, $event.target.value)">
                        <option value="-">– keine, Zeile überspringen –</option>
                        <option v-for="x in ziel.positionen" :key="x.key" :value="x.key">{{ posName(x) }}{{ x.entfallen ? ' · entfallen' : '' }}</option>
                      </select></label>
                  </div>
                  <p v-if="p.preiseinheit > 1" class="text-xs text-mute">Preis in der Bestellung je {{ p.preiseinheit }} Stück, umgerechnet auf ein Stück.</p>
                  <!-- Seriennummern: Bestellung und CNC One nebeneinander, erste Nummer frei wählbar -->
                  <div v-if="mitSerien(p)" class="rounded-xl border px-3 py-2.5 text-xs" :class="serienProblem(p) ? 'border-warn/60 bg-warn/5' : 'border-line'">
                    <div class="mb-1.5 flex flex-wrap items-center gap-2"><Hash :size="13" class="text-accent" /><span class="font-medium">Seriennummern</span>
                      <button v-if="p.serienManuell && !p.serien && !p.serienAuftrag" type="button" class="ml-auto text-mute hover:text-warn" @click="serienEntfernen(p)">keine Seriennummern</button></div>
                    <div class="grid gap-x-4 gap-y-1 sm:grid-cols-[auto_1fr_auto]">
                      <span class="text-mute">Laut Bestellung</span>
                      <span class="tnum"><template v-if="p.serien">{{ p.serien.praefix ? `${p.serien.praefix}/` : '' }}{{ p.serien.luecken ? listeText(p.serien.nummern, serienSicht(p).stellen) : snText(p.serien.von, p.serien.bis, serienSicht(p).stellen) }} · {{ p.serien.anzahl }} Stk</template><span v-else class="text-mute">keine gefunden</span></span>
                      <button v-if="p.serien" type="button" class="rounded-full border px-2.5 py-0.5" :class="serienSicht(p).gewaehlt?.von === p.serien.von ? 'border-accent bg-accent-soft text-accent' : 'border-line text-mute hover:text-ink'" @click="serienWaehlen(p, p.serien.von)">übernehmen</button><span v-else />
                      <span class="text-mute">{{ serienSicht(p).cnc?.quelle === 'auftrag' ? 'Im Auftrag' : 'Laut CNC One' }}</span>
                      <span class="tnum"><template v-if="serienSicht(p).cnc">{{ snText(serienSicht(p).cnc.von, serienSicht(p).cnc.bis, serienSicht(p).stellen) }}<span v-if="serienSicht(p).cnc.quelle === 'bauteil'" class="text-mute"> · zuletzt vergeben {{ p.bauteil?.letzteSeriennummer ? formatNr(p.bauteil.letzteSeriennummer, serienSicht(p).stellen) : 'keine' }}</span></template><span v-else class="text-mute">noch keine Nummern am Bauteil</span></span>
                      <button v-if="serienSicht(p).cnc" type="button" class="rounded-full border px-2.5 py-0.5" :class="serienSicht(p).gewaehlt?.von === serienSicht(p).cnc.von ? 'border-accent bg-accent-soft text-accent' : 'border-line text-mute hover:text-ink'" @click="serienWaehlen(p, serienSicht(p).cnc.von)">übernehmen</button><span v-else />
                    </div>
                    <div class="mt-2 flex flex-wrap items-end gap-3">
                      <SerienFeld :model-value="p.serienStart" :stellen="serienSicht(p).stellen" :label="ziel ? 'Im Auftrag ab' : 'Erste Seriennummer'" class="w-40" @update:model-value="p.serienStart = $event; p.serienEntschieden = true" />
                      <span v-if="serienSicht(p).gewaehlt" class="pb-2 text-sm">→ <span class="font-semibold tnum">{{ snText(serienSicht(p).gewaehlt.von, serienSicht(p).gewaehlt.bis, serienSicht(p).stellen) }}</span> <span class="text-mute">({{ serienMengeVon(p) }} Stk)</span></span>
                    </div>
                    <p v-for="(m, mi) in serienSicht(p).meldungen" :key="mi" class="mt-1 flex items-start gap-1.5" :class="{ ok: 'text-ok', warn: 'text-warn', fehler: 'text-accent', info: 'text-mute' }[m.art]">
                      <CheckCircle2 v-if="m.art === 'ok'" :size="13" class="mt-px shrink-0" /><AlertTriangle v-else-if="m.art !== 'info'" :size="13" class="mt-px shrink-0" /><CircleHelp v-else :size="13" class="mt-px shrink-0" />{{ m.text }}
                    </p>
                    <p v-if="serienSicht(p).entscheiden" class="mt-1.5 font-medium text-warn">Bitte wählen: Bestellung übernehmen, CNC One übernehmen oder eine eigene erste Nummer eintragen.</p>
                  </div>
                  <button v-else-if="!alsAenderung && (!ziel || p.auftragKey)" type="button" class="inline-flex items-center gap-1 self-start text-xs text-mute hover:text-accent" @click="serienVonHand(p)"><Hash :size="12" /> Seriennummern angeben</button>
                  <!-- alles, was im PDF zu dieser Position steht -->
                  <details v-if="p.angaben?.length" class="rounded-xl border border-line px-3 py-2 text-xs" open>
                    <summary class="cursor-pointer text-mute">Laut Bestellung (alle Spalten)</summary>
                    <dl class="mt-1.5 grid gap-x-4 gap-y-1 sm:grid-cols-[auto_1fr]">
                      <template v-for="a in p.angaben" :key="a.spalte"><dt class="text-mute">{{ a.spalte }}</dt><dd class="tnum">{{ a.wert }}</dd></template>
                    </dl>
                  </details>

                  <!-- Änderungsbestellung: alt und neu -->
                  <div v-if="alsAenderung && p.aktiv" class="rounded-xl border px-3.5 py-3 text-sm" :class="aenderungVon(p)?.problem || doppelt(p) || !p.auftragKey ? 'border-warn/60 bg-warn/5' : aenderungVon(p)?.anders ? 'border-accent/50 bg-accent-soft/30' : 'border-line'">
                    <p v-if="!p.auftragKey" class="flex items-start gap-1.5 text-xs text-warn"><AlertTriangle :size="13" class="mt-px shrink-0" /> Diese Zeile gehört zu keiner Position des Auftrags und wird übersprungen. Neue Bauteile kommen über „Auftrag ändern“ aus einem gesendeten Angebot dazu.</p>
                    <template v-else>
                      <div class="grid grid-cols-[auto_auto_1fr] items-center gap-x-4 gap-y-1.5 tnum">
                        <template v-for="f in [{ id: 'menge', name: 'Menge', text: (x) => `${x} Stk` }, { id: 'preis', name: 'Stückpreis', text: eur }, { id: 'termin', name: 'Liefertermin', text: (x) => de(x) || 'offen' }]" :key="f.id">
                          <label class="flex items-center gap-2" :class="aenderungVon(p)[f.id].anders ? '' : 'text-mute'"><input type="checkbox" class="h-4 w-4 accent-[var(--color-accent)]" :checked="aenderungVon(p)[f.id].nehmen" :disabled="!aenderungVon(p)[f.id].anders || !!aenderungVon(p)[f.id].gesperrt" @change="p.wahl[f.id] = $event.target.checked" /> {{ f.name }}</label>
                          <span class="text-mute">{{ f.text(aenderungVon(p)[f.id].alt) }}</span>
                          <span v-if="aenderungVon(p)[f.id].anders">→ <strong :class="aenderungVon(p)[f.id].nehmen ? 'text-accent' : 'text-mute line-through'">{{ f.text(aenderungVon(p)[f.id].neu) }}</strong><span v-if="f.id === 'menge' && aenderungVon(p).menge.neu === 0" class="ml-2 text-xs text-warn">Position entfällt</span><span v-if="aenderungVon(p)[f.id].gesperrt" class="ml-2 text-xs text-warn">{{ aenderungVon(p)[f.id].gesperrt }}</span></span>
                          <span v-else class="text-xs text-mute">unverändert</span>
                        </template>
                      </div>
                      <div v-if="aenderungVon(p).kosten.fragen" class="mt-2.5 flex flex-wrap items-center gap-1.5 text-xs">
                        <span class="w-full text-mute">Einmalige Kosten im Auftrag: {{ altZu(p).kosten.map((k) => `${k.label} ${eur(k.betrag)}`).join(', ') }}</span>
                        <button v-for="k in [{ id: 'enthalten', text: 'im neuen Stückpreis enthalten' }, { id: 'extra', text: 'kommen weiter dazu' }]" :key="k.id" type="button" class="rounded-full border px-3 py-1" :class="aenderungVon(p).kosten.art === k.id ? 'border-accent bg-accent-soft text-accent' : 'border-line text-mute hover:text-ink'" @click="p.wahl.kosten = k.id">{{ k.text }}</button>
                      </div>
                      <div class="mt-2.5 border-t border-line pt-2 text-xs tnum"><span class="text-mute">Betrag der Position</span> {{ eur(aenderungVon(p).betragAlt) }}<template v-if="Math.abs(aenderungVon(p).betragNeu - aenderungVon(p).betragAlt) >= 0.005"> → <strong>{{ eur(aenderungVon(p).betragNeu) }}</strong></template></div>
                      <p v-if="aenderungVon(p).problem" class="mt-1.5 flex items-start gap-1.5 text-xs text-warn"><AlertTriangle :size="13" class="mt-px shrink-0" /> {{ aenderungVon(p).problem }}</p>
                      <p v-if="doppelt(p)" class="mt-1.5 flex items-start gap-1.5 text-xs text-warn"><AlertTriangle :size="13" class="mt-px shrink-0" /> Eine andere Zeile gehört zur selben Position des Auftrags.</p>
                      <p v-if="p.serien && p.serienAuftrag && p.serien.von !== p.serienAuftrag.von" class="mt-1.5 flex items-start gap-1.5 text-xs text-warn"><Hash :size="13" class="mt-px shrink-0" /> Die Bestellung nennt andere Seriennummern (ab {{ p.serien.von }}). Im Auftrag bleiben die bisherigen ab {{ p.serienAuftrag.von }}.</p>
                    </template>
                  </div>
                  <!-- Abgleich -->
                  <div v-else-if="!alsAenderung && abgleichVon(p)" class="rounded-xl px-3.5 py-2.5 text-xs" :class="STATUS[abgleichVon(p).status]?.klasse">
                    <div class="flex flex-wrap items-center gap-2 font-medium">
                      <component :is="STATUS[abgleichVon(p).status]?.icon" :size="14" /> {{ STATUS[abgleichVon(p).status]?.text }}
                      <span v-if="abgleichVon(p).status === 'abweichend'" class="tnum">({{ abgleichVon(p).differenz > 0 ? '+' : '' }}{{ eur(abgleichVon(p).differenz) }} auf die Position)</span>
                      <span v-if="abgleichVon(p).gegen" class="font-normal opacity-80">· verglichen mit dem letzten Auftrag</span>
                    </div>
                    <div v-if="abgleichVon(p).hinweis" class="mt-0.5">{{ abgleichVon(p).hinweis }}</div>
                    <div v-if="erwartetVon(p) && abgleichVon(p).bestellt != null" class="mt-1 grid gap-x-6 gap-y-0.5 text-ink/80 tnum sm:grid-cols-2">
                      <span>{{ ziel ? 'Auftrag' : 'Angebot' }}: {{ p.menge }} × {{ eur(erwartetVon(p).einzelpreis) }}<template v-if="kostenSumme(erwartetVon(p))"> + {{ eur(kostenSumme(erwartetVon(p))) }} Kosten</template> = {{ eur(abgleichVon(p).angeboten) }} ({{ eur(abgleichVon(p).umgelegt) }} je Stück)</span>
                      <span>Bestellung: {{ p.menge }} × {{ eur(p.preis) }} = {{ eur(abgleichVon(p).bestellt) }}</span>
                    </div>
                  </div>
                  <ParallelHinweis :stellen="laeuftSchon(p)" text="Läuft gerade schon in" />
                  <p v-if="!ziel && p.letzterAuftrag" class="text-xs text-mute">Zuletzt bestellt in <RouterLink :to="`/auftraege/${p.letzterAuftrag.auftrag}`" class="text-accent hover:underline" @click="emit('schliessen')">{{ p.letzterAuftrag.auftrag }}</RouterLink>: {{ p.letzterAuftrag.menge }} Stk zu {{ eur(p.letzterAuftrag.jeStueck) }} je Stück ({{ de(p.letzterAuftrag.datum) }})</p>

                  <div class="flex flex-wrap items-end gap-4">
                    <div v-if="!ziel && p.quelle >= 0" class="flex flex-wrap gap-1.5 text-xs">
                      <span class="label w-full">Im Auftrag (und auf AB und Rechnung)</span>
                      <button type="button" class="rounded-full border px-3 py-1" :class="p.preisform === 'Bestellung' ? 'border-accent bg-accent-soft text-accent' : 'border-line text-mute'" @click="p.preisform = 'Bestellung'">wie bestellt: alles im Stückpreis</button>
                      <button type="button" class="rounded-full border px-3 py-1" :class="p.preisform === 'Angebot' ? 'border-accent bg-accent-soft text-accent' : 'border-line text-mute'" @click="p.preisform = 'Angebot'">wie angeboten: Stückpreis und Kosten</button>
                    </div>
                    <button v-if="pos.length > 1" type="button" class="ml-auto inline-flex items-center gap-1 text-xs text-mute hover:text-warn" @click="pos.splice(i, 1)"><Trash2 :size="13" /> entfernen</button>
                  </div>
                </div>
              </div>
            </div>
            <button type="button" class="btn text-xs" @click="pos.push(neuePosition({}))"><Plus :size="14" /> Position hinzufügen</button>
            <section v-if="bleibt.length" class="rounded-2xl border border-line p-4 text-sm">
              <div class="font-semibold">Nicht in der Änderungsbestellung: bleibt unverändert</div>
              <div v-for="x in bleibt" :key="x.key" class="mt-2 flex items-center gap-3"><PartImage :teil="x.teil" :groesse="36" /><span class="min-w-0 flex-1 break-words">{{ x.teil.name }} <span class="text-xs text-mute">{{ x.teil.teilenummer }}<template v-if="x.bestellposition"> · Pos. {{ x.bestellposition }}</template></span></span><span class="text-mute tnum">{{ x.menge }} × {{ eur(x.einzelpreis) }}</span></div>
            </section>

            <!-- Zeichnungen und Modelle: kommen beim Anlegen an das Bauteil der gewählten Position -->
            <section class="rounded-2xl border border-line p-4">
              <div class="mb-2 flex flex-wrap items-center gap-2">
                <FileText :size="15" class="text-accent" /><span class="text-sm font-semibold">Zeichnungen und 3D-Modelle</span>
                <span class="text-xs text-mute">kommen an das Bauteil der Position; weitere einfach hierher ziehen (auch ZIP)</span>
                <label class="btn ml-auto cursor-pointer !py-1 text-xs"><Plus :size="13" /> Dateien<input type="file" multiple accept=".pdf,.step,.stp,.zip,application/pdf" class="hidden" @change="dazu([...$event.target.files]); $event.target.value = ''" /></label>
              </div>
              <p v-if="!zusatz.length" class="text-xs text-mute">Keine.</p>
              <div v-for="(z, k) in zusatz" :key="z.file.name + z.file.size" class="flex flex-wrap items-center gap-2 border-t border-line py-1.5 text-sm first:border-0">
                <component :is="z.art === 'STEP' ? Box : FileText" :size="14" class="shrink-0 text-accent" />
                <span class="min-w-0 flex-1 break-all">{{ z.file.name }}</span>
                <select v-model="z.pos" class="field !w-auto !py-1 text-xs" :class="z.pos < 0 ? '!border-warn' : ''">
                  <option :value="-1">– keiner Position –</option>
                  <option v-for="(p, i) in pos" :key="i" :value="i">{{ p.bestellposition ? `Pos. ${p.bestellposition} · ` : '' }}{{ p.teilenummer || p.bezeichnung || `Position ${i + 1}` }}</option>
                </select>
                <button type="button" class="text-mute hover:text-warn" title="Entfernen" @click="zusatz.splice(k, 1)"><X :size="14" /></button>
              </div>
            </section>
          </div>
          </div>

          <footer v-if="schritt === 'pruefen'" class="flex flex-wrap items-center gap-3 border-t border-line px-6 py-4">
            <div class="text-sm">
              <span class="text-mute">{{ aktive.length }} {{ aktive.length === 1 ? 'Position' : 'Positionen' }}</span>
              <template v-if="!ziel"> · <span class="font-semibold tnum">{{ eur(summe) }}</span> netto</template>
              <template v-else-if="alsAenderung"> · {{ geaenderte }} geändert · <span class="tnum">Auftragswert {{ eur(ziel.netto) }} → <strong>{{ eur(nettoNeu) }}</strong></span></template>
              <span v-if="abweichungen && !alsAenderung" class="ml-2 text-warn">· {{ abweichungen }} mit Preisabweichung (Toleranz {{ String(toleranz).replace('.', ',') }} %)</span>
            </div>
            <span v-if="aenderungFehlt" class="text-xs text-warn">{{ aenderungFehlt }}</span>
            <span v-else-if="serienFehlt" class="text-xs text-warn">{{ serienFehlt }}</span>
            <span v-else-if="fehlt" class="text-xs" :class="ziel ? 'text-mute' : 'text-warn'">{{ fehlt }}</span>
            <button class="btn ml-auto" @click="emit('schliessen')">Abbrechen</button>
            <button v-if="alsAenderung" class="btn btn-primary" :disabled="arbeitet || !!aenderungFehlt" @click="aendern"><PencilLine :size="16" /> {{ geaenderte ? 'Änderung übernehmen' : 'Nur ablegen, nichts geändert' }}</button>
            <button v-else-if="ziel" class="btn btn-primary" :disabled="arbeitet || !kunde || !!serienFehlt" @click="koppeln"><Link2 :size="16" /> An Auftrag koppeln</button>
            <button v-else class="btn btn-primary" :disabled="arbeitet || blockiert" @click="anlegen"><ShoppingCart :size="16" /> Auftrag anlegen</button>
          </footer>
        </div>
      </Transition>
    </div>
  </Teleport>
</template>
