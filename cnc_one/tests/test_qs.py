import base64
import io
from datetime import date, datetime

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import qs as qs_api
from cnc_one.logic import qs


class TestQsLogik(IntegrationTestCase):
	def test_spalten_an_der_ueberschrift_erkennen(self):
		kopf = ["Prüfmittel", "Maß", "Inventar-Nr.", "Hersteller", "Datum", "Nächste Prüfung", "Bemerkung", "Stück"]
		self.assertEqual(qs.spalten_erkennen(kopf), {"art": 0, "mass": 1, "inventarnr": 2, "lieferant": 3, "datum": 4, "naechste_pruefung": 5, "info": 6, "anzahl": 7})
		self.assertEqual(qs.spalten_erkennen(["Typ", "Abmessung", "Lieferant"]), {"art": 0, "mass": 1, "lieferant": 2})

	def test_datum_aus_excel_und_text(self):
		self.assertEqual(qs.datum_deuten(datetime(2026, 12, 3, 0, 0)), "2026-12-03")
		self.assertEqual(qs.datum_deuten(date(2026, 1, 5)), "2026-01-05")
		self.assertEqual(qs.datum_deuten("3.12.26"), "2026-12-03")
		self.assertEqual(qs.datum_deuten("2026-12-03"), "2026-12-03")
		self.assertEqual(qs.datum_deuten("31.02.2026"), "")
		self.assertEqual(qs.datum_deuten("irgendwann"), "")

	def test_excel_und_csv_lesen(self):
		from openpyxl import Workbook

		wb = Workbook()
		ws = wb.active
		ws.append(["Liste Prüfmittel ZZ"])  # Titelzeile über der Kopfzeile
		ws.append(["Art", "Maß", "Lieferant", "Datum", "Anzahl"])
		ws.append(["Grenzlehrdorn", "Ø10 H7", "ZZ Meßtechnik", datetime(2026, 11, 2), 2])
		ws.append([None, None, None, None, None])
		ws.append(["Gewindelehrdorn", "M8 6H", None, "05.11.2026", None])
		puffer = io.BytesIO()
		wb.save(puffer)
		zeilen = qs.tabelle_lesen("liste.xlsx", puffer.getvalue())
		k = qs._kopfzeile(zeilen)
		self.assertEqual(k, 1)
		e = qs.zeilen_deuten(zeilen, qs.spalten_erkennen(zeilen[k]), k)
		self.assertEqual([(x["art"], x["mass"], x["lieferant"], x["datum"], x["anzahl"]) for x in e], [
			("Grenzlehrdorn", "Ø10 H7", "ZZ Meßtechnik", "2026-11-02", 2), ("Gewindelehrdorn", "M8 6H", "", "2026-11-05", 1)])

		csv = "Art;Maß;Info\nMessschieber;0-150;ZZ\n;nur Maß;\n".encode("utf-8-sig")
		zeilen = qs.tabelle_lesen("liste.csv", csv)
		e = qs.zeilen_deuten(zeilen, qs.spalten_erkennen(zeilen[0]), 0)
		self.assertEqual([(x["art"], x["fehler"]) for x in e], [("Messschieber", ""), ("", "Art fehlt")])
		with self.assertRaises(ValueError):
			qs.tabelle_lesen("alt.xls", b"x")


class TestQsApi(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_gliederung_exemplare_und_heute(self):
		qs_api.standard_arten()
		self.assertTrue(frappe.db.exists("Pruefmittelart", "Grenzlehrdorn"))
		for n in ("ZZ Lieferant A", "ZZ Lieferant B"):
			qs_api.lieferant_anlegen(n)
		drei = qs_api.speichern({"art": "ZZ Lehrdorn", "mass": " Ø12  H7 ", "lieferant": "zz lieferant a"}, 3)  # neue Art = Maßtyp frei
		self.assertEqual(len(drei), 3)
		self.assertEqual({(x["art"], x["mass"], x["datum"], x["lieferant"]) for x in drei}, {("ZZ Lehrdorn", "Ø12 H7", str(date.today()), "ZZ Lieferant A")})
		x = qs_api.speichern({**drei[0], "lieferant": "ZZ Lieferant B", "datum": "2026-01-15", "status": "Gesperrt"})[0]
		self.assertEqual((x["lieferant"], x["datum"], x["status"]), ("ZZ Lieferant B", "2026-01-15", "Gesperrt"))
		with self.assertRaises(frappe.ValidationError):
			qs_api.speichern({"art": "ZZ Lehrdorn", "lieferant": "ZZ gibt es nicht"})
		self.assertEqual(qs_api.art_sicherstellen("zz lehrdorn"), "ZZ Lehrdorn")  # groß/klein egal
		with self.assertRaises(frappe.ValidationError):
			qs_api.art_loeschen("ZZ Lehrdorn")  # hat noch Prüfmittel
		a = qs_api.art_speichern({"id": "ZZ Lehrdorn", "bezeichnung": "ZZ Grenzlehrdorn neu", "aktiv": True})
		self.assertEqual(frappe.db.get_value("Pruefmittel", drei[1]["id"], "art"), a["id"])  # umbenannt, Prüfmittel ziehen mit

	def test_mass_aus_teilen_und_exemplare_je_lieferant(self):
		qs_api.standard_arten()
		for n in ("ZZ Lieferant A", "ZZ Lieferant B"):
			qs_api.lieferant_anlegen(n)
		r = qs_api.speichern({"art": "Grenzlehrdorn", "nennmass": "10.5", "toleranz": "H7"}, exemplare=[
			{"lieferant": "ZZ Lieferant A", "inventarnr": "ZZ-1"}, {"lieferant": "ZZ Lieferant B", "inventarnr": "ZZ-2", "anzahl": 2}])
		self.assertEqual([(x["mass"], x["nennmass"], x["lieferant"], x["inventarnr"]) for x in r], [
			("Ø10,5 H7", "10,5", "ZZ Lieferant A", "ZZ-1"), ("Ø10,5 H7", "10,5", "ZZ Lieferant B", "ZZ-2"), ("Ø10,5 H7", "10,5", "ZZ Lieferant B", "ZZ-2")])
		with self.assertRaises(frappe.ValidationError):
			qs_api.speichern({"art": "Grenzlehrdorn", "nennmass": "10", "toleranz": "h6"})  # Wellentoleranz nicht beim Lehrdorn
		with self.assertRaises(frappe.ValidationError):
			qs_api.speichern({"art": "Grenzlehrdorn", "nennmass": "zehn", "toleranz": "H7"})
		g = qs_api.speichern({"art": "Gewindelehrdorn", "gewinde": "M", "nennmass": "8", "steigung": "1,25", "toleranz": "6H"})[0]
		self.assertEqual(g["mass"], "M8x1,25 6H")
		m = qs_api.speichern({"art": "Messschieber", "nennmass": "0", "bis": "150"})[0]
		self.assertEqual(m["mass"], "0–150 mm")
		# eigene Toleranzliste der Art
		a = qs_api.art_speichern({**next(x for x in qs_api.arten() if x["id"] == "Grenzlehrdorn"), "toleranzenEigen": "H7\nH10\nH7"})
		self.assertEqual(a["toleranzen"], ["H7", "H10"])
		self.assertEqual(qs_api.speichern({"art": "Grenzlehrdorn", "nennmass": "6", "toleranz": "H10"})[0]["mass"], "Ø6 H10")

	def test_mass_deuten(self):
		self.assertEqual({k: v for k, v in qs.mass_deuten("Ø10 H7", "Bohrung").items() if v}, {"nennmass": "10", "toleranz": "H7"})
		self.assertEqual({k: v for k, v in qs.mass_deuten("M8x1.25-6H", "Gewinde innen").items() if v}, {"gewinde": "M", "nennmass": "8", "steigung": "1,25", "toleranz": "6H"})
		self.assertEqual({k: v for k, v in qs.mass_deuten("0-25 mm", "Messbereich").items() if v}, {"nennmass": "0", "bis": "25"})
		self.assertEqual(qs.mass_deuten("Satz", "Bohrung")["rest"], "Satz")

	def test_import(self):
		from openpyxl import Workbook

		wb = Workbook()
		qs_api.standard_arten()
		qs_api.lieferant_anlegen("ZZ Importlieferant")
		wb.active.append(["Prüfmittel", "Maß", "Stück", "Datum", "Lieferant"])
		wb.active.append(["ZZ Importart", "M6", 2, "", "zz importlieferant"])
		wb.active.append(["", "ohne Art", 1, "", ""])
		wb.active.append(["Grenzlehrdorn", "Ø8 H7", 1, "", "ZZ Unbekannt GmbH"])
		wb.active.append(["Grenzlehrdorn", "irgendwas", 1, "", ""])
		puffer = io.BytesIO()
		wb.save(puffer)
		v = qs_api.import_lesen("zz.xlsx", base64.b64encode(puffer.getvalue()).decode())
		self.assertEqual((v["kopfIndex"], v["zuordnung"]["art"], v["anzahl"]), (0, 0, 4))
		r = qs_api.import_anlegen(v["zeilen"], v["zuordnung"])
		self.assertEqual((r["angelegt"], r["neueArten"], [f["zeile"] for f in r["fehler"]], [h["zeile"] for h in r["hinweise"]]), (3, ["ZZ Importart"], [3, 5], [4]))
		self.assertEqual(frappe.db.count("Pruefmittel", {"art": "ZZ Importart", "datum": str(date.today()), "lieferant": "ZZ Importlieferant"}), 2)
		p = frappe.get_all("Pruefmittel", filters={"art": "Grenzlehrdorn", "mass": "Ø8 H7"}, fields=["nennmass", "toleranz", "lieferant", "info"])[0]
		self.assertEqual((p.nennmass, p.toleranz, p.lieferant or ""), ("8", "H7", ""))
		self.assertIn("ZZ Unbekannt GmbH", p.info)

	def test_pruefbericht_vom_kunden_in_die_fertigung(self):
		from cnc_one.api import bestellung, fertigung, stammdaten

		k = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ QS Kunde", "pruefbericht": "Jedes Fertigungsbauteil", "pruefumfang": "Erstes Stück je Los"}).insert()
		self.assertEqual(stammdaten.kunde_voll_ui(k)["pruefumfang"], "Erstes Stück je Los")
		r = bestellung.auftrag_anlegen(k.name, [{"teilenummer": "ZZ-QS-1", "bezeichnung": "Welle", "menge": 4, "bestellpreis": 10}])
		fertigung.starten(r["id"])
		fb = frappe.get_doc("Fertigungsbauteil", {"auftrag": r["id"]})
		self.assertEqual(fb.pruefbericht, 1)
		self.assertTrue(fertigung.fb_ui(fb)["pruefbericht"])
		liste = [x for x in qs_api.pruefberichte() if x["id"] == fb.name]
		self.assertEqual((liste[0]["pruefumfang"], liste[0]["menge"]), ("Erstes Stück je Los", 4))
		qs_api.pruefbericht_setzen(fb.name, 0)
		self.assertFalse([x for x in qs_api.pruefberichte() if x["id"] == fb.name])

	def test_jedes_fertigungsbauteil_auch_fuer_vorhandene(self):
		"""Kunde wird erst später auf „Jedes Fertigungsbauteil“ gestellt: offene Fertigungsbauteile erscheinen trotzdem."""
		from cnc_one.api import bestellung, fertigung, stammdaten

		k = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ QS Kunde später"}).insert()
		r = bestellung.auftrag_anlegen(k.name, [{"teilenummer": "ZZ-QS-2", "bezeichnung": "Bolzen", "menge": 2, "bestellpreis": 10}])
		fertigung.starten(r["id"])
		fb = frappe.get_doc("Fertigungsbauteil", {"auftrag": r["id"]})
		self.assertEqual(fb.pruefbericht, 0)
		d = stammdaten.kunde_voll_ui(k)
		d["pruefbericht"] = "Jedes Fertigungsbauteil"
		stammdaten.kunde_setzen(k, d)
		k.save()
		self.assertEqual(frappe.db.get_value("Fertigungsbauteil", fb.name, "pruefbericht"), 1)
		x = [x for x in qs_api.pruefberichte() if x["id"] == fb.name][0]
		self.assertTrue(x["kundeJedes"])
		self.assertIn("plan", x)
