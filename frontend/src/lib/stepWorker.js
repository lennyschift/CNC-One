// Web-Worker: liest STEP-Dateien mit occt-import-js (OpenCascade als WebAssembly) und liefert Dreiecksnetze für die 3D-Ansicht.
// Läuft im Hintergrund, damit die Oberfläche beim Lesen großer Modelle nicht stockt. Das WASM-Modul wird einmal geladen.
import occtimportjs from 'occt-import-js';
import wasmUrl from 'occt-import-js/dist/occt-import-js.wasm?url';
import { normalenAusDrehachsen, geteilteFlaechenZusammenfassen, drehachsen } from './messen.js';
import { stepGeometrie } from './stepGeometrie.js';

let occt = null;

self.onmessage = async (e) => {
  const { id, buffer } = e.data;
  try {
    occt ??= await occtimportjs({ locateFile: () => wasmUrl });
    const r = occt.ReadStepFile(new Uint8Array(buffer), { linearDeflectionType: 'bounding_box_ratio', linearDeflection: 0.0008, angularDeflection: 0.3 });
    if (!r?.success || !r.meshes?.length) throw new Error('Die STEP-Datei ließ sich nicht lesen oder enthält keine Geometrie.');
    const netze = r.meshes.map((m) => ({
      name: m.name || '',
      farbe: m.color ?? null,
      position: Float32Array.from(m.attributes.position.array),
      normal: m.attributes.normal ? Float32Array.from(m.attributes.normal.array) : null,
      index: Uint32Array.from(m.index.array),
      flaechen: (m.brep_faces ?? []).map((f) => [f.first, f.last]), // CAD-Flächen als Bereiche von Dreiecken
    }));
    // exakte Normalen an Drehflächen (kleine Rundungen sind im Netz sonst streifig und nicht messbar)
    let achsen = [];
    try { achsen = drehachsen(netze); normalenAusDrehachsen(netze, achsen); } catch { /* Darstellung geht auch mit den Netznormalen */ }
    // als Halbschalen gespeicherte Zylinder, Rundungen und Fasen wieder zu einer Fläche (wie in Fusion)
    try { geteilteFlaechenZusammenfassen(netze, achsen); } catch { /* dann bleiben die Flächen geteilt */ }
    // exakte CAD-Geometrie aus dem Text der Datei (Drehkontur); sehr große Baugruppen ohne
    try { if (buffer.byteLength < 30e6) netze[0].cad = stepGeometrie(new TextDecoder('latin1').decode(buffer)); } catch { /* dann aus dem Netz */ }
    const transfer = netze.flatMap((n) => [n.position.buffer, n.index.buffer, ...(n.normal ? [n.normal.buffer] : [])]);
    self.postMessage({ id, netze }, transfer);
  } catch (err) {
    self.postMessage({ id, fehler: String(err?.message || err) });
  }
};
