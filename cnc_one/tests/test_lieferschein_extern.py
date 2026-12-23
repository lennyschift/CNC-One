import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import angebot, auftrag, belegdruck, fertigung, lieferschein
from cnc_one.api import lieferschein_extern as extern
from cnc_one.api import rechnung
from cnc_one.logic import lager
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen
from cnc_one.tests.test_angebot import teil

PLAN = [
	{"id": "p1", "name": "Drehen", "typ": "intern", "satz": 100, "ruestMin": 30, "stueckMin": 2},
	{"id": "p2", "name": "Eloxieren", "typ": "fremd", "lieferant": "ZZ Eloxal", "fremdProStk": 1, "eigenschaften": {"Farbe": "schwarz", "Schichtdicke": "20 µm"}},
	{"id": "p3", "name": "Prüfen", "typ": "intern", "satz": 80, "ruestMin": 0, "stueckMin": 1},
]


class TestLieferscheinExtern(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		fertigung.vorlage_checkliste_speichern([])
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Externkunde"}).insert().name
		for n, a in (("ZZ Eloxal", "Musterweg 1\n12345 Musterstadt"), ("ZZ Härterei", "")):
			frappe.get_doc({"doctype": "Lieferant", "lieferantenname": n, "adresse": a}).insert()
		a = angebot.senden(angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde}, "teile": [teil("t1", teilenummer="ZZ-X1")]})["id"])
		self.auf = auftrag.aus_angebot(a["id"], "", [{"angebotKey": "t1", "menge": 10, "termin": "2027-02-01", "arbeitsgaenge": PLAN}])["id"]
		self.fb = fertigung.starten(self.auf)["fertigung"][0]
		self.drehen, self.elox, self.pruefen = (x["id"] for x in self.fb["arbeitsgaenge"])

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def zeilen(self):
		return extern.vorschlaege(auftrag=self.auf)["zeilen"]

	def sendungen(self):
		fb = fertigung.fb_ui(frappe.get_doc("Fertigungsbauteil", self.fb["id"]))
		return next(a for a in fb["arbeitsgaenge"] if a["id"] == self.elox)["sendungen"]

	def anlegen(self, menge=10, lieferant="ZZ Eloxal", **kw):
		return extern.anlegen(lieferant, [{"fertigungId": self.fb["id"], "agId": self.elox, "menge": menge, **kw}])

	def test_vorschlag_folgt_der_fertigung(self):
		z = self.zeilen()
		self.assertEqual(len(z), 1)
		self.assertEqual((z[0]["lieferant"], z[0]["arbeitsgang"], z[0]["menge"], z[0]["bereit"], z[0]["offenDavor"]), ("ZZ Eloxal", "Eloxieren: schwarz, 20 µm", 10, 0, "Drehen"))
		fertigung.buchen(self.fb["id"], self.drehen, 4)
		z = self.zeilen()[0]
		self.assertEqual((z["menge"], z["bereit"], z["offen"]), (4, 4, 10))
		self.anlegen(4)
		z = self.zeilen()[0]
		self.assertEqual((z["menge"], z["bereit"], z["offen"]), (6, 0, 6))
		# geplante Sendung ohne Lieferschein erscheint mit ihrer Menge
		fertigung.sendung_anlegen(self.fb["id"], self.elox, 2)
		self.assertEqual([(bool(x["sendungId"]), x["menge"]) for x in self.zeilen()], [(True, 2), (False, 4)])
		self.assertNotIn("preis", str(self.zeilen()).lower())

	def test_ablauf_weg_und_zurueck(self):
		ls = self.anlegen()
		self.assertEqual((ls["art"], ls["empfaenger"], ls["kundeId"], ls["status"]), ("Lieferant", "ZZ Eloxal", "", "Bereit"))
		self.assertEqual(ls["adresse"], ["ZZ Eloxal", "Musterweg 1", "12345 Musterstadt"])
		p = ls["positionen"][0]
		self.assertEqual((p["auftragId"], p["bezugAuftrag"], p["fertigungId"]), ("", self.auf, self.fb["id"]))
		self.assertIn("Eloxieren: schwarz, 20 µm", p["hinweis"])
		s = self.sendungen()[0]
		self.assertEqual((s["menge"], s["datumWeg"], s["lieferschein"]), (10, "", ls["id"]))
		self.assertEqual(self.zeilen(), [])
		html = belegdruck.lieferschein_html(frappe.get_doc("Lieferschein", ls["id"]))[0]
		self.assertIn("Eloxieren", html)
		self.assertNotIn("ZZ Externkunde", html)  # der Lieferant sieht unseren Kunden nicht
		# einmal in der Fertigung „Ware zurück“: Lieferschein ist damit raus, die Menge gebucht
		fertigung.sendung_zurueck(self.fb["id"], self.elox, s["id"])
		self.assertEqual(frappe.db.get_value("Lieferschein", ls["id"], "status"), "Geliefert")
		s = self.sendungen()[0]
		self.assertTrue(s["datumWeg"] and s["datumZurueck"])
		self.assertRaises(frappe.ValidationError, lieferschein.stornieren, ls["id"])

	def test_zaehlt_nie_als_lieferung_an_den_kunden(self):
		bauteil = frappe.db.get_value("Fertigungsbauteil", self.fb["id"], "bauteil")
		self.assertTrue(bauteil)
		ls = self.anlegen()
		lieferschein.geliefert_setzen(ls["id"])
		self.assertTrue(self.sendungen()[0]["datumWeg"])
		self.assertEqual(lager.bestand(bauteil), 0)
		a = auftrag.auftrag_ui(frappe.get_doc("Auftrag", self.auf))
		self.assertEqual((a["lieferung"]["geliefert"], a["positionen"][0]["geliefert"], a["positionen"][0]["lieferscheine"]), (0, 0, []))
		self.assertFalse(any(x.get("lieferscheine") for x in rechnung.vorschlag(self.auf)["positionen"]))
		self.assertEqual(lieferschein.vorschlag(self.auf)["positionen"][0]["offen"], 10)
		lieferschein.stornieren(ls["id"])
		self.assertEqual(lager.bestand(bauteil), 0)
		self.assertEqual(self.sendungen(), [])  # Menge ist wieder offen
		self.assertEqual(self.zeilen()[0]["offen"], 10)

	def test_sendung_mit_lieferschein_ist_geschuetzt(self):
		ls = self.anlegen()
		s = self.sendungen()[0]["id"]
		self.assertRaises(frappe.ValidationError, fertigung.sendung_loeschen, self.fb["id"], self.elox, s)
		self.assertRaises(frappe.ValidationError, fertigung.arbeitsgang_weg, self.fb["id"], self.elox)
		self.assertRaises(frappe.ValidationError, self.anlegen, 10, sendungId=s)
		fertigung.sendung_weg(self.fb["id"], self.elox, s)
		self.assertEqual(frappe.db.get_value("Lieferschein", ls["id"], "status"), "Geliefert")
		# entfällt die Position im Auftrag, bleibt die Fertigung stehen: Ware ist beim Lieferanten
		key = frappe.db.get_value("Fertigungsbauteil", self.fb["id"], "auftragsposition_key")
		auftrag.aendern(self.auf, "ZZ entfällt", [{"key": key, "menge": 0}])
		self.assertTrue(frappe.db.exists("Fertigungsbauteil", self.fb["id"]))

	def test_freie_position_und_anderer_lieferant(self):
		ls = extern.anlegen("ZZ Härterei", [
			{"fertigungId": self.fb["id"], "agId": self.elox, "menge": 3}, {"bezeichnung": "Musterteil <b>x</b>", "menge": 1},
		], adresse="Neue Str. 2\n54321 Ort", adresse_merken=1)
		self.assertEqual(ls["adresse"], ["ZZ Härterei", "Neue Str. 2", "54321 Ort"])
		self.assertEqual(frappe.db.get_value("Lieferant", "ZZ Härterei", "adresse"), "Neue Str. 2\n54321 Ort")
		self.assertEqual(self.zeilen()[0]["lieferant"], "ZZ Härterei")
		lieferschein.geliefert_setzen(ls["id"])
		for falsch in ([], [{"bezeichnung": "", "menge": 1}], [{"bezeichnung": "x", "menge": 0}], [{"fertigungId": self.fb["id"], "agId": self.drehen, "menge": 1}]):
			self.assertRaises(frappe.ValidationError, extern.anlegen, "ZZ Eloxal", falsch)
		self.assertRaises(frappe.ValidationError, extern.anlegen, "ZZ gibtsnicht", [{"bezeichnung": "x", "menge": 1}])
