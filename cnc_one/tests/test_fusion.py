"""STEP-Modelle in Fusion öffnen: PC einrichten (eigener Schlüssel), bereitstellen, vom Add-in abholen, Datei laden, sperren."""

import json
from contextlib import contextmanager
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import fusion
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen

BENUTZER = "zz-fusion-test@example.com"


class TestFusion(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.vorher = dateien_vorher()
		if not frappe.db.exists("User", BENUTZER):
			frappe.get_doc({"doctype": "User", "email": BENUTZER, "first_name": "ZZ Fusion", "send_welcome_email": 0, "roles": [{"role": "CNC Vertrieb"}]}).insert(ignore_permissions=True)
		self.datei = frappe.get_doc({"doctype": "File", "file_name": "ZZ-Fusion-Teil.step", "is_private": 0, "content": b"ISO-10303-21;\nEND-ISO-10303-21;\n"}).insert()
		self.anderes = frappe.get_doc({"doctype": "File", "file_name": "ZZ-Fusion-Anderes.step", "is_private": 0, "content": b"ISO-10303-21;\n"}).insert()
		self._cache_leeren()
		frappe.set_user(BENUTZER)

	def tearDown(self):
		frappe.set_user("Administrator")
		self._cache_leeren()
		eigene_dateien_loeschen(self.vorher)
		frappe.db.rollback()

	def _cache_leeren(self):
		for art in ("auftraege", "gesehen", "frei"):
			frappe.cache.delete_value(fusion._schluessel(art, BENUTZER))

	@contextmanager
	def addin(self, schluessel):
		"""Aufruf wie vom Add-in: ohne Anmeldung, nur mit dem Schlüssel im Kopf."""
		frappe.set_user("Guest")
		try:
			with patch.object(frappe, "get_request_header", lambda k, d=None: schluessel if k == fusion.KOPF else d):
				yield
		finally:
			frappe.set_user(BENUTZER)

	def _befehl_schluessel(self, befehl):
		return json.loads(befehl.split("'")[-4])["schluessel"]

	def test_einrichten_abholen_laden_sperren(self):
		r = fusion.einrichten("CAM-PC Halle")
		key = self._befehl_schluessel(r["befehl"])
		self.assertTrue(key.startswith("cnc1_"))
		z = frappe.get_doc("Fusion Zugang", r["zugang"]["id"])
		self.assertEqual((z.benutzer, z.bezeichnung), (BENUTZER, "CAM-PC Halle"))
		self.assertEqual(z.schluessel_hash, fusion.fingerabdruck(key))
		self.assertNotIn(key, json.dumps(z.as_dict(), default=str))  # nur der Fingerabdruck

		self.assertFalse(fusion.oeffnen(self.datei.file_url, "ZZ-100 Flansch")["verbunden"])
		with self.addin(key):
			auftraege = fusion.abholen()
			self.assertEqual(frappe.session.user, BENUTZER)
		self.assertEqual([a["name"] for a in auftraege], ["ZZ-100 Flansch"])
		self.assertTrue(fusion.zugaenge()["zugaenge"][0]["verbunden"])
		with self.addin(key):
			self.assertEqual(fusion.abholen(), [])  # abgeholt ist abgeholt
			fusion.datei(self.datei.file_url)
			self.assertEqual(frappe.local.response.filecontent, b"ISO-10303-21;\nEND-ISO-10303-21;\n")
			# nur Modelle, die gerade an Fusion geschickt wurden
			with self.assertRaises(frappe.PermissionError):
				fusion.datei(self.anderes.file_url)

		fusion.sperren(z.name)
		with self.addin(key), self.assertRaises(frappe.AuthenticationError):
			fusion.abholen()

	def test_ohne_oder_mit_falschem_schluessel(self):
		for falsch in ("", "irgendwas", "cnc1_falsch"):
			with self.addin(falsch), self.assertRaises(frappe.AuthenticationError):
				fusion.abholen()
			with self.addin(falsch), self.assertRaises(frappe.AuthenticationError):
				fusion.datei(self.datei.file_url)

	def test_jeder_pc_eigener_schluessel_fremde_nicht_sperrbar(self):
		a = fusion.einrichten("PC A")
		b = fusion.einrichten("PC B")
		self.assertNotEqual(self._befehl_schluessel(a["befehl"]), self._befehl_schluessel(b["befehl"]))
		self.assertEqual([z["bezeichnung"] for z in fusion.zugaenge()["zugaenge"]], ["PC A", "PC B"])
		fusion.sperren(a["zugang"]["id"])
		with self.addin(self._befehl_schluessel(b["befehl"])):
			self.assertEqual(fusion.abholen(), [])  # B läuft weiter
		frappe.set_user("Administrator")
		fremd = frappe.get_doc({"doctype": "Fusion Zugang", "benutzer": "Administrator", "bezeichnung": "Fremd", "schluessel_hash": "x" * 64}).insert()
		frappe.set_user(BENUTZER)
		with self.assertRaises(frappe.PermissionError):
			fusion.sperren(fremd.name)
		with self.assertRaises(frappe.ValidationError):
			fusion.einrichten("  ")

	def test_nur_step_und_vorhandene_dateien(self):
		with self.assertRaises(frappe.ValidationError):
			fusion.oeffnen("/private/files/zeichnung.pdf")
		with self.assertRaises(frappe.PermissionError):
			fusion.oeffnen("/private/files/gibt-es-nicht-zz.step")

	def test_alte_auftraege_verfallen(self):
		key = self._befehl_schluessel(fusion.einrichten("PC")["befehl"])
		fusion.oeffnen(self.datei.file_url)
		roh = json.loads(frappe.cache.get_value(fusion._schluessel("auftraege")))
		roh[0]["zeit"] -= fusion.WARTEN_SEK + 1
		frappe.cache.set_value(fusion._schluessel("auftraege"), json.dumps(roh))
		with self.addin(key):
			self.assertEqual(fusion.abholen(), [])

	def test_einrichtungsbefehl(self):
		b = fusion.einrichtungsbefehl("http://192.0.2.1", "cnc1_abc")
		self.assertIn("AddIns\\CNCOne", b)
		self.assertIn("http://192.0.2.1/assets/cnc_one/fusion/CNCOne/$f", b)
		self.assertIn('{"server": "http://192.0.2.1", "schluessel": "cnc1_abc"}', b)
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			fusion.einrichten("PC")  # nicht als Administrator

	def test_rohteil_wird_mitgegeben_und_geprueft(self):
		key = self._befehl_schluessel(fusion.einrichten("PC")["befehl"])
		quader = {"art": "Quader", "mitte": [25, 20, 11], "richtungX": [1, 0, 0], "richtungY": [0, 1, 0], "masse": [52, 40, 22], "text": "Quader 52 × 40 × 22"}
		fusion.oeffnen(self.datei.file_url, "ZZ-100", json.dumps(quader))
		rund = {"art": "Rund", "von": [0, 0, 0], "bis": [0, 0, 60], "durchmesser": 50, "text": "Rund ⌀50 × 60"}
		fusion.oeffnen(self.datei.file_url, "ZZ-100", json.dumps(rund))
		fusion.oeffnen(self.datei.file_url, "ZZ-100")
		with self.addin(key):
			a = fusion.abholen()
		self.assertEqual([x["rohteil"] for x in a], [quader, rund, None])
		self.assertEqual(a[0]["datei"], "ZZ-Fusion-Teil.step")  # Dateiname fürs Add-in
		for kaputt in ('{"art": "Quader"}', '{"art": "Rund", "von": [0,0,0], "bis": [0,0,0], "durchmesser": 5}', '{"art": "Rund", "von": [0,0,0], "bis": [0,0,1], "durchmesser": -5}', "kein json", '{"art": "Kugel"}'):
			with self.assertRaises(frappe.ValidationError):
				fusion.oeffnen(self.datei.file_url, "ZZ", kaputt)

	def test_aktualisierungsbefehl_ohne_schluessel(self):
		b = fusion.aktualisierungsbefehl("http://192.0.2.1")
		self.assertIn("http://192.0.2.1/assets/cnc_one/fusion/CNCOne/$f", b)
		self.assertNotIn("config.json", b)

	def test_verknuepfung_ziele_und_senden(self):
		from io import BytesIO

		from werkzeug.datastructures import FileStorage

		from cnc_one.api import bauteil

		frappe.set_user("Administrator")
		kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Fusionkunde"}).insert().name
		bt = bauteil.plan_setzen(kunde, "ZZ-FUS_77", [{"id": "zz-f1", "name": "Fräsen", "typ": "intern"}, {"id": "zz-f2", "name": "Eloxieren", "typ": "fremd"}], "ZZ Platte").name
		frappe.set_user(BENUTZER)
		key = self._befehl_schluessel(fusion.einrichten("PC")["befehl"])
		fusion.oeffnen(self.datei.file_url, "ZZ", bauteil=bt, revision="")
		fusion.oeffnen(self.datei.file_url, "ZZ", bauteil="BT-gibt-es-nicht")
		with self.addin(key):
			a, ohne = fusion.abholen()
			self.assertIsNone(ohne["ziel"])
			self.assertEqual((a["ziel"]["bauteil"], a["ziel"]["fb"], a["ziel"]["teilenummer"]), (bt, "", "ZZ-FUS_77"))
			z = fusion.ziele(bauteil=bt)[0]
			self.assertEqual([(x["nr"], x["name"]) for x in z["ags"]], [(1, "Fräsen")])  # nur eigene Arbeitsgänge
			self.assertEqual([x["bauteil"] for x in fusion.ziele("FUS_77")], [bt])
			self.assertEqual(fusion.ziele("FUS%77"), [])  # Platzhalter gelten als Zeichen
			self.assertEqual(fusion.ziele("ZZ"), [])
			datei = FileStorage(BytesIO(b"\x89PNG\r\n\x1a\nzz"), filename="Rüstblatt Setup1.png")
			angaben = json.dumps({"setup": "Setup1", "werkzeuge": [{"nr": 12, "text": "Schaftfräser", "durchmesser": "10 mm", "auskragung": "35 mm", "x": 1}, "quatsch"]})
			with patch.object(frappe.local, "request", frappe._dict(files={"file": datei}), create=True):
				r = fusion.senden("zz-f1", bauteil=bt, angaben=angaben)
			self.assertEqual(r["orte"], ["Bauteil"])
		e = fusion.programm.fuer(bauteil=bt)["ags"]["zz-f1"]["programme"][0]
		self.assertEqual((e["name"], e["bemerkung"]), ("Rüstblatt Setup1.png", "aus Fusion"))
		self.assertEqual(e["angaben"], {"setup": "Setup1", "werkzeuge": [{"nr": "12", "text": "Schaftfräser", "durchmesser": "10 mm", "auskragung": "35 mm"}]})
		for aufruf in (lambda: fusion.ziele("FUS_77"), lambda: fusion.senden("zz-f1", bauteil=bt), fusion.fassung):
			with self.addin("cnc1_falsch"), self.assertRaises(frappe.AuthenticationError):
				aufruf()
		with self.addin(key):
			self.assertEqual({len(x) for x in fusion.fassung().values()}, {64})
