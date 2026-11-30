"""Liefertermin-Abfrage eines Kunden (Liste der offenen Bestellungen im Mailtext, gelbe Felder ausfüllen).

Die Tabelle kommt als HTML in der Mail. Erkannt wird sie an den Spaltenköpfen (Bestellung, Position, Materialnummer,
Liefermenge/Lieferdatum …), unabhängig von Reihenfolge und Schreibweise. Zurück geht dieselbe Mail als Antwort, in der
die Spalten Liefermenge und Avisiertes Lieferdatum ausgefüllt sind; eine Teillieferung ist eine kopierte Zeile direkt
darunter (graue Zellen gleich, nur Menge und Datum anders), so wie es der Kunde verlangt.

Reine Funktionen ohne Datenbank (Tests in tests/test_terminabfrage.py); den Abgleich mit den Aufträgen macht api/terminabfrage.py.
"""

import copy
import re
from datetime import date

# Spaltenrollen mit Kopf-Wörtern, die genaueren zuerst (eine Spalte bekommt höchstens eine Rolle).
# „Liefermenge“ enthält „menge“, „Avisiertes Lieferdatum“ enthält „lieferdatum“: deshalb zuerst die genauen Treffer.
ROLLEN = (
	("avisiert", ("avisiertes lieferdatum", "avisiertes datum", "avisiert", "bestätigtes lieferdatum", "bestätigter liefertermin", "neuer liefertermin", "confirmed delivery date")),
	("liefermenge", ("liefermenge", "avisierte menge", "bestätigte menge", "confirmed quantity")),
	("bedarf", ("bedarfsdatum", "bedarfstermin", "wunschtermin", "wunschdatum", "liefertermin", "lieferdatum", "requested date", "delivery date")),
	("bestellung", ("bestellung", "bestellnummer", "bestell-nr", "bestellnr", "einkaufsbeleg", "purchase order", "po number", "po")),
	("position", ("pos", "pos.", "position", "bestellposition", "item")),
	("material", ("materialnummer", "material-nr", "materialnr", "teilenummer", "sachnummer", "artikelnummer", "part number", "material")),
	("bezeichnung", ("bezeichnung", "kurztext", "materialkurztext", "beschreibung", "description")),
	("bestellmenge", ("bestellmenge", "offene menge", "menge", "quantity", "qty")),
	("einheit", ("mengeneinheit", "einheit", "me", "unit")),
)
PFLICHT = ("bestellung", "position")
ANTWORT = ("liefermenge", "avisiert")


def _norm(text):
	return " ".join(str(text or "").lower().replace("\xa0", " ").split())


def spalten_erkennen(kopf):
	"""{ rolle: spaltenindex } aus den Texten einer Kopfzeile. Genauer Treffer vor Treffer am Wortanfang."""
	texte = [_norm(t) for t in kopf]
	frei = set(range(len(texte)))
	spalten = {}
	for genau in (True, False):
		for rolle, woerter in ROLLEN:
			if rolle in spalten:
				continue
			for w in woerter:
				treffer = [i for i in sorted(frei) if (texte[i] == w if genau else re.search(r"(?<![\w])" + re.escape(w) + r"(?![\w])", texte[i]))]
				if treffer:
					spalten[rolle] = treffer[0]
					frei.discard(treffer[0])
					break
	return spalten


def erkennen(tabellen):
	"""Die Liefertermin-Tabelle unter den Tabellen einer Mail (Zellentexte als Raster, siehe logic/mail.tabellen):
	{ tabelle: Index, kopf: Index der Kopfzeile, spalten: {rolle: spalte} } oder None.
	Nötig: Bestellung, Position und mindestens eine der Antwortspalten (Liefermenge, Avisiertes Lieferdatum)."""
	beste = None
	for t, zeilen in enumerate(tabellen or []):
		for k, zeile in enumerate(zeilen[:6]):
			spalten = spalten_erkennen(zeile)
			if not all(r in spalten for r in PFLICHT) or not any(r in spalten for r in ANTWORT):
				continue
			if not ("material" in spalten or "bezeichnung" in spalten):
				continue
			wert = (len(spalten), len(zeilen) - k)
			if not beste or wert > beste[0]:
				beste = (wert, {"tabelle": t, "kopf": k, "spalten": spalten})
			break
	return beste[1] if beste else None


def zahl(text):
	"""„1.200“, „24“, „32,0“ → 1200, 24, 32 (ganze Stück); leer/kein Wert → None."""
	s = str(text or "").strip().replace(" ", "").replace("\xa0", "")
	if not s:
		return None
	if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s):
		s = s.replace(".", "")
	s = s.replace(",", ".")
	try:
		return int(round(float(s)))
	except ValueError:
		return None


def datum_iso(text):
	"""dd.mm.yyyy (auch d.m.yy) → ISO; sonst ''."""
	m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", str(text or ""))
	if not m:
		m2 = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(text or ""))
		return f"{m2.group(1)}-{m2.group(2)}-{m2.group(3)}" if m2 else ""
	t, mo, j = int(m.group(1)), int(m.group(2)), int(m.group(3))
	if j < 100:
		j += 2000
	try:
		return date(j, mo, t).isoformat()
	except ValueError:
		return ""


def datum_de(iso):
	"""ISO → dd.mm.yyyy, wie der Kunde es zwingend verlangt."""
	try:
		j, m, t = str(iso)[:10].split("-")
		return f"{int(t):02d}.{int(m):02d}.{int(j):04d}"
	except ValueError:
		return ""


def nummer(text):
	"""Bestell- und Positionsnummer vergleichbar machen: ohne Leerzeichen/Trennzeichen, ohne führende Nullen, groß."""
	s = re.sub(r"[\s\-_/.]", "", str(text or "")).upper()
	return s.lstrip("0") or ("0" if s else "")


def teilenummer(text):
	return re.sub(r"[\s\-_/.]", "", str(text or "")).upper()


def zeilen(tabelle, erkannt):
	"""Datenzeilen unter der Kopfzeile: [{ index, zellen, bestellung, position, material, bezeichnung, bestellmenge,
	einheit, bedarf (ISO), liefermenge, avisiert (ISO) }]. Leere Zeilen und Zeilen ohne Bestellung fallen weg;
	vom Kunden kopierte Zeilen (Teillieferungen der letzten Antwort) bleiben einzeln erhalten."""
	sp = erkannt["spalten"]

	def wert(z, rolle):
		i = sp.get(rolle)
		return z[i].strip() if i is not None and i < len(z) else ""

	out = []
	for i, z in enumerate(tabelle[erkannt["kopf"] + 1:], start=erkannt["kopf"] + 1):
		if not wert(z, "bestellung"):
			continue
		out.append({
			"index": i, "zellen": list(z),
			"bestellung": wert(z, "bestellung"), "position": wert(z, "position"), "material": wert(z, "material"),
			"bezeichnung": wert(z, "bezeichnung"), "bestellmenge": zahl(wert(z, "bestellmenge")), "einheit": wert(z, "einheit"),
			"bedarf": datum_iso(wert(z, "bedarf")), "liefermenge": zahl(wert(z, "liefermenge")), "avisiert": datum_iso(wert(z, "avisiert")),
		})
	return out


def gruppieren(daten):
	"""Zeilen derselben Bestellposition (Kunde hat Teillieferungen schon als kopierte Zeilen geschickt) zusammenfassen:
	[{ schluessel, zeilen: [...] }] in der Reihenfolge der Tabelle."""
	gruppen = {}
	for z in daten:
		k = (nummer(z["bestellung"]), nummer(z["position"]), teilenummer(z["material"]))
		gruppen.setdefault(k, {"schluessel": "|".join(k), "zeilen": []})["zeilen"].append(z)
	return list(gruppen.values())


# ----------------------------------------------------------------- Antwort
def _zellen_der_spalte(tr):
	"""Spaltenindex → Zelle einer Zeile (verbundene Zellen belegen mehrere Spalten)."""
	out, spalte = {}, 0
	for td in tr.find_all(["td", "th"], recursive=False):
		try:
			breit = max(1, min(50, int(td.get("colspan") or 1)))
		except ValueError:
			breit = 1
		for k in range(breit):
			out[spalte + k] = td
		spalte += breit
	return out


GELB = "background-color:#ffff00"


def _setzen(td, text):
	td.clear()
	td.append(text)
	stil = re.sub(r"background(-color)?\s*:[^;]*;?", "", td.get("style") or "", flags=re.I).strip().rstrip(";")
	td["style"] = (stil + ";" if stil else "") + GELB
	if td.has_attr("bgcolor"):
		td["bgcolor"] = "#ffff00"


def tabelle_ausfuellen(html, erkannt, antworten):
	"""Das HTML der Kundenmail mit ausgefüllten Antwortspalten. `antworten`: { zeilenindex: [{menge, datum (ISO)}, …] }.
	Mehrere Einträge = Teillieferungen: die Zeile wird kopiert und direkt darunter eingefügt (alle übrigen Zellen gleich).
	Eine weitere vom Kunden kopierte Zeile derselben Position, für die keine Antwort mehr da ist, fällt weg (die Aufteilung
	bestimmt unsere Antwort). Liefert (html, anzahl_zeilen)."""
	from bs4 import BeautifulSoup

	soup = BeautifulSoup(html or "", "html.parser")
	tabellen = [t for t in soup.find_all("table") if not t.find("table")]
	if erkannt["tabelle"] >= len(tabellen):
		raise ValueError("Tabelle nicht gefunden")
	tabelle = tabellen[erkannt["tabelle"]]
	trs = tabelle.find_all("tr")
	sp = erkannt["spalten"]
	anzahl = 0
	for i in sorted((int(k) for k in antworten), reverse=True):
		if i >= len(trs):
			continue
		tr = trs[i]
		eintraege = [e for e in antworten.get(i, antworten.get(str(i))) or [] if e is not None]
		if not eintraege:
			tr.decompose()
			continue
		vorlage = copy.copy(tr)
		ziel = tr
		for n, e in enumerate(eintraege):
			if n:
				neu = copy.copy(vorlage)
				ziel.insert_after(neu)
				ziel = neu
			zellen = _zellen_der_spalte(ziel)
			if "liefermenge" in sp and sp["liefermenge"] in zellen:
				_setzen(zellen[sp["liefermenge"]], str(int(e.get("menge") or 0)))
			if "avisiert" in sp and sp["avisiert"] in zellen:
				_setzen(zellen[sp["avisiert"]], datum_de(e.get("datum")) if e.get("datum") else "")
			anzahl += 1
	return str(soup), anzahl


def nur_tabelle(html, erkannt):
	"""Nur die Liefertermin-Tabelle aus dem (ausgefüllten) HTML, mit Rahmen, damit sie in unserer Antwort lesbar ist."""
	from bs4 import BeautifulSoup

	tabellen = [t for t in BeautifulSoup(html or "", "html.parser").find_all("table") if not t.find("table")]
	t = tabellen[erkannt["tabelle"]]
	stil = (t.get("style") or "").strip().rstrip(";")
	if "border-collapse" not in stil:
		t["style"] = (stil + ";" if stil else "") + "border-collapse:collapse"
	for z in t.find_all(["td", "th"]):
		zs = (z.get("style") or "").strip().rstrip(";")
		if "border" not in zs:
			z["style"] = (zs + ";" if zs else "") + "border:1px solid #999;padding:2px 6px"
	return str(t)
