// Rohteil aus dem 3D-Viewer für Fusion aufbereiten (CAD-Koordinaten in mm, wie im STEP-Modell):
// Quader → Mitte, zwei Kantenrichtungen und Maße; Rundmaterial → Anfangs- und Endpunkt der Achse und Durchmesser.
// Das Add-in legt daraus in Fusion eine eigene Komponente „Rohteil …“ an, deckungsgleich mit dem Modell.

const r3 = (v) => v.map((x) => Math.round(x * 1000) / 1000);

export function fusionRohteil(r, text = '') {
  if (!r) return null;
  if (r.art === 'Quader') {
    const B = r.achsen ?? [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
    const c = [0, 1, 2].map((i) => (r.min[i] + r.max[i]) / 2);
    const mitte = [0, 1, 2].map((k) => c[0] * B[0][k] + c[1] * B[1][k] + c[2] * B[2][k]);
    const masse = [0, 1, 2].map((i) => r.max[i] - r.min[i]);
    return { art: 'Quader', mitte: r3(mitte), richtungX: r3(B[0]), richtungY: r3(B[1]), masse: r3(masse), text };
  }
  const l = Math.hypot(...r.achse) || 1;
  const a = r.achse.map((x) => x / l);
  const p = (s) => r.mitte.map((m, k) => m + (a[k] * s * r.laenge) / 2);
  return { art: 'Rund', von: r3(p(-1)), bis: r3(p(1)), durchmesser: Math.round(r.durchmesser * 1000) / 1000, text };
}
