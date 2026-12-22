"""Adressvorschläge für Mail-Felder."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import now_datetime

from cnc_one.api import adressen


class TestAdressen(IntegrationTestCase):
	def setUp(self):
		frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Adress GmbH", "aktiv": 1, "rechnung_email": "rechnung@zz-adr.de, buch@zz-adr.de",
			"kontakte": [{"vorname": "Max", "nachname": "Muster", "email": "Max@zz-adr.de", "bereich": "Einkauf"}]}).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Lieferant", "lieferantenname": "ZZ Adress Eloxal", "aktiv": 1, "email": "info@zz-elox.de", "weitere_emails": "versand@zz-elox.de\nkeine-adresse",
			"kontakte": [{"vorname": "Eva", "nachname": "Elox", "email": "eva@zz-elox.de"}]}).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.db.rollback()

	def versand(self, empfaenger, status="Angenommen"):
		frappe.get_doc({"doctype": "Mail Versand", "datum": now_datetime(), "status": status, "betreff": "ZZ", "empfaenger": empfaenger}).insert(ignore_permissions=True)

	def zz(self):
		return {a["email"]: a for a in adressen.liste() if "@zz-" in a["email"]}

	def test_stammdaten_und_mailverkehr(self):
		self.versand("max@zz-adr.de, neu@zz-frei.de")
		self.versand("max@zz-adr.de")
		self.versand("tippfehler@zz-frei.de", "Nicht zugestellt")
		a = self.zz()
		self.assertEqual((a["max@zz-adr.de"]["name"], a["max@zz-adr.de"]["firma"], a["max@zz-adr.de"]["art"], a["max@zz-adr.de"]["anzahl"]), ("Max Muster", "ZZ Adress GmbH", "Kunde", 2))
		self.assertEqual(a["buch@zz-adr.de"]["zusatz"], "Rechnungen")
		self.assertEqual(a["versand@zz-elox.de"]["art"], "Lieferant")
		self.assertEqual(a["eva@zz-elox.de"]["name"], "Eva Elox")
		self.assertEqual(a["neu@zz-frei.de"]["firma"], "")
		self.assertNotIn("tippfehler@zz-frei.de", a)

	def test_fertigung_sieht_keinen_mailverkehr(self):
		self.versand("neu@zz-frei.de")
		with patch("cnc_one.logic.zeichnungsschutz.nur_fertigung", return_value=True):
			a = self.zz()
		self.assertIn("max@zz-adr.de", a)
		self.assertNotIn("neu@zz-frei.de", a)
