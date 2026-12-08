import { describe, it, expect } from 'vitest';
import { aufbereiten, modelleVergleichen, volumen } from './modellvergleich.js';

// Quader als Netz wie aus occt-import-js: 6 CAD-Flächen mit je 2 Dreiecken, feiner unterteilt (n × n je Fläche)
function quader(l, b, h, [ox, oy, oz] = [0, 0, 0], n = 4) {
  const position = [];
  const index = [];
  const flaechen = [];
  const seite = (p0, u, v, umdrehen = false) => {
    const start = index.length / 3;
    const basis = position.length / 3;
    for (let j = 0; j <= n; j++) for (let i = 0; i <= n; i++) position.push(...[0, 1, 2].map((k) => p0[k] + (u[k] * i) / n + (v[k] * j) / n));
    for (let j = 0; j < n; j++) {
      for (let i = 0; i < n; i++) {
        const a = basis + j * (n + 1) + i;
        if (umdrehen) index.push(a, a + n + 2, a + 1, a, a + n + 1, a + n + 2);
        else index.push(a, a + 1, a + n + 2, a, a + n + 2, a + n + 1);
      }
    }
    flaechen.push([start, index.length / 3 - 1]);
  };
  const o = [ox, oy, oz];
  const p = (x, y, z) => [o[0] + x, o[1] + y, o[2] + z];
  // Dreiecke nach außen gerichtet wie im CAD
  seite(p(0, 0, 0), [l, 0, 0], [0, b, 0], true); // unten
  seite(p(0, 0, h), [l, 0, 0], [0, b, 0]); // oben
  seite(p(0, 0, 0), [l, 0, 0], [0, 0, h]); // vorn
  seite(p(0, b, 0), [l, 0, 0], [0, 0, h], true); // hinten
  seite(p(0, 0, 0), [0, b, 0], [0, 0, h], true); // links
  seite(p(l, 0, 0), [0, b, 0], [0, 0, h]); // rechts
  return [{ position: Float32Array.from(position), index: Uint32Array.from(index), flaechen }];
}

describe('Modellvergleich', () => {
  it('gleiches Modell ist identisch', () => {
    const r = modelleVergleichen(aufbereiten(quader(40, 20, 10)), aufbereiten(quader(40, 20, 10)));
    expect(r.identisch).toBe(true);
    expect(r.maxAbweichung).toBe(0);
    expect(r.geaendert.neu).toEqual([]);
  });

  it('erkennt 0,01 mm Höhenänderung an der oberen Fläche', () => {
    const r = modelleVergleichen(aufbereiten(quader(40, 20, 10)), aufbereiten(quader(40, 20, 10.01)));
    expect(r.identisch).toBe(false);
    expect(r.maxAbweichung).toBeCloseTo(0.01, 3);
    expect(r.geaendert.neu[0]).toMatchObject({ nr: 1, rand: false }); // „oben“ ganz, die Seiten nur am Rand
    expect(r.geaendert.neu.filter((f) => f.nr !== 1).every((f) => f.rand)).toBe(true);
    expect(r.geaendert.neu.every((f) => f.nr !== 0)).toBe(true); // die untere Fläche ist unverändert
  });

  it('nur verschoben (anderer Nullpunkt) zählt als identisch, mit Hinweis', () => {
    const r = modelleVergleichen(aufbereiten(quader(40, 20, 10)), aufbereiten(quader(40, 20, 10, [5, 0, 0])));
    expect(r.identisch).toBe(true);
    expect(r.verschoben).toEqual([5, 0, 0]);
  });

  it('Volumen eines Quaders', () => {
    expect(volumen(aufbereiten(quader(40, 20, 10)).dreiecke)).toBeCloseTo(8000, 3);
  });
});
