// Aus dem gelesenen Text (Erkennung des Übergabe-Werkzeugs) ein Prüfmerkmal machen, wie es Prüfplan und Server kennen.
import type { ParsedDimension } from './toleranceParser';
import { de, type Merkmal } from './toleranz';

export interface Vorschlag extends Merkmal {
  bezeichnung: string;
  nennText: string;
  einheit: string;
  anzahl?: number;
  referenz?: boolean;
  hinweise: string[];
}

function artVon(p: ParsedDimension): string {
  if (p.roughnessType) return 'Rauheit';
  if (p.chamferAngle !== undefined) return 'Fase';
  if (p.threadDesignation) return 'Gewinde';
  if (p.symbol === 'R') return 'Radius';
  if (p.unit === '°' || p.unit === 'deg') return 'Winkel';
  if (p.symbol === '⌀' || p.fitCode) return 'Durchmesser';
  return 'Länge';
}

/** Nennmaß-Text wie auf der Zeichnung: Ø20 H7, M8x1, 0,5x45°, R6, Ra 3,2. */
export function nennTextVon(m: { art?: string; nenn?: number | null; passung?: string; gewinde?: string; fasenwinkel?: number }): string {
  const n = de(m.nenn ?? null);
  if (m.art === 'Gewinde') return m.gewinde || (n ? `M${n}` : '');
  if (m.art === 'Rauheit') return n ? `Ra ${n}` : '';
  if (m.art === 'Fase') return n ? `${n}x${m.fasenwinkel ?? 45}°` : '';
  if (m.art === 'Radius') return n ? `R${n}` : '';
  if (m.art === 'Winkel') return n ? `${n}°` : '';
  const pre = m.art === 'Durchmesser' ? 'Ø' : '';
  return n ? `${pre}${n}${m.passung ? ` ${m.passung}` : ''}` : '';
}

export function vorschlagAus(p: ParsedDimension | null, roh: string): Vorschlag {
  if (!p) {
    return { art: 'Länge', bezeichnung: roh.trim(), nenn: null, nennText: '', toleranz: 'allgemein', einheit: 'mm', pruefung: 'messen', hinweise: roh ? ['Text nicht als Maß erkannt – bitte von Hand eintragen.'] : ['Kein Text im Rahmen (Grafik oder Scan) – bitte von Hand eintragen, der Ausschnitt zeigt die Stelle.'] };
  }
  const art = artVon(p);
  const hinweise: string[] = [];
  const v: Vorschlag = { art, bezeichnung: '', nenn: p.nominal, nennText: '', toleranz: 'allgemein', einheit: art === 'Winkel' ? '°' : p.unit === 'µm' ? 'µm' : 'mm', pruefung: 'messen', hinweise };
  if (p.fitCode) {
    v.toleranz = 'passung';
    v.passung = p.fitCode;
    if (p.tolerance.mode === 'none') hinweise.push(`Passung ${p.fitCode} ist nicht in der Normtabelle – Toleranz bitte von Hand eintragen.`);
  } else if (p.tolerance.mode === 'symmetric') {
    v.toleranz = 'symmetrisch';
    v.oben = p.tolerance.symmetric ?? 0;
  } else if (p.tolerance.mode === 'asymmetric') {
    v.toleranz = 'asymmetrisch';
    v.oben = p.tolerance.upper ?? 0;
    v.unten = p.tolerance.lower ?? 0;
  } else if (p.isReference) {
    v.toleranz = 'keine';
    v.referenz = true;
    hinweise.push('Hilfsmaß in Klammern – nach Zeichnungsregel ohne Toleranz, wird nicht bewertet.');
  } else if (p.threadDesignation) {
    v.toleranz = 'keine';
    v.pruefung = 'lehre';
    v.gewinde = p.threadDesignation;
    hinweise.push('Gewinde: Prüfung mit Gewindelehre (gut/Ausschuss).');
    if (p.threadDepth !== undefined || p.drillDepth !== undefined) {
      hinweise.push(`${p.threadDepth !== undefined ? `Gewindetiefe ${de(p.threadDepth)} mm` : ''}${p.threadDepth !== undefined && p.drillDepth !== undefined ? ', ' : ''}${p.drillDepth !== undefined ? `Kernlochtiefe ${de(p.drillDepth)} mm` : ''} – bei Bedarf als eigene Merkmale prüfen.`);
    }
  }
  if (p.symbolGeraten) hinweise.push('Unbekanntes Zeichen vor der Zahl als Ø gedeutet – bitte prüfen.');
  if (p.chamferAngle !== undefined) v.fasenwinkel = p.chamferAngle;
  if (art === 'Winkel' && v.toleranz === 'allgemein') hinweise.push('Winkel: für die Allgemeintoleranz die Länge des kürzeren Schenkels angeben.');
  if (p.quantity) {
    v.anzahl = p.quantity;
    hinweise.push(`${p.quantity}× auf der Zeichnung – je Stelle ein eigenes Merkmal oder einmal für alle.`);
  }
  v.nennText = nennTextVon(v);
  if (p.threadDesignation && (p.threadDepth !== undefined || p.drillDepth !== undefined)) {
    v.nennText = `${p.threadDesignation}${p.threadDepth !== undefined ? `×${de(p.threadDepth)}` : ''}${p.drillDepth !== undefined ? `/${de(p.drillDepth)}` : ''}`;
  }
  v.bezeichnung = art === 'Gewinde' ? `Gewinde ${v.nennText}` : art === 'Fase' ? `Fase ${v.nennText}` : art === 'Rauheit' ? `Rauheit ${p.roughnessType ?? 'Ra'}` : v.nennText;
  if (p.roughnessType) v.nennText = `${p.roughnessType} ${de(p.nominal)}`;
  if (p.quantity) v.bezeichnung += ` (${p.quantity}x)`;
  return v;
}
