"""Eingangsrechnungen: E-Rechnungen der Lieferanten einlesen.

Erkannt werden ZUGFeRD/Factur-X (PDF mit eingebetteter XML) und XRechnung (reine XML), jeweils in der Syntax CII
(UN/CEFACT Cross Industry Invoice) oder UBL (Invoice/CreditNote). Gelesen werden die Angaben, die für Prüfung und
Buchhaltung zählen: Rechnungssteller, Nummer, Datum, Fälligkeit, Beträge, IBAN, Bestellreferenz und Positionen.
Die XML wird ohne Netz und ohne externe Entitäten gelesen (keine XXE). Ein PDF ohne XML bleibt eine PDF-Rechnung,
die Angaben trägt man dann von Hand ein.
"""

import io
import re

import frappe
from frappe import _
from lxml import etree

from cnc_one.logic import erechnung_angaben

# Dateinamen der eingebetteten XML in ZUGFeRD/Factur-X/XRechnung-PDFs
XML_NAMEN = ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml", "zugferd_invoice.xml")
MAX_XML = 20 * 1024 * 1024


def _parser():
	return etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False, remove_comments=True)


def _baum(daten):
	if not daten or len(daten) > MAX_XML:
		return None
	try:
		return etree.fromstring(daten, _parser())
	except (etree.XMLSyntaxError, ValueError):
		return None


def syntax(baum):
	"""'CII', 'UBL' oder None."""
	if baum is None:
		return None
	name = etree.QName(baum).localname
	if name == "CrossIndustryInvoice":
		return "CII"
	if name in ("Invoice", "CreditNote") and "ubl" in (etree.QName(baum).namespace or "").lower():
		return "UBL"
	return None


def xml_aus_pdf(daten):
	"""Die eingebettete Rechnungs-XML eines PDFs (bytes) oder None."""
	if not daten or not daten.startswith(b"%PDF"):
		return None
	try:
		from pypdf import PdfReader

		anhaenge = PdfReader(io.BytesIO(daten)).attachments or {}
	except Exception:
		return None
	kandidaten = sorted(anhaenge, key=lambda n: (n.lower() not in XML_NAMEN, n))
	for name in kandidaten:
		if not name.lower().endswith(".xml"):
			continue
		for inhalt in anhaenge[name] or []:
			if syntax(_baum(inhalt)):
				return inhalt
	return None


def erkennen(name, daten):
	"""(format, xml) einer Datei: ('ZUGFeRD', xml) für ein PDF mit Rechnungs-XML, ('XRechnung', xml) für eine XML-Rechnung,
	sonst (None, None)."""
	n = (name or "").lower()
	if n.endswith(".pdf") or (daten or b"")[:4] == b"%PDF":
		xml = xml_aus_pdf(daten)
		return ("ZUGFeRD", xml) if xml else (None, None)
	if n.endswith(".xml") and syntax(_baum(daten)):
		return "XRechnung", daten
	return None, None


# ----------------------------------------------------------------- Lesen
def _x(el, pfad):
	"""Erster Text unter `pfad` (Elementnamen ohne Namensraum, mit / getrennt)."""
	if el is None:
		return ""
	treffer = el.xpath("./" + "/".join(f"*[local-name()='{t}']" for t in pfad.split("/")))
	return (treffer[0].text or "").strip() if treffer else ""


def _el(el, pfad):
	treffer = el.xpath("./" + "/".join(f"*[local-name()='{t}']" for t in pfad.split("/"))) if el is not None else []
	return treffer[0] if treffer else None


def _alle(el, pfad):
	return el.xpath("./" + "/".join(f"*[local-name()='{t}']" for t in pfad.split("/"))) if el is not None else []


def _zahl(text):
	try:
		return round(float((text or "0").replace(",", ".")), 4)
	except ValueError:
		return 0.0


def _datum(text):
	t = (text or "").strip()
	if re.fullmatch(r"\d{8}", t):
		return f"{t[:4]}-{t[4:6]}-{t[6:]}"
	if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", t):
		return t[:10]
	return None


# Mengeneinheiten der E-Rechnung (UN/ECE Rec. 20/21) → wie bei uns geschrieben; unbekannte Codes bleiben stehen
EINHEITEN = {
	"H87": "Stk", "C62": "Stk", "EA": "Stk", "PCE": "Stk", "XPP": "Stk", "XPC": "Stk", "PR": "Paar", "SET": "Satz", "LS": "pauschal",
	"KGM": "kg", "GRM": "g", "TNE": "t", "MTR": "m", "MMT": "mm", "CMT": "cm", "KMT": "km", "MTK": "m²", "MTQ": "m³",
	"LTR": "l", "HUR": "h", "MIN": "min", "DAY": "Tag", "XBX": "Karton", "XPK": "Paket", "XPA": "Paket",
}


def einheit(code):
	c = (code or "").strip()
	return EINHEITEN.get(c.upper(), c)


# Zahlungsbedingung als Text („30 Tage netto“, „zahlbar innerhalb 14 Tagen“, „14 Tage 2 % Skonto, 30 Tage netto“):
# das Nettoziel zählt, sonst die längste genannte Frist
_TAGE_NETTO = re.compile(r"(\d{1,3})\s*(?:Tage[n]?|days?)\s*(?:netto|rein|net|ohne\s+(?:Abzug|Skonto))|netto\s*(?:innerhalb\s+)?(\d{1,3})\s*(?:Tage[n]?|days?)", re.I)
_TAGE = re.compile(r"(\d{1,3})\s*(?:Tage[n]?|days?)\b", re.I)


def zahlungsziel_tage(text):
	"""Tage bis zur Fälligkeit aus einer Zahlungsbedingung oder None."""
	t = text or ""
	netto = [int(a or b) for a, b in _TAGE_NETTO.findall(t)]
	if netto:
		return max(netto)
	tage = [int(x) for x in _TAGE.findall(t) if 0 < int(x) <= 365]
	return max(tage) if tage and re.search(r"zahlbar|Zahlung|Zahlungsziel|payable|payment|innerhalb|netto", t, re.I) else None


def faellig_aus_bedingung(rechnungsdatum, text):
	"""Fälligkeit = Rechnungsdatum + Zahlungsziel aus dem Text (ISO-Datum) oder None."""
	tage = zahlungsziel_tage(text)
	if tage is None or not rechnungsdatum:
		return None
	from frappe.utils import add_days, getdate

	return str(add_days(getdate(rechnungsdatum), tage))


def _iban_aus(werte):
	from cnc_one.logic.rechnungstext import iban_gueltig

	for w in werte:
		w = re.sub(r"\s", "", w or "").upper()
		if w and iban_gueltig(w):
			return w
	return ""


def _cii(b):
	doc = _el(b, "ExchangedDocument")
	tx = _el(b, "SupplyChainTradeTransaction")
	agr = _el(tx, "ApplicableHeaderTradeAgreement")
	sett = _el(tx, "ApplicableHeaderTradeSettlement")
	seller = _el(agr, "SellerTradeParty")
	summe = _el(sett, "SpecifiedTradeSettlementHeaderMonetarySummation")
	ust = ""
	for reg in _alle(seller, "SpecifiedTaxRegistration/ID"):
		if (reg.get("schemeID") or "").upper() == "VA":
			ust = (reg.text or "").strip()
	steuer = sum(_zahl(t.text) for t in _alle(summe, "TaxTotalAmount") if not t.get("currencyID") or t.get("currencyID") == _x(sett, "InvoiceCurrencyCode"))
	angaben, leistung_von, leistung_bis = erechnung_angaben.cii(b)
	positionen = []
	for z in _alle(tx, "IncludedSupplyChainTradeLineItem"):
		menge_el = _el(z, "SpecifiedLineTradeDelivery/BilledQuantity")
		positionen.append({
			**erechnung_angaben.position_cii(z),
			"menge": _zahl(menge_el.text if menge_el is not None else "0"),
			"einheit": einheit(menge_el.get("unitCode", "")) if menge_el is not None else "",
			"betrag": _zahl(_x(z, "SpecifiedLineTradeSettlement/SpecifiedTradeSettlementLineMonetarySummation/LineTotalAmount")),
			"steuersatz": _zahl(_x(z, "SpecifiedLineTradeSettlement/ApplicableTradeTax/RateApplicablePercent")),
		})
	# Zahlungsangaben: es kann mehrere Zahlungswege und Bedingungen geben; IBAN auch als ProprietaryID
	konten = [k for pm in _alle(sett, "SpecifiedTradeSettlementPaymentMeans") for k in _alle(pm, "PayeePartyCreditorFinancialAccount")]
	iban = _iban_aus([_x(k, "IBANID") for k in konten] + [_x(k, "ProprietaryID") for k in konten])
	bedingungen = _alle(sett, "SpecifiedTradePaymentTerms")
	rechnungsdatum = _datum(_x(doc, "IssueDateTime/DateTimeString"))
	bedingung = " ".join(_x(t, "Description") for t in bedingungen).strip()
	faellig = next((d for d in (_datum(_x(t, "DueDateDateTime/DateTimeString")) for t in bedingungen) if d), None)
	return {
		"rechnungsnr": _x(doc, "ID"),
		"art": "Gutschrift" if _x(doc, "TypeCode") == "381" else "Rechnung",
		"leistung_von": leistung_von, "leistung_bis": leistung_bis, "angaben": angaben, "zahlbetrag": angaben["summen"]["zahlbar"],
		"rechnungsdatum": rechnungsdatum,
		"faellig_am": faellig or faellig_aus_bedingung(rechnungsdatum, bedingung),
		"zahlungsbedingung": bedingung,
		"lieferant_name": _x(seller, "Name"),
		"lieferant_ust_id": ust,
		"email": _x(seller, "URIUniversalCommunication/URIID") or _x(seller, "DefinedTradeContact/EmailURIUniversalCommunication/URIID"),
		"bestellreferenz": _x(agr, "BuyerOrderReferencedDocument/IssuerAssignedID"),
		"waehrung": _x(sett, "InvoiceCurrencyCode") or "EUR",
		"netto": _zahl(_x(summe, "TaxBasisTotalAmount")),
		"steuer": round(steuer, 2),
		"brutto": _zahl(_x(summe, "GrandTotalAmount")),
		"iban": iban,
		"positionen": positionen,
		"lieferant_daten": {
			"name": _x(seller, "Name"), "strasse": _x(seller, "PostalTradeAddress/LineOne"), "plz": _x(seller, "PostalTradeAddress/PostcodeCode"),
			"ort": _x(seller, "PostalTradeAddress/CityName"), "land": _x(seller, "PostalTradeAddress/CountryID") or "DE", "ust_id": ust,
			"email": _x(seller, "URIUniversalCommunication/URIID") or _x(seller, "DefinedTradeContact/EmailURIUniversalCommunication/URIID"),
			"telefon": _x(seller, "DefinedTradeContact/TelephoneUniversalCommunication/CompleteNumber"), "web": "",
			"iban": iban,
			"bic": next((b for b in (_x(pm, "PayeeSpecifiedCreditorFinancialInstitution/BICID") for pm in _alle(sett, "SpecifiedTradeSettlementPaymentMeans")) if b), ""),
		},
	}


def _ubl(b):
	gutschrift = etree.QName(b).localname == "CreditNote"
	party = _el(b, "AccountingSupplierParty/Party")
	summe = _el(b, "LegalMonetaryTotal")
	positionen = []
	for z in _alle(b, "CreditNoteLine" if gutschrift else "InvoiceLine"):
		menge_el = _el(z, "CreditedQuantity" if gutschrift else "InvoicedQuantity")
		positionen.append({
			**erechnung_angaben.position_ubl(z),
			"menge": _zahl(menge_el.text if menge_el is not None else "0"),
			"einheit": einheit(menge_el.get("unitCode", "")) if menge_el is not None else "",
			"betrag": _zahl(_x(z, "LineExtensionAmount")),
			"steuersatz": _zahl(_x(z, "Item/ClassifiedTaxCategory/Percent")),
		})
	waehrung = _x(b, "DocumentCurrencyCode")  # die Steuer kann zusätzlich in einer zweiten Währung angegeben sein
	steuer = sum(_zahl(t.text) for t in _alle(b, "TaxTotal/TaxAmount") if not t.get("currencyID") or not waehrung or t.get("currencyID") == waehrung)
	ust = erechnung_angaben.steuer_ids_ubl(party)[0]
	angaben, leistung_von, leistung_bis = erechnung_angaben.ubl(b)
	iban = _iban_aus([_x(pm, "PayeeFinancialAccount/ID") for pm in _alle(b, "PaymentMeans")])
	rechnungsdatum = _datum(_x(b, "IssueDate"))
	bedingung = " ".join(_x(t, "Note") for t in _alle(b, "PaymentTerms")).strip()
	faellig = _datum(_x(b, "DueDate")) or next((d for d in (_datum(_x(pm, "PaymentDueDate")) for pm in _alle(b, "PaymentMeans")) if d), None)
	return {
		"rechnungsnr": _x(b, "ID"),
		"art": "Gutschrift" if gutschrift or _x(b, "InvoiceTypeCode") == "381" else "Rechnung",
		"leistung_von": leistung_von, "leistung_bis": leistung_bis, "angaben": angaben, "zahlbetrag": angaben["summen"]["zahlbar"],
		"rechnungsdatum": rechnungsdatum,
		"faellig_am": faellig or faellig_aus_bedingung(rechnungsdatum, bedingung),
		"zahlungsbedingung": bedingung,
		"lieferant_name": _x(party, "PartyLegalEntity/RegistrationName") or _x(party, "PartyName/Name"),
		"lieferant_ust_id": ust,
		"email": _x(party, "Contact/ElectronicMail") or (_x(party, "EndpointID") if "@" in _x(party, "EndpointID") else ""),
		"bestellreferenz": _x(b, "OrderReference/ID"),
		"waehrung": _x(b, "DocumentCurrencyCode") or "EUR",
		"netto": _zahl(_x(summe, "TaxExclusiveAmount")),
		"steuer": round(steuer, 2),
		"brutto": _zahl(_x(summe, "TaxInclusiveAmount")) or _zahl(_x(summe, "PayableAmount")),
		"iban": iban,
		"positionen": positionen,
		"lieferant_daten": {
			"name": _x(party, "PartyLegalEntity/RegistrationName") or _x(party, "PartyName/Name"), "strasse": _x(party, "PostalAddress/StreetName"),
			"plz": _x(party, "PostalAddress/PostalZone"), "ort": _x(party, "PostalAddress/CityName"),
			"land": _x(party, "PostalAddress/Country/IdentificationCode") or "DE", "ust_id": ust,
			"email": _x(party, "Contact/ElectronicMail") or (_x(party, "EndpointID") if "@" in _x(party, "EndpointID") else ""),
			"telefon": _x(party, "Contact/Telephone"), "web": "",
			"iban": iban, "bic": next((x for x in (_x(pm, "PayeeFinancialAccount/FinancialInstitutionBranch/ID") for pm in _alle(b, "PaymentMeans")) if x), ""),
		},
	}


def lesen(xml):
	"""Die Angaben einer Rechnungs-XML (CII oder UBL) als dict; wirft bei unbekanntem Format."""
	b = _baum(xml)
	art = syntax(b)
	if art == "CII":
		return _cii(b)
	if art == "UBL":
		return _ubl(b)
	frappe.throw(_("Die Datei ist keine E-Rechnung (CII oder UBL)."))


# ----------------------------------------------------------------- Lieferant und Anlegen
def _ust(text):
	return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def lieferant_finden(ust_id="", email="", name="", freemail=()):
	"""Lieferant zur Rechnung: USt-IdNr., dann E-Mail-Adresse (auch weitere Adressen), dann Domain, dann gleicher Name."""
	if _ust(ust_id):
		for l, u in frappe.get_all("Lieferant", filters={"ust_id": ["is", "set"]}, fields=["name", "ust_id"], as_list=True):
			if _ust(u) == _ust(ust_id):
				return l
	from cnc_one.logic.mail import lieferant_zur_adresse

	l = lieferant_zur_adresse(email, freemail) if email else None
	if l:
		return l
	if (name or "").strip():
		r = frappe.db.sql("select name from `tabLieferant` where lower(lieferantenname) = %s limit 1", ((name or "").strip().lower(),))
		if r:
			return r[0][0]
	return None


def doppelt(lieferant, lieferant_name, rechnungsnr):
	"""Gibt es diese Rechnung schon (gleicher Rechnungssteller und gleiche Nummer)?"""
	if not rechnungsnr:
		return None
	filters = {"rechnungsnr": rechnungsnr}
	if lieferant:
		filters["lieferant"] = lieferant
	else:
		filters["lieferant_name"] = lieferant_name
	return frappe.db.get_value("Eingangsrechnung", filters, "name")


def eigene_angaben():
	"""Unsere Angaben als Rechnungsempfänger, die beim Lesen einer PDF-Rechnung nicht zum Rechnungssteller gehören."""
	from cnc_one.api.firma import firma_ui

	f = firma_ui()
	s = frappe.get_single("Mail Einstellungen")
	adressen = [f.get("email"), s.get("benutzer"), frappe.db.get_single_value("Rechnungspostfach", "benutzer") or ""]
	return {
		"namen": [x for x in (f.get("firmenname"), " ".join(x for x in (f.get("firmenname"), f.get("rechtsform")) if x)) if x],
		"ibans": [b["iban"] for b in f.get("banken") or []], "ust": [f.get("ustId")] if f.get("ustId") else [],
		"plz": [f.get("plz")] if f.get("plz") else [], "domains": sorted({a.rsplit("@", 1)[-1].lower() for a in adressen if a and "@" in a}),
	}


def aus_pdf(pdf_daten):
	"""Angaben einer PDF-Rechnung ohne XML aus dem Text (Heuristik) oder {}."""
	from cnc_one.logic import rechnungstext

	text = rechnungstext.pdf_text(pdf_daten) if pdf_daten else ""
	if len(text.strip()) < 40:
		return {}
	return rechnungstext.lesen(text, eigene_angaben())


def aus_pdf_ergaenzen(daten, pdf_daten):
	"""Ergänzt IBAN und Fälligkeit einer E-Rechnung aus dem Text der PDF, wenn sie in der XML fehlen. Liefert die Namen der
	ergänzten Angaben."""
	from cnc_one.logic import rechnungstext

	text = rechnungstext.pdf_text(pdf_daten) if pdf_daten else ""
	if len(text.strip()) < 40:
		return []
	ergaenzt = []
	if not daten.get("iban"):
		iban = rechnungstext.rechnungssteller(text, eigene_angaben()).get("iban")
		if iban:
			daten["iban"] = iban
			if isinstance(daten.get("lieferant_daten"), dict) and not daten["lieferant_daten"].get("iban"):
				daten["lieferant_daten"]["iban"] = iban
			ergaenzt.append(_("IBAN"))
	if not daten.get("faellig_am"):
		f = rechnungstext.FAELLIG.search(text)
		faellig = rechnungstext._datum(f.group(1)) if f else None
		if not faellig:
			zeile = next((z for z in text.splitlines() if re.search(r"Zahlungs(?:bedingung|ziel|kondition)|zahlbar|Tage\s+netto|days\s+net", z, re.I)), "")
			faellig = faellig_aus_bedingung(daten.get("rechnungsdatum"), zeile)
		if faellig:
			daten["faellig_am"] = faellig
			ergaenzt.append(_("Fälligkeit"))
	return ergaenzt


# Felder der Eingangsrechnung, die aus dem gelesenen dict kommen
KOPF = ("lieferant_name", "lieferant_ust_id", "rechnungsnr", "rechnungsdatum", "faellig_am", "leistung_von", "leistung_bis", "art", "netto", "steuer", "brutto", "zahlbetrag", "waehrung", "iban", "bestellreferenz")


def einlesen(xml, pdf_daten=None):
	"""(daten, hinweise): alle Angaben lesen (E-Rechnung aus der XML, sonst aus dem Text der PDF) und prüfen."""
	from cnc_one.logic import rechnungstext

	daten, hinweise = {}, []
	if xml:
		daten = lesen(xml)
		if pdf_daten and not (daten.get("iban") and daten.get("faellig_am")):
			ergaenzt = aus_pdf_ergaenzen(daten, pdf_daten)
			if ergaenzt:
				hinweise.append(_("Nicht in den E-Rechnungsdaten, aus dem Text der PDF ergänzt (bitte prüfen): {0}.").format(", ".join(ergaenzt)))
		hinweise += erechnung_angaben.pruefen(daten, eigene_angaben())
		if pdf_daten:
			hinweise += erechnung_angaben.pdf_abweichungen(daten, rechnungstext.pdf_text(pdf_daten, seiten=20))
		summe = round(sum(p["betrag"] for p in daten["positionen"]) + sum(z["betrag"] for z in daten["angaben"]["zuAbschlaege"]), 2)
		if daten["positionen"] and abs(summe - daten["netto"]) > 0.02:
			hinweise.append(_("Summe der Positionen mit Zu- und Abschlägen ({0}) weicht vom Nettobetrag ({1}) ab.").format(summe, daten["netto"]))
		if abs(round(daten["netto"] + daten["steuer"], 2) - daten["brutto"]) > 0.02:
			hinweise.append(_("Netto + Steuer ergibt nicht den Bruttobetrag."))
	elif pdf_daten:
		daten = aus_pdf(pdf_daten)
		if daten:
			hinweise.append(_("PDF-Rechnung ohne E-Rechnungsdaten: Angaben aus dem Text gelesen, bitte prüfen."))
			fehlt = [n for n, k in ((_("Rechnungsnummer"), "rechnungsnr"), (_("Rechnungsdatum"), "rechnungsdatum"), (_("Liefer- oder Leistungsdatum"), "leistung_von"), (_("Netto"), "netto"), (_("Umsatzsteuer"), "steuer"), (_("Brutto"), "brutto")) if not daten.get(k)]
			if fehlt:
				hinweise.append(_("Im PDF nicht erkannt, bitte nachsehen und eintragen: {0}.").format(", ".join(fehlt)))
			hinweise += erechnung_angaben.pdf_hinweis(daten)
	return daten, hinweise


def iban_geaendert(lieferant, iban, ausser=""):
	"""Warnung, wenn derselbe Lieferant bisher ein anderes Konto hatte (häufige Betrugsmasche)."""
	if not lieferant or not iban:
		return []
	frueher = {re.sub(r"\s", "", x or "").upper() for x in frappe.get_all("Eingangsrechnung", filters={"lieferant": lieferant, "status": ["in", ["Geprüft", "Bezahlt"]], "iban": ["is", "set"], "name": ["!=", ausser or ""]}, pluck="iban")}
	if not frueher or re.sub(r"\s", "", iban).upper() in frueher:
		return []
	return [_("Neue Bankverbindung: Bisher hatte dieser Lieferant eine andere IBAN. Bitte vor dem Bezahlen anrufen und nachfragen (bekannte Nummer, nicht die aus der Mail).")]


def felder(daten):
	"""Die Angaben als Felder des Doctypes. Leere Werte bleiben weg, zu lange Texte werden auf die Feldlänge gekürzt (alles
	Weitere steht in `angaben` und in der XML)."""
	return {k: (daten[k][:140] if isinstance(daten[k], str) else daten[k]) for k in KOPF if daten.get(k) not in (None, "")}


def zeile(p):
	"""Position ohne die Hilfswerte der Prüfung (beginnen mit _)."""
	return {k: v for k, v in p.items() if not k.startswith("_")}


def anlegen(format, xml=None, pdf_url="", xml_url="", mail=None, absender="", freemail=(), pdf_daten=None):
	"""Legt eine Eingangsrechnung an (Status Neu). Mit `xml` werden die Angaben gelesen; eine PDF-Rechnung ohne XML wird aus
	dem Text vorausgefüllt (`pdf_daten`) und von Hand geprüft. Liefert (doc, hinweis); eine schon vorhandene Rechnung wird
	nicht doppelt angelegt (doc ist dann None)."""
	daten, hinweise = einlesen(xml, pdf_daten)
	lieferant = lieferant_finden(daten.get("lieferant_ust_id"), daten.get("email") or absender, daten.get("lieferant_name"), freemail) if daten else (
		lieferant_finden("", absender, "", freemail) if absender else None)
	vorhanden = doppelt(lieferant, daten.get("lieferant_name"), daten.get("rechnungsnr"))
	if vorhanden:
		alt = frappe.db.get_value("Eingangsrechnung", vorhanden, "brutto") or 0
		if daten.get("brutto") and abs(alt - daten["brutto"]) > 0.005:
			from cnc_one.logic.rechnung import euro

			return None, _("Achtung: Rechnung {0} gibt es schon ({1}), aber mit anderem Betrag ({2} statt jetzt {3}). Das kann eine Korrektur sein; bitte prüfen.").format(daten.get("rechnungsnr"), vorhanden, euro(alt), euro(daten["brutto"]))
		return None, _("Rechnung {0} gibt es schon ({1}).").format(daten.get("rechnungsnr"), vorhanden)
	hinweise += iban_geaendert(lieferant, daten.get("iban"))
	if daten and not lieferant:
		hinweise.append(_("Rechnungssteller {0} ist noch kein Lieferant.").format(daten.get("lieferant_name") or "?"))
	doc = frappe.get_doc({
		"doctype": "Eingangsrechnung", "status": "Neu", "format": format, "lieferant": lieferant,
		**felder(daten), "angaben": frappe.as_json(daten["angaben"]) if daten.get("angaben") else None,
		# bei PDF-Rechnungen ist der gelesene Name nur geraten: ist der Lieferant bekannt, gilt sein Name
		"lieferant_name": (frappe.db.get_value("Lieferant", lieferant, "lieferantenname") if lieferant and not xml else (daten.get("lieferant_name") or "")[:140])
		or (frappe.db.get_value("Lieferant", lieferant, "lieferantenname") if lieferant else ""),
		"mail": mail, "pdf_datei": pdf_url, "xml_datei": xml_url, "pruefhinweise": "\n".join(hinweise),
		"lieferant_daten": frappe.as_json(daten.get("lieferant_daten")) if daten.get("lieferant_daten") and not lieferant else None,
	})
	for p in daten.get("positionen") or []:
		doc.append("positionen", zeile(p))
	doc.insert(ignore_permissions=True)
	# die Dateien hängen auch an der Eingangsrechnung (DMS: Art Rechnung, Aufbewahrung wie Buchungsbelege)
	neu = {f: datei_anhaengen(doc, u) for f, u in (("pdf_datei", pdf_url), ("xml_datei", xml_url)) if u}
	if neu:
		doc.db_set(neu, update_modified=False)
	return doc, ""


def datei_anhaengen(doc, url):
	"""Eine vorhandene Datei (z. B. Mail-Anhang) zusätzlich an die Eingangsrechnung hängen; liefert deren Adresse."""
	quelle = frappe.db.get_value("File", {"file_url": url}, "name")
	if not quelle:
		return url
	vorhanden = frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": doc.doctype, "attached_to_name": doc.name}, "file_url")
	if vorhanden:
		return vorhanden
	return frappe.get_doc("File", quelle).create_attachment_copy(doc.doctype, doc.name, ignore_permissions=True).file_url
