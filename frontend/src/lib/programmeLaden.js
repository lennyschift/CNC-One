// CNC-Programme eines Bauteils oder Fertigungsbauteils laden und ändern. Jede Änderung wirkt sofort am Server und bringt
// den neuen Stand aller Arbeitsgänge mit. `ziel` liefert { bauteil } oder { fb } (oder null), `beiStand` läuft danach.
import { reactive, ref, watch } from 'vue';
import { useEventListener } from '@vueuse/core';
import { call, hochladenAn } from '../data/api.js';
import { useUi } from '../stores/ui.js';
import { dateiFehler, ergebnisText } from './programme.js';

const API = 'cnc_one.api.programm.';

export function useProgramme(ziel, beiStand) {
  const ui = useUi();
  const stand = ref(null);
  const beschaeftigt = ref(''); // Arbeitsgang, an dem gerade etwas läuft
  let nr = 0;

  const kennung = () => JSON.stringify(ziel() ?? null);
  function setzen(neu) { stand.value = neu; beiStand?.(neu); }

  async function laden() {
    const z = ziel();
    const meine = ++nr;
    if (!z) { stand.value = null; return; }
    try {
      const s = await call(`${API}fuer`, z);
      if (meine === nr) setzen(s);
    } catch (e) { if (meine === nr) ui.toast(e.message, 'warn'); }
  }
  watch(kennung, () => { stand.value = null; laden(); }, { immediate: true });

  // Zurück im Fenster (z. B. aus Fusion, das gerade gesendet hat): neuen Stand holen, höchstens alle 5 Sekunden
  let zuletzt = 0;
  useEventListener(window, 'focus', () => {
    if (!stand.value || beschaeftigt.value || Date.now() - zuletzt < 5000) return;
    zuletzt = Date.now();
    laden();
  });

  // Antworten eines inzwischen verlassenen Bauteils verwerfen
  async function mit(agId, fn) {
    if (beschaeftigt.value) return null;
    const hier = kennung();
    beschaeftigt.value = agId || 'alle';
    try {
      const r = await fn();
      if (r?.stand && kennung() === hier) { nr++; setzen(r.stand); }
      return r;
    } catch (e) {
      ui.toast(e.message, 'warn');
      return null;
    } finally { beschaeftigt.value = ''; }
  }

  // Mehrere Dateien nacheinander (gleichzeitig würden sie sich bei der Versionsnummer in die Quere kommen)
  async function hochladen(agId, dateien, { ersetzt = '', bemerkung = '' } = {}) {
    const z = ziel();
    const liste = Array.from(dateien ?? []);
    if (!z || !liste.length) return;
    const fehler = liste.map((d) => dateiFehler(d, stand.value ?? {})).filter(Boolean);
    const gut = liste.filter((d) => !dateiFehler(d, stand.value ?? {}));
    await mit(agId, async () => {
      const fertig = [];
      let letzter = null;
      for (const d of gut) {
        try {
          letzter = await hochladenAn(`${API}hochladen`, d, { ...z, ag_id: agId, ersetzt, bemerkung });
          fertig.push(letzter.ergebnis);
        } catch (e) { fehler.push(e.message); }
      }
      if (fertig.length) ui.toast(ergebnisText(fertig), 'ok');
      return letzter;
    });
    for (const f of fehler) ui.toast(f, 'warn');
  }

  const aktion = (methode, args, text) => mit(args.ag_id, async () => {
    const r = await call(API + methode, args);
    if (text) ui.toast(typeof text === 'function' ? text(r) : text, 'ok');
    return r;
  });

  return reactive({
    stand, beschaeftigt, laden, hochladen,
    ag: (id) => stand.value?.ags?.[id] ?? null,
    entfernen: (p) => aktion('entfernen', { zuordnung: p.id }, `„${p.name}“ entfernt, bleibt im Verlauf`),
    artSetzen: (p, art) => aktion('art_setzen', { zuordnung: p.id, art }),
    geprueft: (p) => aktion('geprueft', { zuordnung: p.id }, `„${p.name}“ für diese Revision als geprüft vermerkt`),
    umhaengen: (p, agId) => aktion('umhaengen', { zuordnung: p.id, ag_id: agId }, `„${p.name}“ umgehängt`),
    versionVerwenden: (agId, v) => aktion('version_verwenden', { ...ziel(), ag_id: agId, programm: v.programm }, `„${v.name}“ Version ${v.version} gilt wieder`),
    ansBauteil: (agId) => aktion('ans_bauteil', { ...ziel(), ag_id: agId }, 'Am Bauteil gespeichert'),
    vomBauteil: (agId, vonAg = '') => aktion('vom_bauteil', { ...ziel(), ag_id: agId, von_ag: vonAg }, 'Vom Bauteil geholt'),
    verlauf: (agId) => call(`${API}verlauf`, { ...ziel(), ag_id: agId }),
  });
}
