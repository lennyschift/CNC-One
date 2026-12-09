import json
from pathlib import Path

import frappe
from frappe.tests import UnitTestCase

from cnc_one.logic.kalkulation import berechne, num, r2


def faelle():
	pfad = Path(frappe.get_app_path("cnc_one")).parent / "shared" / "kalkulation_faelle.json"
	return json.loads(pfad.read_text(encoding="utf-8"))


class TestKalkulation(UnitTestCase):
	def test_gleiche_ergebnisse_wie_die_oberflaeche(self):
		"""Dieselben Fälle prüft frontend/src/lib/kalkulation_faelle.test.js gegen calc.js."""
		alle = faelle()
		self.assertGreater(len(alle), 10)
		for f in alle:
			with self.subTest(f["name"]):
				self.assertEqual(berechne(f["eingabe"]), f["erwartet"])

	def test_arbeitsgang_direkt_in_euro(self):
		"""Wie calc.test.js: Rüsten oder Stück je Arbeitsgang direkt in Euro statt Zeit × Satz."""
		plan = [
			{"id": "a", "name": "Drehen", "typ": "intern", "satz": 90, "ruestMin": 30, "stueckMin": 4, "ruestDirekt": True, "ruestEuro": 50},
			{"id": "b", "name": "Fräsen", "typ": "intern", "satz": 120, "ruestMin": 60, "stueckMin": 3, "stueckDirekt": True, "stueckEuro": 2.5},
		]
		r = berechne({"name": "T", "menge": 10, "gewichtKg": 0.5, "materialPreisKg": 8, "arbeitsgaenge": plan, "inStueckpreis": {}, "staffel": {"aktiv": False, "stufen": []}})
		self.assertEqual(r["setup"], 170)
		self.assertEqual(r["unit"], 8.5)

	def test_material_fest_je_stueck(self):
		"""Wie calc.test.js: Material als fester Betrag je Stück statt Gewicht × €/kg."""
		p = {"name": "T", "menge": 10, "ruestMin": 60, "satzRuest": 100, "stueckMin": 6, "satzStueck": 100, "gewichtKg": 0.5, "materialPreisKg": 8,
			"messkosten": 20, "inStueckpreis": {}, "staffel": {"aktiv": False, "stufen": []}}
		self.assertEqual(berechne(p)["gesamt"], 260)
		self.assertEqual(berechne({**p, "materialPreisArt": "stueck", "materialStueckFest": 7})["gesamt"], 290)
		self.assertEqual(berechne({**p, "materialPreisArt": "stueck", "materialStueckFest": 0})["gesamt"], 220)

	def test_zahlen_wie_in_javascript(self):
		self.assertEqual(num("12.5"), 12.5)
		self.assertEqual(num("12,5"), 0)
		self.assertEqual(num(None), 0)
		self.assertEqual(num(True), 1)
		self.assertEqual(num(float("nan")), 0)

	def test_runden_halbe_werte_nach_oben(self):
		self.assertEqual(r2(1.005), 1.01)
		self.assertEqual(r2(2.675), 2.68)
		self.assertEqual(r2(0.125), 0.13)
		self.assertEqual(r2(-0.125), -0.12)
