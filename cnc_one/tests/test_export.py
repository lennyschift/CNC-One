import base64
import io
import json

import frappe
from frappe.tests.utils import FrappeTestCase
from openpyxl import load_workbook

from cnc_one.api import export


def _blaetter():
	return [
		{
			"name": "Workbench",
			"kopf": [["Angebot", "ANG-ZZ"], ["Kunde", "=ZZ Kunde"]],
			"spalten": [
				{"titel": "Pos.", "art": "zahl", "breite": 6},
				{"titel": "Bezeichnung", "art": "text", "breite": 20},
				{"titel": "Stückpreis", "art": "eur", "breite": 12},
				{"titel": "Rüsten (min)", "art": "min", "breite": 10},
			],
			"zeilen": [[1, "Flansch ZZ", 53.5, 90], [2, "+Formel", None, None]],
			"summe": [None, "Summe", 53.5, None],
			"fixiert": 2,
		},
		{"name": "Arbeitsgänge", "kopf": [], "spalten": [{"titel": "Nr.", "art": "zahl"}], "zeilen": [[1]], "summe": None},
	]


class TestExport(FrappeTestCase):
	def test_excel_mit_zahlenformaten_und_entschaerftem_text(self):
		wb = load_workbook(io.BytesIO(export.tabelle_xlsx(_blaetter())))
		self.assertEqual(wb.sheetnames, ["Workbench", "Arbeitsgänge"])
		ws = wb["Workbench"]
		self.assertEqual(ws["B2"].value, "=ZZ Kunde")
		self.assertEqual(ws["B2"].data_type, "s")
		self.assertEqual(ws["A4"].value, "Pos.")
		self.assertEqual(ws["C5"].value, 53.5)
		self.assertEqual(ws["C5"].number_format, '#,##0.00 "€"')
		self.assertEqual(ws["D5"].number_format, "0.0")
		self.assertEqual(ws["B6"].value, "+Formel")
		self.assertEqual(ws["B6"].data_type, "s")
		self.assertEqual(ws["B7"].value, "Summe")
		self.assertTrue(ws["C7"].font.bold)
		self.assertEqual(ws.freeze_panes, "C5")

	def test_aufruf_liefert_datei(self):
		r = export.excel(json.dumps({"dateiname": "Workbench ANG/ZZ", "blaetter": _blaetter()}))
		self.assertEqual(r["name"], "Workbench ANG-ZZ.xlsx")
		self.assertTrue(base64.b64decode(r["inhalt"]).startswith(b"PK"))

	def test_ohne_tabelle_fehler(self):
		with self.assertRaises(frappe.ValidationError):
			export.excel(json.dumps({"blaetter": []}))

	def test_fertigung_darf_nicht(self):
		user = "zz-export-fertigung@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc({"doctype": "User", "email": user, "first_name": "ZZ", "send_welcome_email": 0, "roles": [{"role": "CNC Fertigung"}]}).insert(ignore_permissions=True)
		frappe.set_user(user)
		try:
			with self.assertRaises(frappe.PermissionError):
				export.excel(json.dumps({"blaetter": _blaetter()}))
		finally:
			frappe.set_user("Administrator")

	def test_bloecke_mit_gestaltung_und_eigenen_zahlenarten(self):
		blatt = {
			"name": "Kalkulation", "kopf": [["Angebot", "ANG-ZZ"]], "ohneKopf": True, "fixiert": 1,
			"spalten": [{"titel": "", "art": "text"}, {"titel": "", "art": "text"}, {"titel": "", "art": "eur"}, {"titel": "", "art": "eur"}, {"titel": "", "art": "eur"}],
			"zeilen": [
				{"stil": "titel", "werte": ["1  Flansch ZZ", "Teilenummer ZZ-100"]},
				{"stil": "kopf", "werte": ["Kostenart", "Details", "Rüsten / einmalig", "je Stück", "10 Stk"]},
				{"stil": "normal", "werte": ["Material", "1.4404", 20, 8, 10]},
				{"stil": "preis", "werte": ["Stückpreis", None, None, None, 53]},
				{"stil": "summe", "werte": ["Laufzeit gesamt", None, 90, 15, 4], "arten": ["text", "text", "min", "min", "h"]},
				{"stil": "unbekannt", "werte": ["x"]},
			],
		}
		ws = load_workbook(io.BytesIO(export.tabelle_xlsx([blatt])))["Kalkulation"]
		self.assertEqual(ws["A3"].value, "1  Flansch ZZ")
		self.assertTrue(ws["A3"].font.bold)
		self.assertEqual(ws["E4"].value, "10 Stk")
		self.assertEqual(ws["E5"].number_format, '#,##0.00 "€"')
		self.assertEqual(ws["E6"].value, 53)
		self.assertEqual(ws["C7"].number_format, "0.0")
		self.assertEqual(ws["E7"].number_format, "0.00")
		self.assertEqual(ws["A8"].value, "x")
		self.assertEqual(ws.freeze_panes, "B1")
