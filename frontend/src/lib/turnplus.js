// Komplettdatei für TURN PLUS (*.gtc, HEIDENHAIN CNC PILOT 3190) mit Fertigteil und Rohteil (Vollstange), ohne
// Arbeitsgänge: die plant TURN PLUS. Das Format ist nicht dokumentiert, der Aufbau stammt aus echten Dateien.
// Datensätze zu 160 Byte, big-endian. Blockkopf "g1.4", Element a5a5a5a5. Zeiger sind nur Namen in der Datei:
// Block 44/48 voriger/nächster, 0c/54 erstes Element, 58 letztes (little-endian), 5c Art, 60 Umlauf, 80 er selbst.
// Element 04 voriges, 08 es selbst, 0c nächstes, 10 Anbau (Fase, Radius, Stange). Ohne Nachfolger steht in 0c die Marke
// ENDE, nur beim letzten Datensatz des Blocks 0. Kontur: 1c/24 Start Z/Radius, 34 Richtung, 62/6a Ende, dann bei Geraden
// 7a Richtung, 82 Länge, bei Bögen 7a Winkel Start → Mitte, 82 Radius (+ = gegen den Uhrzeigersinn), 8a/92 Mitte.
const SATZ = 160;
const ENDE = 0x53757a65;
const TAU = 2 * Math.PI;
const rund = (x) => { const y = Math.round(x * 1e4) / 1e4; return y === 0 ? 0 : y; };

// Kopf, Aufspannung, Angaben, Revolverliste (Stelle:Bytes hexadezimal); Name, Maße und Schnittbegrenzung kommen dazu
const KOPF = [
  '0:67312e34 8:0078fa08a0400f74 40:00000018 48:a05f3c40 54:a0400f74740f40a000000400 80:a05f3d40',
  '8:a0400f74 40:0000002a021a16000300000006000000010000000900000004000000050000000a0000000b000000110000000c000000',
  '0:67312e34 8:0078fa08a0401d3c 40:00000018a05f3d40a05f3f80 54:a0401d3c444540a000001100 80:a05f3c40',
  '8:a0401d3ca0406bfca04001ac 40:0000002701030100 60:000047d2ced32a16a1b1c04380000000000047d2ced32a16a1b10000 80:00000100',
  '8:a04001ac53757a65a0401d3c 40:00000026',
  '4:a0401d3ca0406bfca0404544a04002fc 40:0000002700030200',
  '8:a04002fc53757a65a0406bfc 40:00000026',
  '4:a0406bfca040454453757a65a040974c 40:0000002700000300',
  '8:a040974c 10:a0404544 40:00000026',
  '0:67312e34 8:0078fa08a04066bc 40:00000018a05f3c40a05f3b80 54:a04066bc540240a000001a00 80:a05f3f80',
  '8:a04066bca0401e8c 3c:0000010000000031 94:00000200',
  '4:a04066bca0401e8ca0400a34 3c:000001000000002d',
  '4:a0401e8ca0400a34a04012bc 3c:000001000000002e',
  '4:a0400a34a04012bca0401a9c 3c:000001000000002f',
  '4:a04012bca0401a9ca0400254 3c:000001000000002f',
  '4:a0401a9ca0400254 1c:47d2ced32a16a1b1 3c:0000010000000030 4c:0053742033372d6b 74:01010000 98:01000000',
  '0:67312e34 8:0078fa08a040044c 40:00000018a05f3f80a05f3e00 54:a040044c5c7e40a000002200 80:a05f3b80',
  '8:a040044ca0400794 40:0000002501010100000000010200004000303100 60:0000010000000002010000400033313038000000 7c:00000100000000030204004000323031 98:0000010000010100',
  '4:a040044ca0400794a0402084 40:000000250101010000000004010000400035303430000000 60:0000010000000005020400400038313031360000 7c:0000010000000006010000400033303235000000 98:0000010000010100',
  '4:a0400794a0402084a0401754 40:00000025010101000000000702040040 60:0000010000000008010000400033323136000000 7c:000001000000000902040040 98:0000010000010100',
  '4:a0402084a0401754a0400b84 40:00000025010101000000000a01000040 60:000001000000000b02040040 7c:000001000000000c010000400039303032000000 98:0000010000010100',
  '4:a0401754a0400b84a0406224 40:00000025010101000000006502040040 60:000001000000006601000040 7c:000001000000006702040040 98:0000010000010100',
  '4:a0400b84a0406224a0403e0c 40:00000025010101000000006801000040 60:000001000000006902040040 7c:000001000000006a01000040 98:0000010000010100',
  '4:a0406224a0403e0ca0407e5c 40:00000025010101000000006b02040040 60:000001000000006c01000040 7c:000001000000006d02040040 98:0000010000010100',
  '4:a0403e0ca0407e5c 40:00000025010101000000006e01000040 60:000001000000006f02040040 7c:000001000000007001000040 98:0000010000010100',
];
const FERTIGTEIL = 0xa05f3e00;
const ROHTEIL = 0xa05f3fc0;

const neuerSatz = (selbst) => { const d = new DataView(new ArrayBuffer(SATZ)); d.setUint32(0, 0xa5a5a5a5); d.setUint32(8, selbst); return d; };
const doppel = (d, ab, ...werte) => werte.forEach((w, i) => d.setFloat64(ab + 8 * i, w));

function kopfSaetze() {
  return KOPF.map((zeile) => {
    const d = neuerSatz(0);
    for (const t of zeile.split(' ')) { const [ab, hex] = t.split(':'); for (let i = 0; i < hex.length; i += 2) d.setUint8(parseInt(ab, 16) + i / 2, parseInt(hex.slice(i, i + 2), 16)); }
    return d;
  });
}

function blockKopf(selbst, vor, nach, art, umlauf, ids) {
  const d = neuerSatz(0x0078fa08);
  d.setUint32(0, 0x67312e34); d.setUint32(0x0c, ids[0]); d.setUint32(0x40, 0x18); d.setUint32(0x44, vor); d.setUint32(0x48, nach);
  d.setUint32(0x54, ids[0]); d.setUint32(0x58, ids[ids.length - 1], true); d.setUint32(0x5c, art); d.setUint8(0x60, umlauf); d.setUint32(0x80, selbst);
  return d;
}

function elementSatz(e, i, ids, anbau, kennung) {
  const d = neuerSatz(ids[i]);
  d.setUint32(4, ids[(i - 1 + ids.length) % ids.length]); d.setUint32(0x0c, ids[i + 1] ?? 0); d.setUint32(0x10, anbau);
  const [z, r] = e.von; const [ze, re] = e.bis;
  let richtung = (Math.atan2(re - r, ze - z) + TAU) % TAU;
  let f1 = 0xc020; let f2 = 0x12c022;
  if (e.bogen) {
    const { radius, mz, mr } = e.bogen; const s = radius > 0 ? 1 : -1;
    richtung = (Math.atan2(s * (z - mz), -s * (r - mr)) + TAU) % TAU;
    f1 = e.radius ? 0x100100 : 0x700040; f2 = 0x72c042;
    doppel(d, 0x7a, (Math.atan2(mr - r, mz - z) + TAU) % TAU, radius, mz, mr);
  } else {
    if (e.fase) { f1 = 0x100080; f2 = 0x2c022; } else if (e.ziffer) f1 = e.ziffer === 4 || e.ziffer === 6 ? 0x24020 : 0x28020;
    doppel(d, 0x7a, richtung, Math.hypot(ze - z, re - r));
  }
  doppel(d, 0x1c, z, r); d.setFloat64(0x34, richtung); d.setUint32(0x3c, 0x16000100); d.setUint32(0x40, (kennung << 16) | 1);
  d.setUint32(0x44, f1); d.setUint32(0x48, f2); d.setUint32(0x58, e.fase ? 8 : e.radius ? 0x10 : 0);
  d.setUint8(0x5d, e.lage); d.setFloat32(0x5e, 1); doppel(d, 0x62, ze, re); d.setUint8(0x9f, e.ziffer ?? 0);
  return d;
}

// Elemente der Datei: { von, bis: [Z, Radius], bogen, fase, radius, ecke, lage, ziffer }. Senkrecht aufeinander stehende
// Nachbarn mit 45°-Stück gleicher Schenkel sind eine Fase, mit tangentialem Viertelkreis eine Rundung.
export function gtcElemente(kontur) {
  const pt = (n) => { const p = kontur.punkte[n - 1]; return [rund(p.z), rund(p.x) / 2]; };
  const l = kontur.elemente.map((e) => ({ e, von: pt(e.von), bis: pt(e.bis) })).filter((x) => x.von[0] !== x.bis[0] || x.von[1] !== x.bis[1]);
  const gerade = (x) => x.e.art !== 'Bogen' && (x.von[0] === x.bis[0] || x.von[1] === x.bis[1]);
  return l.map((x, i) => {
    const { e, von, bis } = x; const vor = l[(i - 1 + l.length) % l.length]; const nach = l[(i + 1) % l.length];
    const dz = bis[0] - von[0]; const dr = bis[1] - von[1];
    const out = { von, bis, lage: e.achse ? 0x80 : e.innen ? 0x20 : 0x10 };
    const quer = gerade(vor) && gerade(nach) && !vor.e.achse && !nach.e.achse && (vor.von[0] === vor.bis[0]) !== (nach.von[0] === nach.bis[0]);
    // Ecke ohne Fase bzw. Rundung: Z der Planfläche, Radius der Längsfläche
    const ecke = quer ? (vor.von[0] === vor.bis[0] ? [von[0], bis[1]] : [bis[0], von[1]]) : null;
    const gleich = Math.abs(Math.abs(dz) - Math.abs(dr)) < 2e-4;
    if (e.art === 'Bogen') {
      // Mitte aus den gerundeten Endpunkten, damit beide genau auf dem Kreis liegen
      const s = Math.hypot(dz, dr) / 2; const r = Math.max(rund(e.radius), s); const h = Math.sqrt(Math.max(r * r - s * s, 0));
      const [m] = [1, -1].map((k) => [(von[0] + bis[0]) / 2 - (k * h * dr) / (2 * s), (von[1] + bis[1]) / 2 + (k * h * dz) / (2 * s)])
        .sort((a, b) => Math.hypot(a[0] - e.mz, a[1] - e.mr) - Math.hypot(b[0] - e.mz, b[1] - e.mr));
      out.bogen = { radius: e.links ? r : -r, mz: m[0], mr: m[1] };
      // Rundung: Endpunkte ein Radius von der Ecke entfernt, Mitte gegenüber der Ecke
      if (ecke && gleich && Math.abs(Math.abs(dz) - r) < 2e-4 && Math.hypot(m[0] - ecke[0], m[1] - ecke[1]) > 1.2 * r) Object.assign(out, { radius: r, ecke, lage: 0 });
    } else if (ecke && gleich && dz && dr) Object.assign(out, { fase: Math.abs(dz), ecke, lage: 0 });
    else if (!e.achse) out.ziffer = dr === 0 ? (dz < 0 ? 4 : 6) : dz === 0 ? (dr > 0 ? 8 : 2) : 0;
    return out;
  });
}

// Größter Durchmesser und Enden der Kontur, daraus Vorschlag für die Stange
export function gtcMasse(kontur) {
  const z = kontur.elemente.flatMap((e) => e.bahn.map((p) => p[0])); const r = kontur.elemente.flatMap((e) => e.bahn.map((p) => p[1]));
  return { zMax: rund(Math.max(...z)), zMin: rund(Math.min(...z)), rMax: Math.max(...r), rMin: Math.min(...r) };
}

// Programmname an der Steuerung: höchstens 8 Zeichen, innen wie dort üblich sechsstellig aufgefüllt
export const gtcName = (t) => String(t ?? '').trim();
export const gtcNameOk = (t) => /^[A-Za-z0-9_-]{1,8}$/.test(gtcName(t));

// stange: { durchmesser, vorn, hinten } in mm (Aufmaß über die Planflächen hinaus). Liefert Uint8Array.
export function alsGtc(kontur, { name, stange }) {
  if (!gtcNameOk(name)) throw new Error('Name: höchstens 8 Zeichen, nur Buchstaben und Ziffern');
  const el = gtcElemente(kontur); const m = gtcMasse(kontur);
  const roh = { r: Number(stange?.durchmesser) / 2, vorn: m.zMax + (Number(stange?.vorn) || 0), hinten: m.zMin - (Number(stange?.hinten) || 0) };
  if (el.length < 3) throw new Error('Keine geschlossene Kontur');
  if (!(roh.r >= m.rMax - 1e-4) || roh.vorn < m.zMax || roh.hinten > m.zMin) throw new Error('Das Rohteil ist kleiner als das Fertigteil');
  let zaehler = 0xa0410000 - 168; const neu = () => { zaehler += 168; return zaehler; };

  const saetze = kopfSaetze();
  for (const d of saetze) {
    const typ = d.getUint32(0x40);
    if (typ === 0x27 && d.getUint8(0x44) === 1) d.setFloat64(0x6a, roh.hinten - 2); // Schnittbegrenzung hinter dem Rohteil
    if (typ === 0x31) doppel(d, 0x44, m.rMin, m.rMin, m.rMax, m.rMin, m.zMax - m.zMin, m.zMin, m.zMax, m.rMax, m.rMin, m.zMax - m.zMin);
    if (typ === 0x30) [...(/^\d+$/.test(gtcName(name)) ? gtcName(name).padStart(6, '0') : gtcName(name))].forEach((c, i) => d.setUint8(0x44 + i, c.charCodeAt(0)));
  }

  const block = (selbst, vor, nach, art, umlauf, ids, rest) => {
    rest.slice(0, -1).forEach((d) => { if (!d.getUint32(0x0c)) d.setUint32(0x0c, ENDE); });
    saetze.push(blockKopf(selbst, vor, nach, art, umlauf, ids), ...rest);
  };
  const ids = el.map(neu); const fertig = [];
  el.forEach((e, i) => {
    const mass = e.fase || e.radius; const a = mass ? neu() : 0;
    fertig.push(elementSatz(e, i, ids, a, 0xe));
    if (!mass) return;
    const d = neuerSatz(a);
    d.setUint32(0x10, ids[i]); doppel(d, 0x1c, ...e.ecke); d.setUint32(0x3c, 0x06000000); d.setUint32(0x40, 8); d.setUint32(0x44, e.fase ? 8 : 0x10); d.setFloat64(0x48, mass);
    fertig.push(d);
  });
  block(FERTIGTEIL, 0xa05f3b80, ROHTEIL, 0x201, 1, ids, fertig);

  const ecken = [[roh.vorn, 0], [roh.hinten, 0], [roh.hinten, roh.r], [roh.vorn, roh.r]];
  const rids = ecken.map(neu); const a = neu();
  const stab = ecken.map((von, i) => { const d = elementSatz({ von, bis: ecken[(i + 1) % 4], lage: i ? 0 : 0x80 }, i, rids, a, 0xf); d.setUint32(0x58, 0x04000000); d.setUint8(0x5d, i ? 0 : 0x80); return d; });
  const s = neuerSatz(a); s.setUint32(0x10, rids[0]); s.setFloat64(0x1c, roh.vorn); s.setUint32(0x40, 7); doppel(s, 0x44, roh.vorn - roh.hinten, 2 * roh.r);
  stab.splice(1, 0, s);
  block(ROHTEIL, FERTIGTEIL, 0, 0x601, 0xff, rids, stab);

  const out = new Uint8Array(saetze.length * SATZ);
  saetze.forEach((d, i) => out.set(new Uint8Array(d.buffer), i * SATZ));
  return out;
}
