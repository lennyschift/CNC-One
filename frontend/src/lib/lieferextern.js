// Lieferscheine an Lieferanten: Vorschläge aus api/lieferschein_extern.vorschlaege für Dialog und Liste aufbereiten.

// Womit der Dialog startet. Aus der Fertigung (agId, evtl. sendungId) ist genau dieser Arbeitsgang gewählt, auch wenn noch nichts
// versandbereit ist; sonst alles Versandbereite des Lieferanten. Ohne Lieferant gilt der erste mit versandbereiter Ware.
// → { lieferant, liste: [{ ...zeile, aktiv, fest }] }
export function vorauswahl(zeilen, { fertigungId = '', agId = '', sendungId = '', lieferant = '' } = {}) {
  const gemeint = (z) => !!agId && z.fertigungId === fertigungId && z.agId === agId && (!sendungId || z.sendungId === sendungId);
  const erste = zeilen.find(gemeint);
  const wer = lieferant || erste?.lieferant || (agId ? '' : (zeilen.find((z) => z.lieferant && z.bereit > 0) ?? zeilen.find((z) => z.lieferant))?.lieferant ?? '');
  return { lieferant: wer, liste: zeilen.map((z) => ({ ...z, fest: gemeint(z), aktiv: agId ? gemeint(z) : !!wer && z.lieferant === wer && z.bereit > 0 })) };
}

// Vorschläge je Lieferant für die Lieferscheinliste, zuerst mit versandbereiter Ware
// → [{ lieferant, zeilen, bereit (Stück), positionen (versandbereite) }]
export function jeLieferant(zeilen) {
  const m = new Map();
  for (const z of zeilen) {
    if (!m.has(z.lieferant)) m.set(z.lieferant, { lieferant: z.lieferant, zeilen: [], bereit: 0, positionen: 0 });
    const g = m.get(z.lieferant);
    g.zeilen.push(z);
    g.bereit += z.bereit;
    if (z.bereit > 0) g.positionen += 1;
  }
  return [...m.values()].sort((a, b) => (b.bereit > 0) - (a.bereit > 0) || a.lieferant.localeCompare(b.lieferant));
}
