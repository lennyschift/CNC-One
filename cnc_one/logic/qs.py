"""Qualitätsmanagement: Prüfmittel (Lehren, Messgeräte) und der Import aus einer Excel- oder CSV-Tabelle.

Jedes physische Prüfmittel ist ein Datensatz; gegliedert wird nach Art (z. B. Grenzlehrdorn) → Maß (z. B. Ø10 H7) →
Exemplare (z. B. von verschiedenen Lieferanten). Beim Import werden die Spalten über ihre Überschrift erkannt (änderbar).
"""

import csv
import io
import re
from datetime import date, datetime

# Standard-Gliederung (beim ersten Einrichten angelegt, danach frei änderbar): Art, Beispiel, Maßtyp
STANDARD_ARTEN = [
	("Grenzlehrdorn", "Ø10 H7", "Bohrung"),
	("Grenzrachenlehre", "Ø10 h6", "Welle"),
	("Gewindelehrdorn", "M8x1,25 6H", "Gewinde innen"),
	("Gewindelehrring", "M8x1,25 6g", "Gewinde außen"),
	("Passlehrdorn / Prüfstift", "Ø4,000", "Nennmaß"),
	("Messschieber", "0–150 mm", "Messbereich"),
	("Bügelmessschraube", "0–25 mm", "Messbereich"),
	("Innenmessschraube", "10–12 mm", "Messbereich"),
	("Tiefenmessschieber", "0–200 mm", "Messbereich"),
	("Höhenmessgerät", "0–300 mm", "Messbereich"),
	("Messuhr / Fühlhebel", "0–10 mm", "Messbereich"),
	("Endmaße", "Satz 1–100 mm", "Frei"),
	("Radiuslehre", "R1–R7", "Frei"),
	("Rauheitsmessgerät", "Ra / Rz", "Frei"),
]

# Maßtypen: wie das Maß eingegeben wird. Toleranzen = Standardauswahl (je Art in der Gliederung änderbar)
MASSTYPEN = ("Bohrung", "Welle", "Gewinde innen", "Gewinde außen", "Nennmaß", "Messbereich", "Frei")
STANDARD_TOLERANZEN = {
	"Bohrung": ["H6", "H7", "H8", "H9", "H11", "F7", "F8", "G6", "G7", "JS7", "K7", "M7", "N7", "P7"],
	"Welle": ["h5", "h6", "h7", "h8", "h9", "h11", "f7", "g6", "js6", "k6", "m6", "n6", "p6", "r6"],
	"Gewinde innen": ["6H", "5H", "7H", "4H5H", "6G"],
	"Gewinde außen": ["6g", "6h", "4h", "6e", "8g"],
}
GEWINDEARTEN = ("M", "MF", "G", "Rp", "R", "UNC", "UNF", "Tr", "Rd", "NPT")


def toleranzen(masstyp, eigene=""):
	"""Auswahl der Toleranzen einer Art: eigene Liste (eine je Zeile), sonst der Standard des Maßtyps."""
	liste = [z.strip() for z in str(eigene or "").splitlines() if z.strip()]
	return liste or list(STANDARD_TOLERANZEN.get(masstyp, []))


def zahl_text(v):
	"""Nennmaß als Text mit Komma („10“, „10,5“, „1/4“ bleibt). Leer oder ungültig → ''."""
	t = str(v if v is not None else "").strip().replace(" ", "")
	if isinstance(v, float) and v.is_integer():
		t = str(int(v))
	if re.fullmatch(r"\d+/\d+|\d+\s*\d+/\d+", t):
		return t
	t = t.replace(".", ",")
	return t if re.fullmatch(r"\d+(,\d+)?", t) else ""


def mass_text(masstyp, nennmass="", toleranz="", steigung="", bis="", gewinde="", frei=""):
	"""Anzeige des Maßes aus den Teilen: „Ø10 H7“, „M8x1,25 6H“, „0–150 mm“, „Ø4,000“; „Frei“ = wie eingegeben."""
	if masstyp in ("Bohrung", "Welle", "Nennmaß"):
		return " ".join(x for x in (f"Ø{nennmass}" if nennmass else "", toleranz) if x)
	if masstyp in ("Gewinde innen", "Gewinde außen"):
		g = f"{gewinde or 'M'}{nennmass}" + (f"x{steigung}" if steigung else "") if nennmass else ""
		return " ".join(x for x in (g, toleranz) if x)
	if masstyp == "Messbereich":
		return f"{nennmass or 0}–{bis} mm" if bis else (f"{nennmass} mm" if nennmass else "")
	return " ".join(str(frei or "").split())[:140]


def mass_deuten(text, masstyp):
	"""Maß-Text (aus Excel oder alten Einträgen) in Teile zerlegen: {nennmass, toleranz, steigung, bis, gewinde}.
	Was nicht passt, bleibt für „Frei“ bzw. als Rest stehen (rest)."""
	t = " ".join(str(text or "").split())
	out = {"nennmass": "", "toleranz": "", "steigung": "", "bis": "", "gewinde": "", "rest": ""}
	if not t:
		return out
	if masstyp in ("Bohrung", "Welle", "Nennmaß"):
		m = re.fullmatch(r"(?:Ø|ø|D|d|⌀)?\s*(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*([A-Za-z]{1,2}\d{1,2})?", t)
		if m:
			out["nennmass"] = zahl_text(m[1])
			out["toleranz"] = m[2] or ""  # Groß/klein zählt (H7 Bohrung, h7 Welle)
			return out
	elif masstyp in ("Gewinde innen", "Gewinde außen"):
		m = re.fullmatch(r"(MF|M|G|Rp|R|UNC|UNF|Tr|Rd|NPT)\s*(\d+(?:[.,]\d+)?|\d+/\d+)\s*(?:[x×X]\s*(\d+(?:[.,]\d+)?))?\s*-?\s*(\d[A-Za-z](?:\d[A-Za-z])?)?", t, re.I)
		if m:
			g = next((x for x in GEWINDEARTEN if x.lower() == m[1].lower()), m[1])
			out.update(gewinde=g, nennmass=zahl_text(m[2]), steigung=zahl_text(m[3]) if m[3] else "", toleranz=m[4] or "")
			return out
	elif masstyp == "Messbereich":
		m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(?:-|–|bis|\.\.\.?)\s*(\d+(?:[.,]\d+)?)\s*(?:mm)?", t)
		if m:
			out.update(nennmass=zahl_text(m[1]), bis=zahl_text(m[2]))
			return out
	out["rest"] = t
	return out

FELDER = ("art", "mass", "inventarnr", "lieferant", "datum", "naechste_pruefung", "status", "info", "anzahl")
# Überschriften, an denen die Spalten erkannt werden (klein, ohne Sonderzeichen; Teilwort genügt)
SPALTEN = {
	"art": ("art", "typ", "prufmittel", "messmittel", "lehre", "bezeichnung", "gruppe", "kategorie"),
	"mass": ("mass", "masz", "groesse", "grosse", "abmessung", "nennmass", "dimension", "gewinde", "toleranz", "bereich"),
	"inventarnr": ("inventar", "kennzeichnung", "ident", "nummer", "nr", "id", "seriennummer"),
	"lieferant": ("lieferant", "hersteller", "fabrikat", "marke", "bezugsquelle"),
	"datum": ("datum", "anschaffung", "kaufdatum", "eingang", "gekauft"),
	"naechste_pruefung": ("nachste prufung", "naechste pruefung", "kalibrierung", "prufdatum", "pruefdatum", "faellig", "fallig", "gultig bis", "gueltig bis"),
	"status": ("status", "zustand"),
	"info": ("info", "bemerkung", "notiz", "hinweis", "kommentar", "beschreibung"),
	"anzahl": ("anzahl", "stuck", "stueck", "menge", "stk"),
}
MAX_ZEILEN = 2000
MAX_BYTES = 5 * 1024 * 1024


def _norm(t):
	t = str(t or "").lower().translate(str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "ø": "o"}))
	return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def spalten_erkennen(kopf):
	"""{ feld: Spaltenindex } aus der Kopfzeile. Längere/genauere Treffer zuerst, jede Spalte nur einmal."""
	normiert = [_norm(k) for k in kopf]
	out, belegt = {}, set()
	# „nächste Prüfung“ vor „Datum“ prüfen, „Inventar-Nr.“ vor „Nr“ usw.: zuerst genaue Wörter, dann Teilwörter
	for genau in (True, False):
		for feld in ("naechste_pruefung", "inventarnr", "lieferant", "art", "mass", "datum", "status", "info", "anzahl"):
			if feld in out:
				continue
			for i, k in enumerate(normiert):
				if i in belegt or not k:
					continue
				woerter = k.split()
				if any((w == k or w in woerter) if genau else (w in k) for w in SPALTEN[feld]):
					out[feld] = i
					belegt.add(i)
					break
	return out


def _kopfzeile(zeilen):
	"""Index der Kopfzeile: die erste der ersten 10 Zeilen, in der mindestens zwei Spalten erkannt werden."""
	for i, z in enumerate(zeilen[:10]):
		if len(spalten_erkennen(z)) >= 2:
			return i
	return 0


def tabelle_lesen(dateiname, daten):
	"""Zeilen (Listen von Texten) aus .xlsx/.xlsm(ohne Makros auszuführen)/.csv; erstes Tabellenblatt."""
	if len(daten) > MAX_BYTES:
		raise ValueError("Die Datei ist zu groß (höchstens 5 MB).")
	endung = dateiname.lower().rsplit(".", 1)[-1] if "." in dateiname else ""
	if endung in ("xlsx", "xlsm"):
		from openpyxl import load_workbook

		wb = load_workbook(io.BytesIO(daten), read_only=True, data_only=True)
		ws = wb.worksheets[0]
		zeilen = []
		for z in ws.iter_rows(values_only=True):
			zeilen.append(["" if v is None else v for v in z])
			if len(zeilen) > MAX_ZEILEN + 10:
				break
		wb.close()
	elif endung in ("csv", "txt"):
		text = daten.decode("utf-8-sig", errors="replace")
		trenner = ";" if text.count(";") >= text.count(",") else ","
		zeilen = [list(z) for z in csv.reader(io.StringIO(text), delimiter=trenner)][: MAX_ZEILEN + 10]
	else:
		raise ValueError("Bitte eine Excel-Datei (.xlsx) oder CSV-Datei wählen. Alte .xls-Dateien bitte in Excel als .xlsx speichern.")
	# leere Zeilen und Spalten am Ende weg
	zeilen = [z for z in zeilen if any(str(v).strip() for v in z)]
	breite = max((max((i + 1 for i, v in enumerate(z) if str(v).strip()), default=0) for z in zeilen), default=0)
	return [list(z[:breite]) + [""] * (breite - len(z)) for z in zeilen]


def datum_deuten(v):
	"""Datum aus Excel (datetime) oder Text (31.12.2026, 2026-12-31, 31.12.26) als ISO-Text, sonst ''."""
	if isinstance(v, datetime):
		return v.date().isoformat()
	if isinstance(v, date):
		return v.isoformat()
	t = str(v or "").strip()
	m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", t)
	if m:
		j, mo, ta = int(m[1]), int(m[2]), int(m[3])
	else:
		m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})$", t)
		if not m:
			return ""
		ta, mo, j = int(m[1]), int(m[2]), int(m[3])
		j += 2000 if j < 100 else 0
	try:
		return date(j, mo, ta).isoformat()
	except ValueError:
		return ""


def _text(v, laenge=140):
	if isinstance(v, float) and v.is_integer():
		v = int(v)
	return " ".join(str(v if v is not None else "").split())[:laenge]


def zeilen_deuten(zeilen, zuordnung, kopf_index):
	"""Prüfmittel aus den Datenzeilen: [{ art, mass, …, anzahl, fehler }]. Zeilen ohne Art werden mit Fehler gemeldet."""
	out = []
	for nr, z in enumerate(zeilen[kopf_index + 1:][:MAX_ZEILEN], start=kopf_index + 2):
		w = {f: (z[i] if i is not None and i < len(z) else "") for f, i in ((f, zuordnung.get(f)) for f in FELDER)}
		if not any(_text(v) for v in w.values()):
			continue
		anzahl = w["anzahl"]
		try:
			anzahl = max(1, min(100, int(float(str(anzahl).replace(",", ".")))))
		except ValueError:
			anzahl = 1
		status = _text(w["status"])
		status = next((s for s in ("Aktiv", "Gesperrt", "Ausgemustert") if _norm(status).startswith(_norm(s)[:4])), "Aktiv") if status else "Aktiv"
		e = {
			"zeile": nr, "art": _text(w["art"]), "mass": _text(w["mass"]), "inventarnr": _text(w["inventarnr"]), "lieferant": _text(w["lieferant"]),
			"datum": datum_deuten(w["datum"]), "naechstePruefung": datum_deuten(w["naechste_pruefung"]), "status": status, "info": _text(w["info"], 1000),
			"anzahl": anzahl,
		}
		e["fehler"] = "" if e["art"] else "Art fehlt"
		out.append(e)
	return out
