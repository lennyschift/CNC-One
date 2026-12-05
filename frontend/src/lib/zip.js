// ZIP-Dateien im Browser auspacken, ohne zusätzliche Bibliothek (DecompressionStream „deflate-raw“). Gebraucht beim
// Hineinziehen oder Wählen von Dateien: Kunden schicken Zeichnungen, Modelle und Bestellungen oft als ZIP. Wie beim
// Mail-Abruf (logic/mail.py): nur der Dateiname zählt (nie Pfade), eine ZIP in der ZIP wird eine Ebene tief mit
// ausgepackt, Ballast (__MACOSX, .DS_Store, Thumbs.db) und verschlüsselte Einträge fallen weg, Grenzen gegen ZIP-Bomben.

const MAX_DATEIEN = 500;
const MAX_BYTES = 500 * 1024 * 1024;
const BALLAST = new Set(['.ds_store', 'thumbs.db', 'desktop.ini']);

export const istZip = (f) => /\.zip$/i.test(f?.name ?? '') || f?.type === 'application/zip' || f?.type === 'application/x-zip-compressed';

const u16 = (d, o) => d.getUint16(o, true);
const u32 = (d, o) => d.getUint32(o, true);

async function entpacken(daten, methode, groesse) {
  if (methode === 0) return daten;
  if (methode !== 8) throw new Error(`Packverfahren ${methode} wird nicht unterstützt`);
  const strom = new Blob([daten]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
  const out = new Uint8Array(await new Response(strom).arrayBuffer());
  if (groesse && out.length !== groesse) throw new Error('Größe stimmt nicht');
  return out;
}

// Namen ohne UTF-8-Kennung: zuerst als UTF-8 versuchen (viele Programme setzen die Kennung nicht), sonst alte DOS-Codepage
// 850 (Windows-Explorer) – deutsche Umlaute und ß genau, anderes als „_“
const CP850 = { 0x81: 'ü', 0x84: 'ä', 0x8e: 'Ä', 0x94: 'ö', 0x99: 'Ö', 0x9a: 'Ü', 0xe1: 'ß', 0x82: 'é', 0x8a: 'è', 0x85: 'à', 0x87: 'ç', 0xf8: '°' };
function dateiname(roh, utf8) {
  try { return new TextDecoder('utf-8', { fatal: !utf8 }).decode(roh); } catch { /* keine UTF-8-Bytes */ }
  return Array.from(roh, (b) => (b < 0x80 ? String.fromCharCode(b) : CP850[b] ?? '_')).join('');
}

const MIME = { pdf: 'application/pdf', xml: 'application/xml', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', tif: 'image/tiff', tiff: 'image/tiff' };
const mime = (name) => MIME[(/\.([^.]+)$/.exec(name)?.[1] ?? '').toLowerCase()] ?? 'application/octet-stream';

/**
 * Einträge einer ZIP-Datei als File-Objekte. `ordner` (der letzte Ordner im Archiv) steht als Eigenschaft am File, falls
 * Dateien „Zeichnung.pdf“ heißen und erst der Ordner sagt, welches Teil es ist. Liefert { dateien, hinweise }.
 */
export async function zipAuspacken(file, tiefe = 0) {
  const puffer = new Uint8Array(await file.arrayBuffer());
  const d = new DataView(puffer.buffer, puffer.byteOffset, puffer.byteLength);
  // Ende des zentralen Verzeichnisses suchen (höchstens 64 KB Kommentar am Ende)
  let ende = -1;
  for (let i = puffer.length - 22; i >= Math.max(0, puffer.length - 22 - 65535); i--) {
    if (u32(d, i) === 0x06054b50) { ende = i; break; }
  }
  if (ende < 0) return { dateien: [], hinweise: [`${file.name}: kein gültiges ZIP-Archiv`] };
  const anzahl = u16(d, ende + 10);
  let pos = u32(d, ende + 16);
  if (anzahl > MAX_DATEIEN) return { dateien: [], hinweise: [`${file.name}: zu viele Dateien (höchstens ${MAX_DATEIEN})`] };
  const dateien = [];
  const hinweise = [];
  let summe = 0;
  for (let n = 0; n < anzahl && pos + 46 <= puffer.length; n++) {
    if (u32(d, pos) !== 0x02014b50) break;
    const flags = u16(d, pos + 8);
    const methode = u16(d, pos + 10);
    const gepackt = u32(d, pos + 20);
    const groesse = u32(d, pos + 24);
    const nameLaenge = u16(d, pos + 28);
    const extra = u16(d, pos + 30);
    const kommentar = u16(d, pos + 32);
    const lokal = u32(d, pos + 42);
    const roh = puffer.subarray(pos + 46, pos + 46 + nameLaenge);
    const pfad = dateiname(roh, !!(flags & 0x800));
    pos += 46 + nameLaenge + extra + kommentar;
    const teile = pfad.replace(/\\/g, '/').split('/').filter((t) => t && t !== '.' && t !== '..');
    const name = teile.at(-1) ?? '';
    if (!name || pfad.endsWith('/') || teile.some((t) => t.toLowerCase() === '__macosx') || name.startsWith('._') || BALLAST.has(name.toLowerCase())) continue;
    if (flags & 0x1) { hinweise.push(`${file.name}: ${name} ist verschlüsselt, nicht ausgepackt`); continue; }
    summe += groesse;
    if (summe > MAX_BYTES) { hinweise.push(`${file.name}: zu groß zum Auspacken`); break; }
    try {
      const start = lokal + 30 + u16(d, lokal + 26) + u16(d, lokal + 28);
      const inhalt = await entpacken(puffer.subarray(start, start + gepackt), methode, groesse);
      if (/\.zip$/i.test(name) && tiefe === 0) {
        const innen = await zipAuspacken(new File([inhalt], name, { type: 'application/zip' }), 1);
        for (const f of innen.dateien) { if (!f.ordner) f.ordner = name.replace(/\.zip$/i, ''); dateien.push(f); }
        hinweise.push(...innen.hinweise);
        continue;
      }
      const f = new File([inhalt], name, { type: mime(name) });
      f.ordner = teile.length > 1 ? teile.at(-2) : '';
      f.ausZip = file.name;
      dateien.push(f);
    } catch (e) {
      hinweise.push(`${file.name}: ${name} nicht lesbar (${e.message})`);
    }
  }
  return { dateien, hinweise };
}

/**
 * Gewählte oder hineingezogene Dateien: ZIPs werden ausgepackt, alles andere bleibt. Mit `nur` (Endungen, z. B.
 * ['pdf', 'step', 'stp']) bleiben aus den ZIPs nur solche Dateien. Liefert { dateien, hinweise }.
 */
export async function dateienAuspacken(liste, { nur = null } = {}) {
  const dateien = [];
  const hinweise = [];
  const passt = (f) => !nur || nur.includes((/\.([^.]+)$/.exec(f.name)?.[1] ?? '').toLowerCase());
  for (const f of Array.from(liste ?? [])) {
    if (!istZip(f)) { dateien.push(f); continue; }
    const r = await zipAuspacken(f);
    const weg = r.dateien.filter((x) => !passt(x));
    dateien.push(...r.dateien.filter(passt));
    hinweise.push(...r.hinweise);
    if (weg.length) hinweise.push(`${f.name}: nicht übernommen: ${weg.map((x) => x.name).slice(0, 8).join(', ')}${weg.length > 8 ? ' …' : ''}`);
    if (!r.dateien.length && !r.hinweise.length) hinweise.push(`${f.name}: leer`);
  }
  return { dateien, hinweise };
}
