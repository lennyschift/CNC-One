import { defineStore } from 'pinia';
import { ref } from 'vue';
import { call } from '../data/api.js';
import { stammdatenAktualisieren } from '../data/repo.js';
import { useUi } from './ui.js';

// Anfragen aus dem gemeinsamen Postfach (nur Mails mit Stichwort im Betreff) und die Zahl der offenen für die Navigation.
export const useMail = defineStore('mail', () => {
  const ui = useUi();
  const liste = ref([]);
  const anzahl = ref(0);
  // Stand der Anfragen: neu (noch kein Angebot), inArbeit (Angebot noch nicht verschickt), andere (sonstige neue Mails)
  const stand = ref({ neu: 0, inArbeit: 0, andere: 0, gesamt: 0, neueste: [] });
  let bekannt = null;
  const geladen = ref(false);
  const ruft = ref(false);
  const details = ref({});

  async function laden() {
    try {
      liste.value = await call('cnc_one.api.mail.liste');
      geladen.value = true;
      zaehlen();
    } catch (e) {
      ui.toast(e.message, 'warn');
    }
  }

  async function zaehlen() {
    try {
      const s = await call('cnc_one.api.mail.stand');
      // neue Anfrage seit dem letzten Blick: deutlich melden (Hinweis + Zahl im Browser-Reiter)
      if (bekannt !== null && s.neu > bekannt) {
        const x = s.neueste.at(-1);
        ui.toast(`Neue Anfrage${x ? `: ${x.kundeName || x.vonName || x.vonEmail} – ${x.betreff}` : ''}`, 'info');
      }
      bekannt = s.neu;
      stand.value = s;
      anzahl.value = s.gesamt;
      reiterTitel();
    } catch { /* Abzeichen ist nicht wichtig */ }
  }

  function reiterTitel() {
    const ohne = document.title.replace(/^\(\d+\+?\)\s*/, '');
    document.title = stand.value.neu ? `(${stand.value.neu}) ${ohne}` : ohne;
  }

  async function abrufen() {
    ruft.value = true;
    try {
      const r = await call('cnc_one.api.mail.abrufen');
      liste.value = r.liste;
      zaehlen();
      ui.toast(r.neu ? `${r.neu} neue Mail${r.neu === 1 ? '' : 's'} abgeholt` : 'Keine neuen Mails', r.neu ? 'ok' : 'info');
    } catch (e) {
      ui.toast(`Abrufen fehlgeschlagen: ${e.message}`, 'warn');
    } finally {
      ruft.value = false;
    }
  }

  function eintragen(d) {
    details.value = { ...details.value, [d.id]: d };
    const i = liste.value.findIndex((x) => x.id === d.id);
    const { kundeVorschlag, kontaktVorschlag, tabellen, tabellenVorlage, nachrichten, ...kurz0 } = d;
    const kurz = { ...liste.value[i], ...kurz0 };
    if (i >= 0) liste.value.splice(i, 1, kurz);
    zaehlen();
    return d;
  }

  async function detail(id) {
    try {
      let d = await call('cnc_one.api.mail.detail', { id });
      if (d.neueAntwort) d = await call('cnc_one.api.mail.gelesen', { id });
      return eintragen(d);
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    }
  }

  // Kunde wählen oder neu anlegen; die Absenderadresse wird dort als Kontakt angelegt, falls sie fehlt
  async function kundeZuordnen(id, { kunde = '', neuerKunde = '', kontakt = {} }) {
    try {
      const d = eintragen(await call('cnc_one.api.mail.kunde_zuordnen', { id, kunde, neuer_kunde: neuerKunde, kontakt }));
      await stammdatenAktualisieren();
      ui.toast(`Zugeordnet: ${d.kundeName}`, 'ok');
      return d;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    }
  }

  async function keineAnfrage(id, sperren = false) {
    try {
      await call('cnc_one.api.mail.keine_anfrage', { id, sperren: sperren ? 1 : 0 });
      liste.value = liste.value.filter((x) => x.id !== id);
      zaehlen();
      ui.toast(sperren ? 'Entfernt; Mails dieses Absenders werden nicht mehr geholt' : 'Aus CNC One entfernt, im Postfach bleibt die Mail', 'ok');
      return true;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return false;
    }
  }

  // Angebotsentwurf aus der Anfrage (oder das vorhandene Angebot); die Bauteile bildet danach die Workbench
  async function angebotAnlegen(id) {
    try {
      const r = await call('cnc_one.api.mail.angebot_anlegen', { id });
      detail(id);
      return r;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    }
  }

  // Spalten der Anfrage-Tabelle für Kontakt und Kunde merken
  async function tabellenvorlageLernen(id, spalten) {
    try { await call('cnc_one.api.mail.tabellenvorlage_lernen', { id, spalten }); } catch (e) { ui.toast(`Spalten nicht gemerkt: ${e.message}`, 'warn'); }
  }

  // Was der Dateiname der Zeichnungen beim Kunden ist ("teilenummer" oder "zeichnungsnr")
  async function dateinameSetzen(id, wert) {
    try { await call('cnc_one.api.mail.dateiname_setzen', { id, wert }); } catch (e) { ui.toast(`Nicht gemerkt: ${e.message}`, 'warn'); }
  }

  // Nachgeschickte Dateien bewusst nicht übernehmen
  async function nachgereichtIgnorieren(id, urls) {
    try {
      await call('cnc_one.api.mail.nachgereicht_ignorieren', { id, urls });
      ui.toast('Hinweis entfernt, die Dateien bleiben an der Mail', 'ok');
      return true;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return false;
    }
  }

  // Umsortieren (Anfrage, Bestellung, Rechnung, Lieferant, Sonstiges), erledigt, Lieferant zuordnen
  async function aktion(methode, args, meldung) {
    try {
      const d = eintragen(await call(`cnc_one.api.mail.${methode}`, args));
      if (meldung) ui.toast(typeof meldung === 'function' ? meldung(d) : meldung, 'ok');
      return d;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    }
  }
  const wichtigSetzen = (id, wert) => aktion('wichtig_setzen', { id, wichtig: wert ? 1 : 0 }, wert ? 'Als wichtig gekennzeichnet' : '');
  const kategorieSetzen = (id, kategorie) => aktion('kategorie_setzen', { id, kategorie }, `Verschoben nach „${kategorie}“`);
  const erledigt = (id, wert = 1, auftrag = '') => aktion('erledigt', { id, erledigt: wert ? 1 : 0, auftrag }, wert ? 'Als erledigt markiert' : 'Wieder offen');
  const lieferantZuordnen = (id, lieferant) => aktion('lieferant_zuordnen', { id, lieferant }, (d) => `Lieferant ${d.lieferantId} zugeordnet; seine Mails kommen künftig von selbst`);

  // Eingangsrechnung aus einem Anhang (E-Rechnung wird gelesen, PDF zum Ausfüllen)
  async function eingangsrechnung(id, url) {
    try {
      const r = await call('cnc_one.api.eingangsrechnung.aus_datei', { file_url: url, mail: id });
      await detail(id);
      ui.toast(`Eingangsrechnung ${r.rechnung.id} angelegt`, 'ok');
      return r.rechnung;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    }
  }

  return { stand, liste, anzahl, geladen, ruft, details, laden, zaehlen, abrufen, detail, kundeZuordnen, keineAnfrage, angebotAnlegen, tabellenvorlageLernen, dateinameSetzen, nachgereichtIgnorieren, kategorieSetzen, erledigt, lieferantZuordnen, eingangsrechnung, wichtigSetzen, eintragen };
});
