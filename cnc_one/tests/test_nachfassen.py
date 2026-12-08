"""Angebot nachfassen: Mail als Antwort auf unsere Angebotsmail, Vermerk am Angebot, Klingel nach der Frist."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime, nowdate

from cnc_one.api import angebot as angebot_api
from cnc_one.api import mail as mail_api
from cnc_one.api import meldungen
from cnc_one.logic import mail
from cnc_one.tests import test_mail as tm
from cnc_one.tests.test_mail import FakeSmtp


class TestNachfassen(IntegrationTestCase):
	setUp = tm.TestAngebotPerMail.setUp
	tearDown = tm.TestAngebotPerMail.tearDown
	angebot_aus_mail = tm.TestAngebotPerMail.angebot_aus_mail

	def gesendet(self, a=None):
		a = a or self.angebot_aus_mail()[1]
		v = mail_api.antwort_vorschlag(a["id"])
		with patch.object(mail.smtplib, "SMTP_SSL", FakeSmtp), patch.object(mail, "gesendet_ablegen", return_value=""):
			r = mail_api.angebot_senden(a["id"], v["an"], v["cc"], v["betreff"], v["text"])
		return r, FakeSmtp.gesendet[-1]["msg"]

	def nachfassen(self, id, pdf=0):
		v = mail_api.nachfassen_vorschlag(id)
		with patch.object(mail.smtplib, "SMTP_SSL", FakeSmtp), patch.object(mail, "gesendet_ablegen", return_value=""):
			r = mail_api.nachfassen_senden(id, v["an"], v["cc"], v["betreff"], v["text"], pdf=pdf)
		return v, r, FakeSmtp.gesendet[-1]["msg"]

	def test_nachfassen_im_selben_verlauf(self):
		r, erste = self.gesendet()
		id = r["angebot"]["id"]
		v, r2, msg = self.nachfassen(id)
		self.assertEqual((v["an"], v["cc"], v["betreff"], v["anzahl"]), ("einkauf@zz-kunde.de", "erika@zz-kunde.de", "AW: Anfrage Nr. 77: Flansch", 0))
		self.assertTrue(v["text"].startswith("Sehr geehrter Herr Einkauf,\n\nam "))
		self.assertIn(f"unser Angebot {id} zu Ihrer Anfrage 77 geschickt", v["text"])
		self.assertEqual(v["bezug"]["betreff"], "AW: Anfrage Nr. 77: Flansch")
		# Antwort auf unsere Angebotsmail, ohne Anhang
		self.assertEqual(msg["In-Reply-To"], erste["Message-ID"])
		self.assertEqual(msg["References"], f"<zz-a1@zz-kunde.de> {erste['Message-ID']}")
		self.assertEqual(list(msg.iter_attachments()), [])
		self.assertEqual((r2["angebot"]["nachfassAnzahl"], bool(r2["angebot"]["nachgefasst"]), r2["angebot"]["status"]), (1, True, "Gesendet"))
		m = frappe.get_doc("Mail Anfrage", r["mailAnfrage"])
		self.assertEqual((m.nachrichten[-1].richtung, m.nachrichten[-1].message_id, m.nachrichten[-1].in_reply_to), ("Ausgang", msg["Message-ID"], erste["Message-ID"]))
		self.assertEqual(frappe.db.count("Mail Versand", {"bezug_doctype": "Angebot", "bezug_name": id}), 2)
		# zweites Nachfassen antwortet auf das erste, diesmal mit PDF
		_v, r3, msg3 = self.nachfassen(id, pdf=1)
		self.assertEqual(msg3["In-Reply-To"], msg["Message-ID"])
		self.assertTrue(msg3["References"].endswith(f"{erste['Message-ID']} {msg['Message-ID']}"))
		self.assertEqual([x.get_filename() for x in msg3.iter_attachments()], [f"Angebot {id}.pdf"])
		self.assertEqual(r3["angebot"]["nachfassAnzahl"], 2)

	def test_nur_gesendete_angebote_ohne_auftrag(self):
		_d, a = self.angebot_aus_mail()
		with self.assertRaises(frappe.ValidationError):
			mail_api.nachfassen_vorschlag(a["id"])  # Entwurf
		r, _msg = self.gesendet(a)
		frappe.db.set_value("Angebot", r["angebot"]["id"], "status", "Abgelehnt")
		with self.assertRaises(frappe.ValidationError):
			mail_api.nachfassen_vorschlag(r["angebot"]["id"])

	def test_klingel_und_faellig_nach_der_frist(self):
		r, _msg = self.gesendet()
		id = r["angebot"]["id"]
		heute = frappe.utils.getdate(nowdate())
		keys = lambda: [m["key"] for m in meldungen._nachfassen(heute) if m["key"].startswith(f"nachfassen:{id}:")]
		self.assertEqual(keys(), [])  # gerade erst gesendet
		self.assertFalse(angebot_api.angebot_ui(frappe.get_doc("Angebot", id))["nachfassFaellig"])
		frappe.db.set_value("Angebot", id, "versandt_am", add_days(now_datetime(), -20))
		self.assertEqual(keys(), [f"nachfassen:{id}:0"])
		self.assertTrue(angebot_api.angebot_ui(frappe.get_doc("Angebot", id))["nachfassFaellig"])
		m = next(x for x in meldungen._nachfassen(heute) if x["key"] == f"nachfassen:{id}:0")
		self.assertEqual(m["link"], f"/angebote/{id}?nachfassen=1")
		# längere Frist eingestellt: noch nicht fällig
		frappe.db.set_single_value("Mail Einstellungen", "nachfass_tage", 30)
		self.assertEqual(keys(), [])
		frappe.db.set_single_value("Mail Einstellungen", "nachfass_tage", 14)
		# nachgefasst: erst nach der Frist wieder, mit neuem Schlüssel
		self.nachfassen(id)
		self.assertEqual(keys(), [])
		frappe.db.set_value("Angebot", id, "nachgefasst_am", add_days(now_datetime(), -15))
		self.assertEqual(keys(), [f"nachfassen:{id}:1"])
