import { describe, expect, it } from 'vitest';
import F from '../../../../cnc_one/logic/pruefplan_faelle.json';
import { allgemein, gesamt, passungUm, status, toleranzText, zahl, fehltText } from './toleranz';
import { parseDimensionText } from './toleranceParser';
import { vorschlagAus } from './merkmal';
import { freieStelle } from './platzierung';

/* eslint-disable @typescript-eslint/no-explicit-any */
const faelle: any = F;

describe('gemeinsame Testfälle mit dem Server', () => {
  it('Passungen nach ISO 286', () => {
    for (const [g, c, o, u] of faelle.passung) expect(passungUm(g, c), `${g} ${c}`).toEqual([o, u]);
    for (const [g, c] of faelle.keine_passung) expect(passungUm(g, c), `${g} ${c}`).toBeNull();
  });
  it('Allgemeintoleranzen nach ISO 2768-1', () => {
    for (const [n, k, a, s, e] of faelle.allgemein) {
      const r = allgemein(n, k, a, s);
      if (e === null) expect(r, `${n} ${k} ${a}`).toBeNull();
      else expect(r, `${n} ${k} ${a}`).toBeCloseTo(e, 12);
    }
  });
  it('i.O./n.i.O. genau auf der Grenze', () => {
    for (const [m, k, w, e] of faelle.status) expect(status(m, k, w), JSON.stringify([m, w])).toBe(e);
    for (const [g, e] of faelle.lehre) expect(status({ pruefung: 'lehre' }, 'm', null, g)).toBe(e);
  });
  it('strenge Zahlen', () => {
    for (const [t, e] of faelle.zahl) expect(zahl(t), t).toBe(e);
  });
});

describe('Anzeige und Hinweise', () => {
  it('gesamt ist der schlechteste Stand', () => {
    expect(gesamt(['ok', 'nok', 'offen'])).toBe('nok');
    expect(gesamt(['ok', 'offen'])).toBe('offen');
    expect(gesamt(['ok', 'ok'])).toBe('ok');
    expect(gesamt([])).toBe('offen');
  });
  it('Toleranz als Text', () => {
    expect(toleranzText({ nenn: 20, toleranz: 'passung', passung: 'H7' }, 'm')).toBe('H7 (+0,021 / 0)');
    expect(toleranzText({ nenn: 6, art: 'Radius', toleranz: 'allgemein' }, 'm')).toBe('± 0,5 (ISO 2768-m)');
    expect(toleranzText({ nenn: 45, art: 'Winkel', toleranz: 'allgemein', schenkel: 30 }, 'm')).toBe("± 0°30' (ISO 2768-m)");
    expect(toleranzText({ nenn: 7, toleranz: 'asymmetrisch', oben: 0.1, unten: 0 }, 'm')).toBe('+0,1 / 0');
    expect(toleranzText({ pruefung: 'lehre' }, 'm')).toBe('Lehre (gut/Ausschuss)');
  });
  it('sagt, warum nicht bewertet wird', () => {
    expect(fehltText({ nenn: 45, art: 'Winkel', toleranz: 'allgemein' }, 'm')).toMatch(/Schenkel/);
    expect(fehltText({ nenn: 20, toleranz: 'passung', passung: 'X9' }, 'm')).toMatch(/nicht in der Tabelle/);
    expect(fehltText({ nenn: 20, toleranz: 'passung', passung: 'H7' }, 'm')).toBe('');
  });
});

describe('Vorschlag aus dem gelesenen Text', () => {
  const v = (t: string) => vorschlagAus(parseDimensionText(t), t);
  it('Passung bleibt eine Passung (rechnet bei geändertem Nennmaß neu)', () => {
    const x = v('Ø20 H7');
    expect([x.art, x.toleranz, x.passung, x.nennText]).toEqual(['Durchmesser', 'passung', 'H7', 'Ø20 H7']);
    expect(status({ ...x, nenn: 30 }, 'm', 30.021)).toBe('ok');
    expect(status({ ...x, nenn: 31 }, 'm', 31.025)).toBe('ok');
  });
  it('Radius, Fase, Gewinde, Rauheit, Hilfsmaß', () => {
    expect([v('R6').art, v('R6').toleranz]).toEqual(['Radius', 'allgemein']);
    expect([v('0,5x45°').art, v('0,5x45°').nennText]).toEqual(['Fase', '0,5x45°']);
    expect([v('M8').art, v('M8').pruefung, v('M8').nennText]).toEqual(['Gewinde', 'lehre', 'M8']);
    expect(v('Ra 3,2').art).toBe('Rauheit');
    expect([v('(166,5)').toleranz, v('(166,5)').referenz]).toEqual(['keine', true]);
    expect([v('80 ±0,1').toleranz, v('80 ±0,1').oben]).toEqual(['symmetrisch', 0.1]);
  });
  it('Durchmesserzeichen in allen Schreibweisen', () => {
    for (const t of ['Ø20', 'ø20', '⌀20', '∅20', 'Φ20', 'φ20', 'ϕ20', '%%c20', '20 ϕ', 'ϕ 20']) {
      const x = v(t);
      expect([x.art, x.nenn, x.nennText], t).toEqual(['Durchmesser', 20, 'Ø20']);
    }
    expect(v('ϕ4').nenn).toBe(4);
    expect([v('⌀ 20').art, v('⌀ 4').nenn]).toEqual(['Durchmesser', 4]);
    expect([v('Φ20 H7').toleranz, v('Φ20 H7').passung]).toEqual(['passung', 'H7']);
    const geraten = v(`${String.fromCharCode(0xe000)}20`);
    expect(geraten.art).toBe('Durchmesser');
    expect(geraten.hinweise.join(' ')).toMatch(/als Ø gedeutet/);
  });
  it('ohne Text: Hinweis statt Raten', () => {
    expect(vorschlagAus(null, '').hinweise[0]).toMatch(/Kein Text/);
  });
});

describe('Platz für den Balloon', () => {
  const rect = { x0: 100, y0: 100, x1: 140, y1: 110 };
  it('nimmt schräg rechts oben, wenn dort frei ist', () => {
    const p = freieStelle(rect, 5, [], () => 0);
    expect(p.x - 5).toBeGreaterThan(140); // Kreis ganz rechts vom Maß
    expect(p.y - 5).toBeGreaterThan(110); // und ganz darüber
  });
  it('weicht Linien und anderen Balloons aus', () => {
    // alles rechts der Zeichnung ist Linie, links frei
    const p = freieStelle(rect, 5, [], (q) => (q.x >= 115 ? 0.4 : 0));
    expect(p.x).toBeLessThan(100);
    const q = freieStelle(rect, 5, [{ x: 150, y: 120 }], () => 0);
    expect(Math.hypot(q.x - 150, q.y - 120)).toBeGreaterThan(10);
  });
  it('außerhalb der Seite nie', () => {
    const p = freieStelle(rect, 5, [], (q) => (q.y > 110 ? null : 0));
    expect(p.y).toBeLessThanOrEqual(110);
  });
});

describe('Gewinde mit Tiefen', () => {
  const v = (t: string) => vorschlagAus(parseDimensionText(t), t);
  it('M8×12/18: Gewinde M8, 12 tief, Kernloch 18', () => {
    const p = parseDimensionText('M8×12/18');
    expect([p?.threadDesignation, p?.threadDepth, p?.drillDepth, p?.threadPitch]).toEqual(['M8', 12, 18, undefined]);
    const x = v('M8x12/18');
    expect([x.art, x.pruefung, x.nenn, x.nennText]).toEqual(['Gewinde', 'lehre', 8, 'M8×12/18']);
    expect(x.hinweise.join(' ')).toMatch(/Gewindetiefe 12 mm, Kernlochtiefe 18 mm/);
  });
  it('Steigung, Tiefe und Toleranzklasse', () => {
    expect(parseDimensionText('M8x1')?.threadPitch).toBe(1);
    const a = parseDimensionText('M8x1x15');
    expect([a?.threadPitch, a?.threadDepth]).toEqual([1, 15]);
    expect(parseDimensionText('M8x1-6H')?.threadDesignation).toBe('M8x1-6H');
    expect(parseDimensionText('M10x1,25')?.threadPitch).toBe(1.25);
    expect(parseDimensionText('M5x10')?.threadDepth).toBe(10);
  });
});
