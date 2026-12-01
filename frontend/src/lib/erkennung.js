import { teilenummerTrennen } from './teilenummer.js';
import { zelleUm, zelleAn, wertZellen, innen, nachDemStichwort } from './schwaerzen/zellen';
// Erkennung der Schriftfeld-Angaben einer Zeichnung.
// Eingabe sind die Textstücke einer PDF-Seite mit Lage (siehe zeichnungText.js). Zuerst gelten die angelernten Regeln des
// Kunden (Kundenvorlage: Stichwort oder Stelle auf der Seite), danach die allgemeine Erkennung: bekannte Stichwörter
// (deutsch und englisch), der Wert steht im selben Textstück nach einem Doppelpunkt, rechts daneben oder darunter.
// Was so nicht gefunden wird, kommt aus Mustern (Werkstoffe, ISO 2768) oder zuletzt aus dem Dateinamen.

export const FELDER = {
  teilenummer: {
    label: 'Teilenummer',
    stichworte: ['sachnummer', 'sach-nr', 'sachnr', 'teilenummer', 'teile-nr', 'teilenr', 'teil-nr', 'artikelnummer', 'artikel-nr', 'artikelnr', 'art.-nr', 'art-nr',
      'materialnummer', 'material-nr', 'ident-nr', 'identnummer', 'id-nr', 'part no', 'part number', 'part-no', 'part nr', 'p/n', 'item no', 'item number'],
    pruefen: (v) => /\d/.test(v) && v.length <= 40 && !/^\d{1,2}\.\d{1,2}\.\d{2,4}$/.test(v),
    ohneDoppelpunkt: true,
  },
  zeichnungsnr: {
    label: 'Zeichnungsnummer',
    stichworte: ['zeichnungsnummer', 'zeichnungs-nr', 'zeichnungsnr', 'zeichn.-nr', 'zeichn.nr', 'zeichn-nr', 'zeich.-nr', 'zchn.-nr', 'zeichnung nr', 'zeichnung-nr',
      'zeichnungs nr', 'drawing no', 'drawing number', 'drawing nr', 'dwg no', 'dwg. no', 'dwg-no', 'dwg nr', 'dwg'],
    pruefen: (v) => /\d/.test(v) && v.length <= 40,
    ohneDoppelpunkt: true,
  },
  bezeichnung: {
    label: 'Bezeichnung',
    stichworte: ['benennung', 'bezeichnung', 'teilebezeichnung', 'artikelbezeichnung', 'titel', 'title', 'description', 'designation', 'part name'],
    pruefen: (v) => /\p{L}{2,}/u.test(v) && v.length <= 80,
  },
  revision: {
    label: 'Revision',
    stichworte: ['änderungsindex', 'aenderungsindex', 'änd.-index', 'index', 'rev', 'revision', 'ausgabe', 'version'],
    pruefen: (v) => v.length <= 6 && /^[\p{L}\d][\p{L}\d.\-]*$/u.test(v),
    ohneDoppelpunkt: true,
  },
  werkstoff: {
    label: 'Werkstoff',
    stichworte: ['werkstoff', 'werkstoffnummer', 'werkstoff-nr', 'material', 'werkstoff/material'],
    pruefen: (v) => v.length >= 2 && v.length <= 60 && /\p{L}|\d/u.test(v),
  },
  oberflaeche: {
    label: 'Oberfläche',
    stichworte: ['oberfläche', 'oberflaeche', 'oberflächenbehandlung', 'beschichtung', 'finish', 'surface', 'surface treatment'],
    pruefen: (v) => v.length >= 2 && v.length <= 60,
  },
  toleranz: {
    label: 'Allgemeintoleranz',
    stichworte: ['allgemeintoleranz', 'allgemeintoleranzen', 'freimaßtoleranz', 'freimasstoleranz', 'general tol', 'general tolerance', 'general tolerances', 'tolerancing'],
    pruefen: (v) => v.length >= 2 && v.length <= 40,
  },
  waermebehandlung: {
    label: 'Wärmebehandlung',
    stichworte: ['wärmebehandlung', 'waermebehandlung', 'wärmebeh.', 'härte', 'haerte', 'vergütung', 'verguetung', 'heat treatment', 'hardness'],
    pruefen: (v) => v.length >= 2 && v.length <= 60,
  },
  konstrukteur: {
    label: 'Konstrukteur',
    stichworte: ['konstrukteur', 'konstr.', 'konstruiert', 'gez.', 'gez', 'gezeichnet', 'bearb.', 'bearbeiter', 'erstellt', 'ersteller', 'drawn by', 'drawn', 'designer', 'designed by', 'created by'],
    pruefen: (v) => /\p{L}{2,}/u.test(v) && v.length <= 50 && !IST_DATUM.test(v.trim()),
    ohneDatum: true,
  },
  kunde: {
    label: 'Kunde',
    stichworte: ['kunde', 'auftraggeber', 'customer', 'client'],
    pruefen: (v) => /\p{L}{2,}/u.test(v) && v.length <= 60,
  },
};

// Datum im Schriftfeld (gehört z. B. in der Zeile „Gez. | Datum | Name“ nicht zum Namen)
const IST_DATUM = /^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$/;

// Weitere Schriftfeld-Stichwörter, deren Werte nirgends hingehören (damit sie nicht als Wert eines anderen Feldes gelten)
const ANDERE = ['maßstab', 'massstab', 'blatt', 'datum', 'gez', 'gez.', 'gezeichnet', 'gepr', 'gepr.', 'geprüft', 'norm', 'name', 'format', 'gewicht', 'projektion',
  'scale', 'sheet', 'date', 'drawn', 'checked', 'approved', 'weight', 'size', 'projection'];

const norm = (s) => String(s ?? '').toLowerCase().replace(/\s+/g, ' ').trim();
const ohneZeichen = (s) => norm(s).replace(/[\s\-_.:/]+/g, '');

// Stichwort am Anfang des Textstücks? Liefert { feld, rest } oder null. Das längste passende Stichwort gewinnt.
// Zweisprachige Labels: "Benennung / Title", "Werkstoff/Material" – der Teil nach dem Schrägstrich ist kein Wert.
// Ein Textstück, das nur aus "/Title" besteht, ist ebenfalls ein Label (die zweite Hälfte), kein Wert.
const ZWEITSPRACHE = /^\s*[/|]\s*[\p{L} .-]{1,25}[.:]?\s*$/u;

function stichwortIn(text) {
  const t = norm(text).replace(/^[/|]\s*/, '');
  const roh = String(text ?? '').trim().replace(/^[/|]\s*/, '');
  let best = null;
  for (const [feld, f] of Object.entries(FELDER)) {
    for (const s of f.stichworte) {
      if (!t.startsWith(s)) continue;
      const rest = t.slice(s.length);
      if (rest && !/^[\s.:/|]/.test(rest)) continue; // Wortgrenze: "material" passt nicht auf "materialien"
      let restRoh = roh.slice(s.length);
      if (ZWEITSPRACHE.test(restRoh)) restRoh = '';
      if (!best || s.length > best.laenge) best = { feld, laenge: s.length, rest: restRoh };
    }
  }
  if (best) return best;
  const nackt = t.replace(/[.:]+$/, '');
  return ANDERE.includes(nackt) ? { feld: null, laenge: nackt.length, rest: '' } : null;
}

// Wert aus dem Rest hinter dem Stichwort: "Werkstoff: 1.4404" oder (bei Nummern) "Rev. A2"
function wertImRest(feld, rest) {
  const r = rest.replace(/^\s*\.?\s*/, '');
  const mitDoppelpunkt = /^:/.test(r);
  const w = r.replace(/^:\s*/, '').split(/\s+[·|;]\s+|\s{3,}/)[0].trim();
  if (!w) return '';
  if (mitDoppelpunkt || FELDER[feld].ohneDoppelpunkt) return w;
  return '';
}

// Ein Textstück ist ein Label, wenn es mit einem Stichwort beginnt und keinen eigenen Wert trägt
function istLabel(e) {
  const s = stichwortIn(e.text);
  return !!s && !(s.feld && wertImRest(s.feld, s.rest));
}

// Wert rechts neben oder unter einem Label suchen. Kleinere Punktzahl = besser.
function wertNeben(label, elemente, feld) {
  let best = null;
  for (const e of elemente) {
    if (e === label || istLabel(e)) continue;
    const text = e.text.trim();
    if (!FELDER[feld].pruefen(text)) continue;
    const zeile = Math.abs(e.y - label.y) < Math.max(e.h, label.h) * 0.8;
    const dx = e.x - (label.x + label.b);
    let punkte = null;
    if (zeile && dx >= -0.005 && dx < 0.3) punkte = dx;
    const dy = e.y - (label.y + label.h);
    if (dy >= -0.004 && dy < 0.04 && Math.abs(e.x - label.x) < 0.03) punkte = Math.min(punkte ?? Infinity, dy * 1.5 + Math.abs(e.x - label.x) * 0.5);
    if (punkte !== null && (!best || punkte < best.punkte)) best = { e, punkte };
  }
  return best?.e ?? null;
}

// ---- Zellen im Schriftfeld (lib/schwaerzen/zellen.ts): das Stichwort legt die Zelle fest, der Wert steht in derselben
// Zelle, sonst in der Zelle rechts daneben, sonst darunter. Unabhängig von Blattgröße und Lage des Schriftfelds.
// `seite.linien` (pt) kommt aus zeichnungLesen; ohne Linien (Zeichnung ohne Tabellenrahmen) gilt die alte Nachbarsuche.
const inPt = (seite, e) => ({ x0: e.x * seite.breite, y0: e.y * seite.hoehe, x1: (e.x + e.b) * seite.breite, y1: (e.y + e.h) * seite.hoehe });
const hatLinien = (seite) => !!(seite?.linien?.h?.length && seite?.linien?.v?.length && seite.breite && seite.hoehe);

function zellenInhalt(seite, z, ohne = null) {
  return (seite.elemente ?? [])
    .filter((e) => e !== ohne && innen(z, inPt(seite, e)))
    .map((e) => ({ box: inPt(seite, e), text: e.text, e }))
    .sort((a, b) => a.box.y0 - b.box.y0 || a.box.x0 - b.box.x0);
}

// Wert zum Label in Zellen; `richtung`: 'auto' | 'selbe' | 'rechts' | 'unten'. Liefert { el, wert } oder null.
function zellenWert(seite, label, feld, richtung = 'auto') {
  if (!hatLinien(seite)) return null;
  const s = { breite: seite.breite, hoehe: seite.hoehe };
  const zelle = zelleUm(seite.linien, inPt(seite, label), s);
  if (!zelle) return null;
  const istSW = (t) => !!stichwortIn(t);
  const lb = inPt(seite, label);
  const inhalt = (z) => (z === zelle ? nachDemStichwort(zellenInhalt(seite, z, label), lb, istSW) : zellenInhalt(seite, z, label));
  const zellen = wertZellen(seite.linien, zelle, s, inhalt, istSW, richtung, FELDER[feld]?.ohneDatum ? 2 : 1);
  let teile = zellen.flatMap((z) => inhalt(z)).filter((x) => !istSW(x.text));
  if (FELDER[feld]?.ohneDatum) teile = teile.filter((x) => !IST_DATUM.test(x.text.trim()));
  const wert = teile.map((x) => x.text.trim()).join(' ').replace(/\s+/g, ' ').trim();
  if (!wert || !FELDER[feld].pruefen(wert)) return null;
  return { el: teile[0].e, wert };
}

// ---- Werkstoffe: Synonyme auf eine Werkstoffnummer bzw. Legierungsbezeichnung abbilden
const WERKSTOFFE = [
  ['1.4301', [/1\.4301/, /X5CrNi18-?10/i, /\bV2A\b/i, /\bAISI\s?304\b/i]],
  ['1.4305', [/1\.4305/, /X8CrNiS18-?9/i, /\bAISI\s?303\b/i]],
  ['1.4404', [/1\.4404/, /X2CrNiMo17-?12-?2/i, /\b316L\b/i]],
  ['1.4571', [/1\.4571/, /X6CrNiMoTi17-?12-?2/i, /\b316Ti\b/i]],
  ['1.4542', [/1\.4542/, /17-?4\s?PH/i, /X5CrNiCuNb16-?4/i]],
  ['1.4057', [/1\.4057/, /X17CrNi16-?2/i]],
  ['1.1191', [/1\.1191/, /\bC45E\b/i]],
  ['1.0503', [/1\.0503/, /\bC45\b/]],
  ['1.7225', [/1\.7225/, /42CrMo4/i]],
  ['1.0718', [/1\.0718/, /11SMnPb30/i]],
  ['1.0715', [/1\.0715/, /11SMn30/i]],
  ['1.2312', [/1\.2312/, /40CrMnMoS8-?6/i]],
  ['1.0037', [/1\.0037/, /\bS235(JR)?\b/i, /\bSt\s?37\b/i]],
  ['1.0570', [/1\.0570/, /\bS355(J2)?\b/i, /\bSt\s?52\b/i]],
  ['EN AW-7075', [/\b7075\b/, /AlZn\s?5[.,]?5\s?MgCu/i, /AlZnMgCu1[.,]?5/i, /3\.4365/]],
  ['EN AW-6082', [/\b6082\b/, /AlSi1MgMn/i, /AlMgSi1/i, /3\.2315/]],
  ['EN AW-5083', [/\b5083\b/, /AlMg4[.,]?5Mn/i, /3\.3547/]],
  ['EN AW-2007', [/AlCuMgPb/i, /3\.1645/]],
  ['EN AW-6061', [/\b6061\b/, /AlMg1SiCu/i, /3\.3211/]],
  ['CW614N', [/CW614N/i, /CuZn39Pb3/i, /2\.0401/]],
  ['3.7165', [/3\.7165/, /Ti-?6Al-?4V/i, /Grade\s?5/i]],
  ['1.7131', [/1\.7131/, /16MnCr5/i]],
  ['1.7147', [/1\.7147/, /20MnCr5/i]],
  ['1.6587', [/1\.6587/, /18CrNiMo7-?6/i]],
  ['1.6582', [/1\.6582/, /34CrNiMo6/i]],
  ['1.7218', [/1\.7218/, /25CrMo4/i]],
  ['1.7220', [/1\.7220/, /34CrMo4/i]],
  ['1.0711', [/1\.0711/, /9SMn28/i]],
  ['1.0737', [/1\.0737/, /9SMnPb36/i]],
  ['1.3505', [/1\.3505/, /\b100Cr6\b/i]],
  ['1.2379', [/1\.2379/, /X153CrMoV12/i]],
  ['1.2842', [/1\.2842/, /90MnCrV8/i]],
  ['1.4021', [/1\.4021/, /X20Cr13/i]],
  ['1.4034', [/1\.4034/, /X46Cr13/i]],
  ['1.4104', [/1\.4104/, /X14CrMoS17/i]],
  ['1.4112', [/1\.4112/, /X90CrMoV18/i]],
  ['1.4307', [/1\.4307/, /X2CrNi18-?9/i, /\b304L\b/i]],
  ['1.4541', [/1\.4541/, /X6CrNiTi18-?10/i, /\bAISI\s?321\b/i]],
  ['1.4462', [/1\.4462/, /X2CrNiMoN22-?5-?3/i]],
  ['EN AW-5754', [/\b5754\b/, /AlMg3\b/i, /3\.3535/]],
  ['EN AW-6060', [/\b6060\b/, /AlMgSi0[.,]5/i, /3\.3206/]],
  ['EN AW-2017', [/AlCuMg1\b/i, /3\.1325/]],
  ['CW617N', [/CW617N/i, /CuZn40Pb2/i, /2\.0402/]],
  ['CW508L', [/CW508L/i, /CuZn37\b/i, /2\.0321/]],
  ['PTFE', [/\bPTFE\b/i, /Teflon/i]],
  ['PE-HD', [/\bPE-?HD\b/i, /\bHDPE\b/i]],
  ['POM', [/\bPOM\b/]],
  ['PEEK', [/\bPEEK\b/]],
  ['PA6', [/\bPA\s?6\b/]],
];

// Werkstoffnummer zu einem Text: zuerst bekannte Werkstoffe (auch Kurznamen), dann allgemein jede Werkstoffnummer
// (1.xxxx Stahl, 2.xxxx Schwermetalle, 3.xxxx Leichtmetalle), EN AW-xxxx und Kupfer CWxxxN. `allgemein: false` nur bekannte
// (für die Suche im ganzen Zeichnungstext, wo 2.5000 auch ein Maß sein kann).
export function werkstoffNummer(text, { allgemein = true } = {}) {
  const t = text ?? '';
  for (const [nr, muster] of WERKSTOFFE) if (muster.some((m) => m.test(t))) return nr;
  if (!allgemein) return '';
  const nummer = /\b[123]\.\d{4}\b/.exec(t);
  if (nummer) return nummer[0];
  const alu = /\bEN[\s-]?AW[\s-]?(\d{4}[A-Z]?)\b/i.exec(t);
  if (alu) return `EN AW-${alu[1].toUpperCase()}`;
  const kupfer = /\bC[WC]\d{3}[A-Z]\b/i.exec(t);
  return kupfer ? kupfer[0].toUpperCase() : '';
}

// Rohmaterial aus den Stammdaten zu einem erkannten Werkstoff: gleiche Werkstoffnummer/Legierung im Namen
// Zuerst gilt eine gemerkte Schreibweise (oder der gleiche Name), dann die gleiche Werkstoffnummer.
export function materialFinden(werkstoff, materialien) {
  const text = ohneZeichen(werkstoff);
  if (!text) return null;
  const namen = (m) => [m.name, ...(m.schreibweisen ?? [])];
  const gemerkt = materialien.find((m) => namen(m).some((n) => { const x = ohneZeichen(n); return x && (x === text || (x.length >= 4 && text.includes(x))); }));
  if (gemerkt) return gemerkt;
  const nr = werkstoffNummer(werkstoff);
  if (!nr) return null;
  const kern = ohneZeichen(nr.replace(/^EN AW-/, ''));
  return materialien.find((m) => namen(m).some((n) => werkstoffNummer(n) === nr)) ?? materialien.find((m) => ohneZeichen(m.name).includes(kern)) ?? null;
}

// Name für ein neues Rohmaterial aus der Werkstoffangabe: Werkstoffnummer vorne, wenn sie nicht schon im Text steht
export function rohmaterialName(werkstoff) {
  const text = String(werkstoff ?? '').replace(/\s+/g, ' ').trim();
  const nr = werkstoffNummer(text);
  return nr && !ohneZeichen(text).includes(ohneZeichen(nr)) ? `${nr} ${text}` : text;
}

// Rückfall aus dem Dateinamen: "ZZ-3D-001_Flansch.pdf" -> Teilenummer ZZ-3D-001, Bezeichnung Flansch (lib/teilenummer.js)
export function ausDateiname(name) {
  const r = teilenummerTrennen(name);
  return { teilenummer: r.teilenummer, bezeichnung: r.name, revision: r.revision };
}

const ISO2768 = /ISO\s?2768[\s-]*[fmcv][HKL]?/i;
const ergebnis = (wert, sicherheit, quelle, e = null) => ({ wert, sicherheit, quelle, lage: e ? { x: e.x, y: e.y, b: e.b, h: e.h } : null });

// ---- Kundenvorlage: angelernte Regeln je Feld, { stichwort } oder { bereich: { x, y, b, h } }
// Seit 2026-11: Abstände und Stellen zusätzlich in mm. Das Schriftfeld ist auf A4, A3 und A1 gleich groß (genormt, in
// mm), ein Anteil der Blattgröße aber nicht: eine auf A4 gelernte Stelle lag auf A3 daneben. Gemessen wird deshalb vom
// Label aus in mm (Versatz) bzw. von der nächsten Blattecke aus in mm (Stelle). Alte Regeln ohne mm gelten weiter.
const PT_MM = 25.4 / 72;
function blattMm(seite) {
  return seite?.breite > 0 && seite?.hoehe > 0 ? { x: seite.breite * PT_MM, y: seite.hoehe * PT_MM } : null;
}
// Bereich (Anteile) → von der nächsten Ecke aus in mm: { ecke: 'ur' | 'ul' | 'or' | 'ol', dx, dy, b, h }
function bereichInMm(b, m) {
  const cx = b.x + b.b / 2;
  const cy = b.y + b.h / 2;
  const rechts = cx >= 0.5;
  const unten = cy >= 0.5;
  return {
    ecke: `${unten ? 'u' : 'o'}${rechts ? 'r' : 'l'}`,
    dx: runden((rechts ? 1 - b.x : b.x) * m.x), dy: runden((unten ? 1 - b.y : b.y) * m.y),
    b: runden(b.b * m.x), h: runden(b.h * m.y),
  };
}
// … und zurück in Anteile des Blatts, auf dem gerade erkannt wird
function bereichAusMm(mm, m) {
  const x = mm.ecke.endsWith('r') ? 1 - mm.dx / m.x : mm.dx / m.x;
  const y = mm.ecke.startsWith('u') ? 1 - mm.dy / m.y : mm.dy / m.y;
  return { x, y, b: mm.b / m.x, h: mm.h / m.y };
}
// Passt ein Textstück zum gelernten Stichwort? Gleich (ohne abschließende Satzzeichen) oder Stichwort plus Wortgrenze.
function labelPasst(e, stichwort) {
  const t = norm(e.text);
  const ohne = (x) => x.replace(/[\s.:]+$/, '');
  return ohne(t) === ohne(stichwort) || (t.startsWith(stichwort) && /^[\s.:]/.test(t.slice(stichwort.length)));
}

// Wert zu einer Stichwort-Regel. Mit gelerntem Versatz (dx, dy) steht der Wert genau dort, wo er beim Anlernen stand;
// ältere Regeln ohne Versatz suchen rechts daneben oder darunter.
function nachStichwort(regel, elemente, feld, m = null, seite = null) {
  const stichwort = norm(regel.stichwort);
  const labels = elemente.filter((e) => labelPasst(e, stichwort));
  labels.sort((x, y) => (norm(x.text) === stichwort ? 0 : 1) - (norm(y.text) === stichwort ? 0 : 1));
  for (const label of labels) {
    const t = label.text.trim();
    const rest = (t.includes(':') ? t.split(':').slice(1).join(':') : t.slice(stichwort.length)).replace(/^[\s.:]+/, '').split(/\s+[·|;]\s+|\s{3,}/)[0].trim();
    if (rest) {
      if (FELDER[feld].pruefen(rest) || regel.dx !== undefined || regel.zelle) return { el: label, wert: rest };
      continue;
    }
    // angelernt mit Zelle: Wert in der Zelle des Stichworts / rechts / darunter (keine Lage auf dem Blatt)
    if (regel.zelle) {
      const z = zellenWert(seite, label, feld, regel.zelle);
      if (z) return z;
      continue;
    }
    if (regel.dx !== undefined) {
      const inMm = m && regel.dxMm !== undefined;
      const zx = label.x + (inMm ? regel.dxMm / m.x : regel.dx);
      const zy = label.y + (inMm ? regel.dyMm / m.y : regel.dy);
      // Toleranz: 8 mm waagrecht, 4 mm senkrecht (bzw. wie früher als Anteil des Blatts)
      const tx = inMm ? 8 / m.x : 0.03;
      const ty = inMm ? 4 / m.y : 0.015;
      let best = null;
      for (const e of elemente) {
        if (e === label || Math.abs(e.x - zx) > tx || Math.abs(e.y - zy) > ty) continue;
        const d = Math.abs(e.x - zx) + Math.abs(e.y - zy) * 1.5;
        if (!best || d < best.d) best = { e, d };
      }
      if (best) return { el: best.e, wert: best.e.text.trim() };
      continue;
    }
    const w = wertNeben(label, elemente, feld);
    if (w) return { el: w, wert: w.text.trim() };
  }
  return null;
}

// Wert, den eine einzelne Regel auf dieser Seite liefert (oder null)
function regelWert(regel, elemente, feld, m = null, seite = null) {
  if (regel.stichwort) return nachStichwort(regel, elemente, feld, m, seite);
  if (!regel.bereich) return null;
  return imBereich(m && regel.bereich.mm ? bereichAusMm(regel.bereich.mm, m) : regel.bereich, elemente, feld);
}

// Textstück an der angelernten Stelle: Anfang links im Bereich (längere Werte ragen nach rechts hinaus), Mitte in der Höhe
function imBereich(bereich, elemente, feld) {
  const treffer = elemente.filter((e) => {
    const mitte = e.y + e.h / 2;
    return e.x >= bereich.x - 0.01 && e.x <= bereich.x + bereich.b && mitte >= bereich.y && mitte <= bereich.y + bereich.h && !istLabel(e) && FELDER[feld].pruefen(e.text.trim());
  });
  treffer.sort((a, b) => Math.abs(a.x - bereich.x) + Math.abs(a.y - bereich.y) - Math.abs(b.x - bereich.x) - Math.abs(b.y - bereich.y));
  return treffer[0] ? { el: treffer[0], wert: treffer[0].text.trim() } : null;
}

function nachVorlage(vorlage, elemente, m = null, seite = null) {
  const felder = {};
  for (const [feld, regeln] of Object.entries(vorlage?.felder ?? {})) {
    if (!FELDER[feld]) continue;
    for (const r of regeln) {
      const t = regelWert(r, elemente, feld, m, seite);
      if (t) { felder[feld] = ergebnis(t.wert, 'hoch', 'Kundenvorlage', t.el); break; }
    }
  }
  return felder;
}

// Textstück an einer Stelle der Seite (Klick in der Zeichnung, Koordinaten 0 bis 1); bei Überlappung das kleinste
export function elementBei(seite, x, y) {
  const rand = 0.003;
  const treffer = (seite?.elemente ?? []).filter((e) => x >= e.x - rand && x <= e.x + e.b + rand && y >= e.y - rand && y <= e.y + e.h + rand);
  treffer.sort((a, b) => a.b * a.h - b.b * b.h);
  return treffer[0] ?? null;
}

// Aus einem angeklickten Wert eine Lernregel ableiten: das Label links daneben oder darüber als Stichwort,
// dazu die Stelle auf der Seite. Steht das Label im selben Textstück ("Ident-Nr.: 4711"), wird es abgetrennt.
// Liefert { wert, lage, stichwort, bereich }.
// Sieht ein Textstück wie ein Label aus? Kleiner geschrieben als der Wert, endet auf "." oder ":" oder enthält keine Ziffer.
const labelArtig = (e, wert) => e.h < wert.h * 0.95 || /[.:]$/.test(e.text.trim()) || !/\d/.test(e.text);

export function lernregel(seite, el) {
  const elemente = seite?.elemente ?? [];
  let wert = el.text.trim();
  let stichwort = '';
  let versatz = null;
  const doppelpunkt = /^([^:]*\p{L}[^:]*):\s*(.+)$/u.exec(wert);
  if (doppelpunkt) { stichwort = norm(doppelpunkt[1]); wert = doppelpunkt[2].trim(); versatz = { dx: 0, dy: 0 }; }
  // Schriftfeld mit Linien: Stichwort in derselben Zelle, in der Zelle links daneben oder darüber (Regel ohne Lage)
  if (!stichwort && hatLinien(seite)) {
    const z = zellenRegel(seite, el);
    if (z) {
      const lage = { x: el.x, y: el.y, b: el.b, h: el.h };
      return { wert, lage, stichwort: z.stichwort, zelle: z.richtung, versatz: null, bereich: null };
    }
  }
  if (!stichwort) {
    let best = null;
    for (const e of elemente) {
      if (e === el || !/\p{L}{2,}/u.test(e.text) || !labelArtig(e, el)) continue;
      const zeile = Math.abs(e.y - el.y) < Math.max(e.h, el.h) * 0.8 && e.x + e.b <= el.x + 0.005;
      const abstandLinks = el.x - (e.x + e.b);
      // darüber: das Label beginnt links vom Wert oder bündig und reicht bis an seinen Anfang (gleiche Zelle)
      const drueber = e.y + e.h <= el.y + 0.004 && el.y - (e.y + e.h) < 0.04 && e.x <= el.x + 0.005 && (e.x + e.b >= el.x - 0.01 || el.x - e.x < 0.03);
      let punkte = null;
      if (zeile && abstandLinks < 0.3) punkte = abstandLinks;
      if (drueber) punkte = Math.min(punkte ?? Infinity, (el.y - (e.y + e.h)) * 1.5 + Math.abs(e.x - el.x) * 0.5);
      if (punkte !== null && (!best || punkte < best.punkte)) best = { e, punkte };
    }
    if (best) {
      stichwort = norm(best.e.text).replace(/[\s:]+$/, '');
      versatz = { dx: runden(el.x - best.e.x), dy: runden(el.y - best.e.y) };
    }
  }
  const m = blattMm(seite);
  if (versatz && m) Object.assign(versatz, { dxMm: runden(versatz.dx * m.x), dyMm: runden(versatz.dy * m.y) });
  const lage = { x: el.x, y: el.y, b: el.b, h: el.h };
  const bereich = { x: Math.max(0, el.x - 0.005), y: Math.max(0, el.y - 0.004), b: Math.min(1 - el.x, Math.max(el.b + 0.01, 0.15)), h: el.h + 0.008 };
  if (m) bereich.mm = bereichInMm(bereich, m);
  return { wert, lage, stichwort, versatz, bereich };
}

const runden = (v) => Math.round(v * 10000) / 10000;

// Label zu einem angeklickten Wert über die Zellen: { stichwort, richtung } oder null
function zellenRegel(seite, el) {
  const s = { breite: seite.breite, hoehe: seite.hoehe };
  const b = inPt(seite, el);
  const zelle = zelleUm(seite.linien, b, s);
  if (!zelle) return null;
  const label = (z, ohne) => {
    const t = zellenInhalt(seite, z, ohne).filter((x) => /\p{L}{2,}/u.test(x.text) && (x.e === ohne ? false : true));
    return t.length ? norm(t[0].text).replace(/[\s:]+$/, '') : '';
  };
  // in derselben Zelle: ein Label über oder links vom Wert
  const eigen = zellenInhalt(seite, zelle, el).filter((x) => /\p{L}{2,}/u.test(x.text) && (x.box.y1 <= b.y0 + 1 || x.box.x1 <= b.x0 + 1) && labelArtig(x.e, el));
  if (eigen.length) return { stichwort: norm(eigen[0].text).replace(/[\s:]+$/, ''), richtung: 'selbe' };
  const cy = (b.y0 + b.y1) / 2;
  const links = zelleAn(seite.linien, zelle.x0 - 1.5, cy, s);
  const l = links ? label(links, el) : '';
  if (l) return { stichwort: l, richtung: 'rechts' };
  const oben = zelleAn(seite.linien, (b.x0 + b.x1) / 2, zelle.y0 - 1.5, s);
  const o = oben ? label(oben, el) : '';
  if (o) return { stichwort: o, richtung: 'unten' };
  return null;
}

// Die zu speichernden Regeln aus einer Lernregel. Mit Zelle: nur Stichwort + Richtung (keine Lage auf dem Blatt).
// Sonst wie bisher: Stichwort mit Versatz (falls es ein Label gibt) und die Stelle auf der Seite als Rückfall.
export function regelnAus(regel) {
  if (regel.zelle && regel.stichwort) return [{ stichwort: regel.stichwort, zelle: regel.zelle }];
  return [...(regel.stichwort ? [{ stichwort: regel.stichwort, ...(regel.versatz ?? {}) }] : []), { bereich: regel.bereich }];
}

// Textstück mit einem bestimmten Wert (für getippte Korrekturen): gleicher Text, sonst ein Textstück, das den Wert enthält
export function elementMitWert(seite, wert) {
  const n = norm(wert);
  if (n.length < 1) return null;
  const elemente = seite?.elemente ?? [];
  return elemente.find((e) => norm(e.text) === n)
    ?? (n.length >= 3 ? elemente.filter((e) => norm(e.text).includes(n)).sort((x, y) => x.text.length - y.text.length)[0] : null)
    ?? null;
}

// Neue Regeln eines Feldes vor die alten setzen. Alte Regeln, die auf dieser Zeichnung einen anderen als den bestätigten
// Wert liefern, sind für dieses Schriftfeld falsch und fallen weg; Regeln, die hier gar nicht greifen (andere Zeichnungsart
// desselben Kunden), bleiben. Höchstens vier Regeln je Feld.
export function regelnZusammenfuehren(alte, neue, seite, feld, wert) {
  const elemente = seite?.elemente ?? [];
  const gleich = (x, y) => JSON.stringify(x) === JSON.stringify(y);
  const bleiben = (alte ?? []).filter((r) => {
    if (neue.some((n) => gleich(n, r))) return false;
    const t = regelWert(r, elemente, feld, blattMm(seite), seite);
    return !t || norm(t.wert) === norm(wert);
  });
  return [...neue, ...bleiben].slice(0, 4);
}

// Kunde aus den Stammdaten zum Namen auf der Zeichnung (der eine enthält den anderen, ohne Satzzeichen)
export function kundeFinden(name, kunden) {
  const n = String(name ?? '').toLowerCase().replace(/[^\p{L}\d]+/gu, '');
  if (n.length < 3) return null;
  return kunden.find((k) => { const m = String(k.name ?? '').toLowerCase().replace(/[^\p{L}\d]+/gu, ''); return m && (m.includes(n) || n.includes(m)); }) ?? null;
}

// Erkennt die Angaben einer Zeichnung. `seite`: { elemente: [{ text, x, y, b, h }] }, `dateiname` als Rückfall,
// `vorlage` die angelernten Regeln des Kunden (gehen vor). Liefert
// { felder: { feld: { wert, sicherheit: 'hoch' | 'mittel' | 'niedrig', quelle, lage } }, werkstoffNr }.
export function erkennen(seite, dateiname = '', vorlage = null) {
  const elemente = seite?.elemente ?? [];
  const felder = nachVorlage(vorlage, elemente, blattMm(seite), seite);
  for (const e of elemente) {
    const s = stichwortIn(e.text);
    if (!s?.feld || felder[s.feld]) continue;
    const imText = wertImRest(s.feld, s.rest);
    if (imText && FELDER[s.feld].pruefen(imText)) { felder[s.feld] = ergebnis(imText, 'hoch', 'Schriftfeld', e); continue; }
    if (s.rest.replace(/^[\s.:]+/, '')) continue; // Stichwort mitten im Satz ohne erkennbaren Wert
    const z = zellenWert(seite, e, s.feld);
    if (z) { felder[s.feld] = ergebnis(z.wert, 'hoch', 'Schriftfeld (Zelle)', z.el); continue; }
    const w = wertNeben(e, elemente, s.feld);
    if (w) felder[s.feld] = ergebnis(w.text.trim(), 'hoch', 'Schriftfeld', w);
  }
  const alles = elemente.map((e) => e.text).join('\n');
  if (!felder.toleranz) {
    const m = ISO2768.exec(alles);
    if (m) felder.toleranz = ergebnis(m[0].replace(/\s+/g, ' '), 'mittel', 'Muster');
  }
  if (!felder.werkstoff) {
    const e = elemente.find((x) => werkstoffNummer(x.text, { allgemein: false }));
    if (e) felder.werkstoff = ergebnis(e.text.trim(), 'mittel', 'Muster', e);
  }
  const datei = ausDateiname(dateiname);
  if (!felder.teilenummer && datei.teilenummer) felder.teilenummer = ergebnis(datei.teilenummer, 'niedrig', 'Dateiname');
  if (!felder.bezeichnung && datei.bezeichnung) felder.bezeichnung = ergebnis(datei.bezeichnung, 'niedrig', 'Dateiname');
  if (!felder.revision && datei.revision) felder.revision = ergebnis(datei.revision, 'niedrig', 'Dateiname');
  return { felder, werkstoffNr: werkstoffNummer(felder.werkstoff?.wert) };
}

// Richtwert der Dichte (kg/dm³) aus einer Werkstoffangabe, wenn am Rohmaterial keine gepflegt ist; 0 = unbekannt
export function dichteSchaetzen(werkstoff) {
  const t = String(werkstoff ?? '').toLowerCase();
  const nr = werkstoffNummer(werkstoff);
  const tabelle = { POM: 1.41, PEEK: 1.31, PA6: 1.14, PTFE: 2.2, 'PE-HD': 0.95 };
  if (tabelle[nr]) return tabelle[nr];
  if (nr.startsWith('3.7') || t.includes('titan')) return 4.43;
  if (nr.startsWith('1.4') || t.includes('edelstahl') || t.includes('rostfrei')) return 7.9;
  if (nr.startsWith('1.') || t.includes('stahl')) return 7.85;
  if (nr.startsWith('EN AW') || nr.startsWith('3.') || /\balu/.test(t)) return 2.7;
  if (nr.startsWith('CW') || nr.startsWith('2.0') || t.includes('messing') || t.includes('kupfer') || t.includes('bronze')) return 8.5;
  if (nr.startsWith('2.4') || t.includes('inconel')) return 8.3;
  return 0;
}
