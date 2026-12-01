import { defineStore } from 'pinia';
import { reactive } from 'vue';
import { call } from '../data/api.js';

// Wiederholteil-Zeichen: je Bauteil, ob es schon gefertigt oder schon kalkuliert wurde (api/historie.wiederholung).
// Viele Karten fragen gleichzeitig: die Anfragen eines Augenblicks werden zu einer gebündelt, Ergebnisse gemerkt
// (2 Minuten, dann frisch; nach einer Fertigmeldung o. Ä. reicht `vergessen`).
export const useWiederholung = defineStore('wiederholung', () => {
  const daten = reactive({}); // bauteil → { frueher, fertigungen, angebote }
  const geholt = new Map(); // bauteil → Zeitpunkt
  let warteschlange = new Set();
  let timer = null;

  function anfordern(bauteil) {
    if (!bauteil) return;
    const t = geholt.get(bauteil);
    if (t && Date.now() - t < 120000) return;
    geholt.set(bauteil, Date.now());
    warteschlange.add(bauteil);
    clearTimeout(timer);
    timer = setTimeout(holen, 30);
  }

  async function holen() {
    const ids = [...warteschlange];
    warteschlange = new Set();
    for (let i = 0; i < ids.length; i += 300) {
      try {
        Object.assign(daten, await call('cnc_one.api.historie.wiederholung', { bauteile: ids.slice(i, i + 300) }));
      } catch {
        for (const id of ids.slice(i, i + 300)) geholt.delete(id);
      }
    }
  }

  function vergessen(bauteil = null) {
    if (bauteil) geholt.delete(bauteil);
    else geholt.clear();
  }

  return { daten, anfordern, vergessen };
});

// Stand für ein Bauteil, ohne den Beleg, in dem es gerade gezeigt wird (sonst wäre jedes Teil „schon kalkuliert“).
// { art: 'gefertigt' | 'kalkuliert' | '', text } — gefertigt geht vor kalkuliert.
export function wiederholStand(d, { angebot = '', auftrag = '', fertigung = '', frueher = false } = {}) {
  if (!d && !frueher) return { art: '', text: '' };
  const fert = (d?.fertigungen ?? []).filter((f) => f.id !== fertigung && (!auftrag || f.auftrag !== auftrag) && (f.status === 'Fertig' || f.produziert > 0));
  const ang = (d?.angebote ?? []).filter((a) => a.id !== angebot);
  const datum = (iso) => (iso ? new Date(iso).toLocaleDateString('de-DE') : '');
  if (fert.length || d?.frueher || frueher) {
    const teile = [];
    if (fert.length) teile.push(`${fert.length}× gefertigt, zuletzt ${datum(fert[0].datum)} (${fert[0].auftrag || fert[0].id})`);
    if (d?.frueher || frueher) teile.push('schon vor CNC One gefertigt');
    if (ang.length) teile.push(`${ang.length} Angebot${ang.length === 1 ? '' : 'e'}`);
    return { art: 'gefertigt', text: `Wiederholteil: ${teile.join(' · ')}` };
  }
  if (ang.length) return { art: 'kalkuliert', text: `Schon kalkuliert: ${ang.length} Angebot${ang.length === 1 ? '' : 'e'}, zuletzt ${ang[0].id} vom ${datum(ang[0].datum)} (noch nie gefertigt)` };
  return { art: '', text: '' };
}
