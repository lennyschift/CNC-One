// Angaben zum Bauteil für die großen Ansichten (Zeichnung, 3D-Modell, eigenes Fenster): [{ label, wert }], nur was
// eingetragen ist. Bei Staffeln stehen alle Mengen da.
import { zahl } from './format.js';

const text = (x) => String(x ?? '').trim();

export function mengenText(teil) {
  const staffel = teil?.staffel?.aktiv ? (teil.staffel.stufen ?? []).map((s) => Number(s.menge)).filter((m) => m > 0) : [];
  const mengen = staffel.length ? [...new Set(staffel)] : [Number(teil?.menge)].filter((m) => m > 0);
  return mengen.length ? `${mengen.map((m) => zahl(m, 0)).join(' / ')} Stk` : '';
}

export function materialText(teil) {
  const zustand = text(teil?.roh?.zustand);
  const material = text(teil?.material);
  return [material, zustand && !material.toLowerCase().includes(zustand.toLowerCase()) ? zustand : '', text(teil?.roh?.anforderungen?.spezifikation)].filter(Boolean).join(' · ');
}

export function bauteilInfo(teil) {
  const nr = text(teil?.teilenummer);
  const rev = text(teil?.revision);
  return [
    { label: 'Teilenummer', wert: nr },
    { label: 'Zeichnungsnr.', wert: text(teil?.zeichnungsnr) },
    { label: 'Rev.', wert: rev },
    { label: 'Bezeichnung', wert: text(teil?.name) },
    { label: 'Stückzahl', wert: mengenText(teil) },
    { label: 'Material', wert: materialText(teil) },
  ].filter((x) => x.wert);
}
