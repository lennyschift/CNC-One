import { describe, it, expect } from 'vitest';
import { verkleinerungsStufen } from './verkleinern';

describe('Vorschau scharf verkleinern', () => {
  it('halbiert, solange die Hälfte noch mindestens so breit ist wie das Ziel', () => {
    // A3 quer bei 450 DPI (7441 px) auf 1400 px Bildschirmbreite: zwei Halbierungen, der Rest (< Faktor 2) in einem Schritt
    expect(verkleinerungsStufen(7441, 1400)).toEqual([3721, 1861]);
    expect(verkleinerungsStufen(2000, 1000)).toEqual([1000]);
    expect(verkleinerungsStufen(1900, 1000)).toEqual([]); // weniger als Faktor 2: direkt
    expect(verkleinerungsStufen(800, 1000)).toEqual([]); // nichts zu verkleinern
    expect(verkleinerungsStufen(5000, 0)).toEqual([]);
  });

  it('kein Schritt verkleinert um mehr als Faktor 2', () => {
    for (const [w, z] of [[7441, 900], [10000, 333], [4961, 1240]]) {
      const stufen = [w, ...verkleinerungsStufen(w, z), z];
      for (let i = 1; i < stufen.length; i++) expect(stufen[i - 1] / stufen[i]).toBeLessThanOrEqual(2.0005);
    }
  });
});
