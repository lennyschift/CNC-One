"""Mail-Fehler in Klartext: Netzwerk, DNS, Anmeldung und Port sind zu unterscheiden."""

import imaplib
import smtplib
import socket
import ssl
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.logic import mail, mailfehler

DNS = socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")


def zz_postfach(**kw):
	return SimpleNamespace(**{
		"imap_server": "imap.zz-cnc.test", "smtp_server": "smtp.zz-cnc.test", "imap_port": 0, "smtp_port": 0, "benutzer": "info@zz-cnc.test",
		"verschluesselung": "SSL/TLS", "gesendet_ordner": "Sent", "get_password": lambda *a, **k: "zz", **kw,
	})


class TestMailfehler(IntegrationTestCase):
	def text(self, e, docker=False, internet=True):
		with patch.object(mailfehler, "_docker_ohne_dns", return_value=docker), patch.object(mailfehler, "_internet_ohne_dns", return_value=internet):
			return mailfehler.erklaeren(e, "imap.zz-cnc.test", 993, "info@zz-cnc.test")

	def test_dns_ursachen_werden_unterschieden(self):
		self.assertIn("Docker wurde ohne DNS-Server gestartet", self.text(DNS, docker=True))
		self.assertIn("DNS-Server (meist der Router)", self.text(DNS))
		self.assertIn("keine Verbindung ins Internet", self.text(DNS, internet=False))
		self.assertIn("gibt es nicht", self.text(socket.gaierror(socket.EAI_NONAME, "Name or service not known")))
		self.assertIn("Temporary failure in name resolution", self.text(DNS))  # technischer Text bleibt zum Weitergeben

	def test_weitere_ursachen(self):
		self.assertIn("Firewall sperrt Port 993", self.text(TimeoutError("timed out")))
		self.assertIn("nimmt keine Verbindung an", self.text(ConnectionRefusedError(111, "Connection refused")))
		self.assertIn("Port und Verschlüsselung", self.text(ssl.SSLError(1, "WRONG_VERSION_NUMBER")))
		self.assertIn("Zertifikat", self.text(ssl.SSLCertVerificationError(1, "certificate verify failed")))
		self.assertIn("Passwort", self.text(smtplib.SMTPAuthenticationError(535, b"Authentication failed")))
		self.assertIn("getrennt", self.text(smtplib.SMTPServerDisconnected("Connection unexpectedly closed")))
		self.assertIn("5.7.1 Spam", self.text(smtplib.SMTPDataError(550, b"5.7.1 Spam")))

	def test_docker_merkmal_in_der_resolv_conf(self):
		import tempfile

		with tempfile.NamedTemporaryFile("w", suffix=".conf") as f:
			f.write("nameserver 127.0.0.11\n# NO EXTERNAL NAMESERVERS DEFINED\n")
			f.flush()
			with patch.object(mailfehler, "RESOLV", f.name):
				self.assertTrue(mailfehler._docker_ohne_dns())
		with patch.object(mailfehler, "RESOLV", "/gibt/es/nicht"):
			self.assertFalse(mailfehler._docker_ohne_dns())

	def test_abholen_und_senden_melden_klartext(self):
		with patch.object(mailfehler, "_docker_ohne_dns", return_value=True):
			with patch.object(mail.imaplib, "IMAP4_SSL", side_effect=DNS), self.assertRaisesRegex(frappe.ValidationError, "ohne DNS-Server"):
				mail.imap_verbinden(zz_postfach())
			with patch.object(mail.smtplib, "SMTP_SSL", side_effect=DNS), patch("cnc_one.logic.programm.mail_pruefen"), self.assertRaisesRegex(frappe.ValidationError, "nicht verschickt.*ohne DNS-Server"):
				mail.smtp_senden(zz_postfach(), None, ["a@zz-kunde.test"])

	def test_abbruch_waehrend_der_uebertragung_gilt_nicht_als_unverschickt(self):
		class ZZSmtp:
			def __init__(self, *a, **k):
				pass

			def login(self, *a):
				pass

			def data(self, m):
				raise TimeoutError("timed out")

			def send_message(self, msg, **k):
				self.data(b"")

			def quit(self):
				pass

		with patch.object(mail.smtplib, "SMTP_SSL", ZZSmtp), patch("cnc_one.logic.programm.mail_pruefen"), self.assertRaisesRegex(frappe.ValidationError, "unklar, ob die Mail verschickt"):
			mail.smtp_senden(zz_postfach(), None, ["a@zz-kunde.test"])

	def test_falsches_passwort_beim_abholen(self):
		class ZZImap:
			def __init__(self, *a, **k):
				pass

			def login(self, *a):
				raise imaplib.IMAP4.error(b"[AUTHENTICATIONFAILED] Invalid credentials")

		with patch.object(mail.imaplib, "IMAP4_SSL", ZZImap), self.assertRaisesRegex(frappe.ValidationError, "Passwort.*Invalid credentials"):
			mail.imap_verbinden(zz_postfach())
