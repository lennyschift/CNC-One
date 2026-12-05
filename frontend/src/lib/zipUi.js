// Gewählte oder hineingezogene Dateien mit ausgepackten ZIPs (lib/zip.js); Hinweise kommen als Meldung.
import { dateienAuspacken, istZip } from './zip.js';
import { useUi } from '../stores/ui.js';

export async function mitZip(liste, nur = null) {
  const dateien = Array.from(liste ?? []);
  if (!dateien.some(istZip)) return dateien;
  const ui = useUi();
  try {
    const r = await dateienAuspacken(dateien, { nur });
    for (const h of r.hinweise) ui.toast(h, 'warn');
    const aus = r.dateien.filter((f) => f.ausZip).length;
    if (aus) ui.toast(`${aus} Datei${aus === 1 ? '' : 'en'} aus ZIP ausgepackt`, 'ok');
    return r.dateien;
  } catch (e) {
    ui.toast(`ZIP ließ sich nicht auspacken: ${e.message}`, 'warn');
    return dateien.filter((f) => !istZip(f));
  }
}
