"""Revisionen: Regel je Kunde (Revision im Dateinamen), ausgeblendete Bereiche, vorherige Revision für den Vergleich."""

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import angebot, bauteil, historie, revision
from cnc_one.api.stamm import kunde_ui
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen
from cnc_one.tests.test_angebot import teil
from cnc_one.tests.test_dateien import leeres_pdf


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


class TestAlterStand(IntegrationTestCase):
	"""Alte Zeichnungen und Modelle von Hand am Bauteil einordnen (Daten von vor CNC One)."""

	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Altbestand"}).insert().name

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def datei(self, b, name, inhalt=None, dt="Bauteil"):
		inhalt = inhalt or (leeres_pdf(name) if name.endswith(".pdf") else f"ISO-10303-21; {name}".encode())
		return frappe.get_doc({"doctype": "File", "file_name": name, "attached_to_doctype": dt, "attached_to_name": b, "is_private": 1, "content": inhalt}).insert(ignore_permissions=True).file_url

	def teil_aus_angebot(self, rev="C", nr="ZZ-ALT-1"):
		a = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde}, "teile": [teil("t1", "Flansch", nr)]})
		pdf = self.datei(a["id"], f"zz-alt-{rev}.pdf", dt="Angebot")
		t = teil("t1", "Flansch", nr)
		t.update(revision=rev, dateien=[{"name": "c.pdf", "art": "Zeichnung", "url": pdf}])
		a = angebot.entwurf_speichern({"id": a["id"], "kopf": {"kundeId": self.kunde}, "teile": [t]})
		return a, a["positionen"][0]["bauteilId"], pdf, t

	def reihe(self, b):
		return [z.revision for z in frappe.get_doc("Bauteil", b).revisionen]

	def test_rang(self):
		self.assertLess(revision.rang("A", "B"), 0)
		self.assertGreater(revision.rang("AA", "Z"), 0)
		self.assertLess(revision.rang("9", "10"), 0)
		self.assertLess(revision.rang("3", "A"), 0)
		self.assertEqual(revision.rang("Rev. b", "B"), 0)
		self.assertLess(revision.rang("", "A"), 0)
		self.assertIsNone(revision.rang("A1", "B"))

	def test_alter_stand_vor_dem_aktuellen(self):
		a, b, pdf, t = self.teil_aus_angebot("C")
		revision.alter_stand_speichern(b, "B", self.datei(b, "zz-alt-b.pdf"), gefertigt=1, notiz="2022, 20 Stk")
		r = revision.alter_stand_speichern(b, "A", self.datei(b, "zz-alt-a.pdf"))
		self.assertEqual((self.reihe(b), r["revision"], r["zeichnung"]), (["A", "B", "C"], "C", pdf))
		self.assertEqual([(x["revision"], x["aktuell"], x["vonHand"]) for x in r["revisionen"]], [("C", True, False), ("B", False, True), ("A", False, True)])
		self.assertEqual(bauteil.vorherige_revision(b)["revision"], "B")
		self.assertEqual(r["frueher"], {"gefertigt": True, "notiz": "Rev. B · 2022, 20 Stk"})
		w = historie.wiederholung([b])[b]
		self.assertEqual((w["frueher"], w["altstaende"]), (True, [{"revision": "B", "notiz": "2022, 20 Stk"}]))
		# erneutes Speichern des Angebots lässt die alten Stände in Ruhe, die Workbench bekommt sie mit
		a = angebot.entwurf_speichern({"id": a["id"], "kopf": {"kundeId": self.kunde}, "teile": [t]})
		self.assertEqual(self.reihe(b), ["A", "B", "C"])
		self.assertEqual([x["gefertigt"] for x in a["positionen"][0]["bauteilRevisionDateien"]], [False, True, False])
		# auch wenn das Bauteil aus dem Angebot verschwindet, bleibt es mit den alten Ständen
		angebot.entwurf_speichern({"id": a["id"], "kopf": {"kundeId": self.kunde}, "teile": []})
		self.assertTrue(frappe.db.exists("Bauteil", b))

	def test_modell_nachgereicht_und_gleicher_index(self):
		_a, b, pdf, _t = self.teil_aus_angebot("B")
		revision.alter_stand_speichern(b, "A", self.datei(b, "zz-alt-a1.pdf"))
		revision.alter_stand_speichern(b, "a", step_datei=self.datei(b, "zz-alt-a1.step"))
		self.assertEqual(self.reihe(b), ["A", "B"])
		self.assertTrue(frappe.get_doc("Bauteil", b).revisionen[0].step_datei)
		# Zeichnung ohne neuen Index geändert: gleicher Buchstabe, andere Datei
		alt = self.datei(b, "zz-alt-b1.pdf")
		r = revision.alter_stand_speichern(b, "B", alt)
		self.assertEqual((self.reihe(b), r["zeichnung"]), (["A", "B", "B"], pdf))
		self.assertTrue(r["revisionen"][1]["aeltereFassung"])
		self.assertEqual(bauteil.vorherige_revision(b)["zeichnung"], alt)

	def test_dieselbe_datei_ist_unveraendert(self):
		_a, b, pdf, _t = self.teil_aus_angebot("B")
		with open(frappe.get_site_path(pdf.lstrip("/")), "rb") as f:
			url = self.datei(b, "zz-ganz-anders.pdf", f.read())
		r = revision.alter_stand_speichern(b, "B", url, gefertigt=1, notiz="2021")
		self.assertTrue(r["unveraendert"])
		self.assertEqual((self.reihe(b), r["revisionen"][0]["gefertigt"], r["zeichnung"]), (["B"], True, pdf))

	def test_bauteil_ohne_stand(self):
		b = frappe.get_doc({"doctype": "Bauteil", "kunde": self.kunde, "teilenummer": "ZZ-ALT-9"}).insert().name
		r = revision.alter_stand_speichern(b, "B", self.datei(b, "zz-alt9-b.pdf"), gefertigt=1)
		self.assertEqual((r["revision"], bool(r["zeichnung"])), ("B", True))
		self.assertEqual(revision.alter_stand_speichern(b, "A", self.datei(b, "zz-alt9-a.pdf"))["revision"], "B")
		r = revision.alter_stand_speichern(b, "D", self.datei(b, "zz-alt9-d.pdf"))
		self.assertEqual((self.reihe(b), r["revision"]), (["A", "B", "D"], "D"))
		# die neue Bestellung mit Rev. E wird danach die aktuelle
		_a, b2, _pdf, _t = self.teil_aus_angebot("E", "ZZ-ALT-9")
		self.assertEqual((b2, self.reihe(b)[-1], frappe.db.get_value("Bauteil", b, "revision")), (b, "E", "E"))
		self.assertEqual(bauteil.vorherige_revision(b)["revision"], "D")

	def test_entfernen_und_pruefungen(self):
		_a, b, pdf, _t = self.teil_aus_angebot("B")
		url = self.datei(b, "zz-alt-weg.pdf")
		r = revision.alter_stand_speichern(b, "A", url)
		with self.assertRaises(frappe.ValidationError):
			revision.alter_stand_entfernen(b, r["revisionen"][0]["id"])  # aus dem Angebot
		r = revision.alter_stand_entfernen(b, r["zeile"])
		self.assertEqual((self.reihe(b), r["zeichnung"]), (["B"], pdf))
		for falsch in ({"zeichnung": "/private/files/fremd.pdf"}, {"step_datei": url}, {}):
			with self.assertRaises(frappe.ValidationError):
				revision.alter_stand_speichern(b, "A", **falsch)
