"""Versandprotokoll: Antwort des Servers, abgelehnte Empfänger, Kopie in „Gesendet“, Rückläufer (Unzustellbar)."""

from email.message import EmailMessage
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import versand as versand_api
from cnc_one.logic import mail, versand


class ZZSmtp:
	"""SMTP-Server im Speicher wie smtplib: send_message ruft data() und liefert die abgelehnten Empfänger."""

	ablehnen = {}

	def __init__(self, server, port, **kw):
		pass

	def login(self, benutzer, passwort):
		pass

	def data(self, m):
		return 250, b"2.0.0 Ok: queued as ZZ4711"

	def send_message(self, msg, from_addr=None, to_addrs=None):
		self.data(msg.as_bytes())
		return dict(ZZSmtp.ablehnen)

	def quit(self):
		pass


def zz_msg(mid="<zz-v1@zz-cnc.de>", betreff="ZZ Angebot 1"):
	msg = EmailMessage()
	msg["From"] = "info@zz-cnc.de"
	msg["To"] = "einkauf@zz-kunde.de"
	msg["Subject"] = betreff
	msg["Message-ID"] = mid
	msg.set_content("Hallo")
	return msg


def dsn(mid, adresse="einkauf@zz-kunde.de", aktion="failed", grund="smtp; 550 5.1.1 User unknown", eigene="<zz-dsn1@mx.zz-kunde.de>"):
	return (
		"From: Mail Delivery System <MAILER-DAEMON@mx.zz-cnc.de>\r\n"
		"To: info@zz-cnc.de\r\n"
		"Subject: Undelivered Mail Returned to Sender\r\n"
		f"Message-ID: {eigene}\r\n"
		"Date: Tue, 08 Dec 2026 10:00:00 +0100\r\n"
		"MIME-Version: 1.0\r\n"
		'Content-Type: multipart/report; report-type=delivery-status; boundary="ZZB"\r\n'
		"\r\n"
		"--ZZB\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nYour message could not be delivered.\r\n\r\n"
		"--ZZB\r\nContent-Type: message/delivery-status\r\n\r\n"
		"Reporting-MTA: dns; mx.zz-cnc.de\r\n\r\n"
		f"Final-Recipient: rfc822; {adresse}\r\nAction: {aktion}\r\nStatus: 5.1.1\r\nDiagnostic-Code: {grund}\r\n\r\n"
		"--ZZB\r\nContent-Type: text/rfc822-headers\r\n\r\n"
		f"From: info@zz-cnc.de\r\nTo: {adresse}\r\nSubject: ZZ Angebot 1\r\nMessage-ID: {mid}\r\n\r\n"
		"--ZZB--\r\n"
	).encode()


class TestVersand(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		s = frappe.get_single("Mail Einstellungen")
		s.update({"benutzer": "info@zz-cnc.de", "smtp_server": "smtp.zz.invalid", "smtp_port": 465, "verschluesselung": "SSL/TLS", "gesendet_ordner": "Gesendete Objekte"})
		s.passwort = "zz-geheim"
		s.save()
		self.s = s
		ZZSmtp.ablehnen = {}

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def senden(self, msg, empfaenger=("einkauf@zz-kunde.de",), bezug=("Angebot", "ZZ-AN-1"), kopie=""):
		with patch.object(mail.smtplib, "SMTP_SSL", ZZSmtp), patch.object(mail, "_kopie_ablegen", return_value=(self.s.gesendet_ordner, kopie)):
			mail.smtp_senden(self.s, msg, list(empfaenger), bezug)
			return mail.gesendet_ablegen(self.s, msg)

	def eintrag(self, mid):
		return frappe.get_doc(versand.DOCTYPE, {"message_id": mid})

	def test_protokoll_mit_antwort_des_servers_und_kopie(self):
		hinweis = self.senden(zz_msg())
		v = self.eintrag("<zz-v1@zz-cnc.de>")
		self.assertEqual(hinweis, "")
		self.assertEqual((v.status, v.server_antwort, v.kopie_ok, v.kopie_ordner), ("Angenommen", "250 2.0.0 Ok: queued as ZZ4711", 1, "Gesendete Objekte"))
		self.assertEqual((v.bezug_doctype, v.bezug_name, v.empfaenger, v.betreff), ("Angebot", "ZZ-AN-1", "einkauf@zz-kunde.de", "ZZ Angebot 1"))
		u = versand.ui(v)
		self.assertEqual(u["bezugLink"], "/angebote/ZZ-AN-1")

	def test_abgelehnte_empfaenger_und_fehlende_kopie(self):
		ZZSmtp.ablehnen = {"falsch@zz-kunde.de": (550, b"5.1.1 Recipient address rejected")}
		hinweis = self.senden(zz_msg("<zz-v2@zz-cnc.de>"), ("einkauf@zz-kunde.de", "falsch@zz-kunde.de"), kopie="Die Kopie liegt nicht im Ordner „Sent“: NO")
		v = self.eintrag("<zz-v2@zz-cnc.de>")
		self.assertEqual((v.status, v.kopie_ok), ("Teilweise abgelehnt", 0))
		self.assertIn("falsch@zz-kunde.de (550 5.1.1 Recipient address rejected)", hinweis)
		self.assertIn("Die Kopie liegt nicht", hinweis)
		self.assertIn("Teilweise abgelehnt", [x["status"] for x in versand_api.liste(status="probleme")["zeilen"]])

	def test_ruecklaeufer_mit_zustellbericht(self):
		self.senden(zz_msg("<zz-v3@zz-cnc.de>"))
		self.assertTrue(versand.rueckmeldung(dsn("<zz-v3@zz-cnc.de>")))
		v = self.eintrag("<zz-v3@zz-cnc.de>")
		self.assertEqual((v.status, v.rueckmeldung_id, v.rueckmeldung_betreff), ("Nicht zugestellt", "<zz-dsn1@mx.zz-kunde.de>", "Undelivered Mail Returned to Sender"))
		r = versand.ui(v)["rueckmeldung"]
		self.assertEqual((r[0]["adresse"], r[0]["aktion"], r[0]["grund"]), ("einkauf@zz-kunde.de", "failed", "smtp; 550 5.1.1 User unknown"))

	def test_ruecklaeufer_ohne_zustellbericht(self):
		self.senden(zz_msg("<zz-v4@zz-cnc.de>"))
		roh = (
			"From: MAILER-DAEMON@mx.zz-cnc.de\r\nTo: info@zz-cnc.de\r\nSubject: Mail delivery failed\r\nMessage-ID: <zz-dsn2@mx>\r\n"
			"Content-Type: text/plain; charset=utf-8\r\n\r\n"
			"This message was created automatically.\r\n  einkauf@zz-kunde.de\r\n    mailbox is full\r\n\r\n"
			"------ This is a copy of the message, including all the headers. ------\r\nMessage-ID: <zz-v4@zz-cnc.de>\r\nSubject: ZZ Angebot 1\r\n"
		).encode()
		self.assertTrue(versand.rueckmeldung(roh))
		v = self.eintrag("<zz-v4@zz-cnc.de>")
		self.assertEqual(v.status, "Nicht zugestellt")
		self.assertEqual([x["adresse"] for x in versand.ui(v)["rueckmeldung"]], ["einkauf@zz-kunde.de"])

	def test_verzoegert_und_dann_nicht_zugestellt(self):
		self.senden(zz_msg("<zz-v5@zz-cnc.de>"))
		versand.rueckmeldung(dsn("<zz-v5@zz-cnc.de>", aktion="delayed", grund="smtp; 451 try again later", eigene="<zz-d1@mx>"))
		self.assertEqual(self.eintrag("<zz-v5@zz-cnc.de>").status, "Verzögert")
		versand.rueckmeldung(dsn("<zz-v5@zz-cnc.de>", eigene="<zz-d2@mx>"))
		self.assertEqual(self.eintrag("<zz-v5@zz-cnc.de>").status, "Nicht zugestellt")
		versand.rueckmeldung(dsn("<zz-v5@zz-cnc.de>", aktion="delayed", eigene="<zz-d3@mx>"))
		self.assertEqual(self.eintrag("<zz-v5@zz-cnc.de>").status, "Nicht zugestellt")

	def test_normale_mail_ist_kein_ruecklaeufer(self):
		roh = b"From: Kunde <einkauf@zz-kunde.de>\r\nSubject: Re: Unzustellbar? Anfrage\r\nMessage-ID: <zz-n1@zz-kunde.de>\r\nIn-Reply-To: <zz-v1@zz-cnc.de>\r\n\r\nHallo"
		self.assertFalse(versand.rueckmeldung(roh))

	def test_fremder_ruecklaeufer_wird_nicht_als_anfrage_angelegt(self):
		self.assertTrue(versand.rueckmeldung(dsn("<zz-fremd@woanders.de>", eigene="<zz-d4@mx>")))
		self.assertFalse(frappe.db.exists(versand.DOCTYPE, {"rueckmeldung_id": "<zz-d4@mx>"}))

	def test_meldung_in_der_klingel(self):
		from cnc_one.api import meldungen

		self.senden(zz_msg("<zz-v6@zz-cnc.de>"), bezug=("Rechnung", "ZZ-RE-1"))
		versand.rueckmeldung(dsn("<zz-v6@zz-cnc.de>", eigene="<zz-d5@mx>"))
		name = frappe.db.get_value(versand.DOCTYPE, {"message_id": "<zz-v6@zz-cnc.de>"}, "name")
		m = next(x for x in meldungen.berechnen({"aus": [], "erinnerungen": [], "erledigt": {}, "spaeter": {}}) if x["key"] == f"versand:{name}")
		self.assertEqual((m["titel"], m["link"], m["stufe"]), ("Mail nicht zugestellt: einkauf@zz-kunde.de", "/rechnungen/ZZ-RE-1", "wichtig"))

	def test_verlauf_zeigt_den_status(self):
		self.senden(zz_msg("<zz-v7@zz-cnc.de>"))
		self.assertEqual(versand.zu_ids(["<zz-v7@zz-cnc.de>", ""])["<zz-v7@zz-cnc.de>"]["status"], "Angenommen")
