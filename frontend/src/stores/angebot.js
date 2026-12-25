import { defineStore } from 'pinia';
import { ref, computed, watch, nextTick, markRaw } from 'vue';
import { berechne, summe } from '../lib/calc.js';
import { uid } from '../lib/format.js';
import { eur } from '../lib/format.js';
import { useUi } from './ui.js';
import { useBelege } from './belege.js';
import { useSchwaerzen } from './schwaerzen.js';
import { hauptZeichnung, istGeschwaerzt } from '../lib/zuordnung.js';
import { einstellung, einstellungSpeichern } from '../data/einstellungen.js';
import { call, hochladen } from '../data/api.js';
import { teilenummerTrennen, nummerSchluessel } from '../lib/teilenummer.js';
import { regelAnlernen, revisionAusName, revisionVergleichen } from '../lib/revision.js';
import { repo, stammdatenRoh } from '../data/repo.js';
import { leererArbeitsgang } from '../lib/fertigung.js';
import { leeresRoh } from '../lib/rohmaterial.js';
import { anforderungenVon, mitSpezifikation } from '../lib/werkstoffbaum.js';

export function neuesTeil(name = 'Neues Bauteil') {
  return {
    id: uid(),
    name,
    teilenummer: '',
    zeichnungsnr: '',
    revision: '',
    zeichnungsdatum: '', // Stand der Zeichnung laut Anfrage (zur Information)
    menge: 10,
    maschine: '',
    satzRuest: 0,
    satzStueck: 0,
    ruestMin: 0,
    stueckMin: 0,
    ruestBetrag: 0,
    stueckBetrag: 0,
    material: '',
    materialPreisKg: 0,
    materialPreisArt: 'kg', // 'kg' = Gewicht × €/kg, 'stueck' = fester Betrag je Stück
    materialStueckFest: 0,
    gewichtKg: 0,
    aufmass: 0,
    pauschalMaterial: 0,
    pauschalAlsZeile: false,
    einmalkosten: 0,
    einmalkostenText: 'Entwicklungskosten', // Bezeichnung der Zeile im Angebot
    messkosten: 0,
    sonderkosten: 0,
    sonderkostenText: '', // Bezeichnung im Angebot, leer = „Sonderkosten“
    expresskosten: 0,
    inStueckpreis: { ruest: false, einmal: false, mess: false, sonder: false, express: false },
    preisart: 'kalkuliert', // oder 'fest': Stückpreis ohne Kalkulation (festpreis, bei Staffeln je Stufe `preis`)
    festpreis: 0,
    zielpreis: 0, // Zielpreis je Stück zum Rückwärtskalkulieren (nur Vergleich, bei Staffeln je Stufe `ziel`)
    zielSatz: 0, // Stundensatz, falls die Kalkulation keine Zeiten hat (0 = Satz der Maschine)
    zielMin: 0, // eigene Fertigungszeit je Stück für den Zielpreis (0 = aus der Kalkulation; bei Staffeln je Stufe `zielMin`)
    staffel: { aktiv: false, stufen: [{ menge: 5, extra: 0 }, { menge: 25, extra: 0 }, { menge: 100, extra: 0 }] },
    seriennummern: false,
    arbeitsgaenge: [],
    dateien: [],
    vorschaubild: '',
    liefertermin: '', // intern: geht in Auftrag und Fertigung, steht nicht im Angebot
    werkstoffDrucken: false, // Werkstoff im Angebots-PDF nennen
    infoKunde: '', // Beschreibung für den Kunden, steht im Angebot
    notizIntern: '', // nur intern, wird am Bauteil gespeichert
  };
}

// Art einer Datei nach der Endung: STEP-Modell, Zeichnung (PDF) oder sonstige
export function dateiArt(name) {
  const ext = (/\.([^.]+)$/.exec(name)?.[1] ?? '').toLowerCase();
  return ['step', 'stp'].includes(ext) ? 'STEP' : ext === 'pdf' ? 'Zeichnung' : ext.toUpperCase() || 'Datei';
}
// Gescannte Zeichnung als TIF: wird beim Hochladen zum PDF
export const istTif = (name) => /\.tiff?$/i.test(name ?? '');

const dateiname = (url) => decodeURIComponent(url.split('/').pop() ?? url);

// Beispiel-Bauteile zum Ausprobieren (Befehl "Beispiel-Bauteile einfügen")
function demoTeile() {
  const a = neuesTeil('Flansch DN50');
  Object.assign(a, {
    teilenummer: 'F31.683.122', zeichnungsnr: 'Z-4711-B', menge: 50, maschine: 'Hermle C42',
    satzRuest: 105, satzStueck: 105, ruestMin: 90, stueckMin: 14,
    material: '1.4404 Edelstahl', materialPreisKg: 8.1, gewichtKg: 1.35, messkosten: 45,
  });
  a.staffel.aktiv = true;
  const plan = (name, typ, extra = {}) => ({ id: uid(), name, typ, maschine: '', satz: 0, ruestMin: 0, stueckMin: 0, lieferant: '', fremdProStk: 0, fremdEinmal: 0, anfrageId: '', ...extra });
  a.arbeitsgaenge = [
    plan('Drehen', 'intern', { maschine: 'CTX400', satz: 88, ruestMin: 45, stueckMin: 6 }),
    plan('Fräsen', 'intern', { maschine: 'Hermle C42', satz: 105, ruestMin: 45, stueckMin: 8 }),
    plan('Oberflächenbehandlung', 'fremd', { lieferant: 'Eloxal Beispiel GmbH', fremdProStk: 1.8 }),
  ];
  const b = neuesTeil('Distanzhülse');
  Object.assign(b, {
    teilenummer: 'P27.135.322', menge: 200, maschine: 'CTX400', satzRuest: 88, satzStueck: 88,
    ruestMin: 45, stueckMin: 2.5, material: '1.4305 Automatenstahl', materialPreisKg: 6.9, gewichtKg: 0.12,
  });
  const c = neuesTeil('Gehäusedeckel');
  Object.assign(c, {
    teilenummer: 'G-2210', zeichnungsnr: 'Z-5120-A', menge: 12, maschine: 'Mori NTX2000', satzRuest: 125, satzStueck: 125,
    ruestMin: 120, stueckMin: 38, material: 'EN AW-7075 Aluminium', materialPreisKg: 9.8, gewichtKg: 2.9,
    messkosten: 60, expresskosten: 150,
  });
  return [a, b, c];
}

// bestellung: { nr, datum, datei } bei einem Entwurf aus einer Bestellung des Kunden (wird nicht gesendet, daraus entsteht direkt der Auftrag)
const leererKopf = () => ({ kundeId: '', anfrageNr: '', angebotsfrist: '', gueltigWochen: 4, lieferzeit: 'Nach Absprache', projekt: '', kontaktName: '', kontaktEmail: '', materialDrucken: false, bestellung: null });

// Das Angebot, an dem gerade gearbeitet wird. Es liegt als Entwurf in Frappe und wird nach jeder Änderung
// kurz verzögert gespeichert. In Frappe merkt sich die Workbench je Benutzer, welches Angebot offen war.
export const useAngebot = defineStore('angebot', () => {
  const ui = useUi();
  const belege = useBelege();
  const sitzung = { angebotId: einstellung('workbenchAngebot'), auswahlId: einstellung('workbenchAuswahl') };

  const kopf = ref(leererKopf());
  const teile = ref([]);
  const auswahlId = ref(null);
  const angebotId = ref(null);
  // Mail-Anfrage, aus der das Angebot entstanden ist: { id, betreff, vonName, vonEmail } oder null
  const mailAnfrage = ref(null);
  // (vor dem Wiederaufnehmen des letzten Entwurfs beim Start deklariert, sonst bricht ausAngebot ab)
  // Bestell-PDFs zum Nachsehen: die des Entwurfs (aus dem Bestell-Import) und die der Aufträge zu diesem Angebot
  const bestellungen = ref([]);
  const bestellPdfs = computed(() => [
    ...(kopf.value.bestellung?.datei ? [{ auftrag: '', nr: kopf.value.bestellung.nr ?? '', datei: kopf.value.bestellung.datei }] : []),
    ...bestellungen.value.filter((x) => x.datei !== kopf.value.bestellung?.datei),
  ]);
  // Im Mail-Verlauf nachgeschickte Zeichnungen/Modelle, die zugeordnet werden sollen: { mailId, liste } oder null
  const nachgereicht = ref(null);
  // Zuordnung zu den Stammdaten je Workbench-Bauteil: { [teilId]: { bauteilId, herkunft: 'neu' | 'bestand', seriennummern } }
  const zuordnung = ref({});
  // 'gespeichert' | 'offen' | 'speichert' | 'fehler'
  const speicherStand = ref('gespeichert');
  // Laufende Uploads je Workbench-Bauteil: { [teilId]: [Dateiname, …] }
  const uploads = ref({});
  // Aus der Zeichnung erkannte Angaben je Workbench-Bauteil (nur im Browser, bis übernommen oder verworfen):
  // { [teilId]: { stand: 'laeuft' | 'fertig' | 'fehler', datei, seite, felder, werkstoffNr, passende, vorlage, gelernt, fehler } }
  const erkennungen = ref({});
  // Anlernen: welches Feld gerade per Klick in der Zeichnung gesucht wird { teilId, feld, label }; Markierung in der Zeichnung { teilId, lage }
  const anlernen = ref(null);
  const markierung = ref(null);
  // Stelle, an die die Zeichnungsansicht heranzoomt (Fadenkreuz in der Erkennung) { teilId, lage, n }
  const fokus = ref(null);
  // Nur ansehen: gesendetes Angebot zum Nachsehen der Kalkulation (aus Angebot oder Auftrag geöffnet). Nichts wird gespeichert.
  // { status, auftragId, zurueckZu } oder null; zurueckZu = Entwurf, der vorher offen war
  const nurAnsicht = ref(null);

  let unterdrueckt = true;
  let timer = 0;
  let laeuft = false;
  let nochmal = false;
  let laufend = Promise.resolve();
  // Alle Uploads der Workbench nacheinander (Dateien, Vorschaubilder im Hintergrund, Bestell-PDF): gleichzeitig
  // kollidieren die Einträge im Archiv-Protokoll (Nummernkreis, Deadlock)
  let uploadKette = Promise.resolve();
  const hochladenNacheinander = (...args) => {
    const p = uploadKette.then(() => hochladen(...args));
    uploadKette = p.catch(() => {});
    return p;
  };

  const ergebnisse = computed(() => Object.fromEntries(teile.value.map((t) => [t.id, berechne(t)])));
  const netto = computed(() => summe(Object.values(ergebnisse.value)));
  // Frühester Liefertermin der Bauteile: nur als Hinweis; die Lieferzeit im Kopf bleibt frei änderbar
  const fruehesterTermin = computed(() => teile.value.map((t) => t.liefertermin).filter(Boolean).sort()[0] ?? '');
  const auswahl = computed(() => teile.value.find((t) => t.id === auswahlId.value) ?? null);

  async function ruhig(fn) {
    unterdrueckt = true;
    fn();
    await nextTick();
    unterdrueckt = false;
  }

  // Teilenummer nachtragen, auch im gesendeten/bestellten Angebot (Nur-Ansicht): der Server legt das Bauteil an und trägt
  // es in Angebot, Aufträgen und Fertigung ein, wo es fehlt.
  async function teilenummerNachtragen(key, nummer) {
    const rec = await call('cnc_one.api.angebot.teilenummer_nachtragen', { angebot: angebotId.value, key, teilenummer: nummer });
    const t = teile.value.find((x) => x.id === key);
    if (t) { t.teilenummer = String(nummer).trim(); t.nummerQuelle = 'Hand'; }
    const p = rec.positionen.find((x) => x.key === key);
    if (p?.bauteilId) zuordnung.value = { ...zuordnung.value, [key]: { bauteilId: p.bauteilId, herkunft: p.herkunft, seriennummern: !!p.seriennummern, revision: p.bauteilRevision ?? '', revisionen: p.bauteilRevisionen ?? [], revisionDateien: p.bauteilRevisionDateien ?? [], frueher: p.bauteilFrueher ?? null } };
    return p?.bauteilId ?? '';
  }

  // Von Hand eingefügter alter Stand (AlterStandDialog): Revisionen des Bauteils und „schon gefertigt“ nachziehen
  function alterStandEingetragen(teil, r) {
    const z = zuordnung.value[teil.id];
    if (!z || z.bauteilId !== r.bauteil) return;
    zuordnung.value = { ...zuordnung.value, [teil.id]: { ...z, ...revisionenVon(r), frueher: r.frueher } };
    if (teil.frueher && r.frueher.gefertigt) teil.frueher = { ...r.frueher };
  }

  function zuordnungAus(positionen) {
    const m = {};
    for (const p of positionen) {
      if (p.bauteilId) m[p.key] = { bauteilId: p.bauteilId, herkunft: p.herkunft, seriennummern: !!p.seriennummern, revision: p.bauteilRevision ?? '', revisionen: p.bauteilRevisionen ?? [], revisionDateien: p.bauteilRevisionDateien ?? [], frueher: p.bauteilFrueher ?? null };
      // interne Notiz steht am Bauteil: ist sie im Angebot leer, die vom Bauteil zeigen
      const t = teile.value.find((x) => x.id === p.key);
      if (t && !t.notizIntern && p.bauteilNotiz) t.notizIntern = p.bauteilNotiz;
    }
    zuordnung.value = m;
  }

  // Ist nur ansehen aktiv, ändert sich nichts: Hinweis zeigen und true liefern
  function gesperrt() {
    if (!nurAnsicht.value) return false;
    ui.toast('Gesendetes Angebot: nur ansehen, Änderungen sind nicht möglich', 'warn');
    return true;
  }

  // Gespeichertes Angebot laden: ein Entwurf zum Weiterbearbeiten, ein gesendetes nur zum Ansehen.
  // auswahl: Position (Workbench-Bauteil), die gleich gewählt sein soll; auftragId: von dort geöffnet
  async function ausAngebot(record, { auswahl = '', auftragId = '' } = {}) {
    const ansehen = record.status !== 'Entwurf';
    if (speicherStand.value === 'offen' && !nurAnsicht.value) await speichern();
    const zurueckZu = ansehen ? (nurAnsicht.value ? nurAnsicht.value.zurueckZu : angebotId.value && angebotId.value !== record.id ? angebotId.value : '') : '';
    clearTimeout(timer);
    unterdrueckt = true;
    nurAnsicht.value = ansehen ? { status: record.status, auftragId, zurueckZu } : null;
    const k = JSON.parse(JSON.stringify(record.kopf));
    kopf.value = {
      kundeId: k.kundeId, anfrageNr: k.anfrageNr, angebotsfrist: k.angebotsfrist ?? '', gueltigWochen: k.gueltigWochen, lieferzeit: k.lieferzeit,
      projekt: k.projekt ?? '', kontaktName: k.kontaktName ?? '', kontaktEmail: k.kontaktEmail ?? '', materialDrucken: !!k.materialDrucken,
      bestellung: k.bestellung?.nr || k.bestellung?.datei ? k.bestellung : null,
    };
    // ältere Angebote hatten „Werkstoff nennen“ nur für das ganze Angebot: an die Positionen übertragen
    teile.value = record.positionen.map((p) => {
      const t = JSON.parse(JSON.stringify(p.teil));
      if (t.werkstoffDrucken === undefined) t.werkstoffDrucken = !!k.materialDrucken;
      return t;
    });
    auswahlId.value = teile.value.find((t) => t.id === (auswahl || sitzung.auswahlId))?.id ?? teile.value[0]?.id ?? null;
    angebotId.value = record.id;
    mailAnfrage.value = record.mailAnfrage ?? null;
    bestellungen.value = record.bestellungen ?? [];
    zuordnungAus(record.positionen);
    speicherStand.value = 'gespeichert';
    nextTick().then(() => { unterdrueckt = false; });
  }

  // Speichert den Entwurf. Läuft schon ein Speichern, wird danach noch einmal gespeichert; der Aufrufer wartet auf das
  // laufende (wichtig beim Hochladen: die Dateien brauchen die Angebotsnummer).
  function speichern() {
    clearTimeout(timer);
    if (nurAnsicht.value) return Promise.resolve();
    if (laeuft) { nochmal = true; return laufend; }
    laufend = speichernJetzt();
    return laufend;
  }

  async function speichernJetzt() {
    if (!angebotId.value && !teile.value.length && !kopf.value.kundeId) { speicherStand.value = 'gespeichert'; return; }
    laeuft = true;
    speicherStand.value = 'speichert';
    const nettoClient = netto.value;
    try {
      const rec = await belege.angebotSpeichern({ angebotId: angebotId.value, kopf: kopf.value, teile: teile.value });
      angebotId.value = rec.id;
      mailAnfrage.value = rec.mailAnfrage ?? null;
      bestellungen.value = rec.bestellungen ?? [];
      zuordnungAus(rec.positionen);
      // Ein Bestandsbauteil bringt sein Seriennummern-Kennzeichen aus den Stammdaten mit
      for (const p of rec.positionen) {
        const t = teile.value.find((x) => x.id === p.key);
        if (t && p.herkunft === 'bestand' && !!t.seriennummern !== !!p.seriennummern) t.seriennummern = !!p.seriennummern;
      }
      if (!nochmal && Math.abs(rec.netto - nettoClient) > 0.01) {
        ui.toast(`Server rechnet anders: ${eur(rec.netto)} statt ${eur(nettoClient)}`, 'warn');
      }
      speicherStand.value = 'gespeichert';
    } catch (e) {
      speicherStand.value = 'fehler';
      ui.toast(e.message, 'warn');
    } finally {
      laeuft = false;
      if (nochmal) { nochmal = false; speichern(); }
    }
  }

  function planeSpeichern() {
    if (unterdrueckt || nurAnsicht.value) return;
    if (!angebotId.value && !teile.value.length && !kopf.value.kundeId) return;
    speicherStand.value = 'offen';
    clearTimeout(timer);
    timer = setTimeout(speichern, 900);
  }

  watch([kopf, teile], planeSpeichern, { deep: true });
  // Kunde erst nach dem Ablegen gewählt: offene Erkennungen mit der Vorlage dieses Kunden neu lesen,
  // ohne Vorlage zumindest ein schon vorhandenes Bauteil dieses Kunden verwenden
  watch(() => kopf.value.kundeId, async (kunde, vorher) => {
    if (!kunde || kunde === vorher || unterdrueckt) return;
    const offen = teile.value.filter((t) => erkennungen.value[t.id]?.stand === 'fertig' && erkennungen.value[t.id].vorlage?.kundeId !== kunde);
    if (!offen.length) return;
    const { regelnHolen } = await import('../lib/feldregeln/laden');
    const mitVorlage = !!(await regelnHolen(kunde).catch(() => ({ kunde: [] }))).kunde.length;
    for (const t of offen) {
      const e = erkennungen.value[t.id];
      const datei = t.dateien.find((d) => d.url === e?.datei);
      if (mitVorlage && datei) erkennenFuer(t, datei);
      else if (e) {
        const automatisch = await bestandAutomatisch(t, e.passende);
        if (automatisch) erkennungen.value[t.id] = { ...erkennungen.value[t.id], automatisch };
      }
    }
  });
  watch([angebotId, auswahlId], () => {
    if (nurAnsicht.value) return; // die Ansicht merkt sich nicht als zuletzt offenes Angebot
    einstellungSpeichern('workbenchAngebot', angebotId.value ?? '');
    einstellungSpeichern('workbenchAuswahl', auswahlId.value ?? '');
  });

  // Beim Start das zuletzt offene Entwurf-Angebot wieder aufnehmen
  const letztes = sitzung.angebotId ? belege.angebot(sitzung.angebotId) : null;
  if (letztes && letztes.status === 'Entwurf') ausAngebot(letztes);
  else nextTick().then(() => { unterdrueckt = false; });

  async function neu() {
    if (speicherStand.value === 'offen') await speichern();
    nurAnsicht.value = null;
    await ruhig(() => {
      teile.value = [];
      zuordnung.value = {};
      auswahlId.value = null;
      angebotId.value = null;
      kopf.value = leererKopf();
      mailAnfrage.value = null;
      bestellungen.value = [];
      speicherStand.value = 'gespeichert';
    });
  }

  function hinzufuegen(name) {
    if (gesperrt()) return null;
    const t = neuesTeil(name);
    const letzte = auswahl.value;
    if (letzte) {
      Object.assign(t, {
        maschine: letzte.maschine, satzRuest: letzte.satzRuest, satzStueck: letzte.satzStueck,
        material: letzte.material, materialPreisKg: letzte.materialPreisKg,
      });
    }
    teile.value.push(t);
    auswahlId.value = t.id;
    return t;
  }

  // Aktuelle und bekannte Revisionen eines Bauteils aus den Stammdaten (für den Hinweis im Bauteil)
  const revisionenVon = (b) => ({ revision: b.revision ?? '', revisionen: [...new Set((b.revisionen ?? []).map((r) => r.revision).filter(Boolean))], revisionDateien: b.revisionen ?? [] });

  // Bestandsbauteil aus den Stammdaten ins Angebot übernehmen (Angaben und Arbeitsplan, ohne Kalkulationswerte)
  function ausBauteilHinzufuegen(b, materialien = []) {
    if (gesperrt()) return null;
    const t = neuesTeil(b.name || b.teilenummer);
    const m = materialien.find((x) => x.name === b.material);
    Object.assign(t, {
      teilenummer: b.teilenummer, zeichnungsnr: b.zeichnungsnr, revision: b.revision ?? '', material: b.material,
      materialPreisKg: m?.preisKg ?? 0, seriennummern: !!b.seriennummern,
      arbeitsgaenge: (b.arbeitsgaenge ?? []).map((ag) => ({ ...JSON.parse(JSON.stringify(ag)), id: uid(), anfrageId: '' })),
      // Zeichnung, Modell und Bild des Bauteils gleich mit anzeigen
      dateien: [
        ...(b.zeichnung ? [{ name: dateiname(b.zeichnung), art: 'Zeichnung', url: b.zeichnung }] : []),
        ...(b.stepDatei ? [{ name: dateiname(b.stepDatei), art: 'STEP', url: b.stepDatei }] : []),
      ],
      vorschaubild: b.vorschaubild ?? '',
      notizIntern: b.notizIntern ?? '',
    });
    if (b.spezifikation) spezifikationSetzen(t, b.spezifikation);
    zuordnung.value = { ...zuordnung.value, [t.id]: { bauteilId: b.id, herkunft: 'bestand', seriennummern: !!b.seriennummern, ...revisionenVon(b) } };
    teile.value.push(t);
    auswahlId.value = t.id;
    ui.toast(`Bestandsbauteil ${b.teilenummer} übernommen`, 'ok');
    return t;
  }

  function duplizieren(id) {
    if (gesperrt()) return null;
    const q = teile.value.find((t) => t.id === id);
    if (!q) return;
    const kopie = JSON.parse(JSON.stringify(q));
    kopie.id = uid();
    kopie.name = `${q.name} (Kopie)`;
    kopie.dateien = [];
    kopie.vorschaubild = '';
    // Arbeitsgänge der Kopie bekommen eigene Kennungen, sonst hängen Anfragen an beiden
    kopie.arbeitsgaenge = (kopie.arbeitsgaenge ?? []).map((a) => ({ ...a, id: uid(), anfrageId: '' }));
    const i = teile.value.findIndex((t) => t.id === id);
    teile.value.splice(i + 1, 0, kopie);
    auswahlId.value = kopie.id;
    ui.toast('Bauteil dupliziert');
  }

  function loeschen(id) {
    if (gesperrt()) return null;
    const i = teile.value.findIndex((t) => t.id === id);
    if (i < 0) return;
    const [weg] = teile.value.splice(i, 1);
    if (auswahlId.value === id) auswahlId.value = (teile.value[i] ?? teile.value[i - 1])?.id ?? null;
    ui.toast(`„${weg.name}“ entfernt`);
  }

  // Zwei Bauteile gehören zusammen (z. B. Zeichnung und Modell wurden nicht zusammen erkannt): die Dateien von „quelle“
  // kommen zu „ziel“, leere Angaben wie Teilenummer werden ergänzt, „quelle“ entfällt. Kalkulation, Menge und Arbeitsgänge
  // bleiben die von „ziel“.
  function zusammenfuehren(zielId, quelleId) {
    if (gesperrt()) return null;
    const ziel = teile.value.find((t) => t.id === zielId);
    const quelle = teile.value.find((t) => t.id === quelleId);
    if (!ziel || !quelle || ziel === quelle) return;
    const ohneZeichnung = !ziel.dateien.some((d) => d.art === 'Zeichnung');
    for (const d of quelle.dateien) if (!ziel.dateien.some((x) => x.url && x.url === d.url)) ziel.dateien.push(d);
    for (const k of ['teilenummer', 'zeichnungsnr', 'revision']) if (!ziel[k] && quelle[k]) ziel[k] = quelle[k];
    if (!ziel.vorschaubild && quelle.vorschaubild) ziel.vorschaubild = quelle.vorschaubild;
    teile.value.splice(teile.value.indexOf(quelle), 1);
    auswahlId.value = ziel.id;
    const z = ohneZeichnung && hauptZeichnung(ziel.dateien);
    if (z) erkennenFuer(ziel, z);
    ui.toast(`„${quelle.name}“ mit „${ziel.name}“ zusammengeführt`, 'ok');
  }

  function verschieben(id, richtung) {
    if (gesperrt()) return null;
    const i = teile.value.findIndex((t) => t.id === id);
    const j = i + richtung;
    if (i < 0 || j < 0 || j >= teile.value.length) return;
    const [t] = teile.value.splice(i, 1);
    teile.value.splice(j, 0, t);
  }

  // Teilenummer und Name einer neuen Position: Zeile der Anfragetabelle geht vor, sonst getrennt aus dem Dateinamen.
  // `nummerQuelle` sagt, woher die Teilenummer kommt ('Tabelle', 'Zeichnung', 'Dateiname'); die Workbench markiert alles,
  // was nur aus dem Dateinamen stammt, bis es von Hand oder durch die Zeichnung bestätigt ist.
  function nummerSetzen(t, basis, zeile = null) {
    const getrennt = teilenummerTrennen(basis);
    if (zeile?.teilenummer) {
      t.teilenummer = zeile.teilenummer;
      t.nummerQuelle = 'Tabelle';
      t.name = zeile.bezeichnung || (nummerSchluessel(getrennt.teilenummer) === nummerSchluessel(zeile.teilenummer) ? getrennt.name : '') || t.name;
    } else if (getrennt.teilenummer) {
      t.teilenummer = getrennt.teilenummer;
      t.nummerQuelle = 'Dateiname';
      if (getrennt.name) t.name = getrennt.name;
    }
    if (getrennt.revision && !t.revision) t.revision = getrennt.revision;
  }

  // Dateien hinzufügen und sofort hochladen (am Angebotsentwurf; beim Anlegen des Bauteils wandern sie dorthin).
  // Ohne Ziel ordnet lib/zuordnung.js zu: Zeichnung und Modell eines Bauteils (auch bei verschiedenen Namen) ergeben ein
  // Bauteil, das fehlende Gegenstück eines schon vorhandenen Bauteils kommt dorthin.
  async function dateienHinzufuegen(files, zielTeil = null) {
    if (gesperrt()) return null;
    // ZIPs (Kunden schicken Zeichnungen und Modelle oft gepackt) gleich auspacken
    const { mitZip } = await import('../lib/zipUi.js');
    files = await mitZip(files, ['pdf', 'step', 'stp', 'tif', 'tiff']);
    if (!files.length) return null;
    const auftraege = [];
    if (zielTeil) {
      for (const f of files) auftraege.push({ teil: zielTeil, datei: f });
    } else {
      const { gruppieren } = await import('../lib/zuordnung.js');
      const vorhandene = teile.value.map((t) => ({ id: t.id, name: t.name, dateien: t.dateien }));
      const gruppen = gruppieren(files.map((f) => ({ name: istTif(f.name) ? f.name.replace(/\.tiff?$/i, '.pdf') : f.name, art: istTif(f.name) ? 'Zeichnung' : dateiArt(f.name), ordner: f.ordner ?? '', paket: f.ausZip ? `${f.ausZip}/${f.ordner ?? ''}` : 'ablage', datei: f })), { vorhandene });
      let neu = 0;
      for (const g of gruppen) {
        // über das reaktive Array holen, sonst bemerkt das Speichern die hochgeladenen Dateien nicht
        let ziel = g.teilId ? teile.value.find((t) => t.id === g.teilId) : null;
        if (!ziel) {
          const id = hinzufuegen(g.basis).id;
          ziel = teile.value.find((t) => t.id === id);
          nummerSetzen(ziel, g.basis);
          neu++;
        }
        for (const d of g.dateien) auftraege.push({ teil: ziel, datei: d.datei });
      }
      ui.toast(`${files.length} Datei${files.length === 1 ? '' : 'en'} → ${neu} neue${neu === 1 ? 's' : ''} Bauteil${neu === 1 ? '' : 'e'}`, 'ok');
    }
    // Dateien hängen am Angebot: der Entwurf muss gespeichert sein
    if (!angebotId.value) await speichern();
    if (!angebotId.value) { ui.toast('Das Angebot ließ sich nicht speichern, die Dateien wurden nicht hochgeladen.', 'warn'); return; }
    // nacheinander hochladen: gleichzeitig kollidieren die Einträge im Archiv-Protokoll (Nummernkreis, Deadlock)
    for (const { teil, datei } of auftraege) uploads.value[teil.id] = [...(uploads.value[teil.id] ?? []), datei.name];
    for (const { teil, datei } of auftraege) await (async () => {
      try {
        const f = await hochladenNacheinander(datei, { doctype: 'Angebot', docname: angebotId.value });
        let eintrag = { id: f.name, name: datei.name, art: dateiArt(datei.name), groesse: datei.size, url: f.file_url };
        // gescannte TIF-Zeichnung: auf dem Server zum PDF (dann wie jede Zeichnung ansehen, messen, schwärzen)
        if (istTif(datei.name)) {
          const pdf = await call('cnc_one.api.mail.tif_als_pdf', { file_url: f.file_url, doctype: 'Angebot', docname: angebotId.value });
          eintrag = { id: pdf.id, name: pdf.name, art: 'Zeichnung', groesse: pdf.groesse, url: pdf.url };
        }
        teil.dateien.push(eintrag);
        // eine geschwärzte Fassung neben dem Original ist nur ein Bild: dort wird nichts gelesen
        if (eintrag.art === 'Zeichnung' && (!istGeschwaerzt(eintrag) || hauptZeichnung(teil.dateien)?.url === eintrag.url)) erkennenFuer(teil, eintrag);
        // neues Modell, neues Bild: das bisherige (z. B. vom Bestandsbauteil) entsteht beim Laden neu
        if (eintrag.art === 'STEP') teil.vorschaubild = '';
      } catch (e) {
        ui.toast(`${datei.name}: ${e.message}`, 'warn');
      } finally {
        uploads.value[teil.id] = (uploads.value[teil.id] ?? []).filter((n) => n !== datei.name);
      }
    })();
  }

  // Angebot aus einer Mail-Anfrage (cnc_one.api.mail.angebot_anlegen): Entwurf laden, je Zeichnung/Modell-Paar ein Bauteil
  // mit den schon hochgeladenen Dateien, danach die Zeichnungen erkennen. `bauteile`: in der Übernahme-Maske bestätigte
  // Angaben je Bauteil [{ pfade, werte, nummerQuelle }] (nicht gewählte Bauteile entstehen nicht); ohne Maske Mengen aus
  // dem Mailtext (mehrere = Staffel).
  async function ausMailAnfrage({ angebot, dateien = [], text = '', zeilen = [], bauteile = null }) {
    if (speicherStand.value === 'offen') await speichern();
    belege.einsetzen(angebot);
    await ausAngebot(angebot);
    if (!dateien.length) return;
    const [{ gruppieren, mengenAusText, dateiPfad }, { passtZu }] = await Promise.all([import('../lib/mailanfrage.js'), import('../lib/mailtabelle.js')]);
    // dieselbe Datei nur einmal (ältere Anfragen mit zwei gleichen ZIPs liefern sie doppelt)
    const gruppen = gruppieren(dateien.filter((d, i) => !d.url || dateien.findIndex((x) => x.url === d.url) === i));
    for (const g of gruppen) {
      const b = bauteile ? bauteile.find((x) => g.dateien.some((d) => x.pfade.includes(dateiPfad(d)))) : null;
      if (bauteile && !b) continue;
      const id = hinzufuegen(g.basis).id;
      const t = teile.value.find((x) => x.id === id);
      t.dateien = g.dateien.map((d) => ({ id: d.id, name: d.name, art: d.art, groesse: d.groesse, url: d.url }));
      if (b) {
        angabenSetzen(t, b);
        continue;
      }
      // bestätigte Zeile der Tabelle (Menge, Liefertermin), sonst Mengen aus dem Text
      const zeile = zeilen.find((z) => g.dateien.some((d) => (z.datei ? dateiPfad(d) === z.datei : passtZu(z.teilenummer, dateiPfad(d)))));
      // Teilenummer und Name: aus der Tabelle, sonst aus dem Dateinamen getrennt (die Zeichnung kann es danach bestätigen)
      nummerSetzen(t, g.basis, zeile);
      if (zeile?.liefertermin) t.liefertermin = zeile.liefertermin;
      const mengen = zeile?.menge?.length ? zeile.menge : mengenAusText(text, g.basis, { einziges: gruppen.length === 1 });
      if (mengen.length) t.menge = mengen[0];
      if (mengen.length > 1) t.staffel = { aktiv: true, stufen: mengen.map((menge) => ({ menge, extra: 0 })) };
    }
    auswahlId.value = teile.value[0]?.id ?? null;
    await speichern();
    for (const t of teile.value) {
      const z = hauptZeichnung(t.dateien);
      if (z) erkennenFuer(t, z);
    }
    const anzahl = bauteile ? teile.value.length : gruppen.length;
    ui.toast(`${anzahl} Bauteil${anzahl === 1 ? '' : 'e'} aus der Anfrage übernommen`, 'ok');
  }

  // Angaben aus der Übernahme-Maske ans Bauteil. Eine Teilenummer nur aus dem Dateinamen bleibt als solche markiert (die
  // Zeichnung darf sie ersetzen); leer = kommt aus dem Schriftfeld der Zeichnung.
  function angabenSetzen(t, { werte, nummerQuelle }) {
    const w = (k) => String(werte[k] ?? '').trim();
    t.teilenummer = w('teilenummer');
    t.nummerQuelle = t.teilenummer ? nummerQuelle || 'Mail' : '';
    if (w('name')) t.name = w('name');
    t.zeichnungsnr = w('zeichnungsnr');
    t.revision = w('revision');
    t.zeichnungsdatum = w('zeichnungsdatum');
    if (w('liefertermin')) t.liefertermin = w('liefertermin');
    if (w('werkstoff')) t.material = w('werkstoff');
    if (w('hinweis')) t.notizIntern = [t.notizIntern, `Aus der Anfrage: ${w('hinweis')}`].filter(Boolean).join('\n');
    const mengen = werte.menge ?? [];
    if (mengen.length) t.menge = mengen[0];
    if (mengen.length > 1) t.staffel = { aktiv: true, stufen: mengen.map((menge) => ({ menge, extra: 0 })) };
  }

  // ---- Im Mail-Verlauf nachgeschickte Zeichnungen/Modelle (Angebot gibt es schon)
  function nachgereichtZeigen(mailId, liste) {
    nachgereicht.value = liste?.length ? { mailId, liste } : null;
  }
  async function nachgereichtLaden() {
    if (!mailAnfrage.value?.id) return;
    try {
      const r = await call('cnc_one.api.mail.nachgereicht', { id: mailAnfrage.value.id });
      nachgereichtZeigen(mailAnfrage.value.id, r.liste);
      if (!r.liste.length) ui.toast('Keine neuen Dateien im Mail-Verlauf', 'ok');
    } catch (e) { ui.toast(e.message, 'warn'); }
  }
  // wahl: [{ url, ziel }] mit ziel = Bauteil-ID der Workbench, 'neu' (neues Bauteil, Zeichnung/Modell gepaart) oder
  // 'nein' (nicht übernehmen, der Hinweis verschwindet)
  async function nachgereichtUebernehmen(wahl) {
    const n = nachgereicht.value;
    if (!n || gesperrt()) return;
    try {
      const nein = wahl.filter((x) => x.ziel === 'nein').map((x) => x.url);
      if (nein.length) await call('cnc_one.api.mail.nachgereicht_ignorieren', { id: n.mailId, urls: nein });
      const rein = wahl.filter((x) => x.ziel !== 'nein');
      if (rein.length) {
        if (speicherStand.value === 'offen') await speichern();
        const eintraege = await call('cnc_one.api.mail.nachgereicht_uebernehmen', { id: n.mailId, urls: rein.map((x) => x.url) });
        const neue = [];
        for (const x of rein) {
          const e = eintraege.find((y) => y.url === x.url);
          if (!e) continue;
          const datei = { id: e.id, name: e.name, art: e.art, groesse: e.groesse, url: e.url };
          if (x.ziel === 'neu') { neue.push({ name: e.name, art: e.art, ordner: e.ordner, aus: e.aus, datei }); continue; }
          const t = teile.value.find((y) => y.id === x.ziel);
          if (!t) continue;
          t.dateien.push(datei);
          if (datei.art === 'STEP') t.vorschaubild = '';
          if (datei.art === 'Zeichnung' && hauptZeichnung(t.dateien)?.url === datei.url) erkennenFuer(t, datei);
        }
        if (neue.length) {
          const { gruppieren } = await import('../lib/zuordnung.js');
          for (const g of gruppieren(neue)) {
            const id = hinzufuegen(g.basis).id;
            const t = teile.value.find((y) => y.id === id);
            t.dateien = g.dateien.map((d) => d.datei);
            nummerSetzen(t, g.basis);
            const z = hauptZeichnung(t.dateien);
            if (z) erkennenFuer(t, z);
          }
        }
        await speichern();
        ui.toast(`${rein.length} nachgeschickte Datei${rein.length === 1 ? '' : 'en'} übernommen`, 'ok');
      }
      nachgereicht.value = null;
      if (mailAnfrage.value) mailAnfrage.value = { ...mailAnfrage.value, nachgereicht: 0 };
    } catch (e) { ui.toast(e.message, 'warn'); }
  }

  // Workbench aus einer Bestellung des Kunden (BestellungImportDialog): neuer Entwurf, Projekt = Bestellnummer, je
  // Bestellposition ein Bauteil. Wiederholteile bringen Kalkulation, Rohmaterial und Arbeitsgänge aus ihrem letzten
  // Angebot mit (`quelle`), sonst Zeichnung und Modell des Bauteils. Preis = Stückpreis der Bestellung (fester Preis),
  // Menge und Termin wie bestellt. Das Bestell-PDF hängt am Entwurf, Zeichnungen und Modelle an ihrer Position.
  // positionen: [{ bestellposition, teilenummer, bezeichnung, menge, preis, termin, zeichnungsnr, index, bauteil, quelle, frueher, dateien: [File] }]
  async function ausBestellung({ kundeId, bestellung, positionen, bestellPdf = null }) {
    await neu();
    const { kalkulationUebernehmen } = await import('../lib/historie.js');
    const neueTeile = [];
    for (const p of positionen) {
      const t = neuesTeil(p.bezeichnung || p.teilenummer || 'Bauteil');
      if (p.quelle?.angebot) {
        try {
          kalkulationUebernehmen(t, await call('cnc_one.api.historie.kalkulation', { angebot: p.quelle.angebot, position_key: p.quelle.angebotKey }), uid);
        } catch { ui.toast(`${p.teilenummer}: Kalkulation aus ${p.quelle.angebot} ließ sich nicht laden`, 'warn'); }
      } else if (p.bauteil?.material) {
        t.material = p.bauteil.material;
        if (p.bauteil.spezifikation) spezifikationSetzen(t, p.bauteil.spezifikation);
      }
      const b = p.bauteil;
      Object.assign(t, {
        teilenummer: b?.teilenummer || p.teilenummer || '',
        zeichnungsnr: p.zeichnungsnr || b?.zeichnungsnr || '',
        revision: p.index || '',
        menge: Math.max(1, Math.round(Number(p.menge) || 1)),
        liefertermin: p.termin || '',
        preisart: 'fest',
        festpreis: Number(p.preis) || 0,
        staffel: { ...(t.staffel ?? {}), aktiv: false, stufen: t.staffel?.stufen ?? [] },
        bestellung: { position: p.bestellposition || '', preis: Number(p.preis) || 0, menge: Math.max(1, Math.round(Number(p.menge) || 1)), termin: p.termin || '' },
        dateien: !p.dateien?.length && b ? [
          ...(b.zeichnung ? [{ name: dateiname(b.zeichnung), art: 'Zeichnung', url: b.zeichnung }] : []),
          ...(b.stepDatei ? [{ name: dateiname(b.stepDatei), art: 'STEP', url: b.stepDatei }] : []),
        ] : [],
        vorschaubild: !p.dateien?.some((f) => dateiArt(f.name) === 'STEP') ? (b?.vorschaubild ?? '') : '',
        seriennummern: b ? !!b.seriennummern : t.seriennummern,
      });
      if (p.frueher) t.frueher = { gefertigt: !!p.frueher.gefertigt, notiz: p.frueher.notiz ?? '' };
      neueTeile.push({ t, p });
    }
    await ruhig(() => {
      kopf.value = {
        ...leererKopf(), kundeId,
        projekt: bestellung?.nr ? `Bestellung ${bestellung.nr}` : 'Bestellung',
        lieferzeit: 'laut Bestellung',
        bestellung: { nr: bestellung?.nr ?? '', datum: bestellung?.datum ?? '', datei: '' },
      };
      teile.value = neueTeile.map((x) => x.t);
      auswahlId.value = teile.value[0]?.id ?? null;
    });
    await speichern();
    if (!angebotId.value) { ui.toast('Der Entwurf ließ sich nicht speichern.', 'warn'); return; }
    // Bestell-PDF und die Dateien der Positionen hochladen
    if (bestellPdf) {
      try {
        const f = await hochladenNacheinander(bestellPdf, { doctype: 'Angebot', docname: angebotId.value });
        kopf.value.bestellung = { ...kopf.value.bestellung, datei: f.file_url };
      } catch (e) { ui.toast(`${bestellPdf.name}: ${e.message}`, 'warn'); }
    }
    for (const { p } of neueTeile.filter((x) => x.p.dateien?.length)) {
      const teil = teile.value.find((x) => x.id === neueTeile.find((y) => y.p === p).t.id);
      await dateienHinzufuegen(p.dateien, teil);
    }
    await speichern();
    ui.toast(`${neueTeile.length} Position${neueTeile.length === 1 ? '' : 'en'} aus Bestellung ${bestellung?.nr ?? ''} übernommen`, 'ok');
  }

  // ---- Zeichnungserkennung nach Feldregeln (lib/feldregeln): Regeln des Kunden, dann Standard, zuletzt der Dateiname.
  // Übernommen wird erst nach Bestätigung in der Maske; angelernt wird im Erkennungs-Dialog (ErkennungDialog.vue).
  // Sichere Angaben aus dem Schriftfeld gleich eintragen, wenn die Position sie noch nicht aus Tabelle, Bestand oder von
  // Hand hat. Ein Wert nur aus dem Dateinamen wird vom Schriftfeld ersetzt.
  function ausZeichnung(teil, felder) {
    const sicher = (f) => (f && f.sicherheit === 'hoch' ? String(f.wert ?? '').trim() : '');
    const offen = !teil.teilenummer || teil.nummerQuelle === 'Dateiname';
    const nr = sicher(felder.teilenummer);
    if (offen && nr) {
      const vorher = teil.nummerQuelle === 'Dateiname';
      teil.teilenummer = nr;
      teil.nummerQuelle = 'Zeichnung';
      const name = sicher(felder.bezeichnung);
      if (name && (vorher || !teil.name || teil.name === 'Neues Bauteil')) teil.name = name;
    }
    const znr = sicher(felder.zeichnungsnr);
    if (znr && !teil.zeichnungsnr) teil.zeichnungsnr = znr;
    const rev = sicher(felder.revision);
    if (rev && !teil.revision) teil.revision = rev;
    // Revision aus dem Dateinamen gegen das Schriftfeld prüfen: gleich = bestätigt, sonst Hinweis an der Revision
    else if (rev && teil.revision && teil.revisionQuelle?.startsWith('Dateiname')) {
      if (revisionVergleichen(rev, teil.revision) === 0) { teil.revisionQuelle = 'Dateiname + Schriftfeld'; teil.revisionAbweichung = ''; }
      else teil.revisionAbweichung = `Schriftfeld: ${rev}`;
    }
    const datum = datumAusText(sicher(felder.zeichnungsdatum));
    if (datum && !teil.zeichnungsdatum) teil.zeichnungsdatum = datum;
    // Oberfläche, Wärmebehandlung, Toleranz, Gewicht, Konstrukteur: zur Information am Bauteil, nur wenn noch leer
    for (const k of ['oberflaeche', 'waermebehandlung', 'toleranz', 'gewicht', 'konstrukteur']) {
      const w = sicher(felder[k]);
      if (w && !teil.zeichnungsAngaben?.[k]) teil.zeichnungsAngaben = { ...(teil.zeichnungsAngaben ?? {}), [k]: w };
    }
  }
  let datumAusText = () => '';

  async function erkennenFuer(teil, datei) {
    if (gesperrt()) return null;
    erkennungen.value[teil.id] = { stand: 'laeuft', datei: datei.url };
    try {
      const [{ seiteLaden, regelsaetze }, { felderErkennen }, { kundeFinden }, { datumAus }] = await Promise.all([
        import('../lib/feldregeln/laden'), import('../lib/feldregeln/erkennen'), import('../lib/erkennung.js'), import('../lib/mailtabelle.js'),
      ]);
      datumAusText = datumAus;
      const seite = markRaw(await seiteLaden(datei.url));
      // Regeln des Kunden gehen vor. Ist noch kein Kunde gewählt, zählt der Kunde aus dem Schriftfeld.
      let kundeId = kopf.value.kundeId;
      let saetze = await regelsaetze(kundeId);
      let r = felderErkennen(seite, saetze, datei.name);
      if (!kundeId && r.felder.kunde) {
        const k = kundeFinden(r.felder.kunde.wert, await repo.kunden.liste());
        if (k) {
          const eigene = await regelsaetze(k.id);
          if (eigene[0].regeln.length) { kundeId = k.id; saetze = eigene; r = felderErkennen(seite, saetze, datei.name); }
        }
      }
      const anzahl = saetze[0].regeln.length;
      const kunden = anzahl ? await repo.kunden.liste() : [];
      const vorlageInfo = anzahl ? { kundeId, kundeName: kunden.find((k) => k.id === kundeId)?.name ?? kundeId, anzahl } : null;
      ausZeichnung(teil, r.felder);
      let passende = [];
      if (teil.teilenummer || r.felder.teilenummer || r.felder.zeichnungsnr) {
        try {
          passende = await call('cnc_one.api.bauteil.passende', { teilenummer: teil.teilenummer || r.felder.teilenummer?.wert || '', zeichnungsnr: r.felder.zeichnungsnr?.wert ?? '', kunde: kopf.value.kundeId });
        } catch { /* ohne Vorschläge weiter */ }
      }
      const automatisch = await bestandAutomatisch(teil, passende);
      erkennungen.value[teil.id] = { stand: 'fertig', datei: datei.url, dateiName: datei.name, seite, ...r, passende, vorlage: vorlageInfo, automatisch };
    } catch (e) {
      erkennungen.value[teil.id] = { stand: 'fehler', datei: datei.url, fehler: e.message };
    }
  }

  // Erkennungs-Dialog (ansehen, anlernen, Regeln bearbeiten) für die Zeichnung eines Bauteils: { teilId, url, name, feld }
  const erkennungDialog = ref(null);
  function erkennungOeffnen(teil, feld = '', datei = null) {
    const z = datei ?? teil.dateien.find((d) => d.url === erkennungen.value[teil.id]?.datei) ?? hauptZeichnung(teil.dateien);
    if (!z) { ui.toast('Das Bauteil hat keine Zeichnung.', 'warn'); return; }
    erkennungDialog.value = { teilId: teil.id, url: z.url, name: z.name, feld };
  }
  // Nach geänderten Regeln: die Zeichnung neu erkennen
  function erkennungNeu(teilId) {
    const teil = teile.value.find((t) => t.id === teilId);
    const url = erkennungDialog.value?.url;
    const z = teil?.dateien.find((d) => d.url === url) ?? (teil ? hauptZeichnung(teil.dateien) : null);
    if (teil && z) erkennenFuer(teil, z);
  }

  // Konstrukteur von der Zeichnung als Ansprechpartner „Konstruktion“ beim Kunden (vorhandene Person: nur ergänzen)
  async function konstrukteurEintragen(name, telefon = '', abteilung = '') {
    const kunde = kopf.value.kundeId;
    if (!kunde || !name) return;
    try {
      const r = await call('cnc_one.api.stammdaten.kontakt_aus_zeichnung', { kunde, name, telefon, abteilung });
      if (r.neu) ui.toast(`${r.name} als Ansprechpartner Konstruktion beim Kunden eingetragen`, 'ok');
      else if (r.ergaenzt.length) ui.toast(`${r.name}: ${r.ergaenzt.join(', ')} beim Kunden ergänzt`, 'ok');
    } catch (e) { ui.toast(`Konstrukteur nicht eingetragen: ${e.message}`, 'warn'); }
  }

  // Werkstoffspezifikation (Norm des Kunden) ans Rohteil: steht bei den Anforderungen, ihre Vorgaben (Zeugnis, Prüfungen,
  // Zustand, Ausführung) gelten mindestens. `spez` als Eintrag oder Name; leer nimmt sie heraus.
  function spezifikationSetzen(teil, spez) {
    const s = typeof spez === 'string' ? (stammdatenSpez().find((x) => x.name === spez) ?? null) : spez;
    if (!s && !teil.roh?.anforderungen?.spezifikation) return;
    teil.roh ??= leeresRoh();
    const anf = mitSpezifikation(anforderungenVon(teil.roh), s);
    teil.roh.anforderungen = anf;
    teil.roh.zeugnis = anf.zeugnis;
    if (s?.zustand && !teil.roh.zustand) teil.roh.zustand = s.zustand;
    if (s?.ausfuehrung && !teil.roh.ausfuehrung) teil.roh.ausfuehrung = s.ausfuehrung;
  }
  const stammdatenSpez = () => stammdatenRoh().spezifikationen ?? [];
  const spezifikationenLaden = () => repo.spezifikationen.liste();

  // Spezifikation aus der Erkennung anlegen (Schreibweise von der Zeichnung wandert vom Werkstoff zur Spezifikation)
  async function spezifikationAnlegen({ kennung, material, schreibweise, kunde = '', zustand = '' }) {
    try {
      const s = await call('cnc_one.api.zeichnung.spezifikation_anlegen', { kennung, material, schreibweise, kunde, zustand });
      repo.spezifikationen.merken(s);
      const m = (await repo.materialien.liste()).find((x) => x.name === material);
      if (m) repo.materialien.merken({ ...m, schreibweisen: (m.schreibweisen ?? []).filter((x) => x.toLowerCase() !== String(schreibweise ?? '').trim().toLowerCase()) });
      await spezifikationenLaden();
      ui.toast(`Spezifikation „${s.name}“ zu ${s.material} angelegt`, 'ok');
      return s;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    }
  }

  async function spezifikationSchreibweiseMerken(spezifikation, text) {
    try {
      repo.spezifikationen.merken(await call('cnc_one.api.zeichnung.spezifikation_schreibweise_merken', { spezifikation, text }));
      await spezifikationenLaden();
    } catch (e) {
      ui.toast(`Schreibweise nicht gemerkt: ${e.message}`, 'warn');
    }
  }

  async function erkennungUebernehmen(teil, werte) {
    for (const k of ['name', 'teilenummer', 'zeichnungsnr', 'revision', 'zeichnungsdatum']) if (werte[k] !== undefined) teil[k] = werte[k];
    if (werte.teilenummer) teil.nummerQuelle = 'Zeichnung';
    if (werte.angaben) teil.zeichnungsAngaben = { ...(teil.zeichnungsAngaben ?? {}), ...werte.angaben };
    if (werte.material) { teil.material = werte.material.name; teil.materialPreisKg = werte.material.preisKg ?? teil.materialPreisKg; }
    if (werte.material) spezifikationSetzen(teil, werte.spezifikation ?? null);
    if (werte.kundeId && !kopf.value.kundeId) kopf.value.kundeId = werte.kundeId;
    // Behandlungen von der Zeichnung (Eloxieren, Härten …) als Fremdvergabe-Arbeitsgang einplanen: einen vorhandenen
    // Arbeitsgang dieser Behandlung um die Eigenschaften ergänzen, sonst einen neuen anhängen. Schon gewählte Werte bleiben.
    for (const b of werte.behandlungen ?? []) {
      teil.arbeitsgaenge ??= [];
      const ag = teil.arbeitsgaenge.find((a) => a.name === b.art);
      if (ag) ag.eigenschaften = { ...b.werte, ...(ag.eigenschaften ?? {}) };
      else teil.arbeitsgaenge.push({ ...leererArbeitsgang('fremd', uid, b.art), eigenschaften: { ...b.werte } });
    }
    delete erkennungen.value[teil.id];
    markierung.value = null;
    ui.toast('Angaben aus der Zeichnung übernommen', 'ok');
  }

  // Ein vorgeschlagenes Bestandsbauteil verwenden: Angaben und Arbeitsplan aus den Stammdaten, Kunde falls noch keiner gewählt
  // Gibt es das Bauteil beim gewählten Kunden schon (gleiche Teilenummer, sonst gleiche Zeichnungsnummer), wird es auf jeden
  // Fall verwendet. Liefert die Bauteil-Nummer oder ''. Die Maske bleibt offen, z. B. für einen Hinweis auf eine neue Revision.
  async function bestandAutomatisch(teil, passende) {
    const kunde = kopf.value.kundeId;
    const eigene = (passende ?? []).filter((x) => x.kundeId === kunde && x.status !== 'Gesperrt');
    const b = eigene.find((x) => x.grund === 'teilenummer') ?? eigene[0];
    if (!kunde || !b) return '';
    if (zuordnung.value[teil.id]?.bauteilId !== b.id) bestandUebernehmen(teil, b, await repo.materialien.liste(), { automatisch: true });
    return b.id;
  }

  function bestandUebernehmen(teil, b, materialien = [], { automatisch = false } = {}) {
    if (kopf.value.kundeId && kopf.value.kundeId !== b.kundeId) { ui.toast('Das Bauteil gehört zu einem anderen Kunden.', 'warn'); return; }
    if (!kopf.value.kundeId) kopf.value.kundeId = b.kundeId;
    const m = materialien.find((x) => x.name === b.material);
    Object.assign(teil, {
      teilenummer: b.teilenummer, name: b.name || teil.name, zeichnungsnr: b.zeichnungsnr, revision: b.revision ?? '',
      seriennummern: !!b.seriennummern, nummerQuelle: 'Bestand',
    });
    if (b.material) { teil.material = b.material; teil.materialPreisKg = m?.preisKg ?? teil.materialPreisKg; }
    if (b.spezifikation && !teil.roh?.anforderungen?.spezifikation) spezifikationSetzen(teil, b.spezifikation);
    if (!teil.arbeitsgaenge?.length && b.arbeitsgaenge?.length) teil.arbeitsgaenge = b.arbeitsgaenge.map((ag) => ({ ...JSON.parse(JSON.stringify(ag)), id: uid(), anfrageId: '' }));
    if (!teil.vorschaubild && b.vorschaubild) teil.vorschaubild = b.vorschaubild;
    zuordnung.value = { ...zuordnung.value, [teil.id]: { bauteilId: b.id, herkunft: 'bestand', seriennummern: !!b.seriennummern, ...revisionenVon(b) } };
    if (automatisch) {
      ui.toast(`${b.teilenummer} gibt es bei diesem Kunden schon (${b.id}), das Bauteil wird verwendet`, 'ok');
      return;
    }
    delete erkennungen.value[teil.id];
    ui.toast(`Bestandsbauteil ${b.teilenummer} verwendet`, 'ok');
  }

  // Rohmaterial zu einem Werkstoff von der Zeichnung anlegen (Preis je kg später in den Stammdaten)
  async function rohmaterialAnlegen(name, schreibweise) {
    try {
      const m = await call('cnc_one.api.zeichnung.rohmaterial_anlegen', { name, schreibweise });
      repo.materialien.merken(m);
      ui.toast(`Rohmaterial „${m.name}“ angelegt. Den Preis je kg bitte in den Stammdaten nachtragen.`, 'ok');
      return m;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    }
  }

  // Merkt sich am Rohmaterial, wie es auf Zeichnungen geschrieben wird; danach passt die Zuordnung bei allen Kunden von selbst
  async function schreibweiseMerken(material, text) {
    try {
      repo.materialien.merken(await call('cnc_one.api.zeichnung.schreibweise_merken', { material, text }));
    } catch (e) {
      ui.toast(`Schreibweise nicht gemerkt: ${e.message}`, 'warn');
    }
  }

  function erkennungVerwerfen(teil) {
    delete erkennungen.value[teil.id];
    if (anlernen.value?.teilId === teil.id) anlernen.value = null;
    if (markierung.value?.teilId === teil.id) markierung.value = null;
  }

  function dateiEntfernen(teil, datei) {
    if (gesperrt()) return null;
    const i = teil.dateien.indexOf(datei);
    if (i >= 0) teil.dateien.splice(i, 1);
  }

  // Vorschaubild des Bauteils aus dem 3D-Modell (PNG) hochladen und setzen
  async function vorschaubildSetzen(teil, blob, melden = false) {
    if (gesperrt()) return null;
    if (!blob) return;
    if (!angebotId.value) await speichern();
    if (!angebotId.value) return;
    try {
      const name = `vorschau-${(teil.teilenummer || teil.id).replace(/[^\w.-]+/g, '_')}.png`;
      const f = await hochladenNacheinander(blob, { doctype: 'Angebot', docname: angebotId.value, name });
      teil.vorschaubild = f.file_url;
      if (melden) ui.toast('Vorschaubild übernommen', 'ok');
    } catch (e) {
      ui.toast(`Vorschaubild: ${e.message}`, 'warn');
    }
  }

  // ---- Vorschaubilder im Hintergrund: alle STEP-Modelle der Workbench werden vorgeladen (mehrere gleichzeitig, das
  // gewählte Bauteil zuerst), fehlende Vorschaubilder entstehen daraus ohne Anklicken. Die Bilder werden nacheinander
  // gerendert (jedes braucht kurz einen eigenen WebGL-Kontext).
  const vorschauInArbeit = new Set();
  let bildKette = Promise.resolve();
  const modellUrl = (t) => t.dateien.find((d) => d.art === 'STEP' && d.url)?.url ?? '';
  function vorschauAutomatisch(teil, netze) {
    if (teil.vorschaubild || nurAnsicht.value || vorschauInArbeit.has(teil.id)) return Promise.resolve();
    vorschauInArbeit.add(teil.id);
    const url = modellUrl(teil);
    const p = bildKette.then(async () => {
      if (teil.vorschaubild || modellUrl(teil) !== url || !teile.value.includes(teil)) return;
      const { vorschauPng } = await import('../lib/modell3d.js');
      const blob = await vorschauPng(netze);
      if (!teil.vorschaubild && modellUrl(teil) === url) await vorschaubildSetzen(teil, blob);
    }).finally(() => vorschauInArbeit.delete(teil.id));
    bildKette = p.catch(() => {});
    return p;
  }
  // Geometrie-Fingerabdruck je Modell (für „ähnliche Bauteile“); wird mit dem Angebot gespeichert und kommt ans Bauteil
  async function geoSetzen(teil, url, netze) {
    if (nurAnsicht.value || teil.geo?.url === url) return;
    const { fingerabdruck } = await import('../lib/geometrie.js');
    const f = fingerabdruck(netze);
    if (f && modellUrl(teil) === url) teil.geo = { url, ...f };
  }
  async function modelleVorladen() {
    const liste = teile.value.map((t) => [t, modellUrl(t)]).filter(([, url]) => url);
    if (!liste.length) return;
    const { stepNetze, stepVorladen } = await import('../lib/step.js');
    // das gewählte Bauteil zuerst, dann die ohne Vorschaubild, dann der Rest
    const rang = (t) => (t.id === auswahlId.value ? 0 : t.vorschaubild ? 2 : 1);
    liste.sort((a, b) => rang(a[0]) - rang(b[0]));
    for (const [t, url] of liste) {
      (rang(t) === 0 ? stepNetze(url) : stepVorladen(url))
        .then((netze) => { geoSetzen(t, url, netze).catch(() => {}); return t.vorschaubild ? null : vorschauAutomatisch(t, netze); })
        .catch(() => {}); // Fehler zeigt die 3D-Ansicht beim Anklicken
    }
  }
  watch(() => teile.value.map((t) => `${t.id}|${modellUrl(t)}|${t.vorschaubild ? 1 : 0}`).join(';'), () => { modelleVorladen(); });

  // ---- Zeichnungen im Hintergrund schwärzen, sobald sie zu einem gespeicherten Bauteil gehören (für Anfragen an
  // Partner und die Fertigung). Freigegeben wird erst nach der Gegenprüfung durch einen Menschen.
  const zeichnungUrl = (t) => hauptZeichnung(t.dateien.filter((d) => /\.pdf$/i.test(d.url ?? '')))?.url ?? '';
  watch(() => [nurAnsicht.value, kopf.value.kundeId, teile.value.map((t) => `${zeichnungUrl(t)}|${zuordnung.value[t.id]?.bauteilId ?? ''}`).join(';')], () => {
    if (nurAnsicht.value) return;
    const liste = teile.value
      .map((t) => ({ url: zeichnungUrl(t), bauteil: zuordnung.value[t.id]?.bauteilId ?? '', kunde: kopf.value.kundeId, revision: t.revision ?? '', teilenummer: t.teilenummer, name: t.name }))
      .filter((e) => e.url && e.bauteil);
    if (liste.length) useSchwaerzen().automatisch(liste).catch(() => {});
  });

  function beispieleEinfuegen() {
    if (gesperrt()) return null;
    const neue = demoTeile();
    teile.value.push(...neue);
    auswahlId.value = neue[0].id;
    ui.toast('Beispiel-Bauteile eingefügt');
  }

  // ---- Revision aus dem Dateinamen nach der angelernten Regel des Kunden (lib/revision.js). Bei anderen Kunden wird ein
  // „_B“ am Ende nie als Revision gelesen. Was aus dem Dateinamen kommt, bleibt markiert, bis das Schriftfeld es bestätigt.
  const revisionRegel = ref(null);
  watch(() => kopf.value.kundeId, async (k) => {
    try { revisionRegel.value = k ? ((await repo.kunden.liste()).find((x) => x.id === k)?.revisionRegel ?? null) : null; } catch { revisionRegel.value = null; }
  }, { immediate: true });
  const setzen = (t, k, v) => { if ((t[k] ?? '') !== v) t[k] = v; };
  function revisionAusDateiname(t) {
    const regel = revisionRegel.value;
    if (!regel || nurAnsicht.value) return;
    const z = hauptZeichnung(t.dateien.filter((d) => d.art === 'Zeichnung' && d.url));
    const m = t.dateien.find((d) => d.art === 'STEP');
    const ausZ = z ? revisionAusName(z.name, regel) : '';
    const ausM = m ? revisionAusName(m.name, regel) : '';
    const r = ausZ || ausM;
    if (!r) return;
    setzen(t, 'revisionDatei', ausZ && ausM && revisionVergleichen(ausZ, ausM) !== 0 ? `Zeichnung ${ausZ}, 3D-Modell ${ausM}` : '');
    if (!t.revision || t.revisionQuelle?.startsWith('Dateiname')) {
      if (revisionVergleichen(t.revision, r) !== 0) { t.revision = r; t.revisionQuelle = 'Dateiname'; t.revisionAbweichung = ''; }
      else setzen(t, 'revisionQuelle', t.revisionQuelle || 'Dateiname');
    } else setzen(t, 'revisionAbweichung', revisionVergleichen(t.revision, r) !== 0 ? `Dateiname: ${r}` : '');
  }
  watch(() => [revisionRegel.value, teile.value.map((t) => t.dateien.map((d) => d.name).join('|')).join('§')], () => teile.value.forEach(revisionAusDateiname));
  // Beim Kunden anlernen: Stück `index` des Dateinamens ist die Revision
  async function revisionRegelLernen(name, index) {
    const regel = regelAnlernen(name, index);
    if (!regel) { ui.toast('Das gewählte Stück sieht nicht wie eine Revision aus (1–2 Buchstaben oder Ziffern).', 'warn'); return false; }
    if (!kopf.value.kundeId) { ui.toast('Bitte zuerst den Kunden wählen.', 'warn'); return false; }
    try {
      const gespeichert = await call('cnc_one.api.revision.regel_speichern', { kunde: kopf.value.kundeId, regel });
      const k = (await repo.kunden.liste()).find((x) => x.id === kopf.value.kundeId);
      if (k) k.revisionRegel = gespeichert;
      revisionRegel.value = gespeichert;
      ui.toast(`Gemerkt: Revision steht bei diesem Kunden an Stelle ${regel.anzahl - regel.vonHinten + 1} von ${regel.anzahl} im Dateinamen`, 'ok');
      return true;
    } catch (e) { ui.toast(e.message, 'warn'); return false; }
  }
  async function revisionRegelLoeschen() {
    try {
      await call('cnc_one.api.revision.regel_speichern', { kunde: kopf.value.kundeId, regel: null });
      const k = (await repo.kunden.liste()).find((x) => x.id === kopf.value.kundeId);
      if (k) k.revisionRegel = null;
      revisionRegel.value = null;
    } catch (e) { ui.toast(e.message, 'warn'); }
  }

  return { alterStandEingetragen, teilenummerNachtragen, revisionRegel, revisionRegelLernen, revisionRegelLoeschen, bestellungen, bestellPdfs, nurAnsicht, kopf, teile, zuordnung, fruehesterTermin, mailAnfrage, nachgereicht, nachgereichtZeigen, nachgereichtLaden, nachgereichtUebernehmen, ausMailAnfrage, ausBestellung, auswahlId, angebotId, speicherStand, uploads, erkennungen, anlernen, markierung, fokus, erkennungDialog, erkennungOeffnen, erkennungNeu, ausBauteilHinzufuegen, auswahl, ergebnisse, netto, neu, ausAngebot, speichern, hinzufuegen, duplizieren, loeschen, zusammenfuehren, verschieben, dateienHinzufuegen, dateiEntfernen, vorschaubildSetzen, vorschauAutomatisch, erkennenFuer, erkennungUebernehmen, konstrukteurEintragen, bestandUebernehmen, erkennungVerwerfen, rohmaterialAnlegen, schreibweiseMerken, spezifikationSetzen, spezifikationAnlegen, spezifikationSchreibweiseMerken, spezifikationenLaden, beispieleEinfuegen };
});
