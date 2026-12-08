import { describe, it, expect } from 'vitest';
import { verschiebung, verschieben, unterschied, bereiche, textAbgleich, zusammenfuehren, ausgeblendet, alsZone, verbreitern, tinte } from './zeichnungsvergleich.js';

const B = 300;
const H = 200;
// Zeichnung: Rahmen, eine Linie, ein Kreis; zusatz = zusätzlicher Strich
function seite({ dx = 0, dy = 0, zusatz = false, ohneKreis = false } = {}) {
  const m = new Uint8Array(B * H);
  const p = (x, y) => { x += dx; y += dy; if (x >= 0 && y >= 0 && x < B && y < H) m[y * B + x] = 1; };
  for (let x = 10; x < 290; x++) { p(x, 10); p(x, 190); }
  for (let y = 10; y < 190; y++) { p(10, y); p(290, y); }
  for (let x = 40; x < 200; x++) p(x, 60);
  if (!ohneKreis) for (let a = 0; a < 360; a += 1) p(Math.round(220 + 20 * Math.cos(a / 57.3)), Math.round(120 + 20 * Math.sin(a / 57.3)));
  if (zusatz) for (let y = 100; y < 150; y++) p(80, y);
  return m;
}

describe('Zeichnungsvergleich', () => {
  it('findet die Verschiebung der alten Seite', () => {
    const alt = seite({ dx: -7, dy: 5 });
    const neu = seite();
    expect(verschiebung(alt, neu, B, H, { max: 30 })).toEqual({ dx: 7, dy: -5 });
  });

  it('gleiche Zeichnung, nur verschoben: kein Unterschied', () => {
    const alt = seite({ dx: 3, dy: -2 });
    const neu = seite();
    const v = verschiebung(alt, neu, B, H);
    const u = unterschied(verschieben(alt, B, H, v.dx, v.dy), neu, B, H, 1);
    expect(bereiche([u.entfallen, u.hinzu], B, H)).toEqual([]);
  });

  it('meldet neuen Strich grün und entfallenen Kreis rot als eigene Bereiche', () => {
    const alt = seite();
    const neu = seite({ zusatz: true, ohneKreis: true });
    const u = unterschied(alt, neu, B, H, 1);
    const k = bereiche([u.entfallen, u.hinzu], B, H);
    expect(k).toHaveLength(2);
    expect(k[0].x).toBeLessThanOrEqual(80); // Strich bei x = 80, y 100–150
    expect(k[0].y).toBeLessThanOrEqual(100);
    expect(k[1].x).toBeLessThanOrEqual(200); // Kreis um 220/120
    expect(k[1].x + k[1].b).toBeGreaterThanOrEqual(240);
  });

  it('verbreitert mit Rand', () => {
    const m = new Uint8Array(25);
    m[12] = 1;
    expect([...verbreitern(m, 5, 5, 1)].reduce((s, x) => s + x, 0)).toBe(9);
  });

  it('erkennt Strich auch in Farbe', () => {
    const rgba = new Uint8ClampedArray([255, 255, 255, 255, 200, 20, 20, 255, 0, 0, 0, 0]);
    expect([...tinte(rgba, 3, 1)]).toEqual([0, 1, 0]);
  });
});

describe('Textabgleich', () => {
  const t = (text, x, y) => ({ text, x, y, b: 30, h: 10 });
  it('Toleranz geändert, Nennmaß gleich', () => {
    const r = textAbgleich([t('13', 100, 50), t('±0,1', 125, 48), t('47', 100, 90)], [t('13', 100, 50), t('+0,04', 126, 47), t('47', 101, 90), t('B', 160, 48)]);
    expect(r).toEqual([
      expect.objectContaining({ art: 'geaendert', alt: '±0,1', neu: '+0,04' }),
      expect.objectContaining({ art: 'neu', neu: 'B' }),
    ]);
  });
  it('entfallener Text', () => {
    expect(textAbgleich([t('Ø6 H7', 10, 10)], [])).toEqual([expect.objectContaining({ art: 'entfallen', alt: 'Ø6 H7' })]);
  });
  it('Texte kommen zu ihrem Bereich, sonst eigener Bereich', () => {
    const k = [{ x: 90, y: 40, b: 80, h: 30, pixel: 50 }];
    const z = zusammenfuehren(k, [{ art: 'geaendert', alt: 'a', neu: 'b', x: 120, y: 45, b: 20, h: 10 }, { art: 'neu', neu: 'c', x: 5, y: 5, b: 10, h: 10 }]);
    expect(z).toHaveLength(2);
    expect(z.find((x) => x.pixel === 50).texte).toHaveLength(1);
  });
});

describe('Ausgeblendete Bereiche', () => {
  it('Schriftfeld unten rechts', () => {
    const zone = alsZone({ x: 700, y: 500, b: 300, h: 200 }, 1000, 700);
    expect(ausgeblendet({ x: 800, y: 600, b: 20, h: 20 }, [zone], 1000, 700)).toBe(true);
    expect(ausgeblendet({ x: 100, y: 100, b: 20, h: 20 }, [zone], 1000, 700)).toBe(false);
  });
});
