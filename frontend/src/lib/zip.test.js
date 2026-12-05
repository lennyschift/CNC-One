import { describe, it, expect } from 'vitest';
import { zipAuspacken, dateienAuspacken, istZip } from './zip.js';

// Kleine ZIP-Datei bauen: Einträge [name, Uint8Array, gepackt?]
async function zip(eintraege) {
  const enc = new TextEncoder();
  const teile = [];
  const zentral = [];
  let pos = 0;
  for (const [name, inhalt, packen] of eintraege) {
    const n = enc.encode(name);
    const daten = packen ? new Uint8Array(await new Response(new Blob([inhalt]).stream().pipeThrough(new CompressionStream('deflate-raw'))).arrayBuffer()) : inhalt;
    const kopf = new DataView(new ArrayBuffer(30));
    kopf.setUint32(0, 0x04034b50, true);
    kopf.setUint16(6, 0x800, true);
    kopf.setUint16(8, packen ? 8 : 0, true);
    kopf.setUint32(18, daten.length, true);
    kopf.setUint32(22, inhalt.length, true);
    kopf.setUint16(26, n.length, true);
    teile.push(new Uint8Array(kopf.buffer), n, daten);
    const z = new DataView(new ArrayBuffer(46));
    z.setUint32(0, 0x02014b50, true);
    z.setUint16(8, 0x800, true);
    z.setUint16(10, packen ? 8 : 0, true);
    z.setUint32(20, daten.length, true);
    z.setUint32(24, inhalt.length, true);
    z.setUint16(28, n.length, true);
    z.setUint32(42, pos, true);
    zentral.push(new Uint8Array(z.buffer), n);
    pos += 30 + n.length + daten.length;
  }
  const groesse = zentral.reduce((s, x) => s + x.length, 0);
  const ende = new DataView(new ArrayBuffer(22));
  ende.setUint32(0, 0x06054b50, true);
  ende.setUint16(8, eintraege.length, true);
  ende.setUint16(10, eintraege.length, true);
  ende.setUint32(12, groesse, true);
  ende.setUint32(16, pos, true);
  return new Blob([...teile, ...zentral, new Uint8Array(ende.buffer)]);
}
const text = (s) => new TextEncoder().encode(s);

describe('ZIP auspacken', () => {
  it('Dateien gepackt und ungepackt, nur der Name zählt, Ballast fällt weg', async () => {
    const z = await zip([
      ['Bestellung/4500077/Bestellung 4500077.pdf', text('%PDF-1.4 bestellung '.repeat(20)), true],
      ['Bestellung/4711-A/Zeichnung.pdf', text('%PDF-1.4 zeichnung'), false],
      ['__MACOSX/._x.pdf', text('x'), false],
      ['Bestellung/Thumbs.db', text('x'), false],
      ['Bestellung/4711-A/Modell.stp', text('ISO-10303-21;'), true],
    ]);
    const r = await zipAuspacken(new File([z], 'Bestellung.zip', { type: 'application/zip' }));
    expect(r.hinweise).toEqual([]);
    expect(r.dateien.map((f) => [f.name, f.ordner, f.type])).toEqual([
      ['Bestellung 4500077.pdf', '4500077', 'application/pdf'], ['Zeichnung.pdf', '4711-A', 'application/pdf'], ['Modell.stp', '4711-A', 'application/octet-stream'],
    ]);
    expect(await r.dateien[0].text()).toBe('%PDF-1.4 bestellung '.repeat(20));
  });

  it('ZIP in der ZIP eine Ebene tief, Filter nach Endung, andere Dateien bleiben', async () => {
    const innen = await zip([['Teil.pdf', text('%PDF innen'), true], ['Liste.xlsx', text('xx'), false]]);
    const aussen = await zip([['Anfrage.zip', new Uint8Array(await innen.arrayBuffer()), false]]);
    const pdf = new File([text('%PDF')], 'Brief.pdf', { type: 'application/pdf' });
    const r = await dateienAuspacken([new File([aussen], 'Paket.zip'), pdf], { nur: ['pdf', 'step', 'stp'] });
    expect(r.dateien.map((f) => [f.name, f.ordner ?? ''])).toEqual([['Teil.pdf', 'Anfrage'], ['Brief.pdf', '']]);
    expect(r.hinweise.join(' ')).toMatch(/nicht übernommen: Liste\.xlsx/);
  });

  it('keine ZIP: Hinweis statt Absturz', async () => {
    const r = await zipAuspacken(new File([text('kein zip')], 'kaputt.zip'));
    expect(r.dateien).toEqual([]);
    expect(r.hinweise[0]).toMatch(/kein gültiges ZIP/);
    expect(istZip({ name: 'a.ZIP' })).toBe(true);
    expect(istZip({ name: 'a.pdf', type: 'application/pdf' })).toBe(false);
  });
});
