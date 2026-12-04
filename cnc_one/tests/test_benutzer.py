import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import benutzer as b

MAIL = "zz-benutzer-test@example.com"


class TestBenutzer(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_anlegen_aendern_sperren_loeschen(self):
		u = b.speichern({"vorname": "ZZ", "nachname": "Tester", "email": MAIL.upper(), "rollen": ["CNC Fertigung", "Unbekannt"], "einladen": False})
		self.assertEqual(u["id"], MAIL)
		self.assertEqual(u["rollen"], ["CNC Fertigung"])
		self.assertTrue(any(x["id"] == MAIL for x in b.liste()["benutzer"]))
		with self.assertRaises(frappe.ValidationError):
			b.speichern({"vorname": "ZZ", "email": MAIL, "rollen": ["CNC Fertigung"], "einladen": False})  # doppelt
		with self.assertRaises(frappe.ValidationError):
			b.speichern({"vorname": "ZZ", "email": "zz-ohne-rolle@example.com", "rollen": [], "einladen": False})

		# fremde Rolle bleibt, CNC-Rollen werden ersetzt
		frappe.get_doc("User", MAIL).add_roles("Report Manager")
		u = b.speichern({"id": MAIL, "vorname": "ZZ", "nachname": "Neu", "rollen": ["CNC Vertrieb"], "aktiv": False})
		self.assertEqual(u["rollen"], ["CNC Vertrieb"])
		self.assertIn("Report Manager", u["andereRollen"])
		self.assertFalse(u["aktiv"])
		self.assertEqual(u["name"], "ZZ Neu")

		b.loeschen(MAIL)
		self.assertFalse(frappe.db.exists("User", MAIL))

	def test_tabu_und_rechte(self):
		with self.assertRaises(frappe.ValidationError):
			b.speichern({"id": "Administrator", "vorname": "X", "rollen": ["CNC Admin"]})
		with self.assertRaises(frappe.ValidationError):
			b.loeschen("Guest")
		b.speichern({"vorname": "ZZ", "email": MAIL, "rollen": ["CNC Fertigung"], "einladen": False})
		frappe.set_user(MAIL)
		with self.assertRaises(frappe.PermissionError):
			b.liste()
