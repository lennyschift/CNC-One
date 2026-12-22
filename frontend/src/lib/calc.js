// Kalkulation der Workbench: reine Funktionen, keine UI, keine Seiteneffekte.
// Übernimmt die Rechenregeln der bisherigen Workbench (priceForQty,
// staffelStueckpreiseAktualisieren, kleinsteStaffel, baseBetrag) und macht sie testbar.
//
// Hat ein Bauteil einen Arbeitsplan (arbeitsgaenge), kommen Rüst- und Stückkosten aus den internen
// Arbeitsgängen (Zeit × Satz der jeweiligen Maschine). Fremdvergaben liefern Kosten je Stück und einmalig.
// Ohne Arbeitsplan gelten die einfachen Felder: Beträge für Rüsten/einmalig und je Stück (ruestBetrag, stueckBetrag), dazu
// aus älteren Kalkulationen noch Zeit × Satz (ruestMin, stueckMin, satzRuest, satzStueck).
//
// Fester Stückpreis (preisart 'fest'): ohne Kalkulation. Zeiten, Material, Rüstkosten und Fremdvergabe zählen nicht,
// Mess-, Sonder- und Expresskosten kommen als eigene Zeilen dazu. Bei Staffeln gilt je Stufe der eingegebene Preis
// (leer = der feste Stückpreis).
//
// Rabatt/Aufschlag je Bauteil (aufschlagProzent, negativ = Rabatt) gilt für alles Kalkulierte: Material, Fertigung (Rüsten
// und je Stück) und Fremdvergabe, auch wenn es als eigene Zeile ins Angebot geht. Mess-, Sonder- und Expresskosten sind
// eingegebene Preise und bleiben, wie sie sind; beim festen Stückpreis zählt er nicht.
// Fremdvergabe mit eigenen Kosten: Aufschlag in % auf den Lieferantenpreis je Stück (eigenProzent, z. B. Aufwand) und
// eigene einmalige Kosten (eigenEinmal, z. B. Fahrt), die im Stückpreis stecken (auf die Menge verteilt).

export const num = (v) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};

export const r2 = (v) => Math.round((num(v) + Number.EPSILON) * 100) / 100;

const alle = (p) => (Array.isArray(p.arbeitsgaenge) ? p.arbeitsgaenge : []);
const internAg = (p) => alle(p).filter((a) => a.typ === 'intern');
const fremdAg = (p) => alle(p).filter((a) => a.typ === 'fremd');

export const hatPlan = (p) => internAg(p).length > 0;
export const festerPreis = (p) => p.preisart === 'fest';

// Kosten eines internen Arbeitsgangs: je Spalte direkt in Euro oder Zeit × Satz
export const agRuest = (a) => (a.ruestDirekt ? num(a.ruestEuro) : (num(a.ruestMin) / 60) * num(a.satz));
export const agStueck = (a) => (a.stueckDirekt ? num(a.stueckEuro) : (num(a.stueckMin) / 60) * num(a.satz));

// Ohne Arbeitsplan: Betrag plus (ältere Kalkulation) Zeit × Satz
export const einfachRuest = (p) => num(p.ruestBetrag) + (num(p.ruestMin) / 60) * num(p.satzRuest);
export const einfachStueck = (p) => num(p.stueckBetrag) + (num(p.stueckMin) / 60) * num(p.satzStueck);

export const ruestKosten = (p) => (hatPlan(p)
  ? r2(internAg(p).reduce((s, a) => s + agRuest(a), 0))
  : r2(einfachRuest(p)));

export const stueckKosten = (p) => (hatPlan(p)
  ? r2(internAg(p).reduce((s, a) => s + agStueck(a), 0))
  : r2(einfachStueck(p)));

// Fremdvergabe: Kosten je Stück (zählen zu den Stückkosten), Lieferantenpreis plus eigener Aufschlag in %
export const fremdStueck = (a) => num(a.fremdProStk) * (1 + num(a.eigenProzent) / 100);
export const fremdProStueck = (p) => r2(fremdAg(p).reduce((s, a) => s + fremdStueck(a), 0));

// Rabatt/Aufschlag des Bauteils in % (nicht unter −100 %) und der Faktor dazu; beim festen Stückpreis 0
export const aufschlagProzent = (p) => (festerPreis(p) ? 0 : Math.max(-100, num(p.aufschlagProzent)));
const faktorVon = (p) => 1 + aufschlagProzent(p) / 100;

// Material je Stück: Gewicht × €/kg, oder ein fester Betrag je Stück (materialPreisArt 'stueck', z. B. Zuschnitt zum Festpreis, beigestellt = 0)
export const materialAusKg = (p) => r2(num(p.gewichtKg) * num(p.materialPreisKg));
export const materialProStueck = (p) => (p.materialPreisArt === 'stueck' ? r2(num(p.materialStueckFest)) : materialAusKg(p));

// Einmalige Zusatzkosten je Position (Reihenfolge = Reihenfolge im Angebot). Mit `textFeld` beschreibt der Benutzer die
// Kosten selbst; im Angebot steht „Art: Text“, leer gilt `vorgabe`. Gleiche Liste in kalkulation.py.
export const ZUSATZKOSTEN = [
  { key: 'einmal', feld: 'einmalkosten', label: 'Einmalkosten', textFeld: 'einmalkostenText', vorgabe: 'Entwicklungskosten' },
  { key: 'mess', feld: 'messkosten', label: 'Messkosten' },
  { key: 'sonder', feld: 'sonderkosten', label: 'Sonderkosten', textFeld: 'sonderkostenText', vorgabe: 'Sonderkosten' },
  { key: 'express', feld: 'expresskosten', label: 'Expresskosten' },
];
// Bezeichnung im Angebot: „Art: Beschreibung“, z. B. „Einmalkosten: Entwicklungskosten“; ohne eigene Beschreibung nur die Art.
export const zusatzText = (p, k) => {
  const text = (k.textFeld ? String(p[k.textFeld] ?? '').trim() : '') || k.vorgabe || k.label;
  return text === k.label ? k.label : `${k.label}: ${text}`;
};

function basis(p) {
  const out = {
    setup: ruestKosten(p),
    unit: r2(stueckKosten(p) + fremdProStueck(p)),
    mat: materialProStueck(p),
    pauschal: r2(p.pauschalMaterial),
  };
  for (const k of ZUSATZKOSTEN) out[k.key] = r2(p[k.feld]);
  return out;
}

// Einmalige Zusatzkosten. `eingerechnet`: wird durch die Menge geteilt und steckt im Stückpreis. k = Faktor aus
// Rabatt/Aufschlag (gilt für die Fremdvergabe, nicht für Einmal-, Mess-, Sonder- und Expresskosten).
function extras(p, b, k = 1) {
  const f = p.inStueckpreis || {};
  const liste = ZUSATZKOSTEN.map((z) => ({ key: z.key, label: zusatzText(p, z), betrag: b[z.key], eingerechnet: !!f[z.key] }));
  for (const a of fremdAg(p)) {
    if (num(a.fremdEinmal) > 0) {
      liste.push({ key: 'fremd-' + (a.id ?? a.name), label: `Fremdvergabe ${a.name || ''}`.trim(), betrag: r2(num(a.fremdEinmal) * k), eingerechnet: false });
    }
    if (num(a.eigenEinmal) > 0) {
      liste.push({ key: 'eigen-' + (a.id ?? a.name), label: `Eigene Kosten ${a.name || ''}`.trim(), betrag: r2(num(a.eigenEinmal) * k), eingerechnet: true });
    }
  }
  return liste;
}

// Kalkulierte Kosten mit Rabatt/Aufschlag (Mess-, Sonder- und Expresskosten bleiben)
const mitFaktor = (b, k) => ({ ...b, setup: b.setup * k, unit: b.unit * k, mat: b.mat * k, pauschal: b.pauschal * k });

function fixAufteilung(liste) {
  return {
    eingerechnet: liste.filter((x) => x.eingerechnet).reduce((s, x) => s + x.betrag, 0),
    einzeln: liste.filter((x) => !x.eingerechnet).reduce((s, x) => s + x.betrag, 0),
  };
}

export function gueltigeStufen(p) {
  return (p.staffel?.stufen || [])
    .map((s) => ({ menge: Math.floor(num(s.menge)), extra: num(s.extra), preis: num(s.preis) }))
    .filter((s) => s.menge > 0)
    .sort((a, b) => a.menge - b.menge);
}

// Stückpreis bei beliebiger Menge (Basis ohne Extra) – für die Preiskurve.
export function stueckpreisBei(p, menge) {
  const q = Math.max(1, num(menge));
  const k = faktorVon(p);
  const b = mitFaktor(basis(p), k);
  const fix = fixAufteilung(extras(p, b, k));
  return (b.setup + b.pauschal + fix.eingerechnet) / q + b.unit + b.mat;
}

export function berechne(p) {
  const q = Math.max(1, Math.floor(num(p.menge)) || 1);
  const roh = basis(p);
  const k = faktorVon(p);
  const b = mitFaktor(roh, k);
  const liste = extras(p, roh, k);
  const fix = fixAufteilung(liste);
  const f = p.inStueckpreis || {};
  const out = { menge: q, ...roh, stufen: [], zeilen: [], gesamt: 0, stueckpreis: 0 };
  const kostenZeilen = () => liste.filter((x) => !x.eingerechnet && x.betrag > 0).map((x) => ({ typ: 'kosten', label: x.label, menge: 1, betrag: x.betrag }));

  if (festerPreis(p)) {
    const preis = r2(p.festpreis);
    const zusatz = ZUSATZKOSTEN.map((z) => [zusatzText(p, z), b[z.key]])
      .filter(([, betrag]) => betrag > 0)
      .map(([label, betrag]) => ({ typ: 'kosten', label, menge: 1, betrag }));
    const einzeln = zusatz.reduce((s, z) => s + z.betrag, 0);
    if (p.staffel?.aktiv) {
      out.stufen = gueltigeStufen(p).map((s) => {
        const stueck = r2(s.preis > 0 ? s.preis : preis);
        return { menge: s.menge, extra: s.extra, stueckpreis: stueck, gesamt: r2(stueck * s.menge + einzeln) };
      });
      out.gesamt = out.stufen[0]?.gesamt ?? 0;
      out.stueckpreis = out.stufen[0]?.stueckpreis ?? 0;
      out.zeilen.push(...zusatz);
      return out;
    }
    out.zeilen.push({ typ: 'teil', label: p.name || 'Bauteil', menge: q, einzel: preis, betrag: r2(preis * q) }, ...zusatz);
    out.gesamt = r2(out.zeilen.reduce((s, z) => s + z.betrag, 0));
    out.stueckpreis = r2(out.gesamt / q);
    return out;
  }

  if (p.staffel?.aktiv) {
    out.stufen = gueltigeStufen(p).map((s) => {
      const stueck = r2((b.setup + b.pauschal + fix.eingerechnet) / s.menge + b.unit + b.mat + s.extra);
      return { menge: s.menge, extra: s.extra, stueckpreis: stueck, gesamt: r2(stueck * s.menge + fix.einzeln) };
    });
    const kleinste = out.stufen[0];
    out.gesamt = kleinste ? kleinste.gesamt : 0;
    out.stueckpreis = kleinste ? kleinste.stueckpreis : 0;
    out.zeilen.push(...kostenZeilen());
    return out;
  }

  const stueckAnteil =
    b.unit +
    b.mat +
    (p.pauschalAlsZeile ? 0 : b.pauschal / q) +
    (f.ruest ? b.setup / q : 0) +
    fix.eingerechnet / q;
  out.zeilen.push({ typ: 'teil', label: p.name || 'Bauteil', menge: q, einzel: r2(stueckAnteil), betrag: r2(stueckAnteil * q) });
  if (!f.ruest && b.setup > 0) out.zeilen.push({ typ: 'kosten', label: 'Rüstkosten', menge: 1, betrag: r2(b.setup) });
  if (p.pauschalAlsZeile && b.pauschal > 0) out.zeilen.push({ typ: 'kosten', label: 'Pauschal Material', menge: 1, betrag: r2(b.pauschal) });
  out.zeilen.push(...kostenZeilen());
  out.gesamt = r2(out.zeilen.reduce((s, z) => s + z.betrag, 0));
  out.stueckpreis = r2(out.gesamt / q);
  return out;
}

export const summe = (liste) => r2(liste.reduce((s, r) => s + r.gesamt, 0));

// Kalkulationstabelle der Workbench: Zeile für Zeile, je Spalte (Staffel oder Stückzahl) der Anteil am Stückpreis.
// Einmalige Kosten werden durch die Menge der Spalte geteilt, wenn sie im Stückpreis stecken, sonst stehen sie als
// eigene Zeile im Angebot (einzeln). Stückpreis und Gesamt kommen aus berechne(), damit alles zum Angebot passt.
// Liefert { spalten: [{ i, menge, extra, preis }], zeilen: { key: { je: [...], einzeln } }, selbstkosten: [...],
// stueckpreis: [...], einzeln: [...], gesamt: [...], haupt (Spalte, die für die Summe zählt) }.
export function kostenTabelle(p, ergebnis = berechne(p)) {
  const staffel = !!p.staffel?.aktiv;
  const fest = festerPreis(p);
  const f = p.inStueckpreis || {};
  const spalten = staffel
    ? (p.staffel.stufen || []).map((s, i) => ({ i, menge: Math.max(1, Math.floor(num(s.menge)) || 1), extra: num(s.extra), preis: num(s.preis) }))
    : [{ i: -1, menge: Math.max(1, Math.floor(num(p.menge)) || 1), extra: 0, preis: 0 }];
  const ruestIn = staffel || !!f.ruest;
  const pauschalIn = staffel || !p.pauschalAlsZeile;
  const zeile = (stueck, einmalig, imStueck) => ({ je: spalten.map((s) => stueck + (imStueck ? einmalig / s.menge : 0)), einzeln: imStueck ? 0 : einmalig });
  // Fremdvergabe: je Stück mit eigenem Aufschlag, eigene einmalige Kosten im Stückpreis, die des Lieferanten als eigene Zeile
  const fremdZeile = (a) => ({ je: spalten.map((s) => fremdStueck(a) + num(a.eigenEinmal) / s.menge), einzeln: num(a.fremdEinmal) });
  const zeilen = {};
  zeilen.material = zeile(materialProStueck(p), num(p.pauschalMaterial), pauschalIn);
  if (hatPlan(p)) {
    for (const a of alle(p)) {
      zeilen[`ag-${a.id}`] = a.typ === 'fremd' ? fremdZeile(a) : zeile(agStueck(a), agRuest(a), ruestIn);
    }
  } else {
    zeilen.fertigung = zeile(einfachStueck(p), einfachRuest(p), ruestIn);
    for (const a of fremdAg(p)) zeilen[`ag-${a.id}`] = fremdZeile(a);
  }
  for (const { key, feld } of ZUSATZKOSTEN) {
    zeilen[key] = fest ? zeile(0, num(p[feld]), false) : zeile(0, num(p[feld]), !!f[key]);
  }
  const werte = Object.values(zeilen);
  const selbstkosten = spalten.map((_s, k) => r2(werte.reduce((s, z) => s + z.je[k], 0)));
  // Rabatt/Aufschlag auf alles Kalkulierte (Material, Fertigung, Fremdvergabe), als eigene Zeile nach den Selbstkosten
  const prozent = aufschlagProzent(p);
  if (prozent) {
    const kalk = Object.entries(zeilen).filter(([key]) => key === 'material' || key === 'fertigung' || key.startsWith('ag-')).map(([, z]) => z);
    zeilen.aufschlag = {
      je: spalten.map((_s, k) => kalk.reduce((s, z) => s + z.je[k], 0) * (prozent / 100)),
      einzeln: kalk.reduce((s, z) => s + z.einzeln, 0) * (prozent / 100),
    };
  }
  const einzelnKalk = r2(Object.values(zeilen).reduce((s, z) => s + z.einzeln, 0));
  const einzelnFest = r2(ZUSATZKOSTEN.reduce((s, z) => s + num(p[z.feld]), 0));
  const stufe = (s) => ergebnis.stufen.find((x) => x.menge === s.menge && x.extra === s.extra);
  const teilZeile = ergebnis.zeilen.find((z) => z.typ === 'teil');
  const stueckpreis = spalten.map((s, k) => {
    if (staffel) return stufe(s)?.stueckpreis ?? r2(fest ? (s.preis || num(p.festpreis)) : selbstkosten[k] + (zeilen.aufschlag?.je[k] ?? 0) + s.extra);
    return teilZeile?.einzel ?? 0;
  });
  const einzeln = spalten.map(() => (fest ? einzelnFest : einzelnKalk));
  const gesamt = spalten.map((s, k) => (staffel ? stufe(s)?.gesamt ?? r2(stueckpreis[k] * s.menge + einzeln[k]) : ergebnis.gesamt));
  const kleinste = Math.min(...spalten.map((s) => s.menge));
  return { spalten, zeilen, selbstkosten, stueckpreis, einzeln, gesamt, haupt: spalten.findIndex((s) => s.menge === kleinste) };
}

// ------------------------------------------------------------------ Zielpreis: rückwärts kalkulieren
// Der Preis steht fest (Kunde nennt einen Zielpreis, Bestellung, fester Stückpreis). Gerechnet wird wie beim festen
// Stückpreis: Material, Pauschale und Fremdvergabe (je Stück und einmalig, auf die Menge verteilt) gehen vom Zielpreis ab,
// der Rest bleibt für die eigene Fertigung (Rüsten und je Stück). Mess-, Sonder- und Expresskosten kommen als eigene
// Zeilen ins Angebot und zählen hier nicht.

// Zielpreis je Stück für eine Spalte (Staffel `i`, ohne Staffeln -1): eigener Zielpreis der Staffel, sonst der des
// Bauteils, beim festen Stückpreis sonst dieser Preis
export function zielpreisVon(p, i = -1) {
  const s = i >= 0 ? p.staffel?.stufen?.[i] : null;
  const eigen = num(s?.ziel) || num(p.zielpreis);
  if (eigen > 0) return r2(eigen);
  if (festerPreis(p)) return r2(num(s?.preis) || num(p.festpreis));
  return 0;
}

// Stundensatz für die Umrechnung in Minuten: eingegeben (zielSatz), sonst der Satz des internen Arbeitsgangs mit der
// längsten Stückzeit, sonst der Satz der alten Kalkulation, sonst `vorgabe` (z. B. erste Maschine der Stammdaten)
export function zielSatzVon(p, vorgabe = 0) {
  if (num(p.zielSatz) > 0) return num(p.zielSatz);
  const ag = [...internAg(p)].filter((a) => num(a.satz) > 0).sort((a, b) => num(b.stueckMin) - num(a.stueckMin))[0];
  return num(ag?.satz) || num(p.satzStueck) || num(vorgabe);
}

// Fertigungszeit der Kalkulation in Minuten: { ruest (einmalig), stueck (je Stück) }. Interne Arbeitsgänge mit Betrag
// statt Zeit werden über ihren Satz umgerechnet (ohne Satz zählen sie nicht). Ohne Arbeitsplan die alten Zeitfelder.
export function fertigungsMinuten(p) {
  const min = (zeit, direkt, euro, satz) => (direkt ? (num(satz) > 0 ? (num(euro) / num(satz)) * 60 : 0) : num(zeit));
  if (!hatPlan(p)) return { ruest: num(p.ruestMin), stueck: num(p.stueckMin) };
  return internAg(p).reduce((s, a) => ({
    ruest: s.ruest + min(a.ruestMin, a.ruestDirekt, a.ruestEuro, a.satz),
    stueck: s.stueck + min(a.stueckMin, a.stueckDirekt, a.stueckEuro, a.satz),
  }), { ruest: 0, stueck: 0 });
}

// Eigene Fertigungszeit je Stück für eine Spalte (überschreibt die Kalkulation): Staffel `zielMin`, sonst die des Bauteils
export const zielMinVon = (p, i = -1) => num((i >= 0 ? p.staffel?.stufen?.[i] : null)?.zielMin) || num(p.zielMin);

const min1 = (v) => Math.round(num(v) * 10) / 10;

// Rückwärtsrechnung für eine Menge. Die Fertigungszeit kommt aus der Kalkulation (Rüsten auf die Menge verteilt), außer
// `minuten` ist angegeben. Liefert je Stück: ziel, material, fremd, bleibt (für die Fertigung), kalkMinuten, minuten,
// eigeneZeit, satz (Satz der Kalkulation = kalkulierte Fertigung / Zeit, ohne Zeiten `satz`), fertigung (Kosten der
// Fertigungszeit), ergebnis (bleibt − fertigung, null ohne Zeiten), gesamt, prozent (vom Zielpreis) und erzielterSatz
// (was „bleibt“ je Stunde Fertigung hergibt).
export function rueckwaerts(p, menge, ziel, { minuten = 0, satz = 0 } = {}) {
  const m = Math.max(1, Math.floor(num(menge)) || 1);
  const z = r2(ziel);
  const material = r2(materialProStueck(p) + num(p.pauschalMaterial) / m);
  const fremd = r2(fremdAg(p).reduce((s, a) => s + fremdStueck(a) + (num(a.fremdEinmal) + num(a.eigenEinmal)) / m, 0));
  const bleibt = r2(z - material - fremd);
  const ruest = ruestKosten(p);
  const stueck = stueckKosten(p);
  const kalkFertigung = r2(stueck + ruest / m);
  const fm = fertigungsMinuten(p);
  const minRoh = fm.stueck + fm.ruest / m;
  const kalkMinuten = min1(minRoh);
  // Satz aus den ungerundeten Kosten, damit 10 min bei 100 €/h auch 100 €/h ergeben (nicht 100,02)
  const kostenRoh = hatPlan(p) ? internAg(p).reduce((s, a) => s + agStueck(a) + agRuest(a) / m, 0) : einfachStueck(p) + einfachRuest(p) / m;
  const kalkSatz = minRoh > 0 ? r2((kostenRoh / minRoh) * 60) : num(satz);
  const eigeneZeit = num(minuten) > 0;
  const zeit = eigeneZeit ? min1(minuten) : kalkMinuten;
  const fertigung = eigeneZeit ? r2((zeit / 60) * kalkSatz) : kalkFertigung;
  const hatZeiten = fertigung > 0 || zeit > 0;
  const ergebnis = hatZeiten ? r2(bleibt - fertigung) : null;
  return {
    menge: m, ziel: z, material, fremd, bleibt, ruest, stueck, kalkFertigung, kalkMinuten, minuten: zeit, eigeneZeit,
    satz: kalkSatz, fertigung, hatZeiten, ergebnis,
    gesamt: ergebnis == null ? null : r2(ergebnis * m),
    prozent: ergebnis == null || !z ? null : Math.round((ergebnis / z) * 1000) / 10,
    erzielterSatz: zeit > 0 ? r2((bleibt / zeit) * 60) : null,
  };
}
