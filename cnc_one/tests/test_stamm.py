import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import stamm
from cnc_one.setup import rollen


class TestStamm(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_rollen_sind_angelegt(self):
		for r in rollen.ROLLEN:
			self.assertTrue(frappe.db.exists("Role", r), r)

	def test_bootstrap_liefert_alle_bereiche(self):
		frappe.get_doc({"doctype": "Maschine", "maschinenname": "ZZ Testmaschine", "satz": 99}).insert()
		daten = stamm.bootstrap()
		for key in ("benutzer", "kunden", "lieferanten", "maschinen", "materialien", "arten", "vorlagen"):
			self.assertIn(key, daten)
		self.assertIn({"name": "ZZ Testmaschine", "satz": 99, "arbeitsgaenge": [], "automation": False, "stundenTag": 8, "steuerung": ""}, daten["maschinen"])
		self.assertEqual(daten["benutzer"]["id"], "Administrator")

	def test_gast_hat_keinen_zugriff(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			stamm.bootstrap()

	def test_art_anlegen_aendern_loeschen(self):
		a = stamm.art_speichern("ZZ Testart", "fremd")
		self.assertEqual(a["name"], "ZZ Testart")
		self.assertEqual(a["typ"], "fremd")
		b = stamm.art_speichern("ZZ Testart neu", "intern", id=a["id"])
		self.assertEqual(b["id"], a["id"])
		self.assertEqual((b["name"], b["typ"]), ("ZZ Testart neu", "intern"))
		stamm.art_loeschen(a["id"])
		self.assertFalse(frappe.db.exists("Arbeitsgangart", a["id"]))

	def test_behandlung_mit_eigenschaften_und_arbeitsgang_mit_auswahl(self):
		a = stamm.art_speichern("ZZ Eloxieren", "fremd", eigenschaften=[
			{"name": " Farbe ", "werte": ["schwarz", " ", "natur", "schwarz"]},
			{"name": "Schichtdicke", "werte": ["20 µm"]},
			{"name": "farbe", "werte": ["doppelt"]},
			{"name": "", "werte": ["weg"]},
		], schreibweisen=["Eloxal", " "])
		self.assertEqual(a["eigenschaften"], [{"name": "Farbe", "werte": ["schwarz", "natur"]}, {"name": "Schichtdicke", "werte": ["20 µm"]}])
		self.assertEqual(a["schreibweisen"], ["Eloxal"])
		# ohne Angabe bleiben sie beim Umbenennen erhalten
		b = stamm.art_speichern("ZZ Eloxieren 2", "fremd", id=a["id"])
		self.assertEqual((len(b["eigenschaften"]), b["schreibweisen"]), (2, ["Eloxal"]))
		z = stamm.arbeitsgang_zeile({"name": "ZZ Eloxieren 2", "typ": "fremd", "eigenschaften": {"Farbe": "schwarz", "Schichtdicke": "20 µm", "Leer": " "}})
		self.assertEqual(frappe.parse_json(z["eigenschaften"]), {"Farbe": "schwarz", "Schichtdicke": "20 µm"})
		self.assertIsNone(stamm.arbeitsgang_zeile({"name": "Fräsen", "typ": "intern"})["eigenschaften"])
		self.assertEqual(stamm.ag_text("Eloxieren", {"Farbe": "schwarz", "Schichtdicke": "20 µm"}), "Eloxieren: schwarz, 20 µm")
		self.assertEqual(stamm.ag_text("Fräsen"), "Fräsen")

	def test_art_name_ist_eindeutig(self):
		stamm.art_speichern("ZZ Doppelt", "intern")
		with self.assertRaises(frappe.ValidationError):
			stamm.art_speichern("zz doppelt", "fremd")

	def test_vorlage_bleibt_beim_speichern_erhalten(self):
		frappe.get_doc({"doctype": "Maschine", "maschinenname": "ZZ M1", "satz": 50}).insert()
		frappe.get_doc({"doctype": "Lieferant", "lieferantenname": "ZZ Lieferant"}).insert()
		v = stamm.vorlage_speichern({
			"name": "ZZ Vorlage",
			"kundeId": "",
			"arbeitsgaenge": [
				{"id": "ag-1", "name": "Drehen", "typ": "intern", "maschine": "ZZ M1", "satz": 50, "ruestMin": 30, "stueckMin": 2.5},
				{"id": "ag-2", "name": "Härten", "typ": "fremd", "lieferant": "ZZ Lieferant", "fremdProStk": 1.2, "fremdEinmal": 40, "eigenProzent": 12.5, "eigenEinmal": 25},
			],
		})
		self.assertEqual([a["id"] for a in v["arbeitsgaenge"]], ["ag-1", "ag-2"])
		self.assertEqual(v["arbeitsgaenge"][0], {
			"id": "ag-1", "name": "Drehen", "typ": "intern", "maschine": "ZZ M1", "satz": 50, "ruestMin": 30,
			"stueckMin": 2.5, "ruestDirekt": False, "ruestEuro": 0, "stueckDirekt": False, "stueckEuro": 0, "lieferant": "", "fremdProStk": 0, "fremdEinmal": 0, "eigenProzent": 0, "eigenEinmal": 0, "anfrageId": "", "serie": False, "hinweis": "", "eigenschaften": {},
		})
		self.assertEqual(v["arbeitsgaenge"][1]["typ"], "fremd")
		self.assertEqual(v["arbeitsgaenge"][1]["fremdEinmal"], 40)
		self.assertEqual((v["arbeitsgaenge"][1]["eigenProzent"], v["arbeitsgaenge"][1]["eigenEinmal"]), (12.5, 25))

		# Aktualisieren: eine Zeile weniger, Name geändert
		v["name"] = "ZZ Vorlage 2"
		v["arbeitsgaenge"] = v["arbeitsgaenge"][1:]
		w = stamm.vorlage_speichern(v)
		self.assertEqual(w["id"], v["id"])
		self.assertEqual(w["name"], "ZZ Vorlage 2")
		self.assertEqual([a["id"] for a in w["arbeitsgaenge"]], ["ag-2"])

		stamm.vorlage_loeschen(v["id"])
		self.assertFalse(frappe.db.exists("Arbeitsplan Vorlage", v["id"]))

	def test_vorlage_ohne_namen_bekommt_einen(self):
		v = stamm.vorlage_speichern({"name": "  ", "arbeitsgaenge": []})
		self.assertTrue(v["name"])

	def test_kunde_in_der_form_der_oberflaeche(self):
		k = frappe.get_doc({
			"doctype": "Kunde", "kundenname": "ZZ Kunde GmbH", "lieferantennummer": "777",
			"adressen": [{"typ": "Rechnung und Lieferung", "strasse": "Weg 1", "plz": "72000", "ort": "Stadt", "standard": 1}],
			"kontakte": [{"anrede": "Frau", "vorname": "Eva", "nachname": "Muster", "email": "e@m.example", "ist_rechnungskontakt": 1}],
		}).insert()
		ui = stamm.kunde_ui(k)
		self.assertEqual(ui["name"], "ZZ Kunde GmbH")
		self.assertEqual(ui["lieferantennr"], "777")
		self.assertEqual(ui["adresse"], ["Weg 1", "72000 Stadt"])
		self.assertEqual(ui["kontakt"], {"name": "Frau Eva Muster", "email": "e@m.example"})

	def test_kunde_ohne_adresse_und_kontakt(self):
		k = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Leer"}).insert()
		ui = stamm.kunde_ui(k)
		self.assertEqual(ui["adresse"], [])
		self.assertIsNone(ui["kontakt"])

	def test_einstellungen_je_benutzer(self):
		self.assertEqual(stamm.einstellungen()["theme"], "")
		stamm.einstellung_setzen("theme", "dark")
		stamm.einstellung_setzen("workbenchAngebot", "ANG-2026-0007")
		e = stamm.bootstrap()["benutzer"]["einstellungen"]
		self.assertEqual((e["theme"], e["workbenchAngebot"], e["workbenchAuswahl"]), ("dark", "ANG-2026-0007", ""))
		stamm.einstellung_setzen("workbenchAngebot", "")
		self.assertEqual(stamm.einstellungen()["workbenchAngebot"], "")

	def test_einstellungen_anderer_benutzer_bleiben_unberuehrt(self):
		stamm.einstellung_setzen("theme", "dark")
		self.assertEqual(stamm.einstellungen("test@example.com")["theme"], "")

	def test_einstellung_wird_geprueft(self):
		with self.assertRaises(frappe.ValidationError):
			stamm.einstellung_setzen("gibtsnicht", "x")
		with self.assertRaises(frappe.ValidationError):
			stamm.einstellung_setzen("theme", "bunt")
		with self.assertRaises(frappe.ValidationError):
			stamm.einstellung_setzen("workbenchAngebot", "x" * 200)

	def test_einstellung_braucht_anmeldung(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			stamm.einstellung_setzen("theme", "dark")
