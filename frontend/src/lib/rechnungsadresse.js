// Rechnungsadresse eines Kunden wie auf dem Server (api/rechnung.py): erst die Standardadresse für Rechnungen, sonst die erste
// passende, sonst irgendeine.
export function rechnungsadresse(kunde) {
  const alle = kunde?.adressen ?? [];
  const passend = alle.filter((a) => ['Rechnung', 'Rechnung und Lieferung'].includes(a.typ));
  return passend.find((a) => a.standard) ?? passend[0] ?? alle[0] ?? null;
}

// Was an der Rechnungsadresse fehlt. Ohne PLZ und Ort entsteht keine E-Rechnung.
export function fehltAnAdresse(kunde) {
  const a = rechnungsadresse(kunde);
  return [['PLZ', a?.plz], ['Ort', a?.ort], ['Straße', a?.strasse]].filter(([, w]) => !(w ?? '').trim()).map(([n]) => n);
}

export const ohneERechnung = (kunde) => fehltAnAdresse(kunde).some((x) => x !== 'Straße');
