import re
from email.message import EmailMessage
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen
from cnc_one.api import mail as mail_api
from cnc_one.logic import mail
from cnc_one.tests.test_dateien import leeres_pdf


def zz_mail(betreff="Anfrage ZZ Flansch", von="Max Mustermann <einkauf@zz-kunde.de>", mid="<zz-1@zz-kunde.de>", antwort_auf="", text="Bitte um Angebot für 10 Stück.", anhaenge=(), html=False, signatur=False):
	m = EmailMessage()
	m["Subject"] = betreff
	m["From"] = von
	m["To"] = "info@zz-cnc.de"
	m["Cc"] = "Erika Muster <erika@zz-kunde.de>"
	m["Date"] = "Sun, 01 Nov 2026 09:30:00 +0000"
	m["Message-ID"] = mid
	if antwort_auf:
		m["In-Reply-To"] = antwort_auf
		m["References"] = antwort_auf
	if html:
		m.set_content("<p>Hallo,</p><p><b>" + text + "</b></p>", subtype="html")
	else:
		m.set_content(text)
	for name, inhalt in anhaenge:
		haupt, unter = ("application", "pdf") if name.endswith(".pdf") else ("application", "octet-stream")
		m.add_attachment(inhalt, maintype=haupt, subtype=unter, filename=name)
	if signatur:
		m.add_attachment(b"\x89PNG\r\n\x1a\n zz-logo", maintype="image", subtype="png", filename="logo.png", disposition="inline", cid="<logo@zz>")
	return m.as_bytes()


class FakeImap:
	"""Postfach im Speicher: SEARCH nach Betreff, FETCH von Kopfzeilen oder ganzer Mail. Merkt sich, was geladen wurde."""

	def __init__(self, mails):
		self.mails = dict(enumerate(mails, start=1))
		self.geladen = []
		self.literal = None
		self.nur_lesen = None

	def select(self, ordner, readonly=False):
		self.nur_lesen = readonly
		return "OK", [str(len(self.mails)).encode()]

	def uid(self, befehl, *args):
		if befehl == "SEARCH":
			wort = (self.literal.decode() if self.literal else args[-1].strip('"')).lower()
			self.literal = None
			treffer = [str(u).encode() for u, roh in self.mails.items() if wort in re.search(rb"^Subject: (.*)$", roh, re.M).group(1).decode().lower()]
			return "OK", [b" ".join(treffer)]
		uids = [int(u) for u in args[0].split(",")]
		if "HEADER.FIELDS" in args[1]:
			return "OK", [(f"1 (UID {u} BODY[HEADER.FIELDS (MESSAGE-ID FROM)] {{0}}".encode(), self.mails[u].split(b"\n\n")[0]) for u in uids]
		self.geladen += uids
		return "OK", [(f"{uids[0]} (UID {uids[0]} BODY[] {{0}}".encode(), self.mails[uids[0]]), b")"]

	def logout(self):
		pass


class TestMailAnfragen(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Mailkunde", "kontakte": [{"nachname": "Einkauf", "email": "Einkauf@zz-kunde.de"}]}).insert().name
		s = frappe.get_single("Mail Einstellungen")
		s.update({"benutzer": "info@zz-cnc.de", "imap_server": "zz.invalid", "stichwoerter": "Anfrage\nRFQ", "abholen_ab": None, "aktiv": 0})
		s.passwort = "zz-geheim"
		s.save()

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def test_mail_wird_anfrage_mit_text_anhaengen_und_kunde(self):
		d = mail.verarbeiten(zz_mail(anhaenge=[("zz-flansch.pdf", leeres_pdf("zz-flansch")), ("zz-flansch.step", b"ISO-10303-21; zz")], signatur=True))
		ui = mail_api.anfrage_ui(frappe.get_doc("Mail Anfrage", d.name))
		self.assertEqual((ui["status"], ui["betreff"], ui["vonEmail"], ui["vonName"], ui["kundeId"]), ("Neu", "Anfrage ZZ Flansch", "einkauf@zz-kunde.de", "Max Mustermann", self.kunde))
		n = ui["nachrichten"][0]
		self.assertEqual(n["text"], "Bitte um Angebot für 10 Stück.")
		self.assertEqual(n["cc"], "Erika Muster <erika@zz-kunde.de>")
		self.assertEqual([(a["name"], a["art"]) for a in n["anhaenge"]], [("zz-flansch.pdf", "Zeichnung"), ("zz-flansch.step", "STEP")])  # Signaturbild fehlt
		self.assertEqual(ui["datum"], "2026-11-01T10:30:00")  # in Ortszeit
		self.assertEqual(ui["kontaktVorschlag"], {"anrede": "", "vorname": "Max", "nachname": "Mustermann"})
		self.assertIsNone(mail.verarbeiten(zz_mail()))  # schon da

	def test_langer_betreff_wird_uebernommen(self):
		lang = "Anfrage " + "Distanzbuchse Stabilisator SN 9F0.407.749 " * 8
		d = mail.verarbeiten(zz_mail(betreff=lang, von=("Z" * 300) + " <einkauf@zz-kunde.de>"))
		doc = frappe.get_doc("Mail Anfrage", d.name)
		self.assertEqual(doc.betreff, lang.strip())
		self.assertEqual(doc.nachrichten[0].betreff, lang.strip())

	def test_fehlerhafte_mail_haelt_den_abruf_nicht_auf(self):
		imap = FakeImap([zz_mail(betreff="Anfrage ZZ kaputt", mid="<zz-k@zz-kunde.de>"), zz_mail(betreff="Anfrage ZZ gut", mid="<zz-g@zz-kunde.de>")])
		echt = mail.verarbeiten

		def verarbeiten(roh, *a, **k):
			if b"kaputt" in roh:
				raise frappe.ValidationError("zz kaputt")
			return echt(roh, *a, **k)

		with patch.object(mail, "imap_verbinden", return_value=imap), patch.object(mail, "verarbeiten", verarbeiten), \
				patch.object(frappe.db, "commit"), patch.object(frappe.db, "rollback"), patch.object(frappe, "log_error"):
			self.assertEqual(mail.abholen(), 1)
		self.assertTrue(frappe.db.exists("Mail Anfrage", {"betreff": "Anfrage ZZ gut"}))
		self.assertIn("Anfrage ZZ kaputt", frappe.db.get_single_value("Mail Einstellungen", "letzter_fehler"))

	def test_antwort_im_verlauf_kommt_zur_anfrage(self):
		d = mail.verarbeiten(zz_mail())
		self.assertIsNotNone(mail.verarbeiten(zz_mail(betreff="AW: Anfrage ZZ Flansch", mid="<zz-2@zz-kunde.de>", antwort_auf="<zz-1@zz-kunde.de>", text="Noch eine Zeichnung.")))
		doc = frappe.get_doc("Mail Anfrage", d.name)
		self.assertEqual(([n.message_id for n in doc.nachrichten], doc.neue_antwort), (["<zz-1@zz-kunde.de>", "<zz-2@zz-kunde.de>"], 1))
		self.assertEqual(frappe.db.count("Mail Anfrage", {"von_email": "einkauf@zz-kunde.de"}), 1)
		self.assertEqual(mail_api.anzahl(), frappe.db.count("Mail Anfrage", {"status": "Neu"}))
		self.assertFalse(mail_api.gelesen(d.name)["neueAntwort"])

	def test_html_mail_und_unbekannter_absender_mit_domainvorschlag(self):
		d = mail.verarbeiten(zz_mail(von="Mustermann, Petra <petra@zz-kunde.de>", mid="<zz-3@zz>", html=True))
		ui = mail_api.anfrage_ui(d)
		self.assertEqual((ui["kundeId"], ui["kundeVorschlag"]["id"]), ("", self.kunde))
		self.assertIn("Bitte um Angebot", ui["nachrichten"][0]["text"])
		self.assertNotIn("<p>", ui["nachrichten"][0]["text"])
		self.assertEqual(ui["kontaktVorschlag"], {"anrede": "", "vorname": "Petra", "nachname": "Mustermann"})
		frei = mail.verarbeiten(zz_mail(von="jemand@gmail.com", mid="<zz-4@zz>"))
		self.assertIsNone(mail_api.anfrage_ui(frei)["kundeVorschlag"])

	def test_kunde_zuordnen_legt_kontakt_an_oder_neuen_kunden(self):
		d = mail.verarbeiten(zz_mail(von="Petra Neu <petra@zz-kunde.de>", mid="<zz-5@zz>"))
		ui = mail_api.kunde_zuordnen(d.name, kunde=self.kunde, kontakt={"anrede": "Frau", "vorname": "Petra", "nachname": "Neu"})
		self.assertEqual((ui["kundeId"], ui["kundeName"], ui["kundeVorschlag"]), (self.kunde, "ZZ Mailkunde", None))
		k = frappe.get_doc("Kunde", self.kunde)
		self.assertEqual([(x.anrede, x.vorname, x.nachname, x.email) for x in k.kontakte][-1], ("Frau", "Petra", "Neu", "petra@zz-kunde.de"))
		mail_api.kunde_zuordnen(d.name, kunde=self.kunde)  # Kontakt gibt es schon
		self.assertEqual(len(frappe.get_doc("Kunde", self.kunde).kontakte), 2)
		e = mail.verarbeiten(zz_mail(von="info@zz-neu.de", mid="<zz-6@zz>"))
		ui = mail_api.kunde_zuordnen(e.name, neuer_kunde="ZZ Neukunde GmbH", kontakt={"nachname": "Info"})
		self.assertEqual(frappe.db.get_value("Kunde", ui["kundeId"], "kundenname"), "ZZ Neukunde GmbH")
		with self.assertRaises(frappe.ValidationError):
			mail_api.kunde_zuordnen(e.name)

	def test_keine_anfrage_loescht_inhalt_und_wird_nicht_wieder_geholt(self):
		d = mail.verarbeiten(zz_mail(mid="<zz-7@zz>", anhaenge=[("zz-x.pdf", leeres_pdf("zz-x"))]))
		mail_api.keine_anfrage(d.name)
		doc = frappe.get_doc("Mail Anfrage", d.name)
		self.assertEqual((doc.status, doc.nachrichten[0].text, doc.nachrichten[0].message_id), ("Keine Anfrage", "", "<zz-7@zz>"))
		self.assertFalse(frappe.db.exists("File", {"attached_to_name": d.name}))
		self.assertNotIn(d.name, [x["id"] for x in mail_api.liste()])
		# Antwort im verworfenen Verlauf: nur gemerkt, keine neue Anfrage
		self.assertIsNone(mail.verarbeiten(zz_mail(betreff="AW: Anfrage", mid="<zz-8@zz>", antwort_auf="<zz-7@zz>")))

	def test_abholen_laedt_nur_mails_mit_stichwort_und_aendert_nichts_im_postfach(self):
		postfach = FakeImap([
			zz_mail(betreff="Rechnung 4711", mid="<zz-r@zz>"),
			zz_mail(betreff="Preisanfrage Welle", mid="<zz-a@zz>"),
			zz_mail(betreff="RFQ shaft", mid="<zz-b@zz>"),
			zz_mail(betreff="Anfrage von uns selbst", von="info@zz-cnc.de", mid="<zz-c@zz>"),
		])
		# abholen() schreibt jede Mail einzeln fest; im Test bleibt alles in der Transaktion (Rollback)
		with patch.object(mail, "imap_verbinden", return_value=postfach), patch.object(frappe.db, "commit"):
			self.assertEqual(mail.abholen(), 2)
			self.assertEqual(mail.abholen(), 0)  # schon da: nichts mehr geladen
		self.assertEqual(postfach.geladen, [2, 3])
		self.assertTrue(postfach.nur_lesen)
		self.assertFalse(frappe.db.exists("Mail Nachricht", {"message_id": "<zz-r@zz>"}))
		self.assertTrue(frappe.get_single("Mail Einstellungen").letzter_abruf)

	def test_gesperrte_absender_werden_nie_geholt(self):
		gesperrt = {"noreply@mail.kleinanzeigen.de", "spam.example"}
		self.assertTrue(mail.absender_gesperrt("NoReply@mail.kleinanzeigen.de", gesperrt))
		self.assertTrue(mail.absender_gesperrt("x@news.spam.example", gesperrt))  # Unterdomain
		self.assertFalse(mail.absender_gesperrt("info@mail.kleinanzeigen.de", gesperrt))
		self.assertFalse(mail.absender_gesperrt("a@nospam.example", gesperrt))
		frappe.db.set_single_value("Mail Einstellungen", "ignorierte_absender", "spam.example")
		postfach = FakeImap([
			zz_mail(betreff="Re: Nutzer-Anfrage zu deiner Anzeige", von="Kleinanzeigen <noreply@mail.kleinanzeigen.de>", mid="<zz-k@zz>"),
			zz_mail(betreff="Anfrage Welle", mid="<zz-w@zz>"),
		])
		with patch.object(mail, "imap_verbinden", return_value=postfach), patch.object(frappe.db, "commit"):
			self.assertEqual(mail.abholen(), 2)
		# „Entfernen und Absender sperren“: die Adresse kommt dazu, danach wird ihre nächste Mail nicht mehr geholt
		k = frappe.db.get_value("Mail Nachricht", {"message_id": "<zz-k@zz>"}, "parent")
		mail_api.keine_anfrage(k, sperren=1)
		self.assertEqual(frappe.get_single("Mail Einstellungen").ignorierte_absender, "spam.example\nnoreply@mail.kleinanzeigen.de")
		mail_api.keine_anfrage(frappe.db.get_value("Mail Nachricht", {"message_id": "<zz-w@zz>"}, "parent"))
		postfach = FakeImap([zz_mail(betreff="Re: Nutzer-Anfrage", von="noreply@mail.kleinanzeigen.de", mid="<zz-k2@zz>")])
		with patch.object(mail, "imap_verbinden", return_value=postfach), patch.object(frappe.db, "commit"):
			self.assertEqual(mail.abholen(), 0)
		self.assertEqual(postfach.geladen, [])

	def test_abholen_ab_als_datum_oder_text(self):
		from datetime import date

		self.assertEqual(mail._imap_datum("2026-11-01"), "01-Nov-2026")  # so kommt es aus den gespeicherten Einstellungen
		self.assertEqual(mail._imap_datum(date(2026, 3, 9)), "09-Mar-2026")
		m = FakeImap([zz_mail()])
		befehle = []
		original = m.uid
		m.uid = lambda *a: (befehle.append(a), original(*a))[1]
		frappe.db.set_single_value("Mail Einstellungen", "abholen_ab", "2026-10-15")
		self.assertEqual(mail.suchen(m, ["Anfrage"], mail.einstellungen().abholen_ab), [1])
		self.assertEqual(befehle[0][1:3], ("SINCE", "15-Oct-2026"))

	def test_einstellungen_ohne_passwort_zurueck_und_ordnername(self):
		ui = mail_api.einstellungen_speichern({"stichwoerter": " Anfrage \n\n RFQ ", "imapPort": "993", "aktiv": True})
		self.assertEqual((ui["stichwoerter"], ui["imapPort"], ui["aktiv"], ui["passwortGesetzt"]), ("Anfrage\nRFQ", 993, True, True))
		self.assertNotIn("passwort", ui)
		# ohne Stichwort geht es nur, wenn Mails bekannter Absender geholt werden
		with self.assertRaises(frappe.ValidationError):
			mail_api.einstellungen_speichern({"stichwoerter": "  ", "bekannteAbsender": False})
		self.assertFalse(mail_api.einstellungen_speichern({"stichwoerter": "  ", "bekannteAbsender": True})["stichwoerter"])
		self.assertEqual(mail.ordnername("Gesendete Objekte"), '"Gesendete Objekte"')
		self.assertEqual(mail.ordnername("Entwürfe"), '"Entw&APw-rfe"')

	def test_angebot_aus_anfrage_mit_dateien_und_rueckweg(self):
		import os

		from cnc_one.api import angebot

		ohne = mail.verarbeiten(zz_mail(von="fremd@zz-andere.de", mid="<zz-9@zz>"))
		with self.assertRaises(frappe.ValidationError):
			mail_api.angebot_anlegen(ohne.name)  # erst Kunde zuordnen
		d = mail.verarbeiten(zz_mail(betreff="Anfrage Nr. 4711-B: ZZ Flansch", mid="<zz-10@zz>", anhaenge=[("zz-a.pdf", leeres_pdf("zz-a")), ("zz-a.step", b"ISO-10303-21; zz-a"), ("zz-mengen.xlsx", zz_zip([("[Content_Types].xml", b"<Types/>"), ("xl/workbook.xml", b"<workbook/>")]))]))
		r = mail_api.angebot_anlegen(d.name)
		a = r["angebot"]
		self.assertTrue(r["neu"])
		self.assertEqual((a["kopf"]["kundeId"], a["kopf"]["anfrageNr"], a["mailAnfrage"]["id"]), (self.kunde, "4711-B", d.name))
		self.assertEqual((a["kopf"]["kontaktName"], a["kopf"]["kontaktEmail"]), ("Einkauf", "einkauf@zz-kunde.de"))  # Absender, Name wie beim Kunden
		self.assertEqual(a["kopf"]["projekt"], "Anfrage Nr. 4711-B: ZZ Flansch")  # Projekt = Betreff der Anfrage
		self.assertEqual(mail_api.projekt_aus_betreff("AW: WG: Fwd:  Anfrage Welle"), "Anfrage Welle")
		self.assertEqual([(x["name"], x["art"]) for x in r["dateien"]], [("zz-a.pdf", "Zeichnung"), ("zz-a.step", "STEP")])
		self.assertIn("Bitte um Angebot", r["text"])
		for x in r["dateien"]:
			self.assertTrue(frappe.db.exists("File", {"name": x["id"], "attached_to_doctype": "Angebot", "attached_to_name": a["id"]}))
			self.assertEqual(frappe.db.count("File", {"file_url": x["url"]}), 2)  # Mail und Angebot, eine Datei auf der Platte
		m = frappe.get_doc("Mail Anfrage", d.name)
		self.assertEqual((m.status, m.angebot), ("In Bearbeitung", a["id"]))
		self.assertFalse(mail_api.angebot_anlegen(d.name)["neu"])
		with self.assertRaises(frappe.ValidationError):
			mail_api.keine_anfrage(d.name)
		# Entwurf gelöscht: Anfrage wieder offen, die Dateien der Mail bleiben
		angebot.loeschen(a["id"])
		m.reload()
		self.assertEqual((m.status, m.angebot), ("Neu", None))
		self.assertTrue(os.path.exists(frappe.get_site_path(r["dateien"][0]["url"].lstrip("/"))))

	def test_anfrage_nummer_aus_dem_betreff(self):
		self.assertEqual(mail_api.anfrage_nummer("Anfrage Nr. 4711-B: Flansch"), "4711-B")
		self.assertEqual(mail_api.anfrage_nummer("RFQ 2026-118 shafts"), "2026-118")
		self.assertEqual(mail_api.anfrage_nummer("AW: Preisanfrage #A-77."), "A-77")
		self.assertEqual(mail_api.anfrage_nummer("Anfrage ZZ Flansch"), "")


class FakeSmtp:
	"""SMTP-Server im Speicher: merkt sich Anmeldung und verschickte Mails."""

	gesendet = []

	def __init__(self, server, port, **kw):
		self.server, self.port = server, port
		self.anmeldung = None

	def login(self, benutzer, passwort):
		self.anmeldung = (benutzer, passwort)

	def send_message(self, msg, from_addr=None, to_addrs=None):
		FakeSmtp.gesendet.append({"msg": msg, "von": from_addr, "an": to_addrs, "anmeldung": self.anmeldung, "server": (self.server, self.port)})

	def quit(self):
		pass


class TestAngebotPerMail(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Antwortkunde", "kontakte": [{"anrede": "Herr", "nachname": "Einkauf", "email": "einkauf@zz-kunde.de"}]}).insert().name
		s = frappe.get_single("Mail Einstellungen")
		s.update({"benutzer": "info@zz-cnc.de", "absender_name": "ZZ CNC", "imap_server": "zz.invalid", "smtp_server": "smtp.zz.invalid", "smtp_port": 465, "verschluesselung": "SSL/TLS", "stichwoerter": "Anfrage", "gesendet_ordner": "Gesendete Objekte", "antwort_vorlage": None})
		s.passwort = "zz-geheim"
		s.save()
		FakeSmtp.gesendet = []

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def angebot_aus_mail(self):
		from cnc_one.api import angebot
		from cnc_one.tests.test_angebot import teil

		d = mail.verarbeiten(zz_mail(betreff="Anfrage Nr. 77: Flansch", mid="<zz-a1@zz-kunde.de>", anhaenge=[("zz-f.pdf", leeres_pdf("zz-f"))]))
		r = mail_api.angebot_anlegen(d.name)
		a = angebot.entwurf_speichern({"id": r["angebot"]["id"], "kopf": {"kundeId": self.kunde, "anfrageNr": "77"}, "teile": [teil("t1", "Flansch", "ZZ-AM-1")]})
		return d, a

	def test_angebot_als_pdf(self):
		from cnc_one.api import angebot

		_d, a = self.angebot_aus_mail()
		r = angebot.pdf(a["id"])
		self.assertEqual(r["name"], f"Angebot {a['id']}.pdf")
		inhalt = frappe.get_doc("File", {"file_url": r["url"]}).get_content()
		self.assertTrue(inhalt.startswith(b"%PDF"))
		angebot.pdf(a["id"])  # Entwurf: neu erzeugt, nicht doppelt
		self.assertEqual(frappe.db.count("File", {"attached_to_name": a["id"], "file_name": r["name"]}), 1)

	def test_vorschlag_ist_antwort_auf_die_anfrage(self):
		_d, a = self.angebot_aus_mail()
		v = mail_api.antwort_vorschlag(a["id"])
		self.assertEqual((v["an"], v["cc"], v["betreff"], v["bereit"]), ("einkauf@zz-kunde.de", "erika@zz-kunde.de", "AW: Anfrage Nr. 77: Flansch", True))
		self.assertTrue(v["text"].startswith("Sehr geehrter Herr Einkauf,\n\nvielen Dank für Ihre Anfrage 77. Anbei erhalten Sie unser Angebot " + a["id"]))
		self.assertTrue(v["zitat"]["kopf"].endswith("schrieb Max Mustermann <einkauf@zz-kunde.de>:"))
		self.assertEqual(v["zitat"]["text"], "Bitte um Angebot für 10 Stück.")
		self.assertEqual(mail_api.antwort_betreff("RE: Anfrage"), "RE: Anfrage")

	def test_senden_im_verlauf_mit_kopie_in_gesendet(self):
		_d, a = self.angebot_aus_mail()
		v = mail_api.antwort_vorschlag(a["id"])
		abgelegt = []
		with patch.object(mail.smtplib, "SMTP_SSL", FakeSmtp), patch.object(mail, "gesendet_ablegen", side_effect=lambda s, m: abgelegt.append(m) or ""):
			r = mail_api.angebot_senden(a["id"], v["an"], v["cc"], v["betreff"], v["text"])
		self.assertEqual((r["angebot"]["status"], r["hinweis"]), ("Gesendet", ""))
		g = FakeSmtp.gesendet[0]
		msg = g["msg"]
		self.assertEqual((g["server"], g["anmeldung"], g["an"]), (("smtp.zz.invalid", 465), ("info@zz-cnc.de", "zz-geheim"), ["einkauf@zz-kunde.de", "erika@zz-kunde.de"]))
		self.assertEqual((msg["In-Reply-To"], msg["References"], msg["Subject"], msg["From"]), ("<zz-a1@zz-kunde.de>", "<zz-a1@zz-kunde.de>", "AW: Anfrage Nr. 77: Flansch", "ZZ CNC <info@zz-cnc.de>"))
		self.assertEqual([x.get_filename() for x in msg.iter_attachments()], [f"Angebot {a['id']}.pdf"])
		self.assertIn("> Bitte um Angebot für 10 Stück.", msg.get_body(("plain",)).get_content())
		self.assertIn("<blockquote", msg.get_body(("html",)).get_content())
		self.assertIs(abgelegt[0], msg)
		m = frappe.get_doc("Mail Anfrage", r["mailAnfrage"])
		self.assertEqual((m.status, m.nachrichten[-1].richtung, m.nachrichten[-1].message_id), ("Beantwortet", "Ausgang", msg["Message-ID"]))
		# Der Kunde antwortet auf unsere Mail: kommt in denselben Verlauf
		antwort = mail.verarbeiten(zz_mail(betreff="AW: AW: Anfrage Nr. 77", mid="<zz-a2@zz-kunde.de>", antwort_auf=msg["Message-ID"], text="Wir bestellen."))
		self.assertEqual(antwort.name, m.name)
		self.assertEqual(frappe.db.get_value("Mail Anfrage", m.name, "neue_antwort"), 1)

	def test_senden_prueft_empfaenger_und_zugang(self):
		_d, a = self.angebot_aus_mail()
		with self.assertRaises(frappe.ValidationError):
			mail_api.angebot_senden(a["id"], "kein-empfaenger", "", "Betreff", "Text")
		frappe.db.set_single_value("Mail Einstellungen", "smtp_server", "")
		with self.assertRaises(frappe.ValidationError):
			mail_api.angebot_senden(a["id"], "einkauf@zz-kunde.de", "", "Betreff", "Text")
		self.assertEqual(frappe.db.get_value("Angebot", a["id"], "status"), "Entwurf")

	def test_auftragsbestaetigung_per_mail(self):
		from cnc_one.api import angebot, auftrag, belegdruck
		from cnc_one.tests.test_angebot import teil

		t = teil("t1", "Flansch", "ZZ-AB-1", infoKunde="Gleitgeschliffen")
		a = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde}, "teile": [t]})
		angebot.senden(a["id"])
		au = auftrag.aus_angebot(a["id"], "PO-77", [{"angebotKey": "t1", "menge": 10, "termin": "2026-12-01"}])
		self.assertEqual(au["ab"], {"gesendetAm": "", "gesendetAn": "", "aenderung": 0})
		v = mail_api.ab_vorschlag(au["id"])
		self.assertEqual((v["an"], v["betreff"], v["bereit"]), ("einkauf@zz-kunde.de", f"Auftragsbestätigung {au['id']} zu Ihrer Bestellung PO-77", True))
		self.assertTrue(v["text"].startswith("Sehr geehrter Herr Einkauf,\n\nvielen Dank für Ihren Auftrag PO-77."))
		# Ansehen: frisch erzeugt, nichts abgelegt
		name, inhalt = belegdruck.ansehen_pdf("Auftrag", au["id"])
		self.assertEqual(name, f"Auftragsbestätigung {au['id']}.pdf")
		self.assertTrue(inhalt.startswith(b"%PDF"))
		self.assertEqual(frappe.db.count("File", {"attached_to_doctype": "Auftrag", "attached_to_name": au["id"]}), 0)
		with patch.object(mail.smtplib, "SMTP_SSL", FakeSmtp), patch.object(mail, "gesendet_ablegen", return_value=""):
			r = mail_api.ab_senden(au["id"], v["an"], "", v["betreff"], v["text"])
			mail_api.ab_senden(au["id"], v["an"], "", v["betreff"], v["text"])  # erneut: das PDF wird ersetzt
		msg = FakeSmtp.gesendet[0]["msg"]
		self.assertEqual([x.get_filename() for x in msg.iter_attachments()], [f"Auftragsbestätigung {au['id']}.pdf"])
		self.assertEqual(r["auftrag"]["ab"]["gesendetAn"], "einkauf@zz-kunde.de")
		self.assertTrue(r["auftrag"]["ab"]["gesendetAm"])
		self.assertEqual(frappe.db.count("File", {"attached_to_doctype": "Auftrag", "attached_to_name": au["id"]}), 1)
		with self.assertRaises(frappe.ValidationError):
			mail_api.ab_senden(au["id"], "kein-empfaenger", "", "Betreff", "Text")

	def test_auftragsbestaetigung_html_mit_kosten_kundeninfo_und_termin(self):
		from unittest.mock import patch as p2

		from cnc_one.api import angebot, auftrag, belegdruck
		from cnc_one.logic import pdf
		from cnc_one.tests.test_angebot import teil

		t = teil("t1", "Flansch", "ZZ-AB-2", material="ZZ-Werkstoff-AB", infoKunde="Gleitgeschliffen")
		a = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde}, "teile": [t]})
		angebot.senden(a["id"])
		au = auftrag.aus_angebot(a["id"], "PO-78", [{"angebotKey": "t1", "menge": 10, "termin": "2026-12-01"}])
		g = {}
		with p2.object(pdf, "pdf_a3", side_effect=lambda html, **kw: g.setdefault("h", html) and b""):
			belegdruck.ab_pdf_erzeugen(frappe.get_doc("Auftrag", au["id"]))
		h = g["h"]
		self.assertIn("Auftragsbestätigung", h)
		self.assertIn("PO-78", h)
		self.assertIn("Gleitgeschliffen", h)
		self.assertIn("Liefertermin 01.12.2026", h)
		self.assertRegex(h, r"class=\"r s\">= [0-9]")  # Summe der Position: Strich nur über dem Betrag, davor „=“
		self.assertNotIn("Summe Position", h)
		self.assertNotIn("ZZ-Werkstoff-AB", h)  # Werkstoff nur, wenn an der Position gewünscht


def zz_html_mail(mid="<zz-h1@zz-kunde.de>"):
	m = EmailMessage()
	m["Subject"], m["From"], m["To"], m["Date"], m["Message-ID"] = "Anfrage ZZ Tabelle", "Max Mustermann <einkauf@zz-kunde.de>", "info@zz-cnc.de", "Sun, 01 Nov 2026 09:30:00 +0000", mid
	m.set_content("Bitte bieten Sie an (Textfassung)")
	html = (
		"<html><head><style>p{color:red}</style><script>alert(1)</script></head><body><p>Bitte bieten Sie uns folgende Bauteile an!</p>"
		'<table border="1"><tr><th>Nr.</th><th>Partnumber</th><th>Description</th><th>Quantity</th></tr>'
		'<tr><td>1</td><td>ZZ-H-001</td><td onclick="alert(2)">PLATE</td><td>2</td></tr>'
		"<tr><td>2</td><td>ZZ-H-002</td><td>PLATE</td><td>10/25</td></tr></table>"
		'<img src="cid:zz-shot@zz"><img src="https://tracker.zz.invalid/pixel.gif"></body></html>'
	)
	m.add_alternative(html, subtype="html")
	m.get_payload()[1].add_related(b"\x89PNG\r\n\x1a\n zz-shot", maintype="image", subtype="png", cid="<zz-shot@zz>")
	return m.as_bytes()


class TestMailHtml(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Htmlkunde", "kontakte": [{"nachname": "Einkauf", "email": "einkauf@zz-kunde.de"}]}).insert().name

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def test_html_mit_tabelle_bild_und_ohne_gefaehrliches(self):
		d = mail.verarbeiten(zz_html_mail())
		n = mail_api.anfrage_ui(frappe.get_doc("Mail Anfrage", d.name))["nachrichten"][0]
		self.assertIn("<table", n["html"])
		for verboten in ("<script", "onclick", "alert", "tracker.zz.invalid", "<style", "cid:"):
			self.assertNotIn(verboten, n["html"])
		bild = frappe.get_all("File", filters={"attached_to_name": d.name, "file_name": ["like", "bild-%"]}, pluck="file_url")
		self.assertEqual(len(bild), 1)
		self.assertIn(f'src="{bild[0]}"', n["html"])
		self.assertEqual(n["anhaenge"], [])  # eingebettetes Bild ist kein Anhang
		self.assertIn("1 | ZZ-H-001 | PLATE | 2", n["text"])  # Tabellenzeile bleibt eine Zeile
		self.assertEqual(mail.tabellen(n["html"]), [[["Nr.", "Partnumber", "Description", "Quantity"], ["1", "ZZ-H-001", "PLATE", "2"], ["2", "ZZ-H-002", "PLATE", "10/25"]]])

	def test_tabellen_bei_der_uebernahme_und_html_antwort_mit_bild(self):
		from cnc_one.api import angebot
		from cnc_one.tests.test_angebot import teil

		d = mail.verarbeiten(zz_html_mail(mid="<zz-h2@zz-kunde.de>"))
		r = mail_api.angebot_anlegen(d.name)
		self.assertEqual(r["tabellen"][0][1], ["1", "ZZ-H-001", "PLATE", "2"])
		angebot.entwurf_speichern({"id": r["angebot"]["id"], "kopf": {"kundeId": self.kunde}, "teile": [teil("t1", "Platte", "ZZ-H-001")]})
		s = frappe.get_single("Mail Einstellungen")
		s.update({"benutzer": "info@zz-cnc.de", "smtp_server": "smtp.zz.invalid", "smtp_port": 465, "verschluesselung": "SSL/TLS"})
		s.passwort = "zz-geheim"
		s.save()
		FakeSmtp.gesendet = []
		with patch.object(mail.smtplib, "SMTP_SSL", FakeSmtp), patch.object(mail, "gesendet_ablegen", return_value=""):
			mail_api.angebot_senden(r["angebot"]["id"], "einkauf@zz-kunde.de", "", "AW: Anfrage ZZ Tabelle", "Guten Tag,\n\nanbei das Angebot.")
		msg = FakeSmtp.gesendet[0]["msg"]
		html = msg.get_body(("html",)).get_content()
		self.assertIn("<table", html)
		self.assertIn('<p style="margin:0 0 12px">Guten Tag,</p>', html)
		eingebettet = [t for t in msg.walk() if t.get("Content-ID")]
		self.assertEqual(len(eingebettet), 1)
		self.assertIn("cid:" + eingebettet[0]["Content-ID"].strip("<>"), html)
		self.assertIn("1 | ZZ-H-001 | PLATE | 2", msg.get_body(("plain",)).get_content())
		ausgang = frappe.get_doc("Mail Anfrage", d.name).nachrichten[-1]
		self.assertIn("<blockquote", ausgang.html)
		# ohne Zitat
		FakeSmtp.gesendet = []
		with patch.object(mail.smtplib, "SMTP_SSL", FakeSmtp), patch.object(mail, "gesendet_ablegen", return_value=""):
			mail_api.angebot_senden(r["angebot"]["id"], "einkauf@zz-kunde.de", "", "AW", "Nur Text", zitieren=0)
		self.assertNotIn("blockquote", FakeSmtp.gesendet[0]["msg"].get_body(("html",)).get_content())


class TestTabellenvorlage(IntegrationTestCase):
	"""Spalten der Anfrage-Tabellen je Kontakt und Kunde anlernen; Liefertermine je Position."""

	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Tabellenkunde", "kontakte": [{"nachname": "Einkauf", "email": "einkauf@zz-kunde.de"}, {"nachname": "Zwei", "email": "zwei@zz-kunde.de"}]}).insert().name

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def test_vorlage_je_kontakt_sonst_vom_kunden(self):
		d = mail.verarbeiten(zz_html_mail(mid="<zz-t1@zz-kunde.de>"))
		ui = mail_api.anfrage_ui(frappe.get_doc("Mail Anfrage", d.name))
		self.assertEqual(ui["tabellen"][0][0], ["Nr.", "Partnumber", "Description", "Quantity"])
		self.assertEqual(ui["tabellenVorlage"], {"spalten": {}, "quelle": "", "dateiname": "teilenummer"})
		v = mail_api.tabellenvorlage_lernen(d.name, {"teilenummer": " Partnumber ", "menge": "Quantity", "liefertermin": "", "fremd": "x", "revision": "Index"})
		self.assertEqual(v, {"spalten": {"teilenummer": "partnumber", "revision": "index", "menge": "quantity"}, "quelle": "Kontakt", "dateiname": "teilenummer"})
		self.assertEqual(mail_api.tabellenvorlage(self.kunde, "ZWEI@zz-kunde.de")["quelle"], "Kunde")
		self.assertEqual(mail_api.tabellenvorlage(self.kunde, "zwei@zz-kunde.de")["spalten"]["menge"], "quantity")
		with self.assertRaises(frappe.ValidationError):
			mail_api.tabellenvorlage_lernen(d.name, {"menge": "Quantity"})
		# nur die Zeichnungsnummer als Nummernspalte genügt auch (Kunde, bei dem der Dateiname die Zeichnungsnummer ist)
		self.assertEqual(mail_api.tabellenvorlage_lernen(d.name, {"zeichnungsnr": "Zeichnungs-Nr.", "menge": "Menge"})["spalten"], {"zeichnungsnr": "zeichnungs-nr.", "menge": "menge"})
		self.assertEqual(mail_api.dateiname_setzen(d.name, "zeichnungsnr")["dateiname"], "zeichnungsnr")
		self.assertEqual(mail_api.tabellenvorlage(self.kunde, "")["dateiname"], "zeichnungsnr")
		with self.assertRaises(frappe.ValidationError):
			mail_api.dateiname_setzen(d.name, "fremd")
		self.assertEqual(mail_api.tabellenvorlage_vergessen(d.name), {"spalten": {}, "quelle": "", "dateiname": "zeichnungsnr"})

	def test_lieferzeit_bleibt_wie_eingegeben(self):
		"""Die Liefertermine je Position sind intern (Auftrag, Fertigung); die Lieferzeit im Kopf ändert sich nicht."""
		from cnc_one.api import angebot
		from cnc_one.tests.test_angebot import teil

		a = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde, "lieferzeit": "Nach Absprache"}, "teile": [
			teil("t1", "Platte", "ZZ-T-1", liefertermin="2026-12-04"), teil("t2", "Welle", "ZZ-T-2", liefertermin="2026-11-20"), teil("t3", "Ohne", "ZZ-T-3"),
		]})
		self.assertEqual(a["kopf"]["lieferzeit"], "Nach Absprache")
		self.assertEqual(a["positionen"][1]["teil"]["liefertermin"], "2026-11-20")
		b = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde, "lieferzeit": "3 Wochen"}, "teile": [teil("t1", "Ohne", "ZZ-T-4")]})
		self.assertEqual(b["kopf"]["lieferzeit"], "3 Wochen")


class TestTabellenRaster(IntegrationTestCase):
	def test_verbundene_zellen_ergeben_ein_gleichmaessiges_raster(self):
		html = (
			"<table><tr><td>Nr.</td><td>Partnumber</td><td colspan='2'>Description</td><td>Quantity</td></tr>"
			"<tr><td rowspan='2'>1</td><td>ZZ-R-1</td><td>PLATE</td><td>MOUNT</td><td>2</td></tr>"
			"<tr><td>ZZ-R-2</td><td>PLATE</td><td>RAIL</td><td>4</td></tr></table>"
		)
		self.assertEqual(mail.tabellen(html), [[
			["Nr.", "Partnumber", "Description", "", "Quantity"],
			["1", "ZZ-R-1", "PLATE", "MOUNT", "2"],
			["1", "ZZ-R-2", "PLATE", "RAIL", "4"],
		]])


def zz_zip(dateien):
	import io
	import zipfile

	puffer = io.BytesIO()
	with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
		for name, inhalt in dateien:
			z.writestr(name, inhalt)
	return puffer.getvalue()


class TestZipAnhang(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Zipkunde", "kontakte": [{"nachname": "Einkauf", "email": "einkauf@zz-zip.de"}]}).insert().name

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def test_zip_wird_ausgepackt_und_bleibt_als_original(self):
		from cnc_one.logic import dokumente

		innen = zz_zip([("Zeichnung.pdf", leeres_pdf("zz-zip-innen"))])
		zip_daten = zz_zip([
			("4711-A/Zeichnung.pdf", leeres_pdf("zz-zip-a")), ("4711-A/Modell.stp", b"ISO-10303-21; zz-zip-a"),
			("__MACOSX/4711-A/._Zeichnung.pdf", b"mac"), ("4711-A/.DS_Store", b"mac"), ("Thumbs.db", b"win"),
			("stueckliste.xlsx", b"PK zz"), ("4712-B.zip", innen),
		])
		d = mail.verarbeiten(zz_mail(von="einkauf@zz-zip.de", mid="<zz-zip-1@zz>", anhaenge=[("zz-anfrage.zip", zip_daten)]))
		n = mail_api.anfrage_ui(frappe.get_doc("Mail Anfrage", d.name))["nachrichten"][0]
		self.assertEqual(
			[(a["name"], a["art"], a.get("aus", ""), a.get("ordner", "")) for a in n["anhaenge"]],
			[
				("zz-anfrage.zip", "ZIP", "", ""),
				("Zeichnung.pdf", "Zeichnung", "zz-anfrage.zip", "4711-A"),
				("Modell.stp", "STEP", "zz-anfrage.zip", "4711-A"),
				("Zeichnung.pdf", "Zeichnung", "zz-anfrage.zip", "4712-B"),  # aus der ZIP in der ZIP, ihr Name ist der Ordner
			],
		)
		self.assertEqual(n["hinweis"], "zz-anfrage.zip: im Archiv belassen: stueckliste.xlsx")
		abgelegt = frappe.get_all("File", filters={"attached_to_doctype": "Mail Anfrage", "attached_to_name": d.name}, pluck="file_name", order_by="creation")
		self.assertEqual(sorted(abgelegt), ["4711-A Zeichnung.pdf", "4712-B Zeichnung.pdf", "Modell.stp", "zz-anfrage.zip"])  # Ordner nur bei gleichen Namen

		r = mail_api.angebot_anlegen(d.name)
		self.assertEqual([(x["name"], x["ordner"]) for x in r["dateien"]], [("Zeichnung.pdf", "4711-A"), ("Modell.stp", "4711-A"), ("Zeichnung.pdf", "4712-B")])

		dokumente.abgleichen()
		url = n["anhaenge"][1]["url"]
		doc = frappe.get_doc("Dokument", {"datei": ["in", [url, r["dateien"][0]["url"]]]})
		self.assertEqual(doc.herkunft, "aus zz-anfrage.zip")
		self.assertEqual(frappe.db.get_value("Dokument", {"titel": "zz-anfrage.zip"}, ["art", "herkunft"]), ("Mail-Anhang", ""))

	def test_zwei_gleiche_zips_ergeben_jede_datei_nur_einmal(self):
		inhalt = [("Zeichnung.pdf", leeres_pdf("zz-doppelt")), ("Modell.stp", b"ISO-10303-21; zz-doppelt")]
		d = mail.verarbeiten(zz_mail(von="einkauf@zz-zip.de", mid="<zz-zip-3@zz>", anhaenge=[("zz-a.zip", zz_zip(inhalt)), ("zz-b.zip", zz_zip(inhalt))]))
		n = mail_api.anfrage_ui(frappe.get_doc("Mail Anfrage", d.name))["nachrichten"][0]
		self.assertEqual([(a["name"], a.get("aus", "")) for a in n["anhaenge"]], [("zz-a.zip", ""), ("Zeichnung.pdf", "zz-a.zip"), ("Modell.stp", "zz-a.zip")])
		self.assertIn("zz-b.zip: Zeichnung.pdf ist doppelt (gleicher Inhalt wie zz-a.zip: Zeichnung.pdf)", n["hinweis"])
		r = mail_api.angebot_anlegen(d.name)
		self.assertEqual([x["name"] for x in r["dateien"]], ["Zeichnung.pdf", "Modell.stp"])

	def test_kaputte_zip_bleibt_im_postfach_zu_grosse_wird_nicht_ausgepackt(self):
		d = mail.verarbeiten(zz_mail(von="einkauf@zz-zip.de", mid="<zz-zip-2@zz>", anhaenge=[("zz-kaputt.zip", b"PK kein zip")]))
		n = mail_api.anfrage_ui(frappe.get_doc("Mail Anfrage", d.name))["nachrichten"][0]
		self.assertEqual(n["anhaenge"], [])  # zum Schutz nicht übernommen, bleibt nur im Postfach
		self.assertIn("Inhalt passt nicht zur Endung .zip", n["hinweis"])
		with patch.object(mail, "ZIP_MAX_DATEIEN", 1):
			dateien, hinweise = mail.zip_auspacken("zz-gross.zip", zz_zip([("a.pdf", b"a"), ("b.pdf", b"b")]))
		self.assertEqual(dateien, [])
		self.assertIn("zu groß zum Auspacken", hinweise[0])

	def test_rahmenordner_der_zip_zaehlt_nicht(self):
		# wie bei Bosch: alles liegt in einem Ordner, der so heißt wie die ZIP
		rahmen = "F03.912.101.Q_K1_SAP_Released_20261109094445"
		dateien, _h = mail.zip_auspacken(f"{rahmen}.zip", zz_zip([(f"{rahmen}/F03_912_101_Q__COVER.pdf", b"%PDF zz"), (f"{rahmen}/step_F03_912_101_Q__COVER.stp", b"ISO zz")]))
		self.assertEqual([(n, o) for n, o, _x in dateien], [("F03_912_101_Q__COVER.pdf", ""), ("step_F03_912_101_Q__COVER.stp", "")])
		# echte Unterordner je Bauteil bleiben
		dateien, _h = mail.zip_auspacken("zz.zip", zz_zip([("Rahmen/A/z.pdf", b"%PDF"), ("Rahmen/B/z.pdf", b"%PDF")]))
		self.assertEqual([(n, o) for n, o, _x in dateien], [("z.pdf", "A"), ("z.pdf", "B")])

	def test_pfade_und_umlaute_im_zip(self):
		from types import SimpleNamespace

		dateien, _h = mail.zip_auspacken("zz.zip", zz_zip([("../../etc/zz-teil.pdf", b"%PDF zz"), ("Gehäuse/Gehäuse.step", b"ISO zz")]))
		self.assertEqual([(n, o) for n, o, _x in dateien], [("zz-teil.pdf", "etc"), ("Gehäuse.step", "Gehäuse")])
		# ohne UTF-8-Kennzeichen: UTF-8 (manche Packer) oder DOS-Zeichensatz (Windows)
		utf8 = SimpleNamespace(flag_bits=0, filename="Gehäuse.pdf".encode("utf-8").decode("cp437"))
		dos = SimpleNamespace(flag_bits=0, filename="Gehäuse.pdf".encode("cp850").decode("cp437"))
		self.assertEqual((mail._zip_name(utf8), mail._zip_name(dos)), ("Gehäuse.pdf", "Gehäuse.pdf"))


def zz_tif(seiten=1, dpi=300):
	import io

	from PIL import Image

	bilder = [Image.new("1", (600, 400), 1) for _i in range(seiten)]
	b = io.BytesIO()
	bilder[0].save(b, "TIFF", compression="group4", dpi=(dpi, dpi), save_all=True, append_images=bilder[1:])
	return b.getvalue()


class TestTifUndNachgereicht(IntegrationTestCase):
	"""Gescannte TIF-Zeichnungen werden PDFs; im Verlauf nachgeschickte Zeichnungen/Modelle werden gemeldet."""

	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Nachreichkunde", "kontakte": [{"nachname": "Einkauf", "email": "einkauf@zz-nach.de"}]}).insert().name

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def test_tif_wird_pdf_in_originalgroesse(self):
		from pypdf import PdfReader
		import io

		pdf = mail.tif_zu_pdf(zz_tif(seiten=2, dpi=300))
		r = PdfReader(io.BytesIO(pdf))
		self.assertEqual(len(r.pages), 2)
		self.assertAlmostEqual(float(r.pages[0].mediabox.width), 600 / 300 * 72, places=0)  # 2 Zoll breit
		d = mail.verarbeiten(zz_mail(von="einkauf@zz-nach.de", mid="<zz-tif1@zz>", anhaenge=[("ZZ-4711 Welle.tif", zz_tif())]))
		a = mail_api._anhaenge(d.nachrichten[0])
		self.assertEqual([(x["name"], x.get("tif", "")) for x in a], [("ZZ-4711 Welle.tif", ""), ("ZZ-4711 Welle.pdf", "ZZ-4711 Welle.tif")])
		self.assertEqual(mail_api._art("x.TIFF"), "TIF")
		r = mail_api.angebot_anlegen(d.name)
		self.assertEqual([(x["name"], x["art"]) for x in r["dateien"]], [("ZZ-4711 Welle.pdf", "Zeichnung")])

	def test_alte_mail_mit_tif_bekommt_das_pdf_beim_uebernehmen(self):
		d = mail.verarbeiten(zz_mail(von="einkauf@zz-nach.de", mid="<zz-tif2@zz>", anhaenge=[("ZZ-4712.tif", zz_tif())]))
		z = d.nachrichten[0]
		nur_tif = [x for x in mail_api._anhaenge(z) if x["name"].endswith(".tif")]
		z.db_set("anhaenge", frappe.as_json(nur_tif))  # wie vor der Umwandlung beim Abholen
		r = mail_api.angebot_anlegen(d.name)
		self.assertEqual([x["name"] for x in r["dateien"]], ["ZZ-4712.pdf"])
		self.assertEqual(len(mail_api._anhaenge(frappe.get_doc("Mail Anfrage", d.name).nachrichten[0])), 2)
		mail_api.angebot_anlegen(d.name)  # kein zweites PDF
		self.assertEqual(len(mail_api._anhaenge(frappe.get_doc("Mail Anfrage", d.name).nachrichten[0])), 2)

	def test_nachgeschicktes_modell_im_verlauf(self):
		from cnc_one.api import meldungen

		d = mail.verarbeiten(zz_mail(von="einkauf@zz-nach.de", mid="<zz-n1@zz>", anhaenge=[("ZZ-5001.pdf", leeres_pdf("zz-5001"))]))
		r = mail_api.angebot_anlegen(d.name)
		angebot = r["angebot"]["id"]
		self.assertEqual(mail_api.nachgereicht_liste(frappe.get_doc("Mail Anfrage", d.name)), [])
		# der Einkäufer schickt das Modell im selben Verlauf hinterher
		mail.verarbeiten(zz_mail(von="einkauf@zz-nach.de", mid="<zz-n2@zz>", antwort_auf="<zz-n1@zz>", text="Hier noch das Modell", anhaenge=[("ZZ-5001.stp", b"ISO-10303-21; zz-5001")]))
		m = frappe.get_doc("Mail Anfrage", d.name)
		neu = mail_api.nachgereicht_liste(m)
		self.assertEqual([(x["name"], x["art"]) for x in neu], [("ZZ-5001.stp", "STEP")])
		self.assertEqual(mail_api.zu_angebot(angebot)["nachgereicht"], 1)
		self.assertEqual(mail_api.angebot_anlegen(d.name)["nachgereicht"][0]["name"], "ZZ-5001.stp")
		self.assertIn(f"nachgereicht:{d.name}", [x["key"] for x in meldungen.berechnen(meldungen._zustand())])
		e = mail_api.nachgereicht_uebernehmen(d.name, [neu[0]["url"]])
		self.assertEqual([(x["name"], x["art"]) for x in e], [("ZZ-5001.stp", "STEP")])
		self.assertTrue(frappe.db.exists("File", {"name": e[0]["id"], "attached_to_doctype": "Angebot", "attached_to_name": angebot}))
		self.assertEqual(mail_api.nachgereicht_liste(frappe.get_doc("Mail Anfrage", d.name)), [])
		# noch eine Zeichnung, die nicht gebraucht wird: bewusst verwerfen
		mail.verarbeiten(zz_mail(von="einkauf@zz-nach.de", mid="<zz-n3@zz>", antwort_auf="<zz-n1@zz>", anhaenge=[("ZZ-5001-alt.pdf", leeres_pdf("zz-alt"))]))
		neu = mail_api.nachgereicht_liste(frappe.get_doc("Mail Anfrage", d.name))
		self.assertEqual(len(neu), 1)
		self.assertEqual(mail_api.nachgereicht_ignorieren(d.name, [neu[0]["url"]])["liste"], [])
		# versendetes Angebot: erst neue Fassung
		frappe.db.set_value("Angebot", angebot, "status", "Gesendet")
		with self.assertRaises(frappe.ValidationError):
			mail_api.nachgereicht_uebernehmen(d.name, [neu[0]["url"]])


class FakeOrdnerImap:
	"""Postfach mit Ordnerliste (LIST) und APPEND; merkt sich, wohin Kopien gelegt wurden."""

	def __init__(self, liste, vorhanden):
		self.liste, self.vorhanden, self.abgelegt = liste, vorhanden, []

	def list(self):
		return "OK", self.liste

	def append(self, ordner, flags, datum, inhalt):
		if ordner not in self.vorhanden:
			return "NO", [b"[TRYCREATE] Mailbox does not exist"]
		self.abgelegt.append(ordner)
		return "OK", [b"APPEND completed"]

	def status(self, ordner, was):
		if ordner not in self.vorhanden:
			return "NO", [b"Mailbox does not exist"]
		return "OK", [ordner.encode() + b" (MESSAGES 42)"]

	def logout(self):
		pass


class TestGesendetOrdner(IntegrationTestCase):
	def test_ordner_anzahl(self):
		m = FakeOrdnerImap([], [mail.ordnername("Sent Items")])
		self.assertEqual(mail.ordner_anzahl(m, "Sent Items"), 42)
		self.assertIsNone(mail.ordner_anzahl(m, "Gibt es nicht"))

	LISTE = [
		b'(\\HasNoChildren) "/" "INBOX"',
		b'(\\HasNoChildren \\Drafts) "/" "Entw&APw-rfe"',
		b'(\\HasNoChildren \\Sent) "/" "Gesendete Elemente"',
		(b'(\\HasNoChildren) "/" {6}', b"Archiv"),
		b'(\\Noselect \\HasChildren) "/" "[Gmail]"',
	]

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.db.rollback()

	def test_ordner_lesen_und_gesendet_erkennen(self):
		liste = mail.ordner_liste(FakeOrdnerImap(self.LISTE, []))
		self.assertEqual([o["name"] for o in liste], ["INBOX", "Entwürfe", "Gesendete Elemente", "Archiv"])
		self.assertEqual(mail.gesendet_erkennen(liste), "Gesendete Elemente")
		# ohne Markierung: üblicher Name, auch als Unterordner
		self.assertEqual(mail.gesendet_erkennen([{"name": "INBOX.Sent", "flags": set()}, {"name": "INBOX", "flags": set()}]), "INBOX.Sent")
		self.assertEqual(mail.gesendet_erkennen([{"name": "INBOX", "flags": set()}]), "")

	def test_kopie_landet_im_erkannten_ordner_und_wird_gemerkt(self):
		from email.message import EmailMessage

		s = frappe.get_single("Mail Einstellungen")
		s.gesendet_ordner = "Sent"
		m = EmailMessage()
		m["Message-ID"] = "<zz-kopie@zz>"
		m.set_content("zz")
		imap = FakeOrdnerImap(self.LISTE, [mail.ordnername("Gesendete Elemente")])
		with patch.object(mail, "imap_verbinden", return_value=imap):
			self.assertEqual(mail._kopie_ablegen(s, m), ("Gesendete Elemente", ""))
		self.assertEqual(imap.abgelegt, [mail.ordnername("Gesendete Elemente")])
		self.assertEqual(frappe.db.get_single_value("Mail Einstellungen", "gesendet_ordner"), "Gesendete Elemente")
		# gibt es gar keinen Gesendet-Ordner, bleibt der Hinweis
		imap = FakeOrdnerImap([b'(\\HasNoChildren) "/" "INBOX"'], [])
		with patch.object(mail, "imap_verbinden", return_value=imap):
			ordner, hinweis = mail._kopie_ablegen(s, m)
		self.assertEqual(ordner, "Sent")
		self.assertIn("Mailbox does not exist", hinweis)
