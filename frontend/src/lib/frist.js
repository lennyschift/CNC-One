// Wie viel Zeit bis zur Angebotsfrist bleibt: Text und Farbe für Workbench und Angebotsliste.
const TAG = 86400000;

export function tageBis(iso, heute = new Date()) {
  if (!iso) return null;
  const ziel = new Date(`${iso.slice(0, 10)}T00:00:00`);
  const jetzt = new Date(heute.getFullYear(), heute.getMonth(), heute.getDate());
  return Math.round((ziel - jetzt) / TAG);
}

// { tage, text, klasse } oder null ohne Frist
export function fristStand(iso, heute = new Date()) {
  const t = tageBis(iso, heute);
  if (t === null || Number.isNaN(t)) return null;
  if (t < 0) return { tage: t, text: `seit ${-t} Tag${t === -1 ? '' : 'en'} abgelaufen`, klasse: 'text-accent' };
  if (t === 0) return { tage: t, text: 'heute fällig', klasse: 'text-accent' };
  if (t === 1) return { tage: t, text: 'morgen fällig', klasse: 'text-warn' };
  if (t <= 3) return { tage: t, text: `noch ${t} Tage`, klasse: 'text-warn' };
  return { tage: t, text: `noch ${t} Tage`, klasse: 'text-mute' };
}
