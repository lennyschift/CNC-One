"""Empfangene E-Rechnungen vollständig einlesen, prüfen und aufbewahren."""

import base64

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from lxml import etree

from cnc_one.api import eingangsrechnung as api
from cnc_one.logic import eingangsrechnung as logik
from cnc_one.logic import erechnung_angaben as ang
from cnc_one.logic import rechnungstext
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen
from cnc_one.tests.test_posteingang import CII, UBL

EIGENE = {"namen": ["ZZ CNC", "ZZ CNC GmbH"], "ust": ["DE123456788"], "ibans": [], "plz": [], "domains": []}
ANLAGE = base64.b64encode(b"%PDF-1.4 zz").decode()


def cii(nr="ZZ-V-1", **ersetzen):
	"""CII mit allem, was eine Rechnung tragen kann (100 € Positionen + 10 € Fracht - 5 € Rabatt = 105 € netto)."""
	x = CII.format(nr=nr)
	for a, b in (
		("<rsm:ExchangedDocument>", '<rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter><ram:ID>urn:cen.eu:en16931:2017</ram:ID></ram:GuidelineSpecifiedDocumentContextParameter></rsm:ExchangedDocumentContext><rsm:ExchangedDocument>'),
		("</ram:IssueDateTime></rsm:ExchangedDocument>", "</ram:IssueDateTime><ram:IncludedNote><ram:Content>Vielen Dank</ram:Content></ram:IncludedNote></rsm:ExchangedDocument>"),
		("<ram:SpecifiedTradeProduct><ram:Name>Eloxieren schwarz</ram:Name></ram:SpecifiedTradeProduct>",
			"<ram:AssociatedDocumentLineDocument><ram:LineID>1</ram:LineID><ram:IncludedNote><ram:Content>Charge 77</ram:Content></ram:IncludedNote></ram:AssociatedDocumentLineDocument>"
			"<ram:SpecifiedTradeProduct><ram:SellerAssignedID>ELOX-1</ram:SellerAssignedID><ram:Name>Eloxieren schwarz</ram:Name><ram:Description>Schicht 10 µm</ram:Description></ram:SpecifiedTradeProduct>"),
		('<ram:ID schemeID="VA">DE 999 888 777</ram:ID></ram:SpecifiedTaxRegistration></ram:SellerTradeParty>',
			'<ram:ID schemeID="VA">DE 999 888 777</ram:ID></ram:SpecifiedTaxRegistration></ram:SellerTradeParty>'
			'<ram:BuyerTradeParty><ram:Name>ZZ CNC GmbH</ram:Name><ram:PostalTradeAddress><ram:PostcodeCode>74523</ram:PostcodeCode><ram:LineOne>Weg 1</ram:LineOne><ram:CityName>Hall</ram:CityName></ram:PostalTradeAddress>'
			'<ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">DE123456788</ram:ID></ram:SpecifiedTaxRegistration></ram:BuyerTradeParty>'),
		("<ram:Name>ZZ Eloxal GmbH</ram:Name>", "<ram:Name>ZZ Eloxal GmbH</ram:Name><ram:PostalTradeAddress><ram:PostcodeCode>70000</ram:PostcodeCode><ram:LineOne>Ring 2</ram:LineOne><ram:CityName>Stuttgart</ram:CityName></ram:PostalTradeAddress>"),
		("</ram:BuyerOrderReferencedDocument>", '</ram:BuyerOrderReferencedDocument><ram:AdditionalReferencedDocument><ram:IssuerAssignedID>Nachweis</ram:IssuerAssignedID><ram:TypeCode>916</ram:TypeCode>'
			f'<ram:AttachmentBinaryObject mimeCode="application/pdf" filename="../nachweis.pdf">{ANLAGE}</ram:AttachmentBinaryObject></ram:AdditionalReferencedDocument>'
			'<ram:AdditionalReferencedDocument><ram:AttachmentBinaryObject mimeCode="text/html" filename="boese.html">PGI+</ram:AttachmentBinaryObject></ram:AdditionalReferencedDocument>'),
		("<ram:ApplicableHeaderTradeSettlement>", '<ram:ApplicableHeaderTradeDelivery><ram:ActualDeliverySupplyChainEvent><ram:OccurrenceDateTime><udt:DateTimeString format="102">20261110</udt:DateTimeString></ram:OccurrenceDateTime></ram:ActualDeliverySupplyChainEvent>'
			"<ram:DespatchAdviceReferencedDocument><ram:IssuerAssignedID>L-55</ram:IssuerAssignedID></ram:DespatchAdviceReferencedDocument></ram:ApplicableHeaderTradeDelivery><ram:ApplicableHeaderTradeSettlement><ram:PaymentReference>VWZ 1</ram:PaymentReference>"),
		("<ram:SpecifiedTradeSettlementPaymentMeans>", "<ram:SpecifiedTradeSettlementPaymentMeans><ram:TypeCode>58</ram:TypeCode>"),
		("<ram:SpecifiedTradePaymentTerms>", "<ram:ApplicableTradeTax><ram:CalculatedAmount>19.95</ram:CalculatedAmount><ram:TypeCode>VAT</ram:TypeCode><ram:BasisAmount>105.00</ram:BasisAmount><ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>19</ram:RateApplicablePercent></ram:ApplicableTradeTax>"
			"<ram:SpecifiedTradeAllowanceCharge><ram:ChargeIndicator><udt:Indicator>true</udt:Indicator></ram:ChargeIndicator><ram:ActualAmount>10.00</ram:ActualAmount><ram:Reason>Fracht</ram:Reason></ram:SpecifiedTradeAllowanceCharge>"
			"<ram:SpecifiedTradeAllowanceCharge><ram:ChargeIndicator><udt:Indicator>false</udt:Indicator></ram:ChargeIndicator><ram:ActualAmount>5.00</ram:ActualAmount><ram:Reason>Rabatt</ram:Reason></ram:SpecifiedTradeAllowanceCharge>"
			"<ram:SpecifiedTradePaymentTerms><ram:Description>14 Tage 2 % Skonto, 30 Tage netto</ram:Description>"),
		("<ram:TaxBasisTotalAmount>100.00", "<ram:TaxBasisTotalAmount>105.00"), ('currencyID="EUR">19.00', 'currencyID="EUR">19.95'), ("<ram:GrandTotalAmount>119.00", "<ram:GrandTotalAmount>124.95"),
		("<ram:DuePayableAmount>119.00", "<ram:TotalPrepaidAmount>24.95</ram:TotalPrepaidAmount><ram:DuePayableAmount>100.00"),
	):
		assert x.count(a) == 1, a
		x = x.replace(a, b)
	for a, b in ersetzen.get("ersetzen", ()):
		assert a in x, a
		x = x.replace(a, b)
	return x.encode()


class TestAngaben(UnitTestCase):
	def test_cii_wird_vollstaendig_gelesen(self):
		x = logik.lesen(cii())
		a = x["angaben"]
		self.assertEqual((x["leistung_von"], x["leistung_bis"], x["zahlbetrag"]), ("2026-11-10", "2026-11-10", 100))
		self.assertEqual((a["empfaenger"]["name"], a["empfaenger"]["ust_id"], a["empfaenger"]["plz"]), ("ZZ CNC GmbH", "DE123456788", "74523"))
		self.assertEqual(a["hinweise"], ["Vielen Dank"])
		self.assertEqual([(s["satz"], s["basis"], s["betrag"], s["text"]) for s in a["steuern"]], [(19, 105, 19.95, "Umsatzsteuer")])
		self.assertEqual([(z["grund"], z["betrag"]) for z in a["zuAbschlaege"]], [("Fracht", 10), ("Rabatt", -5)])
		self.assertEqual(a["zahlung"]["skonto"], [{"tage": 14, "prozent": 2.0}])
		self.assertEqual((a["zahlung"]["verwendungszweck"], a["zahlung"]["wege"][0]["text"]), ("VWZ 1", "SEPA-Überweisung"))
		self.assertEqual(a["bezuege"]["lieferscheine"], ["L-55"])
		p = x["positionen"][0]
		self.assertEqual((p["artikelnr"], p["beschreibung"]), ("ELOX-1", "Schicht 10 µm\nCharge 77"))

	def test_vollstaendige_rechnung_hat_keine_fehlhinweise(self):
		h = ang.pruefen(logik.lesen(cii()), EIGENE)
		self.assertEqual(h, ["Zu zahlen sind 100,00 €, 24,95 € sind laut Rechnung schon bezahlt.", "Skonto: 2 % bei Zahlung innerhalb von 14 Tagen."])

	def test_jede_angabe_der_datei_kommt_in_der_liste_vor(self):
		baum = logik._baum(cii())
		alle = ang.alle_angaben(baum)
		blaetter = [e for e in baum.iter() if isinstance(e.tag, str) and not len(e) and (e.text or "").strip()]
		self.assertEqual(len(alle), len(blaetter))
		self.assertIn(("Rechnungsempfänger", "PLZ", "74523"), [(x["gruppe"], x["name"], x["wert"]) for x in alle])
		self.assertIn(("Lieferung", "Lieferdatum", "10.11.2026"), [(x["gruppe"], x["name"], x["wert"]) for x in alle])
		self.assertIn(("Position 1", "Menge", "40 Stk"), [(x["gruppe"], x["name"], x["wert"]) for x in alle])

	def test_anlagen_nur_erlaubte_dateiarten(self):
		a = ang.anlagen(logik._baum(cii()))
		self.assertEqual([(n, t, i) for n, t, i in a], [(".._nachweis.pdf", "Nachweis", b"%PDF-1.4 zz"), ("boese.html", "", None)])

	def test_ubl_steuernummer_ist_keine_ust_id(self):
		x = UBL.replace("<cac:PartyTaxScheme>", "<cac:PartyTaxScheme><cbc:CompanyID>12/345/6789</cbc:CompanyID><cac:TaxScheme><cbc:ID>FC</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme><cac:PartyTaxScheme>", 1).replace(
			"<cac:PaymentMeans>", "<cac:Delivery><cbc:ActualDeliveryDate>2026-11-08</cbc:ActualDeliveryDate></cac:Delivery><cac:PaymentMeans>").replace(
			"<cac:TaxTotal>", "<cac:PaymentTerms><cbc:Note>#SKONTO#TAGE=10#PROZENT=3.00#</cbc:Note></cac:PaymentTerms><cac:TaxTotal>")
		d = logik.lesen(x.encode())
		self.assertEqual((d["lieferant_ust_id"], d["angaben"]["steuernummer"], d["leistung_bis"]), ("DE111222333", "12/345/6789", "2026-11-08"))
		self.assertEqual(d["angaben"]["zahlung"]["skonto"], [{"tage": 10, "prozent": 3.0}])

	def test_preis_je_hundert_stueck(self):
		x = cii(ersetzen=[("<ram:ChargeAmount>2.50</ram:ChargeAmount>", '<ram:ChargeAmount>250.00</ram:ChargeAmount><ram:BasisQuantity unitCode="H87">100</ram:BasisQuantity>')])
		self.assertEqual(logik.lesen(x)["positionen"][0]["einzelpreis"], 2.5)
		self.assertFalse([h for h in ang.pruefen(logik.lesen(x), EIGENE) if "Menge × Preis" in h])

	def test_fehlende_pflichtangaben_werden_genannt(self):
		h = " ".join(ang.pruefen(logik.lesen(UBL.replace("238.00", "2380.00").encode()), EIGENE))
		self.assertIn("Liefer- oder Leistungsdatum", h)
		self.assertIn("unser Name und unsere Anschrift", h)

	def test_falscher_empfaenger_reverse_charge_und_kurzprofil(self):
		def h(*e):
			return " ".join(ang.pruefen(logik.lesen(cii(ersetzen=e)), EIGENE))
		self.assertIn("nicht an uns", h(("<ram:Name>ZZ CNC GmbH", "<ram:Name>Andere AG")))
		self.assertIn("ist nicht unsere", h(("DE123456788", "DE111111111")))
		self.assertIn("müssen sie selbst anmelden", h(("<ram:CategoryCode>S<", "<ram:CategoryCode>AE<")))
		self.assertIn("keine vollständige E-Rechnung", h(("urn:cen.eu:en16931:2017", "urn:factur-x.eu:1p0:minimum")))
		self.assertIn("Lastschrift", h(("<ram:TypeCode>58<", "<ram:TypeCode>59<")))
		self.assertIn("Umsatzsteuer rechnerisch falsch", h(("<ram:CalculatedAmount>19.95", "<ram:CalculatedAmount>29.95")))

	def test_pdf_weicht_von_den_daten_ab(self):
		d = logik.lesen(cii())
		gut = "Rechnung ZZ-V-1 vom 15.11.2026 " + "x" * 40 + " Gesamtbetrag 124,95 EUR"
		self.assertEqual(ang.pdf_abweichungen(d, gut), [])
		self.assertIn("Bruttobetrag 124,95", ang.pdf_abweichungen(d, gut.replace("124,95", "999,95"))[0])

	def test_reine_pdf_ab_2027(self):
		d = {"brutto": 500, "lieferant_ust_id": "DE1"}
		self.assertEqual(ang.pdf_hinweis({**d, "rechnungsdatum": "2026-12-31"}), [])
		self.assertIn("800.000", ang.pdf_hinweis({**d, "rechnungsdatum": "2027-01-02"})[0])
		self.assertIn("2028", ang.pdf_hinweis({**d, "rechnungsdatum": "2028-01-02"})[0])
		self.assertEqual(ang.pdf_hinweis({**d, "brutto": 200, "rechnungsdatum": "2028-01-02"}), [])
		self.assertEqual(ang.pdf_hinweis({**d, "lieferant_ust_id": "ATU1", "rechnungsdatum": "2028-01-02"}), [])

	def test_leistungsdatum_aus_dem_pdf_text(self):
		self.assertEqual(rechnungstext.leistung("Lieferdatum: 03.11.2026"), ("2026-11-03", "2026-11-03"))
		self.assertEqual(rechnungstext.leistung("Leistungszeitraum 01.11.2026 - 05.11.2026"), ("2026-11-01", "2026-11-05"))
		self.assertEqual(rechnungstext.leistung("Das Leistungsdatum entspricht dem Rechnungsdatum", "2026-11-07"), ("2026-11-07", "2026-11-07"))
		self.assertEqual(rechnungstext.leistung("Liefertermin nach Absprache"), (None, None))


class TestEingangsrechnung(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.lieferant = frappe.get_doc({"doctype": "Lieferant", "lieferantenname": "ZZ Eloxal GmbH", "ust_id": "DE999888777"}).insert().name

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def einlesen(self, inhalt=None, name="zz-v.xml"):
		f = frappe.get_doc({"doctype": "File", "file_name": name, "content": inhalt or cii(), "is_private": 1}).insert()
		return api.aus_datei(f.file_url)["rechnung"]

	def test_alles_wird_gespeichert_und_gezeigt(self):
		r = self.einlesen()
		self.assertEqual((r["leistungBis"], r["zahlbetrag"], r["positionen"][0]["artikelnr"], r["angaben"]["zahlung"]["skonto"][0]["tage"]), ("2026-11-10", 100, "ELOX-1", 14))
		self.assertFalse([h for h in r["hinweise"] if "weicht vom Nettobetrag" in h])  # Fracht und Rabatt sind berücksichtigt
		a = api.alles(r["id"])
		self.assertGreater(len(a["angaben"]), 40)
		self.assertEqual([x["ladbar"] for x in a["anlagen"]], [True, False])
		api.anlage(r["id"], 0)
		self.assertEqual((frappe.local.response.filecontent, frappe.local.response.type), (b"%PDF-1.4 zz", "download"))
		with self.assertRaises(frappe.ValidationError):
			api.anlage(r["id"], 1)

	def test_neu_einlesen_holt_die_angaben_aus_dem_original(self):
		r = self.einlesen()
		frappe.db.set_value("Eingangsrechnung", r["id"], {"angaben": None, "leistung_bis": None, "netto": 1, "bemerkung": "bleibt"})
		neu = api.neu_einlesen(r["id"])
		self.assertEqual((neu["leistungBis"], neu["netto"], neu["bemerkung"], neu["lieferantId"]), ("2026-11-10", 105, "bleibt", self.lieferant))
		self.assertTrue(neu["angaben"])
		api.status_setzen(r["id"], "Geprüft")
		with self.assertRaises(frappe.ValidationError):
			api.neu_einlesen(r["id"])

	def test_einmal_geprueft_bleibt_die_rechnung_auch_nach_dem_wieder_oeffnen(self):
		r = self.einlesen()
		self.assertTrue(r["loeschbar"])
		api.status_setzen(r["id"], "Geprüft")
		r = api.status_setzen(r["id"], "Neu")
		self.assertFalse(r["loeschbar"])
		with self.assertRaisesRegex(frappe.ValidationError, "aufbewahrt"):
			api.loeschen(r["id"])
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("Eingangsrechnung", r["id"])  # auch nicht als Administrator
		datei = frappe.get_doc("File", {"attached_to_doctype": "Eingangsrechnung", "attached_to_name": r["id"]})
		with self.assertRaises(frappe.ValidationError):
			datei.delete()

	def test_original_einer_neuen_rechnung_ist_gesperrt_die_falsche_datei_loeschbar(self):
		r = self.einlesen()
		datei = frappe.get_doc("File", {"attached_to_doctype": "Eingangsrechnung", "attached_to_name": r["id"]})
		with self.assertRaises(frappe.ValidationError):
			datei.delete()
		api.loeschen(r["id"])
		self.assertFalse(frappe.db.exists("Eingangsrechnung", r["id"]))

	def test_gleiche_nummer_mit_anderem_betrag_wird_gemeldet(self):
		self.einlesen()
		doc, hinweis = logik.anlegen("XRechnung", cii(ersetzen=[("<ram:GrandTotalAmount>124.95", "<ram:GrandTotalAmount>224.95")]))
		self.assertIsNone(doc)
		self.assertIn("anderem Betrag", hinweis)

	def test_neue_bankverbindung_wird_gemeldet(self):
		r = self.einlesen()
		api.status_setzen(r["id"], "Geprüft")
		self.assertFalse([h for h in self.einlesen(cii("ZZ-V-2"), "zz-v2.xml")["hinweise"] if "Bankverbindung" in h])
		andere = self.einlesen(cii("ZZ-V-3", ersetzen=[("DE02120300000000202051", "DE02500105170137075030")]), "zz-v3.xml")
		self.assertTrue([h for h in andere["hinweise"] if "Neue Bankverbindung" in h])
