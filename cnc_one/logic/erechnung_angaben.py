"""E-Rechnungen vollständig lesen: weitere Angaben neben Kopf und Summen, jede einzelne Angabe der XML als Liste, eingebettete
Anlagen und die Prüfung, ob die Pflichtangaben einer Rechnung da sind (§ 14 Abs. 4 UStG). Ohne Datenbankzugriff."""

import base64
import re

from lxml import etree

# Art der Rechnung (UNTDID 1001), soweit in der E-Rechnung gebräuchlich
TYPEN = {
	"326": "Teilrechnung", "380": "Rechnung", "381": "Gutschrift", "384": "Rechnungskorrektur", "386": "Anzahlungsrechnung", "389": "Gutschrift im Abrechnungsverfahren (Selbstfakturierung)",
	"261": "Gutschrift im Abrechnungsverfahren (Selbstfakturierung)", "875": "Abschlagsrechnung (Bau)", "876": "Teilschlussrechnung (Bau)", "877": "Schlussrechnung (Bau)", "751": "Buchungshilfe, keine Rechnung",
}
# Umsatzsteuerkategorie (UNTDID 5305)
KATEGORIEN = {
	"S": "Umsatzsteuer", "Z": "Nullsatz", "E": "steuerbefreit", "AE": "Steuerschuldnerschaft des Leistungsempfängers (Reverse Charge)", "K": "innergemeinschaftliche Lieferung",
	"G": "Ausfuhr, steuerfrei", "O": "nicht steuerbar", "L": "IGIC (Kanaren)", "M": "IPSI (Ceuta, Melilla)",
}
ZAHLWEGE = {
	"1": "nicht festgelegt", "10": "Bar", "20": "Scheck", "30": "Überweisung", "31": "Lastschrift", "42": "Zahlung auf Konto", "48": "Karte", "49": "Lastschrift", "54": "Kreditkarte", "55": "Debitkarte",
	"57": "Dauerauftrag", "58": "SEPA-Überweisung", "59": "SEPA-Lastschrift", "68": "Online-Zahlung", "97": "Verrechnung",
}
LASTSCHRIFT = ("31", "49", "59")
# Dateien, die eine E-Rechnung als Anlage tragen darf (EN 16931); anderes wird nicht angeboten
ANLAGEN = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "csv": "text/csv", "xml": "text/xml",
	"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "ods": "application/vnd.oasis.opendocument.spreadsheet"}
KLEINBETRAG = 250


def _x(el, pfad):
	from cnc_one.logic.eingangsrechnung import _x as lesen

	return lesen(el, pfad)


def _alle(el, pfad):
	from cnc_one.logic.eingangsrechnung import _alle as lesen

	return lesen(el, pfad)


def _el(el, pfad):
	r = _alle(el, pfad)
	return r[0] if r else None


def _zahl(t):
	from cnc_one.logic.eingangsrechnung import _zahl as lesen

	return lesen(t)


def _datum(t):
	from cnc_one.logic.eingangsrechnung import _datum as lesen

	return lesen(t)


def _texte(el, pfad):
	return [t for t in ((e.text or "").strip() for e in _alle(el, pfad)) if t]


def _spanne(tage):
	tage = sorted(t for t in tage if t)
	return (tage[0], tage[-1]) if tage else (None, None)


# „#SKONTO#TAGE=14#PROZENT=2.00#“ (Schreibweise der XRechnung), auch mit BASISBETRAG
_SKONTO = re.compile(r"#SKONTO#TAGE=(\d+)#PROZENT=([\d.]+)#(?:BASISBETRAG=(-?[\d.]+)#)?", re.I)
_SKONTO_TEXT = re.compile(r"(\d{1,3})\s*Tage[n]?\D{0,25}?(\d{1,2}(?:[.,]\d{1,2})?)\s*%\s*Skonto|(\d{1,2}(?:[.,]\d{1,2})?)\s*%\s*Skonto\D{0,40}?(\d{1,3})\s*Tage", re.I)


def skonto_aus_text(text):
	"""[{ tage, prozent }] aus der Zahlungsbedingung."""
	out = [{"tage": int(t), "prozent": float(p)} for t, p, _b in _SKONTO.findall(text or "")]
	if not out:
		for a, b, c, d in _SKONTO_TEXT.findall(text or ""):
			out.append({"tage": int(a or d), "prozent": float((b or c).replace(",", "."))})
	return out


def _leer():
	return {
		"typ": "", "typText": "", "profil": "", "empfaenger": {}, "steuernummer": "", "rechtliches": "", "steuern": [], "zuAbschlaege": [], "summen": {},
		"zahlung": {"bedingung": "", "skonto": [], "wege": [], "verwendungszweck": "", "mandat": "", "glaeubigerId": "", "empfaenger": ""},
		"bezuege": {"auftrag": "", "vertrag": "", "projekt": "", "kaeuferreferenz": "", "lieferscheine": [], "vorrechnungen": [], "lieferort": ""},
		"hinweise": [], "anlagen": [],
	}


def _zeilentext(beschreibung, notizen, merkmale, zuschlaege, bestellpos):
	from cnc_one.logic.rechnung import euro

	z = [beschreibung, *notizen, *(f"{n}: {w}" for n, w in merkmale if n and w)]
	z += [f"{'Zuschlag' if b >= 0 else 'Abschlag'} {g}: {euro(b)}".replace("  ", " ") for g, b in zuschlaege]
	if bestellpos:
		z.append(f"Bestellposition {bestellpos}")
	return "\n".join(t for t in z if t)


def _kurz(name):
	"""Eine lange Bezeichnung passt nicht ins Feld (140 Zeichen): gekürzt, der volle Text steht in der Beschreibung."""
	name = " ".join((name or "").split())
	return (name, "") if len(name) <= 140 else (name[:137] + "…", name)


# ----------------------------------------------------------------- CII (ZUGFeRD, XRechnung CII)
def _partei_cii(p):
	out = {
		"name": _x(p, "Name"), "nummer": _x(p, "ID") or _x(p, "GlobalID"), "strasse": _x(p, "PostalTradeAddress/LineOne"),
		"zusatz": ", ".join(t for t in (_x(p, "PostalTradeAddress/LineTwo"), _x(p, "PostalTradeAddress/LineThree")) if t),
		"plz": _x(p, "PostalTradeAddress/PostcodeCode"), "ort": _x(p, "PostalTradeAddress/CityName"), "land": _x(p, "PostalTradeAddress/CountryID"),
		"email": _x(p, "URIUniversalCommunication/URIID") or _x(p, "DefinedTradeContact/EmailURIUniversalCommunication/URIID"), "ansprechpartner": _x(p, "DefinedTradeContact/PersonName"),
		"ust_id": "", "steuernummer": "",
	}
	for reg in _alle(p, "SpecifiedTaxRegistration/ID"):
		s = (reg.get("schemeID") or "").upper()
		if s in ("VA", "FC"):
			out["ust_id" if s == "VA" else "steuernummer"] = (reg.text or "").strip()
	return out


def _za_cii(el):
	"""Zu- oder Abschlag: { art, betrag (Abschlag negativ), satz, grund }"""
	zu = _x(el, "ChargeIndicator/Indicator").lower() == "true"
	b = abs(_zahl(_x(el, "ActualAmount"))) if not zu else _zahl(_x(el, "ActualAmount"))
	return {"art": "Zuschlag" if zu else "Abschlag", "betrag": round(b if zu else -b, 2), "satz": _zahl(_x(el, "CalculationPercent")), "grund": _x(el, "Reason") or _x(el, "ReasonCode")}


def position_cii(z):
	name, voll = _kurz(_x(z, "SpecifiedTradeProduct/Name"))
	basis = _zahl(_x(z, "SpecifiedLineTradeAgreement/NetPriceProductTradePrice/BasisQuantity")) or 1  # Preis je 100 Stück u. Ä.
	za = [_za_cii(e) for e in _alle(z, "SpecifiedLineTradeSettlement/SpecifiedTradeAllowanceCharge")]
	merkmale = [(_x(m, "Description"), _x(m, "Value")) for m in _alle(z, "SpecifiedTradeProduct/ApplicableProductCharacteristic")]
	return {
		"bezeichnung": name, "artikelnr": (_x(z, "SpecifiedTradeProduct/SellerAssignedID") or _x(z, "SpecifiedTradeProduct/BuyerAssignedID"))[:140],
		"beschreibung": _zeilentext("\n".join(t for t in (voll, _x(z, "SpecifiedTradeProduct/Description")) if t), _texte(z, "AssociatedDocumentLineDocument/IncludedNote/Content"), merkmale,
			[(x["grund"], x["betrag"]) for x in za], _x(z, "SpecifiedLineTradeAgreement/BuyerOrderReferencedDocument/LineID")),
		"einzelpreis": round(_zahl(_x(z, "SpecifiedLineTradeAgreement/NetPriceProductTradePrice/ChargeAmount")) / basis, 6),
		"_zuschlag": round(sum(x["betrag"] for x in za), 2), "_kategorie": _x(z, "SpecifiedLineTradeSettlement/ApplicableTradeTax/CategoryCode"),
	}


def cii(b):
	"""(angaben, leistung_von, leistung_bis) einer CII-Rechnung."""
	a = _leer()
	doc, tx = _el(b, "ExchangedDocument"), _el(b, "SupplyChainTradeTransaction")
	agr, lief, sett = _el(tx, "ApplicableHeaderTradeAgreement"), _el(tx, "ApplicableHeaderTradeDelivery"), _el(tx, "ApplicableHeaderTradeSettlement")
	seller, summe = _el(agr, "SellerTradeParty"), _el(sett, "SpecifiedTradeSettlementHeaderMonetarySummation")
	a["typ"] = _x(doc, "TypeCode")
	a["profil"] = _x(b, "ExchangedDocumentContext/GuidelineSpecifiedDocumentContextParameter/ID")
	a["empfaenger"] = _partei_cii(_el(agr, "BuyerTradeParty"))
	a["steuernummer"] = _partei_cii(seller)["steuernummer"]
	a["rechtliches"] = "\n".join(_texte(seller, "Description"))
	a["hinweise"] = _texte(doc, "IncludedNote/Content")
	w = _x(sett, "InvoiceCurrencyCode")
	a["steuern"] = [{
		"kategorie": _x(t, "CategoryCode"), "satz": _zahl(_x(t, "RateApplicablePercent")), "basis": _zahl(_x(t, "BasisAmount")), "betrag": _zahl(_x(t, "CalculatedAmount")),
		"grund": _x(t, "ExemptionReason") or _x(t, "ExemptionReasonCode"),
	} for t in _alle(sett, "ApplicableTradeTax")]
	a["zuAbschlaege"] = [_za_cii(e) for e in _alle(sett, "SpecifiedTradeAllowanceCharge")]
	a["zuAbschlaege"] += [{"art": "Zuschlag", "betrag": _zahl(_x(e, "AppliedAmount")), "satz": 0, "grund": _x(e, "Description")} for e in _alle(sett, "SpecifiedLogisticsServiceCharge")]
	a["summen"] = {k: _zahl(_x(summe, f)) for k, f in (("positionen", "LineTotalAmount"), ("zuschlaege", "ChargeTotalAmount"), ("abschlaege", "AllowanceTotalAmount"),
		("bezahlt", "TotalPrepaidAmount"), ("rundung", "RoundingAmount"))}
	a["summen"]["zahlbar"] = _zahl(_x(summe, "DuePayableAmount")) if _x(summe, "DuePayableAmount") else None
	terms = _alle(sett, "SpecifiedTradePaymentTerms")
	bedingung = "\n".join(_x(t, "Description") for t in terms).strip()
	skonto = [{"tage": int(_zahl(_x(d, "BasisPeriodMeasure"))), "prozent": _zahl(_x(d, "CalculationPercent"))} for t in terms for d in _alle(t, "ApplicableTradePaymentDiscountTerms")]
	a["zahlung"] = {
		"bedingung": bedingung, "skonto": [s for s in skonto if s["prozent"]] or skonto_aus_text(bedingung),
		"wege": [{
			"code": _x(p, "TypeCode"), "text": _x(p, "Information") or ZAHLWEGE.get(_x(p, "TypeCode"), ""), "iban": _x(p, "PayeePartyCreditorFinancialAccount/IBANID") or _x(p, "PayeePartyCreditorFinancialAccount/ProprietaryID"),
			"kontoinhaber": _x(p, "PayeePartyCreditorFinancialAccount/AccountName"), "bic": _x(p, "PayeeSpecifiedCreditorFinancialInstitution/BICID"), "unserKonto": _x(p, "PayerPartyDebtorFinancialAccount/IBANID"),
		} for p in _alle(sett, "SpecifiedTradeSettlementPaymentMeans")],
		"verwendungszweck": _x(sett, "PaymentReference"), "mandat": next((m for m in (_x(t, "DirectDebitMandateID") for t in terms) if m), ""),
		"glaeubigerId": _x(sett, "CreditorReferenceID"), "empfaenger": _x(sett, "PayeeTradeParty/Name"),
	}
	ort = _partei_cii(_el(lief, "ShipToTradeParty"))
	a["bezuege"] = {
		"auftrag": _x(agr, "SellerOrderReferencedDocument/IssuerAssignedID"), "vertrag": _x(agr, "ContractReferencedDocument/IssuerAssignedID"),
		"projekt": _x(agr, "SpecifiedProcuringProject/ID") or _x(agr, "SpecifiedProcuringProject/Name"), "kaeuferreferenz": _x(agr, "BuyerReference"),
		"lieferscheine": list(dict.fromkeys(_texte(lief, "DespatchAdviceReferencedDocument/IssuerAssignedID") + _texte(tx, "IncludedSupplyChainTradeLineItem/SpecifiedLineTradeDelivery/DespatchAdviceReferencedDocument/IssuerAssignedID"))),
		"vorrechnungen": [{"nummer": _x(e, "IssuerAssignedID"), "datum": _datum(_x(e, "FormattedIssueDateTime/DateTimeString"))} for e in _alle(sett, "InvoiceReferencedDocument")],
		"lieferort": ", ".join(t for t in (ort["name"], ort["strasse"], f"{ort['plz']} {ort['ort']}".strip()) if t),
	}
	kopf = [_datum(_x(lief, "ActualDeliverySupplyChainEvent/OccurrenceDateTime/DateTimeString"))]
	zeit = [_datum(_x(sett, f"BillingSpecifiedPeriod/{f}/DateTimeString")) for f in ("StartDateTime", "EndDateTime")]
	zeilen = [_datum((e.text or "")) for p in ("SpecifiedLineTradeDelivery/ActualDeliverySupplyChainEvent/OccurrenceDateTime/DateTimeString",
		"SpecifiedLineTradeSettlement/BillingSpecifiedPeriod/StartDateTime/DateTimeString", "SpecifiedLineTradeSettlement/BillingSpecifiedPeriod/EndDateTime/DateTimeString") for e in _alle(tx, f"IncludedSupplyChainTradeLineItem/{p}")]
	return _fertig(a, w), *_spanne(zeit if any(zeit) else kopf if any(kopf) else zeilen)


# ----------------------------------------------------------------- UBL (XRechnung UBL, Peppol)
def steuer_ids_ubl(p):
	"""(USt-IdNr., Steuernummer) einer Partei: das Schema VAT ist die USt-IdNr., alles andere die Steuernummer."""
	ust, nr = "", ""
	for t in _alle(p, "PartyTaxScheme"):
		if _x(t, "TaxScheme/ID").upper() in ("VAT", ""):
			ust = ust or _x(t, "CompanyID")
		else:
			nr = nr or _x(t, "CompanyID")
	return ust, nr


def _partei_ubl(p):
	ust, nr = steuer_ids_ubl(p)
	return {
		"name": _x(p, "PartyLegalEntity/RegistrationName") or _x(p, "PartyName/Name"), "nummer": _x(p, "PartyIdentification/ID"), "strasse": _x(p, "PostalAddress/StreetName"),
		"zusatz": ", ".join(t for t in (_x(p, "PostalAddress/AdditionalStreetName"), _x(p, "PostalAddress/AddressLine/Line")) if t), "plz": _x(p, "PostalAddress/PostalZone"),
		"ort": _x(p, "PostalAddress/CityName"), "land": _x(p, "PostalAddress/Country/IdentificationCode"), "email": _x(p, "Contact/ElectronicMail"), "ansprechpartner": _x(p, "Contact/Name"),
		"ust_id": ust, "steuernummer": nr,
	}


def _za_ubl(el):
	zu = _x(el, "ChargeIndicator").lower() == "true"
	b = _zahl(_x(el, "Amount"))
	return {"art": "Zuschlag" if zu else "Abschlag", "betrag": round(b if zu else -abs(b), 2), "satz": _zahl(_x(el, "MultiplierFactorNumeric")), "grund": _x(el, "AllowanceChargeReason") or _x(el, "AllowanceChargeReasonCode")}


def position_ubl(z):
	name, voll = _kurz(_x(z, "Item/Name"))
	basis = _zahl(_x(z, "Price/BaseQuantity")) or 1
	za = [_za_ubl(e) for e in _alle(z, "AllowanceCharge")]
	merkmale = [(_x(m, "Name"), _x(m, "Value")) for m in _alle(z, "Item/AdditionalItemProperty")]
	return {
		"bezeichnung": name, "artikelnr": (_x(z, "Item/SellersItemIdentification/ID") or _x(z, "Item/BuyersItemIdentification/ID"))[:140],
		"beschreibung": _zeilentext("\n".join(t for t in (voll, _x(z, "Item/Description")) if t), _texte(z, "Note"), merkmale, [(x["grund"], x["betrag"]) for x in za], _x(z, "OrderLineReference/LineID")),
		"einzelpreis": round(_zahl(_x(z, "Price/PriceAmount")) / basis, 6),
		"_zuschlag": round(sum(x["betrag"] for x in za), 2), "_kategorie": _x(z, "Item/ClassifiedTaxCategory/ID"),
	}


def ubl(b):
	a = _leer()
	gutschrift = etree.QName(b).localname == "CreditNote"
	seller, summe = _el(b, "AccountingSupplierParty/Party"), _el(b, "LegalMonetaryTotal")
	w = _x(b, "DocumentCurrencyCode")
	a["typ"] = _x(b, "CreditNoteTypeCode" if gutschrift else "InvoiceTypeCode") or ("381" if gutschrift else "380")
	a["profil"] = _x(b, "CustomizationID")
	a["empfaenger"] = _partei_ubl(_el(b, "AccountingCustomerParty/Party"))
	a["steuernummer"] = steuer_ids_ubl(seller)[1]
	a["rechtliches"] = _x(seller, "PartyLegalEntity/CompanyLegalForm")
	a["hinweise"] = _texte(b, "Note")
	for t in _alle(b, "TaxTotal"):
		for u in _alle(t, "TaxSubtotal"):
			a["steuern"].append({"kategorie": _x(u, "TaxCategory/ID"), "satz": _zahl(_x(u, "TaxCategory/Percent")), "basis": _zahl(_x(u, "TaxableAmount")), "betrag": _zahl(_x(u, "TaxAmount")),
				"grund": _x(u, "TaxCategory/TaxExemptionReason") or _x(u, "TaxCategory/TaxExemptionReasonCode")})
	a["zuAbschlaege"] = [_za_ubl(e) for e in _alle(b, "AllowanceCharge")]
	a["summen"] = {k: _zahl(_x(summe, f)) for k, f in (("positionen", "LineExtensionAmount"), ("zuschlaege", "ChargeTotalAmount"), ("abschlaege", "AllowanceTotalAmount"),
		("bezahlt", "PrepaidAmount"), ("rundung", "PayableRoundingAmount"))}
	a["summen"]["zahlbar"] = _zahl(_x(summe, "PayableAmount")) if _x(summe, "PayableAmount") else None
	bedingung = "\n".join(_x(t, "Note") for t in _alle(b, "PaymentTerms")).strip()
	wege = _alle(b, "PaymentMeans")
	a["zahlung"] = {
		"bedingung": bedingung, "skonto": skonto_aus_text(bedingung),
		"wege": [{
			"code": _x(p, "PaymentMeansCode"), "text": ZAHLWEGE.get(_x(p, "PaymentMeansCode"), ""), "iban": _x(p, "PayeeFinancialAccount/ID"), "kontoinhaber": _x(p, "PayeeFinancialAccount/Name"),
			"bic": _x(p, "PayeeFinancialAccount/FinancialInstitutionBranch/ID"), "unserKonto": _x(p, "PaymentMandate/PayerFinancialAccount/ID"),
		} for p in wege],
		"verwendungszweck": next((t for t in (_x(p, "PaymentID") for p in wege) if t), ""), "mandat": next((t for t in (_x(p, "PaymentMandate/ID") for p in wege) if t), ""),
		"glaeubigerId": next(((e.text or "").strip() for e in _alle(b, "AccountingSupplierParty/Party/PartyIdentification/ID") if (e.get("schemeID") or "").upper() == "SEPA"), ""),
		"empfaenger": _x(b, "PayeeParty/PartyName/Name"),
	}
	ort = "Delivery/DeliveryLocation/Address"
	a["bezuege"] = {
		"auftrag": _x(b, "OrderReference/SalesOrderID"), "vertrag": _x(b, "ContractDocumentReference/ID"), "projekt": _x(b, "ProjectReference/ID"), "kaeuferreferenz": _x(b, "BuyerReference"),
		"lieferscheine": _texte(b, "DespatchDocumentReference/ID"),
		"vorrechnungen": [{"nummer": _x(e, "ID"), "datum": _datum(_x(e, "IssueDate"))} for e in _alle(b, "BillingReference/InvoiceDocumentReference")],
		"lieferort": ", ".join(t for t in (_x(b, "Delivery/DeliveryParty/PartyName/Name"), _x(b, f"{ort}/StreetName"), f"{_x(b, f'{ort}/PostalZone')} {_x(b, f'{ort}/CityName')}".strip()) if t),
	}
	zeile = "CreditNoteLine" if gutschrift else "InvoiceLine"
	kopf = [_datum(t) for t in _texte(b, "Delivery/ActualDeliveryDate")]
	zeit = [_datum(_x(b, f"InvoicePeriod/{f}")) for f in ("StartDate", "EndDate")]
	zeilen = [_datum(t) for f in ("StartDate", "EndDate") for t in _texte(b, f"{zeile}/InvoicePeriod/{f}")]
	return _fertig(a, w), *_spanne(zeit if any(zeit) else kopf if any(kopf) else zeilen)


def _fertig(a, waehrung):
	a["typText"] = TYPEN.get(a["typ"], f"Art {a['typ']}" if a["typ"] else "")
	a["waehrung"] = waehrung
	for s in a["steuern"]:
		s["text"] = KATEGORIEN.get(s["kategorie"], s["kategorie"])
	return a


# ----------------------------------------------------------------- Anlagen
def anlagen(baum):
	"""[(Dateiname, Beschreibung, Inhalt oder None)] der in der XML mitgeschickten Anlagen (None: nicht erlaubte Dateiart oder nur Verweis)."""
	out = []
	for el in baum.iter():
		if not isinstance(el.tag, str) or etree.QName(el).localname not in ("AttachmentBinaryObject", "EmbeddedDocumentBinaryObject"):
			continue
		eltern = el.getparent() if etree.QName(el).localname == "AttachmentBinaryObject" else el.getparent().getparent()
		name = re.sub(r'[\\/:*?"<>|\r\n]+', "_", el.get("filename") or "").strip() or f"Anlage {len(out) + 1}"
		text = _x(eltern, "Name") or _x(eltern, "DocumentDescription") or _x(eltern, "IssuerAssignedID") or _x(eltern, "ID")
		inhalt = None
		if name.rsplit(".", 1)[-1].lower() in ANLAGEN:
			try:
				inhalt = base64.b64decode("".join((el.text or "").split()), validate=True)
			except ValueError:
				inhalt = None
		out.append((name[:140], text, inhalt))
	return out


# ----------------------------------------------------------------- jede einzelne Angabe der XML
GRUPPEN = {
	"ExchangedDocumentContext": "Format", "ExchangedDocument": "Rechnung", "IncludedSupplyChainTradeLineItem": "Position", "InvoiceLine": "Position", "CreditNoteLine": "Position",
	"SellerTradeParty": "Rechnungssteller", "AccountingSupplierParty": "Rechnungssteller", "BuyerTradeParty": "Rechnungsempfänger", "AccountingCustomerParty": "Rechnungsempfänger",
	"ApplicableHeaderTradeAgreement": "Bestellung und Bezüge", "OrderReference": "Bestellung und Bezüge", "BillingReference": "Bezug auf andere Rechnung", "InvoiceReferencedDocument": "Bezug auf andere Rechnung",
	"ApplicableHeaderTradeDelivery": "Lieferung", "Delivery": "Lieferung", "DespatchDocumentReference": "Lieferung", "InvoicePeriod": "Leistungszeitraum", "BillingSpecifiedPeriod": "Leistungszeitraum",
	"SpecifiedTradeSettlementPaymentMeans": "Zahlung", "SpecifiedTradePaymentTerms": "Zahlung", "PaymentMeans": "Zahlung", "PaymentTerms": "Zahlung", "PayeeTradeParty": "Zahlungsempfänger", "PayeeParty": "Zahlungsempfänger",
	"ApplicableTradeTax": "Umsatzsteuer", "TaxTotal": "Umsatzsteuer", "SpecifiedTradeAllowanceCharge": "Zu- und Abschläge", "AllowanceCharge": "Zu- und Abschläge", "SpecifiedLogisticsServiceCharge": "Zu- und Abschläge",
	"SpecifiedTradeSettlementHeaderMonetarySummation": "Summen", "LegalMonetaryTotal": "Summen", "ApplicableHeaderTradeSettlement": "Zahlung", "AdditionalReferencedDocument": "Anlagen und Verweise",
	"AdditionalDocumentReference": "Anlagen und Verweise",
}
NAMEN = {
	"Name": "Name", "TypeCode": "Art (Code)", "InvoiceTypeCode": "Art (Code)", "CreditNoteTypeCode": "Art (Code)", "IssueDate": "Rechnungsdatum", "IssueDateTime": "Rechnungsdatum", "DueDate": "Fällig am", "DueDateDateTime": "Fällig am",
	"Content": "Text", "Note": "Text", "PostcodeCode": "PLZ", "PostalZone": "PLZ", "LineOne": "Straße", "StreetName": "Straße", "LineTwo": "Adresszusatz", "LineThree": "Adresszusatz", "AdditionalStreetName": "Adresszusatz",
	"CityName": "Ort", "CountryID": "Land", "IdentificationCode": "Land", "PersonName": "Ansprechpartner", "CompleteNumber": "Telefon", "Telephone": "Telefon", "ElectronicMail": "E-Mail", "URIID": "E-Mail", "EndpointID": "Elektronische Adresse",
	"RegistrationName": "Firmenname", "CompanyID": "Steuer- oder Registernummer", "CompanyLegalForm": "Rechtliche Angaben", "Description": "Beschreibung", "LineID": "Positionsnummer", "SellerAssignedID": "Artikelnummer", "BuyerAssignedID": "Unsere Artikelnummer",
	"IssuerAssignedID": "Nummer", "ChargeAmount": "Preis", "PriceAmount": "Preis", "BasisQuantity": "Preis gilt je", "BaseQuantity": "Preis gilt je", "BilledQuantity": "Menge", "InvoicedQuantity": "Menge", "CreditedQuantity": "Menge",
	"LineTotalAmount": "Summe der Positionen", "LineExtensionAmount": "Betrag netto", "CategoryCode": "Steuerart", "RateApplicablePercent": "Steuersatz %", "Percent": "Steuersatz %", "CalculatedAmount": "Steuerbetrag", "TaxAmount": "Steuerbetrag",
	"BasisAmount": "Grundbetrag", "TaxableAmount": "Grundbetrag", "ExemptionReason": "Grund der Steuerbefreiung", "TaxExemptionReason": "Grund der Steuerbefreiung", "ActualAmount": "Betrag", "Amount": "Betrag", "Reason": "Grund", "AllowanceChargeReason": "Grund",
	"Indicator": "Zuschlag (true) oder Abschlag (false)", "ChargeIndicator": "Zuschlag (true) oder Abschlag (false)", "TaxBasisTotalAmount": "Netto", "TaxExclusiveAmount": "Netto", "TaxTotalAmount": "Umsatzsteuer", "GrandTotalAmount": "Brutto",
	"TaxInclusiveAmount": "Brutto", "DuePayableAmount": "Zahlbetrag", "PayableAmount": "Zahlbetrag", "TotalPrepaidAmount": "Schon bezahlt", "PrepaidAmount": "Schon bezahlt", "ChargeTotalAmount": "Zuschläge", "AllowanceTotalAmount": "Abschläge",
	"IBANID": "IBAN", "BICID": "BIC", "AccountName": "Kontoinhaber", "PaymentReference": "Verwendungszweck", "PaymentID": "Verwendungszweck", "InvoiceCurrencyCode": "Währung", "DocumentCurrencyCode": "Währung", "BuyerReference": "Käuferreferenz",
	"PaymentMeansCode": "Zahlungsweg (Code)", "Information": "Zahlungsweg", "CreditorReferenceID": "Gläubiger-ID", "DirectDebitMandateID": "Mandatsreferenz", "ActualDeliveryDate": "Lieferdatum", "OccurrenceDateTime": "Lieferdatum",
	"StartDate": "von", "EndDate": "bis", "StartDateTime": "von", "EndDateTime": "bis", "ID": "Nummer", "CustomizationID": "Format", "ProfileID": "Verfahren", "SalesOrderID": "Auftragsnummer des Lieferanten", "Value": "Wert",
}


def alle_angaben(baum):
	"""Jedes gefüllte Element der XML als [{ gruppe, name, wert, feld }], nichts wird weggelassen. Bekannte Felder heißen auf Deutsch,
	`feld` nennt immer den Originalnamen."""
	out = []
	pos = 0
	zeilen = ("IncludedSupplyChainTradeLineItem", "InvoiceLine", "CreditNoteLine")
	for el in baum.iter():
		if not isinstance(el.tag, str):
			continue
		lokal = etree.QName(el).localname
		if lokal in zeilen:
			pos += 1
		wert = (el.text or "").strip()
		if len(el) or not wert:
			continue
		pfad = [etree.QName(e).localname for e in reversed([el, *el.iterancestors()])][1:]
		schluessel = pfad[-2] if lokal == "DateTimeString" and len(pfad) > 1 else lokal
		if lokal == "ID" and len(pfad) > 1 and pfad[-2] == "SpecifiedTaxRegistration":
			name = "USt-IdNr." if el.get("schemeID") == "VA" else "Steuernummer"
		else:
			name = NAMEN.get(schluessel, schluessel)
		if any(p in zeilen for p in pfad):
			gruppe = f"Position {pos}"
			if schluessel == "LineTotalAmount":
				name = "Betrag netto"
		else:
			gruppe = next((GRUPPEN[p] for p in reversed(pfad) if p in GRUPPEN), "Rechnung")
		if lokal in ("AttachmentBinaryObject", "EmbeddedDocumentBinaryObject"):
			wert = f"Datei {el.get('filename') or ''} ({len(wert) * 3 // 4 // 1024 + 1} KB)"
		elif _datum(wert) and re.search(r"Date", schluessel):
			wert = ".".join(reversed(_datum(wert).split("-")))
		einheit = el.get("unitCode") or el.get("currencyID") or ""
		if einheit:
			from cnc_one.logic.eingangsrechnung import einheit as lesbar

			wert = f"{wert} {lesbar(einheit)}"
		out.append({"gruppe": gruppe, "name": name, "wert": wert, "feld": "/".join(pfad)})
	return out


# ----------------------------------------------------------------- Prüfung
def _norm(text):
	t = (text or "").lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
	return re.sub(r"\b(gmbh|ag|kg|co|ohg|ug|mbh|gbr)\b|[^a-z0-9]", "", t)


def _ust(text):
	return re.sub(r"[^A-Z0-9]", "", (text or "").upper())


def pruefen(daten, eigene=None):
	"""Hinweise zu einer E-Rechnung: fehlende Pflichtangaben, falscher Empfänger, Rechenfehler, Besonderheiten. Ohne die
	Pflichtangaben gibt es keinen sicheren Vorsteuerabzug, deshalb fällt es hier auf und nicht erst beim Finanzamt."""
	from cnc_one.logic.rechnung import euro

	a, s, out = daten.get("angaben") or _leer(), daten.get("lieferant_daten") or {}, []
	profil = (a.get("profil") or "").lower()
	if re.search(r"minimum|basicwl|basic-wl", profil) or a.get("typ") == "751":
		out.append("Das ist keine vollständige E-Rechnung: Die Daten (Profil MINIMUM oder BASIC WL) sind nur eine Buchungshilfe ohne Positionen. Es zählt das PDF; bitte beim Lieferanten eine richtige E-Rechnung anfordern.")
	klein = 0 < abs(daten.get("brutto") or 0) <= KLEINBETRAG
	fehlt = []
	if not daten.get("rechnungsnr") and not klein:
		fehlt.append("Rechnungsnummer")
	if not daten.get("rechnungsdatum"):
		fehlt.append("Rechnungsdatum")
	if not (s.get("name") and s.get("plz") and s.get("ort")):
		fehlt.append("Name und Anschrift des Rechnungsstellers")
	if not (daten.get("lieferant_ust_id") or a.get("steuernummer")) and not klein:
		fehlt.append("USt-IdNr. oder Steuernummer des Rechnungsstellers")
	e = a.get("empfaenger") or {}
	if not (e.get("name") and e.get("plz") and e.get("ort")) and not klein:
		fehlt.append("unser Name und unsere Anschrift")
	if not (daten.get("leistung_von") or daten.get("leistung_bis")) and not klein:
		fehlt.append("Liefer- oder Leistungsdatum")
	if not daten.get("positionen"):
		fehlt.append("Positionen (Menge und Art der Leistung)")
	if fehlt:
		out.append(f"In den E-Rechnungsdaten fehlt: {', '.join(fehlt)}. Ohne Pflichtangaben ist der Vorsteuerabzug unsicher; bitte eine berichtigte Rechnung anfordern.")
	if e.get("name") and eigene:
		namen = [_norm(n) for n in eigene.get("namen") or [] if _norm(n)]
		ust = [_ust(u) for u in eigene.get("ust") or [] if u]
		n = _norm(e["name"])
		passt = any(x in n or n in x for x in namen) if n else False
		if _ust(e.get("ust_id")) and ust and _ust(e.get("ust_id")) not in ust:
			out.append(f"Die USt-IdNr. des Empfängers ({e['ust_id']}) ist nicht unsere.")
		if namen and not passt:
			out.append(f"Die Rechnung ist an „{e['name']}“ gerichtet, nicht an uns.")
	for st in a.get("steuern") or []:
		if st["kategorie"] in ("AE", "K"):
			out.append(f"{st['text']}: Die Rechnung enthält keine Umsatzsteuer, wir müssen sie selbst anmelden. Bitte dem Steuerberater so weitergeben.")
		elif st["kategorie"] in ("E", "Z", "G", "O") and not st["grund"]:
			out.append(f"{euro(st['basis'])} ohne Umsatzsteuer ({st['text']}), ein Grund ist nicht angegeben.")
		elif abs(round(st["basis"] * st["satz"] / 100, 2) - st["betrag"]) > 0.05:
			out.append(f"Umsatzsteuer rechnerisch falsch: {st['satz']:g} % von {euro(st['basis'])} sind {euro(st['basis'] * st['satz'] / 100)}, in der Rechnung stehen {euro(st['betrag'])}.".replace(".", ",", 0))
	if a.get("steuern") and abs(sum(st["betrag"] for st in a["steuern"]) - (daten.get("steuer") or 0)) > 0.02:
		out.append("Die Umsatzsteuer der einzelnen Steuersätze ergibt nicht die Steuersumme.")
	for nr, p in enumerate(daten.get("positionen") or [], 1):
		if p.get("menge") and p.get("einzelpreis") and abs(p["menge"] * p["einzelpreis"] + (p.get("_zuschlag") or 0) - p["betrag"]) > max(0.02, abs(p["menge"]) * 0.000051):
			out.append(f"Position {nr}: Menge × Preis ergibt {euro(p['menge'] * p['einzelpreis'] + (p.get('_zuschlag') or 0))}, in der Rechnung stehen {euro(p['betrag'])}.")
	summen = a.get("summen") or {}
	if summen.get("zahlbar") is not None and abs(summen["zahlbar"] - (daten.get("brutto") or 0)) > 0.02:
		out.append(f"Zu zahlen sind {euro(summen['zahlbar'])}" + (f", {euro(summen['bezahlt'])} sind laut Rechnung schon bezahlt." if summen.get("bezahlt") else ", nicht der volle Bruttobetrag."))
	z = a.get("zahlung") or {}
	if any(w["code"] in LASTSCHRIFT for w in z.get("wege") or []):
		out.append("Der Betrag wird per Lastschrift abgebucht, bitte nicht überweisen" + (f" (Mandat {z['mandat']})." if z.get("mandat") else "."))
	for k in z.get("skonto") or []:
		out.append(f"Skonto: {k['prozent']:g} % bei Zahlung innerhalb von {k['tage']} Tagen.".replace(".", ",", 1) if k["prozent"] % 1 else f"Skonto: {k['prozent']:g} % bei Zahlung innerhalb von {k['tage']} Tagen.")
	if z.get("empfaenger") and _norm(z["empfaenger"]) != _norm(s.get("name")):
		out.append(f"Das Geld geht an einen anderen Empfänger: {z['empfaenger']}.")
	vor = [v["nummer"] for v in (a.get("bezuege") or {}).get("vorrechnungen") or [] if v.get("nummer")]
	if a.get("typ") in ("381", "384") or vor:
		out.append(f"{a.get('typText') or 'Rechnung'}" + (f" zu Rechnung {', '.join(vor)}." if vor else ", die ursprüngliche Rechnung ist nicht genannt."))
	return out


def pdf_abweichungen(daten, text):
	"""Weicht das sichtbare PDF von den E-Rechnungsdaten ab? Verglichen werden Nummer und Bruttobetrag."""
	t = re.sub(r"\s", "", text or "")
	if len(t) < 40:
		return []
	out = []
	nr = re.sub(r"\s", "", daten.get("rechnungsnr") or "")
	if nr and nr.lower() not in t.lower():
		out.append(f"Rechnungsnummer {daten['rechnungsnr']}")
	b = abs(daten.get("brutto") or 0)
	if b:
		eng = f"{b:,.2f}"
		formen = {eng, eng.replace(",", ""), eng.replace(",", "X").replace(".", ",").replace("X", "."), eng.replace(",", "").replace(".", ","), eng.replace(",", "'")}
		if not any(f in t for f in formen):
			out.append(f"Bruttobetrag {eng.replace(',', 'X').replace('.', ',').replace('X', '.')} €")
	return [f"Im PDF nicht gefunden, was in den E-Rechnungsdaten steht: {', '.join(out)}. Maßgeblich sind die E-Rechnungsdaten; bitte vergleichen und bei echtem Unterschied nachfragen."] if out else []


def pdf_hinweis(daten, eigene=None):
	"""Ab wann eine reine PDF-Rechnung nicht mehr reicht (§ 27 Abs. 38 UStG): 2027 nur noch von Lieferanten bis 800.000 € Umsatz,
	ab 2028 gar nicht mehr. Ausgenommen sind Kleinbeträge und Rechnungssteller im Ausland."""
	datum, ust = str(daten.get("rechnungsdatum") or ""), _ust(daten.get("lieferant_ust_id"))
	if datum < "2027-01-01" or 0 < abs(daten.get("brutto") or 0) <= KLEINBETRAG or (ust and not ust.startswith("DE")):
		return []
	if datum < "2028-01-01":
		return ["Nur ein PDF, keine E-Rechnung. Seit 2027 dürfen das für neue Leistungen nur noch Lieferanten mit höchstens 800.000 € Vorjahresumsatz; bitte im Zweifel eine E-Rechnung anfordern."]
	return ["Nur ein PDF, keine E-Rechnung. Seit 2028 müssen inländische Lieferanten E-Rechnungen schicken; bitte eine anfordern."]
