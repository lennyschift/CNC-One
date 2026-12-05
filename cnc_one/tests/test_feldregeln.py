import json

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import zeichnung


class TestFeldregeln(IntegrationTestCase):
	"""Regeln der Zeichnungserkennung je Kunde und als Standard; alte angelernte Regeln werden übernommen."""

	def setUp(self):
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Regelkunde"}).insert().name
		self.vorher = frappe.defaults.get_global_default(zeichnung.STANDARD_SCHLUESSEL)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_cache()

	def test_speichern_prueft_und_haelt_reihenfolge(self):
		r = zeichnung.feldregeln_speichern(self.kunde, [
			{"feld": "werkstoff", "stichworte": [" Material ", "material", "Werkstoff"], "richtung": "unten"},
			{"feld": "gibtsnicht", "stichworte": ["x"]},
			{"feld": "teilenummer", "art": "bereich", "bereich": {"ecke": "ur", "dx": 120, "dy": 30, "b": 40, "h": 6}},
			{"feld": "toleranz", "art": "muster", "muster": "ISO\\s?2768-\\w+", "aktiv": False},
			{"feld": "oberflaeche", "stichworte": []},
		])["kunde"]
		self.assertEqual([(x["feld"], x["art"]) for x in r], [("werkstoff", "stichwort"), ("teilenummer", "bereich"), ("toleranz", "muster")])
		self.assertEqual(r[0]["stichworte"], ["Material", "Werkstoff"])
		self.assertEqual((r[0]["richtung"], r[2]["aktiv"]), ("unten", False))
		self.assertEqual(zeichnung.feldregeln(self.kunde)["kunde"], r)

	def test_alte_angelernte_regeln_werden_uebernommen(self):
		alt = {"felder": {"teilenummer": [{"stichwort": "ident-nr. kunde", "zelle": "rechts"}, {"bereich": {"x": 0.7, "y": 0.9, "b": 0.1, "h": 0.02, "mm": {"ecke": "ur", "dx": 120.3, "dy": 29.7, "b": 42, "h": 6}}}],
			"bezeichnung": [{"stichwort": "teil", "dx": 0.1, "dy": 0}, {"bereich": {"x": 0.7, "y": 0.92, "b": 0.1, "h": 0.02}}]}}
		frappe.db.set_value("Kunde", self.kunde, "zeichnungsvorlage", json.dumps(alt))
		r = zeichnung.feldregeln(self.kunde)["kunde"]
		self.assertEqual([(x["feld"], x["art"], x["stichworte"], x["richtung"]) for x in r], [
			("teilenummer", "stichwort", ["ident-nr. kunde"], "rechts"), ("teilenummer", "bereich", [], "auto"), ("bezeichnung", "stichwort", ["teil"], "auto"),
		])
		self.assertEqual(r[1]["bereich"], {"ecke": "ur", "dx": 120.3, "dy": 29.7, "b": 42.0, "h": 6.0})

	def test_anlernen_setzt_vorne_und_ersetzt_gleiche(self):
		zeichnung.feldregeln_speichern(self.kunde, [{"feld": "werkstoff", "stichworte": ["Werkstoff"]}])
		neu = {"feld": "teilenummer", "stichworte": ["Material-Nr."], "richtung": "unten"}
		zeichnung.feldregel_lernen(self.kunde, neu)
		r = zeichnung.feldregel_lernen(self.kunde, {**neu, "id": "anders"})["kunde"]
		self.assertEqual([(x["feld"], x["stichworte"]) for x in r], [("teilenummer", ["Material-Nr."]), ("werkstoff", ["Werkstoff"])])
		with self.assertRaises(frappe.ValidationError):
			zeichnung.feldregel_lernen(self.kunde, {"feld": "teilenummer", "stichworte": []})

	def test_standard_aendern_und_zuruecksetzen(self):
		self.assertEqual(zeichnung.standard_speichern([{"feld": "werkstoff", "stichworte": ["Halbzeug"]}])["standard"][0]["stichworte"], ["Halbzeug"])
		self.assertEqual(zeichnung.feldregeln()["standard"][0]["feld"], "werkstoff")
		self.assertIsNone(zeichnung.standard_speichern(zuruecksetzen=1)["standard"])
		self.assertIsNone(zeichnung.feldregeln()["standard"])
		if self.vorher:
			frappe.defaults.set_global_default(zeichnung.STANDARD_SCHLUESSEL, self.vorher)
