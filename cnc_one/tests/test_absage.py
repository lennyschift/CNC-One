"""Kein Auftrag: Angebot mit Absagegrund kennzeichnen, Gründe pflegen, zurücknehmen, Auswertung, Auftrag hebt auf.
Dazu die freie Lieferantenanfrage aus der Workbench (Freitext-Positionen mit Bezug zum Angebot)."""

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import anfrage, angebot, auftrag
from cnc_one.logic import auswertung
from cnc_one.tests.test_angebot import teil


class TestAbsage(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Vertrieb Einstellungen", "absagegruende", None)  # Standardliste (Rollback stellt sie wieder her)
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Absagekunde"}).insert().name

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def gesendet(self, teile=None):
		a = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde}, "teile": teile or [teil("t1", teilenummer="ZZ-AB1"), teil("t2", "Welle", "ZZ-AB2")]})
		return angebot.senden(a["id"])

	def test_standardliste_und_pflege(self):
		r = angebot.absagegruende_liste()
		self.assertEqual([g["id"] for g in r["gruende"]][:2], ["zu-teuer", "liefertermin"])
		self.assertTrue(r["darf"])
		neu = angebot.absagegruende_speichern([
			{"id": "zu-teuer", "text": "  Preis zu hoch ", "aktiv": True},
			{"text": "Qualität / Zertifikat fehlt"},
			{"text": "Qualität / Zertifikat fehlt"},
			{"text": ""},
			{"id": "sonstiges", "text": "Sonstiges", "aktiv": False},
		])["gruende"]
		self.assertEqual([g["id"] for g in neu], ["zu-teuer", "qualitaet-zertifikat-fehlt", "qualitaet-zertifikat-fehlt-2", "sonstiges"])
		self.assertEqual(neu[0]["text"], "Preis zu hoch")
		self.assertFalse(neu[3]["aktiv"])
		with self.assertRaises(frappe.ValidationError):
			angebot.absagegruende_speichern([{"text": "aus", "aktiv": False}])

	def test_ablehnen_mit_grund_notiz_und_abweichung_je_position(self):
		a = self.gesendet()
		with self.assertRaises(frappe.ValidationError):
			angebot.ablehnen(a["id"])  # ohne Grund
		with self.assertRaises(frappe.ValidationError):
			angebot.ablehnen(a["id"], "gibt-es-nicht")
		r = angebot.ablehnen(a["id"], "projekt-gestoppt", " Kunde verschiebt auf 2028 ", {"t2": "zu-teuer", "t1": "projekt-gestoppt"})
		self.assertEqual(r["status"], "Abgelehnt")
		ab = r["absage"]
		self.assertEqual((ab["grund"], ab["text"], ab["notiz"]), ("projekt-gestoppt", "Projekt gestoppt", "Kunde verschiebt auf 2028"))
		self.assertTrue(ab["am"])
		self.assertEqual(ab["positionen"], {"t2": {"grund": "zu-teuer", "text": "Zu teuer"}})
		# Grund ändern bei schon abgelehntem Angebot, Datum bleibt
		r2 = angebot.ablehnen(a["id"], "zu-teuer", "")
		self.assertEqual((r2["absage"]["text"], r2["absage"]["am"], r2["absage"]["positionen"]), ("Zu teuer", ab["am"], {}))
		# Umbenennen in der Liste ändert den Text am Angebot nicht
		angebot.absagegruende_speichern([{"id": "zu-teuer", "text": "Preis"}])
		self.assertEqual(frappe.db.get_value("Angebot", a["id"], "absagegrund_text"), "Zu teuer")

	def test_nur_gesendete_und_rueckgaengig(self):
		e = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde}, "teile": [teil("t1")]})
		with self.assertRaises(frappe.ValidationError):
			angebot.ablehnen(e["id"], "zu-teuer")
		a = self.gesendet()
		with self.assertRaises(frappe.ValidationError):
			angebot.absage_aufheben(a["id"])
		angebot.ablehnen(a["id"], "zu-teuer", "x", {"t1": "liefertermin"})
		r = angebot.absage_aufheben(a["id"])
		self.assertEqual((r["status"], r["absage"]), ("Gesendet", None))
		self.assertFalse(frappe.db.get_value("Angebotsposition", {"parent": a["id"], "position_key": "t1"}, "absagegrund_text"))

	def test_auftrag_hebt_die_absage_auf(self):
		a = self.gesendet()
		angebot.ablehnen(a["id"], "keine-rueckmeldung")
		auftrag.aus_angebot(a["id"], "", [{"angebotKey": "t1", "menge": 4}])
		d = frappe.get_doc("Angebot", a["id"])
		self.assertEqual((d.status, d.absagegrund_text or "", d.abgesagt_am), ("Gesendet", "", None))
		self.assertTrue(angebot.beauftragt(a["id"]))

	def test_auswertung_je_grund_und_position(self):
		a = self.gesendet()
		b = self.gesendet([teil("t1", teilenummer="ZZ-AB3")])
		angebot.ablehnen(a["id"], "projekt-gestoppt", "", {"t2": "zu-teuer"})
		angebot.ablehnen(b["id"], "zu-teuer")
		ids = [a["id"], b["id"]]
		filt = lambda x: [{"feld": "kunde", "werte": ["ZZ Absagekunde"]}]
		je_angebot = auswertung.auswerten({"quelle": "angebot", "wert": "anzahl", "zeitraum": {"art": "alle"}, "x": {"art": "gruppe", "feld": "absagegrund"}, "filter": filt(ids)}, True)
		werte = dict(zip([x["label"] for x in je_angebot["x"]], je_angebot["reihen"][0]["werte"]))
		self.assertEqual((werte.get("Projekt gestoppt"), werte.get("Zu teuer")), (1, 1))
		je_pos = auswertung.auswerten({"quelle": "absage", "wert": "netto", "zeitraum": {"art": "alle"}, "x": {"art": "gruppe", "feld": "grund"}, "filter": filt(ids)}, True)
		w = dict(zip([x["label"] for x in je_pos["x"]], je_pos["reihen"][0]["werte"]))
		netto = {p["key"]: p["ergebnis"]["gesamt"] for p in a["positionen"]}
		self.assertAlmostEqual(w["Projekt gestoppt"], netto["t1"], places=2)
		self.assertAlmostEqual(w["Zu teuer"], netto["t2"] + b["positionen"][0]["ergebnis"]["gesamt"], places=2)


class TestFreieAnfrageWorkbench(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Freikunde"}).insert().name
		frappe.get_doc({"doctype": "Lieferant", "lieferantenname": "ZZ Freilieferant"}).insert()
		self.angebot = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde}, "teile": [teil("t1", teilenummer="ZZ-FR1")]})["id"]

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_freitext_positionen_mit_und_ohne_bauteil(self):
		pos = [
			{"teil": {"name": "Gewindeeinsätze M6 einsetzen"}, "bemerkung": "laut Zeichnung, 12 Stück je Teil", "einheit": "Stk", "mengen": [20, 50], "liefertermin": "2027-01-15", "teilId": "t1"},
			{"teil": {"name": "Sonderschraube DIN 912 M6x40 A4"}, "einheit": "Stk", "mengen": [500]},
		]
		pos[0]["teil"]["teilenummer"] = "ZZ-FR1"
		r = anfrage.anlegen(self.angebot, ["ZZ Freilieferant"], pos, "", "Sonstiges", 1)[0]
		self.assertEqual((r["angebotId"], r["art"]), (self.angebot, "Sonstiges"))
		self.assertEqual([p["key"] for p in r["positionen"]], ["frei:1", "frei:2"])
		self.assertEqual((r["positionen"][0]["liefertermin"], r["positionen"][0]["bemerkung"], r["positionen"][0]["teilId"]), ("2027-01-15", "laut Zeichnung, 12 Stück je Teil", "t1"))
		d = frappe.get_doc("Lieferantenanfrage", r["id"])
		self.assertTrue(d.positionen[0].bauteil)  # Bezug zum Bauteil: Zeichnung kann mit
		self.assertFalse(d.positionen[1].bauteil)
		self.assertTrue(anfrage.ist_frei(d))
		# Ändern bleibt eine freie Anfrage (Schlüssel frei:…)
		neu = anfrage.aendern(r["vorgang"], ["ZZ Freilieferant"], [{**pos[1], "mengen": [1000]}])["neu"][0]
		self.assertEqual([p["key"] for p in neu["positionen"]], ["frei:1"])

	def test_freie_position_braucht_text_und_menge(self):
		with self.assertRaises(frappe.ValidationError):
			anfrage.anlegen(self.angebot, ["ZZ Freilieferant"], [{"teil": {"name": " "}, "mengen": [1]}], "", "Sonstiges", 1)
		with self.assertRaises(frappe.ValidationError):
			anfrage.anlegen(self.angebot, ["ZZ Freilieferant"], [{"teil": {"name": "Etwas"}, "mengen": []}], "", "Sonstiges", 1)
