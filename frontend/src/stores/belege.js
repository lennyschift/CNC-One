import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import { angebotStatus } from '../lib/beleg.js';
import { call } from '../data/api.js';
import { stammdatenRoh } from '../data/repo.js';
import { useUi } from './ui.js';

const kopie = (o) => JSON.parse(JSON.stringify(o));

// Angebote und Aufträge liegen in Frappe; der Speicher hier ist nur der Zwischenspeicher der Oberfläche.
export const useBelege = defineStore('belege', () => {
  const ui = useUi();
  const angebote = ref(kopie(stammdatenRoh().angebote ?? []));
  const auftraege = ref(kopie(stammdatenRoh().auftraege ?? []));

  // bestellte Menge je Angebotsposition, aus den Aufträgen berechnet
  const bestellt = computed(() => {
    const m = {};
    for (const a of auftraege.value) {
      if (a.status === 'Storniert') continue;
      for (const p of a.positionen) {
        // Aufträge aus einer Bestellung können Positionen aus mehreren (auch früheren) Angeboten haben
        const ang = p.angebotId || a.angebotId;
        if (!ang || !p.angebotKey) continue;
        m[ang] ??= {};
        m[ang][p.angebotKey] = (m[ang][p.angebotKey] ?? 0) + p.menge;
      }
    }
    return m;
  });

  const bestelltFuer = (angebotId) => bestellt.value[angebotId] ?? {};
  const statusVon = (a) => angebotStatus(a, bestelltFuer(a.id));
  const angebot = (id) => angebote.value.find((a) => a.id === id) ?? null;
  const auftrag = (id) => auftraege.value.find((a) => a.id === id) ?? null;

  // Antwort des Servers in die Liste übernehmen
  function einsetzen(rec) {
    const i = angebote.value.findIndex((a) => a.id === rec.id);
    if (i >= 0) angebote.value[i] = rec;
    else angebote.value.unshift(rec);
    // eine gesendete Überarbeitung ersetzt die vorige Fassung (der Server hat sie schon umgestellt)
    const vorher = rec.status === 'Gesendet' && rec.vorgaenger ? angebote.value.find((a) => a.id === rec.vorgaenger) : null;
    if (vorher && vorher.status !== 'Ersetzt') Object.assign(vorher, { status: 'Ersetzt', ersetztDurch: rec.id });
    return rec;
  }

  // Lieferstand und Fertigung ändern Aufträge, deshalb nach Lieferscheinen neu holen
  async function auftraegeNeuLaden() {
    try { auftraege.value = await call('cnc_one.api.auftrag.liste'); } catch { /* der alte Stand bleibt sichtbar */ }
  }

  async function sicher(fn) {
    try { return await fn(); } catch (e) { ui.toast(e.message, 'warn'); return null; }
  }

  // Fehler gehen an den Aufrufer (die Workbench zeigt sie beim Speichern an)
  async function angebotSpeichern({ angebotId, kopf, teile }) {
    const rec = await call('cnc_one.api.angebot.entwurf_speichern', { angebot: { id: angebotId, kopf, teile } });
    return einsetzen(rec);
  }

  async function angebotSenden(id) {
    const rec = await sicher(() => call('cnc_one.api.angebot.senden', { id }));
    if (rec) { einsetzen(rec); ui.toast(`${rec.id} als gesendet markiert`, 'ok'); }
    return rec;
  }

  // Kein Auftrag: Grund aus der Liste (Stammdaten), Notiz, je Position abweichender Grund { key: grundId }
  async function angebotAblehnen(id, { grund, notiz = '', positionen = {} } = {}) {
    const rec = await sicher(() => call('cnc_one.api.angebot.ablehnen', { id, grund, notiz, positionen }));
    if (rec) { einsetzen(rec); ui.toast(`${rec.id}: kein Auftrag (${rec.absage?.text ?? ''})`); }
    return rec;
  }

  async function absageAufheben(id) {
    const rec = await sicher(() => call('cnc_one.api.angebot.absage_aufheben', { id }));
    if (rec) { einsetzen(rec); ui.toast(`${rec.id} ist wieder offen`, 'ok'); }
    return rec;
  }

  // Gründe für „Kein Auftrag“ (Stammdaten › Absagegründe); einmal geladen, nach dem Speichern neu
  const absagegruende = ref([]);
  async function absagegruendeLaden(neu = false) {
    if (absagegruende.value.length && !neu) return absagegruende.value;
    const r = await sicher(() => call('cnc_one.api.angebot.absagegruende_liste'));
    if (r) absagegruende.value = r.gruende;
    return absagegruende.value;
  }

  // Neue Fassung eines gesendeten Angebots (gleiche Nummer mit -1, -2 …); das Original bleibt unverändert
  async function angebotUeberarbeiten(id, grund = '') {
    const rec = await sicher(() => call('cnc_one.api.angebot.ueberarbeiten', { id, grund }));
    if (rec) { einsetzen(rec); ui.toast(`Neue Fassung ${rec.id} angelegt`, 'ok'); }
    return rec;
  }

  async function angebotLoeschen(id) {
    if (await sicher(() => call('cnc_one.api.angebot.loeschen', { id }))) {
      angebote.value = angebote.value.filter((x) => x.id !== id);
      ui.toast(`Entwurf ${id} gelöscht`);
      return true;
    }
    return false;
  }

  // Auftrag aus einem gesendeten Angebot. Der Server rechnet Preise und Summen selbst und liefert den Auftrag zurück.
  async function auftragAnlegen({ angebotId, kundenbestellnr, positionen }) {
    const rec = await sicher(() => call('cnc_one.api.auftrag.aus_angebot', { angebot: angebotId, kundenbestellnr, positionen }));
    if (!rec) return null;
    auftraege.value.unshift(rec);
    // der Server hebt eine Absage am Angebot auf, sobald doch ein Auftrag kommt
    const ang = angebot(angebotId);
    if (ang?.status === 'Abgelehnt') Object.assign(ang, { status: 'Gesendet', absage: null });
    ui.toast(`${rec.id} angelegt`, 'ok');
    for (const h of rec.hinweise ?? []) ui.toast(h, 'warn');
    return rec;
  }

  // Antworten der Fertigung ändern Status oder Inhalt eines Auftrags
  function auftragEinsetzen(rec) {
    const i = auftraege.value.findIndex((a) => a.id === rec.id);
    if (i >= 0) auftraege.value[i] = rec;
    else auftraege.value.unshift(rec);
  }
  // Projektname (intern) von Angebot oder Auftrag ändern, auch nach dem Senden
  async function projektSetzen(art, id, projekt) {
    try {
      const rec = await call(`cnc_one.api.${art === 'Auftrag' ? 'auftrag' : 'angebot'}.projekt_setzen`, { id, projekt });
      if (art === 'Auftrag') auftragEinsetzen(rec);
      else einsetzen(rec);
      ui.toast(projekt ? `Projekt „${projekt}“ gespeichert` : 'Projekt entfernt', 'ok');
    } catch (e) {
      ui.toast(e.message, 'warn');
    }
  }
  async function bestellnrSetzen(id, nr) {
    try {
      auftragEinsetzen(await call('cnc_one.api.auftrag.bestellnr_setzen', { id, kundenbestellnr: nr }));
      ui.toast(nr ? `Bestellnummer „${nr}“ gespeichert` : 'Bestellnummer entfernt', 'ok');
    } catch (e) {
      ui.toast(e.message, 'warn');
    }
  }
  async function kundenSerialnrSetzen(id, positionKey, wert) {
    try {
      auftragEinsetzen(await call('cnc_one.api.auftrag.kunden_serialnr_setzen', { id, position_key: positionKey, wert }));
      ui.toast(wert ? `Kunden-Serialnr. „${wert}“ gespeichert` : 'Kunden-Serialnr. entfernt', 'ok');
      return true;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return false;
    }
  }
  function auftragStatusSetzen(id, status) {
    const a = auftrag(id);
    if (a && status) a.status = status;
  }

  return { angebote, auftraege, bestelltFuer, statusVon, angebot, auftrag, einsetzen, angebotSpeichern, angebotSenden, angebotAblehnen, absageAufheben, absagegruende, absagegruendeLaden, angebotUeberarbeiten, angebotLoeschen, auftragAnlegen, auftragEinsetzen, auftragStatusSetzen, projektSetzen, bestellnrSetzen, kundenSerialnrSetzen, auftraegeNeuLaden };
});
