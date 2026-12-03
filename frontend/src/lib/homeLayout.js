// Anordnung der Startseite (Home): Raster mit 12 Spalten, jedes Fenster belegt b Spalten und h Zeilen. Hier nur reine
// Funktionen (ohne Vue), damit sie testbar sind: Fenster einfügen, verschieben, Größe aus einem Zug mit der Maus.
import { FENSTER, VORSCHLAG } from '../data/homeFenster.js';

export const SPALTEN = 12;
export const ZEILE_PX = 84; // Höhe einer Rasterzeile
export const ABSTAND_PX = 16; // Abstand zwischen den Fenstern

const neueId = () => Math.random().toString(36).slice(2, 10);

/** Grenzen eines Fenstertyps (kleinste/größte Breite und Höhe). */
export function grenzen(typ) {
  const f = FENSTER[typ] ?? {};
  return { minB: f.minB ?? 3, minH: f.minH ?? 2, maxB: SPALTEN, maxH: f.maxH ?? 10 };
}

const klemmen = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

/** Größe auf die Grenzen des Typs bringen. */
export function passend(f) {
  const g = grenzen(f.typ);
  return { ...f, b: klemmen(Math.round(f.b || FENSTER[f.typ]?.b || 4), g.minB, g.maxB), h: klemmen(Math.round(f.h || FENSTER[f.typ]?.h || 3), g.minH, g.maxH) };
}

/** Vorschlag für die Rollen des Benutzers (wenn er noch nichts angepasst hat); Fenster ohne Recht fallen weg. */
export function vorschlag(rollen = [], preise = true) {
  const r = new Set(rollen);
  const art = r.has('CNC Admin') || r.has('System Manager') ? 'admin' : r.has('CNC Vertrieb') ? 'vertrieb' : r.has('CNC Buchhaltung') ? 'buchhaltung' : 'fertigung';
  return VORSCHLAG[art].filter((f) => preise || !FENSTER[f.typ]?.preise).map((f) => passend({ id: neueId(), opt: {}, ...f }));
}

/** Neues Fenster am Ende (oder nach `nachId`) mit der Standardgröße des Typs. */
export function einfuegen(layout, typ, nachId = null) {
  const f = passend({ id: neueId(), typ, b: FENSTER[typ]?.b, h: FENSTER[typ]?.h, opt: structuredClone(FENSTER[typ]?.opt ?? {}) });
  const i = nachId ? layout.findIndex((x) => x.id === nachId) : -1;
  return i < 0 ? [...layout, f] : [...layout.slice(0, i + 1), f, ...layout.slice(i + 1)];
}

/** Fenster `id` an die Stelle von `zielId` schieben (Ziehen und Ablegen). */
export function verschieben(layout, id, zielId) {
  const von = layout.findIndex((x) => x.id === id);
  const nach = layout.findIndex((x) => x.id === zielId);
  if (von < 0 || nach < 0 || von === nach) return layout;
  const neu = [...layout];
  const [f] = neu.splice(von, 1);
  neu.splice(nach, 0, f);
  return neu;
}

/** Fenster um `schritt` Plätze nach vorn/hinten (Tastatur, Knöpfe). */
export function versetzen(layout, id, schritt) {
  const i = layout.findIndex((x) => x.id === id);
  const j = klemmen(i + schritt, 0, layout.length - 1);
  if (i < 0 || i === j) return layout;
  return verschieben(layout, id, layout[j].id);
}

/** Neue Größe aus einem Zug am Griff: dx/dy in Pixeln, Spaltenbreite aus der Breite des Rasters. */
export function groesseAusZug(f, start, dx, dy, rasterBreite) {
  const spalte = (rasterBreite - (SPALTEN - 1) * ABSTAND_PX) / SPALTEN;
  return passend({ ...f, b: start.b + dx / (spalte + ABSTAND_PX), h: start.h + dy / (ZEILE_PX + ABSTAND_PX) });
}

/** Einstellungen eines Fensters ändern (z. B. welche Kennzahlen gezeigt werden). */
export function optSetzen(layout, id, opt) {
  return layout.map((x) => (x.id === id ? { ...x, opt: { ...x.opt, ...opt } } : x));
}
