from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import auftrag, belegdruck, bestellung, fertigung


class TestKundenSerialnr(IntegrationTestCase):
	"""Kunden-Serialnr.: eine Nummer des Kunden für alle Teile einer Position (z. B. Werkzeugbau), steht in Auftrag,
	Fertigung und auf der Auftragsbestätigung — getrennt von unseren Seriennummern je Stück."""

	def setUp(self):
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Werkzeugbau GmbH"}).insert().name

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_von_der_bestellung_bis_zur_fertigung_und_ab(self):
		r = bestellung.auftrag_anlegen(self.kunde, [
			{"teilenummer": "ZZ-WZ-1", "bezeichnung": "Stempel", "menge": 20, "bestellpreis": 12, "bestellposition": "10", "kundenSerialnr": "  SN 2026 / 4711  "},
			{"teilenummer": "ZZ-WZ-2", "bezeichnung": "Matrize", "menge": 5, "bestellpreis": 30},
		], "PO-WZ")
		self.assertEqual([p["kundenSerialnr"] for p in r["positionen"]], ["SN 2026 / 4711", ""])  # Leerzeichen bereinigt

		fertigung.starten(r["id"])
		fb = {f.auftragsposition_key: f.kunden_serialnr or "" for f in frappe.get_all("Fertigungsbauteil", filters={"auftrag": r["id"]}, fields=["auftragsposition_key", "kunden_serialnr"])}
		self.assertEqual(sorted(fb.values()), ["", "SN 2026 / 4711"])

		# nachgereicht für die zweite Position: Auftrag und Fertigung bekommen sie
		key2 = r["positionen"][1]["key"]
		neu = auftrag.kunden_serialnr_setzen(r["id"], key2, "SN-0815")
		self.assertEqual(neu["positionen"][1]["kundenSerialnr"], "SN-0815")
		fb2 = frappe.get_doc("Fertigungsbauteil", {"auftrag": r["id"], "auftragsposition_key": key2})
		self.assertEqual(fertigung.fb_ui(fb2)["kundenSerialnr"], "SN-0815")

		# auf der Auftragsbestätigung je Position
		with patch.object(belegdruck, "_vorlage", return_value="<html></html>") as vorlage, patch.object(belegdruck.pdf, "pdf_a3", return_value=b"%PDF"):
			belegdruck.ab_pdf_erzeugen(frappe.get_doc("Auftrag", r["id"]))
		angaben = [p["angaben"] for p in vorlage.call_args[0][1]["a"]["positionen"]]
		self.assertIn("Ihre Serialnr. SN 2026 / 4711", angaben[0])
		self.assertIn("Ihre Serialnr. SN-0815", angaben[1])

	def test_beim_koppeln_und_lange_werte(self):
		r = bestellung.auftrag_anlegen(self.kunde, [{"teilenummer": "ZZ-WZ-3", "bezeichnung": "Führung", "menge": 2, "bestellpreis": 8}])
		key = r["positionen"][0]["key"]
		k = bestellung.koppeln(r["id"], [{"auftragKey": key, "bestellposition": "20", "kundenSerialnr": "X" * 100}])
		self.assertEqual(k["positionen"][0]["kundenSerialnr"], "X" * 60)
		# leer beim Koppeln lässt die vorhandene stehen
		k = bestellung.koppeln(r["id"], [{"auftragKey": key, "bestellposition": "20"}])
		self.assertEqual(k["positionen"][0]["kundenSerialnr"], "X" * 60)
		with self.assertRaises(frappe.ValidationError):
			auftrag.kunden_serialnr_setzen(r["id"], "gibt-es-nicht", "1")
