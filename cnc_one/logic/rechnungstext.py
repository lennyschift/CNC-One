"""Angaben aus dem Text einer PDF-Rechnung ohne E-Rechnungs-XML lesen (Heuristik, ohne Vorlage je Lieferant).

Gesucht werden Rechnungsnummer, Datum, Fälligkeit, Beträge (netto, Umsatzsteuer, brutto), unsere Bestellnummer und der
Rechnungssteller mit Anschrift, USt-IdNr., E-Mail, Telefon, Webseite, IBAN und BIC. Unsere eigenen Angaben (Firma als
Empfänger: Name, Anschrift, USt-IdNr., Konten, Mail-Domain) werden dabei ausgeschlossen. Was nicht sicher erkannt wird,
bleibt leer und wird in der Eingangsrechnung von Hand ergänzt.
"""

import io
import re

RECHTSFORM = re.compile(r"\b(GmbH(?:\s*&\s*Co\.?\s*KG)?|AG|KG|OHG|GbR|UG(?:\s*\(haftungsbeschränkt\))?|e\.\s?K\.|e\.\s?Kfm\.|mbH|SE|Ltd\.?|Inc\.?|S\.?A\.?|B\.?V\.?|S\.r\.l\.)(?=$|[\s,·|•])")
IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?)\b")
BIC = re.compile(r"\b(?:BIC|SWIFT)(?:[\s/-]*Code)?\s*[:.]?\s*([A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b")
UST = re.compile(r"\b(DE ?\d{3} ?\d{3} ?\d{3}|ATU ?\d{8}|CHE[- ]?\d{3}\.\d{3}\.\d{3}|(?:FR|IT|NL|BE|PL|CZ|ES|DK|SE|FI|LU|SI|SK|HU|PT|IE)[0-9A-Z]{8,12})\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
WEB = re.compile(r"\b(?:https?://)?(www\.[\w-]+(?:\.[\w-]+)+)\b", re.I)
TELEFON = re.compile(r"\b(?:Tel(?:efon)?|Fon|Phone|T)\s*\.?\s*[:.]?\s*(\+?\d[\d \t/()\-]{5,}\d)", re.I)
PLZ_ORT = re.compile(r"\b(?:D-)?(\d{5})\s+([A-ZÄÖÜ][A-Za-zÄÖÜäöüß.\- ]{1,40}?)(?=$|[,·|•\t]| {2,}| - )")
STRASSE = re.compile(r"([A-ZÄÖÜ][A-Za-zÄÖÜäöüß.\- ]{2,40}?(?:str\.|straße|strasse|weg|platz|allee|ring|gasse|damm|ufer|steige|steig|hof|park|berg)\s*\d+\s*[a-zA-Z]?(?:\s*[-/]\s*\d+[a-z]?)?)", re.I)
BETRAG = re.compile(r"(-?\d{1,3}(?:\.\d{3})*,\d{2}|-?\d+,\d{2}|-?\d{1,3}(?:,\d{3})*\.\d{2})(?!\d)")
DATUM = re.compile(r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{2,4})")

NR_WOERTER = r"(?:Rechnungs?\s*-?\s*(?:Nr\.?|Nummer|number|no\.?)|Invoice\s*(?:No\.?|Number|#)|Beleg\s*-?\s*Nr\.?|Rechnung\s+Nr\.?)"
NR = re.compile(NR_WOERTER + r"\s*[:.#]?\s*([A-Z0-9][A-Z0-9\-/_.]{2,30})", re.I)
DATUM_WOERTER = re.compile(r"(?:Rechnungsdatum|Belegdatum|Invoice date|Datum|Date)\s*[:.]?\s*(\d{1,2}\.\s?\d{1,2}\.\s?\d{2,4})", re.I)
FAELLIG = re.compile(r"(?:fällig(?:\s+am)?|zahlbar\s+(?:bis(?:\s+zum)?|am)|Fälligkeit(?:sdatum)?|Due date)\s*[:.]?\s*(\d{1,2}\.\s?\d{1,2}\.\s?\d{2,4})", re.I)
BESTELLUNG = re.compile(r"(?:Ihre\s+Bestell(?:ung|nummer|-?\s*Nr\.?)|Ihr(?:e)?\s+Auftrag(?:s-?Nr\.?)?|Bestell-?\s*(?:Nr\.?|nummer)|Ihre\s+Zeichen|Order\s*(?:No\.?|number))\s*[:.]?\s*([A-Z0-9][A-Z0-9\-/_.]{2,30})", re.I)
BRUTTO_WOERTER = re.compile(r"(Gesamtbetrag|Rechnungsbetrag|Endbetrag|Bruttobetrag|Brutto|Zahlbetrag|zu\s+zahlen|Gesamtsumme|Summe\s+brutto|Total|Gesamt\s+EUR|Gesamt)", re.I)
NETTO_WOERTER = re.compile(r"(Nettobetrag|Summe\s+netto|Netto(?:summe|betrag|wert)?|Zwischensumme|Warenwert|Total\s+net)", re.I)
STEUER_WOERTER = re.compile(r"(MwSt|USt|Umsatzsteuer|Mehrwertsteuer|VAT)", re.I)
# Positionszeile: Pos, Bezeichnung, Menge, (Einheit), Einzelpreis, Betrag – nur übernommen, wenn Menge × Preis = Betrag
_GELD = r"-?\d{1,3}(?:\.\d{3})*,\d{2,4}|-?\d+,\d{2,4}"
POSITION = re.compile(
	r"^(\d{1,3})[.)]?\s+(.+?)\s+(-?\d+(?:[.,]\d+)?)\s*(Stk\.?|Stück|St\.?|kg|m|Std\.?|h|pcs|psch\.?|pauschal|Pkt\.?)?\s+"
	r"(" + _GELD + r")\s*(?:€|EUR)?\s+(" + _GELD + r")\s*(?:€|EUR)?$", re.I)


def pdf_text(daten, seiten=3):
	"""Text der ersten Seiten eines PDFs (bytes) oder ""."""
	try:
		from pypdf import PdfReader

		leser = PdfReader(io.BytesIO(daten))
		return "\n".join((s.extract_text() or "") for s in leser.pages[:seiten])
	except Exception:
		return ""


def _kurz(text):
	return re.sub(r"[\s.\-]", "", (text or "").upper())


def _zahl(text):
	t = (text or "").strip()
	if re.fullmatch(r"-?\d{1,3}(?:,\d{3})*\.\d{2}", t):
		t = t.replace(",", "")
	else:
		t = t.replace(".", "").replace(",", ".")
	try:
		return round(float(t), 2)
	except ValueError:
		return 0.0


def _datum(text):
	m = DATUM.search(text or "")
	if not m:
		return None
	t, mo, j = (int(x) for x in m.groups())
	if j < 100:
		j += 2000
	if not (1 <= t <= 31 and 1 <= mo <= 12 and 1990 <= j <= 2100):
		return None
	return f"{j:04d}-{mo:02d}-{t:02d}"


def iban_gueltig(iban):
	s = _kurz(iban)
	if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s):
		return False
	zahl = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
	return int(zahl) % 97 == 1


def _betrag_der_zeile(zeile):
	"""Der letzte Betrag einer Zeile (Prozentangaben ausgenommen)."""
	ohne = re.sub(r"\d{1,2}(?:[.,]\d+)?\s*%", " ", zeile)
	treffer = BETRAG.findall(ohne)
	return _zahl(treffer[-1]) if treffer else None


def _betraege(zeilen, woerter, ausser=None):
	out = []
	for i, z in enumerate(zeilen):
		if woerter.search(z) and not (ausser and ausser.search(z)):
			b = _betrag_der_zeile(z)
			if b is None and i + 1 < len(zeilen):
				b = _betrag_der_zeile(zeilen[i + 1])  # Betrag in der nächsten Zeile (Tabellen)
			if b is not None:
				out.append(b)
	return out


def betraege(text):
	"""(netto, steuer, brutto) aus den Summenzeilen; passt netto + steuer = brutto, wird das bevorzugt."""
	zeilen = [z.strip() for z in (text or "").splitlines() if z.strip()]
	brutto = _betraege(zeilen, BRUTTO_WOERTER, NETTO_WOERTER)
	netto = _betraege(zeilen, NETTO_WOERTER)
	steuer = [b for b in _betraege(zeilen, STEUER_WOERTER, re.compile(r"Id|Nr|USt-?ID|Steuernummer", re.I)) if b]
	for b in sorted(set(brutto), reverse=True):
		for n in sorted(set(netto), reverse=True):
			for s in sorted(set(steuer), reverse=True):
				if abs(round(n + s, 2) - b) <= 0.02:
					return n, s, b
	b = max(brutto) if brutto else 0.0
	n = max((x for x in netto if not b or x <= b), default=0.0)
	s = round(b - n, 2) if b and n else (max(steuer) if steuer else 0.0)
	if b and not n and s:
		n = round(b - s, 2)
	return n, s, b


def _eigen(wert, liste):
	k = _kurz(wert)
	return bool(k) and any(k == _kurz(x) or (len(_kurz(x)) > 4 and _kurz(x) in k) for x in liste or [])


def _segmente(zeile):
	return [s.strip() for s in re.split(r"\s*[·•|]\s*|\s{3,}|\s+-\s+|\t", zeile) if s.strip()]


def rechnungssteller(text, eigene=None):
	"""Name, Anschrift und Kontaktdaten des Rechnungsstellers. `eigene`: { namen, ibans, ust, plz, domains } (wir als Empfänger)."""
	eigene = eigene or {}
	zeilen = [z.strip() for z in (text or "").splitlines() if z.strip()]
	daten = {"name": "", "strasse": "", "plz": "", "ort": "", "land": "DE", "ust_id": "", "email": "", "telefon": "", "web": "", "iban": "", "bic": ""}

	# Name: Zeile mit Rechtsform, nicht wir; die Absenderzeile über der Anschrift oder der Kopf/Fuß der Seite
	kandidaten = []
	for i, z in enumerate(zeilen):
		for seg in _segmente(z):
			if RECHTSFORM.search(seg) and len(seg) <= 70 and not _eigen(seg, eigene.get("namen")) and not EMAIL.search(seg) and not re.search(r"\d{4,}", seg):
				# vorne im Dokument und mit Anschrift in derselben Zeile zählt mehr
				gewicht = (2 if PLZ_ORT.search(z) else 0) + (1 if i < 12 else 0) + (1 if len(_segmente(z)) > 1 else 0)
				kandidaten.append((gewicht, -i, seg, z))
	if kandidaten:
		kandidaten.sort(reverse=True)
		_g, _i, name, zeile = kandidaten[0]
		daten["name"] = re.sub(r"^(?:Absender|Von|From)\s*:\s*", "", name).strip(" ,")
		# Anschrift in derselben Zeile (Absenderzeile) oder in den Zeilen darunter
		idx = zeilen.index(zeile)
		umfeld = [zeile, *zeilen[idx + 1: idx + 4]]
		for z in umfeld:
			p = PLZ_ORT.search(z)
			if p and p.group(1) not in (eigene.get("plz") or []):
				daten["plz"], daten["ort"] = p.group(1), p.group(2).strip(" ,.")
				s = STRASSE.search(z[: p.start()] if z is zeile else z) or next((STRASSE.search(x) for x in umfeld if STRASSE.search(x)), None)
				if s:
					daten["strasse"] = s.group(1).strip(" ,")
				break

	ganz = "\n".join(zeilen)
	for m in IBAN.finditer(ganz):
		if iban_gueltig(m.group(1)) and not _eigen(m.group(1), eigene.get("ibans")):
			daten["iban"] = _kurz(m.group(1))
			break
	m = BIC.search(ganz)
	if m:
		daten["bic"] = m.group(1)
	for m in UST.finditer(ganz):
		if not _eigen(m.group(1), eigene.get("ust")):
			daten["ust_id"] = _kurz(m.group(1))
			break
	mails = [x.lower() for x in EMAIL.findall(ganz) if x.rsplit("@", 1)[-1].lower() not in (eigene.get("domains") or [])]
	if mails:
		daten["email"] = next((x for x in mails if re.match(r"(rechnung|buchhaltung|invoice|billing|faktura)", x)), mails[0])
	m = WEB.search(ganz)
	if m and not any(d in m.group(1).lower() for d in eigene.get("domains") or []):
		daten["web"] = m.group(1).lower()
	for m in TELEFON.finditer(ganz):
		daten["telefon"] = re.sub(r"\s+", " ", m.group(1)).strip()
		break
	return daten


def positionen(text):
	"""Positionszeilen der Rechnung: [{ bezeichnung, menge, einheit, einzelpreis, betrag, steuersatz }]. Eine Zeile zählt nur,
	wenn Menge × Einzelpreis den Betrag ergibt (dann ist sie sicher eine Position und keine Summen- oder Adresszeile)."""
	satz = 19.0 if re.search(r"\b19\s*%", text or "") else (7.0 if re.search(r"\b7\s*%", text or "") else 0.0)
	out = []
	for z in (text or "").splitlines():
		m = POSITION.match(z.strip())
		if not m:
			continue
		menge, preis, betrag = _zahl(m.group(3)), _zahl(m.group(5)), _zahl(m.group(6))
		if not menge or abs(round(menge * preis, 2) - betrag) > max(0.02, abs(betrag) * 0.005):
			continue
		out.append({"bezeichnung": m.group(2).strip()[:140], "menge": menge, "einheit": (m.group(4) or "").strip(".") or "Stk", "einzelpreis": preis, "betrag": betrag, "steuersatz": satz})
	return out


LEISTUNG = re.compile(r"(?:Liefer(?:datum|ung\s+am|tag)|Leistungs(?:datum|zeitraum|zeitpunkt)|Lieferung/Leistung|Delivery date|Service period)\s*[:.]?\s*(?:vom\s*)?(\d{1,2}\.\s?\d{1,2}\.\s?\d{2,4})(?:\s*(?:-|–|bis)\s*(\d{1,2}\.\s?\d{1,2}\.\s?\d{2,4}))?", re.I)
WIE_RECHNUNGSDATUM = re.compile(r"(?:Rechnungsdatum|Belegdatum)\s*(?:=|gleich|entspricht|ist(?:\s+gleich)?)\s*(?:dem\s+)?(?:Liefer|Leistungs)|(?:Liefer|Leistungs)(?:datum|zeitpunkt)\s*(?:=|gleich|entspricht|ist(?:\s+gleich)?)\s*(?:dem\s+)?(?:Rechnungs|Beleg)datum", re.I)


def leistung(text, rechnungsdatum=None):
	"""(von, bis) aus dem Liefer- oder Leistungsdatum im Text; auch „Leistungsdatum entspricht Rechnungsdatum“."""
	t = LEISTUNG.search(text or "")
	if t:
		von = _datum(t.group(1))
		return von, (_datum(t.group(2)) if t.group(2) else von)
	if WIE_RECHNUNGSDATUM.search(text or ""):
		return rechnungsdatum, rechnungsdatum
	return None, None


def lesen(text, eigene=None):
	"""Die Angaben einer PDF-Rechnung als dict wie `eingangsrechnung.lesen` (ohne Positionen) plus `lieferant_daten`."""
	text = text or ""
	steller = rechnungssteller(text, eigene)
	nr = NR.search(text)
	datum = DATUM_WOERTER.search(text)
	faellig = FAELLIG.search(text)
	bestellung = BESTELLUNG.search(text)
	netto, steuer, brutto = betraege(text)
	von, bis = leistung(text, _datum(datum.group(1)) if datum else None)
	gutschrift = bool(re.search(r"\bGutschrift\b|\bCredit note\b", text[:2000], re.I))
	return {
		"rechnungsnr": nr.group(1).strip(".") if nr else "",
		"art": "Gutschrift" if gutschrift else "Rechnung",
		"rechnungsdatum": _datum(datum.group(1)) if datum else None,
		"faellig_am": _datum(faellig.group(1)) if faellig else None,
		"leistung_von": von, "leistung_bis": bis,
		"lieferant_name": steller["name"],
		"lieferant_ust_id": steller["ust_id"],
		"email": steller["email"],
		"bestellreferenz": bestellung.group(1).strip(".") if bestellung else "",
		"waehrung": "EUR",
		"netto": netto, "steuer": steuer, "brutto": brutto,
		"iban": steller["iban"],
		"positionen": positionen(text),
		"lieferant_daten": steller,
	}
