"""Schutz der Kundenzeichnungen: Wer nur „CNC Fertigung“ hat, bekommt Originale nicht, die geschwärzte Fassung schon."""

import frappe
from frappe.core.doctype.file.utils import find_file_by_url
from frappe.tests import IntegrationTestCase

from cnc_one.logic import zeichnungsschutz
from cnc_one.tests.test_schwaerzen import bild_pdf, text_pdf

FERTIGUNG = "zz-fertigung@zz-test.invalid"
BUERO = "zz-buero@zz-test.invalid"


def _benutzer(mail, rolle):
	if not frappe.db.exists("User", mail):
		u = frappe.get_doc({"doctype": "User", "email": mail, "first_name": "ZZ", "send_welcome_email": 0}).insert(ignore_permissions=True)
		u.add_roles(rolle)
	return mail


class TestZeichnungsschutz(IntegrationTestCase):
	def setUp(self):
		from cnc_one.tests.dateischutz import dateien_vorher

		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.fertigung = _benutzer(FERTIGUNG, "CNC Fertigung")
		self.buero = _benutzer(BUERO, "CNC Vertrieb")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Schutz GmbH", "kuerzel": "ZZS"}).insert().name
		self.bauteil = frappe.get_doc({"doctype": "Bauteil", "kunde": self.kunde, "teilenummer": "ZZ-SCHUTZ-1", "bezeichnung": "ZZ Welle"}).insert().name

		def datei(name, inhalt, an="Bauteil", wer=None):
			return frappe.get_doc({"doctype": "File", "file_name": name, "is_private": 1, "content": inhalt, "attached_to_doctype": an, "attached_to_name": wer or self.bauteil}).insert()

		self.original = datei("zz-schutz-original.pdf", text_pdf())
		self.modell = datei("zz-schutz-modell.step", b"ISO-10303-21;\nEND-ISO-10303-21;\n")
		self.ergebnis = datei("zz-schutz-original_M01.pdf", bild_pdf())
		frappe.db.set_value("Bauteil", self.bauteil, {"zeichnung": self.original.file_url, "step_datei": self.modell.file_url})
		frappe.get_doc({
			"doctype": "Schwaerzung", "bauteil": self.bauteil, "status": "Freigegeben", "original_url": self.original.file_url,
			"original_name": self.original.file_name, "ergebnis_url": self.ergebnis.file_url,
		}).insert(ignore_permissions=True, ignore_mandatory=True)

	def tearDown(self):
		from cnc_one.tests.dateischutz import eigene_dateien_loeschen

		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def _laedt(self, user, url):
		frappe.set_user(user)
		try:
			return find_file_by_url(url) is not None
		finally:
			frappe.set_user("Administrator")

	def test_fertigung_bekommt_kein_original_aber_geschwaerzt_und_modell(self):
		self.assertFalse(self._laedt(self.fertigung, self.original.file_url))
		self.assertTrue(self._laedt(self.fertigung, self.ergebnis.file_url))
		self.assertTrue(self._laedt(self.fertigung, self.modell.file_url))

	def test_buero_bekommt_original(self):
		self.assertTrue(self._laedt(self.buero, self.original.file_url))

	def test_auch_nicht_ueber_eine_kopie_an_einem_anderen_beleg(self):
		# gleiche Adresse an einem Datensatz, den die Fertigung lesen darf: zählt trotzdem als Original
		frappe.get_doc({"doctype": "File", "file_url": self.original.file_url, "file_name": "kopie.pdf", "is_private": 1, "attached_to_doctype": "Bauteil", "attached_to_name": self.bauteil}).insert()
		self.assertFalse(self._laedt(self.fertigung, self.original.file_url))

	def test_kundenmail_und_angebot_gesperrt(self):
		ang = frappe.get_doc({"doctype": "Angebot", "kunde": self.kunde}).insert(ignore_mandatory=True).name
		anhang = frappe.get_doc({"doctype": "File", "file_name": "zz-schutz-anhang.pdf", "is_private": 1, "content": text_pdf(), "attached_to_doctype": "Angebot", "attached_to_name": ang}).insert()
		self.assertFalse(self._laedt(self.fertigung, anhang.file_url))
		self.assertTrue(self._laedt(self.buero, anhang.file_url))

	def test_zip_download_prueft_genauso(self):
		import io
		import zipfile

		frappe.set_user(self.fertigung)
		try:
			zeichnungsschutz.zip_files(frappe.as_json([self.original.name, self.ergebnis.name]))
			namen = zipfile.ZipFile(io.BytesIO(frappe.response["filecontent"])).namelist()
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(namen, [self.ergebnis.file_name])

	def test_fertigung_sieht_nur_die_geschwaerzte_adresse(self):
		frappe.set_user(self.fertigung)
		try:
			self.assertEqual(zeichnungsschutz.fuer_benutzer(self.original.file_url), self.ergebnis.file_url)
			self.assertEqual(zeichnungsschutz.fuer_benutzer(self.modell.file_url), self.modell.file_url)
			with self.assertRaises(frappe.PermissionError):
				zeichnungsschutz.nur_buero()
		finally:
			frappe.set_user("Administrator")
		frappe.set_user(self.buero)
		try:
			self.assertEqual(zeichnungsschutz.fuer_benutzer(self.original.file_url), self.original.file_url)
		finally:
			frappe.set_user("Administrator")

	def test_ohne_freigabe_bekommt_die_fertigung_gar_keine_zeichnung(self):
		frappe.db.set_value("Schwaerzung", {"original_url": self.original.file_url}, "status", "Ungeprüft")
		frappe.set_user(self.fertigung)
		try:
			self.assertEqual(zeichnungsschutz.fuer_benutzer(self.original.file_url), "")
		finally:
			frappe.set_user("Administrator")


class TestPruefberichtRecht(IntegrationTestCase):
	"""Zusatzrecht „Prüfbericht mit Original“: Fertigung nur mit Häkchen, Büro immer."""

	def setUp(self):
		frappe.set_user("Administrator")
		from cnc_one.setup import rollen

		rollen.anlegen()
		self.ohne = _benutzer("zz-pb-ohne@zz-test.invalid", "CNC Fertigung")
		self.mit = _benutzer("zz-pb-mit@zz-test.invalid", "CNC Fertigung")
		frappe.get_doc("User", self.mit).add_roles(zeichnungsschutz.PRUEFBERICHT)
		self.buero = _benutzer(BUERO, "CNC Vertrieb")
		self.bericht = frappe._dict(file_url="/private/files/zz-pruefbericht-test.pdf", attached_to_doctype="Prueflauf")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_bericht_nur_mit_recht(self):
		self.assertTrue(zeichnungsschutz.gesperrt(self.bericht, self.ohne))
		self.assertFalse(zeichnungsschutz.gesperrt(self.bericht, self.mit))
		self.assertFalse(zeichnungsschutz.gesperrt(self.bericht, self.buero))
		frappe.set_user(self.ohne)
		try:
			with self.assertRaises(frappe.PermissionError):
				zeichnungsschutz.pruefbericht_pruefen()
		finally:
			frappe.set_user("Administrator")
		frappe.set_user(self.mit)
		try:
			zeichnungsschutz.pruefbericht_pruefen()
		finally:
			frappe.set_user("Administrator")

	def test_recht_in_der_benutzerverwaltung(self):
		from cnc_one.api import benutzer

		u = benutzer.speichern({"id": self.ohne, "vorname": "ZZ", "rollen": ["CNC Fertigung"], "zusatz": ["CNC Prüfbericht", "Unbekannt"]})
		self.assertEqual(u["zusatz"], ["CNC Prüfbericht"])
		self.assertTrue(zeichnungsschutz.darf_pruefbericht(self.ohne))
		u = benutzer.speichern({"id": self.ohne, "vorname": "ZZ", "rollen": ["CNC Fertigung"], "zusatz": []})
		self.assertEqual(u["zusatz"], [])
		self.assertNotIn("CNC Prüfbericht", u["andereRollen"])
