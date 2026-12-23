"""Regeln für CNC-Programme je Arbeitsgang (ohne Datenbank, außer den ganz unten markierten Funktionen).

Datenmodell:
- „CNC Programm“ ist genau eine Version einer Programmdatei. Sie ändert sich nie mehr (Datei, Prüfwert, wer, wann).
  Versionen desselben Programms haben dieselbe `gruppe`. Die ausgelesenen Werkzeuge (logic/werkzeuge.py) stehen an der
  Version, denn jede Version kann andere Werkzeuge brauchen.
- „CNC Programm Zuordnung“ sagt, wo eine Version gilt bzw. galt: am Arbeitsgang des Bauteils (je Revision) oder am
  Arbeitsgang eines Fertigungsbauteils. Zeilen werden beendet (`bis`), nie gelöscht. So bleibt nachvollziehbar, mit
  welchem Programm gefertigt wurde. Die Maschine für einen Magazinabgleich steht am Arbeitsgang.
- Rüstblätter (Bild oder PDF der Aufspannung) laufen über dieselben beiden Doctypes, Art „Rüstblatt“: gleiche Versionen,
  gleicher Bezug zur Revision, gleicher Abgleich zwischen Bauteil und Fertigung. Erkannt werden sie an der Endung.
"""

import re

STANDARD_ENDUNGEN = ("h", "i", "nc", "mpf", "spf", "tap", "txt", "cnc", "eia", "iso", "min", "p-1", "p-2")
# .p-1 / .p-2: Ausgabe für die Mori NTX 2000
STANDARD_MAX_MB = 20
# Zeichnungen, Bilder, Modelle und ausführbare Dateien sind nie CNC-Programme, auch nicht per Einstellung: Programme darf
# die Fertigung herunterladen, Originalzeichnungen nicht (logic/zeichnungsschutz.py).
VERBOTEN = {
	"pdf", "png", "jpg", "jpeg", "gif", "webp", "bmp", "tif", "tiff", "svg", "dxf", "dwg", "step", "stp", "igs", "iges", "stl", "sat", "x_t",
	"doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "eml", "msg", "zip", "7z", "rar", "gz", "tar",
	"exe", "dll", "bat", "cmd", "com", "ps1", "vbs", "js", "msi", "scr", "lnk", "htm", "html", "xml", "php", "py", "sh",
}
# Dateianfänge von Dokumenten und Bildern: eine umbenannte Zeichnung (zeichnung.txt) wird trotzdem erkannt
DOKUMENT_ANFAENGE = (b"%PDF", b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"II*\x00", b"MM\x00*", b"PK\x03\x04", b"\xd0\xcf\x11\xe0", b"MZ", b"ISO-10303-21", b"RIFF", b"AC10")


RUESTBLATT = "Rüstblatt"
# Endung -> (Dateianfang, Inhaltstyp zum Anzeigen). Kein SVG und kein HTML: die könnten im Browser Skripte ausführen.
RUESTBLATT_ENDUNGEN = {
	"png": (b"\x89PNG", "image/png"), "jpg": (b"\xff\xd8\xff", "image/jpeg"), "jpeg": (b"\xff\xd8\xff", "image/jpeg"),
	"webp": (b"RIFF", "image/webp"), "pdf": (b"%PDF", "application/pdf"),
}


def ist_ruestblatt(name):
	return endung(name) in RUESTBLATT_ENDUNGEN


def ruestblatt_pruefen(name, inhalt, max_mb):
	"""Fehlertext oder ''."""
	if not inhalt:
		return f"„{name}“ ist leer."
	if len(inhalt) > max_mb * 1024 * 1024:
		return f"„{name}“ ist zu groß (höchstens {max_mb} MB)."
	if not inhalt.startswith(RUESTBLATT_ENDUNGEN[endung(name)][0]):
		return f"„{name}“ ist kein lesbares Bild oder PDF (der Inhalt passt nicht zur Endung)."
	return ""


def angaben_sauber(roh):
	"""Angaben aus Fusion zum Rüstblatt: { setup, werkzeuge: [{ nr, text, durchmesser, auskragung }] }, nur kurze Texte."""
	if not isinstance(roh, dict):
		return None

	def text(x, n=140):
		return " ".join(str(x if x is not None else "").split())[:n]

	liste = roh.get("werkzeuge")
	werkzeuge = [{k: text(w.get(k)) for k in ("nr", "text", "durchmesser", "auskragung")} for w in (liste if isinstance(liste, list) else [])[:200] if isinstance(w, dict)]
	werkzeuge = [w for w in werkzeuge if any(w.values())]
	out = {"setup": text(roh.get("setup")), "werkzeuge": werkzeuge}
	return out if out["setup"] or werkzeuge else None


def endung(name):
	return name.rsplit(".", 1)[-1].lower() if "." in (name or "") else ""


def endungen_bereinigt(wert):
	"""Liste aus der Eingabe („.h, .NC txt“): klein, ohne Punkt, ohne Doppelte. Liefert (erlaubt, abgelehnt)."""
	teile = re.split(r"[\s,;]+", wert) if isinstance(wert, str) else [str(x) for x in (wert or [])]
	gut, schlecht = [], []
	for t in teile:
		t = t.strip().lower().lstrip("*").lstrip(".")
		if not t:
			continue
		if t in VERBOTEN or not re.fullmatch(r"[a-z0-9_][a-z0-9_-]{0,11}", t):
			schlecht.append(t)
		elif t not in gut:
			gut.append(t)
	return gut, schlecht


def dateiname_sauber(name):
	"""Nur der Dateiname, ohne Ordner und ohne Zeichen, die in Dateinamen nicht vorkommen dürfen."""
	n = re.split(r"[\\/]", name or "")[-1]
	n = re.sub(r'[\x00-\x1f<>:"|?*]', "", n).strip()
	if len(n) > 130:
		e = endung(n)
		n = n[: 129 - len(e)] + "." + e
	return n


def datei_pruefen(name, inhalt, endungen, max_mb):
	"""Fehlertext oder ''."""
	if not name:
		return "Die Datei hat keinen Namen."
	e = endung(name)
	if e in VERBOTEN or e not in endungen:
		return f"„{name}“: Die Endung {('.' + e) if e else '(ohne)'} ist nicht erlaubt. Erlaubt sind {', '.join('.' + x for x in endungen)}."
	if not inhalt:
		return f"„{name}“ ist leer."
	if len(inhalt) > max_mb * 1024 * 1024:
		return f"„{name}“ ist zu groß (höchstens {max_mb} MB)."
	if inhalt.lstrip()[:16].startswith(DOKUMENT_ANFAENGE):
		return f"„{name}“ ist kein CNC-Programm, sondern ein Dokument, Bild oder Modell."
	return ""


def art_vorschlag(name, hat_hauptprogramm):
	"""Siemens trennt nach Endung (.mpf / .spf), sonst ist das erste Programm das Hauptprogramm."""
	e = endung(name)
	if e == "spf":
		return "Unterprogramm"
	if e == "mpf":
		return "Hauptprogramm"
	return "Unterprogramm" if hat_hauptprogramm else "Hauptprogramm"


def rev(wert):
	return (wert or "").strip().lower()


def wirksam(zeilen, revision):
	"""Welche Zuordnungen eines Arbeitsgangs am Bauteil gelten für diese Revision? Liefert (zeilen, eigene).

	Hat die Revision eigene Zeilen (auch beendete), gelten nur deren offene. Sonst gilt der zuletzt gepflegte Stand einer
	anderen Revision weiter; `eigene` ist dann False und die Programme sind für diese Revision noch zu prüfen."""
	r = rev(revision)
	eigene = [z for z in zeilen if rev(z.get("revision")) == r]
	if eigene:
		return [z for z in eigene if not z.get("bis")], True
	offen = [z for z in zeilen if not z.get("bis")]
	if not offen:
		return [], False
	neueste = rev(max(offen, key=lambda z: str(z.get("seit") or "")).get("revision"))
	return [z for z in offen if rev(z.get("revision")) == neueste], False


def ags_zuordnen(von, nach, hinweise=()):
	"""Welcher Arbeitsgang entspricht welchem? `von`/`nach`: [(id, name)], Ergebnis { von_id: nach_id }.

	1. gleiche Id, 2. `hinweise` [(von_id, nach_id)] (dasselbe Programm an beiden), 3. gleicher Name in gleicher
	Reihenfolge, aber nur wenn es den Namen auf beiden Seiten gleich oft gibt. Bei „Fräsen“ gegen „Fräsen, Fräsen“ wird
	nicht geraten: Das falsche Programm am falschen Arbeitsgang wäre schlimmer als keins."""
	out = {}
	von_ids, nach_ids = [i for i, _n in von], [i for i, _n in nach]
	for i in von_ids:
		if i in nach_ids:
			out[i] = i
	paare = {p for p in hinweise if p[0] in von_ids and p[1] in nach_ids}
	for a, b in sorted(paare):
		eindeutig = sum(1 for p in paare if p[0] == a) == 1 and sum(1 for p in paare if p[1] == b) == 1
		if eindeutig and a not in out and b not in out.values():
			out[a] = b
	for name in dict.fromkeys(_n(n) for _i, n in von):
		a = [i for i, n in von if _n(n) == name]
		b = [i for i, n in nach if _n(n) == name]
		if not name or len(a) != len(b):
			continue
		for x, y in zip([i for i in a if i not in out], [i for i in b if i not in out.values()]):
			out[x] = y
	return out


def _n(name):
	return (name or "").strip().lower()


def vergleichen(hier, dort):
	"""Programme zweier Arbeitsgänge vergleichen. `hier`/`dort`: Zeilen mit programm, gruppe, dateiname, version.
	Liefert ([(zeile_hier, partner_dort oder None)], [nur dort]). Dasselbe Programm heißt: gleiche Gruppe, sonst gleicher
	Dateiname."""
	frei = list(dort)
	paare = []
	for h in hier:
		p = next((d for d in frei if d["gruppe"] == h["gruppe"]), None) or next((d for d in frei if _n(d["dateiname"]) == _n(h["dateiname"])), None)
		if p:
			frei.remove(p)
		paare.append((h, p))
	return paare, frei


# ----------------------------------------------------------------- mit Datenbank
def mail_pruefen(msg):
	"""Vor jedem Mailversand: CNC-Programme gehen nie an Kunden oder Lieferanten. Geprüft wird der Inhalt der Anhänge
	(Prüfwert), also auch eine umbenannte oder von Hand angehängte Kopie."""
	import hashlib

	import frappe
	from frappe import _

	if not frappe.db.table_exists("CNC Programm"):
		return
	for teil in msg.walk():
		if teil.is_multipart() or not teil.get_filename():
			continue
		inhalt = teil.get_payload(decode=True)
		# Rüstblätter sind Bilder und PDFs, die auch woanders vorkommen dürfen: die sperren keine Mail
		treffer = frappe.get_all("CNC Programm", filters={"sha256": hashlib.sha256(inhalt).hexdigest()}, pluck="dateiname") if inhalt else []
		if any(not ist_ruestblatt(n) for n in treffer):
			frappe.throw(_("„{0}“ ist ein CNC-Programm. Programme werden nicht per Mail verschickt.").format(teil.get_filename()), title=_("Mail nicht gesendet"))
