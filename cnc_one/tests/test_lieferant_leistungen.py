import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import stamm, stammdaten


class TestLieferantLeistungen(IntegrationTestCase):
	"""Leistungen der Lieferanten (Behandlungen, Rohmaterial) und Schreibweisen der Verfahren."""

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_leistungen_speichern_und_bereinigen(self):
		l = stammdaten.speichern("lieferant", {"name": "ZZ Eloxal", "leistungen": {
			"behandlungen": [{"art": "Eloxieren", "werte": {"Farbe": ["schwarz", " ", "natur"], "Schichtdicke": []}}, {"art": ""}, "quatsch"],
			"iso": ["N", "X", "M"], "werkstoffe": ["EN AW-7075", "EN AW-7075", ""],
		}})
		self.assertEqual(l["leistungen"], {
			"behandlungen": [{"art": "Eloxieren", "werte": {"Farbe": ["schwarz", "natur"]}}],
			"iso": ["M", "N"], "werkstoffe": ["EN AW-7075"],
		})
		boot = next(x for x in stamm.stammdaten()["lieferanten"] if x["id"] == "ZZ Eloxal")
		self.assertEqual(boot["leistungen"]["iso"], ["M", "N"])
		# ohne Angabe bleibt es leer
		self.assertEqual(stammdaten.speichern("lieferant", {"name": "ZZ Leer"})["leistungen"], {"behandlungen": [], "iso": [], "werkstoffe": []})
