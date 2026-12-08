import base64
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import mail as mail_api
from cnc_one.logic import mail
from cnc_one.tests.test_mail import dateien_vorher, eigene_dateien_loeschen, zz_html_mail


class TestFreieAntwort(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Antwortkunde", "kontakte": [{"anrede": "Herr", "nachname": "Mustermann", "email": "einkauf@zz-kunde.de"}]}).insert()

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def test_rueckfrage_im_verlauf_mit_anhang(self):
		d = mail.verarbeiten(zz_html_mail("<zz-frei-1@zz-kunde.de>"))
		v = mail_api.antwort_frei_vorschlag(d.name)
		self.assertEqual(v["an"], "einkauf@zz-kunde.de")
		self.assertTrue(v["betreff"].startswith("AW: "))
		self.assertTrue(v["zitat"])
		w = mail_api.antwort_frei_vorschlag(d.name, weiterleiten=1)
		self.assertEqual(w["an"], "")
		self.assertTrue(w["betreff"].startswith("WG: "))

		gesendet = {}
		with patch.object(mail, "smtp_senden", side_effect=lambda s, msg, empf, bezug=None: gesendet.update(msg=msg, empf=empf)), patch.object(mail, "gesendet_ablegen", return_value=""):
			r = mail_api.antwort_frei_senden(
				d.name, "einkauf@zz-kunde.de", "", v["betreff"], "Guten Tag,\n\nwelches Material?\n\nGruß",
				anhaenge=[{"name": "../zz-skizze.txt", "inhalt": base64.b64encode(b"zz skizze").decode()}],
			)
		msg = gesendet["msg"]
		self.assertEqual(msg["In-Reply-To"], "<zz-frei-1@zz-kunde.de>")
		self.assertEqual([p.get_filename() for p in msg.iter_attachments()], ["zz-skizze.txt"])
		self.assertIn("welches Material?", msg.get_body(("plain",)).get_content())
		self.assertIn("> ", msg.get_body(("plain",)).get_content())  # Zitat darunter
		letzte = r["anfrage"]["nachrichten"][-1]
		self.assertEqual(letzte["richtung"], "Ausgang")
		self.assertEqual([a["name"] for a in letzte["anhaenge"]], ["zz-skizze.txt"])
		self.assertEqual(frappe.db.get_value("Mail Anfrage", d.name, "status"), "In Bearbeitung")

		with self.assertRaises(frappe.ValidationError):
			mail_api.antwort_frei_senden(d.name, "einkauf@zz-kunde.de", "", "AW", "   ")
		with self.assertRaises(frappe.ValidationError):
			mail_api.antwort_frei_senden(d.name, "einkauf@zz-kunde.de", "", "AW", "x", nachricht="gibt-es-nicht")
