import base64
import struct
import zlib
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import mail as mail_api
from cnc_one.logic import anhang_holen, mail, siebenz
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen
from cnc_one.tests.test_dateien import leeres_pdf
from cnc_one.tests.test_mail import FakeImap, zz_mail, zz_zip

# Kleine echte Archive mit erfundenem Inhalt: gepackt mit Windows 11, mit 7-Zip-Verfahren LZMA2 und mit Passwort
WINDOWS = "N3q8ryccAAPFwUUqmQAAAAAAAAAhAAAAAAAAAGfCv1YAJJTF/vLA0VxdVmGld5FCVvklh5gdyJllFtJ3///Q3MAAAACBMweuD9As9LyfP0dBZcXYr+QLlwpy9jHLm4acmu14Nf8PwWrpv+1VnWuBsH5qgf1FI0YKfUTcDH8+FlqwcOkLu+II0iG7r7AsBCQ9otgwD/RpNCN6IqJQzlPcpIjNuAnhA8B39wMMNrEvogIiC3A8//Zp4AAXBiIBCXcABwsBAAEjAwEBBV0AAIAADICmCgGERMM4AAA="
LZMA2 = "N3q8ryccAARdSZYZowAAAAAAAAAUAAAAAAAAAKj3I6vgAq4AI10AJJTF/vLA0VxdVmGld5FCVvklh5gdyJlku9jXP8EC9JE0YSAA4AB8AHBdAACBMweuD9C1KPyfP0dBBAQyewH7pUbRMHLSasWKDoyA300NWOBpYLPgpxzfFcxztpsiOc3CwtQzyyPkWu1ZA96sMpK7ITLsCaY3WCSst4+lVXmlj8hK/hE6l+ybVaB98sbHQUUXSJFbTSEk9rkAAAAAFwYrAQl4AAcLAQABISEBGAx9AAA="
PASSWORT = "N3q8ryccAARFmI7BeQAAAAAAAAAUAAAAAAAAAIHWvcp8pmNOBNf6gpYbcLLn+HFTAQBkAQQGAAEJEAoBg8QVdAAHCwEAAiQG8QcBElMPaQfkZDM2cJuIP/kZAGZ5ESEhARgBAAwGAgAICgGhG9kkAAAFARENAGEALgBwAGQAZgAAABQKAQBAeVdzI5LdARUGAQAggICBAAAAFwYQAQlpAAcLAQABISEBGAxlAAA="


def zz_7z(dateien):
	"""7z-Archiv ohne Kompression zum Testen: [(Pfad, Inhalt)]."""
	def zahl(n):
		return b"\xff" + struct.pack("<Q", n)

	inhalt = b"".join(d for _n, d in dateien)
	namen = b"\0" + b"".join(n.encode("utf-16-le") + b"\0\0" for n, _d in dateien)
	kopf = b"\x01\x04" + b"\x06" + zahl(0) + zahl(1) + b"\x09" + zahl(len(inhalt)) + b"\0"
	kopf += b"\x07\x0b" + zahl(1) + b"\0" + b"\x01\x01\x00" + b"\x0c" + zahl(len(inhalt)) + b"\0"
	kopf += b"\x08\x0d" + zahl(len(dateien)) + b"\x09" + b"".join(zahl(len(d)) for _n, d in dateien[:-1])
	kopf += b"\x0a\x01" + b"".join(struct.pack("<I", zlib.crc32(d)) for _n, d in dateien) + b"\0\0"
	kopf += b"\x05" + zahl(len(dateien)) + b"\x11" + zahl(len(namen)) + namen + b"\0\0"
	lage = struct.pack("<QQI", len(inhalt), len(kopf), zlib.crc32(kopf))
	return siebenz.KENNUNG + b"\0\4" + struct.pack("<I", zlib.crc32(lage)) + lage + inhalt + kopf


class Postfach(FakeImap):
	"""Wie FakeImap, dazu Ordner und die Suche nach der Message-ID; die Mails liegen im Ordner `wo`."""

	def __init__(self, mails, wo="INBOX"):
		super().__init__(mails)
		self.wo, self.offen = wo, ""

	def select(self, ordner, readonly=False):
		assert readonly, "das Postfach wird nur lesend geöffnet"
		self.offen = ordner.strip('"')
		return super().select(ordner, readonly)

	def list(self):
		return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren) "/" "Archiv"']

	def uid(self, befehl, *args):
		if befehl == "SEARCH" and args[0] == "HEADER":
			mid = args[2].strip('"').encode()
			return "OK", [b" ".join(str(u).encode() for u, roh in self.mails.items() if self.offen == self.wo and mid in roh)]
		return super().uid(befehl, *args)


class TestSiebenz(IntegrationTestCase):
	def test_echte_archive(self):
		for archiv in (WINDOWS, LZMA2):
			dateien, hinweise = mail.zip_auspacken("zz.7z", base64.b64decode(archiv))
			step = next(x for x in dateien if x[0] == "zz.step")
			self.assertEqual((step[2], hinweise), (b"ISO-10303-21; zz " * 40, []))
		self.assertIn("verschlüsselt", mail.zip_auspacken("zz.7z", base64.b64decode(PASSWORT))[1][0])

	def test_beschaedigt_und_grenzen(self):
		gut = zz_7z([("a.pdf", b"%PDF zz"), ("b.pdf", b"zwei")])
		self.assertEqual([e.lesen() for e in siebenz.oeffnen(gut)], [b"%PDF zz", b"zwei"])
		for kaputt in (b"", b"7z", gut[:40], gut[:-3], gut.replace(b"zwei", b"drei")):
			with self.assertRaises(siebenz.Fehler):
				[e.lesen() for e in siebenz.oeffnen(kaputt)]
		with self.assertRaises(siebenz.Fehler):
			[e.lesen() for e in siebenz.oeffnen(gut, grenze=5)]
		with patch.object(mail, "ZIP_MAX_DATEIEN", 1):
			self.assertIn("zu groß", mail.zip_auspacken("zz.7z", gut)[1][0])


class TestAnhaengeHolen(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Anhangkunde", "kontakte": [{"nachname": "Einkauf", "email": "einkauf@zz-anhang.de"}]}).insert()

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def mail_an(self, anhaenge, wo="INBOX", mid="<zz-holen-1@zz>"):
		self.roh = zz_mail(von="einkauf@zz-anhang.de", mid=mid, anhaenge=anhaenge)
		d = mail.verarbeiten(self.roh)
		self.id = d.name
		s = frappe._dict(imap_server="zz", benutzer="zz", postfach_ordner="INBOX")
		self.postfach = Postfach([self.roh], wo)
		for name, wert in (("imap_verbinden", self.postfach), ("einstellungen", None), ("rechnungspostfach", frappe._dict())):
			if wert is None:
				# die übrigen Einstellungen (Endungen) bleiben die echten
				echt = mail.einstellungen()
				wert = frappe._dict({**echt.as_dict(), **s})
			p = patch.object(mail, name, return_value=wert)
			p.start()
			self.addCleanup(p.stop)
		return d.nachrichten[0].name

	def stand(self):
		n = mail_api.anfrage_ui(frappe.get_doc("Mail Anfrage", self.id))["nachrichten"][0]
		return [(a["name"], a.get("aus", "")) for a in n["anhaenge"]], n["hinweis"]

	def stufen(self, n):
		return {x["name"]: x["stufe"] for x in mail_api.anhaenge_pruefen(n)["dateien"]}

	def test_7z_kommt_beim_abruf_wie_zip(self):
		self.mail_an([("zz-anfrage.7z", zz_7z([("A/zz.pdf", leeres_pdf("zz-7z")), ("A/zz.step", b"ISO-10303-21; zz-7z")]))])
		self.assertEqual(self.stand(), ([("zz-anfrage.7z", ""), ("zz.pdf", "zz-anfrage.7z"), ("zz.step", "zz-anfrage.7z")], ""))
		self.assertIn("zip", mail.erlaubte_endungen(frappe._dict(erlaubte_endungen="pdf zip")))
		self.assertIn("7z", mail.erlaubte_endungen(frappe._dict(erlaubte_endungen="pdf zip")))
		self.assertNotIn("7z", mail.erlaubte_endungen(frappe._dict(erlaubte_endungen="pdf")))

	def test_frueher_abgelehnte_7z_nachholen(self):
		# Mail kam, als 7z noch nicht erlaubt war; inzwischen liegt sie in einem anderen Ordner
		ohne = {x for x in mail.ERLAUBT if x != "7z"}
		with patch.object(mail, "erlaubte_endungen", return_value=ohne):
			n = self.mail_an([("zz-a.7z", zz_7z([("zz.pdf", leeres_pdf("zz-a7"))])), ("zz-b.pdf", leeres_pdf("zz-b7"))], wo="Archiv")
		self.assertIn("zz-a.7z nicht übernommen", self.stand()[1])
		self.assertEqual(self.stufen(n), {"zz-a.7z": "ok", "zz-b.pdf": "da"})
		r = mail_api.anhaenge_nachholen(n, ["0", "1"])
		self.assertEqual(r["uebernommen"], 2)
		anhaenge, hinweis = self.stand()
		self.assertEqual(anhaenge, [("zz-b.pdf", ""), ("zz-a.7z", ""), ("zz.pdf", "zz-a.7z")])
		self.assertNotIn("nicht übernommen", hinweis)
		self.assertIn("Von Hand übernommen durch", hinweis)
		# ein zweites Mal kommt nichts doppelt
		self.assertEqual(set(self.stufen(n).values()), {"da"})
		self.assertEqual(mail_api.anhaenge_nachholen(n, ["0", "1"])["uebernommen"], 0)

	def test_nur_mit_bestaetigung_programme_nie(self):
		n = self.mail_an([
			("zz-text.rtf", b"{\\rtf1 zz}"), ("zz-x.exe", b"MZ zz"), ("zz-tarn.dat", b"MZ zz"), ("zz-seite.html", b"<script>zz</script>"), ("zz-bild.svg", b"<svg/>"),
			("zz-form.pdf", leeres_pdf("zz-form") + b"\n% /JavaScript zz"),
		])
		self.assertEqual(self.stand()[0], [])
		self.assertEqual(self.stufen(n), {"zz-text.rtf": "frage", "zz-x.exe": "gesperrt", "zz-tarn.dat": "gesperrt", "zz-seite.html": "gesperrt", "zz-bild.svg": "gesperrt", "zz-form.pdf": "frage"})
		self.assertRaises(frappe.ValidationError, mail_api.anhaenge_nachholen, n, ["0"])
		for nr in ("1", "2", "3", "4"):
			self.assertRaises(frappe.ValidationError, mail_api.anhaenge_nachholen, n, [nr], [nr])
		self.assertEqual(mail_api.anhaenge_nachholen(n, ["0", "5"], ["0", "5"])["uebernommen"], 2)
		self.assertEqual([x for x, _a in self.stand()[0]], ["zz-text.rtf", "zz-form.pdf"])
		self.assertIn("zz-x.exe nicht übernommen", self.stand()[1])

	def test_archiv_mit_programm_nur_die_zeichnungen(self):
		inhalt = [("zz.pdf", leeres_pdf("zz-prog")), ("viewer.exe", b"MZ zz")]
		n = self.mail_an([("zz-p.zip", zz_zip(inhalt)), ("zz-q.7z", zz_7z([("zz2.pdf", leeres_pdf("zz-prog2")), ("viewer.exe", b"MZ zz")]))])
		self.assertEqual(self.stufen(n), {"zz-p.zip": "inhalt", "zz-q.7z": "inhalt"})
		mail_api.anhaenge_nachholen(n, ["0", "1"], ["0", "1"])
		self.assertEqual(self.stand()[0], [("zz.pdf", "zz-p.zip"), ("zz2.pdf", "zz-q.7z")])
		self.assertEqual(set(self.stufen(n).values()), {"da"})

	def test_abgelehnte_datei_in_vorhandenem_archiv(self):
		n = self.mail_an([("zz-r.zip", zz_zip([("A/gut.pdf", leeres_pdf("zz-gut")), ("A/form.pdf", leeres_pdf("zz-f") + b"\n% /JavaScript zz")]))])
		self.assertEqual(self.stufen(n), {"zz-r.zip": "da", "form.pdf": "frage"})
		mail_api.anhaenge_nachholen(n, ["0.1"], ["0.1"])
		self.assertIn(("form.pdf", "zz-r.zip"), self.stand()[0])
		self.assertNotIn("nicht übernommen", self.stand()[1])

	def test_mail_nicht_mehr_im_postfach_datei_vom_computer(self):
		n = self.mail_an([("zz-x.rtf", b"{\\rtf1 zz}")], wo="Papierkorb")
		self.assertEqual(mail_api.anhaenge_pruefen(n), {"gefunden": False, "warnung": "", "dateien": []})
		self.assertRaises(frappe.ValidationError, mail_api.anhaenge_nachholen, n, ["0"])
		lade = lambda name, d, **k: mail_api.anhaenge_hochladen(n, [{"name": name, "inhalt": base64.b64encode(d).decode()}], **k)  # noqa: E731
		self.assertEqual(lade("zz-c.7z", zz_7z([("zz.step", b"ISO-10303-21; zz-pc")]))["uebernommen"], 2)
		r = lade("zz-d.rtf", b"{\\rtf1 zz}")
		self.assertEqual((r["uebernommen"], r["offen"][0]["stufe"]), (0, "frage"))
		self.assertEqual(lade("zz-d.rtf", b"{\\rtf1 zz}", bestaetigt=1)["uebernommen"], 1)
		self.assertEqual(lade("zz-e.exe", b"MZ zz", bestaetigt=1)["offen"][0]["stufe"], "gesperrt")

	def test_rechte(self):
		n = self.mail_an([("zz-b.pdf", leeres_pdf("zz-recht"))])
		frappe.set_user("Guest")
		for f, a in ((mail_api.anhaenge_pruefen, (n,)), (mail_api.anhaenge_nachholen, (n, ["0"])), (mail_api.anhaenge_hochladen, (n, []))):
			self.assertRaises(frappe.PermissionError, f, *a)
