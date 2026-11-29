import { describe, it, expect } from 'vitest';
import { fusionRohteil } from './fusion.js';

describe('fusionRohteil', () => {
  it('Quader in CAD-Achsen: Mitte und Maße', () => {
    const r = fusionRohteil({ art: 'Quader', min: [-1, 0, 0], max: [51, 40, 22] }, 'Quader 52 × 40 × 22');
    expect(r).toEqual({ art: 'Quader', mitte: [25, 20, 11], richtungX: [1, 0, 0], richtungY: [0, 1, 0], masse: [52, 40, 22], text: 'Quader 52 × 40 × 22' });
  });

  it('gedrehter Quader: Mitte zurück in CAD-Koordinaten', () => {
    const B = [[0, 1, 0], [-1, 0, 0], [0, 0, 1]];
    const r = fusionRohteil({ art: 'Quader', min: [0, 0, 0], max: [10, 20, 4], achsen: B });
    expect(r.mitte).toEqual([-10, 5, 2]);
    expect(r.richtungX).toEqual([0, 1, 0]);
    expect(r.masse).toEqual([10, 20, 4]);
  });

  it('Rundmaterial: Achse von Ende zu Ende', () => {
    const r = fusionRohteil({ art: 'Rund', achse: [0, 0, 2], mitte: [5, 5, 30], durchmesser: 50, laenge: 60 });
    expect(r).toEqual({ art: 'Rund', von: [5, 5, 0], bis: [5, 5, 60], durchmesser: 50, text: '' });
  });

  it('ohne Rohteil nichts', () => {
    expect(fusionRohteil(null)).toBeNull();
  });
});
