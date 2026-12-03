import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import home


class TestHome(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_anordnung_wird_bereinigt_und_je_benutzer_gespeichert(self):
		roh = [
			{"id": "a", "typ": "kennzahlen", "b": 40, "h": 0, "opt": {"kpis": ["anfragenNeu"]}},
			{"id": "a", "typ": "anfragen"},  # doppelte Id fällt weg
			{"id": "x", "typ": "unbekannt"},
			"kein Fenster",
			{"typ": "notiz", "b": 3, "h": 2, "opt": "falsch"},
		]
		sauber = home.layout_bereinigt(roh)
		self.assertEqual([(f["typ"], f["b"], f["h"]) for f in sauber], [("kennzahlen", 12, 3), ("notiz", 3, 2)])  # Höhe 0 = Standard
		self.assertEqual(sauber[0]["opt"], {"kpis": ["anfragenNeu"]})
		self.assertEqual(sauber[1]["opt"], {})
		self.assertTrue(sauber[1]["id"])
		with self.assertRaises(frappe.ValidationError):
			home.layout_bereinigt([{"typ": "notiz", "opt": {"text": "x" * 5000}}])

		home.layout_speichern(sauber)
		self.assertEqual(home.layout(), sauber)
		home.layout_zuruecksetzen()
		self.assertIsNone(home.layout())

	def test_daten_je_fenster_und_beträge_nur_mit_preisrecht(self):
		d = home.daten(["kennzahlen", "anfragen", "checkliste", "liefertermine", "fertigung", "lieferanten", "rechnungen", "unbekannt"])
		self.assertTrue(d["preise"])
		for t in ("kennzahlen", "anfragen", "checkliste", "liefertermine", "fertigung", "lieferanten", "rechnungen"):
			self.assertIsInstance(d[t], (list, dict), t)
		self.assertNotIn("unbekannt", d)
		self.assertIn("umsatzMonat", d["kennzahlen"])

		with self._als_fertigung():
			d = home.daten(["kennzahlen", "rechnungen"])
		self.assertFalse(d["preise"])
		self.assertNotIn("umsatzMonat", d["kennzahlen"])
		self.assertNotIn("auftragsbestand", d["kennzahlen"])
		self.assertIsNone(d["rechnungen"])

	def _als_fertigung(self):
		from contextlib import contextmanager

		@contextmanager
		def ctx():
			email = "zz-home-fertigung@zz.de"
			if not frappe.db.exists("User", email):
				u = frappe.get_doc({"doctype": "User", "email": email, "first_name": "ZZ", "send_welcome_email": 0, "user_type": "System User"}).insert(ignore_permissions=True)
				u.add_roles("CNC Fertigung")
			frappe.set_user(email)
			try:
				yield
			finally:
				frappe.set_user("Administrator")

		return ctx()
