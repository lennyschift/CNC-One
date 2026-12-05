/**
 * Im Browser: Seite 1 einer Zeichnung für die Erkennung lesen (Text wie beim Schwärzen, Tabellenlinien aus dem Bild) und die
 * Regelsätze holen (Kunde, Standard). Die Regelsätze werden je Kunde zwischengespeichert, bis sie sich ändern.
 */
import { pdfjs } from "../pdf.js";
import { toPageTextItems } from "../schwaerzen/textItems";
import { itemGeometry } from "../schwaerzen/textRules";
import { seiteBauen, type Regelsatz, type Seite } from "./erkennen";
import { regelnBereinigen, standardRegeln, type FeldRegel } from "./regeln";
// eslint-disable-next-line @typescript-eslint/ban-ts-comment
// @ts-ignore – JavaScript-Modul
import { call } from "../../data/api.js";

export async function seiteLaden(url: string): Promise<Seite> {
  const aufgabe = pdfjs.getDocument({ isEvalSupported: false, url, withCredentials: true });
  try {
    return await seiteAusDokument(await aufgabe.promise);
  } finally {
    aufgabe.destroy();
  }
}

/** Seite 1 eines schon geladenen Dokuments (der Erkennungs-Dialog zeigt dasselbe Dokument an). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export async function seiteAusDokument(doc: any): Promise<Seite> {
  {
    const page = await doc.getPage(1);
    const vp = page.getViewport({ scale: 1 });
    const items = toPageTextItems((await page.getTextContent()).items, vp.transform);
    let linien = { h: [], v: [] } as Seite["linien"];
    try {
      const [{ linienDerSeite }, { browserRenderer }, { ohneSchrift }] = await Promise.all([import("../schwaerzen/linienSeite"), import("../schwaerzen/browserRenderer"), import("../schwaerzen/zellen")]);
      linien = ohneSchrift(await linienDerSeite(page, browserRenderer), items.map((i) => itemGeometry(i).tight));
    } catch { /* ohne Linien: Nachbarsuche */ }
    return seiteBauen(items, linien, vp.width, vp.height);
  }
}

interface Antwort { kunde: unknown[]; standard: unknown[] | null }
const zwischen = new Map<string, Promise<Antwort>>();

/** Regeln von Kunde und Standard (eingebauter Standard, solange keiner gespeichert ist). */
export async function regelnHolen(kunde: string | null | undefined): Promise<{ kunde: FeldRegel[]; standard: FeldRegel[]; standardEigen: boolean }> {
  const k = kunde || "";
  if (!zwischen.has(k)) zwischen.set(k, call("cnc_one.api.zeichnung.feldregeln", { kunde: k || null }).catch((e: unknown) => { zwischen.delete(k); throw e; }));
  const r = await zwischen.get(k)!;
  return { kunde: regelnBereinigen(r.kunde), standard: r.standard ? regelnBereinigen(r.standard) : standardRegeln(), standardEigen: !!r.standard };
}

export async function regelsaetze(kunde: string | null | undefined): Promise<Regelsatz[]> {
  const r = await regelnHolen(kunde);
  return [{ quelle: "Kunde", regeln: r.kunde }, { quelle: "Standard", regeln: r.standard }];
}

/** Nach dem Speichern: beim nächsten Mal neu holen. */
export function regelnVergessen() {
  zwischen.clear();
}
