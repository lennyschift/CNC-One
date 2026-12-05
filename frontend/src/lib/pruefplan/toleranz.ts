// Toleranzen nach ISO 2768-1 und ISO 286, Grenzen und i.O./n.i.O. für die Live-Anzeige.
// Gegenstück zu cnc_one/logic/pruefplan.py (maßgeblich für Bericht und Abschluss). Beide lesen dieselben Normwerte
// (normtabellen.json) und laufen gegen dieselben Testfälle (pruefplan_faelle.json).
// Verglichen wird in Millionstel Millimetern als ganze Zahlen (12,2 + 0,1 ist in Gleitkomma 12,299999…).
import NORM from '../../../../cnc_one/logic/normtabellen.json';

export type Klasse = 'f' | 'm' | 'c' | 'v';
export type Status = 'ok' | 'nok' | 'offen';
export type ToleranzArt = 'symmetrisch' | 'asymmetrisch' | 'allgemein' | 'passung' | 'keine';

export interface Merkmal {
  key?: string;
  art?: string;
  nenn?: number | null;
  nennText?: string;
  toleranz?: ToleranzArt;
  oben?: number | null;
  unten?: number | null;
  passung?: string;
  schenkel?: number | null;
  pruefung?: 'messen' | 'lehre';
  [k: string]: unknown;
}

export const ARTEN = ['Länge', 'Durchmesser', 'Radius', 'Fase', 'Winkel', 'Gewinde', 'Rauheit', 'Form/Lage', 'Sonstiges'];
export const KLASSEN: Klasse[] = ['f', 'm', 'c', 'v'];
export const KLASSE_TEXT: Record<Klasse, string> = { f: 'fein', m: 'mittel', c: 'grob', v: 'sehr grob' };
export const STATUS_TEXT: Record<Status, string> = { ok: 'i.O.', nok: 'n.i.O.', offen: 'offen' };
const ALLG_TABELLE: Record<string, 'laenge' | 'radius_fase' | 'winkel'> = {
  Länge: 'laenge', Durchmesser: 'laenge', Sonstiges: 'laenge', Radius: 'radius_fase', Fase: 'radius_fase', Winkel: 'winkel',
};

/* eslint-disable @typescript-eslint/no-explicit-any */
const N: any = NORM;

function bereich(bis: (number | null)[], groesse: number | null | undefined, ab = 0): number | null {
  if (groesse == null || groesse < ab || (groesse <= 0 && ab <= 0)) return null;
  for (let i = 0; i < bis.length; i++) if (bis[i] === null || groesse <= (bis[i] as number)) return i;
  return null;
}

const it = (grad: number, i: number): number | null => N.iso286.it[String(grad)]?.[i] ?? null;

function welleGrund(b: string, groesse: number, grad: number): [number | null, string | null] {
  const t = N.iso286.welle[b];
  if (!t) return [null, null];
  const i = bereich(t.bis ?? N.iso286.bis, groesse);
  if (i === null) return [null, null];
  let wert = t.werte[i];
  if (t.nur_it && !(t.nur_it[0] <= grad && grad <= t.nur_it[1])) wert = 0;
  return [wert, t.abmass];
}

/** [oben, unten] in µm für eine Passung (H7, js6, K7 …) oder null, wenn Klasse oder Größe nicht in der Tabelle sind. */
export function passungUm(groesseRoh: number | null | undefined, code: string | undefined): [number, number] | null {
  const r = passungRoh(groesseRoh, code);
  return r ? [r[0] + 0, r[1] + 0] : null; // + 0 macht aus -0 eine 0
}

function passungRoh(groesseRoh: number | null | undefined, code: string | undefined): [number, number] | null {
  const m = /^([A-Z]{1,2}|[a-z]{1,2})(\d{1,2})$/.exec((code ?? '').trim());
  if (!m || groesseRoh == null) return null;
  const b = m[1];
  const grad = Number(m[2]);
  const groesse = Math.abs(groesseRoh);
  const i = bereich(N.iso286.bis, groesse);
  const t = i !== null ? it(grad, i) : null;
  if (t === null || i === null) return null;
  if (b === 'js' || b === 'JS') return [t / 2, -t / 2];
  if (b === b.toLowerCase()) {
    const [g, art] = welleGrund(b, groesse, grad);
    if (g === null) return null;
    return art === 'oben' ? [g, g - t] : [g + t, g];
  }
  if (N.iso286.bohrung_gespiegelt.includes(b)) {
    const [g, art] = welleGrund(b.toLowerCase(), groesse, grad);
    if (g === null || art !== 'oben') return null;
    return [-g + t, -g];
  }
  const deltaBis = N.iso286.bohrung_delta[b];
  if (deltaBis === undefined) return null;
  let g: number | null;
  if (b === 'K') g = N.iso286.welle.k.werte[i];
  else {
    const [w, art] = welleGrund(b.toLowerCase(), groesse, grad);
    if (w === null || art !== 'unten') return null;
    g = w;
  }
  let oben: number;
  if (grad <= deltaBis) {
    const vorher = it(grad - 1, i);
    if (vorher === null) return null;
    oben = -(g as number) + (i === 0 ? 0 : t - vorher);
  } else if (['P', 'R', 'S'].includes(b)) oben = -(g as number);
  else return null;
  return [oben, oben - t];
}

export function passungMm(groesse: number | null | undefined, code: string | undefined): [number, number] | null {
  const um = passungUm(groesse, code);
  return um ? [um[0] / 1000, um[1] / 1000] : null;
}

/** Allgemeintoleranz ± (mm, beim Winkel Grad) oder null. */
export function allgemein(nenn: number | null | undefined, klasse: string, art = 'Länge', schenkel?: number | null): number | null {
  const tabelle = ALLG_TABELLE[art || 'Länge'];
  if (!tabelle || !KLASSEN.includes(klasse as Klasse) || nenn == null) return null;
  const t = N.iso2768[tabelle];
  if (tabelle === 'winkel') {
    const i = schenkel ? bereich(t.bis, Math.abs(schenkel)) : null;
    const w = i !== null ? t[klasse][i] : null;
    return w == null ? null : w / 60;
  }
  const i = bereich(t.bis, Math.abs(nenn), t.ab ?? 0);
  const w = i !== null ? t[klasse][i] : null;
  return w == null ? null : w / 1000;
}

const f = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

export function grenzen(m: Merkmal, klasse: string): [number, number] | null {
  const nenn = f(m.nenn);
  if (nenn === null || m.pruefung === 'lehre') return null;
  switch (m.toleranz ?? 'keine') {
    case 'symmetrisch': {
      const t = f(m.oben);
      return t === null ? null : [nenn - Math.abs(t), nenn + Math.abs(t)];
    }
    case 'asymmetrisch': {
      const o = f(m.oben);
      const u = f(m.unten);
      if (o === null && u === null) return null;
      return [nenn + Math.min(o ?? 0, u ?? 0), nenn + Math.max(o ?? 0, u ?? 0)];
    }
    case 'passung': {
      const p = passungMm(nenn, m.passung);
      return p ? [nenn + p[1], nenn + p[0]] : null;
    }
    case 'allgemein': {
      const t = allgemein(nenn, klasse, m.art, f(m.schenkel));
      return t === null ? null : [nenn - t, nenn + t];
    }
    default:
      return null;
  }
}

const q = (v: number) => Math.floor(v * 1_000_000 + 0.5);

export function status(m: Merkmal, klasse: string, wert?: number | null, gut?: string | null): Status {
  if (m.pruefung === 'lehre') return gut === 'i.O.' ? 'ok' : gut === 'n.i.O.' ? 'nok' : 'offen';
  const w = f(wert);
  const g = grenzen(m, klasse);
  if (w === null || g === null) return 'offen';
  return q(g[0]) <= q(w) && q(w) <= q(g[1]) ? 'ok' : 'nok';
}

export function gesamt(liste: Status[]): Status {
  if (liste.includes('nok')) return 'nok';
  return liste.length && liste.every((s) => s === 'ok') ? 'ok' : 'offen';
}

/** Strenge Zahl ('12,3', '-0.05'); '80.04.1', '1.234,5', '8O' sind ungültig (null). */
export function zahl(text: unknown): number | null {
  if (typeof text === 'number') return Number.isFinite(text) ? text : null;
  const s = String(text ?? '').trim().replace(/ /g, '');
  if (!/^[+-]?\d+(?:[.,]\d+)?$/.test(s)) return null;
  return Number(s.replace(',', '.'));
}

export function de(v: number | null | undefined, stellen = 4): string {
  if (v == null) return '';
  let s = v.toFixed(stellen).replace(/0+$/, '').replace(/\.$/, '');
  if (s === '-0' || s === '') s = '0';
  return s.replace('.', ',');
}

const vz = (v: number) => (v === 0 ? '0' : (v > 0 ? '+' : '') + de(v));

export function toleranzText(m: Merkmal, klasse: string): string {
  if (m.pruefung === 'lehre') return 'Lehre (gut/Ausschuss)';
  const nenn = f(m.nenn);
  const grad = m.art === 'Winkel' ? '°' : '';
  switch (m.toleranz ?? 'keine') {
    case 'symmetrisch': {
      const t = f(m.oben);
      return t === null ? '±' : `± ${de(Math.abs(t))}${grad}`;
    }
    case 'asymmetrisch':
      return `${vz(f(m.oben) ?? 0)} / ${vz(f(m.unten) ?? 0)}`;
    case 'passung': {
      const p = nenn !== null ? passungMm(nenn, m.passung) : null;
      const code = m.passung || '?';
      return p ? `${code} (${vz(p[0])} / ${vz(p[1])})` : `${code} (nicht in der Tabelle)`;
    }
    case 'allgemein': {
      const t = nenn !== null ? allgemein(nenn, klasse, m.art, f(m.schenkel)) : null;
      if (t === null) return `ISO 2768-${klasse} (keine Angabe)`;
      if (m.art === 'Winkel') {
        const min = Math.round(t * 60);
        return `± ${Math.floor(min / 60)}°${String(min % 60).padStart(2, '0')}' (ISO 2768-${klasse})`;
      }
      return `± ${de(t)} (ISO 2768-${klasse})`;
    }
    default:
      return '—';
  }
}

export function grenzenText(m: Merkmal, klasse: string): string {
  const g = grenzen(m, klasse);
  return g ? `${de(g[0])} … ${de(g[1])}` : '';
}

/** Warum ein Merkmal keine Grenzen hat (für den Hinweis in der Tabelle), sonst ''. */
export function fehltText(m: Merkmal, klasse: string): string {
  if (m.pruefung === 'lehre' || grenzen(m, klasse)) return '';
  if (f(m.nenn) === null) return 'Nennmaß fehlt';
  const t = m.toleranz ?? 'keine';
  if (t === 'keine') return 'ohne Toleranz – wird nicht bewertet';
  if (t === 'passung') return `Passung ${m.passung || '?'} nicht in der Tabelle – Toleranz von Hand eintragen`;
  if (t === 'allgemein' && m.art === 'Winkel' && !f(m.schenkel)) return 'Winkel: kürzeren Schenkel (mm) angeben';
  if (t === 'allgemein') return `für ${m.art || 'dieses Merkmal'} gibt es keine Allgemeintoleranz`;
  return 'Toleranz unvollständig';
}
