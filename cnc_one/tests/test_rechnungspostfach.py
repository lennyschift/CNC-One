"""Rechnungspostfach und PDF-Rechnungen ohne E-Rechnungsdaten: Angaben aus dem Text lesen, Rechnungssteller als neuen
Lieferanten vorschlagen und anlegen, Mails des Rechnungspostfachs ohne Stichwörter abholen."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase

from cnc_one.api import eingangsrechnung as er_api
from cnc_one.api import mail as mail_api
from cnc_one.logic import eingangsrechnung, mail, rechnungstext
from cnc_one.logic.pdf import pdf_a3
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen
from cnc_one.tests.test_mail import FakeImap, zz_mail
from cnc_one.tests.test_posteingang import CII

EIGENE = {"namen": ["ZZ CNC Hohenstein"], "ibans": ["DE64622500300005443772"], "ust": ["DE123456789"], "plz": ["74523"], "domains": ["zz-cnc.de"]}

TEXT = """ZZ Neuteile GmbH · Industriestraße 12 · 73430 Aalen
ZZ CNC Hohenstein
Werkstraße 5
74523 Schwäbisch Hall
Rechnung
Rechnungs-Nr.: RE-26-4711
Rechnungsdatum: 18.11.2026
Ihre Bestellung: LA-2026-0042
Pos Bezeichnung Menge Preis Betrag
1 Härten 58+2 HRC 40 2,50 100,00
Summe netto 1.250,00 €
zzgl. 19 % MwSt 237,50 €
Gesamtbetrag 1.487,50 €
Zahlbar bis 02.12.2026 ohne Abzug.
ZZ Neuteile GmbH | Tel. 07361 12345-0 | rechnung@zz-neuteile.de | www.zz-neuteile.de
USt-IdNr. DE 811 222 333 | Kreissparkasse Ostalb IBAN DE02 1203 0000 0000 2020 51 BIC BYLADEM1001
Unsere USt-IdNr. bei Ihnen: DE123456789, Ihr Konto DE64 6225 0030 0005 4437 72"""


def rechnung_pdf(text=TEXT):
	zeilen = "".join(f"<p>{z}</p>" for z in text.splitlines())
	return pdf_a3(f"<html><body style='font-size:9pt'>{zeilen}</body></html>", titel="zz")


class TestRechnungstext(UnitTestCase):
	def test_angaben_aus_dem_text(self):
		x = rechnungstext.lesen(TEXT, EIGENE)
		self.assertEqual((x["rechnungsnr"], x["rechnungsdatum"], x["faellig_am"], x["bestellreferenz"]), ("RE-26-4711", "2026-11-18", "2026-12-02", "LA-2026-0042"))
		self.assertEqual((x["netto"], x["steuer"], x["brutto"]), (1250.0, 237.5, 1487.5))
		self.assertEqual(x["art"], "Rechnung")
		self.assertEqual(x["positionen"], [{"bezeichnung": "Härten 58+2 HRC", "menge": 40.0, "einheit": "Stk", "einzelpreis": 2.5, "betrag": 100.0, "steuersatz": 19.0}])
		s = x["lieferant_daten"]
		self.assertEqual((s["name"], s["strasse"], s["plz"], s["ort"]), ("ZZ Neuteile GmbH", "Industriestraße 12", "73430", "Aalen"))
		# unsere eigenen Angaben (Empfänger) zählen nicht
		self.assertEqual((s["ust_id"], s["iban"], s["bic"]), ("DE811222333", "DE02120300000000202051", "BYLADEM1001"))
		self.assertEqual((s["email"], s["web"], s["telefon"]), ("rechnung@zz-neuteile.de", "www.zz-neuteile.de", "07361 12345-0"))

	def test_betraege_und_formate(self):
		self.assertEqual(rechnungstext.betraege("Netto 100,00\nUSt 19 % 19,00\nGesamt 119,00"), (100.0, 19.0, 119.0))
		self.assertEqual(rechnungstext.betraege("Total net 1,000.00\nVAT 19% 190.00\nTotal 1,190.00"), (1000.0, 190.0, 1190.0))
		# nur der Endbetrag: Steuer und Netto bleiben offen
		self.assertEqual(rechnungstext.betraege("Rechnungsbetrag 59,50 EUR"), (0.0, 0.0, 59.5))
		self.assertEqual(rechnungstext.lesen("Gutschrift Nr. G-17\nDatum 01.12.26")["art"], "Gutschrift")
		self.assertEqual(rechnungstext.lesen("Gutschrift Nr. G-17\nDatum 01.12.26")["rechnungsdatum"], "2026-12-01")

	def test_positionszeilen(self):
		t = "Pos Bezeichnung Menge Preis Betrag\n1 Flansch eloxiert 40 Stk 12,50 500,00\n2. Rüstkosten 1 psch 85,00 € 85,00 €\n3 Kleinteil 3 1,333 4,00\nPLZ 74523 1 2,00 9,99\nMwSt 19 %"
		p = rechnungstext.positionen(t)
		self.assertEqual([(x["bezeichnung"], x["menge"], x["einheit"], x["einzelpreis"], x["betrag"]) for x in p],
			[("Flansch eloxiert", 40.0, "Stk", 12.5, 500.0), ("Rüstkosten", 1.0, "psch", 85.0, 85.0), ("Kleinteil", 3.0, "Stk", 1.33, 4.0)])

	def test_ohne_treffer_bleibt_leer(self):
		x = rechnungstext.lesen("Allgemeine Geschäftsbedingungen\n§ 1 Geltung", EIGENE)
		self.assertEqual((x["rechnungsnr"], x["brutto"], x["lieferant_daten"]["name"], x["lieferant_daten"]["iban"]), ("", 0.0, "", ""))


class TestRechnungspostfach(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		s = frappe.get_single("Mail Einstellungen")
		s.update({"benutzer": "info@zz-cnc.de", "imap_server": "zz.invalid", "stichwoerter": "Anfrage", "aktiv": 0})
		s.passwort = "zz-geheim"
		s.save()

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def test_einstellungen_eigenes_postfach(self):
		ui = mail_api.rechnungspostfach_speichern({"benutzer": "rechnung@zz-cnc.de", "passwort": "zz-pw", "imapServer": "imap.zz.invalid", "imapPort": "993", "aktiv": 1})
		self.assertEqual((ui["benutzer"], ui["imapPort"], ui["aktiv"], ui["passwortGesetzt"]), ("rechnung@zz-cnc.de", 993, True, True))
		self.assertNotIn("passwort", ui)
		with self.assertRaises(frappe.ValidationError):
			mail_api.rechnungspostfach_speichern({"benutzer": "INFO@zz-cnc.de"})  # nicht das Anfrage-Postfach

	def test_abholen_legt_pdf_rechnung_an_und_schlaegt_lieferant_vor(self):
		class Imap(FakeImap):
			def uid(self, befehl, *args):
				if befehl == "SEARCH" and args[0] == "SINCE":
					return "OK", [b" ".join(str(u).encode() for u in self.mails)]
				return super().uid(befehl, *args)

		imap = Imap([
			zz_mail(betreff="Ihre Unterlagen", von="ZZ Neuteile <buchhaltung@zz-neuteile.de>", mid="<zz-rp1@zz>",
				anhaenge=[("RE-26-4711.pdf", rechnung_pdf()), ("AGB.pdf", rechnung_pdf("Allgemeine Geschäftsbedingungen\n§ 1 Geltungsbereich und Lieferung"))]),
			zz_mail(betreff="E-Rechnung", von="info@zz-eloxal.de", mid="<zz-rp2@zz>", anhaenge=[("re.xml", CII.format(nr="ZZ-RP-9").encode())]),
		])
		s = frappe.get_single("Rechnungspostfach")
		s.update({"benutzer": "rechnung@zz-cnc.de", "imap_server": "zz.invalid", "aktiv": 0, "abholen_ab": None})
		s.passwort = "zz-geheim"
		s.save()
		with patch.object(mail, "imap_verbinden", return_value=imap), patch.object(frappe.db, "commit"), \
			patch.object(eingangsrechnung, "eigene_angaben", return_value=EIGENE):
			self.assertEqual(mail.rechnungen_abholen(), 2)
		self.assertTrue(imap.nur_lesen)
		d = frappe.get_doc("Mail Anfrage", {"von_email": "buchhaltung@zz-neuteile.de"})
		self.assertEqual(d.kategorie, "Rechnung")  # ohne Stichwort im Betreff
		rechnungen = frappe.get_all("Eingangsrechnung", filters={"mail": d.name}, pluck="name")
		self.assertEqual(len(rechnungen), 1)  # die AGB nicht
		self.assertIn("AGB.pdf", d.nachrichten[0].hinweis)
		r = er_api.detail(rechnungen[0])
		self.assertEqual((r["format"], r["rechnungsnr"], r["rechnungsdatum"], r["brutto"], r["iban"], r["lieferantId"]), ("PDF", "RE-26-4711", "2026-11-18", 1487.5, "DE02120300000000202051", ""))
		self.assertEqual(r["lieferantDaten"]["name"], "ZZ Neuteile GmbH")
		# E-Rechnung im selben Abruf
		self.assertTrue(frappe.db.exists("Eingangsrechnung", {"rechnungsnr": "ZZ-RP-9"}))

		# Vorschlag als Lieferant anlegen (in der Oberfläche geprüft und ergänzt)
		erg = er_api.lieferant_anlegen(r["id"], {**r["lieferantDaten"], "leistung": "Härten"})
		l = frappe.get_doc("Lieferant", erg["lieferant"]["id"])
		self.assertEqual((l.lieferantenname, l.ust_id, l.email, l.leistung), ("ZZ Neuteile GmbH", "DE811222333", "rechnung@zz-neuteile.de", "Härten"))
		self.assertIn("73430 Aalen", l.adresse)
		self.assertIn("buchhaltung@zz-neuteile.de", l.weitere_emails)  # Absender der Mail
		self.assertEqual((erg["rechnung"]["lieferantId"], erg["rechnung"]["lieferantDaten"]), (l.name, None))
		with self.assertRaises(frappe.ValidationError):
			er_api.lieferant_anlegen(r["id"], {"name": "Noch einer"})  # hat schon einen
		# die nächste Rechnung dieses Lieferanten wird zugeordnet
		self.assertEqual(eingangsrechnung.lieferant_finden("DE 811 222 333"), l.name)

	def test_e_rechnung_liefert_anschrift_des_rechnungsstellers(self):
		x = eingangsrechnung.lesen(CII.format(nr="ZZ-A1").encode())
		self.assertEqual((x["lieferant_daten"]["name"], x["lieferant_daten"]["ust_id"], x["lieferant_daten"]["iban"]), ("ZZ Eloxal GmbH", "DE 999 888 777", "DE02120300000000202051"))
