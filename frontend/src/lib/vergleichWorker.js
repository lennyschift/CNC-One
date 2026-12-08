// Web-Worker: zwei STEP-Dateien fein vernetzen und geometrisch vergleichen (lib/modellvergleich.js). Fein heißt: absolute
// Sehnenabweichung 0,001 mm, damit 0,01 mm Änderung sicher auffällt. Sehr große Modelle werden gröber vernetzt (die
// erreichte Genauigkeit steht im Ergebnis). Zurück kommen das Ergebnis und die Netze für die Anzeige.
import occtimportjs from 'occt-import-js';
import wasmUrl from 'occt-import-js/dist/occt-import-js.wasm?url';
import { aufbereiten, modelleVergleichen } from './modellvergleich.js';

let occt = null;
const MAX_DREIECKE = 2.5e6;

function lesen(buffer, genauigkeit) {
  const r = occt.ReadStepFile(new Uint8Array(buffer), { linearUnit: 'millimeter', linearDeflectionType: 'absolute_value', linearDeflection: genauigkeit, angularDeflection: 0.05 });
  if (!r?.success || !r.meshes?.length) throw new Error('Die STEP-Datei ließ sich nicht lesen oder enthält keine Geometrie.');
  return r.meshes.map((m) => ({
    position: Float32Array.from(m.attributes.position.array),
    index: Uint32Array.from(m.index.array),
    flaechen: (m.brep_faces ?? []).map((f) => [f.first, f.last]),
  }));
}
const dreiecke = (netze) => netze.reduce((s, n) => s + n.index.length / 3, 0);

self.onmessage = async (e) => {
  const { alt, neu } = e.data;
  try {
    occt ??= await occtimportjs({ locateFile: () => wasmUrl });
    let genauigkeit = 0.001;
    let a = lesen(alt, genauigkeit);
    let n = lesen(neu, genauigkeit);
    while (dreiecke(a) + dreiecke(n) > MAX_DREIECKE && genauigkeit < 0.01) {
      genauigkeit *= 2.5;
      a = lesen(alt, genauigkeit);
      n = lesen(neu, genauigkeit);
    }
    self.postMessage({ stand: 'vergleicht' });
    // Toleranz: dreifache Vernetzungsgenauigkeit (Rauschen), mindestens 0,003 mm
    const ergebnis = modelleVergleichen(aufbereiten(a), aufbereiten(n), { toleranz: Math.max(0.003, genauigkeit * 3), genauigkeit });
    const transfer = [...a, ...n].flatMap((x) => [x.position.buffer, x.index.buffer]);
    self.postMessage({ ergebnis, netze: { alt: a, neu: n } }, transfer);
  } catch (err) {
    self.postMessage({ fehler: String(err?.message || err) });
  }
};
