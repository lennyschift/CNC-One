// Gleiches Bauteil in mehreren offenen Aufträgen (z. B. zwei Bestellungen desselben Kunden): wer das weiß, kann einmal
// rüsten und beide zusammen fertigen, Rohmaterial gemeinsam sägen, gemeinsam zum Lieferanten schicken.
// Quelle sind die Aufträge (offen oder in Fertigung, Position nicht entfallen, noch nicht ganz geliefert) und die
// Fertigungsbauteile, die noch nicht fertig sind (die sieht auch, wer keine Aufträge sehen darf).

const OFFEN = ['Offen', 'In Fertigung'];

// Map Bauteil-ID → [{ auftragId, key, bestellnr, bestellposition, menge, offen, gefertigt, termin, kunde, fbId, fbStatus }]
export function laufendeTeile(auftraege = [], fbs = []) {
  const m = new Map();
  const finden = (bauteilId, auftragId, key) => (m.get(bauteilId) ?? []).find((x) => x.auftragId === auftragId && x.key === key);
  const dazu = (bauteilId, e) => {
    if (!m.has(bauteilId)) m.set(bauteilId, []);
    m.get(bauteilId).push(e);
  };
  for (const a of auftraege) {
    if (!OFFEN.includes(a.status)) continue;
    for (const p of a.positionen ?? []) {
      const id = p.teil?.bauteilId;
      const offen = Math.max(0, (p.menge || 0) - (p.geliefert || 0));
      if (!id || p.entfallen || !offen) continue;
      dazu(id, {
        auftragId: a.id, key: p.key, bestellnr: a.kundenbestellnr || '', bestellposition: p.bestellposition || '', menge: p.menge || 0, offen,
        gefertigt: p.gefertigt || 0, termin: p.termin || '', kunde: a.kundeName || '', fbId: '', fbStatus: '',
      });
    }
  }
  for (const fb of fbs) {
    const id = fb.teil?.bauteilId;
    if (!id || fb.status === 'Fertig') continue;
    const da = finden(id, fb.auftragId, fb.auftragPosKey);
    if (da) { da.fbId = fb.id; da.fbStatus = fb.status; continue; }
    // ohne den Auftrag (keine Rechte oder schon geliefert): nur wenn die Fertigung noch läuft
    if (auftraege.some((a) => a.id === fb.auftragId)) continue;
    dazu(id, {
      auftragId: fb.auftragId, key: fb.auftragPosKey, bestellnr: '', bestellposition: '', menge: fb.menge || 0, offen: fb.menge || 0,
      gefertigt: 0, termin: fb.termin || '', kunde: fb.kundeName || '', fbId: fb.id, fbStatus: fb.status,
    });
  }
  for (const l of m.values()) l.sort((a, b) => (a.termin || '9999').localeCompare(b.termin || '9999') || a.auftragId.localeCompare(b.auftragId));
  return m;
}

// Die anderen Stellen, an denen dieses Bauteil gerade läuft (ohne die Position selbst)
export function anderswo(m, bauteilId, auftragId = '', key = '') {
  if (!bauteilId) return [];
  return (m.get(bauteilId) ?? []).filter((x) => !(x.auftragId === auftragId && (!key || x.key === key)));
}

// Bauteile, die in mehr als einer Position offen sind
export function mehrfach(m) {
  return new Map([...m.entries()].filter(([, l]) => l.length > 1));
}
