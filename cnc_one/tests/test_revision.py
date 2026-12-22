"""Revisionen: Regel je Kunde (Revision im Dateinamen), ausgeblendete Bereiche, vorherige Revision für den Vergleich."""

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import bauteil, revision
from cnc_one.api.stamm import kunde_ui


class TestRevision(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Revisionskunde"}).insert().name

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_regel_und_bereiche_am_kunden(self):
		r = revision.regel_speichern(self.kunde, {"trenner": "_ -", "anzahl": 4, "vonHinten": 1, "muster": "^[A-Z0-9]{1,2}$", "beispiel": "216039_10241758_dra_B"})
		self.assertEqual(r["vonHinten"], 1)
		z = revision.ausblenden_speichern(self.kunde, [{"x": 0.7, "y": 0.8, "b": 0.3, "h": 0.2}, {"x": "kaputt"}, {"x": 0.1, "y": 0.1, "b": 0, "h": 0.1}])
		self.assertEqual(z, [{"x": 0.7, "y": 0.8, "b": 0.3, "h": 0.2}])
		ui = kunde_ui(frappe.get_doc("Kunde", self.kunde))
		self.assertEqual((ui["revisionRegel"]["anzahl"], ui["vergleichAusblenden"]), (4, z))
		with self.assertRaises(frappe.ValidationError):
			revision.regel_speichern(self.kunde, {"vonHinten": 1, "muster": "(["})
		self.assertIsNone(revision.regel_speichern(self.kunde, None))
		self.assertIsNone(kunde_ui(frappe.get_doc("Kunde", self.kunde))["revisionRegel"])

	def test_vorherige_revision(self):
		b = frappe.get_doc({"doctype": "Bauteil", "kunde": self.kunde, "teilenummer": "ZZ-REV-1", "revision": "C", "zeichnung": "/private/files/zz-c.pdf", "revisionen": [
			{"revision": "A", "zeichnung": "/private/files/zz-a.pdf", "step_datei": "/private/files/zz-a.step"},
			{"revision": "B", "zeichnung": "/private/files/zz-b.pdf"},
			{"revision": "C", "zeichnung": "/private/files/zz-c.pdf", "step_datei": "/private/files/zz-a.step"},
		]}).insert()
		self.assertEqual(bauteil.vorherige_revision(b.name)["revision"], "B")
		self.assertEqual(bauteil.vorherige_revision(b.name, "B"), {"revision": "A", "zeichnung": "/private/files/zz-a.pdf", "stepDatei": "/private/files/zz-a.step"})
		self.assertIsNone(bauteil.vorherige_revision(b.name, "A"))
		self.assertEqual(bauteil.dateien_fuer(b.name, "C")["vorher"]["revision"], "B")

	def test_quellen_fuer_manuellen_vergleich(self):
		b = frappe.get_doc({"doctype": "Bauteil", "kunde": self.kunde, "teilenummer": "ZZ-QUELLE-7", "bezeichnung": "ZZ Flansch", "revision": "B", "revisionen": [
			{"revision": "A", "zeichnung": "/private/files/zz-q-a.pdf"},
			{"revision": "B", "step_datei": "/private/files/zz-q-b.step"},
		]}).insert()
		self.assertEqual(revision.quellen("Z"), [])
		# auf der Test-VM liegen weitere ZZ-Teile gleichen Namens aus Handtests
		gefunden = [x for x in revision.quellen("zz flansch") if x["kundeId"] == self.kunde]
		self.assertEqual([x["id"] for x in gefunden], [b.name])
		self.assertEqual([r["revision"] for r in gefunden[0]["revisionen"]], ["B", "A"])
		self.assertEqual(revision.quellen(bauteil=b.name)[0]["teilenummer"], "ZZ-QUELLE-7")
