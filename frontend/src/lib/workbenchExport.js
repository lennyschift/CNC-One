// Workbench als Excel-Tabelle, aufgebaut wie die Kalkulation in der Workbench: je Bauteil ein Block mit den
// Kostenarten untereinander (Material, Arbeitsgänge, Fremdvergabe, einmalige Kosten), darunter Selbstkosten, Stückpreis
// und Gesamt, dann die Laufzeit (und auf Wunsch der Zielpreis). Rechts je Staffel eine Spalte mit dem Anteil am
// Stückpreis, wie in der Workbench. Gerechnet wird mit calc.js, der Server schreibt nur die Datei (api/export.py).
// Zeilen: { stil: titel|kopf|abschnitt|normal|leise|summe|preis|leer, werte: [...], arten?: [...] } – arten je Zelle
// (text, eur, eurh, min, h, kg, prozent, zahl), sonst gilt die Art der Spalte.
import { kostenTabelle, berechne, zielpreisVon, zielSatzVon, zielMinVon, rueckwaerts, agRuest, agStueck, einfachRuest, einfachStueck, materialProStueck, num, r2 } from './calc.js';
import { rohText } from './rohmaterial.js';
import { zahl } from './format.js';

// Was sich auswählen lässt (Dialog „Exportieren“). `an`: Vorgabe beim ersten Mal.
export const AUSWAHL = [
  { id: 'staffeln', label: 'Alle Staffeln', text: 'je Staffel eine Spalte (sonst nur die Menge, die für die Summe zählt)', an: true },
  { id: 'intern', label: 'Stundensätze und Zeiten', text: 'Maschinensätze und Minuten in den Details (aus = Datei ohne unsere Sätze und Zeiten, z. B. zum Weitergeben)', an: true },
  { id: 'laufzeit', label: 'Laufzeit', braucht: 'intern', text: 'Rüst- und Stückzeit je Arbeitsgang, Laufzeit gesamt je Menge', an: true },
  { id: 'angaben', label: 'Angaben zum Bauteil', text: 'Teilenummer, Zeichnung, Werkstoff, Rohteil, Liefertermin im Kopf jedes Bauteils', an: true },
  { id: 'ziel', label: 'Zielpreis', text: 'was nach Material und Fremdvergabe für die Fertigung bleibt, Ergebnis', an: false },
  { id: 'uebersicht', label: 'Blatt „Übersicht“', text: 'alle Bauteile in einer Tabelle: je Bauteil eine Zeile mit Kostenarten, Preis und Laufzeit', an: true },
];
export const auswahlVorgabe = () => Object.fromEntries(AUSWAHL.map((a) => [a.id, a.an]));

const alle = (t) => (Array.isArray(t.arbeitsgaenge) ? t.arbeitsgaenge : []);
const intern = (t) => alle(t).filter((a) => a.typ === 'intern');
const textDatum = (d) => (/^\d{4}-\d{2}-\d{2}/.test(d ?? '') ? `${d.slice(8, 10)}.${d.slice(5, 7)}.${d.slice(0, 4)}` : d ?? '');
const eurText = (v) => `${zahl(v, 2)} €`;
const leer = (v) => (Math.abs(num(v)) < 0.005 ? null : r2(v));

// Minuten eines Arbeitsgangs: eingegebene Zeit, bei direktem Betrag aus Betrag und Satz zurückgerechnet (sonst leer)
function minuten(a, art) {
  const direkt = art === 'ruest' ? a.ruestDirekt : a.stueckDirekt;
  if (!direkt) return num(art === 'ruest' ? a.ruestMin : a.stueckMin);
  const euro = num(art === 'ruest' ? a.ruestEuro : a.stueckEuro);
  return num(a.satz) > 0 ? Math.round((euro / num(a.satz)) * 60 * 100) / 100 : null;
}

// Zeiten eines Bauteils in Minuten: je interner Arbeitsgang (sonst die einfachen Felder) und Summe
export function zeitenVon(t) {
  const ag = intern(t);
  const liste = ag.length
    ? ag.map((a) => ({ name: a.name || 'Arbeitsgang', maschine: a.maschine ?? '', ruest: minuten(a, 'ruest'), stueck: minuten(a, 'stueck') }))
    : (num(t.ruestMin) || num(t.stueckMin) ? [{ name: 'Fertigung', maschine: t.maschine ?? '', ruest: num(t.ruestMin), stueck: num(t.stueckMin) }] : []);
  const summe = (k) => (liste.some((x) => x[k] != null) ? r2(liste.reduce((s, x) => s + (x[k] ?? 0), 0)) : null);
  return { liste, ruest: summe('ruest'), stueck: summe('stueck'), maschinen: [...new Set(liste.map((x) => x.maschine).filter(Boolean))].join(', ') };
}
const laufzeitH = (ruest, stueck, menge) => (ruest == null && stueck == null ? null : r2(((ruest ?? 0) + (stueck ?? 0) * menge) / 60));

// Ein Block der Kalkulation für ein Bauteil. Spalten: Kostenart | Details | Rüsten/einmalig | je Stück | je Menge …
function block(t, pos, erg, w, satzVorgabe) {
  const tab = kostenTabelle(t, erg);
  const ks = w.staffeln ? tab.spalten.map((_s, k) => k) : [tab.haupt];
  const fest = t.preisart === 'fest';
  const staffel = !!t.staffel?.aktiv;
  const je = (z) => ks.map((k) => leer(z?.je?.[k] ?? 0));
  const zeile = (stil, a, b, c, d, werte, arten) => ({ stil, werte: [a, b, c, d, ...werte], ...(arten ? { arten } : {}) });
  const rows = [];

  const angaben = w.angaben ? [
    t.teilenummer && `Teilenummer ${t.teilenummer}`,
    t.zeichnungsnr && `Zeichnung ${t.zeichnungsnr}${t.revision ? ` Rev. ${t.revision}` : ''}`,
    t.material, rohText(t.roh),
    t.liefertermin && `Liefertermin ${textDatum(t.liefertermin)}`,
  ].filter(Boolean).join(' · ') : '';
  rows.push(zeile('titel', `${pos}  ${t.name || 'Bauteil'}`, angaben, null, null, ks.map(() => null)));
  rows.push(zeile('kopf', 'Kostenart', 'Details', 'Rüsten / einmalig', 'je Stück', ks.map((k) => `${tab.spalten[k].menge} Stk${staffel && k === tab.haupt && ks.length > 1 ? ' (Summe)' : ''}`)));

  // Material
  rows.push(zeile('abschnitt', 'Material', null, null, null, ks.map(() => null)));
  const matDetails = [t.material, rohText(t.roh), num(t.gewichtKg) ? `${zahl(t.gewichtKg, 3)} kg je Stk` : '',
    t.materialPreisArt === 'stueck' ? 'fester Betrag je Stk' : num(t.materialPreisKg) ? `${eurText(t.materialPreisKg)}/kg` : ''].filter(Boolean).join(' · ');
  rows.push(zeile('normal', 'Material', matDetails, leer(t.pauschalMaterial), leer(materialProStueck(t)), je(tab.zeilen.material)));

  // Arbeitsgänge und Fremdvergaben in der Reihenfolge der Workbench
  const ags = alle(t);
  if (ags.length || tab.zeilen.fertigung) rows.push(zeile('abschnitt', 'Arbeitsgänge und Fremdvergabe', null, null, null, ks.map(() => null)));
  if (tab.zeilen.fertigung && !intern(t).length) {
    rows.push(zeile('normal', 'Fertigung', 'ohne Arbeitsplan (Beträge)', leer(einfachRuest(t)), leer(einfachStueck(t)), je(tab.zeilen.fertigung)));
  }
  for (const a of ags) {
    if (a.typ === 'fremd') {
      const eigen = [Number(a.eigenProzent) ? `+${a.eigenProzent} % eigener Aufschlag` : '', Number(a.eigenEinmal) > 0 ? `+${a.eigenEinmal} € eigene Kosten im Stückpreis` : ''].filter(Boolean);
      rows.push(zeile('normal', a.name || 'Fremdvergabe', ['Fremdvergabe', a.lieferantName || a.lieferant, ...eigen].filter(Boolean).join(' · '), leer(a.fremdEinmal), leer(a.fremdProStk), je(tab.zeilen[`ag-${a.id}`])));
    } else {
      const r = minuten(a, 'ruest');
      const s = minuten(a, 'stueck');
      const details = w.intern
        ? [a.maschine, num(a.satz) ? `${eurText(a.satz)}/h` : '', r ? `Rüsten ${zahl(r, 1)} min` : '', s ? `Stück ${zahl(s, 1)} min` : ''].filter(Boolean).join(' · ')
        : a.maschine || null;
      rows.push(zeile('normal', a.name || 'Arbeitsgang', details, leer(agRuest(a)), leer(agStueck(a)), je(tab.zeilen[`ag-${a.id}`])));
    }
  }

  // Einmalige Kosten
  const einmalig = [['mess', 'messkosten', 'Messkosten'], ['sonder', 'sonderkosten', 'Sonderkosten'], ['express', 'expresskosten', 'Expresskosten']].filter(([, f]) => num(t[f]) > 0);
  if (einmalig.length) {
    rows.push(zeile('abschnitt', 'Einmalige Kosten', null, null, null, ks.map(() => null)));
    for (const [key, feld, label] of einmalig) {
      const imStueck = !fest && !!t.inStueckpreis?.[key];
      rows.push(zeile('normal', label, imStueck ? 'im Stückpreis' : 'eigene Zeile im Angebot', r2(t[feld]), null, je(tab.zeilen[key])));
    }
  }

  // Summen wie in der Workbench
  rows.push(zeile('summe', 'Selbstkosten je Stück', fest ? 'nur zum Vergleich (fester Stückpreis)' : null, null, null, ks.map((k) => tab.selbstkosten[k])));
  if (tab.zeilen.aufschlag) {
    const pz = num(t.aufschlagProzent);
    rows.push(zeile('normal', pz < 0 ? 'Rabatt' : 'Aufschlag', `${zahl(pz, 1)} % auf Material, Fertigung und Fremdvergabe`, leer(r2(tab.zeilen.aufschlag.einzeln)), null, je(tab.zeilen.aufschlag)));
  }
  if (staffel && !fest && ks.some((k) => num(tab.spalten[k].extra))) rows.push(zeile('normal', 'Aufschlag je Stück', null, null, null, ks.map((k) => leer(tab.spalten[k].extra))));
  rows.push(zeile('preis', 'Stückpreis', fest ? 'fester Stückpreis' : null, null, null, ks.map((k) => tab.stueckpreis[k])));
  if (ks.some((k) => tab.einzeln[k] > 0)) rows.push(zeile('leise', 'zzgl. einmalig (eigene Zeilen im Angebot)', null, null, null, ks.map((k) => leer(tab.einzeln[k]))));
  rows.push(zeile('summe', 'Gesamt netto', null, null, null, ks.map((k) => tab.gesamt[k])));

  // Laufzeit: je Arbeitsgang Rüst- und Stückzeit, je Menge die Stunden
  const zeiten = zeitenVon(t);
  if (w.laufzeit && zeiten.liste.length) {
    const arten = ['text', 'text', 'min', 'min', ...ks.map(() => 'h')];
    rows.push(zeile('abschnitt', 'Laufzeit', null, 'Rüsten (min)', 'je Stück (min)', ks.map(() => 'Stunden')));
    if (zeiten.liste.length > 1) {
      for (const x of zeiten.liste) rows.push(zeile('normal', x.name, x.maschine, x.ruest || null, x.stueck || null, ks.map((k) => laufzeitH(x.ruest, x.stueck, tab.spalten[k].menge)), arten));
    }
    rows.push(zeile('summe', 'Laufzeit gesamt', zeiten.liste.length > 1 ? null : zeiten.maschinen || null, zeiten.ruest || null, zeiten.stueck || null, ks.map((k) => laufzeitH(zeiten.ruest, zeiten.stueck, tab.spalten[k].menge)), arten));
  }

  // Zielpreis (rückwärts)
  const ziele = ks.map((k) => {
    const z = zielpreisVon(t, tab.spalten[k].i);
    return z > 0 ? rueckwaerts(t, tab.spalten[k].menge, z, { minuten: zielMinVon(t, tab.spalten[k].i), satz: zielSatzVon(t, satzVorgabe) }) : null;
  });
  if (w.ziel && ziele.some(Boolean)) {
    const wert = (f) => ziele.map((r) => (r ? r[f] : null));
    rows.push(zeile('abschnitt', 'Zielpreis', null, null, null, ks.map(() => null)));
    rows.push(zeile('normal', 'Zielpreis je Stück', fest ? 'fester Stückpreis' : null, null, null, wert('ziel')));
    rows.push(zeile('leise', '− Material je Stück (mit Pauschale)', null, null, null, ziele.map((r) => (r ? leer(-r.material) : null))));
    rows.push(zeile('leise', '− Fremdvergabe je Stück (mit einmaligen Kosten)', null, null, null, ziele.map((r) => (r ? leer(-r.fremd) : null))));
    rows.push(zeile('summe', 'Bleibt für die Fertigung je Stück', null, null, null, wert('bleibt')));
    const arten = (art) => ['text', 'text', 'text', 'text', ...ks.map(() => art)];
    if (ziele.some((r) => r?.hatZeiten)) {
      if (w.intern) {
        const geaendert = ziele.some((r) => r?.eigeneZeit);
        rows.push(zeile('normal', 'Fertigungszeit je Stück', geaendert ? 'eigene Zeit (statt Kalkulation)' : 'aus der Kalkulation, Rüsten verteilt', null, null, wert('minuten'), arten('min')));
      }
      rows.push(zeile('normal', '− Fertigungskosten je Stück', w.intern ? 'Fertigungszeit × Satz der Kalkulation' : null, null, null, ziele.map((r) => (r?.hatZeiten ? leer(-r.fertigung) : null))));
      rows.push(zeile('preis', 'Ergebnis je Stück', null, null, null, wert('ergebnis')));
      rows.push(zeile('normal', 'Ergebnis %', null, null, null, wert('prozent'), arten('prozent')));
      rows.push(zeile('normal', 'Ergebnis gesamt', null, null, null, wert('gesamt')));
      if (w.intern) {
        rows.push(zeile('summe', 'Stundensatz für den Zielpreis', 'bei dieser Fertigungszeit nötig: bleibt für die Fertigung ÷ Zeit', null, null, wert('erzielterSatz'), arten('eurh')));
        rows.push(zeile('leise', 'Satz der Kalkulation', null, null, null, wert('satz'), arten('eurh')));
      }
    }
  }
  rows.push({ stil: 'leer', werte: [] });
  return { rows, breite: 4 + ks.length };
}

// Übersicht: je Bauteil eine Zeile (Menge, die für die Summe zählt)
const UEBERSICHT = [
  { titel: 'Pos.', art: 'zahl', breite: 6 },
  { titel: 'Bauteil', art: 'text', breite: 28 },
  { titel: 'Teilenummer', art: 'text', breite: 18 },
  { titel: 'Menge', art: 'zahl', breite: 8 },
  { titel: 'Material je Stk', art: 'eur', breite: 12 },
  { titel: 'Arbeitsgänge je Stk', art: 'eur', breite: 12 },
  { titel: 'Fremdvergabe je Stk', art: 'eur', breite: 12 },
  { titel: 'Selbstkosten je Stk', art: 'eur', breite: 12 },
  { titel: 'Stückpreis', art: 'eur', breite: 12 },
  { titel: 'einmalig', art: 'eur', breite: 11 },
  { titel: 'Gesamt netto', art: 'eur', breite: 13 },
  { titel: 'Laufzeit (h)', art: 'h', breite: 10 },
];
function uebersichtZeile(t, pos, erg, w) {
  const tab = kostenTabelle(t, erg);
  const k = tab.haupt;
  const fremdIds = new Set(alle(t).filter((a) => a.typ === 'fremd').map((a) => `ag-${a.id}`));
  const internIds = new Set(intern(t).map((a) => `ag-${a.id}`));
  const summeVon = (pruef) => r2(Object.entries(tab.zeilen).filter(([key]) => pruef(key)).reduce((s, [, z]) => s + z.je[k], 0));
  const zeiten = zeitenVon(t);
  const menge = tab.spalten[k].menge;
  return [pos, t.name ?? '', t.teilenummer ?? '', menge, tab.zeilen.material?.je[k] ?? 0, summeVon((key) => internIds.has(key) || key === 'fertigung'),
    summeVon((key) => fremdIds.has(key)), tab.selbstkosten[k], tab.stueckpreis[k], leer(tab.einzeln[k]), tab.gesamt[k], ...(w.intern ? [laufzeitH(zeiten.ruest, zeiten.stueck, menge)] : [])];
}

const dateiname = (s) => String(s ?? '').replace(/[\\/:*?"<>|]+/g, '-').replace(/\s+/g, ' ').trim();

// Alles, was der Server für die Datei braucht. teile: Bauteile der Workbench, ergebnisse: { id: berechne(teil) }
export function exportDaten(teile, ergebnisse, info = {}, auswahl = auswahlVorgabe()) {
  const w = { ...auswahlVorgabe(), ...auswahl };
  if (!w.intern) w.laufzeit = false; // ohne Zeiten auch keine Laufzeit
  const liste = teile ?? [];
  const erg = (t) => ergebnisse?.[t.id] ?? berechne(t);
  const kopf = [
    ['Angebot', info.angebotId || 'Entwurf'],
    ['Kunde', info.kundeName ?? ''],
    ...(info.anfrageNr ? [['Anfrage-Nr. des Kunden', info.anfrageNr]] : []),
    ...(info.projekt ? [['Projekt', info.projekt]] : []),
    ['Stand', info.stand ?? ''],
  ];
  const bloecke = liste.map((t, i) => block(t, i + 1, erg(t), w, info.satzVorgabe ?? 0));
  const breite = Math.max(5, ...bloecke.map((b) => b.breite));
  const spalten = [
    { titel: 'Kostenart', art: 'text', breite: 30 },
    { titel: 'Details', art: 'text', breite: 44 },
    { titel: 'Rüsten / einmalig', art: 'eur', breite: 15 },
    { titel: 'je Stück', art: 'eur', breite: 13 },
    ...Array.from({ length: breite - 4 }, () => ({ titel: '', art: 'eur', breite: 13 })),
  ];
  const summeNetto = r2(liste.reduce((s, t) => s + num(erg(t).gesamt), 0));
  const zeilen = [...bloecke.flatMap((b) => b.rows), { stil: 'summe', werte: ['Angebotssumme netto', `${liste.length} Position${liste.length === 1 ? '' : 'en'}`, null, null, summeNetto] }];
  const blaetter = [{ name: 'Kalkulation', kopf, spalten, ohneKopf: true, zeilen, summe: null, fixiert: 1 }];
  if (w.uebersicht) {
    const rows = liste.map((t, i) => uebersichtZeile(t, i + 1, erg(t), w));
    const spaltenU = w.intern ? UEBERSICHT : UEBERSICHT.filter((s) => s.art !== 'h');
    const summe = spaltenU.map((s, j) => (j === 1 ? 'Summe' : s.titel === 'Gesamt netto' ? summeNetto
      : s.titel === 'Laufzeit (h)' && rows.some((r) => r[j] != null) ? r2(rows.reduce((x, r) => x + num(r[j]), 0)) : null));
    blaetter.push({ name: 'Übersicht', kopf, spalten: spaltenU, zeilen: rows, summe, fixiert: 2 });
  }
  return { dateiname: `${dateiname(['Kalkulation', info.angebotId, info.kundeName].filter(Boolean).join(' '))}.xlsx`, blaetter };
}
