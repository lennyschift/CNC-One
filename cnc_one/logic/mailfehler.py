"""Fehler beim Abholen und Verschicken von Mails in Klartext: was ist los, wo liegt es, was hilft.

Der technische Text steht am Ende in Klammern, damit man ihn weitergeben kann."""

import imaplib
import smtplib
import socket
import ssl
from contextlib import contextmanager

import frappe
from frappe import _

RESOLV = "/etc/resolv.conf"


def _docker_ohne_dns():
	"""Docker schreibt in die resolv.conf des Containers, wenn es beim Start keinen DNS-Server kannte."""
	try:
		with open(RESOLV, encoding="utf-8", errors="replace") as f:
			return "NO EXTERNAL NAMESERVERS" in f.read()
	except OSError:
		return False


def _internet_ohne_dns():
	"""Kommt der Server ohne Namensauflösung ins Internet? (nur Verbindungsaufbau, es werden keine Daten gesendet)"""
	for ip in ("1.1.1.1", "9.9.9.9"):
		try:
			socket.create_connection((ip, 443), timeout=2).close()
			return True
		except OSError:
			continue
	return False


def _ohne_tags(text):
	"""Antworten fremder Server ohne HTML; die Oberfläche zeigt reinen Text, darum keine Entities."""
	return text.replace("<", "‹").replace(">", "›")


def _antwort(e):
	"""Antwort des Mailservers aus einer imaplib- oder smtplib-Ausnahme."""
	roh = getattr(e, "smtp_error", None) or (e.args[0] if e.args else "")
	return " ".join((roh.decode(errors="replace") if isinstance(roh, bytes) else str(roh)).split())


def erklaeren(e, server, port, benutzer=""):
	"""Ausnahme → Klartext für den Benutzer."""
	ziel = f"{server}:{port}"
	if isinstance(e, socket.gaierror):
		if e.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", None)):
			text = _("Den Mailserver „{0}“ gibt es nicht. Bitte den Servernamen in den Mail-Einstellungen prüfen (Tippfehler?).").format(server)
		elif _docker_ohne_dns():
			text = _("Problem auf dem CNC-One-Server, nicht am Postfach: Docker wurde ohne DNS-Server gestartet, meist nach einem Neustart des Servers. Abhilfe: die CNC-One-Container neu starten.")
		elif _internet_ohne_dns():
			text = _("Problem im Netzwerk, nicht am Postfach: Der CNC-One-Server ist im Internet, aber der DNS-Server (meist der Router) beantwortet keine Anfragen. Der Name „{0}“ lässt sich deshalb nicht auflösen.").format(server)
		else:
			text = _("Problem im Netzwerk, nicht am Postfach: Der CNC-One-Server hat keine Verbindung ins Internet. Bitte Router, Firewall und Netzwerk des Servers prüfen.")
	elif isinstance(e, ssl.SSLCertVerificationError):
		text = _("Das Zertifikat von {0} ist nicht gültig. Bitte Servernamen in den Mail-Einstellungen und die Uhrzeit des Servers prüfen.").format(ziel)
	elif isinstance(e, ssl.SSLError):
		text = _("Die verschlüsselte Verbindung zu {0} klappt nicht. Meist passen Port und Verschlüsselung in den Mail-Einstellungen nicht zusammen.").format(ziel)
	elif isinstance(e, smtplib.SMTPAuthenticationError):
		text = _("Der Mailserver {0} lehnt die Anmeldung von {1} ab. Bitte Benutzer und Passwort in den Mail-Einstellungen prüfen.").format(server, benutzer)
	elif isinstance(e, smtplib.SMTPRecipientsRefused):
		text = _("Der Mailserver nimmt keinen der Empfänger an: {0}").format(", ".join(e.recipients))
	elif isinstance(e, smtplib.SMTPSenderRefused):
		text = _("Der Mailserver erlaubt den Absender {0} nicht.").format(e.sender)
	elif isinstance(e, TimeoutError):
		text = _("Der Mailserver {0} antwortet nicht. Entweder ist er gestört, oder eine Firewall sperrt Port {1}.").format(ziel, port)
	elif isinstance(e, ConnectionRefusedError):
		text = _("{0} nimmt keine Verbindung an. Bitte den Port in den Mail-Einstellungen prüfen.").format(ziel)
	elif isinstance(e, smtplib.SMTPResponseException):
		text = _("Der Mailserver {0} hat die Mail abgelehnt: {1}").format(server, _antwort(e)[:200])
	elif isinstance(e, smtplib.SMTPServerDisconnected | imaplib.IMAP4.abort | ConnectionError):
		text = _("Der Mailserver {0} hat die Verbindung getrennt. Bitte später noch einmal versuchen.").format(ziel)
	elif isinstance(e, OSError):
		text = _("Der CNC-One-Server erreicht {0} nicht. Bitte Netzwerk und Internet des Servers prüfen.").format(ziel)
	else:
		text = _("Der Mailserver {0} meldet einen Fehler.").format(server)
	technisch = f"{type(e).__name__}: {str(e) or _antwort(e)}"[:180]
	return f"{text} ({_('Technisch')}: {technisch})"


@contextmanager
def klartext(server, port, benutzer="", davor=None):
	"""Fehler im Block als verständliche Meldung weitergeben. `davor`: Funktion für den Satz am Anfang (z. B. dass nichts verschickt ist)."""
	try:
		yield
	except (OSError, smtplib.SMTPException, imaplib.IMAP4.error) as e:
		frappe.throw(" ".join(x for x in (davor() if davor else "", _ohne_tags(erklaeren(e, server, port, benutzer))) if x), title=_("Mail"))


@contextmanager
def anmeldung(server, benutzer):
	"""IMAP-Anmeldung: imaplib kennt keine eigene Ausnahme für ein falsches Passwort."""
	try:
		yield
	except imaplib.IMAP4.abort:
		raise
	except imaplib.IMAP4.error as e:
		text = _("Der Mailserver {0} lehnt die Anmeldung von {1} ab. Bitte Benutzer und Passwort in den Mail-Einstellungen prüfen.").format(server, benutzer)
		frappe.throw(_ohne_tags(f"{text} ({_('Technisch')}: {_antwort(e)[:180]})"), title=_("Mail"))
