// Kein Auftrag: Absagegrund je Angebot (mit Abweichung je Position) und die Auswertung je Grund für die Angebotsliste.
// Wert = Nettowert der Position (kleinste Staffel, wie in der Angebotssumme). Ohne Vue, testbar.

export const OHNE_GRUND = 'ohne Grund';

/** Grund einer Position: abweichender Grund der Position, sonst der des Angebots. */
export function positionsGrund(angebot, key) {
  const ab = angebot?.absage;
  if (!ab) return '';
  return ab.positionen?.[key]?.text || ab.text || OHNE_GRUND;
}

/** Hat das Angebot Positionen mit anderem Grund als dem des Angebots? */
export const abweichend = (angebot) => Object.keys(angebot?.absage?.positionen ?? {}).length > 0;

/** Zeitraum für die Auswertung: { von, bis } als JJJJ-MM-TT oder leer (= offen). */
export function zeitraum(art, heute = new Date()) {
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  if (art === 'jahr') return { von: `${heute.getFullYear()}-01-01`, bis: '' };
  if (art === 'vorjahr') return { von: `${heute.getFullYear() - 1}-01-01`, bis: `${heute.getFullYear() - 1}-12-31` };
  if (art === '12m') { const d = new Date(heute); d.setFullYear(d.getFullYear() - 1); d.setDate(d.getDate() + 1); return { von: iso(d), bis: '' }; }
  if (art === '90t') { const d = new Date(heute); d.setDate(d.getDate() - 89); return { von: iso(d), bis: '' }; }
  return { von: '', bis: '' };
}

const imZeitraum = (am, { von, bis }) => {
  const tag = (am || '').slice(0, 10);
  if (!von && !bis) return true;
  if (!tag) return false;
  return (!von || tag >= von) && (!bis || tag <= bis);
};

/**
 * Auswertung der abgelehnten Angebote je Grund: [{ grund, angebote, positionen, wert, anteil }], nach Wert absteigend,
 * dazu Summen. Ein Angebot mit abweichenden Positionen zählt bei jedem seiner Gründe (angebote), der Wert wird je
 * Position aufgeteilt. Ersetzte Fassungen zählen nicht.
 */
export function auswertung(angebote, raum = { von: '', bis: '' }) {
  const je = new Map();
  let wert = 0;
  let anzahl = 0;
  for (const a of angebote) {
    if (a.status !== 'Abgelehnt' || !imZeitraum(a.absage?.am || a.versandt, raum)) continue;
    anzahl += 1;
    const gesehen = new Set();
    const pos = a.positionen?.length ? a.positionen : [{ key: '', ergebnis: { gesamt: a.netto } }];
    for (const p of pos) {
      const g = positionsGrund(a, p.key) || OHNE_GRUND;
      const w = Number(p.ergebnis?.gesamt) || 0;
      const z = je.get(g) ?? { grund: g, angebote: 0, positionen: 0, wert: 0 };
      if (!gesehen.has(g)) { z.angebote += 1; gesehen.add(g); }
      z.positionen += 1;
      z.wert += w;
      wert += w;
      je.set(g, z);
    }
  }
  const zeilen = [...je.values()]
    .map((z) => ({ ...z, wert: Math.round(z.wert * 100) / 100, anteil: wert > 0 ? z.wert / wert : 0 }))
    .sort((a, b) => b.wert - a.wert || b.angebote - a.angebote || a.grund.localeCompare(b.grund));
  return { zeilen, anzahl, wert: Math.round(wert * 100) / 100 };
}
