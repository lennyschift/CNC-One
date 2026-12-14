import base64
import csv
import io
import json
import os
import zipfile

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase

from cnc_one.logic import pruefplan as pp
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen

FAELLE = json.load(open(os.path.join(os.path.dirname(pp.__file__), "pruefplan_faelle.json"), encoding="utf-8"))

# Die 16 Passungsklassen aus dem Übergabe-Werkzeug (dort als feste Tabellen, gegen Tabellenbuchwerte geprüft) – die
# berechneten Werte müssen in allen 13 Größenbereichen damit übereinstimmen.
GROESSEN = [2, 5, 8, 15, 25, 40, 65, 100, 150, 200, 300, 350, 450]
ALT = {
	"H7": ([10, 12, 15, 18, 21, 25, 30, 35, 40, 46, 52, 57, 63], [0] * 13),
	"H8": ([14, 18, 22, 27, 33, 39, 46, 54, 63, 72, 81, 89, 97], [0] * 13),
	"H9": ([25, 30, 36, 43, 52, 62, 74, 87, 100, 115, 130, 140, 155], [0] * 13),
	"H11": ([60, 75, 90, 110, 130, 160, 190, 220, 250, 290, 320, 360, 400], [0] * 13),
	"h6": ([0] * 13, [-6, -8, -9, -11, -13, -16, -19, -22, -25, -29, -32, -36, -40]),
	"h7": ([0] * 13, [-10, -12, -15, -18, -21, -25, -30, -35, -40, -46, -52, -57, -63]),
	"h8": ([0] * 13, [-14, -18, -22, -27, -33, -39, -46, -54, -63, -72, -81, -89, -97]),
	"h9": ([0] * 13, [-25, -30, -36, -43, -52, -62, -74, -87, -100, -115, -130, -140, -155]),
	"h11": ([0] * 13, [-60, -75, -90, -110, -130, -160, -190, -220, -250, -290, -320, -360, -400]),
	"g6": ([-2, -4, -5, -6, -7, -9, -10, -12, -14, -15, -17, -18, -20], [-8, -12, -14, -17, -20, -25, -29, -34, -39, -44, -49, -54, -60]),
	"f7": ([-6, -10, -13, -16, -20, -25, -30, -36, -43, -50, -56, -62, -68], [-16, -22, -28, -34, -41, -50, -60, -71, -83, -96, -108, -119, -131]),
	"js6": ([3, 4, 4.5, 5.5, 6.5, 8, 9.5, 11, 12.5, 14.5, 16, 18, 20], [-3, -4, -4.5, -5.5, -6.5, -8, -9.5, -11, -12.5, -14.5, -16, -18, -20]),
	"js7": ([5, 6, 7.5, 9, 10.5, 12.5, 15, 17.5, 20, 23, 26, 28.5, 31.5], [-5, -6, -7.5, -9, -10.5, -12.5, -15, -17.5, -20, -23, -26, -28.5, -31.5]),
	"k6": ([6, 9, 10, 12, 15, 18, 21, 25, 28, 33, 36, 40, 45], [0, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5]),
	"m6": ([8, 12, 15, 18, 21, 25, 30, 35, 40, 46, 52, 57, 63], [2, 4, 6, 7, 8, 9, 11, 13, 15, 17, 20, 21, 23]),
	"n6": ([10, 16, 19, 23, 28, 33, 39, 45, 52, 60, 66, 73, 80], [4, 8, 10, 12, 15, 17, 20, 23, 27, 31, 34, 37, 40]),
	"p6": ([12, 20, 24, 29, 35, 42, 51, 59, 68, 79, 88, 98, 108], [6, 12, 15, 18, 22, 26, 32, 37, 43, 50, 56, 62, 68]),
}


class TestPruefplanLogik(UnitTestCase):
	def test_passungen_wie_die_tabellen_des_werkzeugs(self):
		for code, (oben, unten) in ALT.items():
			for g, o, u in zip(GROESSEN, oben, unten):
				self.assertEqual(pp.passung_um(g, code), (o, u), f"{g} {code}")

	def test_gemeinsame_faelle_mit_der_oberflaeche(self):
		for g, c, o, u in FAELLE["passung"]:
			self.assertEqual(pp.passung_um(g, c), (o, u), f"{g} {c}")
		for g, c in FAELLE["keine_passung"]:
			self.assertIsNone(pp.passung_um(g, c), f"{g} {c}")
		for n, k, a, s, e in FAELLE["allgemein"]:
			r = pp.allgemein(n, k, a, s)
			if e is None:
				self.assertIsNone(r, f"{n} {k} {a}")
			else:
				self.assertAlmostEqual(r, e, places=12, msg=f"{n} {k} {a}")
		for m, k, w, e in FAELLE["status"]:
			self.assertEqual(pp.status(m, k, w), e, f"{m} {w}")
		for g, e in FAELLE["lehre"]:
			self.assertEqual(pp.status({"pruefung": "lehre"}, "m", gut=g), e)
		for t, e in FAELLE["zahl"]:
			self.assertEqual(pp.zahl(t), e, t)

	def test_texte(self):
		self.assertEqual(pp.toleranz_text({"nenn": 20, "toleranz": "passung", "passung": "H7"}, "m"), "H7 (+0,021 / 0)")
		self.assertEqual(pp.toleranz_text({"nenn": 6, "art": "Radius", "toleranz": "allgemein"}, "m"), "± 0,5 (ISO 2768-m)")
		self.assertEqual(pp.toleranz_text({"nenn": 45, "art": "Winkel", "toleranz": "allgemein", "schenkel": 30}, "m"), "± 0°30' (ISO 2768-m)")
		self.assertEqual(pp.de(-0.05), "-0,05")
		self.assertEqual(pp.grenzen_text({"nenn": 12.2, "toleranz": "symmetrisch", "oben": 0.1}, "m"), "12,1 … 12,3")


def _demo_pdf():
	from weasyprint import HTML

	return HTML(string="<style>@page{size:A4 landscape}</style><p style='font-size:20pt'>ZZ Demo-Zeichnung 80 ±0,1 Ø20 H7 M8</p>").write_pdf()


def _png(b=40, h=20):
	from PIL import Image

	p = io.BytesIO()
	Image.new("RGB", (b, h), "white").save(p, format="PNG")
	return base64.b64encode(p.getvalue()).decode()


class TestPruefplanApi(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.vorher = dateien_vorher()

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self.vorher)
		frappe.db.rollback()

	def _fb(self, umfang="Jedes Stück"):
		from cnc_one.api import bestellung, fertigung

		k = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Prüfplan Kunde", "pruefbericht": "Jedes Fertigungsbauteil", "pruefumfang": umfang}).insert()
		r = bestellung.auftrag_anlegen(k.name, [{"teilenummer": "ZZ-PP-1", "bezeichnung": "Lagerbock", "menge": 3, "bestellpreis": 10}])
		fertigung.starten(r["id"])
		fb = frappe.get_doc("Fertigungsbauteil", {"auftrag": r["id"]})
		self.assertTrue(fb.bauteil)
		f = frappe.get_doc({"doctype": "File", "file_name": "zz-demo-zeichnung.pdf", "attached_to_doctype": "Bauteil", "attached_to_name": fb.bauteil, "is_private": 1, "content": _demo_pdf()}).insert(ignore_permissions=True)
		frappe.db.set_value("Bauteil", fb.bauteil, "zeichnung", f.file_url)
		return fb

	def test_plan_freigabe_lauf_abschluss_und_ausgaben(self):
		from cnc_one.api import pruefbericht
		from cnc_one.api import pruefplan as api

		fb = self._fb()
		self.assertIsNone(api.plan_fuer(fb.bauteil, fb.revision)["plan"])
		p = api.plan_anlegen(fb.bauteil, fb.revision)["plan"]
		self.assertEqual((p["status"], p["merkmale"]), ("Entwurf", []))
		with self.assertRaises(frappe.ValidationError):
			api.plan_freigeben(p["id"])  # ohne Merkmale
		url = api.ausschnitt_hochladen(p["id"], "data:image/png;base64," + _png())["url"]
		with self.assertRaises(frappe.ValidationError):
			api.ausschnitt_hochladen(p["id"], base64.b64encode(b"GIF89a....").decode())
		with self.assertRaises(frappe.ValidationError):
			api.ausschnitt_hochladen(p["id"], _png(2400, 10))
		merkmale = [
			{"nr": 1, "x": 100, "y": 300, "art": "Länge", "bezeichnung": "=SUMME(A1)", "nenn": 12.2, "toleranz": "symmetrisch", "oben": 0.1},
			{"nr": 2, "x": 200, "y": 300, "art": "Durchmesser", "bezeichnung": "Bohrung", "nenn": 20, "nennText": "Ø20 H7", "toleranz": "passung", "passung": "H7", "ausschnitt": url, "imBericht": True},
			{"nr": 3, "x": 300, "y": 300, "art": "Gewinde", "bezeichnung": "Gewinde M8", "nenn": 8, "nennText": "M8", "toleranz": "keine", "pruefung": "lehre"},
			{"nr": 4, "x": 400, "y": 300, "art": "Radius", "bezeichnung": "R6", "nenn": 6, "toleranz": "allgemein", "ausschnitt": "/private/files/fremd.png"},
		]
		with self.assertRaises(frappe.ValidationError):
			api.plan_speichern(p["id"], {"merkmale": [{**merkmale[0], "nenn": "80.04.1"}]})
		with self.assertRaises(frappe.ValidationError):
			api.plan_speichern(p["id"], {"merkmale": [merkmale[0], {**merkmale[1], "nr": 1}]})
		with self.assertRaises(frappe.ValidationError):
			api.plan_speichern(p["id"], {"merkmale": [{**merkmale[1], "passung": "<b>"}]})
		p = api.plan_speichern(p["id"], {"allgKlasse": "m", "merkmale": merkmale})["plan"]
		self.assertEqual([m["nr"] for m in p["merkmale"]], [1, 2, 3, 4])
		self.assertEqual(p["merkmale"][1]["ausschnitt"], url)
		self.assertEqual(p["merkmale"][3]["ausschnitt"], "")  # fremde Datei wird nicht übernommen
		p = api.plan_freigeben(p["id"])["plan"]
		self.assertEqual(p["status"], "Freigegeben")

		l = api.lauf_anlegen(fb.name)
		self.assertEqual(l["spalten"], ["Teil 1", "Teil 2", "Teil 3"])  # Jedes Stück, ohne Seriennummern
		self.assertEqual(set(l["material"]), {"werkstoff", "rohteil", "chargen", "bestellnr", "bestelldatum", "einkaeufer", "einkaeuferMail"})
		self.assertIn(p["id"], [x["id"] for x in api.plaene()])
		from cnc_one.api import qs as qs_api
		self.assertIn(fb.name, [x["id"] for x in qs_api.pruefberichte()])  # mit Prüflauf auch ohne Kennzeichen
		keys = [m["key"] for m in l["merkmale"]]
		with self.assertRaises(frappe.ValidationError):
			api.lauf_speichern(l["id"], {"werte": [{"m": keys[0], "s": 0, "w": "12,3x"}]})
		with self.assertRaises(frappe.ValidationError):
			api.lauf_speichern(l["id"], {"werte": [{"m": keys[0], "s": 7, "w": "12,3"}]})
		l = api.lauf_speichern(l["id"], {"werte": [
			{"m": keys[0], "s": 0, "w": "12,3"}, {"m": keys[0], "s": 1, "w": "12,1"}, {"m": keys[0], "s": 2, "w": "12,2"},
			{"m": keys[1], "s": 0, "w": "20,021"}, {"m": keys[1], "s": 1, "w": "20,031"}, {"m": keys[1], "s": 2, "w": "20,0"},
			{"m": keys[2], "s": 0, "g": "i.O."}, {"m": keys[2], "s": 1, "g": "i.O."},
			{"m": keys[3], "s": 0, "w": "6,4"},
		]})
		self.assertEqual(l["bewertung"]["einzel"][keys[0]], ["ok", "ok", "ok"])  # 12,3 liegt genau auf der Grenze
		self.assertEqual(l["bewertung"]["einzel"][keys[1]], ["ok", "nok", "ok"])
		self.assertEqual(l["bewertung"]["zeile"][keys[2]], "offen")
		self.assertEqual(l["ergebnis"], "n.i.O.")
		self.assertEqual(l["bewertung"]["teile"][1:], ["nok", "offen"])  # Ergebnis je Teil: Teil 2 Passung n.i.O., Teil 3 Lehre fehlt
		l = api.lauf_speichern(l["id"], {"werte": [{"m": keys[3], "s": 0, "w": ""}]})  # leeren = löschen
		self.assertFalse([w for w in l["werte"] if w["m"] == keys[3]])

		# Plan ändern setzt die Freigabe zurück; Abschluss verlangt sie
		api.plan_speichern(p["id"], {"allgKlasse": "f", "merkmale": p["merkmale"]})
		with self.assertRaises(frappe.ValidationError):
			api.lauf_abschliessen(l["id"])
		api.plan_speichern(p["id"], {"allgKlasse": "m", "merkmale": p["merkmale"]})
		api.plan_freigeben(p["id"])
		self.assertEqual(api.lauf_abschliessen(l["id"]), {"offen": True, "fehlend": 4})
		l = api.lauf_abschliessen(l["id"], trotzdem=1)
		self.assertEqual((l["status"], l["ergebnis"]), ("Abgeschlossen", "n.i.O."))
		self.assertTrue(l["bericht"].endswith(".pdf"))
		with self.assertRaises(frappe.ValidationError):
			api.lauf_speichern(l["id"], {"werte": [{"m": keys[0], "s": 0, "w": "12"}]})
		# eingefroren: spätere Planänderung ändert den abgeschlossenen Lauf nicht
		pm = [dict(m) for m in api.plan_laden(p["id"])["plan"]["merkmale"]]
		pm[0]["oben"] = 0.5
		api.plan_speichern(p["id"], {"merkmale": pm})
		self.assertEqual(api.lauf_laden(l["id"])["merkmale"][0]["oben"], 0.1)

		for art in ("pdf", "zeichnung", "xlsx", "csv", "zip"):
			r = pruefbericht.ausgabe(l["id"], art)
			self.assertTrue(base64.b64decode(r["inhalt"]), art)
		text = base64.b64decode(pruefbericht.ausgabe(l["id"], "csv")["inhalt"]).decode("utf-8-sig")
		zeilen = list(csv.reader(io.StringIO(text), delimiter=";"))
		self.assertEqual(zeilen[1][1], "'=SUMME(A1)")  # Formel entschärft
		self.assertEqual(zeilen[1][7:10], ["12,3", "12,1", "12,2"])
		self.assertEqual(zeilen[2][-1], "n.i.O.")
		z = zipfile.ZipFile(io.BytesIO(base64.b64decode(pruefbericht.ausgabe(l["id"], "zip")["inhalt"])))
		self.assertEqual(len(z.namelist()), 4)
		from pypdf import PdfReader

		markiert = PdfReader(io.BytesIO(base64.b64decode(pruefbericht.ausgabe(l["id"], "zeichnung")["inhalt"])))
		self.assertIn("4", markiert.pages[0].extract_text())

		n = api.lauf_neue_fassung(l["id"])
		self.assertEqual((n["fassung"], n["status"], n["vorgaenger"]), (2, "Offen", l["id"]))
		self.assertEqual(len(n["werte"]), len(l["werte"]))
		self.assertEqual(frappe.db.get_value("Prueflauf", l["id"], "status"), "Ersetzt")
		api.lauf_loeschen(n["id"])
		self.assertEqual(frappe.db.get_value("Prueflauf", l["id"], "status"), "Abgeschlossen")

	def test_neue_revision_und_spalten(self):
		from cnc_one.api import pruefplan as api

		fb = self._fb("Erstes Stück je Los")
		p = api.plan_anlegen(fb.bauteil, fb.revision)["plan"]
		api.plan_speichern(p["id"], {"merkmale": [{"nr": 1, "x": 10, "y": 10, "bezeichnung": "Länge", "nenn": 45, "toleranz": "allgemein"}]})
		with self.assertRaises(frappe.ValidationError):
			api.plan_anlegen(fb.bauteil, fb.revision)  # gibt es schon
		with self.assertRaises(frappe.ValidationError):
			api.lauf_anlegen(fb.name)  # nicht freigegeben
		api.plan_freigeben(p["id"])
		l = api.lauf_anlegen(fb.name)
		self.assertEqual(l["spalten"], ["Teil 1"])
		l = api.lauf_speichern(l["id"], {"spalten": ["0001", "0002"], "werte": [{"m": l["merkmale"][0]["key"], "s": 1, "w": "45,1"}]})
		self.assertEqual(l["bewertung"]["einzel"][l["merkmale"][0]["key"]], ["offen", "ok"])
		l = api.lauf_speichern(l["id"], {"spalten": ["0001"]})
		self.assertEqual(l["werte"], [])  # Werte der entfernten Spalte sind weg
		# neue Revision aus der alten übernehmen
		frappe.db.set_value("Bauteil", fb.bauteil, "revision", "ZZB")
		b = frappe.get_doc("Bauteil", fb.bauteil)
		b.append("revisionen", {"revision": "ZZB", "zeichnung": b.zeichnung})
		b.save()
		neu = api.plan_anlegen(fb.bauteil, "ZZB", uebernehmen_von=p["id"])["plan"]
		self.assertEqual((neu["status"], len(neu["merkmale"]), neu["revision"]), ("Entwurf", 1, "ZZB"))
		self.assertIn("übernommen", neu["notiz"])

	def test_zeichnung_nachreichen(self):
		"""Ohne Zeichnung kein Prüfplan: die Zeichnung lässt sich auf der Prüfplan-Seite nachreichen (auch für eine Revision)."""
		from cnc_one.api import pruefplan as api

		fb = self._fb()
		frappe.db.set_value("Bauteil", fb.bauteil, "zeichnung", "")
		self.assertFalse(api.plan_fuer(fb.bauteil, "")["zeichnung"])
		f = frappe.get_doc({"doctype": "File", "file_name": "zz-nachgereicht.pdf", "attached_to_doctype": "Bauteil", "attached_to_name": fb.bauteil, "is_private": 1, "content": _demo_pdf()}).insert(ignore_permissions=True)
		r = api.zeichnung_hinterlegen(fb.bauteil, "", f.file_url)
		self.assertTrue(r["zeichnung"])
		self.assertTrue(api.plan_anlegen(fb.bauteil, "")["plan"]["id"])
		r = api.zeichnung_hinterlegen(fb.bauteil, "ZZ7", f.file_url)
		self.assertTrue(r["zeichnung"])
		self.assertEqual(frappe.db.get_value("Bauteil Revision", {"parent": fb.bauteil, "revision": "ZZ7"}, "zeichnung"), f.file_url)
		self.assertRaises(frappe.ValidationError, api.zeichnung_hinterlegen, fb.bauteil, "", "/private/files/fremd.pdf")

	def test_bauteil_nachtraeglich_zuordnen(self):
		"""Fertigungsbauteil ohne Bauteil: QS ordnet es über die Teilenummer zu (auch an der Auftragsposition)."""
		from cnc_one.api import pruefplan as api

		fb = self._fb()
		alt = fb.bauteil
		frappe.db.set_value("Fertigungsbauteil", fb.name, {"bauteil": None, "teilenummer": ""})
		pos = frappe.db.get_value("Auftragsposition", {"parent": fb.auftrag, "position_key": fb.auftragsposition_key}, "name")
		frappe.db.set_value("Auftragsposition", pos, "bauteil", None)
		self.assertRaises(frappe.ValidationError, api.bauteil_zuordnen, fb.name, "")
		r = api.bauteil_zuordnen(fb.name, "zz-pp-1")
		self.assertEqual(r["bauteil"], alt)  # vorhandenes Bauteil des Kunden, Groß/Klein egal
		self.assertEqual(frappe.db.get_value("Fertigungsbauteil", fb.name, ["bauteil", "teilenummer"]), (alt, "zz-pp-1"))
		self.assertEqual(frappe.db.get_value("Auftragsposition", pos, "bauteil"), alt)
		frappe.db.set_value("Fertigungsbauteil", fb.name, "bauteil", None)
		neu = api.bauteil_zuordnen(fb.name, "ZZ-PP-NEU")["bauteil"]
		self.assertNotEqual(neu, alt)
		self.assertEqual(frappe.db.get_value("Bauteil", neu, "teilenummer"), "ZZ-PP-NEU")
