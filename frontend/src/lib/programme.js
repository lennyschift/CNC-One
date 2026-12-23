// CNC-Programme je Arbeitsgang: reine Funktionen, getestet in programme.test.js. Die Regeln (Versionen, Revisionen,
// Abgleich mit dem Bauteil) rechnet der Server in api/programm.py, hier geht es nur um Prüfung vorab und Texte.

export const endungVon = (name) => (String(name ?? '').includes('.') ? String(name).split('.').pop().toLowerCase() : '');

// Rüstblätter (Bild oder PDF der Aufspannung) hängen wie Programme am Arbeitsgang, Art „Rüstblatt“ (logic/programm.py)
export const RUESTBLATT_ENDUNGEN = ['png', 'jpg', 'jpeg', 'webp', 'pdf'];
export const istRuestblatt = (p) => p?.art === 'Rüstblatt';
export const istPdf = (p) => endungVon(p?.name) === 'pdf';
export const ansehenUrl = (programm) => `/api/method/cnc_one.api.programm.ansehen?id=${encodeURIComponent(programm)}`;

// Name für ein eingefügtes Bildschirmfoto (heißt sonst immer „image.png“ und würde das vorige ersetzen)
export function eingefuegtName(vorhanden, endung = 'png') {
  const da = new Set((vorhanden ?? []).map((n) => n.toLowerCase().replace(/\.[^.]+$/, '')));
  let nr = 1;
  while (da.has(nr === 1 ? 'rüstblatt' : `rüstblatt ${nr}`)) nr++;
  return `Rüstblatt${nr === 1 ? '' : ` ${nr}`}.${endung}`;
}

// Vorab prüfen, damit eine falsche Datei gar nicht erst übertragen wird. Liefert einen Fehlertext oder ''.
export function dateiFehler(datei, { endungen = [], maxMb = 20 } = {}) {
  const e = endungVon(datei.name);
  if (![...endungen, ...RUESTBLATT_ENDUNGEN].includes(e)) return `„${datei.name}“: Endung ${e ? `.${e}` : '(ohne)'} ist nicht erlaubt (erlaubt: ${endungen.map((x) => `.${x}`).join(', ')})`;
  if (!datei.size) return `„${datei.name}“ ist leer`;
  if (datei.size > maxMb * 1024 * 1024) return `„${datei.name}“ ist zu groß (höchstens ${maxMb} MB)`;
  return '';
}

export const endungenFilter = (endungen) => (endungen ?? []).map((e) => `.${e}`).join(',');

export function groesseText(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} Byte`;
  const kb = n / 1024;
  const t = (v) => v.toLocaleString('de-DE', { maximumFractionDigits: v < 10 ? 1 : 0 });
  return kb < 1024 ? `${t(kb)} KB` : `${t(kb / 1024)} MB`;
}

export const revText = (rev) => (rev ? `Rev. ${rev}` : 'einem Stand ohne Revision');

// Wie steht das Programm in der Fertigung zum Bauteil? Liefert { text, warn } oder null (gleich, oder Ansicht am Bauteil).
export function bauteilText(p) {
  if (p.amBauteil === 'fehlt') return { text: 'nicht am Bauteil', warn: false };
  if (p.amBauteil === 'anders') return { text: `am Bauteil: Version ${p.versionAmBauteil}`, warn: true };
  return null;
}

// Was passiert beim Übernehmen ans Bauteil? Für die Rückfrage, wenn dort Programme wegfallen.
export function wegfallText(ag) {
  const l = (ag?.nurAmBauteil ?? []).map((p) => `„${p.name}“`);
  return l.length ? `Am Bauteil ${l.length === 1 ? 'fällt' : 'fallen'} dann ${l.join(', ')} weg (bleibt im Verlauf).` : '';
}

// Anzahl für die Karte der Fertigungsübersicht: { anzahl, pruefen } oder null
export function zahlAus(stand) {
  const alle = [...Object.values(stand?.ags ?? {}).flatMap((a) => a.programme), ...(stand?.ohneArbeitsgang ?? [])].filter((p) => !istRuestblatt(p));
  return alle.length ? { anzahl: alle.length, pruefen: alle.filter((p) => p.pruefen).length } : null;
}

// Meldung nach dem Hochladen mehrerer Dateien: ergebnisse = [{ name, version, ergebnis }]
export function ergebnisText(ergebnisse) {
  if (ergebnisse.length === 1) {
    const [e] = ergebnisse;
    if (e.ergebnis === 'unveraendert') return `„${e.name}“ ist unverändert, Version ${e.version} bleibt`;
    return e.ergebnis === 'version' ? `„${e.name}“ gespeichert als Version ${e.version}` : `„${e.name}“ angehängt`;
  }
  const n = (art) => ergebnisse.filter((e) => e.ergebnis === art).length;
  return [[n('neu'), 'angehängt'], [n('version'), 'als neue Version gespeichert'], [n('unveraendert'), 'unverändert']]
    .filter(([x]) => x).map(([x, t]) => `${x} ${t}`).join(', ');
}

// Verlauf je Programm bündeln (neueste Version zuerst): [{ gruppe, name, versionen }]
export function verlaufGruppen(liste) {
  const m = new Map();
  for (const v of liste ?? []) {
    if (!m.has(v.gruppe)) m.set(v.gruppe, []);
    m.get(v.gruppe).push(v);
  }
  return [...m.entries()].map(([gruppe, versionen]) => {
    versionen.sort((a, b) => b.version - a.version);
    return { gruppe, versionen, name: (versionen.find((v) => v.aktiv) ?? versionen[0]).name, aktiv: versionen.some((v) => v.aktiv) };
  }).sort((a, b) => Number(b.aktiv) - Number(a.aktiv) || a.name.localeCompare(b.name, 'de'));
}

const zeit = (iso) => new Date(iso).toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
export const zeitText = (iso) => (iso ? zeit(iso) : '–');

// Wo galt diese Version? „Bauteil (Rev. B) seit …“ / „FB-… von … bis …“
export function ortText(o) {
  const wo = o.fb || `Bauteil${o.revision ? ` (Rev. ${o.revision})` : ''}`;
  return o.bis ? `${wo}: ${zeit(o.seit)} bis ${zeit(o.bis)}${o.grund ? `, ${o.grund}` : ''}` : `${wo}: seit ${zeit(o.seit)}`;
}

// ---- Werkzeuge aus den Programmen (gelesen in logic/werkzeuge.py)
export const werkzeugTitel = (w) => (w.nr ? `T${w.nr}` : `„${w.name}“`);

// Überschrift: nie „0 Werkzeuge“, wenn die Liste in Wahrheit unbekannt ist
export function werkzeugKopf({ werkzeuge = [], vollstaendig = false } = {}) {
  const n = werkzeuge.length;
  if (!n) return vollstaendig ? 'Keine Werkzeugaufrufe' : 'Werkzeuge unbekannt';
  return `${n} ${n === 1 ? 'Werkzeug' : 'Werkzeuge'}${vollstaendig ? '' : ' (Liste unvollständig oder unsicher)'}`;
}

// Programme, die nicht zur Steuerung der gewählten Maschine passen: [{ datei, text }]. Warnt nur bei klarem Widerspruch.
export function steuerungWarnungen(programme, maschine, maschinen) {
  const steuerung = (maschinen ?? []).find((m) => m.name === maschine)?.steuerung;
  if (!['Heidenhain', 'Fanuc', 'Siemens'].includes(steuerung)) return [];
  const passt = (d) => !d || d.startsWith(steuerung) || (d === 'ISO' && steuerung !== 'Heidenhain');
  return (programme ?? []).filter((p) => !passt(p.dialekt)).map((p) => ({ datei: p.name, text: `Programm für ${p.dialekt}, die Maschine ${maschine} hat aber eine ${steuerung}-Steuerung.` }));
}

export const downloadUrl = (programm) => `/api/method/cnc_one.api.programm.herunterladen?id=${encodeURIComponent(programm)}`;
