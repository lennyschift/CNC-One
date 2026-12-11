import { teilenummerTrennen } from './teilenummer.js';
// Hilfen rund um die Angaben einer Zeichnung: Werkstoffnummern und Rohmaterial, Rückfall aus dem Dateinamen, Kunde zum
// Namen auf der Zeichnung, Dichte. Die Erkennung selbst (Regeln je Feld, wie beim Schwärzen) steht in lib/feldregeln.

const ohneZeichen = (s) => String(s ?? '').toLowerCase().replace(/\s+/g, ' ').trim().replace(/[\s\-_.:/]+/g, '');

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

// Werkstoffspezifikation (Norm des Kunden, z. B. AFR-MS-AL-09) zur Werkstoffangabe der Zeichnung: Kennung oder gemerkte
// Schreibweise steckt im Text. Spezifikationen des Kunden gehen vor allgemeinen, die längste Übereinstimmung gewinnt.
export function spezifikationFinden(werkstoff, spezifikationen, kundeId = '') {
  const text = ohneZeichen(werkstoff);
  if (!text) return null;
  let best = null;
  for (const s of spezifikationen ?? []) {
    if (s.kundeId && kundeId && s.kundeId !== kundeId) continue;
    for (const n of [s.name, ...(s.schreibweisen ?? [])]) {
      const x = ohneZeichen(n);
      if (!x || !(x === text || (x.length >= 4 && text.includes(x)))) continue;
      const punkte = x.length + (s.kundeId && s.kundeId === kundeId ? 1000 : 0);
      if (!best || punkte > best.punkte) best = { s, punkte };
    }
  }
  return best?.s ?? null;
}

// Vorschlag für die Kennung einer neuen Spezifikation: der Text vor der Werkstoffnummer, z. B.
// „AFR-MS-AL-09-7075T6EXTRUDEDBARS“ → „AFR-MS-AL-09“; sonst der ganze Text
export function spezifikationKennung(werkstoff, material = '') {
  const t = String(werkstoff ?? '').replace(/\s+/g, ' ').trim();
  const nummern = [werkstoffNummer(t), werkstoffNummer(material), ...String(material).match(/\d{4}/g) ?? []].filter(Boolean)
    .map((nr) => nr.replace(/^EN AW-/, ''));
  for (const nr of nummern) {
    const i = t.indexOf(nr);
    if (i > 2) return t.slice(0, i).replace(/[\s\-_/.:]+$/, '');
  }
  return t;
}

// Zustand (z. B. T6, T651) aus der Werkstoffangabe, nur aus den Zuständen des Werkstoffs; der längste gewinnt
export function zustandAusText(werkstoff, zustaende) {
  const t = String(werkstoff ?? '').toUpperCase();
  return [...(zustaende ?? [])].sort((a, b) => b.length - a.length).find((z) => z && new RegExp(`${z.replace(/[+.]/g, '\\$&')}(?![0-9])`, 'i').test(t)) ?? '';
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

// Kunde aus den Stammdaten zum Namen auf der Zeichnung (der eine enthält den anderen, ohne Satzzeichen)
export function kundeFinden(name, kunden) {
  const n = String(name ?? '').toLowerCase().replace(/[^\p{L}\d]+/gu, '');
  if (n.length < 3) return null;
  return kunden.find((k) => { const m = String(k.name ?? '').toLowerCase().replace(/[^\p{L}\d]+/gu, ''); return m && (m.includes(n) || n.includes(m)); }) ?? null;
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
